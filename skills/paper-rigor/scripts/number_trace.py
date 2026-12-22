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


def _strip_inactive_tex_conditionals(text: str) -> str:
    """Strip `\\begin{comment}...\\end{comment}` and inactive `\\iffalse`/`\\if0`/`\\iftrue` conditional branches."""
    no_comment_env = re.sub(
        r"\\begin\s*\{\s*comment\s*\}[\s\S]*?\\end\s*\{\s*comment\s*\}",
        lambda m: "\n" if "\n" in m.group(0) else " ",
        text,
        flags=re.I,
    )
    tok_re = re.compile(r"\\(?:iffalse|iftrue|if0|if[A-Za-z@]+|else|fi)(?![A-Za-z@])")
    out: list[str] = []
    cond_stack: list[tuple[str, bool]] = []
    last = 0

    def _is_emitting() -> bool:
        return cond_stack[-1][1] if cond_stack else True

    for m in tok_re.finditer(no_comment_env):
        start = m.start()
        bs = 0
        j = start - 1
        while j >= 0 and no_comment_env[j] == "\\":
            bs += 1
            j -= 1
        if bs % 2 == 1:
            continue
        seg = no_comment_env[last:start]
        if _is_emitting():
            out.append(seg)
        elif "\n" in seg:
            out.append("\n")
        else:
            out.append(" ")

        tok = m.group(0)
        parent_emit = _is_emitting()
        if tok in {r"\iffalse", r"\if0"}:
            cond_stack.append(("false", False))
            out.append(" ")
        elif tok == r"\iftrue":
            cond_stack.append(("true", parent_emit))
            out.append(" ")
        elif tok.startswith(r"\if"):
            cond_stack.append(("other", parent_emit))
            if parent_emit:
                out.append(tok)
        elif tok == r"\else":
            if cond_stack:
                kind, _ = cond_stack.pop()
                outer_emit = _is_emitting()
                if kind == "false":
                    cond_stack.append(("false_else", outer_emit))
                    out.append(" ")
                elif kind == "true":
                    cond_stack.append(("true_else", False))
                    out.append(" ")
                else:
                    cond_stack.append((f"{kind}_else", outer_emit))
                    if outer_emit:
                        out.append(tok)
            elif parent_emit:
                out.append(tok)
        elif tok == r"\fi":
            if cond_stack:
                kind, _ = cond_stack.pop()
                if kind.startswith("other") and _is_emitting():
                    out.append(tok)
                else:
                    out.append(" ")
            elif parent_emit:
                out.append(tok)
        last = m.end()

    tail = no_comment_env[last:]
    if _is_emitting():
        out.append(tail)
    elif "\n" in tail:
        out.append("\n")
    return "".join(out)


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
    return _strip_inactive_tex_conditionals("\n".join(lines))


@dataclass(frozen=True)
class ParsedTableCell:
    table_label: str
    row_index: int
    col_index: int
    row_header: str
    col_header: str
    row_text: str
    cell_text: str
    is_multicolumn: bool = False
    tabular_id: int = 0
    is_header_row: bool = False


