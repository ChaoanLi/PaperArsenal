"""Prose, structural, mathematical-grammar, float-craft, and proof diagnostics on LexedDocument."""
from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass

from .craft_layers import analyze_layered_craft
from .lexer import CITE_TOK, CODE_TOK, DISPLAY_TOK, FOOT_TOK, INLINE_TOK, XREF_TOK, HeadingSpan, LexedDocument
from .profiles import load_standard_terms
from .tex_fingerprint import compare_candidate_to_peer_fingerprint, extract_tex_structural_features

ABBREV_RE = re.compile(
    r"(?:"
    r"\bi\.i\.d\.|\ba\.s\.|\bw\.r\.t\.|\bw\.l\.o\.g\.|\bw\.p\.|\bs\.t\.|\be\.g\.|\bi\.e\.|"
    r"\b(?:cf|resp|vs|et\s+al|Fig|Figs|Eq|Eqs|Sec|Secs|Sect|Sects|Thm|Thms|Lem|Lems|"
    r"Prop|Props|Cor|Def|Defs|Assump|Alg|Algs|Tab|Tabs|App|Ref|Refs|Ch|No|Vol|pp|Dr|Prof|Mr|Mrs|Ms|approx)\."
    r")"
)

WORD_RE = re.compile(r"\b(?:[A-Za-z]{2,}|[aAI])\b")

STOCK_CLICHES = [
    ("AW201", "WARNING", "AI buzzword", re.compile(r"\bdelve[sd]?\b|\bdelving\b", re.I)),
    ("AW201", "WARNING", "AI buzzword", re.compile(r"\bunderscore[sd]?\b|\bunderscoring\b", re.I)),
    ("AW201", "WARNING", "AI buzzword", re.compile(r"\btapestr(?:y|ies)\b", re.I)),
    ("AW201", "WARNING", "AI buzzword", re.compile(r"\btestament\b", re.I)),
    ("AW201", "WARNING", "AI buzzword", re.compile(r"\bholistic(?:ally)?\b", re.I)),
    (
        "AW201",
        "WARNING",
        "AI buzzword",
        re.compile(r"\bsynerg(?:y|istic|istically)\b(?!\s+(?:interaction|effect)s?\b)", re.I),
    ),
    ("AW201", "WARNING", "AI buzzword", re.compile(r"\bparadigm\s+shifts?\b", re.I)),
    ("AW201", "WARNING", "AI buzzword", re.compile(r"\bsheds?\s+light\s+on\b", re.I)),
    ("AW201", "WARNING", "AI buzzword", re.compile(r"\bpaves?\s+the\s+way\b", re.I)),
    ("AW201", "WARNING", "AI buzzword", re.compile(r"\bcornerstones?\b", re.I)),
    ("AW201", "WARNING", "Promotional verb (prefer 'has')", re.compile(r"\bboasts?\b|\bboasting\b", re.I)),
    ("AW201", "WARNING", "Promotional verb", re.compile(r"\bunleash(?:es|ed|ing)?\b", re.I)),
    (
        "AW201",
        "WARNING",
        "Promotional verb",
        re.compile(r"\bunlock(?:s|ed|ing)?\b(?!\s+(?:the\s+)?(?:mutex|mutexes|lock|locks|thread|threads|semaphore|semaphores)\b)", re.I),
    ),
    ("AW201", "WARNING", "Promotional verb (prefer 'uses' or 'applies')", re.compile(r"\bharness(?:es|ed|ing)?\b", re.I)),
    ("AW201", "WARNING", "Promotional verb", re.compile(r"\bspearhead(?:s|ed|ing)?\b", re.I)),
    ("AW201", "WARNING", "Copula avoidance (prefer 'is a')", re.compile(r"\bstands?\s+as\s+an?\b", re.I)),
    (
        "AW201",
        "WARNING",
        "Inflated copula phrase (prefer 'shows' or 'is')",
        re.compile(r"\bserves?\s+as\s+an?\s+(?:testament|cornerstone|linchpin|pillar|catalyst|beacon|panacea)\b", re.I),
    ),
    ("AW201", "REVIEW", "AI transition", re.compile(r"\b(?:notably|crucially|intriguingly|remarkably)\b", re.I)),
    (
        "AW201",
        "WARNING",
        "Inflated 'pivotal' (non-statistical)",
        re.compile(
            r"(?<!asymptotically\s)(?<!exact\s)\bpivotal\b"
            r"(?!\s+(?:quantit(?:y|ies)|statistics?|bootstraps?|inference|distributions?|methods?|tests?|variables?|pivots?)\b)",
            re.I,
        ),
    ),
    (
        "AW202",
        "WARNING",
        "Contrastive cliché",
        re.compile(r"\bnot\s+only\b[^.?!]{1,120}\bbut\s+(?:it\s+|they\s+|also\s+)?also\b", re.I),
    ),
    (
        "AW202",
        "WARNING",
        "Contrastive cliché",
        re.compile(r"\bnot\s+merely\b[^.?!]{1,120}\b(?:but|it\s+is)\b", re.I),
    ),
    (
        "AW202",
        "REVIEW",
        "Formulaic opener",
        re.compile(
            r"\bin\s+recent\s+years,\s+[^.?!]{3,80}\bhas\s+attracted\s+(?:increasing|considerable|significant|growing|widespread)\s+attention\b"
            r"|\bwith\s+the\s+rapid\s+development\s+of\b",
            re.I,
        ),
    ),
]

THROAT_CLEARING = [
    ("AW204", "WARNING", "Throat-clearing", re.compile(r"\bit\s+is\s+worth\s+(?:noting|mentioning|emphasizing|pointing\s+out)\b", re.I)),
    ("AW204", "WARNING", "Throat-clearing", re.compile(r"\bit\s+is\s+important\s+to\s+(?:note|emphasize|mention|stress|acknowledge)\b", re.I)),
    ("AW204", "WARNING", "Throat-clearing", re.compile(r"\bit\s+should\s+be\s+(?:noted|emphasized|mentioned|acknowledged)\b", re.I)),
    ("AW204", "WARNING", "Throat-clearing", re.compile(r"\bone\s+(?:must|should)\s+(?:bear\s+in\s+mind|acknowledge)\b", re.I)),
    ("AW204", "REVIEW", "Vague hedge", re.compile(r"\bto\s+some\s+extent\b", re.I)),
]

