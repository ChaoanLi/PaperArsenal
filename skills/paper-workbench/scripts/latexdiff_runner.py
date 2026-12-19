#!/usr/bin/env python3
"""Generate a marked-changes LaTeX diff (.tex and optional compiled .pdf) against a Git revision.

Defaults to --math-markup=whole so multi-line align/equation blocks in mathematical and
statistical manuscripts compile cleanly without broken inner alignment ampersands.
"""
from __future__ import annotations

import argparse
import pathlib
import shutil
import subprocess
import sys
import tempfile


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run latexdiff against a submitted Git tag/commit.")
    parser.add_argument("main_tex", help="Path to main .tex file relative to repository root")
    parser.add_argument("--old-rev", default="HEAD", help="Git tag or commit for baseline (default: HEAD)")
    parser.add_argument("--math-markup", default="whole", choices=["off", "whole", "coarse", "fine"])
    parser.add_argument("--out", required=True, help="Output .tex or .pdf path")
    parser.add_argument("--allow-compile-warnings", action="store_true", help="Keep preview PDF if pdflatex returns non-zero")
    args = parser.parse_args(argv)

    if shutil.which("latexdiff") is None:
        print("Error: 'latexdiff' not found on PATH (install TeX Live / MiKTeX + Perl).", file=sys.stderr)
        return 3

    tex_path = pathlib.Path(args.main_tex).resolve()
    if not tex_path.is_file():
        print(f"Error: file not found: {tex_path}", file=sys.stderr)
        return 3

    top_proc = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=str(tex_path.parent), capture_output=True, text=True)
    if top_proc.returncode != 0:
        print("Error: manuscript must reside in a Git repository for --old-rev comparison.", file=sys.stderr)
        return 3
    repo_root = pathlib.Path(top_proc.stdout.strip()).resolve()
    rel_tex = tex_path.relative_to(repo_root).as_posix()

    out_path = pathlib.Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    want_pdf = out_path.suffix.lower() == ".pdf"
    diff_tex_out = out_path.with_suffix(".tex") if want_pdf else out_path

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = pathlib.Path(tmp)
        old_tree = tmp_dir / "old"
        old_tree.mkdir()
        arch = subprocess.run(["git", "archive", args.old_rev], cwd=str(repo_root), capture_output=True)
        if arch.returncode != 0:
            print(f"Error: git archive {args.old_rev} failed: {arch.stderr.decode('utf-8', 'replace')}", file=sys.stderr)
            return 3
        tar_proc = subprocess.run(["tar", "-xf", "-"], cwd=str(old_tree), input=arch.stdout, capture_output=True)
        if tar_proc.returncode != 0:
            print("Error: failed to unpack git archive.", file=sys.stderr)
            return 3

        old_main = old_tree / rel_tex
        if not old_main.is_file():
            print(f"Error: {rel_tex} not found in revision {args.old_rev}.", file=sys.stderr)
            return 3

        ld_cmd = [
            "latexdiff",
            "--flatten",
            "--encoding=utf8",
            f"--math-markup={args.math_markup}",
            str(old_main),
            str(tex_path),
        ]
        ld_res = subprocess.run(ld_cmd, cwd=str(repo_root), capture_output=True, text=True, encoding="utf-8", errors="replace")
        if ld_res.returncode != 0:
            print(f"Error: latexdiff failed:\n{ld_res.stderr}", file=sys.stderr)
            return 1
        diff_tex_out.write_text(ld_res.stdout, encoding="utf-8")
        print(f"Wrote marked-changes TeX: {diff_tex_out}")

        if want_pdf:
            if shutil.which("latexmk"):
                build_cmd = ["latexmk", "-pdf", "-interaction=nonstopmode", f"-outdir={tmp_dir}", str(diff_tex_out)]
            elif shutil.which("pdflatex"):
                build_cmd = ["pdflatex", "-interaction=nonstopmode", f"-output-directory={tmp_dir}", str(diff_tex_out)]
            else:
                print("Error: neither latexmk nor pdflatex found on PATH.", file=sys.stderr)
                return 3
            b_res = subprocess.run(build_cmd, cwd=str(tex_path.parent), capture_output=True, text=True, errors="replace")
            built_pdf = tmp_dir / f"{diff_tex_out.stem}.pdf"
            if b_res.returncode != 0 and not (args.allow_compile_warnings and built_pdf.is_file()):
                print("Error: PDF compilation failed cleanly (pass --allow-compile-warnings only for draft previews).", file=sys.stderr)
                return 1
            if not built_pdf.is_file():
                print("Error: PDF output was not produced.", file=sys.stderr)
                return 1
            shutil.copy2(built_pdf, out_path)
            print(f"Wrote marked-changes PDF: {out_path}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
