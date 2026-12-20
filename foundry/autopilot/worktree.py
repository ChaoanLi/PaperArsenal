"""Git-backed `autoresearch` worktree state machine, `results.tsv` ledger, and `ARIS` `REVIEW_STATE.json` tracker.

Combines:
- `karpathy/autoresearch` mechanics: isolated Git repository inside `<project>/.foundry/autoresearch_repo/`
  on branch `autoresearch/incumbent` (`git commit` on keep/promote, `git reset --hard` on discard/rollback,
  and tab-separated `<project>/.foundry/results.tsv` logging every `seed`/`keep`/`discard`/`crash` trial),
  without ever touching the user's outer repository or files outside `.foundry/`.
- `ARIS` (`Auto-claude-code-research-in-sleep`) `/auto-review-loop` mechanics: persistent cross-round
  `<project>/.foundry/REVIEW_STATE.json` tracking numbered weaknesses (`W1..Wk`), per-round `0..10`
  readiness scores, and genuine-fix verification across rounds.
"""

from __future__ import annotations

import difflib
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import time
from typing import Any

from foundry.integrations import locate_active_manuscript_tex
from foundry.ledger.store import FoundryLedger


_TREE_IGNORE_DIRS = {".foundry", ".arsenal", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".git"}
_EDITABLE_SEED_SUFFIXES = {
    ".tex",
    ".ltx",
    ".bib",
    ".bst",
    ".sty",
    ".cls",
    ".py",
    ".r",
    ".jl",
    ".cpp",
    ".h",
    ".hpp",
    ".sh",
    ".toml",
    ".yaml",
    ".yml",
    ".json",
    ".csv",
    ".tsv",
    ".md",
    ".txt",
    ".pdf",
    ".lean",
}
_SEED_EXCLUDE_DIRS = {".foundry", ".arsenal", ".git", "__pycache__", ".pytest_cache", ".venv", "venv", "node_modules", ".mypy_cache"}
_MAX_SEED_FILE_BYTES = 12 * 1024 * 1024
RESULTS_TSV_HEADER = "commit\tepoch_id\taction_type\tmust_fix_count\treview_score\tstatus\tdescription\n"


def compute_original_tree_digest(project_dir: Path) -> str:
    """Compute a deterministic SHA-256 tree digest of all non-`.foundry` user files inside `project_dir`."""
    root = project_dir.resolve()
    h = hashlib.sha256()
    if not root.is_dir():
        return h.hexdigest()
    for fp in sorted(root.rglob("*")):
        try:
            if fp.is_symlink() or not fp.is_file():
                continue
            rel = fp.relative_to(root)
        except (OSError, ValueError):
            continue
        if any(part in _TREE_IGNORE_DIRS or part.startswith(".foundry_") for part in rel.parts):
            continue
        h.update(rel.as_posix().encode("utf-8"))
        h.update(b"\0")
        try:
            with fp.open("rb") as fh:
                while True:
                    chunk = fh.read(131072)
                    if not chunk:
                        break
                    h.update(chunk)
        except OSError:
            continue
        h.update(b"\n")
    return h.hexdigest()


def compute_worktree_content_hash(worktree_dir: Path) -> str:
    """Deterministic LF-normalized SHA-256 digest over all regular files in a candidate `worktree/`."""
    root = worktree_dir.resolve()
    h = hashlib.sha256()
    if not root.is_dir():
        return h.hexdigest()
    for fp in sorted(root.rglob("*")):
        if fp.is_symlink() or not fp.is_file():
            continue
        rel = fp.relative_to(root)
        if any(p in {".git", ".foundry", ".arsenal", "__pycache__", ".pytest_cache"} for p in rel.parts):
            continue
        h.update(rel.as_posix().encode("utf-8"))
        h.update(b"\0")
        raw = fp.read_bytes()
        if fp.suffix.lower() in {".tex", ".ltx", ".bib", ".py", ".r", ".jl", ".md", ".json", ".csv", ".toml", ".yaml", ".yml", ".txt", ".lean"}:
            raw = raw.replace(b"\r\n", b"\n")
        h.update(raw)
        h.update(b"\n")
    return h.hexdigest()


def _safe_candidate_path(candidate_root: Path, rel_name: str) -> Path:
    """Enforce canonical `realpath` containment inside `.foundry/candidates/<epoch>/`."""
    base = candidate_root.resolve()
    target = (base / rel_name).resolve()
    if not target.is_relative_to(base):
        raise RuntimeError(f"Sandbox escape blocked: `{rel_name}` resolves outside `{base}`!")
    target.parent.mkdir(parents=True, exist_ok=True)
    return target


