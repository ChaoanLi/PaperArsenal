#!/usr/bin/env python3
"""Decimal-exact manuscript numerical provenance tracer (Discovery & Manifest Verification).

Fixes legacy number_audit flaws:
- Sign-preserving (never uses abs() to mask sign flips).
- Exact Decimal rounding (ROUND_HALF_UP and ROUND_HALF_EVEN) instead of binary float round().
- No global 1 - v complement matching unless explicitly declared on a manifest item.
- Follows \\input / \\include via aw_lint and sees numbers inside \\textbf{...}, \\num{...}, and tables.
- Computes coincidental-match probability p_coinc in Discovery Mode and flags multi-cell hits AMBIGUOUS.
"""
from __future__ import annotations

import argparse
import csv
import decimal
import json
import math
import pathlib
import re
import sys
from dataclasses import asdict, dataclass

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
VENDOR_DIR = SCRIPT_DIR / "_vendor"
SIBLING_DIR = SCRIPT_DIR.parents[1] / "academic-writing" / "scripts"
for cand_dir in (VENDOR_DIR, SIBLING_DIR):
    if cand_dir.is_dir() and str(cand_dir) not in sys.path:
        sys.path.insert(0, str(cand_dir))

from aw_lint.lexer import lex_file

EMPIRICAL_DEC_RE = re.compile(r"(?<![A-Za-z0-9_\\^])([-+]?\d+\.\d+)(%?)(?![A-Za-z0-9_]|\.\d)")
CELL_NUM_RE = re.compile(r"^[-+]?(?:\d+\.\d+|\.\d+|\d+)(?:[eE][-+]?\d+)?$")


@dataclass(frozen=True)
class ResultCell:
    raw: str
    dec: decimal.Decimal
    file: str
    row_index: int
    row_dict: dict[str, str]
    column: str


@dataclass(frozen=True)
class TraceVerdict:
    item_id: str
    status: str  # VERIFIED, ROUNDING_CONSISTENT, CANDIDATE_UNIQUE, AMBIGUOUS, CONTRADICTED, UNBOUND, UNMATCHED, SOURCE_MISSING
    path: str
    displayed: str
    detail: str
    p_coincidental: float | None = None


def _quantize_matches(val: decimal.Decimal, target: decimal.Decimal, decimals: int) -> tuple[bool, bool]:
    """Return (exact_match, rounding_consistent)."""
    if val == target:
        return True, True
    q = decimal.Decimal(10) ** (-decimals)
    for mode in (decimal.ROUND_HALF_UP, decimal.ROUND_HALF_EVEN):
        try:
            if val.quantize(q, rounding=mode) == target:
                return False, True
        except decimal.InvalidOperation:
            continue
    return False, False


def load_result_cells(paths: list[pathlib.Path], exclude: list[str] | None = None) -> list[ResultCell]:
    excl = exclude or []
    files: list[pathlib.Path] = []
    for p in paths:
        if p.is_file():
            files.append(p)
        elif p.is_dir():
            files.extend(sorted(p.rglob("*.csv")))
            files.extend(sorted(p.rglob("*.json")))
    cells: list[ResultCell] = []
    for fp in files:
        if any(w in fp.name for w in excl):
            continue
        if fp.suffix.lower() == ".csv":
            with open(fp, encoding="utf-8-sig", newline="") as fh:
                rows = list(csv.reader(fh))
            if not rows:
                continue
            hdr = [h.strip() for h in rows[0]]
            for r_idx, row in enumerate(rows[1:], start=1):
                r_map = {hdr[i]: row[i].strip() for i in range(min(len(hdr), len(row)))}
                for col_name, raw_val in r_map.items():
                    s_val = raw_val.strip()
                    if CELL_NUM_RE.match(s_val):
                        try:
                            cells.append(ResultCell(s_val, decimal.Decimal(s_val), fp.as_posix(), r_idx, r_map, col_name))
                        except decimal.InvalidOperation:
                            pass
        elif fp.suffix.lower() == ".json":
            try:
                obj = json.loads(fp.read_text(encoding="utf-8"), parse_float=decimal.Decimal)
            except Exception:
                continue
            _flatten_json_cells(obj, fp.as_posix(), "", cells)
    return cells


