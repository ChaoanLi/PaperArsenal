#!/usr/bin/env python3
"""Build a leak-checked anonymous code supplement (.zip) for double-blind peer review.

Hardened over legacy anonymize_code.py:
- Packs git-tracked files ONLY by default (never scoops up untracked .env or scratch notes).
- Refuses symlinks so file staging can never escape the repository boundary.
- Auto-populates forbidden patterns from git config user.name/email and OS username/home folder.
- Scans text files, filenames, .ipynb metadata, Office XML (docx/xlsx/pptx), PNG/JPEG chunks,
  and PDF Info/XMP byte streams in pure Python stdlib.
- Blocks certification on unscanned binary files unless explicitly allowlisted via --allow-binary.
"""
from __future__ import annotations

import argparse
import getpass
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
import zlib

EMAIL_RE_STR = r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
OFFICE_EXTS = {".docx", ".xlsx", ".pptx"}
IMAGE_META_EXTS = {".png", ".jpg", ".jpeg"}


def _auto_identity_patterns(repo: pathlib.Path) -> list[str]:
    pats: list[str] = [EMAIL_RE_STR]
    try:
        user_os = getpass.getuser().strip()
        if len(user_os) >= 3:
            pats.append(re.escape(user_os))
    except Exception:
        pass
    home_name = pathlib.Path.home().name.strip()
    if len(home_name) >= 3:
        pats.append(re.escape(home_name))
    for key in ("user.name", "user.email"):
        proc = subprocess.run(["git", "config", key], cwd=str(repo), capture_output=True, text=True)
        val = (proc.stdout or "").strip()
        if len(val) >= 3:
            pats.append(re.escape(val))
    return pats


def _git_file_list(repo: pathlib.Path, include_untracked: bool = False) -> list[str]:
    cmd = ["git", "ls-files", "-z"]
    if include_untracked:
        cmd = ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"]
    proc = subprocess.run(cmd, cwd=str(repo), capture_output=True)
    if proc.returncode != 0:
        raise ValueError(f"{repo} is not a Git working tree (git ls-files failed).")
    raw = proc.stdout.decode("utf-8", errors="surrogateescape")
    return sorted({x for x in raw.split("\0") if x})


def _extract_printable_strings(data: bytes) -> str:
    """Extract ASCII, UTF-16BE, and UTF-16LE printable strings from binary metadata."""
    parts = [c.decode("latin1") for c in re.findall(rb"[\x20-\x7e]{4,}", data)]
    for enc in ("utf-16-be", "utf-16-le"):
        try:
            dec = data.decode(enc, errors="ignore")
            parts.extend(re.findall(r"[A-Za-z0-9_.@:/ -]{4,}", dec))
        except Exception:
            pass
    return "\n".join(parts)


def _scan_pdf_bytes(data: bytes, rel: str, pat: re.Pattern[str], allow_binaries: set[str]) -> list[str]:
    problems: list[str] = []
    views = [_extract_printable_strings(data)]
    undecoded_streams = 0
    for m_st in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, flags=re.S):
        raw_stream = m_st.group(1)
        decomp = None
        for wbits in (zlib.MAX_WBITS, -zlib.MAX_WBITS):
            try:
                decomp = zlib.decompress(raw_stream, wbits)
                break
            except Exception:
                continue
        if decomp is not None:
            views.append(_extract_printable_strings(decomp))
        else:
            undecoded_streams += 1

    combined_txt = "\n".join(views)
    for m in pat.finditer(combined_txt):
        problems.append(f"{rel} (PDF text/metadata): matched {m.group(0)!r}")
    if undecoded_streams > 0 and rel not in allow_binaries and pathlib.Path(rel).name not in allow_binaries:
        problems.append(
            f"{rel}: PDF contains {undecoded_streams} non-Flate stream(s) that could not be decompressed; "
            f"inspect manually and pass --allow-binary {rel}"
        )
    return problems


def _has_symlink_component(repo: pathlib.Path, target: pathlib.Path) -> bool:
    cur = target
    while True:
        if cur.is_symlink():
            return True
        if cur == repo or cur.parent == cur:
            break
        cur = cur.parent
    return False