def clone_worktree(src_worktree: Path, dst_worktree: Path) -> None:
    """Copy `src_worktree` cleanly into `dst_worktree` (excluding `.git`, `.foundry`, caches, and symlinks)."""
    src = src_worktree.resolve()
    dst = dst_worktree.resolve()
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True, exist_ok=True)
    for fp in sorted(src.rglob("*")):
        if fp.is_symlink() or not fp.is_file():
            continue
        if not fp.resolve().is_relative_to(src):
            continue
        rel = fp.relative_to(src)
        if any(p in {".git", "__pycache__", ".pytest_cache", ".foundry", ".arsenal"} for p in rel.parts):
            continue
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(fp, target)


def _run_git(repo_dir: Path, args: list[str]) -> subprocess.CompletedProcess[str] | None:
    git_bin = shutil.which("git")
    if not git_bin:
        return None
    return subprocess.run(
        [git_bin, "-C", str(repo_dir), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=25,
        check=False,
    )


def _sync_tree_into_git_repo(src_worktree: Path, git_repo: Path) -> None:
    """Mirror `src_worktree` into `git_repo` while preserving `git_repo/.git`."""
    for child in list(git_repo.iterdir()):
        if child.name == ".git":
            continue
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink(missing_ok=True)
    for fp in sorted(src_worktree.rglob("*")):
        if fp.is_symlink() or not fp.is_file():
            continue
        rel = fp.relative_to(src_worktree)
        if any(p in {".git", ".foundry", ".arsenal", "__pycache__", ".pytest_cache"} for p in rel.parts):
            continue
        dst = git_repo / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(fp, dst)


class AutoresearchGitRepo:
    """`karpathy/autoresearch`-style isolated Git state machine inside `<project>/.foundry/autoresearch_repo/`."""

    def __init__(self, project_dir: Path) -> None:
        self.project_dir = project_dir.resolve()
        self.repo_dir = self.project_dir / ".foundry" / "autoresearch_repo"

    def ensure_initialized(self, seed_worktree: Path) -> str:
        """Initialize `autoresearch/incumbent` branch & `v0_seed` tag from `seed_worktree` if not yet present."""
        self.repo_dir.mkdir(parents=True, exist_ok=True)
        if not (self.repo_dir / ".git").exists():
            _sync_tree_into_git_repo(seed_worktree, self.repo_dir)
            if _run_git(self.repo_dir, ["init"]) is not None:
                _run_git(self.repo_dir, ["config", "user.name", "foundry-autoresearch"])
                _run_git(self.repo_dir, ["config", "user.email", "autoresearch@foundry.local"])
                _run_git(self.repo_dir, ["checkout", "-B", "autoresearch/incumbent"])
                _run_git(self.repo_dir, ["add", "-A"])
                _run_git(self.repo_dir, ["commit", "--allow-empty", "-m", "seed(epoch_000_v0): immutable baseline"])
                _run_git(self.repo_dir, ["tag", "-f", "v0_seed"])
        return self.head_short_sha(fallback_dir=seed_worktree)

    def head_short_sha(self, fallback_dir: Path | None = None) -> str:
        if (self.repo_dir / ".git").exists():
            pr = _run_git(self.repo_dir, ["rev-parse", "--short=7", "HEAD"])
            if pr is not None and pr.returncode == 0 and pr.stdout.strip():
                return pr.stdout.strip()
        target = fallback_dir or self.repo_dir
        return compute_worktree_content_hash(target)[:7]

    def keep_commit(self, promoted_worktree: Path, epoch_id: str, summary: str) -> str:
        """Commit a promoted candidate onto `autoresearch/incumbent` (`keep` in `karpathy/autoresearch`)."""
        self.ensure_initialized(promoted_worktree)
        _sync_tree_into_git_repo(promoted_worktree, self.repo_dir)
        if (self.repo_dir / ".git").exists():
            _run_git(self.repo_dir, ["add", "-A"])
            clean_msg = re.sub(r"[\r\n\t]+", " ", summary).strip()[:160]
            _run_git(self.repo_dir, ["commit", "--allow-empty", "-m", f"keep({epoch_id}): {clean_msg}"])
            safe_tag = re.sub(r"[^A-Za-z0-9._-]+", "_", epoch_id)
            _run_git(self.repo_dir, ["tag", "-f", safe_tag])
        return self.head_short_sha(fallback_dir=promoted_worktree)

    def discard_reset(self) -> str:
        """Hard-reset any unpromoted edits back to `autoresearch/incumbent` HEAD (`discard` in `karpathy/autoresearch`)."""
        if (self.repo_dir / ".git").exists():
            _run_git(self.repo_dir, ["reset", "--hard", "HEAD"])
            _run_git(self.repo_dir, ["clean", "-fdx"])
        return self.head_short_sha()


def append_autoresearch_result_tsv(
    project_dir: Path,
    *,
    commit_sha: str,
    epoch_id: str,
    action_type: str,
    must_fix_count: int,
    review_score: float,
    status: str,
    description: str,
) -> Path:
    """Append a row to `<project>/.foundry/results.tsv` following `karpathy/autoresearch` convention."""
    tsv_path = project_dir.resolve() / ".foundry" / "results.tsv"
    tsv_path.parent.mkdir(parents=True, exist_ok=True)
    if not tsv_path.is_file():
        tsv_path.write_text(RESULTS_TSV_HEADER, encoding="utf-8", newline="\n")
    clean_desc = re.sub(r"[\t\r\n]+", " ", description).strip()[:240]
    row = f"{commit_sha[:12]}\t{epoch_id}\t{action_type}\t{int(must_fix_count)}\t{review_score:.2f}\t{status}\t{clean_desc}\n"
    with tsv_path.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(row)
    return tsv_path


def read_autoresearch_results_tsv(project_dir: Path) -> list[dict[str, Any]]:
    """Parse `<project>/.foundry/results.tsv` into structured dictionaries."""
    tsv_path = project_dir.resolve() / ".foundry" / "results.tsv"
    if not tsv_path.is_file():
        return []
    lines = tsv_path.read_text(encoding="utf-8", errors="replace").splitlines()
    if len(lines) <= 1:
        return []
    rows: list[dict[str, Any]] = []
    for ln in lines[1:]:
        parts = ln.split("\t")
        if len(parts) < 7:
            continue
        rows.append(
            {
                "commit": parts[0],
                "epoch_id": parts[1],
                "action_type": parts[2],
                "must_fix_count": int(parts[3]),
                "review_score": float(parts[4]),
                "status": parts[5],
                "description": parts[6],
            }
        )
    return rows


def load_aris_review_state(project_dir: Path) -> dict[str, Any]:
    """Load `<project>/.foundry/REVIEW_STATE.json` (`ARIS` cross-round persistent weakness ledger)."""
    fp = project_dir.resolve() / ".foundry" / "REVIEW_STATE.json"
    if fp.is_file():
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("weaknesses"), list):
                return data
        except (OSError, json.JSONDecodeError):
            pass
    return {
        "schema_version": "foundry.aris_review_state/2.0",
        "round": 0,
        "latest_score": 0.0,
        "score_history": [],
        "positive_consensus": False,
        "weaknesses": [],
    }


