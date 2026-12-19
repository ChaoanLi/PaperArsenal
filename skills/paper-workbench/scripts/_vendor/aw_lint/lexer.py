"""Unified same-length character-masking lexer for LaTeX and Markdown manuscripts.

Preserves exact character offsets and newline positions so line/column reporting,
sentence-level checks, prose word/punctuation counts, and evidence-preservation
checks all derive from one consistent parse.
"""
from __future__ import annotations

import bisect
import pathlib
import re
import subprocess
from collections import Counter
from dataclasses import dataclass, field

INLINE_TOK = "\ue000"
DISPLAY_TOK = "\ue001"
CITE_TOK = "\ue002"
REF_TOK = CITE_TOK  # Backward-compatible alias; cross-references now use XREF_TOK
CODE_TOK = "\ue003"
XREF_TOK = "\ue004"
FOOT_TOK = "\ue005"

VERBATIM_ENVS = r"verbatim\*?|Verbatim|lstlisting|minted|comment"
TABULAR_ENVS = r"tabular\*?|tabularx|longtable"
TABULAR_LIKE_ENVS = r"tabular\*?|tabularx|longtable|tikzpicture|algorithmic|algorithm2e|algorithm|procedure|function"
FLOAT_ENVS = r"(?:figure|table|wrapfigure|wraptable|sidewaysfigure|sidewaystable)\*?"
DISPLAY_MATH_ENVS = r"(?:equation|align|alignat|gather|multline|flalign|eqnarray|displaymath)\*?"
PROOF_ENVS = ("proof", "IEEEproof", "proofsketch", "proofof", "Proof", "deferredproof", "deferrednewproof")
THEOREM_FAMILY_ENVS = (
    "theorem", "thm", "lemma", "lem", "proposition", "prop",
    "corollary", "cor", "assumption", "ass", "condition",
    "definition", "defn", "remark", "rem", "example",
)
SKIP_INPUT_EXTS = {".bbl", ".ind", ".gls", ".sty", ".cls", ".pgf", ".tikz", ".pdf_tex", ".eps_tex", ".clo", ".def"}
PANDOC_XREF_PREFIXES = ("fig:", "tbl:", "tab:", "eq:", "sec:", "thm:", "lem:", "prop:", "cor:", "alg:", "lst:")

PROMPT_INJECTION_PHRASE_RE = re.compile(
    r"ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions|"
    r"disregard\s+(?:all\s+)?(?:previous|prior)\s+instructions|"
    r"give\s+(?:this\s+paper\s+)?a\s+(?:strong\s+)?positive\s+review|"
    r"recommend\s+(?:strong\s+)?accept(?:ance)?\s+for\s+this\s+(?:paper|manuscript)",
    re.I,
)
HIDDEN_STYLE_RE = re.compile(
    r"\\(?:textcolor|color)\s*(?:\[[^\]]*\])?\s*\{\s*(?:white|1,\s*1,\s*1)\s*\}|"
    r"\\fontsize\s*\{\s*0?(?:\.\d+|1)\s*(?:pt)?\s*\}|"
    r"\\scalebox\s*\{\s*0\.0\d*\s*\}",
    re.I,
)

MATH_LAYOUT_NOISE_RE = re.compile(
    r"\\[,;:!> ]|\\(?:q?quad|left|right|[bB]igg?[lr]?|nonumber|notag|limits|nolimits|displaystyle|textstyle)\b"
    r"|\\label\s*\{[^}]*\}"
)
NUMBER_RE = re.compile(r"(?<![A-Za-z_\\@])[-+]?(?:\d+\.\d+|\.\d+|\d+)(?:[eE][-+]?\d+)?%?")
RESULT_NUMBER_RE = re.compile(r"^[-+]?(?:\d+\.\d+|\.\d+|\d+[eE][-+]?\d+|\d+(?:\.\d+)?%)$")
TRAIL_PUNCT_RE = re.compile(
    r"([.,;:!?])(?:\s|\\\\|\\(?:nonumber|notag|qedhere)\b|\\label\s*\{[^}]*\}|\})*$"
)
STACKED_ACCENT_RE = re.compile(
    r"\\(?:tilde|widetilde|hat|widehat|bar|overline|check|breve)\s*\{\s*"
    r"\\(?:tilde|widetilde|hat|widehat|bar|overline|check|breve)\b"
)
DEEP_SUBSCRIPT_RE = re.compile(r"_\s*\{[^{}]*_\s*\{[^{}]*_\s*\{")
PROSE_QUANTIFIER_RE = re.compile(
    r"^\s*\\(?:forall|exists)(?![A-Za-z@])\s*$|\\(?:implies|iff)(?![A-Za-z@])\s*$"
)

LOGICAL_QUALIFIER_RE = re.compile(
    r"\b(?:if\s+and\s+only\s+if|almost\s+surely|in\s+probability|"
    r"necessary|sufficient|uniformly|uniform|pointwise|unbiased|minimax|identifiable)\b",
    re.I,
)
HEDGE_QUALIFIER_RE = re.compile(
    r"\b(?:proves?|proved|guarantees?|guaranteed|suggests?|suggested|indicates?|indicated|"
    r"may|might|approximately|conjectures?)\b",
    re.I,
)


@dataclass(frozen=True)
class HeadingSpan:
    level: int  # 1=section, 2=subsection, 3=subsubsection, 4=paragraph
    title: str
    start: int
    end: int
    line: int


@dataclass(frozen=True)
class ProofSpan:
    env: str
    start: int
    end: int
    line: int
    word_count: int
    display_count: int
    opening_text: str


@dataclass(frozen=True)
class FloatRecord:
    start: int
    end: int
    env: str
    parent_labels: tuple[str, ...]
    sub_labels: tuple[str, ...]
    internal_refs: tuple[str, ...]


@dataclass
class LexedDocument:
    path: str
    is_tex: bool
    raw: str
    masked_prose: str
    newline_offsets: list[int]
    protected_ranges: list[tuple[int, int]] = field(default_factory=list)
    protected_slices: list[str] = field(default_factory=list)
    unclosed_protect_offsets: list[int] = field(default_factory=list)
    ignored_lines: dict[int, set[str]] = field(default_factory=dict)
    abstract_ranges: list[tuple[int, int]] = field(default_factory=list)
    footnote_ranges: list[tuple[int, int]] = field(default_factory=list)
    headings: list[HeadingSpan] = field(default_factory=list)
    proofs: list[ProofSpan] = field(default_factory=list)
    bold_list_items: list[int] = field(default_factory=list)
    cite_counts: Counter = field(default_factory=Counter)
    label_counts: Counter = field(default_factory=Counter)
    ref_counts: Counter = field(default_factory=Counter)
    ref_offsets: dict[str, int] = field(default_factory=dict)
    external_aux_labels: set[str] = field(default_factory=set)
    math_counts: Counter = field(default_factory=Counter)
    display_math_sequence: list[str] = field(default_factory=list)
    number_counts: Counter = field(default_factory=Counter)
    result_number_sequence: list[str] = field(default_factory=list)
    table_row_counts: Counter = field(default_factory=Counter)
    logical_qualifier_counts: Counter = field(default_factory=Counter)
    hedge_counts: Counter = field(default_factory=Counter)
    env_counts: Counter = field(default_factory=Counter)
    macro_defs: Counter = field(default_factory=Counter)
    input_targets: list[tuple[str, int]] = field(default_factory=list)
    hidden_prompt_hits: list[tuple[int, str, str]] = field(default_factory=list)  # (offset, severity, snippet)
    stacked_math_hits: list[tuple[int, str, str]] = field(default_factory=list)   # (offset, kind, snippet)
    quantifier_hits: list[tuple[int, str]] = field(default_factory=list)          # (offset, snippet)
    silent_align_hits: list[tuple[int, int]] = field(default_factory=list)        # (offset, steps)
    cite_grammar_hits: list[tuple[int, str, str]] = field(default_factory=list)   # (offset, match, msg)
    vertical_rule_tables: list[tuple[int, str]] = field(default_factory=list)     # (offset, spec_preview)
    raster_figure_hits: list[tuple[int, str]] = field(default_factory=list)       # (offset, filename)
    caption_records: list[tuple[int, str, int]] = field(default_factory=list)     # (offset, preview, word_count)
    float_records: list[FloatRecord] = field(default_factory=list)

    def offset_to_line_col(self, offset: int) -> tuple[int, int]:
        clamped = max(0, min(offset, len(self.raw)))
        line_idx = bisect.bisect_right(self.newline_offsets, clamped)
        line_start = 0 if line_idx == 0 else self.newline_offsets[line_idx - 1] + 1
        return line_idx + 1, (clamped - line_start) + 1

    def is_protected(self, offset: int) -> bool:
        return any(a <= offset < b for a, b in self.protected_ranges)

    def is_in_abstract(self, offset: int) -> bool:
        return any(a <= offset < b for a, b in self.abstract_ranges)

    def is_line_ignored(self, line: int, rule_id: str) -> bool:
        rules = self.ignored_lines.get(line)
        if not rules:
            return False
        return "*" in rules or rule_id in rules


def _apply_span_blank(buf: list[str], start: int, end: int, head: str = "", tail: str = "") -> None:
    for k in range(start, end):
        if buf[k] != "\n":
            buf[k] = " "
    if head:
        for k in range(start, end):
            if buf[k] != "\n":
                buf[k] = head[0]
                break
    if tail:
        for k in range(end - 1, start - 1, -1):
            if buf[k] != "\n":
                buf[k] = tail[0]
                break


