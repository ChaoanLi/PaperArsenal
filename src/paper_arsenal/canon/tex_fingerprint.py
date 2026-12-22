"""Section-aware 23-feature LaTeX `.tex` structural fingerprinting & small-K peer calibration.

Implements Empirical Peer `.tex` Source Calibration to prevent LLM 'over-steering' ('用力过猛',
e.g. stuffing undefined `$...$` math into OpenReview abstracts, chopping ML/stats Introductions
into 7 `\\paragraph{Why...}` blocks, spamming `(Q1)/(Q2)` rhetorical questions, mid-sentence
ChatGPT `\\textbf{...}` bolding, takeaway boxes, or displacing removed `\\paragraph` tags into
bold pseudo-headings).

Zero external dependencies; Python 3.10+ compatible; pure read-only text parsing (never executes TeX).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import gzip
import hashlib
import io
import json
import math
from pathlib import Path
import re
import statistics
import tarfile
from typing import Any
import zlib


SCHEMA_VERSION = "peer-tex-fingerprint/1.0"
MAX_ARCHIVE_COMPRESSED_BYTES = 60 * 1024 * 1024
MAX_ARCHIVE_DECOMPRESSED_BYTES = 160 * 1024 * 1024
MAX_SINGLE_TEX_BYTES = 15 * 1024 * 1024
MAX_TAR_MEMBERS = 1500
MAX_INCLUDE_DEPTH = 10

_WINDOWS_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}

# Standard statistical/mathematical hyphenated idioms permissible once in abstracts (e.g. "$t$-statistic", "$L_2$")
_FAMILIAR_ABSTRACT_MATH_IDIOM_RE = re.compile(
    r"^\s*(?:[tpzfkdnmL]|L_(?:\{?[12]\}?|\{?\\infty\}?)|R\^2|\\ell_(?:\{?[12]\}?|\{?\\infty\}?)|s|K|N)\s*$"
)
_COMPLEX_ABSTRACT_MATH_RE = re.compile(
    r"\\(?:Theta|Omega|mathcal\s*\{\s*O\s*\}|sqrt|frac|sum|int|prod|sup|inf|min|max|log|exp|"
    r"rho|alpha|beta|gamma|delta|epsilon|varepsilon|sigma|theta|lambda|mu|nu|tau|phi|psi|omega|"
    r"le|leq|ge|geq|approx|sim|simeq|equiv|to|rightarrow|mapsto|cdot|times|pm|infty)\b"
    r"|[=<>^]|O_[pP]\s*\(|o_[pP]\s*\(|\bO\s*\("
)

_WORD_RE = re.compile(r"\b(?:[A-Za-z]{2,}|[aAI])\b")
_SECTION_CMD_RE = re.compile(
    r"\\(?P<cmd>section|subsection|subsubsection|paragraph)\*?\s*(?:\[[^\]]*\])?\s*\{",
    re.I,
)
_CONTRIB_CUE_RE = re.compile(
    r"\b(?:our\s+(?:main\s+|key\s+|primary\s+)?contributions?|summary\s+of\s+contributions?|contributions?\s+of\s+this\s+(?:paper|work))\b"
    r"|^contributions?\b",
    re.I,
)
_TAKEAWAY_OPEN_RE = re.compile(
    r"^\s*(?:\\noindent\s*)?\\(?:textbf|textit|emph)\s*\{\s*"
    r"(?:key\s+)?(?:takeaways?|insights?|findings?|observations?|main\s+(?:message|finding|idea)|bottom\s+line|tl;?dr)\b[^}]{0,40}\}",
    re.I,
)
_PSEUDO_BOLD_HEAD_RE = re.compile(
    r"^\s*(?:\\noindent\s*)?(?:\\textbf\s*\{(?P<b1>[^{}]{2,75})\}|\{\s*\\bfseries\b(?P<b2>[^{}]{2,75})\})\s*(?P<after>[.:?]?)",
    re.S,
)
_EXPLICIT_Q_LABEL_RE = re.compile(
    r"(?:\(\s*(?:RQ|Q)\s*[-.]?\s*\d+\s*\)|\b(?:Research\s+Question|Question|RQ)\s+\d+\s*[:.)])",
    re.I,
)
_CALLOUT_BOX_RE = re.compile(
    r"\\begin\s*\{\s*(?:tcolorbox|mdframed|framed|shaded|leftbar)\*?\s*\}",
    re.I,
)
_LIST_ENV_RE = re.compile(r"\\begin\s*\{\s*(?:itemize|enumerate|description)\s*\}", re.I)
_THEOREM_ENV_OPEN_RE = re.compile(
    r"\\begin\s*\{\s*(?P<env>theorem|thm|lemma|lem|proposition|prop|corollary|cor|assumption|ass|condition|definition|defn|remark|rem)\*?\s*\}"
    r"(?:\s*\[(?P<title>[^\]]{1,120})\])?",
    re.I,
)
_PROMOTIONAL_THM_WORD_RE = re.compile(
    r"\b(?:powerful|groundbreaking|remarkable|unprecedented|game[- ]changing|revolutionary|"
    r"synergistic|superior|novel|master|breakthrough|extraordinary)\b",
    re.I,
)
_CHECKMARK_CELL_RE = re.compile(
    r"\\(?:checkmark|cmark|xmark|times)\b|\\ding\s*\{\s*5[1-6]\s*\}|[✓✗✘✔]"
)
_INLINE_ENUM_PAIR_RE = re.compile(
    r"\(\s*i\s*\).{3,400}?\(\s*ii\s*\)|\(\s*a\s*\).{3,400}?\(\s*b\s*\)",
    re.I | re.S,
)
_INLINE_ENUM_REF_RE = re.compile(
    r"\b(?:conditions?|assumptions?|items?|parts?|properties|cases?|steps?|statements?)\s*\(\s*(?:i|a)\s*\)\s*(?:and|to|--|–|-)\s*\(\s*(?:ii|iii|b|c)\s*\)",
    re.I,
)
_METHOD_MACRO_DEF_RE = re.compile(
    r"\\(?:newcommand|providecommand|renewcommand|def)\*?\s*\{?\s*\\(?P<name>[A-Za-z]{3,24})\s*\}?\s*(?:\[\s*0\s*\])?\s*\{\s*"
    r"\\(?:textsc|texttt|textsf|mathsf|textbf)\s*\{(?P<expansion>[A-Za-z0-9_-]{2,30})\}\s*(?:\\xspace\s*)?\}"
)


@dataclass(frozen=True)
class FeatureSpec:
    feature_id: str
    role: str
    unit: str
    kind: str  # "count" | "binary" | "continuous"
    direction: str  # "upper" | "lower"
    min_delta: float
    description: str


FEATURE_REGISTRY: tuple[FeatureSpec, ...] = (
    FeatureSpec("f01_abs_inline_math", "abstract", "spans", "count", "upper", 2.0, "Inline math spans ($...$ or \\(...\\)) in Abstract"),
    FeatureSpec("f02_abs_complex_math", "abstract", "spans", "count", "upper", 1.0, "Symbolic/asymptotic formulas or Greek parameters in Abstract"),
    FeatureSpec("f03_abs_display_math", "abstract", "equations", "count", "upper", 1.0, "Display equations in Abstract"),
    FeatureSpec("f04_abs_words", "abstract", "words", "continuous", "upper", 45.0, "Abstract prose word count"),
    FeatureSpec("f05_intro_paragraph_headings", "intro", "headings", "count", "upper", 2.0, "Run-in \\paragraph or \\subsubsection headings in Introduction (excl. final Contributions)"),
    FeatureSpec("f06_intro_pseudo_bold_headings", "intro", "headings", "count", "upper", 2.0, "Bold paragraph-opening pseudo-headings in Introduction (excl. Contributions)"),
    FeatureSpec("f07_intro_line1_heading", "intro", "indicator", "binary", "upper", 1.0, "Introduction opens immediately with a subheading/bold label before prose"),
    FeatureSpec("f08_intro_anaphoric_heading_run", "intro", "headings", "count", "upper", 2.0, "Consecutive Introduction headings repeating the same opening word (e.g. Why... / Why...)"),
    FeatureSpec("f09_intro_question_marks", "intro", "questions", "count", "upper", 2.0, "Visible question marks (?) in Introduction prose and headings"),
    FeatureSpec("f10_intro_explicit_q_labels", "intro", "labels", "count", "upper", 1.0, "Explicit (Q1)/(RQ1)/Question 1 labels in Introduction"),
    FeatureSpec("f11_intro_lists_excl_contrib", "intro", "lists", "count", "upper", 1.0, "Bullet/numbered lists in Introduction outside Contributions"),
    FeatureSpec("f12_intro_contrib_items", "intro", "items", "count", "upper", 2.0, "Bullet items inside Introduction Contributions list"),
    FeatureSpec("f13_body_mid_sentence_bold", "body", "spans", "count", "upper", 2.0, "Mid-sentence \\textbf{...} phrase highlights in narrative prose"),
    FeatureSpec("f14_body_takeaway_labels", "body", "callouts", "count", "upper", 1.0, "Takeaway / Key Insight / Bottom Line bold paragraph callouts"),
    FeatureSpec("f15_body_callout_boxes", "body", "boxes", "count", "upper", 1.0, "tcolorbox / mdframed prose callout boxes in main body"),
    FeatureSpec("f16_body_narrative_lists_excl_contrib", "body", "lists", "count", "upper", 2.0, "Narrative itemize/enumerate lists outside Contributions and formal environments"),
    FeatureSpec("f17_body_inline_enum_para_frac", "body", "fraction", "continuous", "upper", 0.14, "Fraction of narrative paragraphs with inline (i)...(ii) enumerations"),
    FeatureSpec("f18_front_checkmark_matrix", "front", "indicator", "binary", "upper", 1.0, "Early binary checkmark/cross capability comparison table"),
    FeatureSpec("f19_pre_method_notation_dump_items", "intro", "items", "count", "upper", 4.0, "Rows/items in upfront symbol-dictionary table or list before Section 2"),
    FeatureSpec("f20_theory_promotional_thm_titles", "method_theory", "titles", "count", "upper", 1.0, "Promotional marketing adjectives in theorem optional titles"),
    FeatureSpec("f21_body_method_macro_max_window4", "body", "mentions_in_4_sents", "count", "upper", 2.0, "Max sentences repeating custom method-brand macro in a 4-sentence window"),
    FeatureSpec("f22_headings_colon_or_question_non_exp", "body", "headings", "count", "upper", 2.0, "Colon-bearing or question-ending section/subsection headings outside Experiments"),
    FeatureSpec("f23_body_paragraph_len_cv", "body", "cv", "continuous", "lower", 0.10, "Coefficient of variation of narrative paragraph lengths (low = uniform AI blocks)"),
)

FEATURE_SPEC_MAP: dict[str, FeatureSpec] = {fs.feature_id: fs for fs in FEATURE_REGISTRY}

SCAFFOLDING_MASS_FEATURES: tuple[str, ...] = (
    "f05_intro_paragraph_headings",
    "f06_intro_pseudo_bold_headings",
    "f08_intro_anaphoric_heading_run",
    "f09_intro_question_marks",
    "f10_intro_explicit_q_labels",
    "f13_body_mid_sentence_bold",
    "f14_body_takeaway_labels",
    "f15_body_callout_boxes",
    "f16_body_narrative_lists_excl_contrib",
)


def _is_escaped(text: str, pos: int) -> bool:
    i = pos - 1
    while i >= 0 and text[i] == "\\":
        i -= 1
    return (pos - i - 1) % 2 == 1


def _read_balanced_braces(text: str, open_brace_idx: int) -> tuple[str, int] | None:
    if open_brace_idx >= len(text) or text[open_brace_idx] != "{":
        return None
    depth = 0
    i = open_brace_idx
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "{" and not _is_escaped(text, i):
            depth += 1
        elif ch == "}" and not _is_escaped(text, i):
            depth -= 1
            if depth == 0:
                return text[open_brace_idx + 1 : i], i + 1
        i += 1
    return None


def strip_tex_comments_and_conditionals(tex: str) -> str:
    """Safely strip `%` comments (preserving `\\%` and `\\url{...%...}`) and `\\iffalse...\\fi` blocks."""
    # Remove \begin{comment}...\end{comment}
    cleaned = re.sub(r"\\begin\s*\{\s*comment\s*\}.*?\\end\s*\{\s*comment\s*\}", "", tex, flags=re.S)

    out_lines: list[str] = []
    in_verbatim = False
    verb_end_re = re.compile(r"\\end\s*\{\s*(?:verbatim\*?|Verbatim|lstlisting|minted)\s*\}")
    verb_begin_re = re.compile(r"\\begin\s*\{\s*(?:verbatim\*?|Verbatim|lstlisting|minted)\s*\}")
    url_cmd_re = re.compile(r"\\(?:url|href)\s*\{")

    for line in cleaned.splitlines():
        if in_verbatim:
            out_lines.append(line)
            if verb_end_re.search(line):
                in_verbatim = False
            continue
        if verb_begin_re.search(line) and not verb_end_re.search(line):
            in_verbatim = True
            out_lines.append(line)
            continue

        # Mask \url{...} / \href{...} spans so %20 inside URLs is never mistaken for a comment
        protected_spans: list[tuple[int, int]] = []
        for um in url_cmd_re.finditer(line):
            b_res = _read_balanced_braces(line, um.end() - 1)
            if b_res is not None:
                protected_spans.append((um.start(), b_res[1]))

        cut_idx: int | None = None
        for idx, ch in enumerate(line):
            if ch == "%" and not _is_escaped(line, idx):
                if any(a <= idx < b for a, b in protected_spans):
                    continue
                cut_idx = idx
                break
        if cut_idx is None:
            out_lines.append(line)
        elif cut_idx == 0:
            continue
        else:
            out_lines.append(line[:cut_idx])

    joined = "\n".join(out_lines)
    # Strip balanced \iffalse ... \fi (handling nested \if...\fi inside)
    token_re = re.compile(r"\\(?P<tok>iffalse\b|if[A-Za-z@]+\b|else\b|fi\b)")
    result_parts: list[str] = []
    cursor = 0
    suppress_depth = 0
    for tm in token_re.finditer(joined):
        tok = tm.group("tok")
        if suppress_depth == 0:
            if tok == "iffalse":
                result_parts.append(joined[cursor : tm.start()])
                suppress_depth = 1
                cursor = tm.end()
        else:
            if tok == "iffalse" or tok.startswith("if"):
                suppress_depth += 1
            elif tok == "fi":
                suppress_depth -= 1
                if suppress_depth == 0:
                    cursor = tm.end()
    if suppress_depth == 0:
        result_parts.append(joined[cursor:])
    return "".join(result_parts)


def _safe_virtual_member_path(raw_name: str) -> str | None:
    norm = raw_name.replace("\\", "/").strip("/")
    if not norm or norm.startswith("/") or ":" in norm:
        return None
    parts = [p for p in norm.split("/") if p and p != "."]
    if not parts or any(p == ".." for p in parts):
        return None
    for p in parts:
        stem = p.split(".")[0].upper()
        if stem in _WINDOWS_RESERVED:
            return None
    return "/".join(parts)


def load_virtual_tex_tree_from_bytes(raw_bytes: bytes, source_label: str = "archive") -> dict[str, Any]:
    """Unpack an arXiv `.tar.gz`, `.tar`, single-file `.gz`, or plain `.tex` payload into an in-memory virtual file map."""
    if not raw_bytes:
        return {"status": "empty", "files": {}, "reason": "Empty payload"}
    if len(raw_bytes) > MAX_ARCHIVE_COMPRESSED_BYTES:
        return {"status": "rejected", "files": {}, "reason": "Archive exceeds compressed size limit"}
    if raw_bytes[:5] == b"%PDF-":
        return {"status": "no_tex_source", "files": {}, "reason": "PDF-only submission without TeX source"}
    head_low = raw_bytes[:512].lstrip().lower()
    if head_low.startswith((b"<!doctype html", b"<html")):
        return {"status": "invalid_html", "files": {}, "reason": "HTML response instead of e-print bundle"}

    payload = raw_bytes
    if raw_bytes[:2] == b"\x1f\x8b":
        decomp = zlib.decompressobj(16 + zlib.MAX_WBITS)
        chunks: list[bytes] = []
        total = 0
        mv = memoryview(raw_bytes)
        for offset in range(0, len(mv), 65536):
            piece = decomp.decompress(mv[offset : offset + 65536], MAX_ARCHIVE_DECOMPRESSED_BYTES - total + 1)
            total += len(piece)
            if total > MAX_ARCHIVE_DECOMPRESSED_BYTES:
                return {"status": "rejected", "files": {}, "reason": "Decompressed stream exceeds safety cap"}
            chunks.append(piece)
        tail = decomp.flush()
        total += len(tail)
        if total > MAX_ARCHIVE_DECOMPRESSED_BYTES:
            return {"status": "rejected", "files": {}, "reason": "Decompressed stream exceeds safety cap"}
        chunks.append(tail)
        payload = b"".join(chunks)

    if payload[:5] == b"%PDF-":
        return {"status": "no_tex_source", "files": {}, "reason": "Gzipped PDF without TeX source"}

    files: dict[str, str] = {}
    lower_seen: set[str] = set()
    # Try tar archive first
    try:
        with tarfile.open(fileobj=io.BytesIO(payload), mode="r:*") as tf:
            members = tf.getmembers()
            if len(members) > MAX_TAR_MEMBERS:
                return {"status": "rejected", "files": {}, "reason": "Tar member count exceeds safety limit"}
            total_bytes = 0
            for m in members:
                if not m.isfile():
                    continue
                vpath = _safe_virtual_member_path(m.name)
                if vpath is None:
                    continue
                low_vp = vpath.lower()
                if low_vp in lower_seen:
                    continue
                if not (
                    low_vp.endswith((".tex", ".ltx", ".bbl", ".json", ".txt"))
                    or Path(low_vp).name.startswith("00readme")
                ):
                    continue
                if m.size > MAX_SINGLE_TEX_BYTES:
                    continue
                total_bytes += m.size
                if total_bytes > MAX_ARCHIVE_DECOMPRESSED_BYTES:
                    return {"status": "rejected", "files": {}, "reason": "Cumulative extracted text exceeds cap"}
                fobj = tf.extractfile(m)
                if fobj is not None:
                    files[vpath] = fobj.read(MAX_SINGLE_TEX_BYTES).decode("utf-8", errors="replace")
                    lower_seen.add(low_vp)
            if files:
                return {"status": "ok", "files": files, "source_label": source_label}
    except tarfile.TarError:
        pass

    # Fallback: single plain `.tex` file
    text = payload.decode("utf-8", errors="replace")
    if "\\documentclass" in text or "\\begin{document}" in text or "\\section" in text:
        return {"status": "ok", "files": {"main.tex": text}, "source_label": source_label}
    return {"status": "no_tex_source", "files": {}, "reason": "No recognizable LaTeX document found"}


def load_virtual_tex_tree_from_path(path: Path) -> dict[str, Any]:
    """Load a virtual `.tex` file map from a `.tex` file, a project directory, or an archive file."""
    p = path.resolve()
    if p.is_file():
        low = p.name.lower()
        if low.endswith((".tar.gz", ".tgz", ".tar", ".gz")):
            return load_virtual_tex_tree_from_bytes(p.read_bytes(), source_label=p.name)
        if low.endswith((".tex", ".ltx")):
            # Include sibling `.tex` files under p.parent so \input works seamlessly
            root = p.parent
            files: dict[str, str] = {}
            for tf in sorted(root.rglob("*.tex")):
                try:
                    rel = tf.resolve().relative_to(root).as_posix()
                except ValueError:
                    continue
                if tf.stat().st_size <= MAX_SINGLE_TEX_BYTES:
                    files[rel] = tf.read_text(encoding="utf-8", errors="replace")
            entry_rel = p.relative_to(root).as_posix()
            return {"status": "ok", "files": files, "preferred_main": entry_rel, "source_label": p.name}
        return {"status": "unsupported", "files": {}, "reason": f"Unsupported file extension: {p.suffix}"}

    if p.is_dir():
        files = {}
        for tf in sorted(p.rglob("*")):
            if not tf.is_file():
                continue
            low = tf.name.lower()
            if not (low.endswith((".tex", ".ltx", ".json")) or low.startswith("00readme")):
                continue
            try:
                rel = tf.resolve().relative_to(p).as_posix()
            except ValueError:
                continue
            if tf.stat().st_size <= MAX_SINGLE_TEX_BYTES:
                files[rel] = tf.read_text(encoding="utf-8", errors="replace")
        if files:
            return {"status": "ok", "files": files, "source_label": p.name}
        # Check if directory contains `.tar.gz` / `.gz` bundles
        archives = [a for a in sorted(p.iterdir()) if a.is_file() and a.name.lower().endswith((".tar.gz", ".tgz", ".gz"))]
        if len(archives) == 1:
            return load_virtual_tex_tree_from_bytes(archives[0].read_bytes(), source_label=archives[0].name)
    return {"status": "no_tex_source", "files": {}, "reason": f"No TeX files found in {path}"}


def _select_main_virtual_tex(files: dict[str, str], preferred_main: str | None = None) -> str | None:
    if preferred_main and preferred_main in files:
        return preferred_main

    # Check arXiv 00README.json / 00README.XXX
    for k, content in files.items():
        name_low = Path(k).name.lower()
        if name_low == "00readme.json":
            try:
                data = json.loads(content)
                for src in data.get("sources") or []:
                    if src.get("usage") == "toplevel" and src.get("filename") in files:
                        fn = str(src["filename"])
                        if not re.search(r"(?:supp|appendix|rebuttal|response)", fn, re.I):
                            return fn
            except Exception:
                pass
        elif name_low.startswith("00readme"):
            for ln in content.splitlines():
                parts = ln.strip().split()
                if len(parts) == 2 and parts[1].lower() == "toplevel" and parts[0] in files:
                    if not re.search(r"(?:supp|appendix|rebuttal|response)", parts[0], re.I):
                        return parts[0]

    candidates: list[tuple[int, int, str]] = []
    for k, txt in files.items():
        if not k.lower().endswith((".tex", ".ltx")):
            continue
        if re.search(r"(?:supp|appendix|rebuttal|response|cover_letter)", Path(k).stem, re.I):
            continue
        has_doc = "\\begin{document}" in txt
        has_cls = "\\documentclass" in txt
        if not (has_doc or has_cls):
            continue
        stem_low = Path(k).stem.lower()
        name_bonus = 2 if stem_low in {"main", "paper", "manuscript", "article", "icml", "neurips", "iclr"} else 0
        depth_penalty = -k.count("/")
        score = (4 if has_doc else 0) + (2 if has_cls else 0) + name_bonus + depth_penalty
        candidates.append((score, len(txt), k))

    if candidates:
        candidates.sort(reverse=True)
        return candidates[0][2]

    tex_keys = [k for k in files if k.lower().endswith((".tex", ".ltx"))]
    if len(tex_keys) == 1:
        return tex_keys[0]
    return None


def flatten_virtual_tex(files: dict[str, str], main_key: str) -> str:
    """Flatten `\\input`, `\\include`, and `\\subfile` within the virtual map (cycle-safe, depth-capped)."""
    input_re = re.compile(r"\\(?:input|include|subfile)\s*\{([^{}]+)\}")

    def _resolve_key(cur_key: str, raw_target: str) -> str | None:
        clean_t = raw_target.strip().strip('"').strip("'").replace("\\", "/")
        if not clean_t:
            return None
        cur_dir = Path(cur_key).parent.as_posix()
        prefixes = [cur_dir, ""] if cur_dir != "." else [""]
        exts = [""] if clean_t.lower().endswith((".tex", ".ltx")) else [".tex", ".ltx", ""]
        for pref in prefixes:
            for ext in exts:
                joined = f"{pref}/{clean_t}{ext}".strip("/") if pref else f"{clean_t}{ext}".strip("/")
                safe = _safe_virtual_member_path(joined)
                if safe and safe in files:
                    return safe
        return None

    def _expand(key: str, active_stack: tuple[str, ...], depth: int) -> str:
        raw = strip_tex_comments_and_conditionals(files.get(key, ""))
        if depth >= MAX_INCLUDE_DEPTH:
            return raw

        def _repl(match: re.Match[str]) -> str:
            target_key = _resolve_key(key, match.group(1))
            if target_key is None or target_key in active_stack:
                return ""
            sub = _expand(target_key, active_stack + (target_key,), depth + 1)
            # If \subfile has its own \begin{document}...\end{document}, unwrap inner body
            m_b = re.search(r"\\begin\s*\{\s*document\s*\}(.*?)\\end\s*\{\s*document\s*\}", sub, flags=re.S)
            return m_b.group(1) if m_b else sub

        return input_re.sub(_repl, raw)

    return _expand(main_key, (main_key,), 0)


def _extract_inline_math_spans(tex: str) -> list[str]:
    """Extract `$...$` (excluding `$$...$$` and `\\$`) and `\\(...\\)` spans."""
    spans: list[str] = []
    i = 0
    n = len(tex)
    while i < n:
        if tex[i] == "$" and not _is_escaped(tex, i):
            if i + 1 < n and tex[i + 1] == "$":
                # Skip display $$...$$
                j = i + 2
                while j + 1 < n and not (tex[j] == "$" and tex[j + 1] == "$" and not _is_escaped(tex, j)):
                    j += 1
                i = j + 2
                continue
            j = i + 1
            while j < n and not (tex[j] == "$" and not _is_escaped(tex, j)):
                j += 1
            if j < n:
                inner = tex[i + 1 : j].strip()
                if inner:
                    spans.append(inner)
                i = j + 1
                continue
        elif tex[i : i + 2] == "\\(" and not _is_escaped(tex, i):
            j = tex.find("\\)", i + 2)
            if j != -1:
                inner = tex[i + 2 : j].strip()
                if inner:
                    spans.append(inner)
                i = j + 2
                continue
        i += 1
    return spans


def _count_display_math(tex: str) -> int:
    env_c = len(
        re.findall(
            r"\\begin\s*\{\s*(?:equation|align|alignat|gather|multline|flalign|eqnarray|displaymath)\*?\s*\}",
            tex,
            flags=re.I,
        )
    )
    brack_c = len(re.findall(r"(?<!\\)\\\[", tex))
    dd_c = len(re.findall(r"(?<!\\)\$\$.*?(?<!\\)\$\$", tex, flags=re.S))
    return env_c + brack_c + dd_c


def _strip_math_and_envs_for_prose(tex: str, strip_theorems: bool = False) -> str:
    """Remove display math, inline math, floats/tables, algorithms, and optionally theorem environments."""
    t = re.sub(
        r"\\begin\s*\{\s*(?:figure|table|wrapfigure|wraptable|sidewaysfigure|sidewaystable|algorithm|algorithm2e|algorithmic|tikzpicture|tabular\*?|tabularx|longtable)\*?\s*\}.*?"
        r"\\end\s*\{\s*(?:figure|table|wrapfigure|wraptable|sidewaysfigure|sidewaystable|algorithm|algorithm2e|algorithmic|tikzpicture|tabular\*?|tabularx|longtable)\*?\s*\}",
        "\n\n",
        tex,
        flags=re.S | re.I,
    )
    if strip_theorems:
        t = re.sub(
            r"\\begin\s*\{\s*(?:theorem|thm|lemma|lem|proposition|prop|corollary|cor|assumption|ass|condition|definition|defn|proof|IEEEproof)\*?\s*\}.*?"
            r"\\end\s*\{\s*(?:theorem|thm|lemma|lem|proposition|prop|corollary|cor|assumption|ass|condition|definition|defn|proof|IEEEproof)\*?\s*\}",
            "\n\n",
            t,
            flags=re.S | re.I,
        )
    t = re.sub(
        r"\\begin\s*\{\s*(?:equation|align|alignat|gather|multline|flalign|eqnarray|displaymath)\*?\s*\}.*?"
        r"\\end\s*\{\s*(?:equation|align|alignat|gather|multline|flalign|eqnarray|displaymath)\*?\s*\}",
        " MATH ",
        t,
        flags=re.S | re.I,
    )
    t = re.sub(r"(?<!\\)\\\[.*?(?<!\\)\\\]", " MATH ", t, flags=re.S)
    t = re.sub(r"(?<!\\)\$\$.*?(?<!\\)\$\$", " MATH ", t, flags=re.S)
    t = re.sub(r"(?<!\\)\$(?:\\.|[^$\\])+(?<!\\)\$", " MATH ", t)
    t = re.sub(r"(?<!\\)\\\(.*?(?<!\\)\\\)", " MATH ", t, flags=re.S)
    return t


def _prose_words(tex: str) -> int:
    t = _strip_math_and_envs_for_prose(tex, strip_theorems=False)
    t = re.sub(r"\\(?:cite[A-Za-z*]*|autoref|cref|Cref|eqref|ref|label)\s*\{[^{}]*\}", " ", t)
    t = re.sub(r"\\[A-Za-z@]+\*?", " ", t)
    return len(_WORD_RE.findall(t))


def _extract_abstract(preamble_and_body: str) -> str:
    m_env = re.search(r"\\begin\s*\{\s*abstract\s*\}(.*?)\\end\s*\{\s*abstract\s*\}", preamble_and_body, flags=re.S | re.I)
    if m_env:
        return m_env.group(1).strip()
    for macro in ("ABSTRACT", "abstract"):
        m_mac = re.search(rf"\\{macro}\s*\{{", preamble_and_body)
        if m_mac:
            res = _read_balanced_braces(preamble_and_body, m_mac.end() - 1)
            if res is not None:
                return res[0].strip()
    return ""


def _classify_section_role(title: str, idx: int) -> str:
    clean = re.sub(r"\\[A-Za-z@]+\*?", " ", title).lower()
    clean = re.sub(r"[^a-z0-9 ]+", " ", clean)
    clean = " ".join(clean.split())
    if idx == 0 and re.search(r"\b(?:introduction|overview|motivation)\b", clean):
        return "intro"
    if re.search(r"\b(?:introduction)\b", clean):
        return "intro"
    if re.search(r"\b(?:related\s+work|prior\s+work|literature|background\s+and\s+related)\b", clean):
        return "related"
    if re.search(
        r"\b(?:experiment|experiments|empirical|simulation|simulations|numerical|evaluation|evaluations|case\s+stud|real\s+data|application|applications|benchmark)\b",
        clean,
    ):
        return "experiments"
    if re.search(
        r"\b(?:conclusion|conclusions|discussion|concluding|limitations|summary|future\s+work|broader\s+impact)\b",
        clean,
    ):
        return "discussion"
    return "method_theory"


def _split_main_sections(main_body: str) -> list[dict[str, Any]]:
    top_sec_re = re.compile(r"\\section\*?\s*(?:\[[^\]]*\])?\s*\{", re.I)
    secs: list[dict[str, Any]] = []
    matches = list(top_sec_re.finditer(main_body))
    for idx, m in enumerate(matches):
        b_res = _read_balanced_braces(main_body, m.end() - 1)
        if b_res is None:
            continue
        title, content_start = b_res
        content_end = matches[idx + 1].start() if idx + 1 < len(matches) else len(main_body)
        # Skip acknowledgments / impact statements at the end
        if re.search(r"\b(?:acknowledg|impact\s+statement|ethics\s+statement|reproducibility\s+statement)\b", title, re.I):
            continue
        role = _classify_section_role(title, idx)
        secs.append(
            {
                "index": idx,
                "title": title.strip(),
                "role": role,
                "content": main_body[content_start:content_end],
            }
        )
    return secs


def _split_intro_and_contributions(intro_content: str) -> tuple[str, str]:
    """Separate main Introduction narrative from a trailing `Contributions` block or embedded `Related Work` subsection."""
    # First cut off any embedded \subsection{Related Work} inside Introduction
    sub_rel = re.search(
        r"\\subsection\*?\s*(?:\[[^\]]*\])?\s*\{\s*(?:related\s+work|prior\s+work|literature)[^}]*\}",
        intro_content,
        flags=re.I,
    )
    trimmed_intro = intro_content[: sub_rel.start()] if sub_rel else intro_content

    # Look for a Contributions heading, bold lead-in, or "Our main contributions are..." cue
    heading_contrib = re.search(
        r"(?:\\(?:subsection|subsubsection|paragraph)\*?\s*\{[^{}]*contribut[^{}]*\}|"
        r"(?:^|\n)\s*(?:\\noindent\s*)?\\(?:textbf|emph)\s*\{[^{}]{0,35}contribut[^{}]{0,25}\}|"
        r"(?:^|\n)[^\n]{0,70}\bour\s+(?:main\s+|key\s+|primary\s+)?contributions?\s+(?:are|can\s+be|include)\b)",
        trimmed_intro,
        flags=re.I,
    )
    if heading_contrib:
        return trimmed_intro[: heading_contrib.start()], trimmed_intro[heading_contrib.start() :]
    return trimmed_intro, ""


def _count_mid_sentence_bold(prose_tex: str) -> int:
    """Count `\\textbf{1-8 words}` inside sentences (not at paragraph/item start, not table cells)."""
    stripped = _strip_math_and_envs_for_prose(prose_tex, strip_theorems=True)
    count = 0
    for para in re.split(r"\n[ \t]*\n", stripped):
        p_trim = para.strip()
        if not p_trim:
            continue
        # Strip leading section/paragraph headings so prose right after `\paragraph{...}` is still scanned!
        p_clean = re.sub(
            r"^\s*\\(?:section|subsection|subsubsection|paragraph)\*?\s*(?:\[[^\]]*\])?\s*\{[^{}]*\}\s*",
            "",
            p_trim,
        )
        if not p_clean:
            continue
        # Remove \item bold lead-ins
        p_clean = re.sub(r"\\item(?:\s*\[[^\]]*\])?\s*\\textbf\s*\{[^{}]{1,80}\}", " ITEM ", p_clean)
        # Remove paragraph-initial bold pseudo-heading
        p_clean = _PSEUDO_BOLD_HEAD_RE.sub(" ", p_clean, count=1)
        for bm in re.finditer(r"\\textbf\s*\{([^{}]{2,70})\}", p_clean):
            words = _WORD_RE.findall(bm.group(1))
            if not (1 <= len(words) <= 9):
                continue
            before_ch = p_clean[max(0, bm.start() - 25) : bm.start()]
            after_ch = p_clean[bm.end() : min(len(p_clean), bm.end() + 25)]
            # Must have a word character before it in the same clause/sentence (not right after . ! ? : \n)
            if re.search(r"[A-Za-z0-9,;)]\s*$", before_ch) and re.search(r"^\s*[A-Za-z0-9,;:.?)]", after_ch):
                count += 1
    return count


def extract_tex_structural_features(flattened_tex: str, doc_id: str = "document") -> dict[str, Any]:
    """Compute all 23 section-scoped LaTeX structural features + paper-type & scaffolding mass."""
    cleaned = strip_tex_comments_and_conditionals(flattened_tex)

    # Extract macro definitions from preamble + body before cutting \begin{document}
    method_macros: list[tuple[str, str]] = [
        (m.group("name"), m.group("expansion")) for m in _METHOD_MACRO_DEF_RE.finditer(cleaned)
    ]

    m_doc_start = re.search(r"\\begin\s*\{\s*document\s*\}", cleaned)
    m_doc_end = re.search(r"\\end\s*\{\s*document\s*\}", cleaned)
    doc_interior = cleaned[m_doc_start.end() : (m_doc_end.start() if m_doc_end else len(cleaned))] if m_doc_start else cleaned

    # Extract abstract (checking full cleaned source in case \ABSTRACT sits before \begin{document})
    abstract_tex = _extract_abstract(cleaned)

    # Cut main body before \appendix / \bibliography / \begin{thebibliography}
    m_stop = re.search(
        r"\\appendix\b|\\begin\s*\{\s*(?:appendix|appendices|thebibliography)\s*\}|\\bibliography\s*\{|\\printbibliography\b",
        doc_interior,
        flags=re.I,
    )
    main_body = doc_interior[: m_stop.start()] if m_stop else doc_interior

    sections = _split_main_sections(main_body)
    role_blobs: dict[str, list[str]] = {
        "intro": [],
        "related": [],
        "method_theory": [],
        "experiments": [],
        "discussion": [],
    }
    for s in sections:
        role_blobs.setdefault(s["role"], []).append(s["content"])

    intro_raw = "\n\n".join(role_blobs["intro"])
    # If embedded \subsection{Related Work} lived inside Intro, move its content to related
    sub_rel = re.search(
        r"\\subsection\*?\s*(?:\[[^\]]*\])?\s*\{\s*(?:related\s+work|prior\s+work|literature)[^}]*\}",
        intro_raw,
        flags=re.I,
    )
    if sub_rel:
        role_blobs["related"].append(intro_raw[sub_rel.end() :])

    intro_pre_contrib, intro_contrib = _split_intro_and_contributions(intro_raw)

    # --- F01..F04: Abstract ---
    abs_inline_spans = _extract_inline_math_spans(abstract_tex)
    f01_abs_inline_math = len(abs_inline_spans)
    f02_abs_complex_math = sum(
        1
        for sp in abs_inline_spans
        if not _FAMILIAR_ABSTRACT_MATH_IDIOM_RE.match(sp)
        and (_COMPLEX_ABSTRACT_MATH_RE.search(sp) is not None or len(sp) >= 6)
    )
    f03_abs_display_math = _count_display_math(abstract_tex)
    f04_abs_words = _prose_words(abstract_tex)

    # --- F05..F12: Introduction ---
    intro_headings: list[tuple[str, str, int]] = []
    for hm in _SECTION_CMD_RE.finditer(intro_pre_contrib):
        cmd = hm.group("cmd").lower()
        b_res = _read_balanced_braces(intro_pre_contrib, hm.end() - 1)
        h_title = b_res[0].strip() if b_res else ""
        if _CONTRIB_CUE_RE.search(h_title):
            continue
        if cmd in {"paragraph", "subsubsection"}:
            intro_headings.append((cmd, h_title, hm.start()))

    f05_intro_paragraph_headings = len(intro_headings)

    # Bold paragraph-opening pseudo-headings in Intro (outside list items & theorems)
    intro_prose_no_lists = re.sub(
        r"\\begin\s*\{\s*(?:itemize|enumerate|description)\s*\}.*?\\end\s*\{\s*(?:itemize|enumerate|description)\s*\}",
        "\n\n",
        _strip_math_and_envs_for_prose(intro_pre_contrib, strip_theorems=True),
        flags=re.S | re.I,
    )
    pseudo_titles_with_pos: list[tuple[str, int]] = []
    for pm in re.finditer(r"(?:^|\n[ \t]*\n)([ \t]*[^\n]+(?:\n(?![ \t]*\n)[^\n]+)*)", intro_prose_no_lists):
        para_str = pm.group(1)
        if _TAKEAWAY_OPEN_RE.match(para_str):
            continue
        pbm = _PSEUDO_BOLD_HEAD_RE.match(para_str)
        if pbm:
            b_txt = (pbm.group("b1") or pbm.group("b2") or "").strip()
            punct_in = b_txt[-1:] in {".", ":", "?"}
            punct_out = bool(pbm.group("after"))
            b_words = _WORD_RE.findall(b_txt)
            if (punct_in or punct_out) and 1 <= len(b_words) <= 10 and not _CONTRIB_CUE_RE.search(b_txt):
                # Require trailing prose after the bold label in the same paragraph (or standalone bold line)
                pseudo_titles_with_pos.append((b_txt, pm.start(1)))

    f06_intro_pseudo_bold_headings = len(pseudo_titles_with_pos)

    # F07: Line-1 heading in Intro (subheading or pseudo-heading within first 20 prose words of Intro)
    all_intro_head_offsets = [pos for _, _, pos in intro_headings] + [pos for _, pos in pseudo_titles_with_pos]
    for sm in re.finditer(r"\\subsection\*?\s*(?:\[[^\]]*\])?\s*\{", intro_pre_contrib, re.I):
        all_intro_head_offsets.append(sm.start())
    f07_intro_line1_heading = 0
    if all_intro_head_offsets:
        earliest = min(all_intro_head_offsets)
        if _prose_words(intro_pre_contrib[:earliest]) < 20:
            f07_intro_line1_heading = 1

    # F08: Consecutive anaphoric run-in/pseudo-headings in Intro sharing the same opening word (e.g. Why / Why / Why)
    ordered_intro_titles = [
        t
        for _, t in sorted(
            [(pos, h_t) for _, h_t, pos in intro_headings] + [(pos, b_t) for b_t, pos in pseudo_titles_with_pos],
            key=lambda x: x[0],
        )
    ]
    max_anaphoric_run = 0
    cur_word = ""
    cur_run = 0
    for ht in ordered_intro_titles:
        w_list = _WORD_RE.findall(ht)
        first_w = w_list[0].lower() if w_list else ""
        if first_w and first_w not in {"the", "a", "an"} and first_w == cur_word:
            cur_run += 1
        else:
            cur_word = first_w
            cur_run = 1 if first_w else 0
        if cur_run >= 2 and cur_run > max_anaphoric_run:
            max_anaphoric_run = cur_run
    f08_intro_anaphoric_heading_run = max_anaphoric_run

    # F09 & F10: Intro visible question marks and explicit (Q1)/(RQ1) labels
    intro_for_q = _strip_math_and_envs_for_prose(intro_raw, strip_theorems=False)
    intro_for_q = re.sub(r"\\(?:cite[A-Za-z*]*|url|href)\s*\{[^{}]*\}", " ", intro_for_q)
    f09_intro_question_marks = len(re.findall(r"\?(?!\?)", intro_for_q))
    f10_intro_explicit_q_labels = len(_EXPLICIT_Q_LABEL_RE.findall(intro_for_q))

    # F11 & F12: Intro lists outside contributions vs contribution items
    intro_no_thm = _strip_math_and_envs_for_prose(intro_pre_contrib, strip_theorems=True)
    f11_intro_lists_excl_contrib = len(_LIST_ENV_RE.findall(intro_no_thm))
    f12_intro_contrib_items = len(re.findall(r"\\item\b", intro_contrib)) if intro_contrib else 0

    # --- F13..F23: Main Body ---
    narrative_body = "\n\n".join(
        [intro_pre_contrib]
        + role_blobs["related"]
        + role_blobs["method_theory"]
        + role_blobs["experiments"]
        + role_blobs["discussion"]
    )
    f13_body_mid_sentence_bold = _count_mid_sentence_bold(narrative_body)

    body_no_floats = _strip_math_and_envs_for_prose(main_body, strip_theorems=True)
    f14_body_takeaway_labels = sum(
        1 for para in re.split(r"\n[ \t]*\n", body_no_floats) if _TAKEAWAY_OPEN_RE.match(para.strip())
    )
    # Callout boxes excluding verbatim/prompt boxes
    box_matches = re.findall(
        r"\\begin\s*\{\s*(?:tcolorbox|mdframed|framed|shaded|leftbar)\*?\s*\}(.*?)\\end\s*\{\s*(?:tcolorbox|mdframed|framed|shaded|leftbar)\*?\s*\}",
        main_body,
        flags=re.S | re.I,
    )
    f15_body_callout_boxes = sum(
        1 for bx in box_matches if not re.search(r"\\begin\s*\{\s*(?:verbatim|lstlisting|minted|algorithm)", bx, re.I)
    )
    f16_body_narrative_lists_excl_contrib = len(_LIST_ENV_RE.findall(_strip_math_and_envs_for_prose(narrative_body, strip_theorems=True)))

    # F17: Inline (i)...(ii) / (a)...(b) enumeration paragraph fraction
    eligible_paras: list[str] = []
    para_word_counts: list[int] = []
    inline_enum_paras = 0
    for para in re.split(r"\n[ \t]*\n", _strip_math_and_envs_for_prose(narrative_body, strip_theorems=True)):
        p_clean = re.sub(r"\\(?:section|subsection|subsubsection|paragraph)\*?\s*\{[^{}]*\}", " ", para)
        if "\\item" in p_clean:
            continue
        wc = len(_WORD_RE.findall(re.sub(r"\\[A-Za-z@]+\*?", " ", p_clean)))
        if wc >= 18:
            eligible_paras.append(p_clean)
            para_word_counts.append(wc)
            scrubbed_refs = _INLINE_ENUM_REF_RE.sub(" ", p_clean)
            if _INLINE_ENUM_PAIR_RE.search(scrubbed_refs):
                inline_enum_paras += 1

    f17_body_inline_enum_para_frac = round(inline_enum_paras / len(eligible_paras), 4) if eligible_paras else 0.0

    # F18: Early binary checkmark/cross comparison matrix (first table or any table in intro/related)
    tables_in_order = re.findall(r"\\begin\s*\{\s*table\*?\s*\}.*?\\end\s*\{\s*table\*?\s*\}", main_body, flags=re.S | re.I)
    front_tables = tables_in_order[:1]
    for tb in re.findall(
        r"\\begin\s*\{\s*table\*?\s*\}.*?\\end\s*\{\s*table\*?\s*\}",
        intro_raw + "\n" + "\n".join(role_blobs["related"]),
        flags=re.S | re.I,
    ):
        if tb not in front_tables:
            front_tables.append(tb)
    f18_front_checkmark_matrix = 1 if any(len(_CHECKMARK_CELL_RE.findall(tb)) >= 4 for tb in front_tables) else 0

    # F19: Pre-method upfront symbol-dictionary dump (tabular or list under a Notation heading before 2nd section)
    pre_sec2 = sections[0]["content"] if sections else ""
    if len(sections) >= 2 and re.search(r"\b(?:notation|nomenclature|symbols)\b", sections[1]["title"], re.I):
        pre_sec2 += "\n" + sections[1]["content"]
    f19_pre_method_notation_dump_items = 0
    m_not = re.search(
        r"\\(?:subsection|subsubsection|paragraph)\*?\s*\{\s*(?:notations?|nomenclature|symbols\s+and\s+notation)[^}]*\}(.*)",
        pre_sec2,
        flags=re.I | re.S,
    )
    if m_not:
        not_seg = m_not.group(1)[:4000]
        # Only count tabular rows or list \items (a normal 3-sentence AoS notation paragraph scores 0!)
        tab_m = re.search(r"\\begin\s*\{\s*(?:tabular\*?|tabularx|longtable)\s*\}(.*?)\\end\s*\{\s*(?:tabular\*?|tabularx|longtable)\s*\}", not_seg, flags=re.S | re.I)
        if tab_m:
            f19_pre_method_notation_dump_items += max(0, len(re.findall(r"\\\\", tab_m.group(1))) - 1)
        list_m = re.search(r"\\begin\s*\{\s*(?:itemize|enumerate|description)\s*\}(.*?)\\end\s*\{\s*(?:itemize|enumerate|description)\s*\}", not_seg, flags=re.S | re.I)
        if list_m:
            f19_pre_method_notation_dump_items += len(re.findall(r"\\item\b", list_m.group(1)))

    # F20: Promotional marketing adjectives inside theorem optional titles
    thm_matches = list(_THEOREM_ENV_OPEN_RE.finditer(main_body))
    f20_theory_promotional_thm_titles = sum(
        1 for tm in thm_matches if tm.group("title") and _PROMOTIONAL_THM_WORD_RE.search(tm.group("title"))
    )

    # F21: Max custom method-branding macro sentence occupancy in any 4-sentence window
    f21_body_method_macro_max_window4 = 0
    if method_macros:
        pat_parts = [rf"\\{re.escape(nm)}\b" for nm, _ in method_macros] + [
            rf"\b{re.escape(exp)}\b" for _, exp in method_macros if len(exp) >= 4
        ]
        brand_re = re.compile("|".join(pat_parts))
        for sec in sections:
            sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", _strip_math_and_envs_for_prose(sec["content"])) if len(_WORD_RE.findall(s)) >= 5]
            flags = [1 if brand_re.search(s) else 0 for s in sents]
            for idx in range(len(flags)):
                win_sum = sum(flags[idx : idx + 4])
                if win_sum > f21_body_method_macro_max_window4:
                    f21_body_method_macro_max_window4 = win_sum

    # F22: Colon-bearing or question-ending section/subsection titles outside Experiments (excluding "Example 1:" series)
    f22_headings_colon_or_question_non_exp = 0
    for sec in sections:
        if sec["role"] == "experiments":
            continue
        titles_to_check = [sec["title"]]
        for sub_m in re.finditer(r"\\(?:subsection|subsubsection)\*?\s*(?:\[[^\]]*\])?\s*\{", sec["content"], re.I):
            b_res = _read_balanced_braces(sec["content"], sub_m.end() - 1)
            if b_res:
                titles_to_check.append(b_res[0].strip())
        for ht in titles_to_check:
            ht_plain = re.sub(r"(?<!\\)\$.*?(?<!\\)\$", "", ht).strip()
            if re.match(r"^(?:example|case|step|stage|setting|regime|theorem|proposition|remark)\s+\d+\s*:", ht_plain, re.I):
                continue
            if ":" in ht_plain or ht_plain.endswith("?"):
                f22_headings_colon_or_question_non_exp += 1

    # F23: Paragraph-length CV (SD / Mean)
    if len(para_word_counts) >= 5:
        mean_pw = sum(para_word_counts) / len(para_word_counts)
        sd_pw = math.sqrt(sum((x - mean_pw) ** 2 for x in para_word_counts) / len(para_word_counts))
        f23_body_paragraph_len_cv = round(sd_pw / max(1.0, mean_pw), 4)
    else:
        f23_body_paragraph_len_cv = 0.45

    # Exposures & Paper-Type Classification
    intro_words = max(1, _prose_words(intro_raw))
    main_words = max(1, _prose_words(main_body))
    exp_words = _prose_words("\n\n".join(role_blobs["experiments"]))
    exp_share = exp_words / main_words
    thm_total = len(thm_matches)
    if thm_total >= 4 and exp_share < 0.22:
        paper_type = "theory"
    elif thm_total >= 1:
        paper_type = "stats_ml"
    else:
        paper_type = "empirical"

    features: dict[str, float | int] = {
        "f01_abs_inline_math": f01_abs_inline_math,
        "f02_abs_complex_math": f02_abs_complex_math,
        "f03_abs_display_math": f03_abs_display_math,
        "f04_abs_words": f04_abs_words,
        "f05_intro_paragraph_headings": f05_intro_paragraph_headings,
        "f06_intro_pseudo_bold_headings": f06_intro_pseudo_bold_headings,
        "f07_intro_line1_heading": f07_intro_line1_heading,
        "f08_intro_anaphoric_heading_run": f08_intro_anaphoric_heading_run,
        "f09_intro_question_marks": f09_intro_question_marks,
        "f10_intro_explicit_q_labels": f10_intro_explicit_q_labels,
        "f11_intro_lists_excl_contrib": f11_intro_lists_excl_contrib,
        "f12_intro_contrib_items": f12_intro_contrib_items,
        "f13_body_mid_sentence_bold": f13_body_mid_sentence_bold,
        "f14_body_takeaway_labels": f14_body_takeaway_labels,
        "f15_body_callout_boxes": f15_body_callout_boxes,
        "f16_body_narrative_lists_excl_contrib": f16_body_narrative_lists_excl_contrib,
        "f17_body_inline_enum_para_frac": f17_body_inline_enum_para_frac,
        "f18_front_checkmark_matrix": f18_front_checkmark_matrix,
        "f19_pre_method_notation_dump_items": f19_pre_method_notation_dump_items,
        "f20_theory_promotional_thm_titles": f20_theory_promotional_thm_titles,
        "f21_body_method_macro_max_window4": f21_body_method_macro_max_window4,
        "f22_headings_colon_or_question_non_exp": f22_headings_colon_or_question_non_exp,
        "f23_body_paragraph_len_cv": f23_body_paragraph_len_cv,
    }
    scaffolding_mass = int(sum(int(features[k]) for k in SCAFFOLDING_MASS_FEATURES))

    return {
        "doc_id": doc_id,
        "paper_type": paper_type,
        "exposures": {
            "abstract_present": bool(abstract_tex.strip()),
            "intro_present": bool(intro_raw.strip()),
            "intro_words": intro_words,
            "main_words": main_words,
            "experiment_word_share": round(exp_share, 3),
            "theorem_env_count": thm_total,
            "section_count": len(sections),
            "eligible_paragraphs": len(eligible_paras),
        },
        "total_scaffolding_mass": scaffolding_mass,
        "features": features,
    }


def extract_features_from_path_or_bytes(
    source: Path | bytes,
    doc_id: str = "document",
) -> dict[str, Any]:
    """Load, select main `.tex`, flatten `\\input`s, and return the 23-feature structural record."""
    if isinstance(source, bytes):
        tree = load_virtual_tex_tree_from_bytes(source, source_label=doc_id)
    else:
        tree = load_virtual_tex_tree_from_path(source)
    if tree.get("status") != "ok":
        return {"doc_id": doc_id, "status": tree.get("status", "error"), "reason": tree.get("reason", "")}
    files: dict[str, str] = tree["files"]
    main_key = _select_main_virtual_tex(files, preferred_main=tree.get("preferred_main"))
    if main_key is None:
        return {"doc_id": doc_id, "status": "unresolved_main", "reason": "Could not identify main .tex entry"}
    flattened = flatten_virtual_tex(files, main_key)
    sha256 = hashlib.sha256(flattened.encode("utf-8", errors="replace")).hexdigest()
    rec = extract_tex_structural_features(flattened, doc_id=doc_id)
    rec["status"] = "ok"
    rec["main_tex"] = main_key
    rec["flattened_sha256"] = sha256
    return rec


def _negbin_upper_tail_prob(d: int, sum_x: float, sum_w: float, w_d: float) -> float:
    """Exact posterior predictive P(X_d >= d) under Gamma(1/2, 0) prior with exposure weights."""
    if d <= 0:
        return 1.0
    r = 0.5 + max(0.0, sum_x)
    p = sum_w / max(1e-9, sum_w + max(1e-6, w_d))
    q = 1.0 - p
    # Sum k = 0 .. d-1 of NegBin(k | r, p) = Gamma(k+r)/(k! Gamma(r)) * p^r * q^k
    cdf_below = 0.0
    log_p_r = r * math.log(max(1e-15, p))
    log_q = math.log(max(1e-15, q))
    lgamma_r = math.lgamma(r)
    for k in range(d):
        log_pmf = math.lgamma(k + r) - math.lgamma(k + 1) - lgamma_r + log_p_r + k * log_q
        cdf_below += math.exp(max(-700.0, min(0.0, log_pmf)))
    return max(0.0, min(1.0, 1.0 - cdf_below))


def _feature_exposure(rec: dict[str, Any], spec: FeatureSpec) -> float:
    exp = rec.get("exposures") or {}
    if spec.role == "intro" and spec.kind == "count" and spec.feature_id not in {"f10_intro_explicit_q_labels", "f12_intro_contrib_items"}:
        return max(0.25, float(exp.get("intro_words", 600)) / 1000.0)
    if spec.role == "body" and spec.kind == "count" and spec.feature_id not in {"f15_body_callout_boxes", "f21_body_method_macro_max_window4"}:
        return max(0.5, float(exp.get("main_words", 4000)) / 1000.0)
    return 1.0


def _is_single_feature_outlier(
    draft_val: float,
    draft_exp: float,
    peer_vals: list[float],
    peer_exps: list[float],
    spec: FeatureSpec,
    alpha: float = 0.015,
) -> tuple[bool, dict[str, Any]]:
    """Evaluate Astra 6.3's small-K order-statistic excess guard + Opus 5.5's Gamma-Poisson exposure test."""
    if len(peer_vals) < 3:
        return False, {"reason": "insufficient_peers"}

    med = float(statistics.median(peer_vals))
    p_min = float(min(peer_vals))
    p_max = float(max(peer_vals))
    n_zero = sum(1 for v in peer_vals if v == 0)

    if spec.kind == "binary":
        # Binary feature flags only when 100% of observed peers (>=4) have 0 and draft has 1
        flagged = len(peer_vals) >= 4 and p_max == 0.0 and draft_val >= 1.0
        return flagged, {
            "peer_median": med,
            "peer_max": p_max,
            "n_zero": n_zero,
            "k": len(peer_vals),
            "regime": "unseen_in_cohort" if flagged else "within_cohort",
        }

    if spec.kind == "continuous":
        spread = p_max - p_min
        fence = max(spec.min_delta, 0.5 * spread, 0.25 * abs(med))
        if spec.direction == "upper":
            flagged = draft_val > p_max + fence
        else:
            flagged = draft_val < p_min - fence
        return flagged, {
            "peer_min": round(p_min, 4),
            "peer_median": round(med, 4),
            "peer_max": round(p_max, 4),
            "fence": round(fence, 4),
            "k": len(peer_vals),
            "regime": "outside_continuous_fence" if flagged else "within_cohort",
        }

    # Repeatable count feature:
    # 1) Order-statistic excess guard: d > M and (d - M) >= max(delta_f, M - m)
    req_excess = max(spec.min_delta, p_max - med)
    raw_excess = draft_val - p_max
    passes_order_fence = draft_val > p_max and raw_excess >= req_excess

    # 2) Exposure-adjusted Gamma-Poisson tail check (handles overdispersion tempering)
    mean_v = sum(peer_vals) / len(peer_vals)
    var_v = sum((x - mean_v) ** 2 for x in peer_vals) / max(1, len(peer_vals) - 1) if len(peer_vals) > 1 else 0.0
    phi = max(1.0, var_v / mean_v) if mean_v > 0.25 else 1.0
    p_tail = _negbin_upper_tail_prob(
        int(round(draft_val)),
        sum(peer_vals) / phi,
        sum(peer_exps) / phi,
        draft_exp,
    )
    flagged = passes_order_fence and (p_tail < alpha or (p_max == 0 and raw_excess >= max(2.0, spec.min_delta)))
    regime = "unseen_in_cohort" if (flagged and p_max == 0) else ("above_observed_range" if flagged else "within_cohort")
    return flagged, {
        "peer_median": round(med, 2),
        "peer_max": round(p_max, 2),
        "n_zero": n_zero,
        "k": len(peer_vals),
        "raw_excess": round(raw_excess, 2),
        "required_excess": round(req_excess, 2),
        "p_tail": round(p_tail, 6),
        "regime": regime,
    }


def build_peer_tex_fingerprint(
    peer_sources: list[Path],
    venue: str = "UNKNOWN",
    year_window: tuple[int, int] | None = None,
) -> dict[str, Any]:
    """Extract the 23-feature section-scoped fingerprint across K peer `.tex` sources + run LOO self-calibration."""
    peer_records: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    seen_sha256: set[str] = set()

    for idx, src in enumerate(peer_sources):
        doc_id = src.stem if src.is_file() else src.name
        rec = extract_features_from_path_or_bytes(src, doc_id=doc_id or f"peer_{idx + 1}")
        if rec.get("status") != "ok":
            skipped.append({"source": str(src.name), "reason": str(rec.get("reason") or rec.get("status"))})
            continue
        if int(rec["exposures"].get("main_words", 0)) < 350:
            skipped.append({"source": str(src.name), "reason": "Too few main-body words (<350); likely stub or wrapper"})
            continue
        f_sha = str(rec.get("flattened_sha256") or "")
        if f_sha and f_sha in seen_sha256:
            skipped.append({"source": str(src.name), "reason": "Duplicate manuscript content (identical flattened SHA-256)"})
            continue
        if f_sha:
            seen_sha256.add(f_sha)
        peer_records.append(rec)

    k_eff = len(peer_records)
    paper_types = [str(r["paper_type"]) for r in peer_records]
    dominant_type = max(set(paper_types), key=paper_types.count) if paper_types else "unknown"

    feature_summaries: dict[str, Any] = {}
    for spec in FEATURE_REGISTRY:
        fid = spec.feature_id
        vals: list[float] = []
        exps: list[float] = []
        peer_ids: list[str] = []
        for r in peer_records:
            if spec.role == "abstract" and not r["exposures"].get("abstract_present"):
                continue
            if spec.role == "intro" and not r["exposures"].get("intro_present"):
                continue
            vals.append(float(r["features"][fid]))
            exps.append(_feature_exposure(r, spec))
            peer_ids.append(str(r["doc_id"]))

        if not vals:
            feature_summaries[fid] = {"feature_id": fid, "role": spec.role, "k_observed": 0, "norm": "unavailable"}
            continue

        n_zero = sum(1 for v in vals if v == 0)
        med = float(statistics.median(vals))
        p_min = float(min(vals))
        p_max = float(max(vals))

        # Leave-One-Out (LOO) self-calibration across real peers (requires >=4 distinct peers)!
        loo_flags = 0
        loo_tested = len(vals) >= 4
        if loo_tested:
            for i in range(len(vals)):
                others_v = vals[:i] + vals[i + 1 :]
                others_w = exps[:i] + exps[i + 1 :]
                fl, _ = _is_single_feature_outlier(vals[i], exps[i], others_v, others_w, spec)
                if fl:
                    loo_flags += 1

        if not loo_tested:
            norm = "descriptive_uncalibrated"
        elif loo_flags > 1:
            norm = "author_choice"
        elif n_zero >= math.ceil(0.8 * len(vals)) and p_max <= 1.0:
            norm = "absent_or_rare"
        else:
            norm = "bounded_range"

        spread = p_max - p_min
        env_margin = max(spec.min_delta, 0.5 * spread)
        env_floor = 0.0 if spec.kind in {"count", "binary"} else round(max(0.0, p_min - env_margin), 4)
        env_ceiling = round(p_max + env_margin, 4)

        feature_summaries[fid] = {
            "feature_id": fid,
            "role": spec.role,
            "unit": spec.unit,
            "kind": spec.kind,
            "direction": spec.direction,
            "description": spec.description,
            "peer_ids": peer_ids,
            "values": vals,
            "exposures": [round(w, 3) for w in exps],
            "k_observed": len(vals),
            "n_zero": n_zero,
            "min": round(p_min, 4),
            "median": round(med, 4),
            "max": round(p_max, 4),
            "envelope": {"floor": env_floor, "ceiling": env_ceiling},
            "loo_tested": loo_tested,
            "loo_false_alarms": loo_flags,
            "loo_calibrated": loo_tested and (loo_flags <= 1),
            "norm": norm,
        }

    scaff_vals = [int(r["total_scaffolding_mass"]) for r in peer_records]
    return {
        "schema_version": SCHEMA_VERSION,
        "venue": venue,
        "year_window": list(year_window) if year_window else None,
        "dominant_paper_type": dominant_type,
        "k_effective": k_eff,
        "skipped_sources": skipped,
        "peers": [
            {
                "doc_id": r["doc_id"],
                "main_tex": r.get("main_tex", ""),
                "flattened_sha256": r.get("flattened_sha256", ""),
                "paper_type": r["paper_type"],
                "exposures": r["exposures"],
                "total_scaffolding_mass": r["total_scaffolding_mass"],
            }
            for r in peer_records
        ],
        "scaffolding_mass_summary": {
            "values": scaff_vals,
            "median": float(statistics.median(scaff_vals)) if scaff_vals else 0.0,
            "max": int(max(scaff_vals)) if scaff_vals else 0,
        },
        "features": feature_summaries,
    }


def _qualitative_directive_for_group(
    group_key: str,
    triggered: list[dict[str, Any]],
    venue: str,
) -> dict[str, str]:
    """Build a 4-part Anti-Goodhart qualitative directive (zero raw threshold numbers leaked to Writer!)."""
    first = triggered[0]
    k = first["stats"].get("k", 5)
    n_zero = first["stats"].get("n_zero", 0)
    p_max = first["stats"].get("peer_max", 0)

    if group_key == "abstract_math":
        peer_phrase = (
            f"none of the {k} matched {venue} papers place symbolic formulas or asymptotic notation in the Abstract"
            if n_zero == k
            else f"matched {venue} papers avoid undefined symbolic notation and formulas in the Abstract"
        )
        return {
            "group": "abstract_math",
            "section": "Abstract",
            "severity": "HIGH",
            "directive_en": (
                f"Abstract plain-text readability & cold-reader clarity: On OpenReview and arXiv listings, raw LaTeX math "
                f"renders poorly and undefined symbols stall cold readers. In this micro-topic cohort, {peer_phrase}; "
                f"they state scaling relationships and guarantees in plain English prose paired with concrete numbers "
                f"(e.g. 'stretches the horizon linearly with pool size at a logarithmic token cost'). "
                f"Keep every quantitative claim and condition intact, translate rates into lucid prose in the Abstract, "
                f"and place the symbolic formula next to its formal definitions in the main text."
            ),
            "directive_zh": (
                f"【摘要去未定义公式符号】在匹配到的 {k} 篇同方向 {venue} 真实 `.tex` 标杆中，"
                f"{'全部不在摘要里写复杂数学符号或大 O 记号' if n_zero == k else '极少在摘要堆砌未定义符号'}；"
                f"请保留所有定量结论与前提条件，把速率和比例关系改用直白自然的英文叙述+具体数字表达，符号公式放到正文定义旁。"
            ),
        }

    if group_key == "intro_fragmentation":
        peer_phrase = (
            f"{n_zero} of the {k} matched {venue} papers use zero run-in subheadings in the Introduction"
            if n_zero >= max(2, k // 2)
            else f"matched {venue} papers develop the Introduction through cohesive multi-paragraph prose rather than rapid-fire subheadings"
        )
        return {
            "group": "intro_fragmentation",
            "section": "Introduction",
            "severity": "HIGH",
            "directive_en": (
                f"Introduction narrative flow (overriding generic skimmability subheadings): The Introduction currently reads "
                f"like a stack of fragmented slide cards (`\\paragraph` or bold `Why...` labels). Empirically, {peer_phrase}. "
                f"Develop the opening problem, limitation of prior tools, and core mechanism as 4–5 continuous, naturally "
                f"linked paragraphs driven by strong topic sentences—without opening line-1 labels or converting headings "
                f"into bold pseudo-headings—leaving at most a single clean `Contributions` block at the end of the Introduction."
            ),
            "directive_zh": (
                f"【引言恢复连贯段落呼吸感（同行实测覆盖通用小标题规则）】在 {k} 篇同方向 {venue} 真标杆中，{n_zero} 篇引言正文是 0 个 `\\paragraph` 小标题；"
                f"请把引言前段合并为 4–5 个靠逻辑自然推进的连贯段落（不要第一行顶粗体标题、不要连续 `Why...` 豆腐块，也不要偷换成段首 `\\textbf` 假标题），仅在末尾保留 `Contributions`。"
            ),
        }

    if group_key == "intro_questions":
        peer_phrase = (
            f"{n_zero} of the {k} matched {venue} papers use zero question marks in the Introduction (and none exceed {int(p_max)})"
        )
        return {
            "group": "intro_questions",
            "section": "Introduction",
            "severity": "HIGH",
            "directive_en": (
                f"Introduction rhetorical-question restraint: Posing multiple rapid-fire questions or `(Q1)/(Q2)` prompts "
                f"makes an academic paper sound like a spoken pitch deck. Across the cohort, {peer_phrase}. "
                f"Fold enumerated questions directly into calm, authoritative declarative statements (keeping at most one "
                f"central motivating question only if later sections explicitly organize around answering it)."
            ),
            "directive_zh": (
                f"【引言收敛设问与 (Q1)/(Q2) 演讲腔】同方向 {k} 篇 {venue} 标杆中有 {n_zero} 篇引言为 0 个问号（最多不超过 {int(p_max)} 个）；"
                f"请把连续反问和 `(Q1)/(Q2)` 改成沉稳的学术陈述句，最多只留 1 个核心问题（或全用陈述句）。"
            ),
        }

    if group_key == "body_visual_scaffolding":
        return {
            "group": "body_visual_scaffolding",
            "section": "Main Body",
            "severity": "MEDIUM",
            "directive_en": (
                f"Restrain blog-style visual scaffolding in body prose: Compared against the {k} matched {venue} `.tex` "
                f"sources, the draft over-uses mid-sentence `\\textbf{{...}}` highlights, `Takeaway:` callouts, `tcolorbox` "
                f"frames, or narrative bullet lists. Let topic sentences and `Remark` / `Theorem` environments carry emphasis "
                f"cleanly without bolding phrases inside ordinary sentences."
            ),
            "directive_zh": (
                f"【正文克制博客式加粗与总结框】相比 {k} 篇 {venue} 真标杆 `.tex` 源码，当前稿件在普通句子中间频繁 `\\textbf` 加粗短语、"
                f"堆砌 `Takeaway` 小框或把正文拆成项目符号列表；请恢复克制的学术段落排版，仅在定义新术语时用 `\\emph`。"
            ),
        }

    return {
        "group": group_key,
        "section": first["role"],
        "severity": "MEDIUM",
        "directive_en": (
            f"Align `{first['role']}` structural convention with matched {venue} `.tex` peers: `{first['description']}` "
            f"sits well outside the observed peer cohort envelope. Simplify formatting toward natural peer prose while "
            f"preserving all mathematical claims, citations, and numerical results."
        ),
        "directive_zh": (
            f"【`{first['role']}` 结构向同方向 {venue} 真标杆对齐】`{first['description']}` 显著偏离同行 `.tex` 实测区间，"
            f"请在完全保留数学结论、数字与引用的前提下收敛模板痕迹。"
        ),
    }


def compare_candidate_to_peer_fingerprint(
    candidate_source: Path | bytes | str,
    peer_fingerprint: dict[str, Any],
    before_source: Path | bytes | str | None = None,
) -> dict[str, Any]:
    """Compare a candidate `.tex` draft against a `peer_tex_fingerprint.json` baseline + check anti-displacement."""
    if isinstance(candidate_source, str):
        cand_rec = extract_tex_structural_features(candidate_source, doc_id="candidate")
        cand_rec["status"] = "ok"
    else:
        cand_rec = extract_features_from_path_or_bytes(candidate_source, doc_id="candidate")

    if cand_rec.get("status") != "ok":
        return {"status": cand_rec.get("status", "error"), "outliers": [], "directives": []}

    venue = str(peer_fingerprint.get("venue") or "target venue")
    feat_map = peer_fingerprint.get("features") or {}
    outliers: list[dict[str, Any]] = []
    profile_overrides: list[dict[str, str]] = []

    for spec in FEATURE_REGISTRY:
        fid = spec.feature_id
        p_info = feat_map.get(fid)
        if not p_info or int(p_info.get("k_observed", 0)) < 3:
            continue
        # Respect LOO self-calibration: never flag bimodal author-choice habits!
        if p_info.get("norm") == "author_choice" or not p_info.get("loo_calibrated", True):
            continue

        d_val = float(cand_rec["features"][fid])
        d_exp = _feature_exposure(cand_rec, spec)
        p_vals = [float(x) for x in p_info.get("values") or []]
        p_exps = [float(w) for w in (p_info.get("exposures") or [1.0] * len(p_vals))]

        flagged, stats_dict = _is_single_feature_outlier(d_val, d_exp, p_vals, p_exps, spec)
        if flagged:
            outliers.append(
                {
                    "feature_id": fid,
                    "role": spec.role,
                    "description": spec.description,
                    "draft_value": d_val,
                    "peer_values": p_vals,
                    "stats": stats_dict,
                }
            )
            if fid in {"f05_intro_paragraph_headings", "f06_intro_pseudo_bold_headings"}:
                profile_overrides.append(
                    {
                        "scope": "intro",
                        "overridden_static_rule": "ml-conference.allow_paragraph_headings",
                        "reason": (
                            f"Empirical peer .tex override in Introduction ({stats_dict.get('n_zero')}/{stats_dict.get('k')} "
                            f"matched {venue} peers use 0 headings, max={stats_dict.get('peer_max')}; draft={int(d_val)})."
                        ),
                    }
                )

    # Deduplicate overlapping features into up to 4 clear reader-centered editorial directives
    group_buckets: dict[str, list[dict[str, Any]]] = {}
    for out in outliers:
        fid = out["feature_id"]
        if fid in {"f01_abs_inline_math", "f02_abs_complex_math", "f03_abs_display_math"}:
            g = "abstract_math"
        elif fid in {"f05_intro_paragraph_headings", "f06_intro_pseudo_bold_headings", "f07_intro_line1_heading", "f08_intro_anaphoric_heading_run"}:
            g = "intro_fragmentation"
        elif fid in {"f09_intro_question_marks", "f10_intro_explicit_q_labels"}:
            g = "intro_questions"
        elif fid in {"f11_intro_lists_excl_contrib", "f13_body_mid_sentence_bold", "f14_body_takeaway_labels", "f15_body_callout_boxes", "f16_body_narrative_lists_excl_contrib"}:
            g = "body_visual_scaffolding"
        else:
            g = fid
        group_buckets.setdefault(g, []).append(out)

    salience_order = ["abstract_math", "intro_fragmentation", "intro_questions", "body_visual_scaffolding"]
    ordered_groups = [g for g in salience_order if g in group_buckets] + [
        g for g in group_buckets if g not in salience_order
    ]
    directives = [_qualitative_directive_for_group(g, group_buckets[g], venue) for g in ordered_groups[:5]]

    # Optional Anti-Displacement check against a pre-revision draft
    displacement_alert: dict[str, Any] | None = None
    if before_source is not None:
        if isinstance(before_source, str):
            bef_rec = extract_tex_structural_features(before_source, doc_id="before")
            bef_rec["status"] = "ok"
        else:
            bef_rec = extract_features_from_path_or_bytes(before_source, doc_id="before")
        if bef_rec.get("status") == "ok":
            b_mass = int(bef_rec["total_scaffolding_mass"])
            a_mass = int(cand_rec["total_scaffolding_mass"])
            peer_max_mass = int((peer_fingerprint.get("scaffolding_mass_summary") or {}).get("max", 0))
            b_para = int(bef_rec["features"]["f05_intro_paragraph_headings"])
            a_para = int(cand_rec["features"]["f05_intro_paragraph_headings"])
            b_pseudo = int(bef_rec["features"]["f06_intro_pseudo_bold_headings"])
            a_pseudo = int(cand_rec["features"]["f06_intro_pseudo_bold_headings"])
            displaced = (a_para < b_para and a_pseudo > b_pseudo) or (
                peer_max_mass > 0 and b_mass > peer_max_mass + 3 and a_mass >= b_mass
            )
            displacement_alert = {
                "before_scaffolding_mass": b_mass,
                "after_scaffolding_mass": a_mass,
                "peer_max_scaffolding_mass": peer_max_mass,
                "displacement_detected": displaced,
            }

    return {
        "status": "ok",
        "venue": venue,
        "k_effective": peer_fingerprint.get("k_effective", 0),
        "candidate_paper_type": cand_rec["paper_type"],
        "candidate_scaffolding_mass": cand_rec["total_scaffolding_mass"],
        "candidate_features": cand_rec["features"],
        "outlier_count": len(outliers),
        "outliers": outliers,
        "profile_overrides": profile_overrides,
        "directives": directives,
        "displacement_check": displacement_alert,
    }
