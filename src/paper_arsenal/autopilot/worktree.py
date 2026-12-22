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

import contextlib
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
from typing import Any

from paper_arsenal.integrations import locate_active_manuscript_tex
from paper_arsenal.ledger.store import FoundryLedger


_TREE_IGNORE_DIRS = {".foundry", ".arsenal", "pdf_inbox", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".git"}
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
_SEED_EXCLUDE_DIRS = {".foundry", ".arsenal", "pdf_inbox", ".git", "__pycache__", ".pytest_cache", ".venv", "venv", "node_modules", ".mypy_cache"}
_MAX_SEED_FILE_BYTES = 12 * 1024 * 1024
RESULTS_TSV_HEADER = "commit\tepoch_id\taction_type\tmust_fix_count\treview_score\tstatus\tdescription\tdraft_sha256\tscore_source\n"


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
        if any(p in {".git", ".foundry", ".arsenal", "pdf_inbox", "__pycache__", ".pytest_cache"} for p in rel.parts):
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
        if any(p in {".git", "__pycache__", ".pytest_cache", ".foundry", ".arsenal", "pdf_inbox"} for p in rel.parts):
            continue
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(fp, target)


_PROMOTION_LOCKS: dict[str, tuple[threading.RLock, list[int]]] = {}
_PROMOTION_LOCKS_GUARD = threading.Lock()


def _get_process_promotion_lock(lock_key: str) -> tuple[threading.RLock, list[int]]:
    with _PROMOTION_LOCKS_GUARD:
        entry = _PROMOTION_LOCKS.get(lock_key)
        if entry is None:
            entry = (threading.RLock(), [0])
            _PROMOTION_LOCKS[lock_key] = entry
        return entry