def _scan_file_for_leaks(path: pathlib.Path, rel: str, pat: re.Pattern[str], allow_binaries: set[str]) -> list[str]:
    problems: list[str] = []
    if pat.search(rel):
        problems.append(f"{rel}: forbidden identifier in file path/name")

    ext = path.suffix.lower()
    data = path.read_bytes()

    if ext in OFFICE_EXTS and zipfile.is_zipfile(path):
        with zipfile.ZipFile(path, "r") as zf:
            for member in zf.namelist():
                if member.endswith(".xml"):
                    xml_txt = zf.read(member).decode("utf-8", errors="replace")
                    if pat.search(xml_txt):
                        problems.append(f"{rel} ({member}): forbidden identifier in Office XML metadata/content")
        return problems

    if ext == ".pdf":
        return _scan_pdf_bytes(data, rel, pat, allow_binaries)

    if ext in IMAGE_META_EXTS:
        head_tail = data[:65536] + data[-32768:]
        ascii_view = _extract_printable_strings(head_tail)
        for m in pat.finditer(ascii_view):
            problems.append(f"{rel} (image metadata): matched {m.group(0)!r}")
        return problems

    # Text vs. opaque binary detection
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        txt = data.decode("utf-16", errors="replace")
    elif b"\x00" in data[:8192]:
        if rel not in allow_binaries and path.name not in allow_binaries:
            problems.append(f"{rel}: unscanned binary file blocked (verify manually and pass --allow-binary {rel})")
        return problems
    else:
        txt = data.decode("utf-8", errors="replace")

    for line_no, line in enumerate(txt.splitlines(), start=1):
        m = pat.search(line)
        if m:
            problems.append(f"{rel}:{line_no}: matched {m.group(0)!r} in {line.strip()[:80]!r}")
    return problems


def build_anonymous_zip(
    repo_dir: pathlib.Path,
    out_zip: pathlib.Path,
    extra_forbidden: list[str] | None = None,
    include_untracked: bool = False,
    top_folder: str = "code_supplement",
    allow_binaries: set[str] | None = None,
) -> int:
    repo = repo_dir.resolve()
    pats = _auto_identity_patterns(repo)
    for ef in extra_forbidden or []:
        if ef.strip():
            pats.append(ef)
    combined_re = re.compile("|".join(f"(?:{p})" for p in pats), re.I)

    if not re.fullmatch(r"[A-Za-z0-9_.-]+", top_folder) or top_folder in {".", ".."}:
        raise ValueError(f"Invalid --top folder name {top_folder!r} (must be a single safe directory name).")
    if combined_re.search(top_folder):
        raise ValueError(f"Top archive folder {top_folder!r} matches a forbidden identity pattern.")

    rel_files = _git_file_list(repo, include_untracked=include_untracked)
    out_res = out_zip.resolve()
    allow_set = set(allow_binaries or set())

    all_problems: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        stage = pathlib.Path(tmp)
        staged_count = 0
        for rel in rel_files:
            src = repo / rel
            if _has_symlink_component(repo, src):
                all_problems.append(f"{rel}: symbolic links (or symlinked parent directories) are forbidden")
                continue
            if not src.is_file():
                continue
            try:
                src.resolve().relative_to(repo)
            except ValueError:
                all_problems.append(f"{rel}: resolved file escapes repository root")
                continue
            if src.resolve() == out_res:
                continue
            dst = (stage / rel).resolve()
            try:
                dst.relative_to(stage.resolve())
            except ValueError:
                all_problems.append(f"{rel}: path escapes staging root")
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            staged_count += 1
            all_problems.extend(_scan_file_for_leaks(dst, rel.replace("\\", "/"), combined_re, allow_set))

        if all_problems:
            raise ValueError("Anonymity verification failed (archive NOT written):\n  - " + "\n  - ".join(all_problems[:40]))

        out_zip.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
            for p in sorted(stage.rglob("*")):
                if p.is_file():
                    zf.write(p, f"{top_folder}/{p.relative_to(stage).as_posix()}")
    return staged_count


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a leak-checked double-blind anonymous code supplement (.zip).")
    parser.add_argument("repo", help="Git repository root of the research codebase")
    parser.add_argument("output_zip", help="Destination .zip path")
    parser.add_argument("--forbid", nargs="*", default=[], help="Additional forbidden regexes/strings (names, institutions, grants)")
    parser.add_argument("--top", default="code_supplement", help="Top directory inside the .zip (default: code_supplement)")
    parser.add_argument("--include-untracked", action="store_true", help="Also include untracked non-ignored files (default: tracked only)")
    parser.add_argument("--allow-binary", nargs="*", default=[], help="Explicitly allowlisted binary paths inspected by hand")
    args = parser.parse_args(argv)

    try:
        n_files = build_anonymous_zip(
            pathlib.Path(args.repo),
            pathlib.Path(args.output_zip),
            extra_forbidden=args.forbid,
            include_untracked=args.include_untracked,
            top_folder=args.top,
            allow_binaries=set(args.allow_binary),
        )
    except ValueError as exc:
        print(f"[BLOCKED] {exc}", file=sys.stderr)
        return 1

    sz_mb = pathlib.Path(args.output_zip).stat().st_size / 1e6
    print(f"[VERIFIED] Wrote {args.output_zip} ({n_files} files, {sz_mb:.2f} MB, 0 identity leaks).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