def _flatten_json_cells(obj: object, file_label: str, prefix: str, out: list[ResultCell]) -> None:
    if isinstance(obj, dict):
        str_fields = {k: str(v) for k, v in obj.items() if isinstance(v, (str, int)) and not isinstance(v, bool)}
        for k, v in obj.items():
            key_path = f"{prefix}.{k}" if prefix else k
            if isinstance(v, (int, float, decimal.Decimal)) and not isinstance(v, bool):
                s_v = str(v)
                try:
                    out.append(ResultCell(s_v, decimal.Decimal(s_v), file_label, 0, str_fields, key_path))
                except decimal.InvalidOperation:
                    pass
            elif isinstance(v, (dict, list)):
                _flatten_json_cells(v, file_label, key_path, out)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _flatten_json_cells(item, file_label, f"{prefix}[{idx}]", out)


def _strip_active_tex_comments(raw: str) -> str:
    lines: list[str] = []
    for line in raw.splitlines():
        i = 0
        n = len(line)
        cut = n
        while i < n:
            if line[i] == "%":
                bs = 0
                j = i - 1
                while j >= 0 and line[j] == "\\":
                    bs += 1
                    j -= 1
                if bs % 2 == 0:
                    cut = i
                    break
            i += 1
        lines.append(line[:cut])
    return "\n".join(lines)


def _manuscript_has_exact_signed_token(active_text: str, disp: str) -> bool:
    clean = disp.strip()
    variants = [clean]
    if clean.endswith("%") and not clean.endswith("\\%"):
        variants.append(clean[:-1] + "\\%")
    for v in variants:
        pat = re.compile(rf"(?<![A-Za-z0-9_.\-+]){re.escape(v)}(?![0-9])")
        if pat.search(active_text):
            return True
    return False


def run_discovery_scan(
    manuscript: pathlib.Path,
    result_paths: list[pathlib.Path],
    follow_inputs: bool = True,
    exclude: list[str] | None = None,
) -> tuple[list[TraceVerdict], list[str]]:
    docs, unres = lex_file(manuscript, follow_inputs=follow_inputs)
    cells = load_result_cells(result_paths, exclude=exclude)

    verdicts: list[TraceVerdict] = []
    idx_counter = 0
    for doc in docs:
        clean_text = _strip_active_tex_comments(doc.raw)
        for m in EMPIRICAL_DEC_RE.finditer(clean_text):
            num_str, pct_sym = m.group(1), m.group(2)
            # Skip obvious width/spacing multipliers right before \textwidth / \linewidth / cm / mm / pt / in
            tail = clean_text[m.end() : m.end() + 18]
            if re.match(r"^\s*(?:\\(?:textwidth|linewidth|columnwidth|paperwidth)|cm|mm|pt|in|em|ex)\b", tail):
                continue
            idx_counter += 1
            decimals = len(num_str.split(".")[1])
            target_dec = decimal.Decimal(num_str)
            is_pct = pct_sym == "%" or tail.startswith("\\%")

            hits: list[ResultCell] = []
            for c in cells:
                cand_val = c.dec * decimal.Decimal(100) if is_pct and abs(c.dec) <= decimal.Decimal(1) else c.dec
                _, ok = _quantize_matches(cand_val, target_dec, decimals)
                if ok:
                    hits.append(c)

            # Coincidental match probability heuristic for d decimals across pool of comparable magnitude
            in_mag = sum(
                1
                for c in cells
                if abs((c.dec * 100 if is_pct and abs(c.dec) <= 1 else c.dec) - target_dec) <= decimal.Decimal(5)
            )
            eff_pool = max(1, in_mag)
            p_coinc = round(1.0 - ((1.0 - (10.0 ** (-decimals))) ** eff_pool), 4)

            item_id = f"D-{idx_counter:03d}"
            disp = f"{num_str}{'%' if is_pct else ''}"
            if not hits:
                verdicts.append(TraceVerdict(item_id, "UNMATCHED", doc.path, disp, "No matching value in result files.", p_coinc))
            elif len(hits) == 1 and p_coinc < 0.05:
                h = hits[0]
                verdicts.append(
                    TraceVerdict(
                        item_id,
                        "CANDIDATE_UNIQUE",
                        doc.path,
                        disp,
                        f"Unique candidate {h.file}:{h.column}={h.raw} (row {h.row_index}); bind in trace.json to certify.",
                        p_coinc,
                    )
                )
            else:
                preview = ", ".join(f"{pathlib.Path(h.file).name}:{h.column}={h.raw}" for h in hits[:3])
                verdicts.append(
                    TraceVerdict(
                        item_id,
                        "AMBIGUOUS",
                        doc.path,
                        disp,
                        f"{len(hits)} candidate cell(s) ({preview}); p_coinc={p_coinc:.3f} — requires explicit row/col selector.",
                        p_coinc,
                    )
                )
    return verdicts, unres