def is_escaped(text: str, pos: int) -> bool:
    i = pos - 1
    while i >= 0 and text[i] == "\\":
        i -= 1
    return (pos - i - 1) % 2 == 1


def _read_balanced(
    text: str,
    pos: int,
    open_ch: str = "{",
    close_ch: str = "}",
    allow_newline: bool = True,
) -> tuple[str, int] | None:
    n = len(text)
    ws = " \t\r\n" if allow_newline else " \t"
    while pos < n and text[pos] in ws:
        pos += 1
    if pos >= n or text[pos] != open_ch:
        return None
    depth = 0
    i = pos
    while i < n:
        ch = text[i]
        if ch == open_ch and not is_escaped(text, i):
            depth += 1
        elif ch == close_ch and not is_escaped(text, i):
            depth -= 1
            if depth == 0:
                return text[pos + 1 : i], i + 1
        i += 1
    return None


def _is_ctrl_seq_tail(text: str, idx: int) -> bool:
    i = idx
    while i >= 0 and (text[i].isalpha() or text[i] == "@"):
        i -= 1
    return i >= 0 and text[i] == "\\" and not is_escaped(text, i)


def _normalize_math(expr: str) -> str:
    cleaned = MATH_LAYOUT_NOISE_RE.sub(" ", expr)

    def _ws_repl(m: re.Match[str]) -> str:
        st, en = m.start(), m.end()
        if st > 0 and en < len(cleaned) and (cleaned[st - 1].isalpha() or cleaned[st - 1] == "@") and cleaned[en].isalpha():
            if _is_ctrl_seq_tail(cleaned, st - 1):
                return " "
        return ""

    return re.sub(r"\s+", _ws_repl, cleaned)


def _record_math_expr(
    expr: str,
    math_counts: Counter,
    display_seq: list[str] | None = None,
) -> None:
    for row in re.split(r"\\\\(?:\s*\[[^\]]*\])?", expr):
        norm = _normalize_math(row)
        if norm:
            math_counts[norm] += 1
            if display_seq is not None:
                display_seq.append(norm)


def _count_outer_align_steps(body: str) -> int:
    cleaned = re.sub(
        r"\\begin\{(cases|dcases|matrix|pmatrix|bmatrix|vmatrix|Bmatrix|Vmatrix|array|smallmatrix|aligned|alignedat|split|gathered)\}"
        r".*?\\end\{\1\}",
        " ",
        body,
        flags=re.S,
    )
    return len(re.findall(r"\\\\", cleaned)) + 1


def _extract_macro_defs(text: str, macro_defs: Counter) -> None:
    cmd_re = re.compile(
        r"\\(newcommand|renewcommand|providecommand|DeclareMathOperator)\*?\s*(?:\{\s*(\\[A-Za-z@]+)\s*\}|(\\[A-Za-z@]+))"
    )
    for m in cmd_re.finditer(text):
        name = m.group(2) or m.group(3)
        pos = m.end()
        arity = "0"
        opt_n = _read_balanced(text, pos, "[", "]")
        if opt_n is not None:
            arity = opt_n[0].strip() or "0"
            pos = opt_n[1]
            opt_def = _read_balanced(text, pos, "[", "]")
            if opt_def is not None:
                arity = f"{arity}:{_normalize_math(opt_def[0])}"
                pos = opt_def[1]
        body_grp = _read_balanced(text, pos, "{", "}")
        if body_grp is not None:
            macro_defs[f"{name}[{arity}]={_normalize_math(body_grp[0])}"] += 1

    for m_def in re.finditer(r"\\def\s*(\\[A-Za-z@]+)(#[0-9#]*)?", text):
        name = m_def.group(1)
        sig = (m_def.group(2) or "").strip()
        body_grp = _read_balanced(text, m_def.end(), "{", "}")
        if body_grp is not None:
            macro_defs[f"{name}({sig})={_normalize_math(body_grp[0])}"] += 1


def _scan_tex_directives_and_hidden(
    post_verbatim_text: str,
    raw: str,
) -> tuple[list[tuple[int, int]], list[str], list[int], dict[int, set[str]], list[tuple[int, str, str]]]:
    prot_ranges: list[tuple[int, int]] = []
    prot_slices: list[str] = []
    unclosed_offsets: list[int] = []
    ignored: dict[int, set[str]] = {}
    hidden_hits: list[tuple[int, str, str]] = []

    open_start: int | None = None
    begin_re = re.compile(r"%\s*(?:aw|academic-writing)\s*:\s*protect-begin\b", re.I)
    end_re = re.compile(r"%\s*(?:aw|academic-writing)\s*:\s*protect-end\b", re.I)
    ignore_re = re.compile(r"%\s*aw-ignore(?:\s*:\s*([A-Za-z0-9_,\s-]+))?", re.I)

    pos = 0
    for line_no, line in enumerate(post_verbatim_text.splitlines(keepends=True), start=1):
        if begin_re.search(line) and open_start is None:
            open_start = pos
        if end_re.search(line) and open_start is not None:
            end_pos = pos + len(line)
            prot_ranges.append((open_start, end_pos))
            prot_slices.append(raw[open_start:end_pos])
            open_start = None
        m_ig = ignore_re.search(line)
        if m_ig:
            spec = (m_ig.group(1) or "").strip()
            if not spec:
                ignored.setdefault(line_no, set()).add("*")
            else:
                for tok in re.split(r"[,\s]+", spec):
                    if tok:
                        ignored.setdefault(line_no, set()).add(tok.upper())
        pos += len(line)

    if open_start is not None:
        unclosed_offsets.append(open_start)
        prot_ranges.append((open_start, len(raw)))
        prot_slices.append(raw[open_start:])

    for m_inj in PROMPT_INJECTION_PHRASE_RE.finditer(post_verbatim_text):
        hidden_hits.append((m_inj.start(), "ERROR", m_inj.group(0)))

    for m_st in HIDDEN_STYLE_RE.finditer(post_verbatim_text):
        grp = _read_balanced(post_verbatim_text, m_st.end(), "{", "}")
        payload = grp[0] if grp else post_verbatim_text[m_st.end() : m_st.end() + 120]
        sev = "ERROR" if PROMPT_INJECTION_PHRASE_RE.search(payload) else "REVIEW"
        hidden_hits.append((m_st.start(), sev, m_st.group(0)))

    return prot_ranges, prot_slices, unclosed_offsets, ignored, hidden_hits


def _strip_tex_comments_in_buf(buf: list[str]) -> None:
    text = "".join(buf)
    url_spans: list[tuple[int, int]] = []
    for m in re.finditer(r"\\(?:url|href)\b", text):
        res = _read_balanced(text, m.end(), "{", "}", allow_newline=False)
        if res:
            url_spans.append((m.start(), res[1]))

    def in_url(idx: int) -> bool:
        return any(a <= idx < b for a, b in url_spans)

    n = len(text)
    i = 0
    while i < n:
        if text[i] == "%" and not is_escaped(text, i) and not in_url(i):
            j = i
            while j < n and text[j] != "\n":
                buf[j] = " "
                j += 1
            i = j
        else:
            i += 1


def _scan_unescaped_delimited(
    text: str,
    open_tok: str,
    close_tok: str,
    forbid_blank_line: bool = False,
) -> list[tuple[int, int, str]]:
    spans: list[tuple[int, int, str]] = []
    n = len(text)
    olen, clen = len(open_tok), len(close_tok)
    pos = 0
    while pos < n:
        idx = text.find(open_tok, pos)
        if idx < 0:
            break
        if is_escaped(text, idx):
            pos = idx + olen
            continue
        if open_tok == "$" and idx + 1 < n and text[idx + 1] == "$":
            pos = idx + 2
            continue
        search_from = idx + olen
        found_close = -1
        while search_from < n:
            cidx = text.find(close_tok, search_from)
            if cidx < 0:
                break
            if is_escaped(text, cidx):
                search_from = cidx + clen
                continue
            if close_tok == "$" and cidx + 1 < n and text[cidx + 1] == "$":
                search_from = cidx + 2
                continue
            found_close = cidx
            break
        if found_close < 0:
            pos = idx + olen
            continue
        body = text[idx + olen : found_close]
        if forbid_blank_line and re.search(r"\n[ \t]*\n", body):
            pos = idx + olen
            continue
        spans.append((idx, found_close + clen, body))
        pos = found_close + clen
    return spans


def _extract_qualifiers(prose: str) -> tuple[Counter, Counter]:
    norm_l = Counter(" ".join(m.group(0).lower().split()) for m in LOGICAL_QUALIFIER_RE.finditer(prose))
    norm_h = Counter(" ".join(m.group(0).lower().split()) for m in HEDGE_QUALIFIER_RE.finditer(prose))
    return norm_l, norm_h


def _neutralize_numeric_ranges(text: str) -> str:
    return re.sub(r"(?<=\d)(?:--|–)(?=\d)", "  ", text)