def _split_unescaped(text: str, sep: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    i = 0
    n = len(text)
    sep_len = len(sep)
    while i < n:
        ch = text[i]
        if ch == "\\":
            if text[i : i + sep_len] == sep and sep == r"\\":
                if depth == 0:
                    parts.append("".join(buf))
                    buf = []
                    i += sep_len
                    continue
            if i + 1 < n:
                buf.append(text[i : i + 2])
                i += 2
                continue
        if ch == "{":
            depth += 1
        elif ch == "}" and depth > 0:
            depth -= 1
        if depth == 0 and text[i : i + sep_len] == sep:
            parts.append("".join(buf))
            buf = []
            i += sep_len
            continue
        buf.append(ch)
        i += 1
    parts.append("".join(buf))
    return parts


def _normalize_identifier_text(raw: str) -> str:
    s = raw.replace(r"\_", "_")
    return re.sub(r"\\textunderscore(?:\{\}|\s+|(?![A-Za-z]))", "_", s)


def _clean_cell_label(raw: str) -> str:
    s = _normalize_identifier_text(raw)
    s = re.sub(r"\\(?:textbf|textit|emph|textrm|texttt|mathrm)\s*\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\(?:toprule|midrule|bottomrule|hline|cline\{[^}]*\}|cmidrule(?:\([^)]*\))?\{[^}]*\})", " ", s)
    s = s.replace("~", " ")
    return re.sub(r"\s+", " ", s).strip()


def _identifier_boundary_match(needle: str, haystack: str) -> bool:
    """Match `needle` in `haystack` with strict identifier boundaries (`A` never matches `A_baseline` or `A\\_baseline`)."""
    n = _normalize_identifier_text(needle).strip()
    h = _normalize_identifier_text(haystack)
    if not n:
        return False
    pat = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(n)}(?![A-Za-z0-9_])", re.I)
    return bool(pat.search(h))


def _consume_braced_group(text: str, pos: int) -> tuple[str, int] | None:
    n = len(text)
    while pos < n and text[pos].isspace():
        pos += 1
    if pos >= n or text[pos] != "{":
        return None
    depth = 0
    i = pos
    buf: list[str] = []
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            if depth >= 1:
                buf.append(text[i : i + 2])
            i += 2
            continue
        if ch == "{":
            if depth >= 1:
                buf.append(ch)
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return "".join(buf), i + 1
            buf.append(ch)
        else:
            if depth >= 1:
                buf.append(ch)
        i += 1
    return None


def _strip_multicolumn_spans(text: str) -> str:
    """Remove `\\multicolumn{cols}{align}{content}` spans when `allow_multicolumn` is False."""
    mc_head = re.compile(r"\\multicolumn(?![A-Za-z@])")
    out: list[str] = []
    idx = 0
    while True:
        m = mc_head.search(text, idx)
        if not m:
            out.append(text[idx:])
            break
        out.append(text[idx : m.start()])
        g1 = _consume_braced_group(text, m.end())
        g2 = _consume_braced_group(text, g1[1]) if g1 else None
        g3 = _consume_braced_group(text, g2[1]) if g2 else None
        if g3 is not None:
            out.append(" ")
            idx = g3[1]
        else:
            out.append(m.group(0))
            idx = m.end()
    return "".join(out)


def _parse_multicolumn_cell(cell_raw: str) -> tuple[int, str] | None:
    s = cell_raw.strip()
    m = re.match(r"^\\multicolumn(?![A-Za-z@])", s)
    if not m:
        return None
    g1 = _consume_braced_group(s, m.end())
    g2 = _consume_braced_group(s, g1[1]) if g1 else None
    g3 = _consume_braced_group(s, g2[1]) if g2 else None
    if g1 is None or g3 is None or not g1[0].strip().isdigit():
        return None
    if s[g3[1] :].strip():
        return (max(1, min(20, int(g1[0].strip()))), s)
    return (max(1, min(20, int(g1[0].strip()))), g3[0].strip())