def verify_trace_manifest(manifest_path: pathlib.Path, project_root: pathlib.Path) -> tuple[list[TraceVerdict], dict[str, str]]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    items = manifest.get("numbers", [])
    verdicts: list[TraceVerdict] = []
    macros: dict[str, str] = {}

    for entry in items:
        iid = entry["id"]
        rel_tex = entry["path"]
        disp = str(entry["displayed"]).strip()
        clean_disp = disp.replace("\\%", "").rstrip("%").strip()
        try:
            target_dec = decimal.Decimal(clean_disp)
        except decimal.InvalidOperation:
            verdicts.append(TraceVerdict(iid, "UNBOUND", rel_tex, disp, f"Invalid numeric literal {disp!r}."))
            continue
        src_rel = entry["source"]
        selector: dict[str, str] = {str(k): str(v) for k, v in (entry.get("select") or {}).items()}
        col = entry["column"]
        decimals = int(entry.get("decimals", len(clean_disp.split(".")[1]) if "." in clean_disp else 0))
        transform = entry.get("transform", "identity")
        macro_name = entry.get("macro")

        tex_fp = (project_root / rel_tex).resolve()
        src_fp = (project_root / src_rel).resolve()
        if not tex_fp.is_file():
            verdicts.append(TraceVerdict(iid, "UNBOUND", rel_tex, disp, f"Manuscript file missing: {rel_tex}"))
            continue
        active_tex = _strip_active_tex_comments(tex_fp.read_text(encoding="utf-8", errors="ignore"))
        if not _manuscript_has_exact_signed_token(active_tex, disp):
            verdicts.append(TraceVerdict(iid, "UNBOUND", rel_tex, disp, f"Signed token {disp!r} not found in active text of {rel_tex}."))
            continue
        if not src_fp.is_file():
            verdicts.append(TraceVerdict(iid, "SOURCE_MISSING", rel_tex, disp, f"Result source missing: {src_rel}"))
            continue

        cells = load_result_cells([src_fp])
        matched_cells = [
            c
            for c in cells
            if c.column == col and all(c.row_dict.get(sk) == sv for sk, sv in selector.items())
        ]
        if not matched_cells:
            verdicts.append(TraceVerdict(iid, "SOURCE_MISSING", rel_tex, disp, f"Selector {selector} col={col!r} matched 0 cells in {src_rel}."))
            continue
        if len(matched_cells) > 1:
            verdicts.append(TraceVerdict(iid, "AMBIGUOUS", rel_tex, disp, f"Selector {selector} col={col!r} matched {len(matched_cells)} cells."))
            continue

        cell = matched_cells[0]
        val = cell.dec
        if transform == "percent":
            val = val * decimal.Decimal(100)
        elif transform == "complement":
            val = decimal.Decimal(1) - val
        elif transform != "identity":
            verdicts.append(TraceVerdict(iid, "CONTRADICTED", rel_tex, disp, f"Unsupported transform {transform!r}."))
            continue

        exact, round_ok = _quantize_matches(val, target_dec, decimals)
        tex_safe_disp = re.sub(r"(?<!\\)%", r"\\%", disp)
        if exact:
            verdicts.append(TraceVerdict(iid, "VERIFIED", rel_tex, disp, f"Exact match with {src_rel}:{col}={cell.raw}."))
            if macro_name:
                macros[macro_name] = tex_safe_disp
        elif round_ok:
            verdicts.append(
                TraceVerdict(
                    iid,
                    "ROUNDING_CONSISTENT",
                    rel_tex,
                    disp,
                    f"Consistent at {decimals} decimals with {src_rel}:{col}={cell.raw}.",
                )
            )
            if macro_name:
                macros[macro_name] = tex_safe_disp
        else:
            verdicts.append(
                TraceVerdict(
                    iid,
                    "CONTRADICTED",
                    rel_tex,
                    disp,
                    f"Manuscript displays {disp!r}, but {src_rel}:{col} under {selector} is {cell.raw} (transformed={val}).",
                )
            )
    return verdicts, macros


