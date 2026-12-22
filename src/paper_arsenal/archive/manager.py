"""Archive-First immutable project snapshot, verification, semantic diff, and undo-safe restore engine.

Guarantees ("只要好好的存档，这些都不应该是不大改的理由"):
1. Strictly outside Overleaf `paper/` so Overleaf sync never bloats or conflicts.
2. Content-addressed SHA-256 blob store (`blobs/<h[:2]>/<h>`) so 10+ overhaul snapshots deduplicate
   unchanged figures, PDFs, `.bib`, and code with near-zero extra disk or inode overhead on HPC.
3. Captures full `.tex`, `.bib`, `.sty`, `.cls`, `.bst`, figures, generated tables, compiled PDFs,
   `experiments/configs`, scripts, `.foundry/numbers.provenance.json`, `.foundry/ratchet.sqlite`,
   and Git `HEAD` + staged/unstaged binary patches + untracked inventory.
4. Zero silent file drops: any file exceeding `max_inline_mb` (unless pinned via `pin_paths`) is
   hashed and explicitly recorded in `external_large_files` with size, SHA-256, and reason.
5. `restore_snapshot` takes an automatic `pre-restore` snapshot first, stages and verifies every
   blob SHA-256 before touching workspace files, and records an explicit `restore` epoch in the
   ratchet ledger so reverting to `v0` is never misclassified as `A -> B -> A` oscillation.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from typing import Any


_SKIP_ROOT_DIRS = {".git", ".venv", "venv", "env", "node_modules", "__pycache__", ".pytest_cache", ".mypy_cache"}
_INCLUDED_FOUNDRY_FILES = {"numbers.provenance.json", "ratchet.sqlite", "peer_tex_fingerprint.json"}


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _extract_tex_semantics(project_dir: Path) -> dict[str, Any]:
    """Extract fast semantic summary (title, abstract, section outline, labels, citations, macros)."""
    paper_dir = project_dir / "paper"
    search_root = paper_dir if paper_dir.is_dir() else project_dir
    tex_files = sorted(
        p
        for p in search_root.rglob("*.tex")
        if p.is_file() and not p.is_symlink() and not (set(p.relative_to(project_dir).parts) & (_SKIP_ROOT_DIRS | {".foundry"}))
    )
    if not tex_files:
        return {"title": "", "abstract": "", "sections": [], "labels": [], "citations": [], "macros": []}

    # Put main.tex first if present
    tex_files.sort(key=lambda p: (0 if p.name.lower() == "main.tex" else 1, p.as_posix()))
    raw_blob = "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in tex_files)
    clean = re.sub(r"(?<!\\)%.*", "", raw_blob)

    title_m = re.search(r"\\title\s*(?:\[[^\]]*\])?\s*\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}", clean, re.S)
    title = " ".join(title_m.group(1).split()) if title_m else ""

    abs_m = re.search(r"\\begin\s*\{\s*abstract\s*\}(.*?)\\end\s*\{\s*abstract\s*\}", clean, re.S | re.I)
    abstract = " ".join(abs_m.group(1).split()) if abs_m else ""

    sections = [" ".join(m.group(1).split()) for m in re.finditer(r"\\section\*?\s*(?:\[[^\]]*\])?\s*\{([^{}]+)\}", clean)]
    labels = sorted({m.group(1).strip() for m in re.finditer(r"\\label\s*\{\s*([^{}\s]+)\s*\}", clean)})
    cites: set[str] = set()
    for cm in re.finditer(r"\\(?:cite[A-Za-z*]*|parencite|textcite)\s*(?:\[[^\]]*\]\s*)*\{([^{}]+)\}", clean):
        for k in cm.group(1).split(","):
            if k.strip():
                cites.add(k.strip())
    macros = sorted({m.group(1).strip() for m in re.finditer(r"\\newcommand\*?\s*\{\s*\\([A-Za-z@]+)\s*\}", clean)})

    return {
        "title": title,
        "abstract": abstract,
        "sections": sections,
        "labels": labels,
        "citations": sorted(cites),
        "macros": macros,
    }


def _capture_git_state(project_dir: Path) -> dict[str, Any]:
    git_dir = project_dir / ".git"
    if not git_dir.exists():
        return {"is_git_repo": False}
    info: dict[str, Any] = {"is_git_repo": True}
    try:
        head = subprocess.run(
            ["git", "-C", str(project_dir), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        info["head_commit"] = head.stdout.strip() if head.returncode == 0 else ""
        branch = subprocess.run(
            ["git", "-C", str(project_dir), "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        info["branch"] = branch.stdout.strip() if branch.returncode == 0 else ""
        status = subprocess.run(
            ["git", "-C", str(project_dir), "status", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        info["status_porcelain"] = status.stdout.splitlines() if status.returncode == 0 else []
        staged = subprocess.run(
            ["git", "-C", str(project_dir), "diff", "--cached", "--binary"],
            capture_output=True,
            timeout=15,
            check=False,
        )
        info["staged_patch_bytes"] = staged.stdout if staged.returncode == 0 else b""
        unstaged = subprocess.run(
            ["git", "-C", str(project_dir), "diff", "--binary"],
            capture_output=True,
            timeout=15,
            check=False,
        )
        info["unstaged_patch_bytes"] = unstaged.stdout if unstaged.returncode == 0 else b""
    except OSError:
        info["git_capture_warning"] = "git executable unavailable"
    return info


class FoundryArchiveManager:
    """Content-addressed immutable snapshot manager strictly isolated from Overleaf `paper/`."""

    def __init__(
        self,
        project_dir: Path,
        archive_root: Path | None = None,
        max_inline_mb: float = 25.0,
    ) -> None:
        self.project_dir = project_dir.resolve()
        self.paper_dir = (self.project_dir / "paper").resolve()
        default_root = self.project_dir / ".foundry" / "archives"
        self.archive_root = (archive_root or default_root).resolve()
        if self.paper_dir.exists() and self.archive_root.is_relative_to(self.paper_dir):
            raise ValueError("Archive root must reside strictly outside Overleaf `paper/` directory!")
        if self.archive_root == self.paper_dir:
            raise ValueError("Archive root cannot be Overleaf `paper/` directory!")
        self.blobs_dir = self.archive_root / "blobs"
        self.snapshots_dir = self.archive_root / "snapshots"
        self.max_inline_bytes = int(max_inline_mb * 1024 * 1024)

    def _blob_path(self, sha256_hex: str) -> Path:
        return self.blobs_dir / sha256_hex[:2] / sha256_hex

    def _store_blob_bytes(self, data: bytes) -> str:
        digest = _sha256_bytes(data)
        dst = self._blob_path(digest)
        if not dst.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name(f".tmp_{uuid.uuid4().hex}")
            tmp.write_bytes(data)
            os.replace(tmp, dst)
        return digest

    def _store_blob_file(self, src: Path) -> str:
        digest = _sha256_file(src)
        dst = self._blob_path(digest)
        if not dst.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name(f".tmp_{uuid.uuid4().hex}")
            shutil.copy2(src, tmp)
            os.replace(tmp, dst)
        return digest

    def _iter_archivable_files(self) -> list[tuple[Path, str]]:
        items: list[tuple[Path, str]] = []
        for p in sorted(self.project_dir.rglob("*")):
            if p.is_symlink() or not p.is_file():
                continue
            rp = p.resolve()
            if rp == self.archive_root or self.archive_root in rp.parents:
                continue
            rel = p.relative_to(self.project_dir).as_posix()
            parts = p.relative_to(self.project_dir).parts
            if any(part in _SKIP_ROOT_DIRS for part in parts):
                continue
            if parts[0] == ".foundry":
                if len(parts) == 2 and parts[1] in _INCLUDED_FOUNDRY_FILES:
                    items.append((p, rel))
                continue
            items.append((p, rel))
        return items

    def create_snapshot(
        self,
        tag: str,
        lifecycle_mode: str = "pre_submit_overhaul",
        pin_paths: list[str] | None = None,
        note: str = "",
    ) -> dict[str, Any]:
        """Create and immediately verify a content-addressed project snapshot (`RESTORABLE`)."""
        clean_tag = re.sub(r"[^A-Za-z0-9._\-]+", "-", tag.strip()).strip("-") or "snapshot"
        ts = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        snap_id = f"{ts}_{clean_tag}_{uuid.uuid4().hex[:6]}"
        snap_dir = self.snapshots_dir / snap_id
        snap_dir.mkdir(parents=True, exist_ok=True)

        pinned = {Path(x).as_posix().lstrip("./") for x in (pin_paths or [])}
        stored_files: list[dict[str, Any]] = []
        external_large_files: list[dict[str, Any]] = []
        skipped_symlinks: list[str] = []

        for p in sorted(self.project_dir.rglob("*")):
            if p.is_symlink():
                rel_sym = p.relative_to(self.project_dir).as_posix()
                if not rel_sym.startswith(".git/") and not rel_sym.startswith(".venv/"):
                    skipped_symlinks.append(rel_sym)

        for src, rel in self._iter_archivable_files():
            st = src.stat()
            size_b = int(st.st_size)
            if size_b > self.max_inline_bytes and rel not in pinned:
                digest = _sha256_file(src)
                external_large_files.append(
                    {
                        "path": rel,
                        "size_bytes": size_b,
                        "sha256": digest,
                        "reason": f"exceeds_max_inline_bytes({self.max_inline_bytes}); pass --pin to inline blob",
                    }
                )
                continue
            digest = self._store_blob_file(src)
            stored_files.append(
                {
                    "path": rel,
                    "size_bytes": size_b,
                    "sha256": digest,
                    "pinned": rel in pinned,
                }
            )

        git_raw = _capture_git_state(self.project_dir)
        git_meta: dict[str, Any] = {"is_git_repo": bool(git_raw.get("is_git_repo"))}
        if git_meta["is_git_repo"]:
            git_meta["head_commit"] = git_raw.get("head_commit", "")
            git_meta["branch"] = git_raw.get("branch", "")
            git_meta["status_porcelain"] = git_raw.get("status_porcelain", [])
            sp_bytes: bytes = git_raw.get("staged_patch_bytes", b"")
            up_bytes: bytes = git_raw.get("unstaged_patch_bytes", b"")
            git_meta["staged_patch_sha256"] = self._store_blob_bytes(sp_bytes) if sp_bytes else ""
            git_meta["unstaged_patch_sha256"] = self._store_blob_bytes(up_bytes) if up_bytes else ""

        semantics = _extract_tex_semantics(self.project_dir)
        tree_canon = json.dumps(
            [(f["path"], f["sha256"]) for f in stored_files],
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        tree_sha256 = _sha256_bytes(tree_canon)

        manifest: dict[str, Any] = {
            "schema": "foundry.archive/1.0",
            "snapshot_id": snap_id,
            "tag": clean_tag,
            "lifecycle_mode": lifecycle_mode,
            "note": note,
            "created_at_utc": ts,
            "project_dir": str(self.project_dir),
            "tree_sha256": tree_sha256,
            "stored_file_count": len(stored_files),
            "total_inline_bytes": sum(f["size_bytes"] for f in stored_files),
            "files": stored_files,
            "external_large_files": external_large_files,
            "skipped_symlinks": skipped_symlinks,
            "git": git_meta,
            "semantics": semantics,
        }
        manifest_path = snap_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

        ver = self.verify_snapshot(snap_id, deep_stage=False)
        manifest["verification"] = ver
        manifest["restorable"] = bool(ver["verified"] and len(external_large_files) == 0)
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        return manifest

    def list_snapshots(self) -> list[dict[str, Any]]:
        if not self.snapshots_dir.is_dir():
            return []
        out: list[dict[str, Any]] = []
        for mp in sorted(self.snapshots_dir.glob("*/manifest.json")):
            try:
                m = json.loads(mp.read_text(encoding="utf-8"))
                out.append(
                    {
                        "snapshot_id": m["snapshot_id"],
                        "tag": m.get("tag", ""),
                        "lifecycle_mode": m.get("lifecycle_mode", ""),
                        "created_at_utc": m.get("created_at_utc", ""),
                        "stored_file_count": m.get("stored_file_count", 0),
                        "external_large_file_count": len(m.get("external_large_files") or []),
                        "restorable": bool(m.get("restorable")),
                        "tree_sha256": m.get("tree_sha256", ""),
                        "title": (m.get("semantics") or {}).get("title", ""),
                    }
                )
            except (OSError, json.JSONDecodeError, KeyError):
                continue
        return out

    def resolve_snapshot_manifest(self, id_or_tag: str) -> dict[str, Any]:
        direct = self.snapshots_dir / id_or_tag / "manifest.json"
        if direct.is_file():
            return json.loads(direct.read_text(encoding="utf-8"))
        matches: list[Path] = []
        if self.snapshots_dir.is_dir():
            for mp in sorted(self.snapshots_dir.glob("*/manifest.json")):
                try:
                    m = json.loads(mp.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                if m.get("snapshot_id") == id_or_tag or m.get("tag") == id_or_tag:
                    matches.append(mp)
        if not matches:
            raise FileNotFoundError(f"Archive snapshot not found for `{id_or_tag}` under {self.snapshots_dir}")
        # Return latest matching snapshot by timestamp prefix
        return json.loads(matches[-1].read_text(encoding="utf-8"))

    def verify_snapshot(self, id_or_tag: str, deep_stage: bool = False) -> dict[str, Any]:
        """Re-hash every blob in `manifest.json`, and optionally materialize into a temp directory."""
        manifest = self.resolve_snapshot_manifest(id_or_tag)
        corrupted: list[str] = []
        missing: list[str] = []

        for entry in manifest.get("files", []):
            expected = str(entry["sha256"])
            bp = self._blob_path(expected)
            if not bp.is_file():
                missing.append(entry["path"])
                continue
            actual = _sha256_file(bp)
            if actual != expected:
                corrupted.append(entry["path"])

        staged_ok = True
        if deep_stage and not missing and not corrupted:
            with tempfile.TemporaryDirectory(prefix="foundry_stage_verify_") as tmpd:
                stage_root = Path(tmpd)
                for entry in manifest.get("files", []):
                    dst = stage_root / entry["path"]
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(self._blob_path(entry["sha256"]), dst)
                    if _sha256_file(dst) != entry["sha256"]:
                        staged_ok = False
                        corrupted.append(entry["path"])

        ok = not missing and not corrupted and staged_ok
        return {
            "snapshot_id": manifest["snapshot_id"],
            "verified": ok,
            "deep_stage_tested": deep_stage,
            "checked_files": len(manifest.get("files", [])),
            "missing_blobs": missing,
            "corrupted_blobs": corrupted,
            "unpinned_external_large_files": len(manifest.get("external_large_files") or []),
        }

    def diff_snapshots(self, from_id_or_tag: str, to_id_or_tag: str = "WORKTREE") -> dict[str, Any]:
        """Compute both file-level and semantic manuscript diffs between two snapshots or live `WORKTREE`."""
        m_from = self.resolve_snapshot_manifest(from_id_or_tag)
        map_from = {f["path"]: f["sha256"] for f in m_from.get("files", [])}
        sem_from = m_from.get("semantics") or {}

        if to_id_or_tag == "WORKTREE":
            map_to = {rel: _sha256_file(src) for src, rel in self._iter_archivable_files()}
            sem_to = _extract_tex_semantics(self.project_dir)
            to_label = "WORKTREE"
        else:
            m_to = self.resolve_snapshot_manifest(to_id_or_tag)
            map_to = {f["path"]: f["sha256"] for f in m_to.get("files", [])}
            sem_to = m_to.get("semantics") or {}
            to_label = m_to["snapshot_id"]

        keys_from = set(map_from)
        keys_to = set(map_to)
        added = sorted(keys_to - keys_from)
        removed = sorted(keys_from - keys_to)
        modified = sorted(k for k in (keys_from & keys_to) if map_from[k] != map_to[k])
        unchanged = len(keys_from & keys_to) - len(modified)

        old_cites = set(sem_from.get("citations") or [])
        new_cites = set(sem_to.get("citations") or [])
        old_labels = set(sem_from.get("labels") or [])
        new_labels = set(sem_to.get("labels") or [])

        return {
            "from_snapshot": m_from["snapshot_id"],
            "to_target": to_label,
            "files": {
                "added": added,
                "removed": removed,
                "modified": modified,
                "unchanged_count": unchanged,
            },
            "semantic_diff": {
                "title_changed": sem_from.get("title", "") != sem_to.get("title", ""),
                "old_title": sem_from.get("title", ""),
                "new_title": sem_to.get("title", ""),
                "abstract_changed": sem_from.get("abstract", "") != sem_to.get("abstract", ""),
                "sections_before": sem_from.get("sections", []),
                "sections_after": sem_to.get("sections", []),
                "added_labels": sorted(new_labels - old_labels),
                "removed_labels": sorted(old_labels - new_labels),
                "added_citations": sorted(new_cites - old_cites),
                "removed_citations": sorted(old_cites - new_cites),
            },
        }

    def restore_snapshot(
        self,
        id_or_tag: str,
        create_undo_snapshot: bool = True,
        clean_extra_files: bool = True,
        ratchet_monitor: Any | None = None,
    ) -> dict[str, Any]:
        """Stage-verify and restore an archived snapshot, automatically creating an undo snapshot first."""
        manifest = self.resolve_snapshot_manifest(id_or_tag)
        ver = self.verify_snapshot(manifest["snapshot_id"], deep_stage=True)
        if not ver["verified"]:
            raise RuntimeError(f"Refusing to restore unverified/corrupted snapshot `{manifest['snapshot_id']}`: {ver}")

        undo_snap_id = ""
        if create_undo_snapshot:
            undo_m = self.create_snapshot(
                tag=f"pre-restore-before-{manifest.get('tag', 'snap')}",
                lifecycle_mode=str(manifest.get("lifecycle_mode", "restore_guard")),
                note=f"Automatic undo checkpoint before restoring {manifest['snapshot_id']}",
            )
            undo_snap_id = undo_m["snapshot_id"]

        # Stage verified files in same parent filesystem when possible, then replace cleanly
        archived_paths = {entry["path"] for entry in manifest.get("files", [])}
        removed_extra: list[str] = []
        if clean_extra_files:
            for src, rel in self._iter_archivable_files():
                if rel not in archived_paths and not rel.startswith(".foundry/"):
                    src.unlink()
                    removed_extra.append(rel)

        restored_count = 0
        for entry in manifest.get("files", []):
            rel = str(entry["path"])
            dst = (self.project_dir / rel).resolve()
            if not dst.is_relative_to(self.project_dir):
                raise ValueError(f"Path traversal blocked in archive entry: {rel}")
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp_dst = dst.with_name(f".tmp_restore_{uuid.uuid4().hex[:8]}")
            shutil.copy2(self._blob_path(entry["sha256"]), tmp_dst)
            if _sha256_file(tmp_dst) != entry["sha256"]:
                tmp_dst.unlink(missing_ok=True)
                raise RuntimeError(f"Post-copy hash mismatch while restoring `{rel}`!")
            os.replace(tmp_dst, dst)
            restored_count += 1

        ratchet_event = None
        if ratchet_monitor is not None and hasattr(ratchet_monitor, "record_restore"):
            ratchet_event = ratchet_monitor.record_restore(manifest["snapshot_id"]).to_dict()

        return {
            "restored_snapshot_id": manifest["snapshot_id"],
            "undo_snapshot_id": undo_snap_id,
            "restored_file_count": restored_count,
            "removed_extra_files": removed_extra,
            "ratchet_restore_event": ratchet_event,
        }