def _parse_latex_tables(active_text: str) -> list[ParsedTableCell]:
    """Parse LaTeX `table`/`tabular` blocks into (tabular_id, table_label, row_index, col_index, row_header, col_header, cell_text)."""
    cells: list[ParsedTableCell] = []
    float_re = re.compile(r"\\begin\{(table\*?)\}([\s\S]*?)\\end\{\1\}", re.I)
    tab_re = re.compile(r"\\begin\{(tabular[*x]?)\}(?:\{[^}]*\})*\{[^}]*\}([\s\S]*?)\\end\{\1\}", re.I)

    consumed_spans: list[tuple[int, int]] = []
    tab_counter = 0

    def _harvest_tabular(tab_body: str, tbl_label: str) -> None:
        nonlocal tab_counter
        tab_counter += 1
        cur_tab_id = tab_counter
        raw_rows = _split_unescaped(tab_body, r"\\")
        logical_rows: list[tuple[str, list[tuple[str, bool]]]] = []
        for rr in raw_rows:
            cleaned_rr = re.sub(
                r"^\s*(?:\\(?:toprule|midrule|bottomrule|hline|cline\{[^}]*\}|cmidrule(?:\([^)]*\))?\{[^}]*\})\s*)+",
                "",
                rr,
            ).strip()
            cleaned_rr = re.sub(r"^\[[^\]]*\]\s*", "", cleaned_rr).strip()
            if not cleaned_rr:
                continue
            raw_cols = _split_unescaped(cleaned_rr, "&")
            expanded: list[tuple[str, bool]] = []
            for rc in raw_cols:
                rc_s = rc.strip()
                mc_parsed = _parse_multicolumn_cell(rc_s)
                if mc_parsed is not None:
                    span_k, mc_inner = mc_parsed
                    expanded.extend([(mc_inner, True)] * span_k)
                elif r"\multicolumn" in rc_s:
                    expanded.append((rc_s, True))
                else:
                    expanded.append((rc_s, False))
            if any(_clean_cell_label(c_txt) for c_txt, _ in expanded):
                logical_rows.append((cleaned_rr, expanded))

        if not logical_rows:
            return
        first_val_cells = [_clean_cell_label(c_txt) for c_txt, _ in logical_rows[0][1][1:] if _clean_cell_label(c_txt)]
        first_row_is_data = len(logical_rows) == 1 or (
            bool(first_val_cells)
            and all(bool(re.match(r"^[-+]?(?:\d+\.\d+|\.\d+|\d+)(?:[eE][-+]?\d+)?(?:\s*\\?%)?$", vc)) for vc in first_val_cells)
        )
        header_cols = [] if first_row_is_data else [_clean_cell_label(c_txt) for c_txt, _ in logical_rows[0][1]]
        for r_idx, (r_raw, cols) in enumerate(logical_rows, start=1):
            r_hdr = _clean_cell_label(cols[0][0]) if cols else ""
            is_hdr = (r_idx == 1) and not first_row_is_data
            for c_idx, (c_txt, is_mc) in enumerate(cols, start=1):
                c_hdr = header_cols[c_idx - 1] if c_idx - 1 < len(header_cols) else ""
                cells.append(
                    ParsedTableCell(
                        table_label=tbl_label,
                        row_index=r_idx,
                        col_index=c_idx,
                        row_header=r_hdr,
                        col_header=c_hdr,
                        row_text=r_raw,
                        cell_text=c_txt,
                        is_multicolumn=is_mc,
                        tabular_id=cur_tab_id,
                        is_header_row=is_hdr,
                    )
                )

    for fm in float_re.finditer(active_text):
        consumed_spans.append((fm.start(), fm.end()))
        f_body = fm.group(2)
        lbl_m = re.search(r"\\label\{([^}]+)\}", f_body)
        t_lbl = lbl_m.group(1).strip() if lbl_m else ""
        for tm in tab_re.finditer(f_body):
            _harvest_tabular(tm.group(2), t_lbl)

    for tm in tab_re.finditer(active_text):
        if any(s <= tm.start() and tm.end() <= e for s, e in consumed_spans):
            continue
        _harvest_tabular(tm.group(2), "")

    return cells


def _token_regex_variants(disp: str) -> list[re.Pattern[str]]:
    clean = disp.strip()
    variants = [clean]
    if clean.endswith("%") and not clean.endswith("\\%"):
        variants.append(clean[:-1] + "\\%")
    is_pct_tok = clean.endswith("%")
    pats: list[re.Pattern[str]] = []
    for v in variants:
        if is_pct_tok:
            tail = r"(?![A-Za-z0-9_])"
        else:
            tail = r"(?![A-Za-z0-9_]|(?:\.\d)|(?:,\d{3})|(?:\s*\\%)|(?:\s*%))"
        pats.append(re.compile(rf"(?<![A-Za-z0-9_.\-+])(?<!\d,){re.escape(v)}{tail}"))
    return pats