EMPIRICAL_DESIGN_OBLIGATIONS: dict[str, tuple[tuple[str, re.Pattern[str]], ...]] = {
    "did": (
        ("parallel_trends_or_pretrend", re.compile(r"\b(?:parallel\s+trends?|pre[- ]?trends?|event[- ]?study|lead\s+coefficients?)\b", re.I)),
        ("clustered_standard_errors", re.compile(r"\b(?:cluster(?:ed)?\s+standard\s+errors?|cluster[- ]?robust|wild\s+cluster)\b", re.I)),
    ),
    "iv": (
        ("first_stage_strength", re.compile(r"\b(?:first[- ]?stage|F[- ]?stat(?:istic)?|Kleibergen[- ]?Paap|Cragg[- ]?Donald|weak\s+instrument)\b", re.I)),
        ("exclusion_restriction", re.compile(r"\b(?:exclusion\s+restriction|exogeneity|monoton(?:icity|e))\b", re.I)),
    ),
    "rdd": (
        ("bandwidth_sensitivity", re.compile(r"\b(?:bandwidth|Calonico|CCT|MSE[- ]?optimal|local\s+linear)\b", re.I)),
        ("density_manipulation_test", re.compile(r"\b(?:McCrary|Cattaneo|manipulation\s+test|bunching|running\s+variable\s+density)\b", re.I)),
    ),
    "rct": (
        ("randomization_or_balance", re.compile(r"\b(?:covariate\s+balance|random(?:ization|ly\s+assigned)|stratified|ITT|intent[- ]?to[- ]?treat)\b", re.I)),
        ("attrition_or_compliance", re.compile(r"\b(?:attrition|non[- ]?compliance|missing(?:ness)?|drop[- ]?out)\b", re.I)),
    ),
}
_CAUSAL_CLAIM_VERB_RE = re.compile(
    r"\b(?:causally\s+(?:drives?|improves?|reduces?|increases?)|causal\s+effect\s+of|proves?\s+that\s+[A-Za-z0-9_ -]{2,35}\s+causes?)\b",
    re.I,
)
_CAUSAL_NEGATION_RE = re.compile(
    r"\b(?:not|no|cannot|can\s+not|never|neither|without|unable\s+to|fail(?:s|ed)?\s+to|do(?:es|id)?\s+not|rather\s+than\s+causal|non[- ]?causal)\b",
    re.I,
)
_CAUSAL_DESIGN_PHRASE_RE = re.compile(
    r"\b(?:randomized\s+(?:controlled|experiment|trial|assignment)|difference[- ]in[- ]differences|instrumental\s+variables?|"
    r"two[- ]stage\s+least\s+squares|regression\s+discontinuity|potential\s+outcomes|do[- ]calculus|propensity\s+score|double\s+machine\s+learning)\b",
    re.I,
)
_CAUSAL_DESIGN_ACRONYM_RE = re.compile(r"\b(?:RCT|DiD|DID|2SLS|RDD|DML)\b")


_PRIOR_WORK_SECTION_HEAD_RE = re.compile(
    r"\\(?P<lvl>section|subsection)\*?\s*(?:\[[^\]]*\])?\s*\{\s*"
    r"(?:related\s+(?:work|literature|studies)|literature\s+review|prior\s+(?:work|literature|studies)|"
    r"previous\s+(?:work|literature|studies)|existing\s+literature|background\s+and\s+related\s+work)\s*\}",
    re.I,
)
_ANY_SECTION_HEAD_RE = re.compile(r"\\(?P<lvl>section|subsection)\*?\s*(?:\[[^\]]*\])?\s*\{", re.I)
_CONTRAST_PRIOR_CLAUSE_RE = re.compile(
    r"\b(?:unlike|in\s+contrast\s+to|contrary\s+to|compared\s+(?:with|to)|whereas)\s+"
    r"(?:prior|previous|earlier|existing|traditional|standard)\s+[^,;.]{1,110},\s*",
    re.I,
)
_SELF_STUDY_PRONOUN_RE = re.compile(r"\b(?:we|our|this\s+(?:paper|study|article|work|manuscript))\b", re.I)
_PRIOR_ATTRIBUTION_CUE_RE = re.compile(
    r"\\cite[pt]?\*?\s*\{|\bet\s+al\.|\b(?:prior|previous|earlier|existing)\s+"
    r"(?:work|studies|literature|papers|experiments|trials|research|authors)\b",
    re.I,
)


