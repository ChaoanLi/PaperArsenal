"""Unified Git, Overleaf human/AI dual-view sync, HPC `$SCRATCH` backup audit, and candidate promotion (`arsenal git`)."""

from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any

from paper_arsenal.archive.manager import FoundryArchiveManager
from paper_arsenal.autopilot.worktree import _run_git, compute_worktree_content_hash, sync_worktree_to_native_git_branch
from paper_arsenal.integrations import locate_active_manuscript_tex
from paper_arsenal.submission.release import (
    scan_bundle_for_anonymity_and_secret_leaks,
    scrub_latex_comments_for_arxiv,
)


_OVERLEAF_ALLOWED_EXTS = {
    ".tex",
    ".ltx",
    ".bib",
    ".bst",
    ".sty",
    ".cls",
    ".bbx",
    ".cbx",
    ".def",
    ".clo",
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".eps",
    ".tikz",
}
_OVERLEAF_EXCLUDE_DIRS = {
    ".git",
    ".arsenal",
    ".foundry",
    "pdf_inbox",
    ".lake",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".pytest_cache",
    "node_modules",
    "reviews",
    "archive",
    "archives",
    "legacy",
    "checkpoints",
    "wandb",
    "mlruns",
}
_JUNK_VERSIONED_FILE_RE = re.compile(
    r"(?:_v\d+_final|_final_fixed|_backup|_old|\bcopy\s+of\b|\.synctex\.gz$|\.fdb_latexmk$)",
    re.IGNORECASE,
)

ARSENAL_GITIGNORE_BLOCK = """# >>> PaperArsenal Human/AI & Overleaf Isolation >>>
.arsenal/
.foundry/
.foundry_*/
pdf_inbox/
reviews/*.html
reviews/*.json
*.aux
*.bbl
*.bcf
*.blg
*.fdb_latexmk
*.fls
*.log
*.nav
*.out
*.run.xml
*.snm
*.synctex*
*.toc
__pycache__/
.pytest_cache/
# <<< PaperArsenal Human/AI & Overleaf Isolation <<<
"""


def _redact_git_remote_url(raw_url: str) -> str:
    """Strip embedded credentials, userinfo, and all query/fragment tokens from Git remote URLs (including malformed URLs)."""
    u = raw_url.strip()
    # Unconditionally redact any query string (`?...`) and fragment (`#...`) regardless of URL validity or parameter order
    if "#" in u:
        u = u.split("#", 1)[0] + "#***"
    if "?" in u:
        base_part, tail_part = u.split("?", 1)
        frag_suffix = "#***" if tail_part.endswith("#***") else ""
        u = f"{base_part}?***{frag_suffix}"
    # Redact scheme://userinfo@host and scp-like token@host when userinfo contains `:` or secret prefixes
    u = re.sub(r"([A-Za-z][A-Za-z0-9+.-]*://)([^/@\s]+@)", r"\1***@", u, flags=re.I)
    u = re.sub(r"^([^/@:\s]+:[^/@\s]+@)", "***@", u)
    return re.sub(r"(ghp_[A-Za-z0-9]{12,}|github_pat_[A-Za-z0-9_]{12,}|glpat-[A-Za-z0-9_-]{10,}|xox[baprs]-[A-Za-z0-9-]{10,})", "***", u, flags=re.I)


