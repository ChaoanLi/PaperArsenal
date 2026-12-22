"""Non-destructive legacy workspace organizer and 4-tier HPC storage/inode janitor (fail-closed, journaled)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import tarfile
import time
from typing import Any

from paper_arsenal.config import ClusterProfile
from paper_arsenal.hpc.deploy import find_dirty_or_unpushed_git_repos, find_stale_home_tool_versions


# Strict exact dedicated cache directory names ONLY — never substring match `"cache" in name`!
_DEDICATED_CACHE_DIR_NAMES = {
    ".cache",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "pip_cache",
    "uv_cache",
    "conda-pkgs",
    ".vscode-server",
}
_FOUNDRY_RESERVED_NAMES = {"foundry", "quarantine", "archives", "catalog", "plans", "events"}
_CHECKPOINT_EXTS = {".pt", ".pth", ".ckpt", ".safetensors"}
_STEP_CKPT_NAME_RE = re.compile(
    r"^(?:epoch|step|iter|ckpt|checkpoint|best|last|final)[_\-]?\d*|.*(?:best|last|final).*$",
    flags=re.IGNORECASE,
)
_SHARD_WEIGHT_RE = re.compile(r"(?:-of-\d+|shard[_\-]?\d+)", flags=re.IGNORECASE)
_PLAN_ID_RE = re.compile(r"^plan-[0-9a-f]{10}$")


@dataclass
class CleanupItem:
    item_id: str
    tier: int  # 1=cache, 2=pack_single_file, 3=dedup_or_thin_ckpt, 4=protected_alert
    category: str
    target_path: str
    bytes_saved: int
    inodes_saved: int
    why_safe_zh: str
    undo_hint_zh: str
    archive_target: str = ""
    canonical_copy: str = ""
    content_sha256: str = ""
    expected_mtime_ns: int = 0
    keep_siblings: list[str] = field(default_factory=list)


@dataclass
class CleanupPlan:
    plan_id: str
    created_at: float
    roots: list[str]
    pinned_paths: list[str]
    items: list[CleanupItem]

    @property
    def total_bytes_saved(self) -> int:
        return sum(i.bytes_saved for i in self.items if i.tier in (1, 2, 3))

    @property
    def total_inodes_saved(self) -> int:
        return sum(i.inodes_saved for i in self.items if i.tier in (1, 2, 3))

    @staticmethod
    def compute_plan_id(roots: list[str], items: list[CleanupItem]) -> str:
        # Exclude `archive_target` (which embeds plan_id) when computing the deterministic digest
        normalized = [
            {k: v for k, v in asdict(i).items() if k != "archive_target"}
            for i in items
        ]
        payload = json.dumps({"roots": sorted(roots), "items": normalized}, sort_keys=True)
        return f"plan-{hashlib.sha256(payload.encode('utf-8')).hexdigest()[:10]}"

    def verify_integrity(self) -> None:
        if not _PLAN_ID_RE.match(self.plan_id):
            raise ValueError(f"Malformed plan_id: {self.plan_id!r}")
        expected = self.compute_plan_id(self.roots, self.items)
        if self.plan_id != expected:
            raise ValueError(f"CleanupPlan integrity check failed: expected {expected}, got {self.plan_id}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "created_at": self.created_at,
            "roots": self.roots,
            "pinned_paths": self.pinned_paths,
            "total_bytes_saved": self.total_bytes_saved,
            "total_inodes_saved": self.total_inodes_saved,
            "items": [asdict(i) for i in self.items],
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "CleanupPlan":
        plan = cls(
            plan_id=str(raw["plan_id"]),
            created_at=float(raw["created_at"]),
            roots=list(raw.get("roots", [])),
            pinned_paths=list(raw.get("pinned_paths", [])),
            items=[CleanupItem(**x) for x in raw.get("items", [])],
        )
        plan.verify_integrity()
        return plan


def is_on_login_node(
    profile: ClusterProfile,
    hostname: str | None = None,
    environ: dict[str, str] | None = None,
) -> bool:
    """Detect whether execution is directly on a cluster login node outside a Slurm allocation."""
    env = environ if environ is not None else dict(os.environ)
    if env.get("SLURM_JOB_ID"):
        return False
    host = (hostname or socket.gethostname()).strip()
    return bool(re.search(profile.slurm.login_host_regex, host, flags=re.IGNORECASE))


def build_helper_sbatch_script(command_args: str, log_dir: Path, profile: ClusterProfile) -> str:
    """Wrap heavy storage scan/pack/delete operations into a polite low-QoS CPU Slurm job."""
    log_dir.mkdir(parents=True, exist_ok=True)
    qos = profile.slurm.helper_qos
    return "\n".join(
        [
            "#!/usr/bin/env bash",
            "#SBATCH --job-name=foundry-storage-helper",
            f"#SBATCH --qos={qos}",
            "#SBATCH --time=01:00:00",
            "#SBATCH --cpus-per-task=4",
            "#SBATCH --mem=8G",
            f"#SBATCH --output={(log_dir / 'storage-helper-%j.out').as_posix()}",
            "set -euo pipefail",
            command_args,
            "",
        ]
    )


def discover_pinned_paths(
    roots: list[Path],
    squeue_workdirs: list[str] | None = None,
    recent_days: float = 7.0,
) -> tuple[set[Path], bool]:
    """Pin paths used by active Slurm jobs, referenced in batch scripts, dirty Git repos, or modified recently.

    Returns `(pinned_set, scheduler_probe_failed)`. If `squeue` exists on the host but fails/times out,
    `scheduler_probe_failed=True` signals callers to fail closed rather than risking active job deletion.
    """
    pinned: set[Path] = set()
    scheduler_probe_failed = False
    now = time.time()
    recent_cutoff = now - recent_days * 86400.0

    workdirs = list(squeue_workdirs) if squeue_workdirs is not None else []
    if squeue_workdirs is None and shutil.which("squeue"):
        try:
            user = os.environ.get("USER") or os.environ.get("USERNAME") or ""
            cmd = ["squeue", "-h", "-o", "%Z"] + (["-u", user] if user else [])
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=8, check=False)
            if proc.returncode != 0:
                scheduler_probe_failed = True
            else:
                workdirs.extend(line.strip() for line in proc.stdout.splitlines() if line.strip())
        except (OSError, subprocess.SubprocessError):
            scheduler_probe_failed = True

    for wd in workdirs:
        p = Path(wd)
        if p.exists():
            pinned.add(p.resolve())

    path_pattern = re.compile(r"(/[A-Za-z0-9._/\-]+)")
    for root in roots:
        if not root.is_dir():
            continue
        for dirty_desc in find_dirty_or_unpushed_git_repos(root):
            repo_str = dirty_desc.split(" (", 1)[0]
            pinned.add(Path(repo_str).resolve())

        try:
            with os.scandir(root) as it:
                for entry in it:
                    if entry.is_symlink():
                        continue
                    ep = Path(entry.path)
                    try:
                        st = entry.stat(follow_symlinks=False)
                        if st.st_mtime >= recent_cutoff and entry.name.lower() not in _DEDICATED_CACHE_DIR_NAMES:
                            pinned.add(ep.resolve())
                    except OSError:
                        pinned.add(ep.resolve())
                        continue
                    if entry.is_file(follow_symlinks=False) and ep.suffix in {".sh", ".sbatch", ".slurm"}:
                        try:
                            txt = ep.read_text(encoding="utf-8", errors="ignore")
                            for match in path_pattern.findall(txt):
                                mp = Path(match)
                                if mp.exists():
                                    pinned.add(mp.resolve())
                        except OSError:
                            continue
        except OSError:
            continue
    return pinned, scheduler_probe_failed


def _is_pinned(target: Path, pinned: set[Path]) -> bool:
    tr = target.resolve()
    for p in pinned:
        if tr == p or tr in p.parents or p in tr.parents:
            return True
    return False


def _is_within_any_root(target: Path, allowed_roots: list[Path]) -> bool:
    tr = target.resolve()
    for r in allowed_roots:
        rr = r.resolve()
        if tr == rr or rr in tr.parents:
            return True
    return False


def parse_lfs_find_printf_output(stdout_text: str, max_files: int = 200000) -> tuple[int, int, int, bool]:
    """Parse `lfs find <dir> --lazy --printf '%s\\t%T@\\n'` output into `(total_bytes, inodes, latest_mtime_ns, truncated)`."""
    total_bytes = 0
    total_inodes = 0
    latest_ns = 0
    for raw_line in stdout_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        total_inodes += 1
        if total_inodes >= max_files:
            return total_bytes, total_inodes, latest_ns, True
        parts = line.split("\t")
        if len(parts) >= 2:
            try:
                total_bytes += max(0, int(parts[0]))
                latest_ns = max(latest_ns, int(float(parts[1]) * 1e9))
            except ValueError:
                pass
    return total_bytes, total_inodes, latest_ns, False


def parse_rmlint_json_output(json_text: str) -> list[tuple[Path, Path]]:
    """Parse `rmlint -T df -o json:stdout -n` JSON array into `(canonical_original, duplicate_path)` pairs."""
    data = json.loads(json_text)
    if not isinstance(data, list):
        return []
    current_original: Path | None = None
    pairs: list[tuple[Path, Path]] = []
    for rec in data:
        if not isinstance(rec, dict) or rec.get("type") != "duplicate_file":
            continue
        p = Path(str(rec.get("path", "")))
        if rec.get("is_original"):
            current_original = p
        elif current_original is not None:
            pairs.append((current_original, p))
    return pairs


def _subtree_stats(path: Path, max_files: int = 200000, prefer_lfs: bool = True) -> tuple[int, int, int, bool]:
    """Return `(total_bytes, total_inodes, latest_mtime_ns, truncated)` preferring Lustre `lfs find --lazy` when available."""
    if path.is_symlink():
        return 0, 1, 0, False
    if path.is_file():
        st = path.stat(follow_symlinks=False)
        return st.st_size, 1, st.st_mtime_ns, False

    if prefer_lfs and shutil.which("lfs"):
        try:
            proc = subprocess.run(
                ["lfs", "find", str(path), "--lazy", "--printf", "%s\t%T@\n"],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout:
                return parse_lfs_find_printf_output(proc.stdout, max_files=max_files)
        except (OSError, subprocess.SubprocessError):
            pass

    total_bytes = 0
    total_inodes = 0
    latest_ns = 0
    stack = [path]
    while stack:
        cur = stack.pop()
        total_inodes += 1
        if total_inodes >= max_files:
            return total_bytes, total_inodes, latest_ns, True
        try:
            st_dir = cur.stat(follow_symlinks=False)
            latest_ns = max(latest_ns, st_dir.st_mtime_ns)
            with os.scandir(cur) as it:
                for entry in it:
                    if entry.is_symlink():
                        total_inodes += 1
                        continue
                    try:
                        st = entry.stat(follow_symlinks=False)
                        latest_ns = max(latest_ns, st.st_mtime_ns)
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        else:
                            total_inodes += 1
                            total_bytes += st.st_size
                            if total_inodes >= max_files:
                                return total_bytes, total_inodes, latest_ns, True
                    except OSError:
                        continue
        except OSError:
            continue
    return total_bytes, total_inodes, latest_ns, False


def classify_legacy_directory(path: Path) -> str:
    """Classify an existing folder conservatively without risking false-positive cache matching."""
    name = path.name.lower()
    if name in _DEDICATED_CACHE_DIR_NAMES:
        return "cache"
    if (path / "conda-meta").is_dir() or (path / "pyvenv.cfg").is_file() or (path / "bin" / "python").exists():
        return "environment"
    if (path / ".git").exists():
        return "project_repo"
    try:
        children = [e.name.lower() for e in os.scandir(path)]
    except OSError:
        children = []
    if any(c.endswith(tuple(_CHECKPOINT_EXTS)) for c in children):
        return "checkpoints_or_runs"
    if any(c.startswith("slurm-") and c.endswith(".out") for c in children):
        return "logs_or_runs"
    if any(c.endswith((".parquet", ".csv", ".tar", ".sqfs", ".h5", ".hdf5")) for c in children):
        return "datasets_or_archives"
    return "legacy_folder"


def adopt_legacy_workspace(
    scan_roots: list[Path],
    catalog_dir: Path,
    squeue_workdirs: list[str] | None = None,
) -> dict[str, Any]:
    """Create a non-destructive virtual symlink shelf organizing messy folders without moving originals."""
    catalog_dir.mkdir(parents=True, exist_ok=True)
    unique_roots = list(dict.fromkeys(r.resolve() for r in scan_roots if r.is_dir()))
    pinned, sched_failed = discover_pinned_paths(unique_roots, squeue_workdirs=squeue_workdirs)
    entries: list[dict[str, Any]] = []
    seen_dirs: set[Path] = set()

    for root in unique_roots:
        try:
            items = sorted(os.scandir(root), key=lambda e: e.name)
        except OSError:
            continue
        for entry in items:
            if entry.is_symlink() or not entry.is_dir(follow_symlinks=False):
                continue
            p = Path(entry.path).resolve()
            if p in seen_dirs or p == catalog_dir.resolve() or p.name in _FOUNDRY_RESERVED_NAMES:
                continue
            seen_dirs.add(p)

            cls = classify_legacy_directory(p)
            b_size, inodes, latest_ns, truncated = _subtree_stats(p, max_files=50000)
            pinned_flag = sched_failed or truncated or _is_pinned(p, pinned)

            shelf_cat = catalog_dir / cls
            shelf_cat.mkdir(parents=True, exist_ok=True)
            link_name = p.name if not (shelf_cat / p.name).exists() else f"{p.parent.name}__{p.name}"
            link_path = shelf_cat / link_name
            link_created = False
            if not link_path.exists() and not link_path.is_symlink():
                try:
                    os.symlink(p, link_path, target_is_directory=True)
                    link_created = True
                except OSError:
                    link_created = False

            entries.append(
                {
                    "name": p.name,
                    "original_path": str(p),
                    "category": cls,
                    "size_bytes": b_size,
                    "inodes": inodes,
                    "truncated_scan": truncated,
                    "pinned": pinned_flag,
                    "catalog_view_link": str(link_path) if link_created else "",
                    "last_modified_ns": latest_ns,
                }
            )

    manifest_path = catalog_dir / "legacy_catalog.json"
    manifest_path.write_text(json.dumps({"entries": entries}, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"catalog_dir": str(catalog_dir), "manifest": str(manifest_path), "entries": entries}


def _partial_head_tail_hash(path: Path, size: int) -> str:
    """Fast 64 KB head + 64 KB tail pre-filter so distinct multi-GB files never trigger full-file reads."""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        if size <= 131072:
            h.update(fh.read())
        else:
            h.update(fh.read(65536))
            fh.seek(max(0, size - 65536))
            h.update(fh.read(65536))
    return h.hexdigest()


def _full_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(1048576)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _select_checkpoints_to_thin_in_dir(ckpt_files: list[Path]) -> tuple[list[Path], list[Path]]:
    """Thin intermediate epoch/step checkpoints within ONE run directory, skipping sharded model weights."""
    eligible: list[Path] = []
    always_keep: list[Path] = []
    for p in ckpt_files:
        if _SHARD_WEIGHT_RE.search(p.name):
            always_keep.append(p)
        elif _STEP_CKPT_NAME_RE.match(p.stem):
            eligible.append(p)
        else:
            always_keep.append(p)

    if len(eligible) <= 2:
        return always_keep + eligible, []

    sorted_by_mtime = sorted(eligible, key=lambda p: p.stat(follow_symlinks=False).st_mtime_ns)
    newest = sorted_by_mtime[-1]
    keep = list(always_keep)
    thin: list[Path] = []
    for p in sorted_by_mtime:
        low = p.stem.lower()
        if p == newest or "best" in low or "last" in low or "final" in low:
            keep.append(p)
        else:
            thin.append(p)
    return keep, thin


def build_cleanup_plan(
    roots: list[Path],
    archive_dir: Path,
    squeue_workdirs: list[str] | None = None,
    cold_days: float = 14.0,
    min_pack_inodes: int = 20,
    min_duplicate_bytes: int = 1024 * 1024,
) -> CleanupPlan:
    """Scan directories fail-closed and generate the 4-tier plain-language cleanup & compression plan."""
    archive_dir = archive_dir.resolve()
    archive_dir.mkdir(parents=True, exist_ok=True)
    unique_roots = list(dict.fromkeys(r.resolve() for r in roots if r.is_dir()))
    pinned, sched_failed = discover_pinned_paths(
        unique_roots,
        squeue_workdirs=squeue_workdirs,
        recent_days=min(7.0, cold_days / 2.0),
    )
    now = time.time()
    cold_cutoff_ns = int((now - cold_days * 86400.0) * 1e9)

    items: list[CleanupItem] = []
    counter = 0
    seen_top_dirs: set[Path] = set()
    seen_file_identities: set[tuple[int, int] | Path] = set()
    size_buckets: dict[int, list[Path]] = {}

    def _next_id(prefix: str) -> str:
        nonlocal counter
        counter += 1
        return f"{prefix}-{counter:03d}"

    def _register_dup_candidate(fp: Path, fst: os.stat_result) -> None:
        ident: tuple[int, int] | Path = (fst.st_dev, fst.st_ino) if fst.st_ino else fp.resolve()
        if ident in seen_file_identities:
            return
        seen_file_identities.add(ident)
        size_buckets.setdefault(fst.st_size, []).append(fp.resolve())

    # Tier 4 first: flag dirty/unpushed Git repos on roots (and Tier 1 inactive old tool binaries in $HOME)
    seen_dirty: set[Path] = set()
    for root in unique_roots:
        for stale_bin in find_stale_home_tool_versions(root):
            try:
                bst = stale_bin.stat(follow_symlinks=False)
                items.append(
                    CleanupItem(
                        item_id=_next_id("T1"),
                        tier=1,
                        category="stale_cli_binary",
                        target_path=str(stale_bin.resolve()),
                        bytes_saved=bst.st_size,
                        inodes_saved=1,
                        why_safe_zh="已淘汰的旧版 CLI 单体可执行文件（当前启动软链接指向更新版本，保留新版不受任何影响）。",
                        undo_hint_zh="14 天内可随时 `foundry storage undo` 从后悔箱原样恢复。",
                        expected_mtime_ns=bst.st_mtime_ns,
                    )
                )
            except OSError:
                pass
        for dirty_desc in find_dirty_or_unpushed_git_repos(root):
            rp = Path(dirty_desc.split(" (", 1)[0]).resolve()
            if rp in seen_dirty:
                continue
            seen_dirty.add(rp)
            b_sz, ino, mt, _ = _subtree_stats(rp, max_files=20000)
            items.append(
                CleanupItem(
                    item_id=_next_id("T4"),
                    tier=4,
                    category="unbacked_git_repo",
                    target_path=str(rp),
                    bytes_saved=b_sz,
                    inodes_saved=ino,
                    why_safe_zh=f"高危保护提醒（绝不自动删除）：{dirty_desc} 位于无备份区，请尽快提交并 `git push`！",
                    undo_hint_zh="系统已自动上锁保护，不会对该目录做任何清理。",
                    expected_mtime_ns=mt,
                )
            )

    for root in unique_roots:
        try:
            top_entries = sorted(os.scandir(root), key=lambda e: e.name)
        except OSError:
            continue

        for entry in top_entries:
            if entry.is_symlink():
                continue
            p = Path(entry.path).resolve()
            # Never scan Foundry's own archive/quarantine/catalog trees or parents of archive_dir!
            if (
                p == archive_dir
                or p in archive_dir.parents
                or archive_dir in p.parents
                or p.name in _FOUNDRY_RESERVED_NAMES
            ):
                continue

            if entry.is_file(follow_symlinks=False):
                if not sched_failed and not _is_pinned(p, pinned):
                    try:
                        fst = entry.stat(follow_symlinks=False)
                        if fst.st_size >= min_duplicate_bytes:
                            _register_dup_candidate(p, fst)
                    except OSError:
                        pass
                continue

            if p in seen_top_dirs or p in seen_dirty:
                continue
            seen_top_dirs.add(p)

            cls = classify_legacy_directory(p)
            b_sz, ino, latest_ns, truncated = _subtree_stats(p, max_files=100000)

            # CRITICAL P0 FIX: Check active-job / dirty-git / truncated pins BEFORE Tier 1!
            if sched_failed or truncated or _is_pinned(p, pinned):
                reason_zh = (
                    "目录文件数超单次扫描上限，为防误判已自动上锁保护。"
                    if truncated
                    else "正在被活跃任务/脚本引用或近期刚修改过，系统已自动上锁保护。"
                )
                items.append(
                    CleanupItem(
                        item_id=_next_id("T4"),
                        tier=4,
                        category="active_or_pinned",
                        target_path=str(p),
                        bytes_saved=b_sz,
                        inodes_saved=ino,
                        why_safe_zh=reason_zh,
                        undo_hint_zh="已锁定保护，不执行任何删除或移动。",
                        expected_mtime_ns=latest_ns,
                    )
                )
                continue

            # Tier 1: Dedicated recognized package/compiler caches ONLY (quarantined by default for safety!)
            if cls == "cache" and b_sz > 0:
                items.append(
                    CleanupItem(
                        item_id=_next_id("T1"),
                        tier=1,
                        category="rebuildable_cache",
                        target_path=str(p),
                        bytes_saved=b_sz,
                        inodes_saved=ino,
                        why_safe_zh="专用安装包/编译缓存目录（下次运行工具会自动重新生成；默认先移入后悔箱确保万无一失）。",
                        undo_hint_zh="14 天内可随时 `foundry storage undo` 还原（或工具自动重新下载）。",
                        expected_mtime_ns=latest_ns,
                    )
                )
                continue

            # Tier 2: Cold environment or many-small-file folder -> pack into 1 collision-free `.sqfs` or `.tar.zst`
            if latest_ns <= cold_cutoff_ns and ino >= min_pack_inodes and cls in (
                "environment",
                "logs_or_runs",
                "legacy_folder",
            ):
                use_sqfs = (
                    cls == "environment"
                    and shutil.which("mksquashfs") is not None
                    and shutil.which("unsquashfs") is not None
                )
                ext = ".sqfs" if use_sqfs else (".tar.zst" if (shutil.which("tar") and shutil.which("zstd")) else ".tar.gz")
                item_id = _next_id("T2")
                est_saved_bytes = int(b_sz * 0.45)
                items.append(
                    CleanupItem(
                        item_id=item_id,
                        tier=2,
                        category=f"pack_{cls}",
                        target_path=str(p),
                        bytes_saved=est_saved_bytes,
                        inodes_saved=max(0, ino - 1),
                        why_safe_zh=(
                            f"闲置超 {int(cold_days)} 天的碎文件大户（共 {ino:,} 个文件）："
                            f"先完整打包并校验为单个归档文件（100% 不丢数据），验证可完整读取后才清理原碎文件，瞬间腾出 {max(0, ino - 1):,} 个文件额度。"
                        ),
                        undo_hint_zh="随时可用 `foundry storage undo` 或 `foundry storage unpack` 原样解包恢复。",
                        archive_target=ext,  # Final collision-free path assigned once plan_id is computed below
                        expected_mtime_ns=latest_ns,
                    )
                )
                continue

            # Tier 3: Per-directory checkpoint thinning (never pooling across sub-runs, skipping sharded weights!)
            ckpts_by_parent: dict[Path, list[Path]] = {}
            try:
                for root_s, _dirs, files in os.walk(p, followlinks=False):
                    rp_s = Path(root_s)
                    for fn in files:
                        fp = rp_s / fn
                        if fp.is_symlink():
                            continue
                        try:
                            fst = fp.stat(follow_symlinks=False)
                        except OSError:
                            continue
                        if fp.suffix.lower() in _CHECKPOINT_EXTS:
                            ckpts_by_parent.setdefault(rp_s, []).append(fp)
                        elif fst.st_size >= min_duplicate_bytes:
                            _register_dup_candidate(fp, fst)
            except OSError:
                pass

            for _parent_dir, dir_ckpts in sorted(ckpts_by_parent.items(), key=lambda kv: str(kv[0])):
                keep_ckpts, thin_ckpts = _select_checkpoints_to_thin_in_dir(dir_ckpts)
                if not thin_ckpts:
                    continue
                keep_names = [k.name for k in keep_ckpts]
                for tc in thin_ckpts:
                    tst = tc.stat(follow_symlinks=False)
                    items.append(
                        CleanupItem(
                            item_id=_next_id("T3"),
                            tier=3,
                            category="intermediate_checkpoint",
                            target_path=str(tc.resolve()),
                            bytes_saved=tst.st_size,
                            inodes_saved=1,
                            why_safe_zh=(
                                f"同一训练目录内的中间过程冗余权重：已完整保留同目录最优、最新及分片权重（{', '.join(keep_names)}）。"
                            ),
                            undo_hint_zh="默认移入 14 天隔离后悔箱，随时可一键 `foundry storage undo` 无损还原。",
                            expected_mtime_ns=tst.st_mtime_ns,
                            keep_siblings=[str(k.resolve()) for k in keep_ckpts],
                        )
                    )

    # Tier 3 two-stage duplicate detection (size -> 64KB head+tail hash -> full SHA-256)
    for f_size, paths in size_buckets.items():
        if len(paths) < 2:
            continue
        by_partial: dict[str, list[Path]] = {}
        for fp in sorted(paths, key=str):
            try:
                ph = _partial_head_tail_hash(fp, f_size)
                by_partial.setdefault(ph, []).append(fp)
            except OSError:
                continue
        for candidates in by_partial.values():
            if len(candidates) < 2:
                continue
            by_full: dict[str, list[Path]] = {}
            for fp in candidates:
                try:
                    by_full.setdefault(_full_sha256(fp), []).append(fp)
                except OSError:
                    continue
            for full_sha, identical in by_full.items():
                if len(identical) < 2:
                    continue
                canonical = identical[0]
                for dup in identical[1:]:
                    dst = dup.stat(follow_symlinks=False)
                    items.append(
                        CleanupItem(
                            item_id=_next_id("T3"),
                            tier=3,
                            category="exact_duplicate",
                            target_path=str(dup),
                            bytes_saved=dst.st_size,
                            inodes_saved=1,
                            why_safe_zh=f"SHA-256 逐字节比对 100% 重复的大文件，已在 `{canonical}` 完整保留真身。",
                            undo_hint_zh="默认移入 14 天隔离后悔箱（或随时从保留的真身文件恢复）。",
                            canonical_copy=str(canonical),
                            content_sha256=full_sha,
                            expected_mtime_ns=dst.st_mtime_ns,
                        )
                    )

    root_strs = [str(r) for r in unique_roots]
    plan_id = CleanupPlan.compute_plan_id(root_strs, items)
    for item in items:
        if item.tier == 2 and item.archive_target.startswith("."):
            ext = item.archive_target
            src_name = Path(item.target_path).name
            item.archive_target = str(archive_dir / f"{plan_id}__{item.item_id}__{src_name}{ext}")

    return CleanupPlan(
        plan_id=plan_id,
        created_at=now,
        roots=root_strs,
        pinned_paths=[str(p) for p in sorted(pinned, key=str)],
        items=items,
    )


def format_cleanup_plan_zh(plan: CleanupPlan, plan_file_hint: str = "") -> str:
    """Render a crystal-clear plain-Chinese 4-tier recommendation card for the PI."""
    gb = plan.total_bytes_saved / (1024.0 ** 3)
    target_arg = plan_file_hint or plan.plan_id
    lines = [
        f"# 超算空间与文件数瘦身建议单（编号：`{plan.plan_id}`）",
        f"- **预计可释放总空间**：`{gb:.2f} GB` | **预计可减少文件数（Inodes）**：`{plan.total_inodes_saved:,}` 个",
        "",
    ]
    tier_titles = {
        1: "🟢 第一档：专用缓存目录（一键清，支持后悔箱或自动重下）",
        2: "🔵 第二档：“碎文件炸弹”压成单文件（一字节不丢，专治文件数量爆表）",
        3: "🟡 第三档：重复文件去重 & 中间过程权重瘦身（保留最优+最后，带 14 天后悔箱）",
        4: "🔒 第四档：高危保护报警区（系统已自动上锁，绝不动手删，请留意备份提醒）",
    }
    for tier in (1, 2, 3, 4):
        sub = [i for i in plan.items if i.tier == tier]
        lines.append(f"## {tier_titles[tier]}（共 {len(sub)} 项）")
        if not sub:
            lines.append("- 当前无此类项目。")
            lines.append("")
            continue
        for item in sub:
            mb = item.bytes_saved / (1024.0 ** 2)
            lines.append(
                f"- **[{item.item_id}]** `{item.target_path}` "
                f"（约 `{mb:.1f} MB` / `{item.inodes_saved:,}` 个文件）\n"
                f"  - **说明**：{item.why_safe_zh}\n"
                f"  - **后悔保障**：{item.undo_hint_zh}"
            )
        lines.append("")
    lines.append(
        f"> 确认执行命令：`arsenal storage apply {target_arg} --tiers 1,2,3 --approve` "
        f"（后悔一键还原：`arsenal storage undo {plan.plan_id}`）"
    )
    return "\n".join(lines)


def _create_verified_archive(src_dir: Path, archive_path: Path, expected_inodes: int) -> None:
    """Pack `src_dir` into a brand-new `.sqfs`, `.tar.zst`, or `.tar.gz` and verify member listing before deleting originals."""
    if archive_path.exists():
        raise FileExistsError(f"Refusing to overwrite existing archive: {archive_path}")
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    name = archive_path.name

    if name.endswith(".sqfs") and shutil.which("mksquashfs") and shutil.which("unsquashfs"):
        subprocess.run(
            ["mksquashfs", str(src_dir), str(archive_path), "-noappend", "-comp", "zstd"],
            check=True,
            capture_output=True,
        )
        listing = subprocess.run(
            ["unsquashfs", "-l", str(archive_path)],
            check=True,
            capture_output=True,
            text=True,
        )
        listed_lines = [ln for ln in listing.stdout.splitlines() if ln.strip().startswith("squashfs-root")]
        if len(listed_lines) < max(1, expected_inodes - 1):
            raise RuntimeError(f"SquashFS member count mismatch ({len(listed_lines)} < {expected_inodes})")
        return

    if name.endswith(".tar.zst") and shutil.which("tar") and shutil.which("zstd"):
        subprocess.run(
            ["tar", "--zstd", "-cf", str(archive_path), "-C", str(src_dir.parent), src_dir.name],
            check=True,
            capture_output=True,
        )
        verify = subprocess.run(
            ["tar", "--zstd", "-tf", str(archive_path)],
            check=True,
            capture_output=True,
            text=True,
        )
        members = [ln for ln in verify.stdout.splitlines() if ln.strip()]
        if len(members) < max(1, expected_inodes):
            raise RuntimeError(f"tar.zst member count mismatch ({len(members)} < {expected_inodes})")
        return

    with tarfile.open(archive_path, "w:gz") as tf:
        tf.add(src_dir, arcname=src_dir.name, recursive=True)
    with tarfile.open(archive_path, "r:gz") as tf_check:
        members_list = tf_check.getnames()
    if len(members_list) < max(1, expected_inodes):
        raise RuntimeError(f"tar.gz member count mismatch ({len(members_list)} < {expected_inodes})")


def _safe_extract_tar(archive_path: Path, dest_parent: Path) -> None:
    """Path-traversal-safe tar extraction across Python 3.10–3.13 (blocks `..`, absolute paths, and unsafe links)."""
    dest_resolved = dest_parent.resolve()
    with tarfile.open(archive_path, "r:*") as tf:
        for member in tf.getmembers():
            if member.name.startswith("/") or member.name.startswith("\\"):
                raise ValueError(f"Unsafe absolute path in archive: {member.name}")
            target = (dest_resolved / member.name).resolve()
            if target != dest_resolved and dest_resolved not in target.parents:
                raise ValueError(f"Path traversal blocked in archive member: {member.name}")
            if member.issym() or member.islnk():
                link_dest = (target.parent / member.linkname).resolve()
                if link_dest != dest_resolved and dest_resolved not in link_dest.parents:
                    raise ValueError(f"External link blocked in archive member: {member.name}")
        if hasattr(tarfile, "data_filter"):
            tf.extractall(path=dest_resolved, filter="data")
        else:  # pragma: no cover - Python <3.11.4
            tf.extractall(path=dest_resolved)


def unpack_single_archive(archive_path: Path, dest_dir: Path) -> str:
    """Unpack a Tier-2 `.sqfs`, `.tar.zst`, or `.tar.gz` archive safely into `dest_dir`."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    name = archive_path.name
    if name.endswith(".sqfs"):
        if not shutil.which("unsquashfs"):
            raise RuntimeError("`unsquashfs` is required to unpack `.sqfs` archives.")
        out_sub = dest_dir / archive_path.stem.split("__")[-1]
        subprocess.run(["unsquashfs", "-d", str(out_sub), str(archive_path)], check=True, capture_output=True)
        return str(out_sub)
    if name.endswith(".tar.zst"):
        if not shutil.which("tar") or not shutil.which("zstd"):
            raise RuntimeError("`tar` and `zstd` are required to unpack `.tar.zst` archives.")
        listing = subprocess.run(
            ["tar", "--zstd", "-tf", str(archive_path)],
            check=True,
            capture_output=True,
            text=True,
        )
        for ln in listing.stdout.splitlines():
            if ln.startswith("/") or ".." in Path(ln).parts:
                raise ValueError(f"Unsafe path in tar.zst archive: {ln}")
        subprocess.run(["tar", "--zstd", "-xf", str(archive_path), "-C", str(dest_dir)], check=True, capture_output=True)
        return str(dest_dir)
    _safe_extract_tar(archive_path, dest_dir)
    return str(dest_dir)