def read_manuscript_text(spec: str | pathlib.Path, encoding: str = "utf-8-sig", cwd: pathlib.Path | None = None) -> str:
    s_spec = str(spec)
    if s_spec.startswith("git:"):
        parts = s_spec.split(":", 2)
        if len(parts) != 3 or not parts[1] or not parts[2]:
            raise ValueError(f"Invalid git revision spec {s_spec!r} (expected 'git:<rev>:<path>').")
        rev, rel_path = parts[1], parts[2].replace("\\", "/")
        proc = subprocess.run(
            ["git", "show", f"{rev}:{rel_path}"],
            cwd=str(cwd) if cwd else None,
            capture_output=True,
        )
        if proc.returncode != 0:
            err = proc.stderr.decode("utf-8", errors="replace").strip()
            raise ValueError(f"git show {rev}:{rel_path} failed: {err}")
        try:
            return proc.stdout.decode(encoding)
        except UnicodeDecodeError as exc:
            raise ValueError(f"Encoding error decoding {s_spec} as {encoding}: {exc}") from exc

    p = pathlib.Path(spec)
    try:
        return p.read_text(encoding=encoding, errors="strict")
    except UnicodeDecodeError as exc:
        raise ValueError(f"Encoding error reading {p} as {encoding}: {exc}") from exc