MILD_COND_RE = re.compile(r"\bunder\s+mild\s+(?:regularity\s+)?(?:conditions|assumptions)\b", re.I)
EXPLICIT_ASSUMP_ANCHOR_RE = re.compile(
    rf"(?:\b(?:Assumptions?|Conditions?)\s+(?:\d+[A-Za-z]?|[A-Z]\d*)\b|\b(?:Assumptions?|Conditions?)\s*{XREF_TOK}|{CITE_TOK})",
    re.I,
)

SHALLOW_PARTICIPIAL_RE = re.compile(
    r",\s*(?:highlighting|underscoring|showcasing|demonstrating\s+the\s+effectiveness\s+of|ensuring\s+robustness)\b",
    re.I,
)

REVISION_NARRATIVE_RE = re.compile(
    r"\bin\s+this\s+revision\b|\bin\s+the\s+revised\s+manuscript\b|\bwe\s+have\s+added\s+a\s+new\s+experiment\b|\bunlike\s+the\s+previous\s+version\b",
    re.I,
)

META_NARRATION_RE = re.compile(
    r"\bin\s+this\s+(?:section|subsection),\s+we\s+(?:will\s+)?(?:discuss|present|introduce|describe|analyze|examine)\b"
    r"|\bthe\s+(?:(?:following|below)\s+(?:table|figure|paragraph)|(?:table|figure)\s+below)\s+(?:presents|describes|shows|compares|summarizes)\b",
    re.I,
)

CONTRACTION_RE = re.compile(
    r"\b(?:isn['’]t|aren['’]t|wasn['’]t|weren['’]t|don['’]t|doesn['’]t|didn['’]t|"
    r"can['’]t|couldn['’]t|won['’]t|wouldn['’]t|shouldn['’]t|haven['’]t|hasn['’]t|hadn['’]t|"
    r"it['’]s|that['’]s|there['’]s|here['’]s|let['’]s|he['’]s|she['’]s|who['’]s|what['’]s|"
    r"we['’]re|they['’]re|you['’]re|we['’]ve|they['’]ve|you['’]ve|I['’]m|"
    r"we['’]ll|they['’]ll|you['’]ll|he['’]ll|she['’]ll|it['’]ll|that['’]ll|I['’]ll|"
    r"we['’]d|they['’]d|you['’]d|he['’]d|she['’]d|it['’]d|I['’]d)\b",
    re.I,
)

UNBACKED_COMMON_BELIEF_RE = re.compile(
    r"\b(?:commonly|widely|generally|universally)\s+(?:assumed|believed|accepted|recognized)\b",
    re.I,
)

HOLLOW_VERB_WRAPPERS = [
    ("AW211", "REVIEW", "Verbose light-verb wrapper (prefer 'use')", re.compile(r"\b(?:make|makes|made|making)\s+use\s+of\b", re.I)),
    (
        "AW211",
        "REVIEW",
        "Verbose nominalized wrapper (prefer direct verb, e.g. 'analyze'/'investigate')",
        re.compile(
            r"\b(?:conduct(?:s|ed|ing)?|perform(?:s|ed|ing)?|carr(?:y|ies|ied|ying)\s+out)\s+an?\s+"
            r"(?:investigation|analysis|examination|assessment|evaluation)\s+(?:of|into)\b",
            re.I,
        ),
    ),
    (
        "AW211",
        "REVIEW",
        "Wordy causal wrapper (prefer 'because')",
        re.compile(r"\b(?:due\s+to|in\s+light\s+of)\s+the\s+fact\s+that\b", re.I),
    ),
]

PARA_CLOSING_RECAP_RE = re.compile(
    r"^\s*(?:Overall|Taken\s+together|Collectively|All\s+in\s+all|In\s+summary|To\s+summarize)\s*,\s*"
    r"(?:these|our|the\s+above)\s+(?:results|findings|experiments|observations|analyses)\s+"
    r"(?:confirm|demonstrate|show|indicate|highlight|underscore|validate|verify|illustrate|establish)\b",
    re.I,
)

BUZZWORD_HEAD_NOUNS = {
    "paradigm", "framework", "architecture", "mechanism", "pipeline",
    "engine", "synergy", "landscape", "ecosystem", "tapestry", "nexus",
}

ALLOWED_PROPER_STARTS = {
    "Theorem", "Theorems", "Lemma", "Lemmas", "Proposition", "Propositions",
    "Corollary", "Corollaries", "Assumption", "Assumptions", "Condition", "Conditions",
    "Definition", "Definitions", "Remark", "Remarks", "Example", "Examples",
    "Section", "Sections", "Appendix", "Appendices", "Supplement", "Supplementary",
    "Figure", "Figures", "Table", "Tables", "Algorithm", "Algorithms",
    "Gaussian", "Sobolev", "Hilbert", "Banach", "Matérn", "Matern", "Bernstein",
    "Hoeffding", "Cauchy", "Schwarz", "Markov", "Monte", "Carlo", "Bayesian",
    "Frequentist", "Euclidean", "Fourier", "Laplace", "Poisson", "Bernoulli",
    "Kolmogorov", "Smirnov", "Arnold", "Cramér", "Cramer", "Rao", "Benjamini",
    "Hochberg", "Kennedy", "Hagan", "Student", "Newton", "Gram", "Mills",
}