def _append_journal_record(journal_path: Path, record: dict[str, Any]) -> None:
    """Durably persist an undo journal line with `os.fsync` BEFORE mutating user files."""
    line = json.dumps(record, ensure_ascii=False) + "\n"
    with journal_path.open("a", encoding="utf-8") as fh:
        fh.write(line)
        fh.flush()
        os.fsync(fh.fileno())


def apply_cleanup_plan(
    plan: CleanupPlan,
    quarantine_root: Path,
    tiers: tuple[int, ...] = (1, 2, 3),
    approve: bool = False,
    urgent: bool = False,
) -> dict[str, Any]:
    """Transactionally execute approved cleanup tiers (validates plan digest, root containment, & pre-mutation journal)."""
    plan.verify_integrity()
    allowed_roots = [Path(r).resolve() for r in plan.roots]
    selected = [i for i in plan.items if i.tier in tiers and i.tier in (1, 2, 3)]

    if not approve:
        return {
            "mode": "dry_run",
            "plan_id": plan.plan_id,
            "would_process_count": len(selected),
            "would_save_bytes": sum(i.bytes_saved for i in selected),
            "would_save_inodes": sum(i.inodes_saved for i in selected),
        }

    q_dir = quarantine_root.resolve() / plan.plan_id
    journal_path = q_dir / "undo_journal.jsonl"
    if journal_path.exists():
        raise FileExistsError(
            f"Plan {plan.plan_id} was already executed (`{journal_path}` exists); generate a fresh plan with `advise`."
        )
    q_dir.mkdir(parents=True, exist_ok=True)

    # Re-probe active Slurm pins right before execution!
    live_pinned, sched_failed = discover_pinned_paths(allowed_roots, recent_days=0.0)
    if sched_failed:
        raise RuntimeError("`squeue` scheduler probe failed; aborting cleanup fail-closed to protect active jobs.")

    skipped: list[str] = []
    processed = 0

    for item in selected:
        target = Path(item.target_path)
        if target.is_symlink() or not target.exists():
            skipped.append(f"{item.item_id}: missing or symlink")
            continue
        if not _is_within_any_root(target, allowed_roots):
            raise PermissionError(f"Target `{target}` escapes authorized plan roots!")
        if _is_pinned(target, live_pinned):
            skipped.append(f"{item.item_id}: newly pinned by active job/git")
            continue

        # Re-verify mtime across ALL tiers (including Tier 1!)
        if item.expected_mtime_ns:
            _, cur_ino, cur_ns, cur_trunc = _subtree_stats(target, max_files=120000)
            if cur_trunc or cur_ns > item.expected_mtime_ns:
                skipped.append(f"{item.item_id}: modified after scan")
                continue
        else:
            _, cur_ino, _, _ = _subtree_stats(target, max_files=120000)

        if item.tier == 1:
            if urgent:
                _append_journal_record(
                    journal_path,
                    {"item_id": item.item_id, "action": "urgent_purged_cache", "original": str(target)},
                )
                if target.is_dir():
                    shutil.rmtree(target)
                else:
                    target.unlink()
            else:
                q_dest = q_dir / f"{item.item_id}__{target.name}"
                _append_journal_record(
                    journal_path,
                    {
                        "item_id": item.item_id,
                        "action": "quarantined",
                        "original": str(target),
                        "quarantine_path": str(q_dest),
                    },
                )
                shutil.move(str(target), str(q_dest))
            processed += 1

        elif item.tier == 2:
            arc = Path(item.archive_target)
            _create_verified_archive(target, arc, expected_inodes=cur_ino)
            _append_journal_record(
                journal_path,
                {
                    "item_id": item.item_id,
                    "action": "packed_archive",
                    "original": str(target),
                    "archive": str(arc),
                },
            )
            shutil.rmtree(target)
            processed += 1

        elif item.tier == 3:
            if item.canonical_copy:
                canon = Path(item.canonical_copy)
                if not canon.is_file():
                    skipped.append(f"{item.item_id}: canonical copy missing")
                    continue
                # Re-verify BOTH canonical and duplicate SHA-256 right before removal!
                if not item.content_sha256 or _full_sha256(canon) != item.content_sha256 or _full_sha256(target) != item.content_sha256:
                    skipped.append(f"{item.item_id}: content hash changed since scan")
                    continue
            for sib in item.keep_siblings:
                if not Path(sib).exists():
                    skipped.append(f"{item.item_id}: kept sibling checkpoint missing")
                    break
            else:
                if urgent:
                    _append_journal_record(
                        journal_path,
                        {
                            "item_id": item.item_id,
                            "action": "urgent_deleted",
                            "original": str(target),
                            "canonical_copy": item.canonical_copy,
                        },
                    )
                    target.unlink()
                else:
                    q_dest = q_dir / f"{item.item_id}__{target.name}"
                    _append_journal_record(
                        journal_path,
                        {
                            "item_id": item.item_id,
                            "action": "quarantined",
                            "original": str(target),
                            "quarantine_path": str(q_dest),
                        },
                    )
                    shutil.move(str(target), str(q_dest))
                processed += 1

    return {
        "mode": "executed",
        "plan_id": plan.plan_id,
        "processed_count": processed,
        "skipped": skipped,
        "undo_journal": str(journal_path),
    }