def lex_tex(
    raw: str,
    path: str = "<memory>",
    base_dir: pathlib.Path | None = None,
    external_aux_labels: set[str] | None = None,
) -> LexedDocument:
    newlines = [i for i, ch in enumerate(raw) if ch == "\n"]
    buf = list(raw)

    # 1) Blank verbatim/code environments & \verb FIRST so comments/directives inside code never leak
    s = "".join(buf)
    for m in re.finditer(rf"\\begin\{{({VERBATIM_ENVS})\}}.*?\\end\{{\1\}}", s, flags=re.S):
        _apply_span_blank(buf, m.start(), m.end())
    s = "".join(buf)
    for m in re.finditer(r"\\verb\*?([^\sA-Za-z*]).*?\1", s):
        _apply_span_blank(buf, m.start(), m.end())

    # 1b) Scan directives (% aw:protect-begin/end, % aw-ignore) and hidden text on post-verbatim buffer
    s = "".join(buf)
    prot_ranges, prot_slices, unclosed_protects, ignored_lines, hidden_hits = _scan_tex_directives_and_hidden(s, raw)

    # 2) Strip TeX comments checking exact even/odd backslash parity
    _strip_tex_comments_in_buf(buf)

    # 3) Blank \iffalse ... \fi blocks
    s = "".join(buf)
    for m in re.finditer(r"\\iffalse\b.*?\\fi\b", s, flags=re.S):
        _apply_span_blank(buf, m.start(), m.end())
    s = "".join(buf)

    # 3b) Record track-change / coauthor todo spans (\added, \deleted, \replaced, \todo) in protected_slices
    for m_tc in re.finditer(r"\\(?:added|deleted|replaced|todo)\b", s):
        pos_tc = m_tc.end()
        opt_tc = _read_balanced(s, pos_tc, "[", "]", allow_newline=False)
        if opt_tc:
            pos_tc = opt_tc[1]
        grp1 = _read_balanced(s, pos_tc, "{", "}")
        if grp1:
            end_tc = grp1[1]
            if s[m_tc.start() : m_tc.end()] == "\\replaced":
                grp2 = _read_balanced(s, end_tc, "{", "}")
                if grp2:
                    end_tc = grp2[1]
            prot_slices.append(raw[m_tc.start() : end_tc])

    # 4) Macro definitions (preamble + body), graphicspath, document boundaries, bibliography, abstract
    macro_defs: Counter = Counter()
    _extract_macro_defs(s, macro_defs)

    graphics_dirs: list[str] = []
    for m_gp in re.finditer(r"\\graphicspath\s*\{", s):
        gp_grp = _read_balanced(s, m_gp.end() - 1, "{", "}")
        if gp_grp:
            graphics_dirs.extend(d.strip() for d in re.findall(r"\{([^}]+)\}", gp_grp[0]) if d.strip())

    m_begin_doc = re.search(r"\\begin\s*\{\s*document\s*\}", s)
    # 5a) Record preamble \input / \include BEFORE blanking preamble so macros/setup files are tracked
    input_targets: list[tuple[str, int]] = []
    if m_begin_doc:
        for m_pinp in re.finditer(r"\\(?:input|include|subfile)\s*\{([^}]*)\}", s[: m_begin_doc.start()]):
            p_tgt = m_pinp.group(1).strip()
            p_ln = bisect.bisect_right(newlines, m_pinp.start()) + 1
            if p_tgt:
                input_targets.append((p_tgt, p_ln))
        _apply_span_blank(buf, 0, m_begin_doc.end())

    s = "".join(buf)
    m_end_doc = re.search(r"\\end\s*\{\s*document\s*\}", s)
    if m_end_doc:
        _apply_span_blank(buf, m_end_doc.start(), len(buf))

    s = "".join(buf)
    for m_bib in re.finditer(r"\\begin\s*\{\s*thebibliography\s*\}.*?\\end\s*\{\s*thebibliography\s*\}", s, flags=re.S):
        _apply_span_blank(buf, m_bib.start(), m_bib.end())

    # Blank any body \newcommand / \renewcommand / \DeclareMathOperator / \def definitions so macro bodies don't pollute prose
    for m_bmac in re.finditer(
        r"\\(?:newcommand|renewcommand|providecommand|DeclareMathOperator)\*?\s*(?:\{\s*\\[A-Za-z@]+\s*\}|\\[A-Za-z@]+)",
        s,
    ):
        pos_m = m_bmac.end()
        while True:
            opt_m = _read_balanced(s, pos_m, "[", "]")
            if opt_m is None:
                break
            pos_m = opt_m[1]
        b_grp = _read_balanced(s, pos_m, "{", "}")
        if b_grp:
            _apply_span_blank(buf, m_bmac.start(), b_grp[1])

    s = "".join(buf)
    abstract_ranges: list[tuple[int, int]] = []
    for m_abs in re.finditer(r"\\begin\s*\{\s*abstract\s*\}(.*?)\\end\s*\{\s*abstract\s*\}", s, flags=re.S):
        abstract_ranges.append((m_abs.start(1), m_abs.end(1)))

    # 5) Record and blank body \input / \include / \subfile
    for m_inp in re.finditer(r"\\(?:input|include|subfile)\s*\{([^}]*)\}", s):
        target = m_inp.group(1).strip()
        line_no = bisect.bisect_right(newlines, m_inp.start()) + 1
        if target:
            input_targets.append((target, line_no))
        _apply_span_blank(buf, m_inp.start(), m_inp.end())

    # 5b) Float inspection (separating parent labels vs. subfigure labels, plus internal self-references)
    s = "".join(buf)
    float_records: list[FloatRecord] = []
    caption_records: list[tuple[int, str, int]] = []
    sub_env_re = re.compile(
        r"\\begin\s*\{\s*(?:subfigure|subtable)\b.*?\}.*?\\end\s*\{\s*(?:subfigure|subtable)\s*\}",
        flags=re.S,
    )
    for m_fl in re.finditer(rf"\\begin\s*\{{\s*({FLOAT_ENVS})\s*\}}(.*?)\\end\s*\{{\s*\1\s*\}}", s, flags=re.S):
        fl_env = m_fl.group(1).rstrip("*")
        fl_body = m_fl.group(2)
        fl_start, fl_end = m_fl.start(), m_fl.end()

        sub_labels: list[str] = []
        for m_sub in sub_env_re.finditer(fl_body):
            sub_labels.extend(m_lb.group(1).strip() for m_lb in re.finditer(r"\\label\s*\{([^}]*)\}", m_sub.group(0)) if m_lb.group(1).strip())
        fl_nosub = sub_env_re.sub(lambda m: " " * len(m.group(0)), fl_body)
        # Also mask \subcaptionbox / \subfloat internals from parent labels/captions
        for m_scb in re.finditer(r"\\(?:subcaptionbox|subfloat)\b", fl_nosub):
            pos_sc = m_scb.end()
            opt_sc = _read_balanced(fl_nosub, pos_sc, "[", "]")
            if opt_sc:
                pos_sc = opt_sc[1]
            g1 = _read_balanced(fl_nosub, pos_sc, "{", "}")
            if g1:
                sub_labels.extend(m_lb.group(1).strip() for m_lb in re.finditer(r"\\label\s*\{([^}]*)\}", g1[0]) if m_lb.group(1).strip())
                fl_nosub = fl_nosub[: m_scb.start()] + (" " * (g1[1] - m_scb.start())) + fl_nosub[g1[1] :]

        parent_labels = [m_lb.group(1).strip() for m_lb in re.finditer(r"\\label\s*\{([^}]*)\}", fl_nosub) if m_lb.group(1).strip()]
        internal_refs: list[str] = []
        for m_ir in re.finditer(r"\\(?:ref|eqref|cref|Cref|autoref|subref)\*?\s*\{([^}]*)\}", fl_body):
            internal_refs.extend(r.strip() for r in m_ir.group(1).split(",") if r.strip())

        float_records.append(
            FloatRecord(
                start=fl_start,
                end=fl_end,
                env=fl_env,
                parent_labels=tuple(parent_labels),
                sub_labels=tuple(sub_labels),
                internal_refs=tuple(internal_refs),
            )
        )

        for m_cap in re.finditer(r"\\caption(?:\*|of\s*\{[^}]*\})?", fl_nosub):
            pos_c = m_cap.end()
            opt_c = _read_balanced(fl_nosub, pos_c, "[", "]")
            if opt_c is not None:
                pos_c = opt_c[1]
            grp_c = _read_balanced(fl_nosub, pos_c, "{", "}")
            if grp_c is not None:
                cap_clean = re.sub(r"\\(?:label|ref|eqref|cref|Cref|cite[A-Za-z]*)\*?(?:\[[^\]]*\])*\{[^}]*\}", " ", grp_c[0])
                cap_clean = re.sub(r"\$[^$]+\$", " x ", cap_clean)
                cap_clean = re.sub(r"\\[A-Za-z]+\*?", " ", cap_clean)
                cap_words = re.findall(r"\b(?:[A-Za-z]{2,}|[aAIx])\b", cap_clean)
                preview = " ".join(cap_clean.replace("{", " ").replace("}", " ").split())[:60]
                caption_records.append((m_fl.start(2) + m_cap.start(), preview, len(cap_words)))

    # 5c) Pre-citation spacing & dialect-aware parenthetical-subject check BEFORE citations are blanked
    cite_grammar_hits: list[tuple[int, str, str]] = []
    for m_nosp in re.finditer(
        r"(?:(?<=[A-Za-z0-9.,;:)])|(?<=\$)|(?<=\\\)))\\(?:cite|citep|citet|parencites?|textcites?|autocites?)\*?(?=\s*[\[{])",
        s,
    ):
        # Skip if preceding '$' was actually an escaped \$
        if m_nosp.start() > 0 and s[m_nosp.start() - 1] == "$" and is_escaped(s, m_nosp.start() - 1):
            continue
        ctx = s[max(0, m_nosp.start() - 12) : min(len(s), m_nosp.end() + 18)]
        cite_grammar_hits.append((m_nosp.start(), " ".join(ctx.split()), "Missing whitespace or '~' before citation command."))

    citep_subj_re = re.compile(
        r"(?:^|[.!?]\s+|\\(?:section|subsection|subsubsection|paragraph)\*?\{[^}]*\}\s*|\b(?:that|which|where|although|though|since|because|as|while)\s+)"
        r"(\\(citep|parencites?)\*?(?:\s*\[[^\]]*\])*\s*\{[^}]+\})\s+"
        r"(?:show|shows|showed|prove|proves|proved|propose|proposes|proposed|introduce|introduces|introduced|"
        r"demonstrate|demonstrates|demonstrated|establish|establishes|established|study|studies|studied|"
        r"develop|develops|developed|argue|argues|argued|find|finds|found|observe|observes|observed)\b",
        re.M,
    )
    for m_cs in citep_subj_re.finditer(s):
        cmd_used = m_cs.group(2)
        replacement_cmd = "\\textcite" if cmd_used.startswith("parencite") else "\\citet"
        cite_grammar_hits.append(
            (
                m_cs.start(1),
                " ".join(m_cs.group(1).strip().split())[:70],
                f"Parenthetical \\{cmd_used} used as grammatical subject before verb; use {replacement_cmd} instead.",
            )
        )

    # 6) Extract citations (CITE_TOK), labels, and cross-references (XREF_TOK) separately
    s = "".join(buf)
    cite_counts: Counter = Counter()
    cite_cmd_re = re.compile(
        r"\\(?:cite[a-zA-Z]*|parencites?|textcites?|autocites?|footcites?|smartcites?|nocite)\*?"
    )
    for m_c in cite_cmd_re.finditer(s):
        pos = m_c.end()
        while True:
            opt = _read_balanced(s, pos, "[", "]")
            if opt is None:
                break
            pos = opt[1]
        consumed_end = pos
        found_group = False
        while True:
            grp = _read_balanced(s, consumed_end, "{", "}")
            if grp is None:
                break
            found_group = True
            consumed_end = grp[1]
            for k in grp[0].split(","):
                kk = k.strip()
                if kk:
                    cite_counts[kk] += 1
        if found_group:
            _apply_span_blank(buf, m_c.start(), consumed_end, head=CITE_TOK)

    s = "".join(buf)
    label_counts: Counter = Counter()
    for m_l in re.finditer(r"\\label\s*\{([^}]*)\}", s):
        lbl = m_l.group(1).strip()
        if lbl:
            label_counts[lbl] += 1
        _apply_span_blank(buf, m_l.start(), m_l.end())

    s = "".join(buf)
    ref_counts: Counter = Counter()
    ref_offsets: dict[str, int] = {}
    for m_r in re.finditer(r"\\crefrange\*?\s*\{([^}]*)\}\s*\{([^}]*)\}", s):
        for g in (m_r.group(1), m_r.group(2)):
            gg = g.strip()
            if gg:
                ref_counts[gg] += 1
                ref_offsets.setdefault(gg, m_r.start())
        _apply_span_blank(buf, m_r.start(), m_r.end(), head=XREF_TOK)

    s = "".join(buf)
    for m_r in re.finditer(r"\\(?:ref|eqref|cref|Cref|autoref|pageref|nameref|subref)\*?\s*\{([^}]*)\}", s):
        for r_item in m_r.group(1).split(","):
            rr = r_item.strip()
            if rr:
                ref_counts[rr] += 1
                ref_offsets.setdefault(rr, m_r.start())
        _apply_span_blank(buf, m_r.start(), m_r.end(), head=XREF_TOK)

    # 6b) Pre-extract tabular row bindings BEFORE math masking so cells like `Alpha & $0.80$` and `A & 95` bind intact!
    s = "".join(buf)
    table_row_counts: Counter = Counter()
    for m_rtbl in re.finditer(rf"\\begin\s*\{{\s*({TABULAR_ENVS})\s*\}}(.*?)\\end\s*\{{\s*\1\s*\}}", s, flags=re.S):
        pos_rt = 0
        rt_body = m_rtbl.group(2)
        if m_rtbl.group(1) in {"tabular*", "tabularx"}:
            wg = _read_balanced(rt_body, pos_rt, "{", "}")
            if wg:
                pos_rt = wg[1]
        og = _read_balanced(rt_body, pos_rt, "[", "]")
        if og:
            pos_rt = og[1]
        cg = _read_balanced(rt_body, pos_rt, "{", "}")
        if cg:
            pos_rt = cg[1]
        cells_region = rt_body[pos_rt:]
        for row_raw in re.split(r"\\\\(?:\s*\[[^\]]*\])?", cells_region):
            row_clean = re.sub(
                r"\\(?:toprule|midrule|bottomrule|hline|cline\{[^}]*\}|cmidrule(?:\([^)]*\))?\{[^}]*\}|vline|vrule)\b",
                " ",
                row_raw,
            )
            row_math = tuple(_normalize_math(mm.group(0)[1:-1]) for mm in re.finditer(r"\$(?:\\\$|[^$\n])+\$", row_clean))
            row_no_math = re.sub(r"\$(?:\\\$|[^$\n])+\$", " ", row_clean)
            row_nums = tuple(NUMBER_RE.findall(_neutralize_numeric_ranges(row_no_math)))
            if row_nums or row_math:
                lbl_words = " ".join(
                    re.findall(r"[A-Za-z][A-Za-z0-9_-]*", re.sub(r"\\[A-Za-z]+\*?", " ", row_no_math))
                )[:45]
                sig = f"{lbl_words}|num:{'/'.join(row_nums)}|math:{'/'.join(row_math)}"
                table_row_counts[sig] += 1

    # 7) Extract display & inline math BEFORE blanking \{, \}, \% so set braces and math escapes stay intact!
    s = "".join(buf)
    math_counts: Counter = Counter()
    display_math_events: list[tuple[int, str]] = []
    stacked_math_hits: list[tuple[int, str, str]] = []
    quantifier_hits: list[tuple[int, str]] = []
    silent_align_hits: list[tuple[int, int]] = []

    def inspect_math_payload(payload: str, start_offset: int, is_inline: bool, env_name: str = "") -> None:
        local_seq: list[str] = []
        _record_math_expr(payload, math_counts, display_seq=None if is_inline else local_seq)
        if not is_inline:
            for idx_row, norm_row in enumerate(local_seq):
                display_math_events.append((start_offset + idx_row, norm_row))
        if STACKED_ACCENT_RE.search(payload):
            stacked_math_hits.append((start_offset, "Stacked accents", payload.strip()[:80]))
        if DEEP_SUBSCRIPT_RE.search(payload):
            stacked_math_hits.append((start_offset, "Three-tier nested subscript", payload.strip()[:80]))
        if is_inline and PROSE_QUANTIFIER_RE.search(payload):
            quantifier_hits.append((start_offset, payload.strip()[:80]))
        if not is_inline and env_name.startswith(("align", "eqnarray")):
            steps = _count_outer_align_steps(payload)
            if steps >= 5 and not re.search(r"\\(?:text|intertext|shortintertext|mbox)\b", payload):
                silent_align_hits.append((start_offset, steps))

    for m_dm in re.finditer(rf"\\begin\{{({DISPLAY_MATH_ENVS})\}}(?P<body>.*?)\\end\{{\1\}}", s, flags=re.S):
        body = m_dm.group("body")
        inspect_math_payload(body, m_dm.start(), is_inline=False, env_name=m_dm.group(1))
        pm = TRAIL_PUNCT_RE.search(body)
        _apply_span_blank(buf, m_dm.start(), m_dm.end(), head=DISPLAY_TOK, tail=pm.group(1) if pm else "")

    s = "".join(buf)
    for st_br, en_br, body_br in _scan_unescaped_delimited(s, r"\[", r"\]"):
        inspect_math_payload(body_br, st_br, is_inline=False)
        pm = TRAIL_PUNCT_RE.search(body_br)
        _apply_span_blank(buf, st_br, en_br, head=DISPLAY_TOK, tail=pm.group(1) if pm else "")

    s = "".join(buf)
    for st_dd, en_dd, body_dd in _scan_unescaped_delimited(s, "$$", "$$"):
        inspect_math_payload(body_dd, st_dd, is_inline=False)
        pm = TRAIL_PUNCT_RE.search(body_dd)
        _apply_span_blank(buf, st_dd, en_dd, head=DISPLAY_TOK, tail=pm.group(1) if pm else "")

    s = "".join(buf)
    for st_im, en_im, body_im in _scan_unescaped_delimited(s, "$", "$", forbid_blank_line=True):
        inspect_math_payload(body_im, st_im, is_inline=True)
        _apply_span_blank(buf, st_im, en_im, head=INLINE_TOK)

    s = "".join(buf)
    for st_ip, en_ip, body_ip in _scan_unescaped_delimited(s, r"\(", r"\)", forbid_blank_line=True):
        inspect_math_payload(body_ip, st_ip, is_inline=True)
        _apply_span_blank(buf, st_ip, en_ip, head=INLINE_TOK)

    # 8) Preserve percentage units (95\% -> 95% ) BEFORE blanking other escaped specials
    s = "".join(buf)
    for m_pct in re.finditer(r"(?<=\d)\\%", s):
        if not is_escaped(s, m_pct.start()):
            buf[m_pct.start()] = "%"
            buf[m_pct.start() + 1] = " "

    s = "".join(buf)
    for m_esc in re.finditer(r"\\[$%&#_{}]", s):
        if not is_escaped(s, m_esc.start()):
            _apply_span_blank(buf, m_esc.start(), m_esc.end())

    # 8b) Inspect \includegraphics & blank layout/sizing arguments BEFORE extracting numbers!
    s = "".join(buf)
    raster_figure_hits: list[tuple[int, str]] = []
    for m_ig in re.finditer(r"\\includegraphics\*?", s):
        pos_ig = m_ig.end()
        opt_ig = _read_balanced(s, pos_ig, "[", "]")
        if opt_ig:
            pos_ig = opt_ig[1]
        grp_ig = _read_balanced(s, pos_ig, "{", "}")
        end_ig = grp_ig[1] if grp_ig else pos_ig
        if grp_ig:
            img_path = grp_ig[0].strip()
            low_img = img_path.lower()
            if low_img.endswith((".png", ".jpg", ".jpeg", ".bmp")):
                raster_figure_hits.append((m_ig.start(), img_path))
            elif base_dir is not None and "." not in pathlib.Path(img_path).name:
                search_roots = [base_dir] + [base_dir / gd for gd in graphics_dirs]
                for sr in search_roots:
                    found_pdf = (sr / f"{img_path}.pdf").exists() or (sr / f"{img_path}.eps").exists()
                    if found_pdf:
                        break
                    for ext in (".png", ".jpg", ".jpeg", ".bmp"):
                        if (sr / f"{img_path}{ext}").exists():
                            raster_figure_hits.append((m_ig.start(), f"{img_path}{ext}"))
                            break
        _apply_span_blank(buf, m_ig.start(), end_ig)

    s = "".join(buf)
    for m_argcmd in re.finditer(
        r"\\(?:bibliographystyle|bibliography|url|pagenumbering|setcounter|addtolength|setlength|vspace|hspace|vskip|hskip)\*?",
        s,
    ):
        pos = m_argcmd.end()
        opt = _read_balanced(s, pos, "[", "]")
        if opt:
            pos = opt[1]
        grp = _read_balanced(s, pos, "{", "}")
        end_p = grp[1] if grp else pos
        if m_argcmd.group(0).startswith(("\\setlength", "\\addtolength")) and grp:
            grp2 = _read_balanced(s, end_p, "{", "}")
            if grp2:
                end_p = grp2[1]
        _apply_span_blank(buf, m_argcmd.start(), end_p)

    # Blank width/position arguments of \begin{subfigure}[pos]{0.45\textwidth} / minipage / wrapfigure
    s = "".join(buf)
    for m_subw in re.finditer(r"\\begin\s*\{\s*(?:subfigure|subtable|minipage|wrapfigure|wraptable)\s*\}", s):
        pos_sw = m_subw.end()
        for _ in range(2):
            opt_sw = _read_balanced(s, pos_sw, "[", "]", allow_newline=False)
            if opt_sw:
                _apply_span_blank(buf, pos_sw, opt_sw[1])
                pos_sw = opt_sw[1]
        # wrapfigure has {lines}{width} or {placement}{width}; subfigure/minipage has {width}
        for _ in range(2):
            w_grp = _read_balanced(s, pos_sw, "{", "}", allow_newline=False)
            if w_grp:
                _apply_span_blank(buf, pos_sw, w_grp[1])
                pos_sw = w_grp[1]

    # Unwrap \textcolor{color}{text} and \href{url}{text} first argument so color/url tokens don't enter prose/numbers
    s = "".join(buf)
    for m_two in re.finditer(r"\\(?:textcolor|href)\b", s):
        pos_t = m_two.end()
        opt_t = _read_balanced(s, pos_t, "[", "]", allow_newline=False)
        if opt_t:
            pos_t = opt_t[1]
        g_drop = _read_balanced(s, pos_t, "{", "}")
        if g_drop:
            g_keep = _read_balanced(s, g_drop[1], "{", "}")
            if g_keep:
                open_k = g_keep[1] - len(g_keep[0]) - 2
                close_k = g_keep[1] - 1
                _apply_span_blank(buf, m_two.start(), open_k + 1)
                if 0 <= close_k < len(buf) and buf[close_k] != "\n":
                    buf[close_k] = " "

    # 8c) Inspect tabular/longtable column specs (AW601), blank colspecs, extract table numbers & row bindings, then blank tables
    s = "".join(buf)
    vertical_rule_tables: list[tuple[int, str]] = []
    for m_tbegin in re.finditer(rf"\\begin\s*\{{\s*({TABULAR_ENVS})\s*\}}", s):
        env_t = m_tbegin.group(1)
        pos_t = m_tbegin.end()
        if env_t in {"tabular*", "tabularx"}:
            w_grp = _read_balanced(s, pos_t, "{", "}")
            if w_grp:
                pos_t = w_grp[1]
        opt_t = _read_balanced(s, pos_t, "[", "]")
        if opt_t:
            pos_t = opt_t[1]
        col_grp = _read_balanced(s, pos_t, "{", "}")
        if col_grp:
            raw_spec = col_grp[0]
            spec_no_at = re.sub(r"@\{[^}]*\}", "", raw_spec)
            if "|" in spec_no_at or "\\vrule" in raw_spec or "\\vline" in raw_spec:
                vertical_rule_tables.append((m_tbegin.start(), raw_spec.strip()[:40]))
            # Blank the column spec (e.g. p{3cm} or *{4}{c}) so layout widths never enter number_counts!
            _apply_span_blank(buf, m_tbegin.end(), col_grp[1])

    s = "".join(buf)
    number_counts: Counter = Counter()
    for m_tbl in re.finditer(rf"\\begin\s*\{{\s*({TABULAR_ENVS})\s*\}}(.*?)\\end\s*\{{\s*\1\s*\}}", s, flags=re.S):
        tbody = m_tbl.group(2)
        for m_vl in re.finditer(r"\\(?:vline|vrule)\b", tbody):
            vertical_rule_tables.append((m_tbl.start(2) + m_vl.start(), m_vl.group(0)))
        for row_raw in re.split(r"\\\\(?:\s*\[[^\]]*\])?", tbody):
            row_clean = re.sub(r"\\(?:toprule|midrule|bottomrule|hline|cline\{[^}]*\}|cmidrule(?:\([^)]*\))?\{[^}]*\})\b", " ", row_raw)
            for rn in NUMBER_RE.findall(_neutralize_numeric_ranges(row_clean)):
                number_counts[rn] += 1

    # Blank tabular / tikz / algorithm blocks so table cells and pseudocode don't pollute prose sentences
    for m_tb in re.finditer(rf"\\begin\{{({TABULAR_LIKE_ENVS})\}}.*?\\end\{{\1\}}", s, flags=re.S):
        _apply_span_blank(buf, m_tb.start(), m_tb.end())

    # Now extract prose numbers and ordered decimal/percentage result sequence
    s = "".join(buf)
    s_num = _neutralize_numeric_ranges(s)
    result_number_sequence: list[str] = []
    for m_num in NUMBER_RE.finditer(s_num):
        tok = m_num.group(0)
        number_counts[tok] += 1
        if RESULT_NUMBER_RE.match(tok):
            result_number_sequence.append(tok)

    # 9) Headings with optional [short] and balanced {long}
    headings: list[HeadingSpan] = []
    level_map = {"section": 1, "subsection": 2, "subsubsection": 3, "paragraph": 4}
    for m_h in re.finditer(r"\\(section|subsection|subsubsection|paragraph)\*?", s):
        lvl = level_map[m_h.group(1)]
        pos = m_h.end()
        opt = _read_balanced(s, pos, "[", "]")
        if opt is not None:
            pos = opt[1]
        grp = _read_balanced(s, pos, "{", "}")
        if grp is not None:
            clean_title = re.sub(r"\\[A-Za-z]+\*?", " ", grp[0])
            clean_title = " ".join(clean_title.replace("{", " ").replace("}", " ").split())
            line_no = bisect.bisect_right(newlines, m_h.start()) + 1
            headings.append(HeadingSpan(lvl, clean_title, m_h.start(), grp[1], line_no))
            _apply_span_blank(buf, m_h.start(), grp[1])

    # 9b) Footnote spans: blank `\footnote{` and closing `}` while recording interior range so sentences don't merge!
    s = "".join(buf)
    footnote_ranges: list[tuple[int, int]] = []
    for m_fn in re.finditer(r"\\footnote\b", s):
        pos_fn = m_fn.end()
        opt_fn = _read_balanced(s, pos_fn, "[", "]", allow_newline=False)
        if opt_fn:
            pos_fn = opt_fn[1]
        grp_fn = _read_balanced(s, pos_fn, "{", "}")
        if grp_fn:
            open_b = grp_fn[1] - len(grp_fn[0]) - 2
            close_b = grp_fn[1] - 1
            _apply_span_blank(buf, m_fn.start(), open_b + 1, head=FOOT_TOK)
            if 0 <= close_b < len(buf) and buf[close_b] != "\n":
                buf[close_b] = " "
            footnote_ranges.append((open_b + 1, close_b))

    # 10) Theorem-family environment counts & bold list items
    s = "".join(buf)
    env_counts: Counter = Counter()
    for env in THEOREM_FAMILY_ENVS:
        c = len(re.findall(rf"\\begin\s*\{{\s*{env}\*?\s*\}}", s))
        if c:
            env_counts[env] += c

    bold_list_items: list[int] = []
    for m_bi in re.finditer(
        r"\\item(?:\s*\[[^\]]*\])?\s*(?:\\(?:textbf|emph|textit)\s*\{[^}]{2,70}\}\s*[:.]?"
        r"|\{\s*\\(?:bf|it|em)\b[^}]{2,70}\}\s*[:.]?)",
        s,
    ):
        snippet = m_bi.group(0)
        if re.search(r"[:.]\s*\}?\s*$", snippet):
            bold_list_items.append(m_bi.start())

    # 11) Proof spans
    proof_pat = re.compile(r"\\(begin|end)\s*\{\s*(" + "|".join(PROOF_ENVS) + r")\s*\}")
    proof_stack: list[tuple[str, int, int]] = []
    raw_proof_spans: list[tuple[str, int, int, int]] = []
    for m_pf in proof_pat.finditer(s):
        kind, ename = m_pf.group(1), m_pf.group(2)
        if kind == "begin":
            after_begin = m_pf.end()
            opt = _read_balanced(s, after_begin, "[", "]", allow_newline=False)
            body_start = opt[1] if opt else after_begin
            proof_stack.append((ename, m_pf.start(), body_start))
        elif kind == "end" and proof_stack and proof_stack[-1][0] == ename:
            _, p_start, body_start = proof_stack.pop()
            if not proof_stack:
                raw_proof_spans.append((ename, p_start, body_start, m_pf.start()))

    # 12) Blank structural commands (\begin{...}[...], \end{...})
    for m_be in re.finditer(r"\\(?:begin|end)\s*\{[^}]*\}", s):
        end_p = m_be.end()
        if s[m_be.start() : m_be.start() + 6] == "\\begin":
            opt = _read_balanced(s, end_p, "[", "]", allow_newline=False)
            if opt:
                end_p = opt[1]
        _apply_span_blank(buf, m_be.start(), end_p)

    # Unwrap formatting commands (\emph{...}, \textbf{...}, \added{...}, \num{...}) in up to 4 fast passes
    fmt_re = re.compile(r"\\(?:emph|textbf|textit|textrm|textsc|textsf|underline|rev|newrev|added|DIFadd|num)\b")
    for _ in range(4):
        s = "".join(buf)
        matches = list(fmt_re.finditer(s))
        if not matches:
            break
        last_end = -1
        for m_fmt in matches:
            if m_fmt.start() < last_end:
                continue
            grp = _read_balanced(s, m_fmt.end(), "{", "}")
            if not grp:
                _apply_span_blank(buf, m_fmt.start(), m_fmt.end())
                last_end = m_fmt.end()
                continue
            open_b = grp[1] - len(grp[0]) - 2
            close_b = grp[1] - 1
            _apply_span_blank(buf, m_fmt.start(), open_b + 1)
            if 0 <= close_b < len(buf) and buf[close_b] != "\n":
                buf[close_b] = " "
            last_end = grp[1]

    # Blank any remaining stray control sequences \foo without eating their following words
    s = "".join(buf)
    for m_cs in re.finditer(r"\\[A-Za-z@]+\*?|\\[^A-Za-z\s]", s):
        _apply_span_blank(buf, m_cs.start(), m_cs.end())
    for idx_ch, ch in enumerate(buf):
        if ch in "{}~":
            buf[idx_ch] = " "

    display_math_events.sort(key=lambda x: x[0])
    display_math_sequence = [norm_r for _, norm_r in display_math_events]
    masked_prose = "".join(buf)
    logical_q, hedge_q = _extract_qualifiers(masked_prose)

    proofs: list[ProofSpan] = []
    for ename, p_start, body_start, body_end in raw_proof_spans:
        p_slice = masked_prose[body_start:body_end]
        w_cnt = len(re.findall(r"\b(?:[A-Za-z]{2,}|[aAI])\b", p_slice))
        d_cnt = p_slice.count(DISPLAY_TOK)
        raw_open = " ".join(raw[body_start : min(body_end, body_start + 600)].split())[:260]
        line_no = bisect.bisect_right(newlines, p_start) + 1
        proofs.append(ProofSpan(ename, p_start, body_end, line_no, w_cnt, d_cnt, raw_open))

    return LexedDocument(
        path=path,
        is_tex=True,
        raw=raw,
        masked_prose=masked_prose,
        newline_offsets=newlines,
        protected_ranges=prot_ranges,
        protected_slices=prot_slices,
        unclosed_protect_offsets=unclosed_protects,
        ignored_lines=ignored_lines,
        abstract_ranges=abstract_ranges,
        footnote_ranges=footnote_ranges,
        headings=headings,
        proofs=proofs,
        bold_list_items=bold_list_items,
        cite_counts=cite_counts,
        label_counts=label_counts,
        ref_counts=ref_counts,
        ref_offsets=ref_offsets,
        external_aux_labels=set(external_aux_labels or set()),
        math_counts=math_counts,
        display_math_sequence=display_math_sequence,
        number_counts=number_counts,
        result_number_sequence=result_number_sequence,
        table_row_counts=table_row_counts,
        logical_qualifier_counts=logical_q,
        hedge_counts=hedge_q,
        env_counts=env_counts,
        macro_defs=macro_defs,
        input_targets=input_targets,
        hidden_prompt_hits=hidden_hits,
        stacked_math_hits=stacked_math_hits,
        quantifier_hits=quantifier_hits,
        silent_align_hits=silent_align_hits,
        cite_grammar_hits=cite_grammar_hits,
        vertical_rule_tables=vertical_rule_tables,
        raster_figure_hits=raster_figure_hits,
        caption_records=caption_records,
        float_records=float_records,
    )