def audit_git_and_overleaf_hygiene(
    project_dir: Path,
    double_blind: bool = True,
    lang: str = "en",
) -> dict[str, Any]:
    """Audit Git backup safety, double-blind remote risks, `.arsenal`/`.foundry` ignore isolation, and Overleaf `<20MB` cleanliness."""
    is_zh = lang == "zh"
    p_dir = project_dir.resolve()
    _, paper_dir, main_tex = locate_active_manuscript_tex(p_dir)

    is_git = (p_dir / ".git").exists()
    branch = ""
    remotes: dict[str, str] = {}
    modified_count = 0
    untracked_count = 0
    unpushed_commits = 0
    has_upstream = False

    if is_git:
        br = _run_git(p_dir, ["rev-parse", "--abbrev-ref", "HEAD"])
        if br and br.returncode == 0:
            branch = br.stdout.strip()

        rem = _run_git(p_dir, ["remote", "-v"])
        if rem and rem.returncode == 0:
            for ln in rem.stdout.splitlines():
                parts = ln.split()
                if len(parts) >= 2 and parts[0] not in remotes:
                    remotes[parts[0]] = _redact_git_remote_url(parts[1])

        st = _run_git(p_dir, ["status", "--porcelain"])
        if st and st.returncode == 0:
            for ln in st.stdout.splitlines():
                if not ln.strip():
                    continue
                if ln.startswith("??"):
                    untracked_count += 1
                else:
                    modified_count += 1

        up = _run_git(p_dir, ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"])
        if up and up.returncode == 0 and up.stdout.strip():
            has_upstream = True
            ahead = _run_git(p_dir, ["rev-list", "--count", "@{u}..HEAD"])
            if ahead and ahead.returncode == 0 and ahead.stdout.strip().isdigit():
                unpushed_commits = int(ahead.stdout.strip())
        else:
            cnt_all = _run_git(p_dir, ["rev-list", "--count", "HEAD"])
            if cnt_all and cnt_all.returncode == 0 and cnt_all.stdout.strip().isdigit():
                unpushed_commits = int(cnt_all.stdout.strip())

    # Check whether `.foundry` and `.arsenal` are ignored
    ignore_blobs: list[str] = []
    for ig_fp in (p_dir / ".gitignore", p_dir / ".git" / "info" / "exclude"):
        if ig_fp.is_file():
            ignore_blobs.append(ig_fp.read_text(encoding="utf-8", errors="ignore"))
    combined_ignore = "\n".join(ignore_blobs)
    ai_dirs_ignored = (".foundry" in combined_ignore) and (".arsenal" in combined_ignore)

    # Scan Overleaf manuscript footprint & junk files
    paper_bytes = 0
    oversized_files: list[str] = []
    junk_files: list[str] = []
    for fp in sorted(p_dir.rglob("*")):
        if fp.is_symlink() or not fp.is_file():
            continue
        rel = fp.relative_to(p_dir)
        if any(pt in {".git", ".foundry", ".arsenal", ".venv", "venv", "node_modules", "__pycache__"} for pt in rel.parts):
            continue
        sz = fp.stat().st_size
        if fp.is_relative_to(paper_dir) and fp.suffix.lower() in _OVERLEAF_ALLOWED_EXTS:
            paper_bytes += sz
        if sz > 10 * 1024 * 1024:
            oversized_files.append(f"{rel.as_posix()} ({sz / (1024 * 1024):.1f} MB)")
        if _JUNK_VERSIONED_FILE_RE.search(fp.name):
            junk_files.append(rel.as_posix())

    paper_mb = round(paper_bytes / (1024.0 * 1024.0), 2)
    risks: list[dict[str, str]] = []

    if not is_git:
        risks.append(
            {
                "severity": "HIGH",
                "code": "NO_GIT_REPO",
                "message": (
                    "当前目录尚未初始化 Git 仓库；在无自动备份的超算 `$SCRATCH` 上极易丢失手稿与代码。"
                    if is_zh
                    else "Directory is not a Git repository; high data-loss risk on unbacked-up cluster `$SCRATCH`."
                ),
            }
        )
    else:
        if not remotes or not has_upstream or unpushed_commits > 0 or modified_count > 0 or untracked_count > 0:
            risks.append(
                {
                    "severity": "HIGH" if (not remotes or unpushed_commits > 0) else "MEDIUM",
                    "code": "UNBACKED_LOCAL_WORK",
                    "message": (
                        f"存在未同步至远端的本地工作：{unpushed_commits} 个未推送 commit、{modified_count} 个已修改文件、{untracked_count} 个未跟踪文件（远端数量={len(remotes)}）。"
                        if is_zh
                        else f"Unbacked local Git state: {unpushed_commits} unpushed commit(s), {modified_count} modified file(s), {untracked_count} untracked file(s) (remotes={len(remotes)})."
                    ),
                }
            )
        if double_blind:
            for r_name, r_url in remotes.items():
                safe_url = _redact_git_remote_url(r_url)
                if "github.com" in safe_url.lower() and "anonymous" not in safe_url.lower():
                    risks.append(
                        {
                            "severity": "MEDIUM",
                            "code": "DOUBLE_BLIND_REMOTE_CHECK",
                            "message": (
                                f"远端 `{r_name}` 指向实名 GitHub 地址（`{safe_url}`）：双盲审稿期间请确保该远端为 Private，并用 `arsenal submission export-release` 导出净室匿名代码包。"
                                if is_zh
                                else f"Remote `{r_name}` points to identifiable GitHub URL (`{safe_url}`): keep this remote PRIVATE during double-blind review and publish via `arsenal submission export-release`."
                            ),
                        }
                    )
        if not ai_dirs_ignored:
            risks.append(
                {
                    "severity": "MEDIUM",
                    "code": "AI_STATE_NOT_IGNORED",
                    "message": (
                        "`.arsenal/` 与 `.foundry/` 尚未写入 `.gitignore` 或 `.git/info/exclude`；运行 `arsenal git init-ignore` 可防止 AI 过程文件混入 Git 或 Overleaf。"
                        if is_zh
                        else "`.arsenal/` and `.foundry/` are not yet excluded in `.gitignore` or `.git/info/exclude`; run `arsenal git init-ignore` to isolate machine state."
                    ),
                }
            )

    if paper_bytes > (20 * 1024 * 1024):
        risks.append(
            {
                "severity": "MEDIUM",
                "code": "OVERLEAF_20MB_BUDGET",
                "message": (
                    f"手稿目录体积达 {paper_mb:.1f} MB（超过 Overleaf Git 顺畅同步建议上限 20 MB）。"
                    if is_zh
                    else f"Manuscript footprint is {paper_mb:.1f} MB (exceeds 20 MB Overleaf Git smooth-sync budget)."
                ),
            }
        )
    if junk_files:
        risks.append(
            {
                "severity": "LOW",
                "code": "VERSIONED_JUNK_FILES",
                "message": (
                    f"检测到 {len(junk_files)} 个临时/编译残留文件（如 `{junk_files[0]}`）。"
                    if is_zh
                    else f"Detected {len(junk_files)} versioned-script or LaTeX build residue file(s) (e.g. `{junk_files[0]}`)."
                ),
            }
        )

    return {
        "project_dir": str(p_dir),
        "main_tex": main_tex.relative_to(p_dir).as_posix() if main_tex else "",
        "is_git_repo": is_git,
        "branch": branch,
        "remotes": remotes,
        "modified_files": modified_count,
        "untracked_files": untracked_count,
        "unpushed_commits": unpushed_commits,
        "ai_dirs_ignored": ai_dirs_ignored,
        "overleaf_manuscript_mb": paper_mb,
        "oversized_files": oversized_files[:10],
        "junk_files": junk_files[:15],
        "risks": risks,
        "clean": len(risks) == 0,
    }


def install_human_ai_git_ignore(project_dir: Path, local_only: bool = True) -> dict[str, Any]:
    """Write idempotent `.arsenal/` + `.foundry/` + LaTeX auxiliary ignore rules to `.git/info/exclude` or `.gitignore`."""
    p_dir = project_dir.resolve()
    if local_only and (p_dir / ".git").is_dir():
        target = p_dir / ".git" / "info" / "exclude"
    else:
        target = p_dir / ".gitignore"
    target.parent.mkdir(parents=True, exist_ok=True)
    existing = target.read_text(encoding="utf-8", errors="replace") if target.is_file() else ""
    if "PaperArsenal Human/AI & Overleaf Isolation" in existing:
        return {"target_file": str(target), "updated": False, "already_present": True}
    sep = "" if (not existing or existing.endswith("\n")) else "\n"
    target.write_text(existing + sep + ARSENAL_GITIGNORE_BLOCK, encoding="utf-8")
    return {"target_file": str(target), "updated": True, "already_present": False}


def export_clean_overleaf_bundle(
    project_dir: Path,
    out_dir: Path,
    scrub_comments: bool = True,
) -> dict[str, Any]:
    """Export a pure human-readable `<20MB` Overleaf manuscript tree (zero `.foundry/`, `.arsenal/`, `.git/`, or Python clutter)."""
    p_dir, paper_dir, main_tex = locate_active_manuscript_tex(project_dir)
    exp_dir = out_dir.resolve()
    if exp_dir == p_dir or p_dir in exp_dir.parents or exp_dir in p_dir.parents:
        raise ValueError("`out_dir` for Overleaf sync must be outside `project_dir` to avoid recursive copying.")

    import json as _json

    if exp_dir.exists():
        has_entries = any(exp_dir.iterdir())
        marker = exp_dir / ".arsenal_overleaf_sync.json"
        if has_entries:
            if not marker.is_file() or marker.is_symlink():
                raise ValueError(
                    f"Refusing to overwrite non-empty directory `{exp_dir}` without `.arsenal_overleaf_sync.json` marker; choose a fresh Overleaf export path."
                )
            try:
                m_obj = _json.loads(marker.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                m_obj = {}
            if m_obj.get("exported_by") != "PaperArsenal" or not isinstance(m_obj.get("files"), list):
                raise ValueError(
                    f"Refusing to overwrite `{exp_dir}`: missing verified `PaperArsenal` file inventory in `.arsenal_overleaf_sync.json`."
                )
            owned_files = set(m_obj["files"])
            unmanaged: list[str] = []
            for ex_p in exp_dir.rglob("*"):
                if ex_p == marker:
                    continue
                if ex_p.is_symlink():
                    unmanaged.append(ex_p.relative_to(exp_dir).as_posix())
                elif ex_p.is_file():
                    rel_ex = ex_p.relative_to(exp_dir).as_posix()
                    if rel_ex not in owned_files:
                        unmanaged.append(rel_ex)
            if unmanaged:
                raise ValueError(
                    f"Refusing to overwrite `{exp_dir}` because unmanaged file(s) exist outside previous Overleaf export: {unmanaged[:5]}"
                )
        shutil.rmtree(exp_dir)
    exp_dir.mkdir(parents=True, exist_ok=True)

    copied_files: list[str] = []
    total_bytes = 0
    for fp in sorted(paper_dir.rglob("*")):
        if fp.is_symlink() or not fp.is_file():
            continue
        rel = fp.relative_to(paper_dir)
        if any(pt in _OVERLEAF_EXCLUDE_DIRS or pt.startswith(".foundry") for pt in rel.parts):
            continue
        if fp.suffix.lower() not in _OVERLEAF_ALLOWED_EXTS:
            continue
        if _JUNK_VERSIONED_FILE_RE.search(fp.name):
            continue
        # Skip compiled root manuscript PDF so Overleaf compiles cleanly from source while keeping figure PDFs
        if main_tex is not None and fp == main_tex.with_suffix(".pdf"):
            continue

        dst = exp_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if scrub_comments and fp.suffix.lower() in {".tex", ".ltx"}:
            raw_tex = fp.read_text(encoding="utf-8", errors="replace")
            cleaned_tex = scrub_latex_comments_for_arxiv(raw_tex)
            dst.write_text(cleaned_tex, encoding="utf-8", newline="\n")
        else:
            shutil.copy2(fp, dst)
        sz = dst.stat().st_size
        total_bytes += sz
        copied_files.append(rel.as_posix())

    leak_gate = scan_bundle_for_anonymity_and_secret_leaks(exp_dir)
    total_mb = round(total_bytes / (1024.0 * 1024.0), 2)
    within_cap = total_bytes <= (20 * 1024 * 1024)

    (exp_dir / ".arsenal_overleaf_sync.json").write_text(
        _json.dumps(
            {
                "exported_by": "PaperArsenal",
                "files_count": len(copied_files),
                "files": sorted(copied_files),
                "total_bytes": total_bytes,
                "total_mb": total_mb,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return {
        "source_paper_dir": str(paper_dir),
        "overleaf_export_dir": str(exp_dir),
        "copied_count": len(copied_files),
        "copied_files": copied_files[:50],
        "total_bytes": total_bytes,
        "total_mb": total_mb,
        "within_20mb_overleaf_cap": within_cap,
        "comments_scrubbed": scrub_comments,
        "leak_scan_status": leak_gate.status,
        "leak_scan_summary": leak_gate.summary,
    }


def promote_verified_incumbent_to_working_tree(
    project_dir: Path,
    apply: bool = False,
) -> dict[str, Any]:
    """Preview (or land with `--apply` after an undo-safe `ArchiveManager` snapshot) the verified `autoresearch` candidate."""
    import json

    p_dir = project_dir.resolve()
    ptr_fp = p_dir / ".foundry" / "current_incumbent.json"
    if not ptr_fp.is_file():
        return {
            "available": False,
            "applied": False,
            "summary": "No promoted candidate (`current_incumbent.json`) exists yet; original files remain untouched.",
        }

    ptr = json.loads(ptr_fp.read_text(encoding="utf-8", errors="replace"))
    raw_inc = str(ptr.get("incumbent_worktree") or "").strip()
    epoch_id = str(ptr.get("incumbent_epoch_id") or "").strip()
    if not raw_inc or not epoch_id:
        raise ValueError("Invalid `current_incumbent.json`: missing `incumbent_worktree` or `incumbent_epoch_id`.")

    foundry_dir = p_dir / ".foundry"
    cand_dir_raw = foundry_dir / "candidates"
    if foundry_dir.is_symlink() or cand_dir_raw.is_symlink():
        raise ValueError("Refusing promotion: `.foundry` or `.foundry/candidates` is a symlink.")
    cand_root = cand_dir_raw.resolve()
    if cand_root == p_dir or not cand_root.is_relative_to(p_dir):
        raise ValueError(f"Candidate root `{cand_root}` escapes project root `{p_dir}`.")

    inc_wt = Path(raw_inc).resolve()
    if not inc_wt.is_dir() or inc_wt == cand_root or not inc_wt.is_relative_to(cand_root):
        raise ValueError(f"Incumbent worktree `{raw_inc}` must exist inside `{cand_root}`.")
    expected_wt = (cand_root / epoch_id / "worktree").resolve()
    if inc_wt != expected_wt:
        raise ValueError(f"Incumbent worktree `{inc_wt}` does not match declared epoch `{epoch_id}` (`{expected_wt}`).")

    expected_sha = str(ptr.get("incumbent_content_sha256") or "").strip()
    if not expected_sha:
        for ep in ptr.get("promoted_lineage") or []:
            if isinstance(ep, dict) and str(ep.get("epoch_id") or "") == epoch_id:
                expected_sha = str(ep.get("content_sha256") or ep.get("trial_content_sha256") or "").strip()
                break
    actual_sha = compute_worktree_content_hash(inc_wt)
    if not expected_sha or actual_sha != expected_sha:
        raise ValueError(
            f"Incumbent worktree content digest missing or mismatched (`{actual_sha[:12]}` vs recorded `{expected_sha[:12] or 'MISSING'}`); refusing promotion."
        )

    changed_rel: list[str] = []
    for fp in sorted(inc_wt.rglob("*")):
        if fp.is_symlink():
            raise ValueError(f"Refusing to promote symlink `{fp}` inside candidate worktree.")
        if not fp.is_file():
            continue
        rel = fp.relative_to(inc_wt)
        if any(pt in {".git", ".foundry", ".arsenal", "__pycache__", ".pytest_cache"} for pt in rel.parts):
            continue
        cur = p_dir
        for part in rel.parts:
            cur = cur / part
            if cur.is_symlink():
                raise ValueError(f"Refusing destination symlink escape along `{rel.as_posix()}` (`{cur}`).")
        orig_fp = (p_dir / rel).resolve()
        if orig_fp == p_dir or not orig_fp.is_relative_to(p_dir):
            raise ValueError(f"Destination path `{rel.as_posix()}` escapes project root `{p_dir}`.")
        if (not orig_fp.is_file()) or (orig_fp.read_bytes() != fp.read_bytes()):
            changed_rel.append(rel.as_posix())

    if not apply or not changed_rel:
        return {
            "available": True,
            "applied": False,
            "incumbent_epoch_id": epoch_id,
            "incumbent_content_sha256": actual_sha,
            "autoresearch_git_commit": ptr.get("autoresearch_git_commit", ""),
            "changed_files": changed_rel,
            "diff_path": str(ptr.get("diff_against_v0") or ""),
            "summary": f"Dry-run preview: {len(changed_rel)} file(s) differ. Pass `--apply` to snapshot v0 and land changes.",
        }

    # Safety First: create an immutable ArchiveManager undo snapshot outside `paper/` BEFORE touching working tree!
    arch_root = p_dir / ".foundry" / "archives"
    arch_mgr = FoundryArchiveManager(p_dir, archive_root=arch_root)
    snap_meta = arch_mgr.create_snapshot(tag="pre-git-promote", note="Automatic undo snapshot before `arsenal git promote --apply`")
    if snap_meta.get("restorable") is not True:
        raise RuntimeError(
            f"Pre-promotion undo snapshot `{snap_meta.get('snapshot_id', '')}` is not fully restorable (`restorable!=True`); aborting promotion to protect working tree."
        )

    for rel_s in changed_rel:
        src = inc_wt / rel_s
        dst = p_dir / rel_s
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst, follow_symlinks=False)

    return {
        "available": True,
        "applied": True,
        "undo_snapshot_id": snap_meta.get("snapshot_id", ""),
        "incumbent_epoch_id": epoch_id,
        "incumbent_content_sha256": actual_sha,
        "changed_files": changed_rel,
        "summary": f"Promoted {len(changed_rel)} verified file(s) after saving restorable undo snapshot `{snap_meta.get('snapshot_id', '')}`.",
    }


def manage_native_arsenal_branch(
    project_dir: Path,
    *,
    branch_name: str = "",
    checkout_worktree: Path | None = None,
) -> dict[str, Any]:
    """Sync the verified incumbent (or current project baseline) onto a real native Git branch `arsenal/<slug>`."""
    p_dir = project_dir.resolve()
    if not (p_dir / ".git").exists():
        raise ValueError(f"`{p_dir}` is not a Git repository; initialize with `git init` first.")

    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", p_dir.name.lower()).strip("-") or "paper"
    target_branch = branch_name.strip() or f"arsenal/{slug}"
    ptr_fp = p_dir / ".foundry" / "current_incumbent.json"
    source_wt = p_dir
    epoch_id = "working_tree_baseline"
    if ptr_fp.is_file():
        try:
            ptr = json.loads(ptr_fp.read_text(encoding="utf-8", errors="replace"))
            cand_wt = Path(str(ptr.get("incumbent_worktree") or "")).resolve()
            if cand_wt.is_dir() and cand_wt.is_relative_to((p_dir / ".foundry" / "candidates").resolve()):
                source_wt = cand_wt
                epoch_id = str(ptr.get("incumbent_epoch_id") or "incumbent")
        except (OSError, ValueError):
            pass

    sync_res = sync_worktree_to_native_git_branch(
        p_dir,
        source_wt,
        branch_name=target_branch,
        commit_message=f"arsenal({epoch_id}): synced verified candidate state",
    )
    wt_out = ""
    if checkout_worktree is not None and sync_res.get("synced"):
        wt_target = checkout_worktree.resolve()
        if wt_target == p_dir or wt_target.is_relative_to(p_dir):
            raise ValueError("`--worktree` checkout path must be outside the main project directory.")
        pr_wt = _run_git(p_dir, ["worktree", "add", "-B", target_branch, str(wt_target), f"refs/heads/{target_branch}"], check_rc=True)
        if pr_wt is not None:
            wt_out = str(wt_target)

    head_br = _run_git(p_dir, ["rev-parse", "--abbrev-ref", "HEAD"])
    base_br = head_br.stdout.strip() if (head_br is not None and head_br.returncode == 0) else "HEAD"
    return {
        **sync_res,
        "epoch_id": epoch_id,
        "base_branch": base_br,
        "worktree_checkout": wt_out,
        "inspect_commands": [
            f"git log --oneline {base_br}..{target_branch}",
            f"git diff {base_br}..{target_branch}",
            f"git merge {target_branch}",
        ],
    }