def _count_exact_signed_tokens(active_text: str, disp: str) -> int:
    seen_spans: set[tuple[int, int]] = set()
    for pat in _token_regex_variants(disp):
        for m in pat.finditer(active_text):
            seen_spans.add((m.start(), m.end()))
    return len(seen_spans)


def _manuscript_has_exact_signed_token(active_text: str, disp: str) -> bool:
    return any(pat.search(active_text) for pat in _token_regex_variants(disp))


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


def _resolve_contained_path(project_root: pathlib.Path, rel_str: str) -> pathlib.Path | None:
    """Resolve `rel_str` under `project_root` and reject absolute paths, `..` traversal, or external symlinks."""
    if not isinstance(rel_str, str) or not rel_str.strip():
        return None
    rel_p = pathlib.Path(rel_str)
    if rel_p.is_absolute():
        return None
    root_res = project_root.resolve()
    joined = project_root / rel_p
    try:
        resolved = joined.resolve()
        if not resolved.is_relative_to(root_res):
            return None
    except (OSError, ValueError):
        return None
    return resolved


def _load_active_tex_and_tables(tex_fp: pathlib.Path, root_res: pathlib.Path) -> tuple[str, list[ParsedTableCell]]:
    """Read `tex_fp` and any in-project `\\input`/`\\include` children so multi-file tables are parsed."""
    if tex_fp.suffix.lower() in {".tex", ".ltx"}:
        docs, _ = lex_file(tex_fp, follow_inputs=True)
        chunks: list[str] = []
        for d in docs:
            try:
                d_res = pathlib.Path(d.path).resolve()
                if d_res.is_relative_to(root_res):
                    chunks.append(_strip_active_tex_comments(d.raw))
            except (OSError, ValueError):
                continue
        active = "\n".join(chunks) if chunks else _strip_active_tex_comments(tex_fp.read_text(encoding="utf-8", errors="ignore"))
    else:
        active = _strip_active_tex_comments(tex_fp.read_text(encoding="utf-8", errors="ignore"))
    return active, _parse_latex_tables(active)


