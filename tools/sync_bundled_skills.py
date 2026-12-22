#!/usr/bin/env python3
"""Synchronize and verify all 6 bundled skills inside `research-foundry/skills/`.

Single-source architecture (`v2.0.0`):
- `skills/` is the single source of truth in Git (eliminating 150 duplicate files).
- `setup.py` packages `skills/*` into `foundry/_bundled_skills/` automatically when building Python wheels.
- `skills/bundle_manifest.json` stores LF-normalized SHA-256 digests verified across Linux, macOS, and Windows CI.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys


REPO_ROOT = Path(__file__).resolve().parents[1]
REPO_SKILLS_DIR = REPO_ROOT / "skills"
LEGACY_DUP_DIR = REPO_ROOT / "foundry" / "_bundled_skills"
MANIFEST_PATH = REPO_SKILLS_DIR / "bundle_manifest.json"

ALL_SIX_SKILLS: tuple[str, ...] = (
    "paper-arsenal",
    "academic-writing",
    "paper-workbench",
    "paper-rigor",
    "code-release",
    "peer-anchor",
)

UPSTREAM_SIBLING_SKILLS: dict[str, tuple[str, str]] = {
    "academic-writing": ("academic-writing", "academic-writing"),
    "paper-workbench": ("academic-writing", "paper-workbench"),
    "paper-rigor": ("academic-writing", "paper-rigor"),
    "code-release": ("academic-writing", "code-release"),
    "peer-anchor": ("peer-anchor", "peer-anchor"),
}

TEXT_SUFFIXES = {
    ".py",
    ".md",
    ".json",
    ".jsonl",
    ".toml",
    ".yaml",
    ".yml",
    ".txt",
    ".cff",
    ".tex",
    ".bib",
    ".csv",
    ".html",
    ".css",
    ".js",
    ".svg",
    ".sh",
}
IGNORE_NAMES = {"__pycache__", ".DS_Store", ".pytest_cache"}


def _normalized_sha256(path: Path) -> str:
    raw = path.read_bytes()
    if path.suffix.lower() in TEXT_SUFFIXES or path.name in {"LICENSE", "Makefile"}:
        raw = raw.replace(b"\r\n", b"\n")
    return hashlib.sha256(raw).hexdigest()


def _git_head_sha(repo_dir: Path) -> str:
    if not (repo_dir / ".git").exists():
        return "standalone"
    proc = subprocess.run(
        ["git", "-C", str(repo_dir), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.stdout.strip()[:12] if proc.returncode == 0 else "unknown"


def _iter_clean_files(skill_dir: Path) -> list[Path]:
    out: list[Path] = []
    if not skill_dir.is_dir():
        return out
    for fp in sorted(skill_dir.rglob("*")):
        if not fp.is_file():
            continue
        if any(part in IGNORE_NAMES or part.endswith(".pyc") for part in fp.relative_to(skill_dir).parts):
            continue
        out.append(fp)
    return out


def _copy_clean_tree(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True, exist_ok=True)
    for fp in _iter_clean_files(src):
        rel = fp.relative_to(src)
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(fp, target)


def _hash_skill_tree(skill_dir: Path) -> dict[str, str]:
    return {
        fp.relative_to(skill_dir).as_posix(): _normalized_sha256(fp)
        for fp in _iter_clean_files(skill_dir)
    }


def sync_bundled_skills(
    sibling_parent: Path | None = None,
    check_only: bool = False,
    pull_upstream: bool = False,
) -> list[str]:
    parent = (sibling_parent or REPO_ROOT.parent).resolve()
    drifts: list[str] = []

    if not check_only:
        if LEGACY_DUP_DIR.exists():
            shutil.rmtree(LEGACY_DUP_DIR)
        existing_manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8")) if MANIFEST_PATH.is_file() else {}
        upstream_commits: dict[str, str] = dict(existing_manifest.get("upstream_commits") or {})
        if pull_upstream:
            for skill_name, (repo_name, upstream_skill_name) in UPSTREAM_SIBLING_SKILLS.items():
                src_repo = parent / repo_name
                src_skill = src_repo / "skills" / upstream_skill_name
                if src_skill.is_dir():
                    _copy_clean_tree(src_skill, REPO_SKILLS_DIR / skill_name)
                    upstream_commits[repo_name] = _git_head_sha(src_repo)
                    lic = src_repo / "LICENSE"
                    if lic.is_file():
                        shutil.copy2(lic, REPO_SKILLS_DIR / skill_name / "LICENSE")
                elif not (REPO_SKILLS_DIR / skill_name).is_dir():
                    drifts.append(f"Missing upstream skill source `{src_skill}` and no local `skills/{skill_name}` present.")
                    return drifts

        skills_manifest: dict[str, dict[str, str]] = {}
        for skill_name in ALL_SIX_SKILLS:
            repo_skill_dir = REPO_SKILLS_DIR / skill_name
            if not repo_skill_dir.is_dir():
                drifts.append(f"Missing required skill directory: {repo_skill_dir}")
                continue
            skills_manifest[skill_name] = _hash_skill_tree(repo_skill_dir)

        manifest_obj = {
            "schema_version": "foundry.skill_bundle/2.0",
            "license": "MIT",
            "skills_count": len(ALL_SIX_SKILLS),
            "skills": list(ALL_SIX_SKILLS),
            "upstream_commits": upstream_commits,
            "file_hashes": skills_manifest,
        }
        MANIFEST_PATH.write_text(json.dumps(manifest_obj, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
        return drifts

    if not MANIFEST_PATH.is_file():
        return [f"Missing bundle manifest: {MANIFEST_PATH}"]
    if LEGACY_DUP_DIR.exists():
        drifts.append("Duplicate `foundry/_bundled_skills/` should not exist in Git source tree (built only in wheels).")
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    recorded_hashes: dict[str, dict[str, str]] = manifest.get("file_hashes") or {}

    for skill_name in ALL_SIX_SKILLS:
        repo_skill = REPO_SKILLS_DIR / skill_name
        if not repo_skill.is_dir():
            drifts.append(f"Missing `skills/{skill_name}` directory.")
            continue
        h_repo = _hash_skill_tree(repo_skill)
        h_man = recorded_hashes.get(skill_name) or {}
        if h_repo != h_man:
            drifts.append(f"Manifest hash drift in `skills/{skill_name}` (re-run `python tools/sync_bundled_skills.py`).")
    return drifts


def check_upstream_drift(sibling_parent: Path | None = None) -> list[str]:
    parent = (sibling_parent or REPO_ROOT.parent).resolve()
    drifts: list[str] = []
    for skill_name, (repo_name, upstream_skill_name) in UPSTREAM_SIBLING_SKILLS.items():
        src_skill = parent / repo_name / "skills" / upstream_skill_name
        dst_skill = REPO_SKILLS_DIR / skill_name
        if not src_skill.is_dir():
            continue
        src_hashes = _hash_skill_tree(src_skill)
        dst_hashes = {k: v for k, v in _hash_skill_tree(dst_skill).items() if k != "LICENSE" or (src_skill / "LICENSE").is_file()}
        if src_hashes != dst_hashes:
            drifts.append(f"Upstream sibling drift between `{src_skill}` and `{dst_skill}`.")
    return drifts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Synchronize or verify all 6 bundled skills inside research-foundry.")
    parser.add_argument("--check", action="store_true", help="Verify LF-normalized SHA-256 parity without modifying files")
    parser.add_argument("--pull-legacy-siblings", action="store_true", help="Explicitly pull from archived ../academic-writing and ../peer-anchor directories")
    parser.add_argument("--check-upstream", action="store_true", help="Also verify parity against ../academic-writing and ../peer-anchor if present")
    parser.add_argument("--sibling-parent", default="", help="Optional parent directory containing sibling skill repos")
    args = parser.parse_args(argv)

    sib = Path(args.sibling_parent).resolve() if args.sibling_parent else None
    drifts = sync_bundled_skills(sibling_parent=sib, check_only=args.check, pull_upstream=args.pull_legacy_siblings)
    if args.check and args.check_upstream:
        drifts.extend(check_upstream_drift(sibling_parent=sib))
    if drifts:
        for d in drifts:
            print(f"[BUNDLE DRIFT] {d}", file=sys.stderr)
        return 1
    mode = "verified (--check)" if args.check else "synchronized"
    print(f"[OK] All 6 skills ({', '.join(ALL_SIX_SKILLS)}) {mode} in single-source `skills/`.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