def _run_git(repo_dir: Path, args: list[str], *, check_rc: bool = False) -> subprocess.CompletedProcess[str] | None:
    git_bin = shutil.which("git")
    if not git_bin:
        return None
    pr = subprocess.run(
        [git_bin, "-C", str(repo_dir), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=25,
        check=False,
    )
    if check_rc and pr.returncode != 0:
        detail = (pr.stderr or pr.stdout or "").strip()[:300]
        raise RuntimeError(f"Git operation {' '.join(args)!r} failed (rc={pr.returncode}): {detail}")
    return pr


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
        if any(p in {".git", ".foundry", ".arsenal", "pdf_inbox", "__pycache__", ".pytest_cache"} for p in rel.parts):
            continue
        dst = git_repo / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(fp, dst)


class AutoresearchGitRepo:
    """`karpathy/autoresearch`-style isolated Git state machine inside `<project>/.foundry/autoresearch_repo/`."""

    def __init__(self, project_dir: Path) -> None:
        self.project_dir = project_dir.resolve()
        self.repo_dir = self.project_dir / ".foundry" / "autoresearch_repo"
        self.lock_path = self.project_dir / ".foundry" / "promotion.lock"
        self.pending_journal_path = self.project_dir / ".foundry" / "pending_git_promotion.json"

    @contextlib.contextmanager
    def promotion_lock(self):
        """Re-entrant per-project mutex across threads and OS processes (`R17-01`)."""
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock_key = str(self.lock_path.resolve())
        rlock, depth_box = _get_process_promotion_lock(lock_key)
        rlock.acquire()
        fh = None
        os_locked = False
        try:
            if depth_box[0] == 0:
                fh = self.lock_path.open("a+b")
                fh.seek(0, os.SEEK_END)
                if fh.tell() == 0:
                    fh.write(b"0")
                    fh.flush()
                if os.name == "nt":
                    import msvcrt

                    deadline = time.monotonic() + 60.0
                    while True:
                        try:
                            fh.seek(0)
                            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                            os_locked = True
                            break
                        except OSError:
                            if time.monotonic() >= deadline:
                                raise TimeoutError(f"Timed out acquiring project promotion lock `{self.lock_path}`.")
                            time.sleep(0.02)
                else:
                    import fcntl

                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
                    os_locked = True
            depth_box[0] += 1
            yield
        finally:
            depth_box[0] = max(0, depth_box[0] - 1)
            if depth_box[0] == 0 and fh is not None:
                try:
                    if os_locked:
                        if os.name == "nt":
                            import msvcrt

                            fh.seek(0)
                            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                        else:
                            import fcntl

                            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                finally:
                    fh.close()
            rlock.release()

    def write_pending_promotion(
        self,
        *,
        trial_epoch_id: str,
        prev_git_full_sha: str,
        expected_parent_epoch_id: str,
    ) -> None:
        self.pending_journal_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "trial_epoch_id": trial_epoch_id,
            "prev_git_full_sha": prev_git_full_sha,
            "expected_parent_epoch_id": expected_parent_epoch_id,
            "recorded_at": time.time(),
        }
        tmp_p = self.pending_journal_path.with_suffix(".json.tmp")
        tmp_p.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
        tmp_p.replace(self.pending_journal_path)

    def read_pending_promotion(self) -> dict[str, Any] | None:
        if not self.pending_journal_path.is_file():
            return None
        try:
            obj = json.loads(self.pending_journal_path.read_text(encoding="utf-8"))
            return obj if isinstance(obj, dict) else None
        except (OSError, json.JSONDecodeError):
            return None

    def clear_pending_promotion(self) -> None:
        try:
            self.pending_journal_path.unlink(missing_ok=True)
        except OSError:
            pass

    def _rev_parse(self, ref: str) -> str:
        if (self.repo_dir / ".git").exists():
            pr = _run_git(self.repo_dir, ["rev-parse", "--verify", "--quiet", ref], check_rc=False)
            if pr is not None and pr.returncode == 0 and pr.stdout.strip():
                return pr.stdout.strip()
        return ""

    def ensure_initialized(self, seed_worktree: Path) -> str:
        """Initialize `autoresearch/incumbent` branch & `v0_seed` tag from `seed_worktree` if not yet present."""
        with self.promotion_lock():
            self.repo_dir.mkdir(parents=True, exist_ok=True)
            if not (self.repo_dir / ".git").exists():
                _sync_tree_into_git_repo(seed_worktree, self.repo_dir)
                if _run_git(self.repo_dir, ["init"], check_rc=True) is not None:
                    _run_git(self.repo_dir, ["config", "user.name", "foundry-autoresearch"], check_rc=True)
                    _run_git(self.repo_dir, ["config", "user.email", "autoresearch@foundry.local"], check_rc=True)
                    _run_git(self.repo_dir, ["checkout", "-B", "autoresearch/incumbent"], check_rc=True)
                    _run_git(self.repo_dir, ["add", "-A"], check_rc=True)
                    _run_git(self.repo_dir, ["commit", "--allow-empty", "-m", "seed(epoch_000_v0): immutable baseline"], check_rc=True)
                    _run_git(self.repo_dir, ["tag", "-f", "v0_seed"], check_rc=True)
            return self.head_short_sha(fallback_dir=seed_worktree)

    def head_short_sha(self, fallback_dir: Path | None = None) -> str:
        if (self.repo_dir / ".git").exists():
            pr = _run_git(self.repo_dir, ["rev-parse", "--short=7", "HEAD"])
            if pr is not None and pr.returncode == 0 and pr.stdout.strip():
                return pr.stdout.strip()
        target = fallback_dir or self.repo_dir
        return compute_worktree_content_hash(target)[:7]

    def head_full_sha(self) -> str:
        return self._rev_parse("HEAD")

    def rollback_tentative_commit(
        self,
        *,
        target_sha: str,
        expected_head_sha: str = "",
        fallback_worktree: Path | None = None,
        drop_epoch_tag: str = "",
    ) -> str:
        """Roll back a tentative `keep_commit` ONLY when this attempt still owns `HEAD` (`R17-01`)."""
        with self.promotion_lock():
            pending = self.read_pending_promotion()
            if (self.repo_dir / ".git").exists():
                cur_head = self.head_full_sha()
                safe_tag = re.sub(r"[^A-Za-z0-9._-]+", "_", drop_epoch_tag) if drop_epoch_tag else ""
                tag_sha = self._rev_parse(f"refs/tags/{safe_tag}^{{commit}}") if safe_tag else ""
                if expected_head_sha:
                    owns_head = bool(target_sha and cur_head == expected_head_sha)
                    if owns_head:
                        _run_git(self.repo_dir, ["reset", "--hard", target_sha], check_rc=True)
                        _run_git(self.repo_dir, ["clean", "-fdx"], check_rc=True)
                    if safe_tag and (not tag_sha or tag_sha == expected_head_sha):
                        _run_git(self.repo_dir, ["tag", "-d", safe_tag], check_rc=False)
                else:
                    pending_owns = bool(pending and str(pending.get("trial_epoch_id") or "") == drop_epoch_tag)
                    subj_pr = _run_git(self.repo_dir, ["log", "-1", "--pretty=%s", "HEAD"], check_rc=False)
                    head_subj = (subj_pr.stdout or "").strip() if (subj_pr is not None and subj_pr.returncode == 0) else ""
                    head_positively_this_trial = bool(
                        drop_epoch_tag
                        and ((tag_sha and cur_head == tag_sha) or head_subj.startswith(f"keep({drop_epoch_tag}):"))
                    )
                    head_is_unmoved_target = bool(
                        target_sha and cur_head == target_sha and (pending is None or pending_owns)
                    )
                    owns_head = bool(target_sha and (head_positively_this_trial or head_is_unmoved_target))
                    if owns_head:
                        _run_git(self.repo_dir, ["reset", "--hard", target_sha], check_rc=True)
                        _run_git(self.repo_dir, ["clean", "-fdx"], check_rc=True)
                    if safe_tag and tag_sha and (tag_sha != cur_head or head_positively_this_trial):
                        _run_git(self.repo_dir, ["tag", "-d", safe_tag], check_rc=False)
                if pending is None or str(pending.get("trial_epoch_id") or "") in {"", drop_epoch_tag}:
                    self.clear_pending_promotion()
            else:
                if fallback_worktree is not None and self.repo_dir.exists():
                    _sync_tree_into_git_repo(fallback_worktree, self.repo_dir)
                self.clear_pending_promotion()
            return self.head_short_sha(fallback_dir=fallback_worktree)

    def reset_to_commit(
        self,
        target_sha: str,
        fallback_worktree: Path | None = None,
        drop_epoch_tag: str = "",
        expected_head_sha: str = "",
    ) -> str:
        return self.rollback_tentative_commit(
            target_sha=target_sha,
            expected_head_sha=expected_head_sha,
            fallback_worktree=fallback_worktree,
            drop_epoch_tag=drop_epoch_tag,
        )

    def reconcile_with_incumbent(
        self,
        *,
        authoritative_epoch_id: str,
        authoritative_worktree: Path,
        summary: str = "Reconciled authoritative SQLite incumbent",
    ) -> str:
        """Reconcile `autoresearch_repo` Git HEAD and tags to SQLite's authoritative `incumbent_epoch_id` on startup/step (`R17-01`)."""
        with self.promotion_lock():
            self.ensure_initialized(authoritative_worktree)
            pending = self.read_pending_promotion()
            auth_ep = str(authoritative_epoch_id or "epoch_000_v0").strip() or "epoch_000_v0"
            auth_tag = "v0_seed" if auth_ep == "epoch_000_v0" else re.sub(r"[^A-Za-z0-9._-]+", "_", auth_ep)
            if (self.repo_dir / ".git").exists():
                auth_sha = self._rev_parse(f"refs/tags/{auth_tag}^{{commit}}")
                cur_head = self.head_full_sha()
                st_pr = _run_git(self.repo_dir, ["status", "--porcelain"], check_rc=False)
                is_dirty = bool(st_pr is not None and st_pr.stdout.strip())
                if auth_sha:
                    if cur_head != auth_sha or is_dirty:
                        _run_git(self.repo_dir, ["reset", "--hard", auth_sha], check_rc=True)
                        _run_git(self.repo_dir, ["clean", "-fdx"], check_rc=True)
                elif authoritative_worktree.is_dir():
                    _sync_tree_into_git_repo(authoritative_worktree, self.repo_dir)
                    _run_git(self.repo_dir, ["add", "-A"], check_rc=True)
                    clean_msg = re.sub(r"[\r\n\t]+", " ", summary).strip()[:160]
                    _run_git(self.repo_dir, ["commit", "--allow-empty", "-m", f"keep({auth_ep}): {clean_msg}"], check_rc=True)
                    _run_git(self.repo_dir, ["tag", "-f", auth_tag], check_rc=True)
                if pending and pending.get("trial_epoch_id") and str(pending["trial_epoch_id"]) != auth_ep:
                    p_tag = re.sub(r"[^A-Za-z0-9._-]+", "_", str(pending["trial_epoch_id"]))
                    if p_tag != auth_tag:
                        _run_git(self.repo_dir, ["tag", "-d", p_tag], check_rc=False)
            elif authoritative_worktree.is_dir() and self.repo_dir.exists():
                _sync_tree_into_git_repo(authoritative_worktree, self.repo_dir)
            self.clear_pending_promotion()
            return self.head_short_sha(fallback_dir=authoritative_worktree)

    def keep_commit(self, promoted_worktree: Path, epoch_id: str, summary: str) -> str:
        """Commit a promoted candidate onto `autoresearch/incumbent` with strict return-code validation (`R17-01`)."""
        with self.promotion_lock():
            self.ensure_initialized(promoted_worktree)
            _sync_tree_into_git_repo(promoted_worktree, self.repo_dir)
            if (self.repo_dir / ".git").exists():
                _run_git(self.repo_dir, ["add", "-A"], check_rc=True)
                clean_msg = re.sub(r"[\r\n\t]+", " ", summary).strip()[:160]
                _run_git(self.repo_dir, ["commit", "--allow-empty", "-m", f"keep({epoch_id}): {clean_msg}"], check_rc=True)
                safe_tag = re.sub(r"[^A-Za-z0-9._-]+", "_", epoch_id)
                _run_git(self.repo_dir, ["tag", "-f", safe_tag], check_rc=True)
            return self.head_short_sha(fallback_dir=promoted_worktree)

    def discard_reset(self) -> str:
        """Hard-reset any unpromoted edits back to `autoresearch/incumbent` HEAD under `promotion_lock`."""
        with self.promotion_lock():
            if (self.repo_dir / ".git").exists():
                _run_git(self.repo_dir, ["reset", "--hard", "HEAD"], check_rc=True)
                _run_git(self.repo_dir, ["clean", "-fdx"], check_rc=True)
            return self.head_short_sha()


