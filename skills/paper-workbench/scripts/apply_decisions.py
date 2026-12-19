#!/usr/bin/env python3
"""Deterministically apply approved paper-workbench decisions (aw.decisions/1) to manuscript files.

Guarantees:
1. Cryptographic binding: refuses stale decisions.json whose review_sha256 != sha256(review.json).
2. Dependency & conflict safety: enforces 'requires' and 'conflicts' across accepted proposals.
3. Exact context anchoring: locates unique (before + target + after) spans; zero fuzzy matching.
4. Declared-delta evidence lock: runs aw_lint compare_documents on staged edits before writing to disk
   and aborts if any undeclared math, number, citation, label, macro, qualifier, or protected change occurs.
5. Preserves UTF-8 BOM and LF/CRLF line endings, writes receipt.json, and optionally compiles a
   point-by-point LaTeX response letter.
"""
from __future__ import annotations

import argparse
import datetime as dt
import difflib
import hashlib
import json
import os
import pathlib
import sys
import tempfile

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
VENDOR_DIR = SCRIPT_DIR / "_vendor"
SIBLING_DIR = SCRIPT_DIR.parents[1] / "academic-writing" / "scripts"
for cand_dir in (SCRIPT_DIR, VENDOR_DIR, SIBLING_DIR):
    if cand_dir.is_dir() and str(cand_dir) not in sys.path:
        sys.path.insert(0, str(cand_dir))

from aw_lint.evidence import compare_documents
from aw_lint.lexer import lex_markdown, lex_tex
from build_review_html import canonical_review_sha256


def _merge_declared_deltas(proposals: list[dict]) -> dict:
    merged: dict[str, dict] = {}
    allow_math_reorder = False
    allow_num_reorder = False
    for prop in proposals:
        dd = prop.get("declared_deltas") or {}
        if dd.get("allow_math_reorder"):
            allow_math_reorder = True
        if dd.get("allow_numeric_reorder"):
            allow_num_reorder = True
        for inv_name, spec in dd.items():
            if inv_name in {"allow_math_reorder", "allow_numeric_reorder"} or not isinstance(spec, dict):
                continue
            dst = merged.setdefault(inv_name, {"-": [], "+": []})
            for sign_key, alt_key in (("-", "removed"), ("+", "added")):
                items = spec.get(sign_key, spec.get(alt_key, []))
                if isinstance(items, list):
                    dst[sign_key].extend(str(x) for x in items)
                elif isinstance(items, dict):
                    for k, cnt in items.items():
                        dst[sign_key].extend([str(k)] * int(cnt))
    out: dict = dict(merged)
    if allow_math_reorder:
        out["allow_math_reorder"] = True
    if allow_num_reorder:
        out["allow_numeric_reorder"] = True
    return out


def _adapt_eol(s: str, eol: str) -> str:
    lf = s.replace("\r\n", "\n")
    return lf.replace("\n", "\r\n") if eol == "crlf" else lf


def _locate_exact_span(content: str, before: str, target: str, after: str, eol: str) -> tuple[int, int]:
    b_adj = _adapt_eol(before, eol)
    t_adj = _adapt_eol(target, eol)
    a_adj = _adapt_eol(after, eol)
    needle = b_adj + t_adj + a_adj
    if not t_adj:
        raise ValueError("Empty anchor.target is forbidden.")
    pos = content.find(needle)
    if pos < 0:
        raise ValueError(f"ANCHOR_MISSING: exact context anchor not found for target {target[:60]!r}")
    if content.find(needle, pos + 1) >= 0:
        raise ValueError(f"ANCHOR_AMBIGUOUS: context anchor matched multiple sites for target {target[:60]!r}")
    st = pos + len(b_adj)
    return st, st + len(t_adj)


def _tex_escape_plain(s: str) -> str:
    repl = {
        "\\": "\\textbackslash{}",
        "{": "\\{",
        "}": "\\}",
        "$": "\\$",
        "&": "\\&",
        "#": "\\#",
        "_": "\\_",
        "%": "\\%",
        "~": "\\textasciitilde{}",
        "^": "\\textasciicircum{}",
    }
    return "".join(repl.get(ch, ch) for ch in s)