def _verify_manuscript_location_binding(
    active_tex: str,
    parsed_tables: list[ParsedTableCell],
    disp: str,
    entry: dict[str, object],
    selector: dict[str, str],
) -> tuple[bool, str, str]:
    """Fail-closed cell-coordinate & location binding verification (zero silent document-wide fallback)."""
    table_label = str(entry.get("table_label") or "").strip()
    row_spec = entry.get("row")
    col_spec = entry.get("table_col")
    context_spec = str(entry.get("context") or "").strip()
    allow_mc = bool(entry.get("allow_multicolumn", False))

    scoped_cells = parsed_tables
    if table_label:
        scoped_cells = [c for c in parsed_tables if c.table_label == table_label]
        if not scoped_cells:
            return False, "UNBOUND", f"Table \\label{{{table_label}}} not found in {entry.get('path')}."

    if table_label and row_spec is None and col_spec is None and not context_spec:
        if len({c.tabular_id for c in scoped_cells}) > 1:
            return False, "AMBIGUOUS", f"Table \\label{{{table_label}}} spans multiple tabular environments; use distinct labels."
        non_mc = [c for c in scoped_cells if (allow_mc or not c.is_multicolumn) and not c.is_header_row]
        hits = [c for c in non_mc if _manuscript_has_exact_signed_token(c.cell_text, disp)]
        if not hits:
            return False, "UNBOUND", f"Token {disp!r} not found in data cells of table \\label{{{table_label}}}."
        if len({(c.tabular_id, c.row_index, c.col_index) for c in hits}) > 1:
            return False, "AMBIGUOUS", f"Token {disp!r} matches multiple cells in table \\label{{{table_label}}}; bind `row` and `table_col`."

        rows_by_key: dict[tuple[int, int], tuple[str, str]] = {}
        for c in non_mc:
            rk = (c.tabular_id, c.row_index)
            if rk not in rows_by_key:
                r_join = " & ".join(x.cell_text for x in non_mc if (x.tabular_id, x.row_index) == rk)
                rows_by_key[rk] = (c.row_header, r_join)
        sel_tokens = [_clean_cell_label(v) for v in selector.values() if str(v).strip()]
        if len(rows_by_key) > 1 and not sel_tokens:
            return False, "AMBIGUOUS", f"Table \\label{{{table_label}}} has {len(rows_by_key)} data rows; bind explicit `row`."
        if sel_tokens:
            matched_sel_rows = [
                (rk, r_hdr, r_txt)
                for rk, (r_hdr, r_txt) in rows_by_key.items()
                if all(_identifier_boundary_match(tok, r_hdr) for tok in sel_tokens)
            ]
            if len(matched_sel_rows) > 1:
                return False, "AMBIGUOUS", f"Selector {selector} matched {len(matched_sel_rows)} rows in \\label{{{table_label}}}; bind `row`."
            hit0 = hits[0]
            if len(matched_sel_rows) == 1:
                rk0, r_hdr0, r_txt0 = matched_sel_rows[0]
                if (hit0.tabular_id, hit0.row_index) != rk0:
                    return (
                        False,
                        "CONTRADICTED",
                        f"Swapped table row detected in \\label{{{table_label}}}: {disp!r} appears in row {hit0.row_header!r}, while selector {selector} row {r_hdr0!r} displays {_clean_cell_label(r_txt0)!r}.",
                    )
                return True, "", ""
            return (
                False,
                "UNBOUND",
                f"Token {disp!r} appears in row {hit0.row_header!r} of \\label{{{table_label}}}, which does not match selector {selector}; bind `row` explicitly.",
            )
        return True, "", ""

    if row_spec is not None or col_spec is not None:
        cand = [c for c in scoped_cells if (allow_mc or not c.is_multicolumn)]
        if row_spec is not None:
            if isinstance(row_spec, int) or (isinstance(row_spec, str) and row_spec.isdigit()):
                r_num = int(row_spec)
                cand = [c for c in cand if c.row_index == r_num]
            else:
                r_needle = _clean_cell_label(str(row_spec))
                exact_hdr = [c for c in cand if c.row_header.lower() == r_needle.lower()]
                cand = exact_hdr if exact_hdr else [c for c in cand if _identifier_boundary_match(r_needle, c.row_header)]
        if col_spec is not None:
            if isinstance(col_spec, int) or (isinstance(col_spec, str) and col_spec.isdigit()):
                c_num = int(col_spec)
                cand = [c for c in cand if c.col_index == c_num]
            else:
                c_needle = _clean_cell_label(str(col_spec))
                exact_col = [c for c in cand if c.col_header.lower() == c_needle.lower()]
                cand = exact_col if exact_col else [c for c in cand if _identifier_boundary_match(c_needle, c.col_header)]
        if not cand:
            return False, "UNBOUND", f"Target table cell (table={table_label or '*'}, row={row_spec!r}, col={col_spec!r}) not found."
        distinct_rows = {(c.tabular_id, c.row_index) for c in cand}
        if len(distinct_rows) > 1:
            return False, "AMBIGUOUS", f"Row selector {row_spec!r} matched {len(distinct_rows)} rows; disambiguate `table_label` and exact `row`."
        if col_spec is not None and len({(c.tabular_id, c.row_index, c.col_index) for c in cand}) > 1:
            return False, "AMBIGUOUS", f"Cell selector (row={row_spec!r}, col={col_spec!r}) matched multiple cells."
        matched_tok_cells = [c for c in cand if _manuscript_has_exact_signed_token(c.cell_text, disp)]
        if len(matched_tok_cells) == 1:
            return True, "", ""
        if len(matched_tok_cells) > 1:
            return False, "AMBIGUOUS", f"Token {disp!r} appears in {len(matched_tok_cells)} columns of row {row_spec!r}; bind `table_col`."
        actual_preview = ", ".join(_clean_cell_label(c.cell_text) for c in cand[:3])
        return False, "CONTRADICTED", f"Bound table cell (row={row_spec!r}) displays {actual_preview!r}, expected {disp!r}."

    if context_spec:
        ctx_needle = _clean_cell_label(context_spec)
        matching_pairs: list[tuple[str, str]] = []
        if scoped_cells and table_label:
            grouped_rows: dict[tuple[int, int], list[ParsedTableCell]] = {}
            for c in scoped_cells:
                grouped_rows.setdefault((c.tabular_id, c.row_index), []).append(c)
            for r_cells in grouped_rows.values():
                raw_join = " & ".join(c.cell_text for c in r_cells)
                allowed_join = " & ".join(
                    c.cell_text if allow_mc else _strip_multicolumn_spans(c.cell_text)
                    for c in r_cells
                    if allow_mc or not c.is_multicolumn
                )
                if _identifier_boundary_match(ctx_needle, _clean_cell_label(raw_join)):
                    matching_pairs.append((allowed_join, raw_join))
        else:
            for ln in active_tex.splitlines():
                if _identifier_boundary_match(ctx_needle, _clean_cell_label(ln)):
                    allowed_ln = ln if allow_mc else _strip_multicolumn_spans(ln)
                    matching_pairs.append((allowed_ln, ln))
        if not matching_pairs:
            return False, "UNBOUND", f"Context {context_spec!r} not found in {entry.get('path')}."
        if len(matching_pairs) > 1:
            return False, "AMBIGUOUS", f"Context {context_spec!r} matched {len(matching_pairs)} locations; make `context` unique or bind `table_label` + `row`."
        allowed_seg, raw_seg = matching_pairs[0]
        if _manuscript_has_exact_signed_token(allowed_seg, disp):
            if _count_exact_signed_tokens(allowed_seg, disp) > 1:
                return False, "AMBIGUOUS", f"Token {disp!r} appears multiple times in context {context_spec!r}."
            return True, "", ""
        if not allow_mc and (_manuscript_has_exact_signed_token(raw_seg, disp) or not _clean_cell_label(allowed_seg)):
            return False, "UNBOUND", f"Token {disp!r} in context {context_spec!r} is inside \\multicolumn without allow_multicolumn=True."
        return False, "CONTRADICTED", f"Declared context {context_spec!r} displays {_clean_cell_label(allowed_seg)!r}, expected {disp!r}."

    allowed_tex = active_tex if allow_mc else _strip_multicolumn_spans(active_tex)
    total_occ = _count_exact_signed_tokens(allowed_tex, disp)
    if total_occ == 0:
        return False, "UNBOUND", f"Signed token {disp!r} not found in active non-multicolumn text of {entry.get('path')}."

    # Selector-only mode: cross-check against parsed table cells & prevent swapped-row, multicolumn, or duplicate-value false passes
    if parsed_tables:
        data_cells = [c for c in parsed_tables if not c.is_header_row]
        non_mc_hits = [c for c in data_cells if (allow_mc or not c.is_multicolumn) and _manuscript_has_exact_signed_token(c.cell_text, disp)]
        mc_hits = [c for c in data_cells if c.is_multicolumn and _manuscript_has_exact_signed_token(c.cell_text, disp)]
        if mc_hits and not non_mc_hits and not allow_mc:
            return False, "UNBOUND", f"Token {disp!r} appears only inside a \\multicolumn cell; bind explicit `row`/`context`."

        sel_tokens = [_clean_cell_label(v) for v in selector.values() if str(v).strip()]
        if sel_tokens:
            rows_by_key_all: dict[tuple[int, int], tuple[str, str]] = {}
            for c in data_cells:
                if allow_mc or not c.is_multicolumn:
                    rk = (c.tabular_id, c.row_index)
                    if rk not in rows_by_key_all:
                        r_join = " & ".join(
                            x.cell_text
                            for x in data_cells
                            if (x.tabular_id, x.row_index) == rk and (allow_mc or not x.is_multicolumn)
                        )
                        rows_by_key_all[rk] = (c.row_header, r_join)
            matched_sel_rows_all: list[tuple[str, str]] = []
            other_token_rows: list[str] = []
            for (tid, r_idx), (r_hdr, r_txt) in rows_by_key_all.items():
                is_sel = all(_identifier_boundary_match(tok, r_hdr) for tok in sel_tokens)
                row_has_tok = any(
                    (allow_mc or not c.is_multicolumn) and _manuscript_has_exact_signed_token(c.cell_text, disp)
                    for c in data_cells
                    if c.tabular_id == tid and c.row_index == r_idx
                )
                if is_sel:
                    matched_sel_rows_all.append((r_hdr, r_txt))
                elif row_has_tok:
                    other_token_rows.append(r_hdr)

            if matched_sel_rows_all:
                if len(matched_sel_rows_all) > 1:
                    return False, "AMBIGUOUS", f"Selector {selector} matched {len(matched_sel_rows_all)} table rows; bind `table_label` + `row`."
                r_hdr0, r_txt0 = matched_sel_rows_all[0]
                if not _manuscript_has_exact_signed_token(r_txt0, disp):
                    if other_token_rows:
                        return (
                            False,
                            "CONTRADICTED",
                            f"Swapped table row detected: {disp!r} appears in row {other_token_rows[0]!r}, while selector {selector} row {r_hdr0!r} displays {_clean_cell_label(r_txt0)!r}.",
                        )
                    return False, "CONTRADICTED", f"Selector {selector} row {r_hdr0!r} displays {_clean_cell_label(r_txt0)!r}, expected {disp!r}."
                if total_occ > 1:
                    return False, "AMBIGUOUS", f"Token {disp!r} appears {total_occ} times in manuscript; bind `table_label` + `row` + `table_col`."
                return True, "", ""
            if other_token_rows:
                return (
                    False,
                    "UNBOUND",
                    f"Token {disp!r} appears in table row {other_token_rows[0]!r}, which does not match selector {selector}; bind `row` or `context` explicitly.",
                )

    if total_occ > 1:
        return False, "AMBIGUOUS", f"Token {disp!r} appears {total_occ} times in manuscript without `table_label`/`row` or `context` binding."
    return True, "", ""