def save_aris_review_state(project_dir: Path, state: dict[str, Any]) -> Path:
    fp = project_dir.resolve() / ".foundry" / "REVIEW_STATE.json"
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return fp


def update_aris_review_state(
    project_dir: Path,
    *,
    new_weaknesses: list[dict[str, Any]] | None = None,
    resolved_descriptions_or_ids: list[str] | None = None,
    round_score: float | None = None,
    positive_consensus: bool | None = None,
    resolved_epoch_id: str = "",
) -> dict[str, Any]:
    """Merge newly discovered `W1..Wk` reviewer weaknesses and mark genuinely verified fixes as `FIXED`."""
    state = load_aris_review_state(project_dir)
    weaknesses: list[dict[str, Any]] = list(state.get("weaknesses") or [])
    existing_by_desc = {str(w.get("description", "")).strip().lower(): w for w in weaknesses}

    for res_key in resolved_descriptions_or_ids or []:
        rk = res_key.strip().lower()
        for w in weaknesses:
            if str(w.get("id", "")).lower() == rk or str(w.get("anchor", "")).lower() == rk or str(w.get("description", "")).strip().lower() == rk:
                w["status"] = "FIXED"
                if resolved_epoch_id:
                    w["resolved_in_epoch"] = resolved_epoch_id

    for nw in new_weaknesses or []:
        desc = str(nw.get("description") or nw.get("problem_statement") or "").strip()
        if not desc:
            continue
        d_key = desc.lower()
        if d_key in existing_by_desc:
            continue
        next_idx = len(weaknesses) + 1
        entry = {
            "id": f"W{next_idx}",
            "severity": str(nw.get("severity", "major" if int(nw.get("tier", 2)) <= 2 else "minor")),
            "action_type": str(nw.get("action_type", "REVISE_PROSE_CLAIM")),
            "anchor": str(nw.get("anchor_locator") or nw.get("anchor") or f"W{next_idx}"),
            "description": desc,
            "status": "OPEN",
            "resolved_in_epoch": "",
        }
        weaknesses.append(entry)
        existing_by_desc[d_key] = entry

    if round_score is not None:
        state["round"] = int(state.get("round", 0)) + 1
        state["latest_score"] = round(float(round_score), 2)
        hist = list(state.get("score_history") or [])
        hist.append({"round": state["round"], "score": state["latest_score"]})
        state["score_history"] = hist[-30:]

    if positive_consensus is not None:
        state["positive_consensus"] = bool(positive_consensus)
    state["weaknesses"] = weaknesses
    save_aris_review_state(project_dir, state)
    return state