PROOF_OUTLINE_RE = re.compile(
    r"(?:\\(?:emph|textit)\s*\{[^}]{3,55}\}\s*[.:]|"
    r"\b(?:in\s+(?:two|three|four|five|\d+)\s+(?:steps|stages|parts)|"
    r"divide\s+the\s+proof|split\s+the\s+proof|we\s+decompose|we\s+split|"
    r"proceed\s+in\s+(?:two|three|four|\d+)\s+(?:steps|stages)|"
    r"proceed\s+by\s+(?:induction|contradiction)|"
    r"first\s+(?:prove|show|establish|bound|isolate)|"
    r"it\s+suffices\s+to\s+(?:show|prove|establish|verify)|"
    r"step\s+1\b|stage\s+1\b|case\s+1\b))",
    re.I,
)


@dataclass(frozen=True)
class Finding:
    rule_id: str
    severity: str  # ERROR, WARNING, REVIEW, INFO
    tag: str       # OWN or PROT
    path: str
    line: int
    column: int
    match: str
    message: str

    def to_dict(self) -> dict:
        return asdict(self)


def _neutralize_abbrevs(text: str) -> str:
    """Same-length replacement of '.' inside abbreviations, ellipses, and decimal numbers."""
    t = re.sub(r"\.\.\.", "\u00b7\u00b7\u00b7", text)
    t = re.sub(r"(?<=\d)\.(?=\d)", "\u00b7", t)
    return ABBREV_RE.sub(lambda m: m.group(0).replace(".", "\u00b7"), t)


def _split_paragraphs_with_offsets(doc: LexedDocument, text: str) -> list[tuple[int, str]]:
    """Split text into paragraphs respecting raw whitespace-only blank lines and heading boundaries."""
    cuts = [0, len(text)]
    for m_blank in re.finditer(r"\n[ \t]*\n", doc.raw):
        cuts.append(m_blank.start())
        cuts.append(m_blank.end())
    for h in doc.headings:
        cuts.append(h.start)
        cuts.append(h.end)
    ordered = sorted(set(c for c in cuts if 0 <= c <= len(text)))
    paras: list[tuple[int, str]] = []
    for a, b in zip(ordered, ordered[1:]):
        if b > a:
            seg = text[a:b]
            if WORD_RE.search(seg) or INLINE_TOK in seg:
                paras.append((a, seg))
    return paras


def _enclosing_sentence_window(neut_text: str, start: int, end: int) -> str:
    sent_l = max(
        neut_text.rfind(".", 0, start),
        neut_text.rfind("!", 0, start),
        neut_text.rfind("?", 0, start),
        neut_text.rfind("\n\n", 0, start),
    )
    sent_l = 0 if sent_l < 0 else sent_l + 1
    next_stops = [
        p
        for p in (
            neut_text.find(".", end),
            neut_text.find("!", end),
            neut_text.find("?", end),
            neut_text.find("\n\n", end),
        )
        if p >= 0
    ]
    sent_r = min(next_stops) if next_stops else len(neut_text)
    return neut_text[sent_l:sent_r]