def sync_worktree_to_native_git_branch(
    project_dir: Path,
    worktree_dir: Path,
    *,
    branch_name: str,
    commit_message: str,
) -> dict[str, Any]:
    """Commit `worktree_dir` directly onto a real native Git branch (`refs/heads/<branch_name>`) in `project_dir/.git`.

    Uses a private temporary `GIT_INDEX_FILE` + `git write-tree` + `git commit-tree` + `git update-ref` so the user's
    checked-out working directory (`main`) and `.git/index` remain 100% untouched (`0` bytes altered in `project_dir`).
    """
    import tempfile

    p_dir = project_dir.resolve()
    wt = worktree_dir.resolve()
    git_bin = shutil.which("git")
    git_marker = p_dir / ".git"
    if not git_bin or not git_marker.exists() or not wt.is_dir():
        return {"synced": False, "reason": "not_a_git_repo_or_git_missing", "branch": branch_name, "commit": ""}

    clean_branch = re.sub(r"[^A-Za-z0-9._/-]+", "-", branch_name.strip().strip("/")) or "arsenal/evolving"
    # Resolve actual `.git` dir (supports both standard `.git/` directories and `.git` worktree files)
    gd_pr = _run_git(p_dir, ["rev-parse", "--git-dir"])
    if gd_pr is None or gd_pr.returncode != 0 or not gd_pr.stdout.strip():
        return {"synced": False, "reason": "git_dir_unresolvable", "branch": clean_branch, "commit": ""}
    raw_gd = Path(gd_pr.stdout.strip())
    git_dir = raw_gd.resolve() if raw_gd.is_absolute() else (p_dir / raw_gd).resolve()

    head_br = _run_git(p_dir, ["rev-parse", "--abbrev-ref", "HEAD"])
    cur_branch = head_br.stdout.strip() if (head_br is not None and head_br.returncode == 0) else ""
    if cur_branch == clean_branch:
        return {"synced": False, "reason": "branch_currently_checked_out", "branch": clean_branch, "commit": ""}

    ref_full = f"refs/heads/{clean_branch}"
    parent_sha = ""
    br_pr = _run_git(p_dir, ["rev-parse", "--verify", "--quiet", f"{ref_full}^{{commit}}"])
    if br_pr is not None and br_pr.returncode == 0 and br_pr.stdout.strip():
        parent_sha = br_pr.stdout.strip()
    else:
        hd_pr = _run_git(p_dir, ["rev-parse", "--verify", "--quiet", "HEAD^{commit}"])
        if hd_pr is not None and hd_pr.returncode == 0 and hd_pr.stdout.strip():
            parent_sha = hd_pr.stdout.strip()

    fd, tmp_idx_str = tempfile.mkstemp(prefix="arsenal_git_idx_")
    os.close(fd)
    tmp_idx = Path(tmp_idx_str)
    tmp_idx.unlink(missing_ok=True)
    env = dict(os.environ)
    env["GIT_INDEX_FILE"] = str(tmp_idx)
    env.setdefault("GIT_AUTHOR_NAME", "PaperArsenal")
    env.setdefault("GIT_AUTHOR_EMAIL", "arsenal@paper-arsenal.local")
    env.setdefault("GIT_COMMITTER_NAME", "PaperArsenal")
    env.setdefault("GIT_COMMITTER_EMAIL", "arsenal@paper-arsenal.local")
    try:
        add_pr = subprocess.run(
            [git_bin, f"--git-dir={git_dir}", f"--work-tree={wt}", "add", "-A"],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=25,
            check=False,
        )
        if add_pr.returncode != 0:
            return {"synced": False, "reason": (add_pr.stderr or add_pr.stdout).strip()[:200], "branch": clean_branch, "commit": ""}
        tree_pr = subprocess.run(
            [git_bin, f"--git-dir={git_dir}", "write-tree"],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=25,
            check=False,
        )
        if tree_pr.returncode != 0 or not tree_pr.stdout.strip():
            return {"synced": False, "reason": "write_tree_failed", "branch": clean_branch, "commit": ""}
        tree_sha = tree_pr.stdout.strip()

        if parent_sha:
            pt_pr = _run_git(p_dir, ["rev-parse", "--verify", "--quiet", f"{parent_sha}^{{tree}}"])
            if pt_pr is not None and pt_pr.returncode == 0 and pt_pr.stdout.strip() == tree_sha and br_pr is not None and br_pr.returncode == 0:
                return {"synced": True, "unchanged": True, "branch": clean_branch, "commit": parent_sha[:7], "full_commit": parent_sha}

        clean_msg = re.sub(r"[\r\n]+", " ", commit_message).strip()[:200] or "arsenal: verified revision"
        ct_cmd = [git_bin, f"--git-dir={git_dir}", "commit-tree", tree_sha]
        if parent_sha:
            ct_cmd.extend(["-p", parent_sha])
        ct_cmd.extend(["-m", clean_msg])
        ct_pr = subprocess.run(
            ct_cmd,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=25,
            check=False,
        )
        if ct_pr.returncode != 0 or not ct_pr.stdout.strip():
            return {"synced": False, "reason": (ct_pr.stderr or ct_pr.stdout).strip()[:200], "branch": clean_branch, "commit": ""}
        commit_sha = ct_pr.stdout.strip()

        up_pr = _run_git(p_dir, ["update-ref", ref_full, commit_sha])
        if up_pr is None or up_pr.returncode != 0:
            return {"synced": False, "reason": "update_ref_failed", "branch": clean_branch, "commit": ""}
        return {"synced": True, "unchanged": False, "branch": clean_branch, "commit": commit_sha[:7], "full_commit": commit_sha}
    finally:
        tmp_idx.unlink(missing_ok=True)