def ensure_incumbent_seeded(
    ledger: FoundryLedger,
    project_id: str,
    project_dir: Path,
) -> dict[str, str]:
    """Create immutable `epoch_000_v0` candidate worktree, initialize `AutoresearchGitRepo`, and log `seed` in `results.tsv`."""
    p_dir = project_dir.resolve()
    seed_epoch = "epoch_000_v0"
    seed_wt = p_dir / ".foundry" / "candidates" / seed_epoch / "worktree"

    first_time = not seed_wt.is_dir()
    if first_time:
        seed_wt.mkdir(parents=True, exist_ok=True)
        for fp in sorted(p_dir.rglob("*")):
            if fp.is_symlink() or not fp.is_file():
                continue
            try:
                if not fp.resolve().is_relative_to(p_dir):
                    continue
                rel = fp.relative_to(p_dir)
            except (OSError, ValueError):
                continue
            if any(part in _SEED_EXCLUDE_DIRS or part.startswith(".foundry_") for part in rel.parts):
                continue
            if fp.suffix.lower() not in _EDITABLE_SEED_SUFFIXES and fp.name not in {"LICENSE", "Makefile", "lean-toolchain"}:
                continue
            if fp.stat().st_size > _MAX_SEED_FILE_BYTES:
                continue
            dst = seed_wt / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(fp, dst)

    git_mgr = AutoresearchGitRepo(p_dir)
    commit_sha = git_mgr.ensure_initialized(seed_wt)
    if not (p_dir / ".foundry" / "results.tsv").is_file():
        append_autoresearch_result_tsv(
            p_dir,
            commit_sha=commit_sha,
            epoch_id=seed_epoch,
            action_type="SEED_BASELINE",
            must_fix_count=0,
            review_score=0.0,
            status="seed",
            description="Immutable v0 baseline worktree seeded",
        )

    seed_sha = compute_worktree_content_hash(seed_wt)
    return ledger.seed_or_get_incumbent_pointer(
        project_id=project_id,
        seed_epoch_id=seed_epoch,
        seed_content_sha256=seed_sha,
        worktree_dir=str(seed_wt),
    )


def locate_worktree_main_tex(worktree_dir: Path) -> Path | None:
    """Locate the primary active manuscript `.tex` inside `worktree_dir` using generic layout rules."""
    _p_dir, _paper_dir, main_tex = locate_active_manuscript_tex(worktree_dir)
    return main_tex


def read_combined_worktree_tex(worktree_dir: Path) -> str:
    m_tex = locate_worktree_main_tex(worktree_dir)
    if m_tex is None:
        return ""
    from foundry.canon.tex_fingerprint import _select_main_virtual_tex, flatten_virtual_tex, load_virtual_tex_tree_from_path

    try:
        vt = load_virtual_tex_tree_from_path(m_tex)
        vf = vt.get("files") or {}
        mk = _select_main_virtual_tex(vf, vt.get("preferred_main"))
        if mk:
            return flatten_virtual_tex(vf, mk)
    except Exception:
        pass
    return m_tex.read_text(encoding="utf-8", errors="ignore")