def analyze_documents(
    docs: list[LexedDocument],
    profile_name: str,
    profile: dict,
    unresolved_inputs: list[str] | None = None,
    peer_fingerprint: dict | None = None,
) -> dict:
    std_terms = load_standard_terms()
    findings: list[Finding] = []

    total_words = 0
    all_sent_lens: list[int] = []
    total_semis = 0
    total_emdashes = 0
    total_moreover = 0
    sec_counts = {1: 0, 2: 0, 3: 0, 4: 0}
    total_bold_items = 0

    all_labels: dict[str, int] = {}
    label_first_loc: dict[str, tuple[LexedDocument, int]] = {}
    all_refs: set[str] = set()
    ref_first_loc: dict[str, tuple[LexedDocument, int]] = {}
    all_aux_labels: set[str] = set()
    all_cites_total = 0
    all_cites_unique: set[str] = set()

    def add_finding(doc: LexedDocument, offset: int, rule_id: str, severity: str, match: str, message: str) -> None:
        line, col = doc.offset_to_line_col(offset)
        if doc.is_line_ignored(line, rule_id):
            return
        tag = "PROT" if doc.is_protected(offset) else "OWN"
        findings.append(Finding(rule_id, severity, tag, doc.path, line, col, match, message))

    allow_rasters = bool(profile.get("allow_raster_figures", False))
    min_cap_words = int(profile.get("min_caption_words", 6))
    min_float_sec_words = int(profile.get("min_float_section_words", 8))
    contraction_sev = str(profile.get("contraction_severity", "REVIEW"))

    for doc in docs:
        all_cites_total += sum(doc.cite_counts.values())
        all_cites_unique.update(doc.cite_counts.keys())
        all_aux_labels.update(doc.external_aux_labels)

        for lbl, cnt in doc.label_counts.items():
            all_labels[lbl] = all_labels.get(lbl, 0) + cnt
            if lbl not in label_first_loc:
                m_lbl = re.search(rf"\\label\s*\{{\s*{re.escape(lbl)}\s*\}}", doc.raw)
                label_first_loc[lbl] = (doc, m_lbl.start() if m_lbl else 0)

        for r_key in doc.ref_counts:
            all_refs.add(r_key)
            if r_key not in ref_first_loc:
                ref_first_loc[r_key] = (doc, doc.ref_offsets.get(r_key, 0))

        # Unclosed protection directive check (AW904)
        for u_off in doc.unclosed_protect_offsets:
            add_finding(
                doc,
                u_off,
                "AW904",
                "WARNING",
                "protect-begin",
                "Unclosed 'aw:protect-begin' directive; protected to end-of-file as fail-safe, add matching 'protect-end'.",
            )

        # Hidden prompt injection / white-text checks (AW901) routed through add_finding
        for h_off, h_sev, tok in doc.hidden_prompt_hits:
            msg = (
                "Suspicious prompt-injection instruction inside manuscript."
                if h_sev == "ERROR"
                else "White or near-zero-size text styling; verify this is benign layout styling rather than hidden text."
            )
            add_finding(doc, h_off, "AW901", h_sev, tok[:60], msg)

        # Math notation & quantifier findings routed through add_finding (consistent PROT & aw-ignore!)
        for m_off, kind, snippet in doc.stacked_math_hits:
            add_finding(doc, m_off, "AW403", "REVIEW", snippet, f"{kind} in formula; consider flatter notation if readable.")
        for q_off, snippet in doc.quantifier_hits:
            add_finding(doc, q_off, "AW402", "WARNING", snippet, "Logic symbol used as prose shorthand; prefer English words ('for all', 'there exists', 'implies').")
        for a_off, steps in doc.silent_align_hits:
            add_finding(doc, a_off, "AW502", "INFO", f"{steps} steps", f"Multi-line display chain ({steps} steps) has no inline \\text/\\intertext; verify prose justifies non-trivial steps.")

        # Citation spacing & parenthetical grammatical-subject findings (AW210)
        for off, snippet, msg in doc.cite_grammar_hits:
            add_finding(doc, off, "AW210", "WARNING", snippet, msg)

        # Figure & Table craft findings (AW601, AW602, AW603, AW605)
        for off, spec_p in doc.vertical_rule_tables:
            add_finding(doc, off, "AW601", "REVIEW", spec_p, "Table uses vertical lines ('|' or \\vline); remove vertical lines and use booktabs horizontal rules.")
        if not allow_rasters:
            for off, img_p in doc.raster_figure_hits:
                add_finding(doc, off, "AW602", "REVIEW", img_p, "Raster image (.png/.jpg) in figure; prefer vector .pdf for plots and diagrams (keep raster only for photos/heatmaps).")
        for off, cap_p, cap_w in doc.caption_records:
            if cap_w == 0:
                add_finding(doc, off, "AW603", "WARNING", "empty caption", "Empty figure/table caption; provide a self-contained caption stating setup and takeaway.")
            elif cap_w < min_cap_words:
                add_finding(doc, off, "AW603", "REVIEW", f"{cap_w} words: {cap_p}", f"Telegraphic figure/table caption (<{min_cap_words} words); make core captions self-contained.")

        # Float-only sections/subsections (AW605)
        if min_float_sec_words > 0 and doc.headings and doc.float_records:
            inp_lines = {ln for _, ln in doc.input_targets}
            for idx_h, h in enumerate(doc.headings):
                next_h = doc.headings[idx_h + 1] if idx_h + 1 < len(doc.headings) else None
                seg_end = next_h.start if next_h is not None else len(doc.masked_prose)
                enclosed_floats = [fl for fl in doc.float_records if h.end <= fl.start < seg_end]
                if not enclosed_floats:
                    continue
                end_line, _ = doc.offset_to_line_col(seg_end)
                if any(h.line <= ln <= end_line for ln in inp_lines):
                    continue
                seg_chars = list(doc.masked_prose[h.end:seg_end])
                for fl in enclosed_floats:
                    rel_s = max(0, fl.start - h.end)
                    rel_e = min(len(seg_chars), fl.end - h.end)
                    for k in range(rel_s, rel_e):
                        seg_chars[k] = " "
                non_float_words = WORD_RE.findall("".join(seg_chars))
                if len(non_float_words) < min_float_sec_words:
                    add_finding(doc, h.start, "AW605", "REVIEW", h.title[:60], "Section/subsection contains a figure or table with almost no explanatory body text.")

        # Headings & single-subsection check
        for h in doc.headings:
            sec_counts[h.level] = sec_counts.get(h.level, 0) + 1
            if h.level == 3 and not profile.get("allow_subsubsections", False):
                add_finding(doc, h.start, "AW301", "REVIEW", h.title[:60], f"Subsubsection heading under profile {profile_name!r}; prefer cohesive subsections.")
            if h.level == 4 and not profile.get("allow_paragraph_headings", False):
                add_finding(doc, h.start, "AW301", "REVIEW", h.title[:60], f"Run-in \\paragraph heading under profile {profile_name!r}; prefer topic sentences.")

        cur_sec: HeadingSpan | None = None
        sub_cnt = 0
        for h in doc.headings:
            if h.level == 1:
                if cur_sec is not None and sub_cnt == 1:
                    add_finding(doc, cur_sec.start, "AW302", "REVIEW", cur_sec.title[:60], "Section contains only a single subsection; either add sibling subsections or remove the lonely subheading.")
                cur_sec = h
                sub_cnt = 0
            elif h.level == 2:
                sub_cnt += 1
        if cur_sec is not None and sub_cnt == 1:
            add_finding(doc, cur_sec.start, "AW302", "REVIEW", cur_sec.title[:60], "Section contains only a single subsection; either add sibling subsections or remove the lonely subheading.")

        total_bold_items += len(doc.bold_list_items)
        if not profile.get("allow_bold_list_leads", False) and len(doc.bold_list_items) >= 3:
            add_finding(doc, doc.bold_list_items[0], "AW301", "REVIEW", "bold-led list", f"{len(doc.bold_list_items)} bold-lead list items; consider cohesive paragraphs unless listing formal contributions or axioms.")

        # Proof roadmap checks (AW501)
        min_pf_words = profile.get("proof_outline_review_words", 180)
        min_pf_disp = profile.get("proof_outline_review_displays", 4)
        for pf in doc.proofs:
            if (pf.word_count >= min_pf_words or pf.display_count >= min_pf_disp) and not PROOF_OUTLINE_RE.search(pf.opening_text):
                add_finding(
                    doc,
                    pf.start,
                    "AW501",
                    "REVIEW",
                    pf.opening_text[:70],
                    f"Substantial proof ({pf.word_count} prose words, {pf.display_count} displays) lacks an opening outline or stage decomposition.",
                )

        # Prose words, punctuation, and sentence/paragraph analysis
        mp = doc.masked_prose
        neut = _neutralize_abbrevs(mp)
        doc_words = WORD_RE.findall(mp)
        total_words += len(doc_words)

        # Exclude ONLY semicolons separating adjacent citations (e.g., (\cite{a}; \cite{b})), never '\cite{a}; however,'
        mp_no_cit_semi = re.sub(rf"{CITE_TOK}\s*;\s*(?={CITE_TOK})", f"{CITE_TOK}  ", mp)
        doc_semis = mp_no_cit_semi.count(";")
        total_semis += doc_semis

        for m_em in re.finditer(r"---|—|(?<=\w)[ \t]+(?:--|–)[ \t]+(?=\w)", mp):
            total_emdashes += 1
            add_finding(doc, m_em.start(), "AW103", "INFO", m_em.group(0).strip(), "Em-dash parenthetical; verify whether commas, parentheses, or a separate sentence is clearer.")

        # Paragraph-by-paragraph scans (respecting blank lines and heading boundaries!)
        for p_start, p_text in _split_paragraphs_with_offsets(doc, mp):
            p_no_cit = re.sub(rf"{CITE_TOK}\s*;\s*(?={CITE_TOK})", f"{CITE_TOK}  ", p_text)
            if p_no_cit.count(";") >= 2:
                semi_pos = p_no_cit.find(";")
                add_finding(doc, p_start + max(0, semi_pos), "AW102", "REVIEW", "; ... ;", "Paragraph uses multiple prose semicolons; consider splitting independent clauses with periods.")

            moreovers = list(re.finditer(r"\bmoreover\b", p_text, flags=re.I))
            total_moreover += len(moreovers)
            conn_cluster = list(re.finditer(r"\b(?:moreover|furthermore|additionally)\b", p_text, flags=re.I))
            if len(conn_cluster) >= 2:
                add_finding(
                    doc,
                    p_start + conn_cluster[1].start(),
                    "AW203",
                    "REVIEW",
                    conn_cluster[1].group(0),
                    f"Stacked additive connectors ({len(conn_cluster)} in one paragraph); let causal sentence order carry transitions.",
                )

            # Narrow paragraph-closing empty recap check (AW212): never fires inside proofs or when closing sentence has math/numbers/refs
            in_proof = any(pf.start <= p_start < pf.end for pf in doc.proofs)
            if not in_proof and not doc.is_in_abstract(p_start):
                p_neut = neut[p_start : p_start + len(p_text)]
                p_sents = list(re.finditer(r"[^.!?]+[.!?]", p_neut))
                if len(p_sents) >= 3:
                    last_m = p_sents[-1]
                    last_raw = p_text[last_m.start() : last_m.end()]
                    m_recap = PARA_CLOSING_RECAP_RE.search(last_raw)
                    if m_recap and not (
                        CITE_TOK in last_raw
                        or XREF_TOK in last_raw
                        or INLINE_TOK in last_raw
                        or DISPLAY_TOK in last_raw
                        or re.search(r"\d", last_raw)
                    ):
                        ws_lead = len(last_raw) - len(last_raw.lstrip())
                        add_finding(
                            doc,
                            p_start + last_m.start() + ws_lead,
                            "AW212",
                            "REVIEW",
                            " ".join(m_recap.group(0).split()),
                            "Paragraph-closing summary cliché restates results without new numbers, math, or references; consider ending directly on the evidence.",
                        )

        # Pattern scans across masked_prose
        for rule_id, sev, label, pat in STOCK_CLICHES:
            for m in pat.finditer(mp):
                add_finding(doc, m.start(), rule_id, sev, " ".join(m.group(0).split()), f"{label}: prefer plain, evidence-specific phrasing.")

        for rule_id, sev, label, pat in HOLLOW_VERB_WRAPPERS:
            for m in pat.finditer(mp):
                add_finding(doc, m.start(), rule_id, sev, " ".join(m.group(0).split()), f"{label}.")

        for rule_id, sev, label, pat in THROAT_CLEARING:
            for m in pat.finditer(mp):
                add_finding(doc, m.start(), rule_id, sev, " ".join(m.group(0).split()), f"{label}: state the claim directly.")

        for m_mc in MILD_COND_RE.finditer(mp):
            if doc.is_in_abstract(m_mc.start()):
                continue
            window = _enclosing_sentence_window(neut, m_mc.start(), m_mc.end())
            if not EXPLICIT_ASSUMP_ANCHOR_RE.search(window):
                add_finding(
                    doc,
                    m_mc.start(),
                    "AW204",
                    "WARNING",
                    m_mc.group(0),
                    "Unanchored 'under mild conditions' in body text; cite the specific numbered Assumption or Condition.",
                )

        for m_sp in SHALLOW_PARTICIPIAL_RE.finditer(mp):
            add_finding(doc, m_sp.start(), "AW205", "REVIEW", m_sp.group(0).strip(), "Trailing participial commentary; keep only if it states an independent, verifiable consequence.")

        for m_rn in REVISION_NARRATIVE_RE.finditer(mp):
            if profile_name != "proposal":
                add_finding(doc, m_rn.start(), "AW207", "WARNING", m_rn.group(0), "Revision narrative inside manuscript prose; move change explanations to the response letter.")

        for m_mn in META_NARRATION_RE.finditer(mp):
            add_finding(doc, m_mn.start(), "AW303", "REVIEW", " ".join(m_mn.group(0).split()), "Meta-document narration; lead directly with the mathematical object or empirical finding.")

        for m_ct in CONTRACTION_RE.finditer(mp):
            add_finding(doc, m_ct.start(), "AW208", contraction_sev, m_ct.group(0), "Contraction in academic prose; expand to full form (e.g., 'do not', 'is not', 'cannot').")

        for m_cb in UNBACKED_COMMON_BELIEF_RE.finditer(mp):
            window = _enclosing_sentence_window(neut, m_cb.start(), m_cb.end())
            if CITE_TOK not in window:
                add_finding(
                    doc,
                    m_cb.start(),
                    "AW209",
                    "REVIEW",
                    m_cb.group(0),
                    "Claim of what is 'commonly assumed / widely believed' without an in-sentence bibliographic citation; cite a source or rephrase directly.",
                )

        # Coined Title-Case noun clusters (AW206)
        for m_tc in re.finditer(r"\b([A-Z][a-z]{2,}(?:[-\s]+[A-Z][a-z]{2,}){2,})\b", neut):
            phrase = " ".join(m_tc.group(1).split())
            if phrase.lower() in std_terms:
                continue
            tokens = re.split(r"[-\s]+", phrase)
            if tokens[0] in ALLOWED_PROPER_STARTS:
                continue
            if any(
                k in phrase
                for k in ("University", "Department", "Institute", "Laboratory", "Foundation", "Society", "Journal", "Annals", "Academy", "Center", "School", "College")
            ):
                continue
            if tokens[-1].lower() in BUZZWORD_HEAD_NOUNS or any(t.lower() in BUZZWORD_HEAD_NOUNS for t in tokens):
                add_finding(
                    doc,
                    m_tc.start(),
                    "AW206",
                    "WARNING",
                    phrase,
                    "Suspected coined Title-Case buzzword label; prefer standard lowercase mathematical terms.",
                )

        # Sentence segmentation (isolating footnotes from host sentences so footnotes never bloat host sentence length!)
        max_slen = profile.get("long_sentence_words", 42)
        neut_host_chars = list(neut)
        fn_segments: list[tuple[int, str]] = []
        for fn_s, fn_e in doc.footnote_ranges:
            fn_segments.append((fn_s, neut[fn_s:fn_e]))
            for k in range(fn_s, min(fn_e, len(neut_host_chars))):
                if neut_host_chars[k] != "\n":
                    neut_host_chars[k] = " "
        neut_host = "".join(neut_host_chars)

        sentence_regions: list[tuple[int, str]] = _split_paragraphs_with_offsets(doc, neut_host) + fn_segments
        for reg_off, reg_txt in sentence_regions:
            for m_sent in re.finditer(r"[^.!?]+[.!?]", reg_txt):
                s_txt = m_sent.group(0)
                s_strip = s_txt.lstrip(" \t\r\n" + FOOT_TOK)
                lead_ws = len(s_txt) - len(s_strip)
                s_off = reg_off + m_sent.start() + lead_ws

                if s_strip.startswith(INLINE_TOK):
                    raw_near = doc.raw[s_off : min(len(doc.raw), s_off + 30)]
                    if not re.match(r"^\$\s*\\(?:square|Box|blacksquare|qed)\b", raw_near):
                        add_finding(
                            doc,
                            s_off,
                            "AW401",
                            "WARNING",
                            raw_near.splitlines()[0][:50] if raw_near else "$...$",
                            "Sentence begins with a mathematical symbol; add a leading type noun or 'Here'/'Let' (Knuth-Halmos rule).",
                        )

                w_in_sent = len(WORD_RE.findall(s_strip)) + s_strip.count(INLINE_TOK) + s_strip.count(CODE_TOK)
                if w_in_sent >= 2:
                    all_sent_lens.append(w_in_sent)
                    if w_in_sent > max_slen:
                        add_finding(
                            doc,
                            s_off,
                            "AW104",
                            "REVIEW",
                            f"{w_in_sent} words",
                            f"Long sentence ({w_in_sent} words > {max_slen}); consider splitting if it stacks multiple subordinate clauses.",
                        )

    # Cross-document duplicate label check (AW902)
    for lbl, cnt in sorted(all_labels.items()):
        if cnt > 1 and lbl in label_first_loc:
            d_loc, off_loc = label_first_loc[lbl]
            add_finding(d_loc, off_loc, "AW902", "ERROR", lbl, f"Duplicate \\label{{{lbl}}} defined {cnt} times across scanned files.")

    # Cross-file unresolved reference check (AW903) and unreferenced figure/table check (AW604)
    if docs and docs[0].is_tex and not unresolved_inputs:
        has_unfollowed = any(d.input_targets for d in docs) and len(docs) == 1
        is_partial_fragment = len(docs) == 1 and "\\begin{document}" not in docs[0].raw and "\\documentclass" not in docs[0].raw
        known_labels = set(all_labels.keys()) | all_aux_labels
        if not has_unfollowed:
            undef_sev = "INFO" if is_partial_fragment else "WARNING"
            for r_key in sorted(all_refs - known_labels):
                d_ref, off_ref = ref_first_loc.get(r_key, (docs[0], 0))
                add_finding(
                    d_ref,
                    off_ref,
                    "AW903",
                    undef_sev,
                    r_key,
                    f"Reference to undefined label {r_key!r} across scanned files"
                    + (" (partial section fragment; pass main.tex --follow-inputs for project-wide check)." if is_partial_fragment else "."),
                )

            # Build total reference counts across all docs so we can subtract internal float self-references
            global_ref_counts: dict[str, int] = {}
            for d in docs:
                for rk, rc in d.ref_counts.items():
                    global_ref_counts[rk] = global_ref_counts.get(rk, 0) + rc

            if not is_partial_fragment:
                for doc in docs:
                    for fl in doc.float_records:
                        int_counts: dict[str, int] = {}
                        for ir in fl.internal_refs:
                            int_counts[ir] = int_counts.get(ir, 0) + 1

                        def _has_ext_ref(lbl_key: str) -> bool:
                            return global_ref_counts.get(lbl_key, 0) - int_counts.get(lbl_key, 0) > 0

                        if not fl.parent_labels and not fl.sub_labels:
                            add_finding(
                                doc,
                                fl.start,
                                "AW604",
                                "REVIEW",
                                fl.env,
                                f"Float ({fl.env}) has no \\label and cannot be referenced in text; every figure and table should be referenced.",
                            )
                        elif fl.parent_labels and not any(_has_ext_ref(pl) for pl in fl.parent_labels):
                            if fl.sub_labels and any(_has_ext_ref(sl) for sl in fl.sub_labels):
                                add_finding(
                                    doc,
                                    fl.start,
                                    "AW604",
                                    "REVIEW",
                                    ",".join(fl.parent_labels),
                                    f"Parent float ({fl.env} {fl.parent_labels[0]!r}) is never referenced directly in body text (only subfigure labels are referenced).",
                                )
                            else:
                                add_finding(
                                    doc,
                                    fl.start,
                                    "AW604",
                                    "WARNING",
                                    ",".join(fl.parent_labels),
                                    f"Float ({fl.env} {fl.parent_labels[0]!r}) is never referenced in body text.",
                                )
                        elif not fl.parent_labels and fl.sub_labels and not any(_has_ext_ref(sl) for sl in fl.sub_labels):
                            add_finding(
                                doc,
                                fl.start,
                                "AW604",
                                "WARNING",
                                ",".join(fl.sub_labels),
                                f"Subfigure float ({fl.env}) labels are never referenced in body text.",
                            )

    # Document-level density advisories
    total_headings = sum(sec_counts.values())
    words_per_heading = (total_words / total_headings) if (total_headings > 0 and total_words > 0) else None
    semi_per_1k = (total_semis * 1000.0 / total_words) if total_words > 0 else None
    emdash_per_1k = (total_emdashes * 1000.0 / total_words) if total_words > 0 else None
    moreover_per_10k = (total_moreover * 10000.0 / total_words) if total_words > 0 else None

    if profile.get("enable_document_metrics", True) and total_words >= 400 and docs:
        h_min = profile.get("heading_words_review_below", 250)
        if words_per_heading is not None and total_headings >= 3 and words_per_heading < h_min:
            findings.append(
                Finding(
                    "AW301",
                    "REVIEW",
                    "OWN",
                    docs[0].path,
                    1,
                    1,
                    f"{words_per_heading:.0f} words/heading",
                    f"High heading fragmentation ({words_per_heading:.0f} words/heading < {h_min} advisory threshold for {profile_name!r}).",
                )
            )
        s_max = profile.get("semicolon_review_per_1k", 4.0)
        if semi_per_1k is not None and semi_per_1k > s_max:
            findings.append(
                Finding(
                    "AW101",
                    "REVIEW",
                    "OWN",
                    docs[0].path,
                    1,
                    1,
                    f"{semi_per_1k:.2f}/1k",
                    f"Elevated prose semicolon rate ({semi_per_1k:.2f}/1k words > {s_max:.2f}).",
                )
            )
        e_max = profile.get("emdash_review_per_1k", 0.5)
        if emdash_per_1k is not None and emdash_per_1k > e_max:
            findings.append(
                Finding(
                    "AW103",
                    "REVIEW",
                    "OWN",
                    docs[0].path,
                    1,
                    1,
                    f"{emdash_per_1k:.2f}/1k",
                    f"Elevated em-dash rate ({emdash_per_1k:.2f}/1k words > {e_max:.2f}).",
                )
            )
        m_max = profile.get("moreover_review_per_10k", 4.0)
        if moreover_per_10k is not None and total_moreover >= 3 and moreover_per_10k > m_max:
            findings.append(
                Finding(
                    "AW203",
                    "REVIEW",
                    "OWN",
                    docs[0].path,
                    1,
                    1,
                    f"{total_moreover} occurrences",
                    f"Frequent 'Moreover' usage ({total_moreover} times, {moreover_per_10k:.1f}/10k words).",
                )
            )

    # Section-aware anti-over-steering & optional empirical peer `.tex` cohort calibration (AW701..AW710)
    tex_fp_rec: dict | None = None
    peer_cal_rep: dict | None = None
    if docs and docs[0].is_tex and profile.get("enable_document_metrics", True) and profile_name not in {"supplement", "proposal", "snippet"}:
        combined_raw_tex = "\n".join(d.raw for d in docs)
        tex_fp_rec = extract_tex_structural_features(combined_raw_tex, doc_id=docs[0].path)
        tf = tex_fp_rec["features"]

        # Static section-aware guardrails (active even before peer .tex cohort is supplied; suppressed if peer LOO marks author_choice)
        peer_feats = (peer_fingerprint or {}).get("features") or {}

        def _peer_allows_as_author_choice(fid: str) -> bool:
            p_inf = peer_feats.get(fid)
            if not p_inf or int(p_inf.get("k_observed", 0)) < 4:
                return False
            return p_inf.get("norm") == "author_choice" or (
                bool(p_inf.get("loo_calibrated")) and float(tf[fid]) <= float(p_inf.get("max", 0))
            )

        abs_max_cm = int(profile.get("abstract_max_complex_math", 2))
        abs_cm_exceeded = int(tf["f02_abs_complex_math"]) > abs_max_cm and not _peer_allows_as_author_choice("f02_abs_complex_math")
        abs_disp_exceeded = int(tf["f03_abs_display_math"]) >= 1 and not _peer_allows_as_author_choice("f03_abs_display_math")
        abs_in_exceeded = profile_name == "ml-conference" and int(tf["f01_abs_inline_math"]) >= 4 and not _peer_allows_as_author_choice("f01_abs_inline_math")
        if abs_cm_exceeded or abs_disp_exceeded or abs_in_exceeded:
            findings.append(
                Finding(
                    "AW701",
                    "REVIEW",
                    "OWN",
                    docs[0].path,
                    1,
                    1,
                    f"abstract math={int(tf['f01_abs_inline_math'])} (symbolic={int(tf['f02_abs_complex_math'])})",
                    "Abstract contains heavy symbolic/asymptotic LaTeX formulas; spell rates out in plain English + numbers for cold readers and OpenReview plain-text safety.",
                )
            )

        intro_max_h = int(profile.get("intro_max_runin_headings", 2))
        intro_runins = int(tf["f05_intro_paragraph_headings"]) + int(tf["f06_intro_pseudo_bold_headings"])
        anaph_run = int(tf["f08_intro_anaphoric_heading_run"])
        line1_h = int(tf["f07_intro_line1_heading"])
        peer_allows_intro_h = _peer_allows_as_author_choice("f05_intro_paragraph_headings") and _peer_allows_as_author_choice("f06_intro_pseudo_bold_headings")
        if (intro_runins > intro_max_h or anaph_run >= 2 or (line1_h == 1 and intro_runins >= 2)) and not peer_allows_intro_h:
            findings.append(
                Finding(
                    "AW702",
                    "WARNING" if (anaph_run >= 3 or intro_runins >= 4) else "REVIEW",
                    "OWN",
                    docs[0].path,
                    1,
                    1,
                    f"intro run-ins={intro_runins}, anaphoric_run={anaph_run}",
                    "Introduction subheading/bold-label fragmentation (e.g. repeated 'Why...' or line-1 headings); prefer 4-5 cohesive paragraphs plus at most one final Contributions block.",
                )
            )

        intro_max_q = int(profile.get("intro_max_questions", 2))
        intro_qs = int(tf["f09_intro_question_marks"])
        intro_ql = int(tf["f10_intro_explicit_q_labels"])
        peer_allows_intro_q = _peer_allows_as_author_choice("f09_intro_question_marks") and _peer_allows_as_author_choice("f10_intro_explicit_q_labels")
        if (intro_qs > intro_max_q or (intro_ql >= 2 and intro_qs >= 2)) and not peer_allows_intro_q:
            findings.append(
                Finding(
                    "AW703",
                    "REVIEW",
                    "OWN",
                    docs[0].path,
                    1,
                    1,
                    f"intro '?'={intro_qs}, Q-labels={intro_ql}",
                    "Elevated rhetorical questions / (Q1)/(Q2) prompts in Introduction; fold prompts into calm declarative claims (retaining at most 1 central question).",
                )
            )

        mid_b = int(tf["f13_body_mid_sentence_bold"])
        boxes = int(tf["f14_body_takeaway_labels"]) + int(tf["f15_body_callout_boxes"])
        mid_b_bad = mid_b >= 3 and not _peer_allows_as_author_choice("f13_body_mid_sentence_bold")
        boxes_bad = boxes >= 3 and not (_peer_allows_as_author_choice("f14_body_takeaway_labels") and _peer_allows_as_author_choice("f15_body_callout_boxes"))
        if mid_b_bad or boxes_bad:
            findings.append(
                Finding(
                    "AW704",
                    "REVIEW",
                    "OWN",
                    docs[0].path,
                    1,
                    1,
                    f"mid-sentence bold={mid_b}, callouts/boxes={boxes}",
                    "Frequent mid-sentence \\textbf{...} phrase bolding or Takeaway callout boxes; reserve \\emph{...} for defined terms and let topic sentences carry emphasis.",
                )
            )

        promo_thm = int(tf["f20_theory_promotional_thm_titles"])
        if promo_thm >= 1:
            findings.append(
                Finding(
                    "AW705",
                    "WARNING",
                    "OWN",
                    docs[0].path,
                    1,
                    1,
                    f"{promo_thm} promotional theorem title(s)",
                    "Theorem optional title contains promotional marketing adjectives; name the mathematical object or bound neutrally.",
                )
            )

        if peer_fingerprint is not None:
            peer_cal_rep = compare_candidate_to_peer_fingerprint(combined_raw_tex, peer_fingerprint)
            for direc in peer_cal_rep.get("directives") or []:
                sev = "WARNING" if direc.get("severity") == "HIGH" else "REVIEW"
                findings.append(
                    Finding(
                        "AW710",
                        sev,
                        "OWN",
                        docs[0].path,
                        1,
                        1,
                        f"peer-tex:{direc['group']}",
                        direc["directive_en"],
                    )
                )

    # L1-L5 Deep Paper-Craft Diagnostics (AW801-AW814: Spine, Restatement, Notation, Generous Attribution, Captions, Layout Preflight)
    if docs and docs[0].is_tex and profile_name != "snippet":
        combined_for_craft = "\n".join(d.raw for d in docs)
        for cf in analyze_layered_craft(combined_for_craft, docs[0].path, profile_name):
            findings.append(
                Finding(
                    cf["rule_id"],
                    cf["severity"],
                    "OWN",
                    docs[0].path,
                    int(cf["line"]),
                    1,
                    cf["match"],
                    cf["message"],
                )
            )

    scount = len(all_sent_lens)
    avg_slen = (sum(all_sent_lens) / scount) if scount > 0 else None
    std_slen = (
        math.sqrt(sum((x - avg_slen) ** 2 for x in all_sent_lens) / scount)
        if (scount > 1 and avg_slen is not None)
        else None
    )

    findings.sort(key=lambda f: (f.path, f.line, f.column, f.rule_id))

    return {
        "schema_version": "1.0",
        "profile": profile_name,
        "coverage": {
            "files_scanned": [d.path for d in docs],
            "unresolved_inputs": list(unresolved_inputs or []),
        },
        "metrics": {
            "prose_words": total_words,
            "sentences": scount,
            "mean_sentence_words": round(avg_slen, 2) if avg_slen is not None else None,
            "sd_sentence_words": round(std_slen, 2) if std_slen is not None else None,
            "headings": {
                "section": sec_counts[1],
                "subsection": sec_counts[2],
                "subsubsection": sec_counts[3],
                "paragraph": sec_counts[4],
                "total": total_headings,
            },
            "bold_list_items": total_bold_items,
            "words_per_heading": round(words_per_heading, 1) if words_per_heading is not None else None,
            "semicolons": total_semis,
            "semicolons_per_1k": round(semi_per_1k, 2) if semi_per_1k is not None else None,
            "emdashes": total_emdashes,
            "emdashes_per_1k": round(emdash_per_1k, 2) if emdash_per_1k is not None else None,
            "moreover_count": total_moreover,
            "citations_total": all_cites_total,
            "citations_unique": len(all_cites_unique),
            "labels_total": sum(all_labels.values()),
            "labels_unique": len(all_labels),
            "total_scaffolding_mass": tex_fp_rec["total_scaffolding_mass"] if tex_fp_rec else None,
        },
        "tex_fingerprint": tex_fp_rec,
        "peer_calibration": peer_cal_rep,
        "findings": [f.to_dict() for f in findings],
    }