def render_response_letter_tex(
    review_obj: dict,
    decisions_map: dict[str, dict],
    applied_ids: set[str],
    is_applied: bool = True,
    label_crosswalk: dict[str, dict] | None = None,
) -> str:
    title = review_obj.get("title") or review_obj.get("project_id") or review_obj["review_id"]
    cw_map = label_crosswalk or ((review_obj.get("crosswalk") or {}).get("label_crosswalk")) or {}
    lines = []
    if not is_applied:
        lines.append("% [DRAFT PREVIEW ONLY — NOT YET APPLIED TO MANUSCRIPT; RUN WITH --apply BEFORE SUBMISSION]")
    lines.extend([
        "\\documentclass[11pt]{article}",
        "\\usepackage[margin=1in]{geometry}",
        "\\usepackage{amsmath,amssymb,booktabs,xcolor}",
        "\\definecolor{revquote}{HTML}{334155}",
        "\\setlength{\\parindent}{0pt}",
        "\\setlength{\\parskip}{6pt}",
        "\\begin{document}",
        f"\\section*{{Response to Reviewers — {_tex_escape_plain(str(title))}}}",
    ])
    if not is_applied:
        lines.append("\\textbf{\\textcolor{red}{[DRAFT PREVIEW — PATCHES NOT YET APPLIED TO MANUSCRIPT]}}")
        lines.append("")
    lines.extend([
        "We thank the editorial team and the reviewers for their constructive comments. "
        "Below we reproduce each comment verbatim and detail our technical response and manuscript revisions.",
        "",
    ])
    proposals_by_comment: dict[str, list[dict]] = {}
    for prop in review_obj.get("proposals", []):
        for cid in prop.get("addresses") or []:
            proposals_by_comment.setdefault(cid, []).append(prop)

    for cm in review_obj.get("comments") or []:
        cid = cm["id"]
        lines.append(f"\\subsection*{{[{_tex_escape_plain(cid)}] {_tex_escape_plain(cm.get('reviewer', 'Reviewer'))}}}")
        lines.append("\\begin{quote}\\color{revquote}\\itshape")
        lines.append(_tex_escape_plain(cm["verbatim"].strip()))
        lines.append("\\end{quote}")

        linked = proposals_by_comment.get(cid, [])
        accepted_linked = [p for p in linked if p["id"] in applied_ids]
        declined_linked = [p for p in linked if decisions_map.get(p["id"], {}).get("verdict") == "reject"]

        if accepted_linked:
            for p in accepted_linked:
                reply = (p.get("reply_draft") or p.get("why") or "").strip()
                locs = [
                    f"{ed['path']}" + (f" ({ed['section_hint']})" if ed.get("section_hint") else "")
                    for ed in (p.get("edits") or [])
                ]
                tgt_lbl = (p.get("target_label") or "").strip()
                if tgt_lbl and tgt_lbl in cw_map and cw_map[tgt_lbl].get("response_letter_locator"):
                    locs.append(_tex_escape_plain(str(cw_map[tgt_lbl]["response_letter_locator"])))
                loc_str = f" (Manuscript location: {', '.join(locs)}.)" if locs else ""
                lines.append(f"\\textbf{{Response:}} {reply}{loc_str}")
                note = " ".join(decisions_map.get(p["id"], {}).get("note", "").splitlines()).strip()
                if note:
                    lines.append(f"% Author note ({p['id']}): {_tex_escape_plain(note)}")
        elif declined_linked:
            notes = [" ".join(decisions_map.get(p["id"], {}).get("note", "").splitlines()).strip() for p in declined_linked]
            notes = [_tex_escape_plain(n) for n in notes if n]
            rationale = " ".join(notes) if notes else "Retained original formulation after technical review."
            lines.append(f"\\textbf{{Response:}} {rationale}")
        else:
            lines.append("\\textbf{Response:} [TODO: Pending author disposition.]")
        lines.append("")

    lines.append("\\end{document}")
    return "\n".join(lines) + "\n"


