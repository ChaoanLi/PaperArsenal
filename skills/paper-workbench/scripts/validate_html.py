#!/usr/bin/env python3
"""Validate a generated paper-workbench HTML file for XSS safety, CSP, script allowlist, and provenance."""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from build_review_html import canonical_review_sha256


def validate_workbench_html(html: str, expected_review_obj: dict | None = None) -> list[str]:
    errors: list[str] = []
    if not html.lstrip().startswith("<!DOCTYPE html>"):
        errors.append("Missing <!DOCTYPE html> declaration.")
    if 'http-equiv="Content-Security-Policy"' not in html:
        errors.append("Missing Content-Security-Policy meta tag.")
    if "innerHTML" in html:
        errors.append("Forbidden 'innerHTML' sink detected in workbench script.")
    if "trust: false" not in html:
        errors.append("Missing KaTeX 'trust: false' security guard.")

    # Enforce strict <script> tag allowlist (1 KaTeX CDN script, 1 JSON data block, 1 inline app bundle)
    script_tags = re.findall(r"<script\b[^>]*>", html, flags=re.I)
    if len(script_tags) != 3:
        errors.append(f"Unexpected <script> tag count: expected 3, found {len(script_tags)}.")

    m_data = re.search(r'<script id="aw-review-data" type="application/json">(.*?)</script>', html, flags=re.S)
    if not m_data:
        errors.append("Missing <script id=\"aw-review-data\" type=\"application/json\"> block.")
        return errors

    json_blob = m_data.group(1)
    if "<" in json_blob or ">" in json_blob:
        errors.append("Unescaped '<' or '>' inside embedded JSON payload (XSS / script-breakout risk).")

    try:
        parsed = json.loads(json_blob)
    except json.JSONDecodeError as exc:
        errors.append(f"Embedded JSON payload failed to parse: {exc}")
        return errors

    if parsed.get("schema_version") != "aw.review/1":
        errors.append(f"Unexpected embedded schema_version: {parsed.get('schema_version')!r}")
    sha = parsed.get("review_sha256", "")
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha) or sha == "0" * 64:
        errors.append("Missing, placeholder, or invalid 64-char hex review_sha256 provenance digest.")
    if expected_review_obj is not None:
        exp_sha = canonical_review_sha256(expected_review_obj)
        if sha != exp_sha:
            errors.append(f"Embedded review_sha256 ({sha}) does not match expected review.json ({exp_sha}).")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate a generated paper-workbench HTML file.")
    parser.add_argument("html_file", help="Path to generated review HTML file")
    parser.add_argument("--review-json", help="Optional original review.json to verify cryptographic provenance match")
    args = parser.parse_args(argv)

    p = pathlib.Path(args.html_file)
    if not p.is_file():
        print(f"Error: HTML file not found: {p}", file=sys.stderr)
        return 3
    exp_obj = json.loads(pathlib.Path(args.review_json).read_text(encoding="utf-8")) if args.review_json else None
    errs = validate_workbench_html(p.read_text(encoding="utf-8"), expected_review_obj=exp_obj)
    if errs:
        for e in errs:
            print(f"[FAIL] {e}", file=sys.stderr)
        return 1
    print(f"[PASS] {p}: CSP, script allowlist, escaped JSON, KaTeX trust:false, and SHA-256 provenance verified.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