def verify_trace_manifest(manifest_path: pathlib.Path, project_root: pathlib.Path) -> tuple[list[TraceVerdict], dict[str, str]]:
    root_res = project_root.resolve()
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [TraceVerdict("__manifest__", "UNBOUND", manifest_path.name, "", f"Invalid JSON manifest: {exc}")], {}
    if not isinstance(manifest, dict) or not isinstance(manifest.get("numbers"), list) or len(manifest["numbers"]) == 0:
        return [
            TraceVerdict(
                "__manifest__",
                "UNBOUND",
                manifest_path.name,
                "",
                "Trace manifest must be a JSON object containing a non-empty `numbers` array.",
            )
        ], {}

    items = manifest["numbers"]
    verdicts: list[TraceVerdict] = []
    macros: dict[str, str] = {}
    seen_ids: set[str] = set()
    tex_cache: dict[pathlib.Path, tuple[str, list[ParsedTableCell]]] = {}

    for idx, entry in enumerate(items, start=1):
        if not isinstance(entry, dict):
            verdicts.append(TraceVerdict(f"item_{idx}", "UNBOUND", manifest_path.name, "", "Manifest entry must be a JSON object."))
            continue
        req_keys = ("id", "path", "displayed", "source", "column")
        missing_k = [k for k in req_keys if k not in entry or not str(entry.get(k) or "").strip()]
        if missing_k:
            verdicts.append(
                TraceVerdict(str(entry.get("id") or f"item_{idx}"), "UNBOUND", str(entry.get("path") or ""), str(entry.get("displayed") or ""), f"Missing required manifest fields: {missing_k}")
            )
            continue

        iid = str(entry["id"]).strip()
        rel_tex = str(entry["path"]).strip()
        disp = str(entry["displayed"]).strip()
        if iid in seen_ids:
            verdicts.append(TraceVerdict(iid, "AMBIGUOUS", rel_tex, disp, f"Duplicate manifest entry id {iid!r}."))
            continue
        seen_ids.add(iid)

        clean_disp = disp.replace("\\%", "").rstrip("%").strip()
        try:
            target_dec = decimal.Decimal(clean_disp)
        except decimal.InvalidOperation:
            verdicts.append(TraceVerdict(iid, "UNBOUND", rel_tex, disp, f"Invalid numeric literal {disp!r}."))
            continue
        src_rel = str(entry["source"]).strip()
        selector: dict[str, str] = {str(k): str(v) for k, v in (entry.get("select") or {}).items()} if isinstance(entry.get("select"), dict) else {}
        col = str(entry["column"]).strip()
        disp_decimals = len(clean_disp.split(".")[1]) if "." in clean_disp else 0
        if "decimals" in entry and entry.get("decimals") is not None:
            raw_dec = entry.get("decimals")
            if isinstance(raw_dec, bool) or not (
                isinstance(raw_dec, int) or (isinstance(raw_dec, str) and raw_dec.strip().isdigit())
            ):
                verdicts.append(TraceVerdict(iid, "UNBOUND", rel_tex, disp, f"Invalid non-negative integer decimals specification {raw_dec!r}."))
                continue
            decimals = int(raw_dec)
            if decimals < 0 or decimals != disp_decimals:
                verdicts.append(
                    TraceVerdict(
                        iid,
                        "CONTRADICTED",
                        rel_tex,
                        disp,
                        f"Declared decimals={decimals} mismatches displayed precision of {disp!r} ({disp_decimals} decimals).",
                    )
                )
                continue
        else:
            decimals = disp_decimals
        transform = entry.get("transform", "identity")
        macro_name = entry.get("macro")

        tex_fp = _resolve_contained_path(root_res, rel_tex)
        if tex_fp is None:
            verdicts.append(TraceVerdict(iid, "UNBOUND", rel_tex, disp, f"Manuscript path {rel_tex!r} escapes project_root."))
            continue
        src_fp = _resolve_contained_path(root_res, src_rel)
        if src_fp is None:
            verdicts.append(TraceVerdict(iid, "UNBOUND", rel_tex, disp, f"Result source path {src_rel!r} escapes project_root."))
            continue
        if not tex_fp.is_file():
            verdicts.append(TraceVerdict(iid, "UNBOUND", rel_tex, disp, f"Manuscript file missing: {rel_tex}"))
            continue
        if not src_fp.is_file():
            verdicts.append(TraceVerdict(iid, "SOURCE_MISSING", rel_tex, disp, f"Result source missing: {src_rel}"))
            continue

        if tex_fp not in tex_cache:
            tex_cache[tex_fp] = _load_active_tex_and_tables(tex_fp, root_res)
        active_tex, parsed_tables = tex_cache[tex_fp]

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

        loc_ok, loc_status, loc_detail = _verify_manuscript_location_binding(
            active_tex,
            parsed_tables,
            disp,
            entry,
            selector,
        )
        if not loc_ok:
            verdicts.append(TraceVerdict(iid, loc_status, rel_tex, disp, loc_detail))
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