def append_autoresearch_result_tsv(
    project_dir: Path,
    *,
    commit_sha: str,
    epoch_id: str,
    action_type: str,
    must_fix_count: int,
    review_score: float | None,
    status: str,
    description: str,
    draft_sha256: str = "",
) -> Path:
    """Append a row to `<project>/.foundry/results.tsv` following `karpathy/autoresearch` convention."""
    tsv_path = project_dir.resolve() / ".foundry" / "results.tsv"
    tsv_path.parent.mkdir(parents=True, exist_ok=True)
    if not tsv_path.is_file():
        tsv_path.write_text(RESULTS_TSV_HEADER, encoding="utf-8", newline="\n")
    clean_desc = re.sub(r"[\t\r\n]+", " ", description).strip()[:240]
    source = "missing"
    if review_score is not None:
        source = "measured" if draft_sha256 else "inherited"
    score = f"{review_score:.2f}" if source == "measured" else ""
    row = f"{commit_sha[:12]}\t{epoch_id}\t{action_type}\t{int(must_fix_count)}\t{score}\t{status}\t{clean_desc}\t{draft_sha256}\t{source}\n"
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
                "review_score": float(parts[4]) if parts[4] else None,
                "draft_sha256": parts[7] if len(parts) > 7 else "",
                "score_source": parts[8] if len(parts) > 8 else "inherited",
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
        "latest_score": None,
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
    draft_sha256: str = "",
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

    if resolved_epoch_id and state.get("latest_score") is not None:
        state["score_source"] = "inherited"
    if draft_sha256 or round_score is not None:
        state["score_source"] = "missing" if round_score is None else ("measured" if draft_sha256 else "inherited")
        state["latest_score"] = None
        state["draft_sha256"] = draft_sha256
    if round_score is not None:
        state["round"] = int(state.get("round", 0)) + 1
        state["latest_score"] = round(float(round_score), 2)
        hist = list(state.get("score_history") or [])
        hist.append({"round": state["round"], "score": state["latest_score"],
                     "draft_sha256": draft_sha256, "score_source": state["score_source"]})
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
    """Create immutable `epoch_000_v0` candidate worktree atomically under `promotion_lock`, initialize `AutoresearchGitRepo`, and reconcile (`R18-01`/`R19-03`)."""
    p_dir = project_dir.resolve()
    seed_epoch = "epoch_000_v0"
    seed_wt = p_dir / ".foundry" / "candidates" / seed_epoch / "worktree"

    git_mgr = AutoresearchGitRepo(p_dir)
    with git_mgr.promotion_lock():
        if not seed_wt.is_dir():
            seed_wt.parent.mkdir(parents=True, exist_ok=True)
            tmp_seed_wt = seed_wt.parent / f".tmp_seed_{os.getpid()}_{threading.get_ident()}"
            if tmp_seed_wt.exists():
                shutil.rmtree(tmp_seed_wt, ignore_errors=True)
            tmp_seed_wt.mkdir(parents=True, exist_ok=True)
            try:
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
                    dst = tmp_seed_wt / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(fp, dst)
                tmp_seed_wt.replace(seed_wt)
            finally:
                if tmp_seed_wt.exists():
                    shutil.rmtree(tmp_seed_wt, ignore_errors=True)

        seed_sha = compute_worktree_content_hash(seed_wt)
        commit_sha = git_mgr.ensure_initialized(seed_wt)
        if not (p_dir / ".foundry" / "results.tsv").is_file():
            append_autoresearch_result_tsv(
                p_dir,
                commit_sha=commit_sha,
                epoch_id=seed_epoch,
                action_type="SEED_BASELINE",
                must_fix_count=0,
                review_score=None,
                draft_sha256=seed_sha,
                status="seed",
                description="Immutable v0 baseline worktree seeded",
            )

        inc_ptr = ledger.seed_or_get_incumbent_pointer(
            project_id=project_id,
            seed_epoch_id=seed_epoch,
            seed_content_sha256=seed_sha,
            worktree_dir=str(seed_wt),
        )
        auth_wt = Path(str(inc_ptr.get("worktree_dir") or seed_wt))
        git_mgr.reconcile_with_incumbent(
            authoritative_epoch_id=str(inc_ptr.get("incumbent_epoch_id") or seed_epoch),
            authoritative_worktree=auth_wt if auth_wt.is_dir() else seed_wt,
        )
    return inc_ptr


def locate_worktree_main_tex(worktree_dir: Path) -> Path | None:
    """Locate the primary active manuscript `.tex` inside `worktree_dir` using generic layout rules."""
    _p_dir, _paper_dir, main_tex = locate_active_manuscript_tex(worktree_dir)
    return main_tex


def read_combined_worktree_tex(worktree_dir: Path) -> str:
    m_tex = locate_worktree_main_tex(worktree_dir)
    if m_tex is None:
        return ""
    from paper_arsenal.canon.tex_fingerprint import _select_main_virtual_tex, flatten_virtual_tex, load_virtual_tex_tree_from_path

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
