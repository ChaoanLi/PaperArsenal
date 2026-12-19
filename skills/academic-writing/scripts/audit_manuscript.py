#!/usr/bin/env python3
r"""Manuscript exposition linter and evidence-preservation checker (.tex & .md).

Supports filesystem paths and Git revision specs (`git:<rev>:<path>`), multi-file
LaTeX `\input`/`\include` traversal (`--follow-inputs`), contextual evidence parity
(`--compare`), and declared delta manifests (`--declared-deltas`) from paper-workbench.

Exit codes:
  0  Completed without triggering failure threshold.
  1  Strict check or evidence-preservation parity check failed.
  2  CLI usage error.
  3  File missing, encoding error, or unresolved/unfollowed inputs under --strict.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
from collections import Counter

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from aw_lint import __version__
from aw_lint.evidence import EvidenceComparison, compare_documents
from aw_lint.lexer import lex_file
from aw_lint.overhaul import compute_structural_crosswalk, diagnose_manuscript_overhaul
from aw_lint.profiles import get_profile, load_profiles
from aw_lint.ratchet import ORDERED_LAYERS, init_ratchet_lock, rebaseline_ratchet_epoch, verify_and_advance_ratchet
from aw_lint.rules import analyze_documents
from aw_lint.tex_fingerprint import build_peer_tex_fingerprint, compare_candidate_to_peer_fingerprint

EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_USAGE = 2
EXIT_IO_OR_PARSE = 3


def _configure_utf8() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")


def _check_spec_exists(spec: str) -> bool:
    if spec.startswith("git:"):
        return True
    return pathlib.Path(spec).exists()


def _finding_signatures(report: dict) -> Counter:
    return Counter(
        (f["rule_id"], f["match"])
        for f in report["findings"]
        if f["severity"] in {"ERROR", "WARNING"} and f["tag"] == "OWN"
    )


def _print_human_report(report: dict, own_only: bool = False) -> None:
    m = report["metrics"]
    cov = report["coverage"]
    print("=" * 74)
    print(f"MANUSCRIPT EXPOSITION REPORT (profile: {report['profile']})")
    print(f"Files scanned ({len(cov['files_scanned'])}): {', '.join(cov['files_scanned'])}")
    if cov["unresolved_inputs"]:
        print(f"[UNVERIFIED INPUTS] {len(cov['unresolved_inputs'])}: {'; '.join(cov['unresolved_inputs'])}")
    print("=" * 74)

    mean_s = f"{m['mean_sentence_words']:.1f}" if m["mean_sentence_words"] is not None else "n/a"
    sd_s = f"{m['sd_sentence_words']:.1f}" if m["sd_sentence_words"] is not None else "n/a"
    wph = f"{m['words_per_heading']:.0f}" if m["words_per_heading"] is not None else "n/a"
    semi_r = f"{m['semicolons_per_1k']:.2f}" if m["semicolons_per_1k"] is not None else "n/a"
    emd_r = f"{m['emdashes_per_1k']:.2f}" if m["emdashes_per_1k"] is not None else "n/a"
    h = m["headings"]

    print(f"Prose words: {m['prose_words']:,} | Sentences: {m['sentences']:,} | Mean len: {mean_s} (SD={sd_s})")
    print(
        f"Headings: sec={h['section']}, subsec={h['subsection']}, subsub={h['subsubsection']}, "
        f"paragraph={h['paragraph']} | bold-list-items={m['bold_list_items']} | words/heading={wph}"
    )
    print(f"Punctuation: prose semicolons={m['semicolons']} ({semi_r}/1k) | em-dashes={m['emdashes']} ({emd_r}/1k)")
    print(
        f"References: citations={m['citations_total']} ({m['citations_unique']} unique) | "
        f"labels={m['labels_total']} ({m['labels_unique']} unique)"
    )

    shown = [f for f in report["findings"] if not (own_only and f["tag"] == "PROT")]
    if not shown:
        print("\nFindings: 0 (no issues flagged under active profile).")
        return

    print(f"\nFindings ({len(shown)} shown):")
    for f in shown[:60]:
        loc = f"{pathlib.Path(f['path'].split(':')[-1]).name}:{f['line']}:{f['column']}"
        match_str = f" [{f['match']}]" if f["match"] else ""
        print(f"  {f['tag']} {f['severity']:<7s} {f['rule_id']} {loc}{match_str} - {f['message']}")
    if len(shown) > 60:
        print(f"  ... ({len(shown) - 60} additional findings omitted; use --json for full output)")


def _print_comparison(comp: EvidenceComparison, before_rep: dict, after_rep: dict) -> None:
    print("=" * 74)
    print("BEFORE vs. AFTER EVIDENCE PARITY & STYLE SCORECARD")
    print("=" * 74)
    bm, am = before_rep["metrics"], after_rep["metrics"]

    def fmt(val, digits: int = 0) -> str:
        if val is None:
            return "n/a"
        return f"{val:,.{digits}f}"

    rows = [
        ("Prose words", fmt(bm["prose_words"]), fmt(am["prose_words"])),
        ("Words / heading", fmt(bm["words_per_heading"]), fmt(am["words_per_heading"])),
        ("Subsubsections", str(bm["headings"]["subsubsection"]), str(am["headings"]["subsubsection"])),
        ("Paragraph headings", str(bm["headings"]["paragraph"]), str(am["headings"]["paragraph"])),
        ("Scaffolding mass", str(bm.get("total_scaffolding_mass", "n/a")), str(am.get("total_scaffolding_mass", "n/a"))),
        ("Semicolons / 1k words", fmt(bm["semicolons_per_1k"], 2), fmt(am["semicolons_per_1k"], 2)),
        ("Em-dashes / 1k words", fmt(bm["emdashes_per_1k"], 2), fmt(am["emdashes_per_1k"], 2)),
        ("Flagged findings", str(len(before_rep["findings"])), str(len(after_rep["findings"]))),
    ]
    print(f"{'Metric':<28s} | {'Before':>12s} | {'After':>12s}")
    print("-" * 58)
    for label, b_v, a_v in rows:
        print(f"{label:<28s} | {b_v:>12s} | {a_v:>12s}")
    print("-" * 58)

    if comp.unfollowed_inputs_warning:
        print("[COVERAGE WARNING] Entry file contains \\input/\\include but --follow-inputs was not passed!")
    if comp.format_mismatch:
        print("[ALERT] File format mismatch between BEFORE and AFTER inputs.")
    if comp.protected_modified:
        print("[ALERT] Protected text range or track-change annotation was modified!")
    if comp.input_order_changed:
        print("[ALERT] \\input / \\include file sequence changed.")
    if comp.display_math_order_changed:
        print("[ALERT] Display equation sequence/row order changed!")
    if comp.result_number_order_changed:
        print("[ALERT] Relative order of empirical decimal/percentage values changed!")
    if comp.unresolved_before or comp.unresolved_after:
        print(f"[ALERT] Unresolved inputs prevented complete project check: {comp.unresolved_before + comp.unresolved_after}")

    for d in comp.diffs:
        if d.changed:
            print(f"[DIFF] {d.name}:")
            if d.removed:
                print(f"    Removed/decreased: {d.removed}")
            if d.added:
                print(f"    Added/increased:   {d.added}")

    for rd in comp.review_diffs:
        if rd.changed:
            print(f"[REVIEW] {rd.name} (verify epistemic intent):")
            if rd.removed:
                print(f"    Removed/decreased: {rd.removed}")
            if rd.added:
                print(f"    Added/increased:   {rd.added}")

    if not comp.has_integrity_changes:
        print(
            "[PASS] Tracked evidence parity verified (citations, labels, cross-refs, math tokens & display order, "
            "numbers & table row bindings, macros, logical qualifiers, theorem envs, protected text)."
        )
        print("       Limitation: Full semantic equivalence and proof validity still require author verification.")


def main(argv: list[str] | None = None) -> int:
    _configure_utf8()
    profiles_data = load_profiles()
    valid_profiles = sorted(profiles_data.get("profiles", {}).keys())

    parser = argparse.ArgumentParser(
        description="LaTeX- and Markdown-aware exposition linter and evidence-parity auditor."
    )
    parser.add_argument("files", nargs="+", help="Manuscript path(s) or git:<rev>:<path>; pass two specs with --compare")
    parser.add_argument("--profile", choices=valid_profiles, default=profiles_data.get("default_profile", "stats-journal"))
    parser.add_argument("--compare", action="store_true", help="Compare BEFORE and AFTER manuscripts for evidence parity")
    parser.add_argument("--declared-deltas", help="Optional JSON file declaring authorized inventory deltas")
    parser.add_argument("--follow-inputs", action="store_true", help="Recursively follow \\input and \\include within project root")
    parser.add_argument("--peer-tex-dir", help="Optional folder of K=3..15 matched accepted peer .tex sources/archives (e.g. reviews/peers/tex_src)")
    parser.add_argument("--peer-fingerprint", help="Optional precomputed peer_tex_fingerprint.json baseline")
    parser.add_argument("--save-peer-fingerprint", help="Optional path to save computed peer_tex_fingerprint.json")
    parser.add_argument("--venue", default="target venue", help="Target venue label for peer .tex calibration directives (e.g. ICML, JASA)")
    parser.add_argument("--ratchet-init", help="Initialize L0-L5 monotonic ratchet checkpoint JSON at this path")
    parser.add_argument("--ratchet-verify", help="Verify non-regression against existing ratchet checkpoint JSON")
    parser.add_argument("--ratchet-rebaseline", help="Start a new Ratchet Epoch on this lock JSON after an archive-backed overhaul")
    parser.add_argument("--ratchet-restore", help="Record an explicit archive restore on this lock JSON without oscillation failure")
    parser.add_argument("--archive-id", default="", help="Verified v0 archive ID required for --ratchet-rebaseline / --ratchet-restore")
    parser.add_argument("--overhaul-diagnose", action="store_true", help="Run Phase-I Zero-Sunk-Cost Overhaul & Reverse-Outline diagnosis")
    parser.add_argument("--crosswalk", action="store_true", help="Compute deterministic Old -> New section/theorem/figure crosswalk between two .tex specs")
    parser.add_argument("--ratchet-advance", action="store_true", help="Advance ratchet lock checkpoint if verification passes")
    parser.add_argument("--layer", choices=list(ORDERED_LAYERS), default="L4", help="Active editing layer for --ratchet-verify (L0..L5)")
    parser.add_argument("--reopen-tickets", help="Optional JSON file of PI-signed reopen tickets for lower-layer edits")
    parser.add_argument("--own-only", action="store_true", help="Hide findings inside protected (% aw:protect) ranges")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero on integrity diffs or newly introduced ERROR/WARNING findings")
    parser.add_argument("--fail-on-existing-warnings", action="store_true", help="In --compare --strict, also fail on pre-existing warnings")
    parser.add_argument("--encoding", default="utf-8-sig", help="File encoding (default: utf-8-sig)")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON to stdout")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    args = parser.parse_args(argv)
    profile_name, profile = get_profile(args.profile)

    def _discover_peer_sources(root_dir: pathlib.Path) -> list[pathlib.Path]:
        children = sorted(root_dir.iterdir())
        subdirs = [c for c in children if c.is_dir() and not c.name.startswith(".")]
        archives = [c for c in children if c.is_file() and c.name.lower().endswith((".tar.gz", ".tgz", ".tar", ".gz"))]
        tex_files = [c for c in children if c.is_file() and c.name.lower().endswith((".tex", ".ltx"))]
        if subdirs or archives:
            return subdirs + archives + tex_files
        return tex_files

    peer_fp: dict | None = None
    if args.peer_fingerprint:
        pf_path = pathlib.Path(args.peer_fingerprint)
        if not pf_path.is_file():
            print(f"Error: --peer-fingerprint file not found: {pf_path}", file=sys.stderr)
            return EXIT_IO_OR_PARSE
        peer_fp = json.loads(pf_path.read_text(encoding="utf-8"))
    elif args.peer_tex_dir:
        pt_dir = pathlib.Path(args.peer_tex_dir)
        if not pt_dir.is_dir():
            print(f"Error: --peer-tex-dir directory not found: {pt_dir}", file=sys.stderr)
            return EXIT_IO_OR_PARSE
        peer_fp = build_peer_tex_fingerprint(_discover_peer_sources(pt_dir), venue=args.venue)
        if args.save_peer_fingerprint:
            out_pf = pathlib.Path(args.save_peer_fingerprint)
            out_pf.parent.mkdir(parents=True, exist_ok=True)
            out_pf.write_text(json.dumps(peer_fp, indent=2, ensure_ascii=False), encoding="utf-8")

    try:
        if args.compare:
            if len(args.files) != 2:
                print("Error: --compare requires exactly two specs: <before> <after>.", file=sys.stderr)
                return EXIT_USAGE
            s_before, s_after = args.files[0], args.files[1]
            for sp in (s_before, s_after):
                if not _check_spec_exists(sp):
                    print(f"Error: file not found: {sp}", file=sys.stderr)
                    return EXIT_IO_OR_PARSE

            declared_deltas = None
            if args.declared_deltas:
                dp = pathlib.Path(args.declared_deltas)
                if not dp.is_file():
                    print(f"Error: declared deltas file not found: {dp}", file=sys.stderr)
                    return EXIT_IO_OR_PARSE
                declared_deltas = json.loads(dp.read_text(encoding="utf-8"))

            b_docs, b_unres = lex_file(s_before, encoding=args.encoding, follow_inputs=args.follow_inputs)
            a_docs, a_unres = lex_file(s_after, encoding=args.encoding, follow_inputs=args.follow_inputs)
            b_rep = analyze_documents(b_docs, profile_name, profile, b_unres, peer_fingerprint=peer_fp)
            a_rep = analyze_documents(a_docs, profile_name, profile, a_unres, peer_fingerprint=peer_fp)
            comp = compare_documents(b_docs, a_docs, b_unres, a_unres, declared_deltas=declared_deltas)
            displacement_info = None
            if peer_fp is not None and b_docs and a_docs and a_docs[0].is_tex:
                displacement_info = compare_candidate_to_peer_fingerprint(
                    "\n".join(d.raw for d in a_docs),
                    peer_fp,
                    before_source="\n".join(d.raw for d in b_docs),
                ).get("displacement_check")

            new_warn_counter = _finding_signatures(a_rep) - _finding_signatures(b_rep)
            has_new_warnings = sum(new_warn_counter.values()) > 0
            has_any_after_warnings = sum(_finding_signatures(a_rep).values()) > 0

            if args.json:
                payload = {
                    "schema_version": "2.0",
                    "mode": "compare",
                    "evidence_changed": comp.has_integrity_changes,
                    "format_mismatch": comp.format_mismatch,
                    "protected_modified": comp.protected_modified,
                    "input_order_changed": comp.input_order_changed,
                    "display_math_order_changed": comp.display_math_order_changed,
                    "result_number_order_changed": comp.result_number_order_changed,
                    "unfollowed_inputs_warning": comp.unfollowed_inputs_warning,
                    "newly_introduced_warnings": sum(new_warn_counter.values()),
                    "inventory_diffs": [
                        {"inventory": d.name, "removed": d.removed, "added": d.added}
                        for d in comp.diffs
                        if d.changed
                    ],
                    "review_diffs": [
                        {"inventory": d.name, "removed": d.removed, "added": d.added}
                        for d in comp.review_diffs
                        if d.changed
                    ],
                    "before": b_rep,
                    "after": a_rep,
                    "displacement_check": displacement_info,
                }
                print(json.dumps(payload, indent=2, ensure_ascii=False))
            else:
                _print_comparison(comp, b_rep, a_rep)
                if displacement_info and displacement_info.get("displacement_detected"):
                    print(
                        "[ALERT] Scaffolding displacement detected: removing \\paragraph headings while adding bold pseudo-headings/callouts kept total scaffolding mass elevated!"
                    )
                print()
                _print_human_report(a_rep, own_only=args.own_only)

            if args.strict:
                if b_unres or a_unres or comp.unfollowed_inputs_warning:
                    return EXIT_IO_OR_PARSE
                warn_fail = has_any_after_warnings if args.fail_on_existing_warnings else has_new_warnings
                if comp.has_integrity_changes or warn_fail:
                    return EXIT_FINDINGS
            return EXIT_OK

        if args.crosswalk:
            if len(args.files) != 2:
                print("Error: --crosswalk requires two specs: <before.tex> <after.tex>.", file=sys.stderr)
                return EXIT_USAGE
            b_docs, _ = lex_file(args.files[0], encoding=args.encoding, follow_inputs=args.follow_inputs)
            a_docs, _ = lex_file(args.files[1], encoding=args.encoding, follow_inputs=args.follow_inputs)
            cw = compute_structural_crosswalk("\n".join(d.raw for d in b_docs), "\n".join(d.raw for d in a_docs))
            print(json.dumps(cw, indent=2, ensure_ascii=False))
            return EXIT_OK if cw["valid"] else EXIT_FINDINGS

        if args.overhaul_diagnose:
            raw_p = args.files[0]
            if not _check_spec_exists(raw_p):
                print(f"Error: file not found: {raw_p}", file=sys.stderr)
                return EXIT_IO_OR_PARSE
            docs, _ = lex_file(raw_p, encoding=args.encoding, follow_inputs=args.follow_inputs)
            ov = diagnose_manuscript_overhaul("\n".join(d.raw for d in docs), doc_id=pathlib.Path(raw_p.split(":")[-1]).name)
            print(json.dumps(ov, indent=2, ensure_ascii=False))
            return EXIT_FINDINGS if (args.strict and ov["recommend_phase1_overhaul"]) else EXIT_OK

        if args.ratchet_init or args.ratchet_verify or args.ratchet_rebaseline or args.ratchet_restore:
            raw_p = args.files[0]
            if not _check_spec_exists(raw_p):
                print(f"Error: file not found: {raw_p}", file=sys.stderr)
                return EXIT_IO_OR_PARSE
            docs, unres = lex_file(raw_p, encoding=args.encoding, follow_inputs=args.follow_inputs)
            if args.ratchet_init:
                r_out = init_ratchet_lock(docs, profile_name, profile, pathlib.Path(args.ratchet_init), unres, peer_fp)
                print(json.dumps(r_out, indent=2, ensure_ascii=False))
                return EXIT_OK
            if args.ratchet_rebaseline or args.ratchet_restore:
                target_lp = pathlib.Path(args.ratchet_rebaseline or args.ratchet_restore)
                op_kind = "rebaseline_epoch" if args.ratchet_rebaseline else "restore_archive"
                r_reb = rebaseline_ratchet_epoch(
                    docs,
                    profile_name,
                    profile,
                    target_lp,
                    archive_id=args.archive_id,
                    operation=op_kind,
                    unresolved_inputs=unres,
                    peer_fingerprint=peer_fp,
                )
                print(json.dumps(r_reb, indent=2, ensure_ascii=False))
                return EXIT_OK
            tickets = (
                json.loads(pathlib.Path(args.reopen_tickets).read_text(encoding="utf-8"))
                if args.reopen_tickets
                else None
            )
            r_ver = verify_and_advance_ratchet(
                docs,
                profile_name,
                profile,
                pathlib.Path(args.ratchet_verify),
                target_layer=args.layer,
                unresolved_inputs=unres,
                peer_fingerprint=peer_fp,
                reopen_tickets=tickets,
                advance=args.ratchet_advance,
            )
            print(json.dumps(r_ver, indent=2, ensure_ascii=False))
            return EXIT_OK if r_ver["passed"] else EXIT_FINDINGS

        reports = []
        any_unres = False
        any_strict_fail = False
        for raw_p in args.files:
            if not _check_spec_exists(raw_p):
                print(f"Error: file not found: {raw_p}", file=sys.stderr)
                return EXIT_IO_OR_PARSE
            docs, unres = lex_file(raw_p, encoding=args.encoding, follow_inputs=args.follow_inputs)
            rep = analyze_documents(docs, profile_name, profile, unres, peer_fingerprint=peer_fp)
            reports.append(rep)
            if unres:
                any_unres = True
            if any(f["severity"] in {"ERROR", "WARNING"} and f["tag"] == "OWN" for f in rep["findings"]):
                any_strict_fail = True

        if args.json:
            out = reports[0] if len(reports) == 1 else {"schema_version": "2.0", "reports": reports}
            print(json.dumps(out, indent=2, ensure_ascii=False))
        else:
            for idx, rep in enumerate(reports):
                if idx > 0:
                    print()
                _print_human_report(rep, own_only=args.own_only)

        if args.strict:
            if any_unres:
                return EXIT_IO_OR_PARSE
            if any_strict_fail:
                return EXIT_FINDINGS
        return EXIT_OK

    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_IO_OR_PARSE


if __name__ == "__main__":
    sys.exit(main())