def _strip_prior_work_sections(clean_tex: str) -> str:
    """Remove Literature Review / Related Work sections so prior studies' designs do not masquerade as this paper's design."""
    spans_to_drop: list[tuple[int, int]] = []
    for m in _PRIOR_WORK_SECTION_HEAD_RE.finditer(clean_tex):
        lvl = m.group("lvl").lower()
        start = m.start()
        end = len(clean_tex)
        for nxt in _ANY_SECTION_HEAD_RE.finditer(clean_tex, m.end()):
            nxt_lvl = nxt.group("lvl").lower()
            if lvl == "section" and nxt_lvl != "section":
                continue
            end = nxt.start()
            break
        for tail_pat in (r"\\appendix\b", r"\\bibliography\b", r"\\begin\s*\{\s*thebibliography\s*\}", r"\\end\s*\{\s*document\s*\}"):
            tm = re.search(tail_pat, clean_tex[m.end() : end], re.I)
            if tm:
                end = m.end() + tm.start()
        spans_to_drop.append((start, end))
    if not spans_to_drop:
        return clean_tex
    out: list[str] = []
    cursor = 0
    for s, e in spans_to_drop:
        if s > cursor:
            out.append(clean_tex[cursor:s])
        cursor = max(cursor, e)
    out.append(clean_tex[cursor:])
    stripped = "\n".join(out).strip()
    return stripped if stripped else clean_tex


def _extract_own_study_prose(clean_tex: str) -> str:
    """Keep author-owned study prose while removing Related Work sections and pure third-party citation sentences."""
    sec_filtered = _strip_prior_work_sections(clean_tex)
    kept_sents: list[str] = []
    for sent in re.split(r"(?<=[.!?])\s+|\n\s*\n", sec_filtered):
        if not sent.strip():
            continue
        if _PRIOR_ATTRIBUTION_CUE_RE.search(sent) and not _SELF_STUDY_PRONOUN_RE.search(sent):
            continue
        kept_sents.append(_CONTRAST_PRIOR_CLAUSE_RE.sub("", sent))
    own = " ".join(kept_sents).strip()
    return own if own else sec_filtered


def _has_causal_design_cue(text: str) -> bool:
    return bool(_CAUSAL_DESIGN_PHRASE_RE.search(text) or _CAUSAL_DESIGN_ACRONYM_RE.search(text))


def _has_unnegated_causal_overclaim(text: str) -> bool:
    for sent in re.split(r"(?<=[.!?])\s+|\n\s*\n", text):
        if _PRIOR_ATTRIBUTION_CUE_RE.search(sent) and not _SELF_STUDY_PRONOUN_RE.search(sent):
            continue
        for cm in _CAUSAL_CLAIM_VERB_RE.finditer(sent):
            clause_prefix = re.split(r"[,;:]", sent[: cm.start()])[-1][-40:]
            if not _CAUSAL_NEGATION_RE.search(clause_prefix):
                return True
    return False