def check_latex_structural_balance(tex_source: str) -> dict[str, Any]:
    """Verify non-comment LaTeX `{...}` brace balance and `\\begin{env}`/`\\end{env}` nesting."""
    clean_lines = [re.sub(r"(?<!\\)%.*", "", ln) for ln in tex_source.splitlines()]
    clean = "\n".join(clean_lines)

    depth = 0
    i = 0
    while i < len(clean):
        ch = clean[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return {"balanced": False, "reason": "Unmatched closing `}` brace in LaTeX source."}
        i += 1
    if depth != 0:
        return {"balanced": False, "reason": f"Unclosed `{{` brace(s) in LaTeX source (net depth={depth})."}

    env_stack: list[str] = []
    for m in re.finditer(r"\\(?P<kind>begin|end)\s*\{\s*(?P<env>[A-Za-z0-9*]+)\s*\}", clean):
        kind = m.group("kind")
        env = m.group("env")
        if kind == "begin":
            env_stack.append(env)
        else:
            if not env_stack or env_stack[-1] != env:
                top = env_stack[-1] if env_stack else "(empty)"
                return {"balanced": False, "reason": f"Mismatched `\\end{{{env}}}` against open `{top}`."}
            env_stack.pop()
    if env_stack:
        return {"balanced": False, "reason": f"Unclosed LaTeX environment(s): {env_stack}"}
    return {"balanced": True, "reason": ""}


def check_all_worktree_tex_balance(worktree_dir: Path) -> dict[str, Any]:
    """Verify LaTeX structural balance across every `.tex`/`.ltx` file inside `worktree_dir`."""
    for fp in sorted(worktree_dir.rglob("*")):
        if not fp.is_file() or fp.suffix.lower() not in {".tex", ".ltx"}:
            continue
        if any(p in {".git", ".foundry", "__pycache__"} for p in fp.relative_to(worktree_dir).parts):
            continue
        bal = check_latex_structural_balance(fp.read_text(encoding="utf-8", errors="replace"))
        if not bal["balanced"]:
            return {"balanced": False, "reason": f"LaTeX balance check failed on `{fp.name}`: {bal['reason']}"}
    return {"balanced": True, "reason": ""}


def apply_atomic_patch_set(worktree_dir: Path, patches: list[dict[str, Any]]) -> dict[str, Any]:
    """Atomically apply a multi-file patch set inside `worktree_dir` (exact single-match anchors or new sandboxed file)."""
    wt = worktree_dir.resolve()
    if not patches:
        return {"applied": False, "reason": "Empty patch list.", "touched_files": []}

    staged_writes: dict[Path, str] = {}
    touched: list[str] = []

    for idx, p in enumerate(patches, start=1):
        rel_raw = str(p.get("file", "")).strip().replace("\\", "/")
        if not rel_raw or rel_raw.startswith("/") or ".." in Path(rel_raw).parts:
            return {"applied": False, "reason": f"Patch #{idx} has invalid relative path `{rel_raw}`.", "touched_files": []}
        target = (wt / rel_raw).resolve()
        if not target.is_relative_to(wt):
            return {"applied": False, "reason": f"Patch #{idx} escapes worktree: `{rel_raw}`.", "touched_files": []}

        mode = str(p.get("mode", "replace")).lower()
        if mode == "write_full":
            content = str(p.get("content", ""))
            if not content.strip():
                return {"applied": False, "reason": f"Patch #{idx} `write_full` has empty content.", "touched_files": []}
            staged_writes[target] = content
            touched.append(rel_raw)
            continue

        if target in staged_writes:
            cur_text = staged_writes[target]
        elif target.is_file():
            cur_text = target.read_text(encoding="utf-8", errors="replace")
        else:
            return {"applied": False, "reason": f"Patch #{idx} target file `{rel_raw}` not found.", "touched_files": []}

        find_str = str(p.get("find", ""))
        rep_str = str(p.get("replace", ""))
        if not find_str:
            return {"applied": False, "reason": f"Patch #{idx} missing `find` anchor.", "touched_files": []}

        cnt = cur_text.count(find_str)
        if cnt == 0:
            norm_cur = cur_text.replace("\r\n", "\n")
            norm_find = find_str.replace("\r\n", "\n")
            cnt_norm = norm_cur.count(norm_find)
            if cnt_norm != 1:
                return {
                    "applied": False,
                    "reason": f"Patch #{idx} anchor matched {cnt_norm} times in `{rel_raw}` (must match exactly once).",
                    "touched_files": [],
                }
            staged_writes[target] = norm_cur.replace(norm_find, rep_str.replace("\r\n", "\n"), 1)
        elif cnt > 1:
            return {
                "applied": False,
                "reason": f"Patch #{idx} anchor is ambiguous ({cnt} occurrences in `{rel_raw}`); include more surrounding lines.",
                "touched_files": [],
            }
        else:
            staged_writes[target] = cur_text.replace(find_str, rep_str, 1)
        if rel_raw not in touched:
            touched.append(rel_raw)

    for fp, new_txt in staged_writes.items():
        if fp.suffix.lower() in {".tex", ".ltx"}:
            bal = check_latex_structural_balance(new_txt)
            if not bal["balanced"]:
                return {"applied": False, "reason": f"LaTeX balance check failed on `{fp.name}`: {bal['reason']}", "touched_files": []}

    for fp, new_txt in staged_writes.items():
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(new_txt, encoding="utf-8", newline="\n")

    return {"applied": True, "reason": "", "touched_files": touched}


def write_incumbent_provenance_and_v0_diff(
    project_dir: Path,
    v0_worktree: Path,
    incumbent_worktree: Path,
    incumbent_epoch_id: str,
    ledger: FoundryLedger,
    project_id: str,
    git_commit_sha: str = "",
) -> dict[str, str]:
    """Emit a reviewable unified diff (`v0 -> current incumbent`) + per-promotion provenance manifest for the PI."""
    reports_dir = project_dir.resolve() / ".foundry" / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    diff_chunks: list[str] = []
    text_exts = {".tex", ".ltx", ".bib", ".py", ".r", ".jl", ".md", ".toml", ".json", ".csv"}
    v0_files = {
        p.relative_to(v0_worktree).as_posix(): p
        for p in sorted(v0_worktree.rglob("*"))
        if p.is_file() and p.suffix.lower() in text_exts and ".git" not in p.parts
    }
    inc_files = {
        p.relative_to(incumbent_worktree).as_posix(): p
        for p in sorted(incumbent_worktree.rglob("*"))
        if p.is_file() and p.suffix.lower() in text_exts and ".git" not in p.parts
    }
    for rel in sorted(set(v0_files) | set(inc_files)):
        a_lines = v0_files[rel].read_text(encoding="utf-8", errors="replace").splitlines(keepends=True) if rel in v0_files else []
        b_lines = inc_files[rel].read_text(encoding="utf-8", errors="replace").splitlines(keepends=True) if rel in inc_files else []
        if a_lines != b_lines:
            diff_chunks.extend(
                difflib.unified_diff(a_lines, b_lines, fromfile=f"v0/{rel}", tofile=f"incumbent({incumbent_epoch_id})/{rel}")
            )

    diff_path = reports_dir / "v0_to_incumbent.diff"
    diff_path.write_text("".join(diff_chunks), encoding="utf-8")

    proj_list = [p for p in ledger.list_projects() if p["project_id"] == project_id]
    proj_obj = proj_list[0] if proj_list else {}
    promoted_epochs = [e for e in (proj_obj.get("epochs") or []) if e.get("verdict") in {"SEED", "PROMOTED"}]

    ptr_payload = {
        "project_id": project_id,
        "incumbent_epoch_id": incumbent_epoch_id,
        "incumbent_content_sha256": compute_worktree_content_hash(incumbent_worktree),
        "autoresearch_git_commit": git_commit_sha,
        "incumbent_worktree": str(incumbent_worktree),
        "v0_worktree": str(v0_worktree),
        "diff_against_v0": str(diff_path),
        "results_tsv": str(project_dir.resolve() / ".foundry" / "results.tsv"),
        "review_state_json": str(project_dir.resolve() / ".foundry" / "REVIEW_STATE.json"),
        "changed_files_count": len(
            [
                r
                for r in (set(v0_files) | set(inc_files))
                if (v0_files[r].read_bytes() if r in v0_files else b"") != (inc_files[r].read_bytes() if r in inc_files else b"")
            ]
        ),
        "promoted_lineage": promoted_epochs,
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    ptr_path = project_dir.resolve() / ".foundry" / "current_incumbent.json"
    ptr_path.write_text(json.dumps(ptr_payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"current_incumbent_json": str(ptr_path), "diff_path": str(diff_path)}