def undo_cleanup_plan(plan_id: str, quarantine_root: Path) -> dict[str, Any]:
    """Restore quarantined files/caches and unpack Tier-2 `.sqfs`/`.tar.zst`/`.tar.gz` archives safely."""
    if not _PLAN_ID_RE.match(plan_id):
        raise ValueError(f"Invalid plan_id: {plan_id!r}")
    journal_path = quarantine_root.resolve() / plan_id / "undo_journal.jsonl"
    if not journal_path.is_file():
        raise FileNotFoundError(f"Undo journal not found for {plan_id}: {journal_path}")

    records = [
        json.loads(line)
        for line in journal_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    restored: list[str] = []
    unrestored: list[str] = []

    for rec in reversed(records):
        act = rec.get("action")
        orig = Path(rec["original"])
        if orig.exists():
            unrestored.append(f"{rec.get('item_id')}: original path already exists ({orig})")
            continue
        if act == "quarantined":
            qp = Path(rec["quarantine_path"])
            if qp.exists():
                orig.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(qp), str(orig))
                restored.append(str(orig))
            else:
                unrestored.append(f"{rec.get('item_id')}: quarantine item missing")
        elif act == "packed_archive":
            arc = Path(rec["archive"])
            if not arc.is_file():
                unrestored.append(f"{rec.get('item_id')}: archive missing ({arc})")
                continue
            orig.parent.mkdir(parents=True, exist_ok=True)
            if arc.name.endswith(".sqfs"):
                if not shutil.which("unsquashfs"):
                    unrestored.append(f"{rec.get('item_id')}: `unsquashfs` unavailable to restore {arc}")
                    continue
                subprocess.run(["unsquashfs", "-d", str(orig), str(arc)], check=True, capture_output=True)
                restored.append(str(orig))
            else:
                unpack_single_archive(arc, orig.parent)
                restored.append(str(orig))
        elif act == "urgent_deleted" and rec.get("canonical_copy"):
            canon = Path(rec["canonical_copy"])
            if canon.is_file():
                orig.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(canon, orig)
                restored.append(str(orig))
            else:
                unrestored.append(f"{rec.get('item_id')}: urgent deletion without surviving canonical copy")
        else:
            unrestored.append(f"{rec.get('item_id')}: non-reversible action `{act}`")

    return {"plan_id": plan_id, "restored": restored, "unrestored": unrestored}