def audit_empirical_design(tex_text: str, design: str = "auto") -> dict[str, object]:
    """Check empirical causal-identification & reporting obligations (`Auto-Empirical-Research-Skills` standard)."""
    clean = re.sub(r"(?<!\\)%.*", "", tex_text)
    own_prose = _extract_own_study_prose(clean)
    d = design.strip().lower()
    if d == "auto":
        has_explicit_obs = bool(
            re.search(
                r"\b(?:observational\s+(?:data|study|cohort|panel|setting|analysis)|archival\s+(?:data|panel|records|ratings)|cross[- ]sectional\s+survey)\b",
                own_prose,
                re.I,
            )
        )
        if re.search(r"\b(?:difference[- ]in[- ]differences|staggered\s+adoption)\b", own_prose, re.I) or re.search(r"\b(?:DiD|DID)\b", own_prose):
            d = "did"
        elif re.search(r"\b(?:instrumental\s+variables?|two[- ]stage\s+least\s+squares)\b", own_prose, re.I) or re.search(r"\b2SLS\b", own_prose):
            d = "iv"
        elif re.search(r"\b(?:regression\s+discontinuity)\b", own_prose, re.I) or re.search(r"\bRDD\b", own_prose):
            d = "rdd"
        elif re.search(r"\b(?:randomized\s+controlled\s+trial|field\s+experiment)\b", own_prose, re.I) or re.search(r"\bRCT\b", own_prose):
            d = "rct"
        elif has_explicit_obs and not _has_causal_design_cue(own_prose):
            d = "observational"
        else:
            d = "theoretical"

    missing_obligations: list[str] = []
    for ob_name, ob_pat in EMPIRICAL_DESIGN_OBLIGATIONS.get(d, ()):
        if not ob_pat.search(own_prose) and not ob_pat.search(clean):
            missing_obligations.append(ob_name)

    causal_overclaim = False
    if d == "observational" and _has_unnegated_causal_overclaim(own_prose) and not _has_causal_design_cue(own_prose):
        causal_overclaim = True
        missing_obligations.append("observational_causal_verb_restraint")

    return {
        "detected_or_requested_design": d,
        "passed": len(missing_obligations) == 0,
        "causal_overclaim_on_observational": causal_overclaim,
        "missing_identification_obligations": missing_obligations,
    }


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Decimal-exact manuscript numerical provenance tracer & empirical design checker.")
    parser.add_argument("manuscript", help="Main .tex/.md manuscript path")
    parser.add_argument("--results", nargs="*", help="Result CSV/JSON files or directories for discovery scan")
    parser.add_argument("--manifest", help="Explicit trace.json selector manifest for certified verification")
    parser.add_argument("--design", default="", choices=["", "auto", "theoretical", "rct", "did", "iv", "rdd", "observational"], help="Optional empirical causal-identification checklist")
    parser.add_argument("--project-root", default=".", help="Project root for resolving manifest paths (default: .)")
    parser.add_argument("--follow-inputs", action="store_true", help="Follow \\input and \\include in discovery mode")
    parser.add_argument("--exclude", nargs="*", default=[], help="Skip result files containing these substrings")
    parser.add_argument("--emit-macros", help="Write verified LaTeX \\newcommand macros to this .tex file")
    parser.add_argument("--strict", action="store_true", help="Exit 1 on UNMATCHED, CONTRADICTED, AMBIGUOUS, UNBOUND, SOURCE_MISSING, or failed --design")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    macros: dict[str, str] = {}
    unres: list[str] = []
    verdicts: list[TraceVerdict] = []
    if args.manifest:
        verdicts, macros = verify_trace_manifest(pathlib.Path(args.manifest), pathlib.Path(args.project_root))
    elif args.results:
        verdicts, unres = run_discovery_scan(
            pathlib.Path(args.manuscript),
            [pathlib.Path(p) for p in args.results],
            follow_inputs=args.follow_inputs,
            exclude=args.exclude,
        )
    elif not args.design:
        print("Error: specify --manifest <trace.json>, --results <dir/files>, or --design <design>.", file=sys.stderr)
        return 2

    design_report: dict[str, object] | None = None
    if args.design:
        m_path = pathlib.Path(args.manuscript)
        if args.follow_inputs and m_path.suffix.lower() in {".tex", ".ltx"}:
            docs, unres_d = lex_file(m_path, follow_inputs=True)
            for u_item in unres_d:
                if u_item not in unres:
                    unres.append(u_item)
            m_txt = "\n".join(d.raw for d in docs)
        else:
            m_txt = m_path.read_text(encoding="utf-8", errors="ignore")
        design_report = audit_empirical_design(m_txt, design=args.design)
        if unres:
            design_report["unresolved_inputs"] = list(unres)

    if args.emit_macros and macros:
        mp = pathlib.Path(args.emit_macros)
        mp.parent.mkdir(parents=True, exist_ok=True)
        lines = ["% Auto-generated verified result macros (paper-rigor number_trace.py)"]
        for m_name, m_val in sorted(macros.items()):
            cmd = m_name if m_name.startswith("\\") else f"\\{m_name}"
            lines.append(f"\\newcommand{{{cmd}}}{{{m_val}}}")
        mp.write_text("\n".join(lines) + "\n", encoding="utf-8")

    if args.json:
        payload: dict[str, object] = {"schema_version": "1.1", "verdicts": [asdict(v) for v in verdicts]}
        if design_report is not None:
            payload["empirical_design_audit"] = design_report
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        for v in verdicts:
            print(f"[{v.status:<19s}] {v.item_id} {v.path} ({v.displayed}) — {v.detail}")
        if design_report is not None:
            st = "PASS" if design_report["passed"] else "REVIEW"
            print(f"[DESIGN:{st:<11s}] {design_report['detected_or_requested_design']} — missing={design_report['missing_identification_obligations']}")

    bad_states = {"UNMATCHED", "CONTRADICTED", "AMBIGUOUS", "UNBOUND", "SOURCE_MISSING"}
    if args.strict:
        if unres:
            print(f"Error: unresolved TeX inputs prevented full coverage: {unres}", file=sys.stderr)
            return 3
        if any(v.status in bad_states for v in verdicts):
            return 1
        if design_report is not None and not bool(design_report["passed"]):
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