def _scan_markdown_fences(text: str) -> list[tuple[int, int]]:
    """CommonMark-compliant fenced code block finder (handles longer closing fences cleanly)."""
    spans: list[tuple[int, int]] = []
    open_re = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})[^`\n]*$", re.M)
    pos = 0
    n = len(text)
    while pos < n:
        m = open_re.search(text, pos)
        if not m:
            break
        fence = m.group(1)
        f_ch, f_len = fence[0], len(fence)
        line_end = text.find("\n", m.end())
        if line_end < 0:
            spans.append((m.start(), n))
            break
        close_re = re.compile(rf"^[ \t]{{0,3}}{re.escape(f_ch)}{{{f_len},}}[ \t]*$", re.M)
        mc = close_re.search(text, line_end + 1)
        if mc:
            spans.append((m.start(), mc.end()))
            pos = mc.end()
        else:
            spans.append((m.start(), n))
            break
    return spans


def lex_markdown(raw: str, path: str = "<memory>") -> LexedDocument:
    newlines = [i for i, ch in enumerate(raw) if ch == "\n"]
    buf = list(raw)

    # 1) YAML frontmatter at top of file
    m_yaml = re.match(r"\A---[ \t]*\r?\n.*?\r?\n---[ \t]*(?:\r?\n|\Z)", raw, flags=re.S)
    if m_yaml:
        _apply_span_blank(buf, m_yaml.start(), m_yaml.end())

    # 2) CommonMark fenced code blocks BEFORE directive/comment scanning
    s = "".join(buf)
    for st_f, en_f in _scan_markdown_fences(s):
        _apply_span_blank(buf, st_f, en_f)

    # 2b) Scan HTML comment directives (protect-begin/end, aw-ignore) and prompt injection
    s = "".join(buf)
    prot_ranges: list[tuple[int, int]] = []
    prot_slices: list[str] = []
    unclosed_protects: list[int] = []
    ignored_lines: dict[int, set[str]] = {}
    hidden_hits: list[tuple[int, str, str]] = []

    for m_inj in PROMPT_INJECTION_PHRASE_RE.finditer(s):
        hidden_hits.append((m_inj.start(), "ERROR", m_inj.group(0)))

    begin_md_re = re.compile(r"<!--\s*(?:aw|academic-writing)\s*:\s*protect-begin\s*-->", re.I)
    end_md_re = re.compile(r"<!--\s*(?:aw|academic-writing)\s*:\s*protect-end\s*-->", re.I)
    ignore_md_re = re.compile(r"<!--\s*aw-ignore(?:\s*:\s*([A-Za-z0-9_,\s-]+))?\s*-->", re.I)

    open_start: int | None = None
    pos = 0
    for line_no, line in enumerate(s.splitlines(keepends=True), start=1):
        if begin_md_re.search(line) and open_start is None:
            open_start = pos
        if end_md_re.search(line) and open_start is not None:
            end_pos = pos + len(line)
            prot_ranges.append((open_start, end_pos))
            prot_slices.append(raw[open_start:end_pos])
            open_start = None
        m_ig = ignore_md_re.search(line)
        if m_ig:
            spec = (m_ig.group(1) or "").strip()
            if not spec:
                ignored_lines.setdefault(line_no, set()).add("*")
            else:
                for tok in re.split(r"[,\s]+", spec):
                    if tok:
                        ignored_lines.setdefault(line_no, set()).add(tok.upper())
        pos += len(line)

    if open_start is not None:
        unclosed_protects.append(open_start)
        prot_ranges.append((open_start, len(raw)))
        prot_slices.append(raw[open_start:])

    # 3) HTML comments
    for m_hc in re.finditer(r"<!--.*?-->", s, flags=re.S):
        _apply_span_blank(buf, m_hc.start(), m_hc.end())

    # 4) Inline code spans
    s = "".join(buf)
    for m_ic in re.finditer(r"(`+)[^`\n]+?\1", s):
        _apply_span_blank(buf, m_ic.start(), m_ic.end(), head=CODE_TOK)

    # 5) GFM table alignment rows & horizontal rules
    s = "".join(buf)
    for m_tr in re.finditer(r"(?m)^[ \t]*\|?(?:[ \t]*:?-+:?[ \t]*\|)+[ \t]*:?-+:?[ \t]*\|?[ \t]*$", s):
        _apply_span_blank(buf, m_tr.start(), m_tr.end())
    for m_hr in re.finditer(r"(?m)^[ \t]*(?:---+|\*\*\*+|___+)[ \t]*$", s):
        _apply_span_blank(buf, m_hr.start(), m_hr.end())

    # 6) Math blocks BEFORE prose escape blanking (supports LaTeX envs, \[...\], $$...$$, \(...\), and Pandoc $...$)
    math_counts: Counter = Counter()
    display_math_events: list[tuple[int, str]] = []
    stacked_math_hits: list[tuple[int, str, str]] = []
    quantifier_hits: list[tuple[int, str]] = []
    silent_align_hits: list[tuple[int, int]] = []

    def inspect_md_math(payload: str, start_offset: int, is_inline: bool, env_name: str = "") -> None:
        tmp_seq: list[str] | None = None if is_inline else []
        _record_math_expr(payload, math_counts, display_seq=tmp_seq)
        if tmp_seq is not None:
            for r_idx, norm_r in enumerate(tmp_seq):
                display_math_events.append((start_offset + r_idx, norm_r))
        if STACKED_ACCENT_RE.search(payload):
            stacked_math_hits.append((start_offset, "Stacked accents", payload.strip()[:80]))
        if DEEP_SUBSCRIPT_RE.search(payload):
            stacked_math_hits.append((start_offset, "Three-tier nested subscript", payload.strip()[:80]))
        if is_inline and PROSE_QUANTIFIER_RE.search(payload):
            quantifier_hits.append((start_offset, payload.strip()[:80]))
        if not is_inline and env_name.startswith(("align", "eqnarray")):
            steps = _count_outer_align_steps(payload)
            if steps >= 5 and not re.search(r"\\(?:text|intertext|shortintertext|mbox)\b", payload):
                silent_align_hits.append((start_offset, steps))

    s = "".join(buf)
    for m_dm in re.finditer(rf"\\begin\{{({DISPLAY_MATH_ENVS})\}}(?P<body>.*?)\\end\{{\1\}}", s, flags=re.S):
        body = m_dm.group("body")
        inspect_md_math(body, m_dm.start(), is_inline=False, env_name=m_dm.group(1))
        pm = TRAIL_PUNCT_RE.search(body)
        _apply_span_blank(buf, m_dm.start(), m_dm.end(), head=DISPLAY_TOK, tail=pm.group(1) if pm else "")

    s = "".join(buf)
    for st_br, en_br, body_br in _scan_unescaped_delimited(s, r"\[", r"\]"):
        inspect_md_math(body_br, st_br, is_inline=False)
        pm = TRAIL_PUNCT_RE.search(body_br)
        _apply_span_blank(buf, st_br, en_br, head=DISPLAY_TOK, tail=pm.group(1) if pm else "")

    s = "".join(buf)
    for st_dd, en_dd, body_dd in _scan_unescaped_delimited(s, "$$", "$$"):
        inspect_md_math(body_dd, st_dd, is_inline=False)
        pm = TRAIL_PUNCT_RE.search(body_dd)
        _apply_span_blank(buf, st_dd, en_dd, head=DISPLAY_TOK, tail=pm.group(1) if pm else "")

    s = "".join(buf)
    for st_ip, en_ip, body_ip in _scan_unescaped_delimited(s, r"\(", r"\)", forbid_blank_line=True):
        inspect_md_math(body_ip, st_ip, is_inline=True)
        _apply_span_blank(buf, st_ip, en_ip, head=INLINE_TOK)

    s = "".join(buf)
    for st_im, en_im, body_im in _scan_unescaped_delimited(s, "$", "$", forbid_blank_line=True):
        if "\n" in body_im or not body_im or body_im[0].isspace() or body_im[-1].isspace():
            continue
        # Currency guard: "$5 and $10" has digits followed by space + words inside body_im and digits immediately after en_im
        if re.match(r"^\d+(?:[.,]\d+)?\s+[A-Za-z]", body_im) and en_im < len(s) and s[en_im].isdigit():
            continue
        inspect_md_math(body_im, st_im, is_inline=True)
        _apply_span_blank(buf, st_im, en_im, head=INLINE_TOK)

    # 7) Escaped specials in prose AFTER math extraction
    s = "".join(buf)
    for m_esc in re.finditer(r"\\[$*_`\\]", s):
        if not is_escaped(s, m_esc.start()):
            _apply_span_blank(buf, m_esc.start(), m_esc.end())

    # 8) Pandoc citations ([see @key, p. 3; @key2] and narrative @key) vs cross-refs ([@fig:x]) + Markdown images/links
    cite_counts: Counter = Counter()
    ref_counts: Counter = Counter()
    s = "".join(buf)
    for m_pc in re.finditer(r"\[([^\[\]\n]*@[A-Za-z0-9_:.#$%&\-+?<>~/][^\[\]\n]*)\]", s):
        keys = re.findall(r"(?<![A-Za-z0-9._%+-])@([A-Za-z0-9_:.#$%&\-+?<>~/]+)", m_pc.group(1))
        if not keys:
            continue
        has_cite = False
        for k in keys:
            k_clean = k.rstrip(".,;:)")
            if k_clean.lower().startswith(PANDOC_XREF_PREFIXES):
                ref_counts[k_clean] += 1
            else:
                cite_counts[k_clean] += 1
                has_cite = True
        _apply_span_blank(buf, m_pc.start(), m_pc.end(), head=CITE_TOK if has_cite else XREF_TOK)

    # Markdown images ![alt](path)
    s = "".join(buf)
    raster_figure_hits: list[tuple[int, str]] = []
    caption_records: list[tuple[int, str, int]] = []
    for m_img in re.finditer(r"!\[([^\]]*)\]\(([^)]*)\)", s):
        alt_txt = m_img.group(1).strip()
        url_parts = m_img.group(2).strip().split()
        img_url = url_parts[0] if url_parts else ""
        if img_url.lower().endswith((".png", ".jpg", ".jpeg", ".bmp")):
            raster_figure_hits.append((m_img.start(), img_url))
        alt_words = re.findall(r"\b(?:[A-Za-z]{2,}|[aAI])\b", alt_txt)
        caption_records.append((m_img.start(), alt_txt[:60], len(alt_words)))
        _apply_span_blank(buf, m_img.start(), m_img.end())

    # Standard Markdown links [text](url)
    s = "".join(buf)
    for m_lk in re.finditer(r"\[([^\]]+)\]\(([^)]+)\)", s):
        buf[m_lk.start()] = " "
        _apply_span_blank(buf, m_lk.end(1), m_lk.end())

    # Narrative Pandoc @Author2024 citations outside brackets/emails
    s = "".join(buf)
    for m_nc in re.finditer(r"(?<![A-Za-z0-9._%+-])@([A-Za-z][A-Za-z0-9_:.#$%&\-+?~/]*\d{2,4}[A-Za-z]?)", s):
        k_clean = m_nc.group(1).rstrip(".,;:)")
        if k_clean.lower().startswith(PANDOC_XREF_PREFIXES):
            ref_counts[k_clean] += 1
            _apply_span_blank(buf, m_nc.start(), m_nc.end(), head=XREF_TOK)
        else:
            cite_counts[k_clean] += 1
            _apply_span_blank(buf, m_nc.start(), m_nc.end(), head=CITE_TOK)

    # 9) Numbers inventory
    s = "".join(buf)
    s_num = _neutralize_numeric_ranges(s)
    number_counts: Counter = Counter()
    result_number_sequence: list[str] = []
    for m_num in NUMBER_RE.finditer(s_num):
        tok = m_num.group(0)
        number_counts[tok] += 1
        if RESULT_NUMBER_RE.match(tok):
            result_number_sequence.append(tok)

    # 10) Markdown headings
    headings: list[HeadingSpan] = []
    for m_h in re.finditer(r"(?m)^[ \t]*(#{1,6})[ \t]+([^\n]+)$", s):
        lvl = min(len(m_h.group(1)), 4)
        title = m_h.group(2).strip().rstrip("#").strip()
        line_no = bisect.bisect_right(newlines, m_h.start()) + 1
        headings.append(HeadingSpan(lvl, title, m_h.start(), m_h.end(), line_no))
        _apply_span_blank(buf, m_h.start(), m_h.end())

    # 11) Bold-colon list items
    s = "".join(buf)
    bold_list_items = [
        m.start()
        for m in re.finditer(r"(?m)^[ \t]*[-*+][ \t]+\*\*[^*\n]{2,65}\*\*[ \t]*[:—-]", s)
    ]

    for i, ch in enumerate(buf):
        if ch in "*_|":
            buf[i] = " "

    display_math_events.sort(key=lambda x: x[0])
    display_math_sequence = [norm_r for _, norm_r in display_math_events]
    masked_prose = "".join(buf)
    logical_q, hedge_q = _extract_qualifiers(masked_prose)

    return LexedDocument(
        path=path,
        is_tex=False,
        raw=raw,
        masked_prose=masked_prose,
        newline_offsets=newlines,
        protected_ranges=prot_ranges,
        protected_slices=prot_slices,
        unclosed_protect_offsets=unclosed_protects,
        ignored_lines=ignored_lines,
        headings=headings,
        bold_list_items=bold_list_items,
        cite_counts=cite_counts,
        ref_counts=ref_counts,
        math_counts=math_counts,
        display_math_sequence=display_math_sequence,
        number_counts=number_counts,
        result_number_sequence=result_number_sequence,
        logical_qualifier_counts=logical_q,
        hedge_counts=hedge_q,
        hidden_prompt_hits=hidden_hits,
        stacked_math_hits=stacked_math_hits,
        quantifier_hits=quantifier_hits,
        silent_align_hits=silent_align_hits,
        raster_figure_hits=raster_figure_hits,
        caption_records=caption_records,
    )