def apply_review_decisions(
    review_obj: dict,
    decisions_obj: dict,
    project_root: pathlib.Path,
    apply_to_disk: bool = False,
    reanchor: bool = False,
) -> tuple[dict, str]:
    expected_rsha = canonical_review_sha256(review_obj)
    got_rsha = decisions_obj.get("review_sha256")
    if got_rsha != expected_rsha:
        raise ValueError(
            f"STALE_DECISIONS: decisions.review_sha256 ({got_rsha}) does not match review.json ({expected_rsha})."
        )
    if decisions_obj.get("review_id") != review_obj.get("review_id"):
        raise ValueError("Mismatched review_id between review.json and decisions.json.")

    prop_map = {p["id"]: p for p in review_obj.get("proposals", [])}
    decisions_map = {d["proposal_id"]: d for d in decisions_obj.get("decisions", [])}

    accepted_props: list[dict] = []
    for pid, dec in decisions_map.items():
        if pid not in prop_map:
            raise ValueError(f"Unknown proposal_id {pid!r} in decisions.json.")
        p = prop_map[pid]
        if dec.get("proposal_revision", 1) != p.get("revision", 1):
            raise ValueError(f"STALE_PROPOSAL_REVISION on {pid}: expected {p.get('revision', 1)}.")
        if dec.get("verdict") == "accept":
            accepted_props.append(p)

    accepted_ids = {p["id"] for p in accepted_props}
    for p in accepted_props:
        for req_id in p.get("requires") or []:
            if req_id not in accepted_ids:
                raise ValueError(f"UNMET_DEPENDENCY: accepted proposal {p['id']} requires {req_id} to be accepted.")
        for conf_id in p.get("conflicts") or []:
            if conf_id in accepted_ids:
                raise ValueError(f"CONFLICTING_PROPOSALS: {p['id']} and {conf_id} cannot both be accepted.")

    root_res = project_root.resolve()
    source_meta: dict[str, dict] = {}
    for s_entry in review_obj.get("sources", []):
        s_fp = (root_res / s_entry["path"]).resolve()
        try:
            norm_rel = s_fp.relative_to(root_res).as_posix()
        except ValueError as exc:
            raise ValueError(f"Path traversal blocked in sources: {s_entry['path']!r}") from exc
        if norm_rel in source_meta:
            raise ValueError(f"DUPLICATE_SOURCE_ENTRY for {norm_rel!r} in review.json.")
        source_meta[norm_rel] = s_entry

    edits_by_file: dict[str, list[tuple[str, dict, str]]] = {}
    effective_delta_props: list[dict] = []
    for p in accepted_props:
        p_kind = p.get("kind")
        if p_kind not in {"edit", "packaging_alternatives", "structural_overhaul"}:
            continue
        p_edits = p.get("edits") or []
        if not p_edits:
            continue
        dec = decisions_map[p["id"]]
        sel_alt_id = dec.get("selected_alternative")
        alt_override_rep: str | None = None
        eff_prop = dict(p)
        if sel_alt_id:
            alts = {a["id"]: a for a in (p.get("alternatives") or [])}
            if sel_alt_id not in alts:
                raise ValueError(f"Unknown selected_alternative {sel_alt_id!r} on proposal {p['id']}.")
            alt_obj = alts[sel_alt_id]
            alt_override_rep = alt_obj["replacement"]
            if alt_obj.get("declared_deltas") is not None:
                eff_prop["declared_deltas"] = alt_obj["declared_deltas"]
        custom_rep = dec.get("custom_replacement")
        override_rep = custom_rep if custom_rep is not None else alt_override_rep
        if override_rep is not None and len(p_edits) != 1:
            raise ValueError(f"custom_replacement / selected_alternative on {p['id']} is supported only for single-span proposals.")
        effective_delta_props.append(eff_prop)
        for ed in p_edits:
            ed_fp = (root_res / ed["path"]).resolve()
            try:
                norm_ed_rel = ed_fp.relative_to(root_res).as_posix()
            except ValueError as exc:
                raise ValueError(f"Path traversal blocked: {ed['path']!r} escapes project root.") from exc
            rep_str = override_rep if override_rep is not None else ed["replacement"]
            edits_by_file.setdefault(norm_ed_rel, []).append((p["id"], ed, rep_str))

    staged_files: dict[pathlib.Path, tuple[bytes, bytes, str, str, str]] = {}
    unified_diffs: list[str] = []

    for rel_path, file_edits in sorted(edits_by_file.items()):
        target_fp = (root_res / rel_path).resolve()
        if not target_fp.is_file():
            raise ValueError(f"Target source file missing: {rel_path}")
        if target_fp.is_symlink():
            raise ValueError(f"Refusing to modify symbolic link: {rel_path}")

        s_meta = source_meta.get(rel_path)
        if s_meta is None or s_meta.get("sha256") == "0" * 64:
            raise ValueError(f"UNDECLARED_SOURCE: edited file {rel_path!r} lacks a verified sha256 entry in review.sources.")

        raw_bytes = target_fp.read_bytes()
        actual_sha = hashlib.sha256(raw_bytes).hexdigest()
        if s_meta.get("sha256") != actual_sha and not reanchor:
            raise ValueError(
                f"SOURCE_HASH_MISMATCH on {rel_path}: expected {s_meta['sha256'][:12]}..., got {actual_sha[:12]}... "
                "(pass --reanchor only if external edits did not touch target spans)."
            )

        has_bom = raw_bytes.startswith(b"\xef\xbb\xbf")
        body_bytes = raw_bytes[3:] if has_bom else raw_bytes
        text_before = body_bytes.decode("utf-8")
        eol = "crlf" if "\r\n" in text_before else "lf"

        located_ops: list[tuple[int, int, str, str]] = []
        for pid, ed, rep_str in file_edits:
            anc = ed["anchor"]
            st, en = _locate_exact_span(text_before, anc.get("before", ""), anc["target"], anc.get("after", ""), eol)
            located_ops.append((st, en, _adapt_eol(rep_str, eol), pid))

        located_ops.sort(key=lambda x: (x[0], x[1]))
        for i in range(len(located_ops) - 1):
            if located_ops[i][1] > located_ops[i + 1][0]:
                raise ValueError(
                    f"OVERLAPPING_EDITS in {rel_path} between {located_ops[i][3]} and {located_ops[i + 1][3]}."
                )

        text_after = text_before
        for st, en, rep_adj, _ in reversed(located_ops):
            text_after = text_after[:st] + rep_adj + text_after[en:]

        after_bytes = (b"\xef\xbb\xbf" if has_bom else b"") + text_after.encode("utf-8")
        staged_files[target_fp] = (raw_bytes, after_bytes, rel_path, text_before, text_after)

        diff_lines = difflib.unified_diff(
            text_before.splitlines(keepends=True),
            text_after.splitlines(keepends=True),
            fromfile=f"a/{rel_path}",
            tofile=f"b/{rel_path}",
        )
        unified_diffs.append("".join(diff_lines))

    # Run declared-delta evidence gate across all modified files BEFORE touching disk!
    if staged_files:
        b_docs = []
        a_docs = []
        for fp, (_, _, rel_p, txt_b, txt_a) in staged_files.items():
            is_tex = fp.suffix.lower() in {".tex", ".ltx"}
            lex_fn = lex_tex if is_tex else lex_markdown
            b_docs.append(lex_fn(txt_b, rel_p))
            a_docs.append(lex_fn(txt_a, rel_p))
        merged_deltas = _merge_declared_deltas(effective_delta_props)
        comp = compare_documents(b_docs, a_docs, declared_deltas=merged_deltas)
        if comp.has_integrity_changes:
            details = [f"{d.name}: -{d.removed} +{d.added}" for d in comp.diffs if d.changed]
            if comp.protected_modified:
                details.append("protected_modified=True")
            if comp.display_math_order_changed:
                details.append("display_math_order_changed=True")
            if comp.result_number_order_changed:
                details.append("result_number_order_changed=True")
            raise ValueError(
                "UNDECLARED_EVIDENCE_CHANGE blocked patch application: " + "; ".join(details)
            )

    file_receipts = []
    if apply_to_disk:
        committed: list[tuple[pathlib.Path, bytes]] = []
        tmp_paths: list[tuple[pathlib.Path, pathlib.Path, bytes, bytes, str]] = []
        try:
            for fp, (b_bytes, a_bytes, rel_p, _, _) in staged_files.items():
                fd, tmp_name = tempfile.mkstemp(prefix=f".{fp.name}.", suffix=".awtmp", dir=str(fp.parent))
                try:
                    os.write(fd, a_bytes)
                finally:
                    os.close(fd)
                tmp_paths.append((pathlib.Path(tmp_name), fp, b_bytes, a_bytes, rel_p))
            for tmp_fp, fp, b_bytes, a_bytes, rel_p in tmp_paths:
                os.replace(str(tmp_fp), str(fp))
                committed.append((fp, b_bytes))
                file_receipts.append(
                    {
                        "path": rel_p,
                        "before_sha256": hashlib.sha256(b_bytes).hexdigest(),
                        "after_sha256": hashlib.sha256(a_bytes).hexdigest(),
                    }
                )
        except Exception:
            for fp_done, orig_b in committed:
                try:
                    fp_done.write_bytes(orig_b)
                except OSError:
                    pass
            for tmp_fp, _, _, _, _ in tmp_paths:
                if tmp_fp.exists():
                    try:
                        tmp_fp.unlink()
                    except OSError:
                        pass
            raise
    else:
        for _, (b_bytes, a_bytes, rel_p, _, _) in staged_files.items():
            file_receipts.append(
                {
                    "path": rel_p,
                    "before_sha256": hashlib.sha256(b_bytes).hexdigest(),
                    "after_sha256": hashlib.sha256(a_bytes).hexdigest(),
                }
            )

    receipt = {
        "schema_version": "aw.receipt/1",
        "review_id": review_obj["review_id"],
        "review_sha256": expected_rsha,
        "status": "applied" if apply_to_disk else "dry_run_verified",
        "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
        "accepted_proposals": sorted(accepted_ids),
        "files_modified": file_receipts,
    }
    return receipt, "".join(unified_diffs)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministically apply approved paper-workbench decisions.")
    parser.add_argument("review_json", help="Path to review.json")
    parser.add_argument("decisions_json", help="Path to exported decisions.json")
    parser.add_argument("--project-root", default=".", help="Manuscript root directory (default: .)")
    parser.add_argument("--dry-run", action="store_true", help="Verify hashes, anchors, and evidence lock without editing files")
    parser.add_argument("--apply", action="store_true", help="Atomically write approved edits to manuscript files")
    parser.add_argument("--reanchor", action="store_true", help="Allow matching unique exact context anchors when non-target lines changed")
    parser.add_argument("--receipt", help="Optional path to write receipt.json")
    parser.add_argument("--patch-out", help="Optional path to write unified .patch file")
    parser.add_argument("--response-letter", help="Optional path to generate point-by-point response_letter.tex")
    parser.add_argument("--crosswalk", help="Optional aw.crosswalk/1.0 JSON path to annotate moved Theorem/Section locators")
    args = parser.parse_args(argv)

    do_apply = bool(args.apply and not args.dry_run)
    r_path, d_path = pathlib.Path(args.review_json), pathlib.Path(args.decisions_json)
    if not r_path.is_file() or not d_path.is_file():
        print("Error: review.json or decisions.json not found.", file=sys.stderr)
        return 3

    review_obj = json.loads(r_path.read_text(encoding="utf-8"))
    decisions_obj = json.loads(d_path.read_text(encoding="utf-8"))

    try:
        receipt, patch_txt = apply_review_decisions(
            review_obj,
            decisions_obj,
            project_root=pathlib.Path(args.project_root),
            apply_to_disk=do_apply,
            reanchor=args.reanchor,
        )
    except ValueError as exc:
        print(f"[BLOCKED] {exc}", file=sys.stderr)
        return 1

    if args.patch_out:
        po = pathlib.Path(args.patch_out)
        po.parent.mkdir(parents=True, exist_ok=True)
        po.write_text(patch_txt, encoding="utf-8")
    elif not do_apply and patch_txt:
        print(patch_txt)

    if args.receipt:
        ro = pathlib.Path(args.receipt)
        ro.parent.mkdir(parents=True, exist_ok=True)
        ro.write_text(json.dumps(receipt, indent=2, ensure_ascii=False), encoding="utf-8")

    if args.response_letter:
        dec_map = {d["proposal_id"]: d for d in decisions_obj.get("decisions", [])}
        cw_obj = (
            json.loads(pathlib.Path(args.crosswalk).read_text(encoding="utf-8")).get("label_crosswalk")
            if args.crosswalk
            else None
        )
        letter_tex = render_response_letter_tex(
            review_obj,
            dec_map,
            set(receipt["accepted_proposals"]),
            is_applied=do_apply,
            label_crosswalk=cw_obj,
        )
        lo = pathlib.Path(args.response_letter)
        lo.parent.mkdir(parents=True, exist_ok=True)
        lo.write_text(letter_tex, encoding="utf-8")
        print(f"Wrote response letter: {lo}")

    mode_lbl = "APPLIED" if do_apply else "DRY-RUN VERIFIED"
    print(
        f"[{mode_lbl}] review_id={receipt['review_id']} | "
        f"accepted={len(receipt['accepted_proposals'])} | files={len(receipt['files_modified'])}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