def _discover_aux_labels(tex_path: pathlib.Path, root_dir: pathlib.Path) -> set[str]:
    aux_labels: set[str] = set()
    candidates = [tex_path.with_suffix(".aux")]
    candidates.extend(sorted(root_dir.glob("*.aux")))
    seen_aux: set[pathlib.Path] = set()
    for aux in candidates:
        try:
            res = aux.resolve()
        except OSError:
            continue
        if res in seen_aux or not res.is_file():
            continue
        seen_aux.add(res)
        txt = res.read_text(encoding="utf-8", errors="ignore")
        for m in re.finditer(r"\\newlabel\{([^}]+)\}", txt):
            aux_labels.add(m.group(1).strip())
    return aux_labels


def lex_file(
    path: str | pathlib.Path,
    encoding: str = "utf-8-sig",
    follow_inputs: bool = False,
    root_dir: pathlib.Path | None = None,
    _active_stack: set[str] | None = None,
    _depth: int = 0,
    _aux_labels: set[str] | None = None,
) -> tuple[list[LexedDocument], list[str]]:
    """Lex a single file, a git:<rev>:<path> revision, or a multi-file LaTeX project."""
    s_path = str(path)
    is_git_spec = s_path.startswith("git:")

    if is_git_spec:
        parts = s_path.split(":", 2)
        if len(parts) != 3:
            raise ValueError(f"Invalid git revision spec {s_path!r} (expected 'git:<rev>:<path>').")
        git_rev, git_rel = parts[1], parts[2].replace("\\", "/")
        if root_dir is None:
            root_dir = pathlib.Path.cwd()
        key_id = f"git:{git_rev}:{pathlib.PurePosixPath(git_rel)}"
        suffix = pathlib.PurePosixPath(git_rel).suffix.lower()
        base_dir = None
    else:
        p_obj = pathlib.Path(path)
        resolved = p_obj.resolve()
        if root_dir is None:
            root_dir = resolved.parent
        key_id = str(resolved)
        suffix = resolved.suffix.lower()
        base_dir = resolved.parent
        if _aux_labels is None and suffix in {".tex", ".ltx"}:
            _aux_labels = _discover_aux_labels(resolved, root_dir)

    if _active_stack is None:
        _active_stack = set()
    if key_id in _active_stack:
        return [], [f"Cyclic input skipped: {s_path}"]
    if _depth > 20:
        return [], [f"Maximum input recursion depth (20) exceeded at {s_path}"]

    if suffix in {".tex", ".ltx"}:
        is_tex = True
    elif suffix in {".md", ".markdown", ".rmd", ".qmd", ".txt"}:
        is_tex = False
    else:
        raise ValueError(f"Unsupported manuscript file extension {suffix!r} for {path} (expected .tex, .md, .Rmd, .qmd).")

    raw = read_manuscript_text(path, encoding=encoding, cwd=root_dir)
    doc = (
        lex_tex(raw, s_path, base_dir=base_dir, external_aux_labels=_aux_labels)
        if is_tex
        else lex_markdown(raw, s_path)
    )
    docs = [doc]
    unresolved: list[str] = []

    if is_tex and follow_inputs and doc.input_targets:
        next_stack = set(_active_stack) | {key_id}
        for rel_target, line_no in doc.input_targets:
            if "\\" in rel_target and any(c in rel_target for c in "{}$"):
                unresolved.append(f"{s_path}:{line_no}: dynamic TeX input {rel_target!r}")
                continue
            raw_ext = pathlib.PurePosixPath(rel_target.replace("\\", "/")).suffix.lower()
            if raw_ext in SKIP_INPUT_EXTS:
                continue

            if is_git_spec:
                parent_posix = pathlib.PurePosixPath(git_rel).parent
                cands_git = [pathlib.PurePosixPath(rel_target), parent_posix / rel_target]
                chosen_git: str | None = None
                for cg in cands_git:
                    norm_parts: list[str] = []
                    escaped_root = False
                    for pt in cg.parts:
                        if pt in ("", "."):
                            continue
                        if pt == "..":
                            if not norm_parts:
                                escaped_root = True
                                break
                            norm_parts.pop()
                        else:
                            norm_parts.append(pt)
                    if escaped_root:
                        unresolved.append(f"{s_path}:{line_no}: input {rel_target!r} escapes project root")
                        chosen_git = "__ESCAPED__"
                        break
                    norm_rel = "/".join(norm_parts)
                    trial_rels = [norm_rel] if norm_rel.lower().endswith((".tex", ".ltx")) else [f"{norm_rel}.tex", norm_rel]
                    for tr in trial_rels:
                        chk = subprocess.run(["git", "cat-file", "-e", f"{git_rev}:{tr}"], cwd=str(root_dir), capture_output=True)
                        if chk.returncode == 0:
                            chosen_git = tr
                            break
                    if chosen_git:
                        break
                if chosen_git == "__ESCAPED__":
                    continue
                if not chosen_git:
                    unresolved.append(f"{s_path}:{line_no}: missing git input {rel_target!r}")
                    continue
                if pathlib.PurePosixPath(chosen_git).suffix.lower() not in {".tex", ".ltx"}:
                    unresolved.append(f"{s_path}:{line_no}: skipped non-TeX input {chosen_git!r}")
                    continue
                sub_docs, sub_unres = lex_file(
                    f"git:{git_rev}:{chosen_git}",
                    encoding=encoding,
                    follow_inputs=True,
                    root_dir=root_dir,
                    _active_stack=next_stack,
                    _depth=_depth + 1,
                    _aux_labels=_aux_labels,
                )
                docs.extend(sub_docs)
                unresolved.extend(sub_unres)
                continue

            # Filesystem resolution: try root_dir first (LaTeX working-dir convention), then current file's parent!
            assert base_dir is not None
            root_res = root_dir.resolve()
            trial_bases = [root_res] if root_res == base_dir.resolve() else [root_res, base_dir.resolve()]
            chosen_fs: pathlib.Path | None = None
            escaped_fs = False
            for tb in trial_bases:
                raw_cand = tb / rel_target
                trials = (
                    [raw_cand]
                    if raw_cand.suffix.lower() in {".tex", ".ltx"}
                    else [pathlib.Path(f"{raw_cand}.tex"), raw_cand]
                )
                for tc in trials:
                    try:
                        tc_res = tc.resolve()
                        tc_res.relative_to(root_res)
                    except ValueError:
                        escaped_fs = True
                        continue
                    if tc_res.is_file():
                        chosen_fs = tc_res
                        escaped_fs = False
                        break
                if chosen_fs is not None:
                    break

            if chosen_fs is None:
                if escaped_fs:
                    unresolved.append(f"{s_path}:{line_no}: input {rel_target!r} escapes project root {root_dir}")
                else:
                    unresolved.append(f"{s_path}:{line_no}: missing input file {rel_target!r}")
                continue

            if chosen_fs.suffix.lower() in SKIP_INPUT_EXTS:
                continue
            if chosen_fs.suffix.lower() not in {".tex", ".ltx"}:
                unresolved.append(f"{s_path}:{line_no}: skipped non-TeX input {chosen_fs.name!r}")
                continue

            sub_docs, sub_unres = lex_file(
                chosen_fs,
                encoding=encoding,
                follow_inputs=True,
                root_dir=root_dir,
                _active_stack=next_stack,
                _depth=_depth + 1,
                _aux_labels=_aux_labels,
            )
            docs.extend(sub_docs)
            unresolved.extend(sub_unres)

    return docs, unresolved
