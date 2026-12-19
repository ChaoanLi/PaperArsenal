"""Layered academic paper-craft analyzers (L1-L5, rules AW801-AW814) and per-theorem scoped bindings.

Grounds writing & revision diagnostics in concrete scholarly references:
- L1 Scientific Truth & Restatement: `thmtools`/`thm-restate` (Ulrich Schwarz), Higham (2020) Ch. 2.
- L2 Spine (Promise <-> Theorem <-> Experiment): Simon Peyton Jones ('How to Write a Great Research Paper'),
  Lipton & Steinhardt (2018 'Troubling Trends in ML Scholarship'), Mensh & Kording (2017 C-C-C).
- L3 Reader Path & Notation Working Memory: Paul Halmos (1970), Knuth-Larrabee-Roberts (1989),
  Steven Kleiman & Glenn Tesler (MIT Math Phase Two Guide).
- L4 Generous Related-Work Attribution & Display Meaning: Jean-luc Doumont (2009 'Trees, Maps, and Theorems'),
  Morris et al. (2019 ADEMP uncertainty reporting), Ken Hyland (1998 hedging balance).
- L5 Submission & Layout Preflight: `zch6a/submit-check`, `ChkTeX`, ICML/NeurIPS/ICLR/CVPR/INFORMS guidelines.
"""
from __future__ import annotations

from collections import Counter
import re
from typing import Any

from .tex_fingerprint import strip_tex_comments_and_conditionals

_THEOREM_STMT_ENV_RE = re.compile(
    r"\\begin\s*\{\s*(?P<env>theorem|thm|lemma|lem|proposition|prop|corollary|cor)\*?\s*\}(?:\s*\[[^\]]*\])?(?P<body>.*?)"
    r"\\end\s*\{\s*(?P=env)\*?\s*\}",
    re.I | re.S,
)
_RESTATABLE_ENV_RE = re.compile(
    r"\\begin\s*\{\s*restatable\*?\s*\}\s*(?:\[[^\]]*\])?\s*\{\s*(?P<env>[A-Za-z*]+)\s*\}\s*\{\s*(?P<macro>[A-Za-z]+)\s*\}(?P<body>.*?)"
    r"\\end\s*\{\s*restatable\*?\s*\}",
    re.I | re.S,
)
_SCOPED_QUANTIFIER_RE = re.compile(
    r"(?:\\forall\b|\\exists\b|"
    r"\b(?:for\s+all|for\s+every|for\s+each|for\s+any|for\s+some|there\s+exists?|if\s+and\s+only\s+if|"
    r"almost\s+surely|in\s+probability|with\s+probability\s+at\s+least|uniformly|pointwise|"
    r"necessary|sufficient|unbiased|minimax|identifiable)\b)",
    re.I,
)
_SCOPED_REL_RE = re.compile(r"(?:\\leq?\b|\\geq?\b|\\neq\b|\\approx\b|[<>]=?|=)")
_SCOPED_NUM_RE = re.compile(r"(?<![A-Za-z0-9_\\@])[-+]?(?:\d+\.\d+|\d+)(?:%)?")
_WORD_TOK_RE = re.compile(r"\b[A-Za-z]{3,}\b")

_FORWARD_ANCHOR_RE = re.compile(
    r"(?:\\(?:Cref|cref|autoref|ref|eqref)\s*\{[^{}]+\}|"
    r"\b(?:Theorem|Proposition|Lemma|Corollary|Section|Sec\.|Table|Figure|Fig\.|Algorithm|Appendix|Equation|Eq\.)\s*(?:\d+|[A-Z]\b|\\ref))",
    re.I,
)
_STRONG_PROOF_CLAIM_RE = re.compile(
    r"\b(?:we\s+prove|theoretically\s+prove|prove\s+that|establish\s+minimax|closed[- ]form\s+theorem)\b",
    re.I,
)
_DISCLAIMER_PHRASE_RE = re.compile(
    r"\b(?:we\s+do\s+not\s+claim|don't\s+claim|is\s+beyond\s+the\s+scope\s+of\s+this|we\s+leave\s+[^.;]{1,50}\s+to\s+future\s+work)\b",
    re.I,
)
_OPAQUE_ABOVE_COND_RE = re.compile(
    r"\bunder\s+the\s+(?:above|foregoing|preceding|aforementioned)\s+(?:assumptions?|conditions?|regularity\s+conditions?)\b",
    re.I,
)
_HOSTILE_CITE_VERB_RE = re.compile(
    r"\b(?:fails?\s+to|suffers?\s+from|completely\s+ignores?|incapable\s+of|fundamentally\s+flawed|flawed|"
    r"naively|(?<!\baye)naive(?!\s+bayes|\s+baseline|\s+plug[- ]in|\s+estimator))\b",
    re.I,
)
_CITE_CMD_ANY_RE = re.compile(r"\\(?:cite[A-Za-z*]*|parencite|textcite)\s*(?:\[[^\]]*\]\s*)*\{([^{}]+)\}")

_LABEL_ONLY_CAPTION_START_RE = re.compile(
    r"^\s*(?:an?\s+|the\s+)?(?:overview|illustration|diagram|schematic|architecture|summary|comparison|results?|plot|visualization|table|figure)\s+(?:of|for|on|across|in)\b",
    re.I,
)
_CAPTION_FINITE_FINDING_VERB_RE = re.compile(
    r"\b(?:shows?|demonstrates?|achieves?|outperforms?|reduces?|increases?|decreases?|maintains?|preserves?|"
    r"converges?|diverges?|breaks?|collapses?|improves?|scales?|matches?|exceeds?|yields?|reveals?|attains?|bounds?)\b",
    re.I,
)
_PM_NUMBER_RE = re.compile(r"\d+\.\d+\s*(?:\\pm|±)\s*\d+\.\d+")
_UNCERTAINTY_UNIT_CUE_RE = re.compile(
    r"\b(?:standard\s+errors?|std\.?\s*err\.?|SEs?\b|standard\s+deviations?|std\.?\s*dev\.?|SDs?\b|"
    r"confidence\s+intervals?|CIs?\b|interquartile|IQR|bootstrap\s+intervals?)\b",
    re.I,
)

_FORBIDDEN_SPACING_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("negative \\vspace", re.compile(r"\\vspace\*?\s*\{\s*-\s*\d")),
    ("negative \\vskip", re.compile(r"\\vskip\s*-\s*\d")),
    ("\\baselinestretch tampering", re.compile(r"\\renewcommand\s*\{\s*\\baselinestretch\s*\}")),
    ("\\linespread tampering", re.compile(r"\\linespread\s*\{")),
    ("\\enlargethispage hack", re.compile(r"\\enlargethispage\*?\s*\{")),
    (
        "float/page skip tampering",
        re.compile(
            r"\\(?:setlength|addtolength)\s*\{\s*\\(?:textfloatsep|floatsep|intextsep|abovedisplayskip|belowdisplayskip|textwidth|textheight|columnsep|topmargin)\s*\}"
        ),
    ),
)
_URL_SHORTENER_RE = re.compile(r"https?://(?:bit\.ly|tinyurl\.com|goo\.gl|t\.co|ow\.ly|is\.gd)/[A-Za-z0-9_-]+", re.I)
_NON_ANON_REPO_RE = re.compile(
    r"https?://(?:www\.)?(?:github\.com|gitlab\.com|huggingface\.co)/(?!anonymous\b)[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",
    re.I,
)
_FINAL_CAMERA_READY_CUE_RE = re.compile(
    r"\\(?:iclrfinalcopy|neuripsfinal|cvprfinalcopy|icmlfinal)\b|"
    r"\\usepackage\s*\[\s*(?:final|preprint|accepted)[^\]]*\]\s*\{(?:neurips|icml|iclr|cvpr)",
    re.I,
)


def _line_of_offset(raw: str, offset: int) -> int:
    return raw.count("\n", 0, max(0, min(len(raw), offset))) + 1


def _extract_statement_records(cleaned_tex: str) -> list[dict[str, Any]]:
    """Extract ordered theorem-family statements (both standard and `restatable`) with main/appendix location."""
    m_app = re.search(r"\\appendix\b|\\begin\s*\{\s*appendix\s*\}", cleaned_tex, re.I)
    app_pos = m_app.start() if m_app else len(cleaned_tex) + 1

    records: list[dict[str, Any]] = []
    for idx, m in enumerate(_THEOREM_STMT_ENV_RE.finditer(cleaned_tex), start=1):
        env = m.group("env").lower().rstrip("*")
        body = m.group("body")
        m_lbl = re.search(r"\\label\s*\{\s*([^{}\s]+)\s*\}", body)
        lbl = m_lbl.group(1) if m_lbl else ""
        body_no_lbl = re.sub(r"\\(?:label|ref|eqref|Cref|cref|autoref)\s*\{[^{}]*\}", " ", body)
        body_no_lbl = _CITE_CMD_ANY_RE.sub(" ", body_no_lbl)
        quants = [" ".join(q.lower().split()) for q in _SCOPED_QUANTIFIER_RE.findall(body_no_lbl)]
        rels = _SCOPED_REL_RE.findall(body_no_lbl)
        nums = _SCOPED_NUM_RE.findall(body_no_lbl)
        words = {w.lower() for w in _WORD_TOK_RE.findall(re.sub(r"\\[A-Za-z@]+", " ", body_no_lbl))}
        records.append(
            {
                "id": f"label:{lbl}" if lbl else f"{env}#{idx}",
                "label": lbl,
                "env": env,
                "is_appendix": m.start() >= app_pos,
                "offset": m.start(),
                "body": body_no_lbl.strip(),
                "quantifiers": Counter(quants),
                "relations": Counter(rels),
                "numbers": Counter(nums),
                "words": words,
            }
        )

    for r_m in _RESTATABLE_ENV_RE.finditer(cleaned_tex):
        env = r_m.group("env").lower().rstrip("*")
        macro = r_m.group("macro")
        body = r_m.group("body")
        m_lbl = re.search(r"\\label\s*\{\s*([^{}\s]+)\s*\}", body)
        lbl = m_lbl.group(1) if m_lbl else macro
        body_no_lbl = re.sub(r"\\(?:label|ref|eqref|Cref|cref|autoref)\s*\{[^{}]*\}", " ", body)
        body_no_lbl = _CITE_CMD_ANY_RE.sub(" ", body_no_lbl)
        quants = [" ".join(q.lower().split()) for q in _SCOPED_QUANTIFIER_RE.findall(body_no_lbl)]
        rels = _SCOPED_REL_RE.findall(body_no_lbl)
        nums = _SCOPED_NUM_RE.findall(body_no_lbl)
        words = {w.lower() for w in _WORD_TOK_RE.findall(re.sub(r"\\[A-Za-z@]+", " ", body_no_lbl))}
        records.append(
            {
                "id": f"restatable:{macro}",
                "label": lbl,
                "env": env,
                "is_appendix": r_m.start() >= app_pos,
                "offset": r_m.start(),
                "body": body_no_lbl.strip(),
                "quantifiers": Counter(quants),
                "relations": Counter(rels),
                "numbers": Counter(nums),
                "words": words,
            }
        )
    records.sort(key=lambda r: int(r["offset"]))
    return records


def extract_theorem_scoped_bindings(raw_tex_list: list[str]) -> Counter:
    """Build per-theorem scoped quantifier, relation, and constant bindings for `--compare` parity!

    Closes the global-multiset swap loophole where exchanging 'for all' and 'for some' between two
    theorems kept document-wide quantifier totals unchanged.
    """
    combined = strip_tex_comments_and_conditionals("\n".join(raw_tex_list))
    recs = _extract_statement_records(combined)
    out: Counter = Counter()
    for r in recs:
        tid = r["id"]
        for q, c in r["quantifiers"].items():
            out[f"{tid}::quant::{q}"] += c
        for rel, c in r["relations"].items():
            out[f"{tid}::rel::{rel}"] += c
        for num, c in r["numbers"].items():
            out[f"{tid}::num::{num}"] += c
    return out


def analyze_layered_craft(
    raw_tex: str,
    doc_path: str,
    profile_name: str,
) -> list[dict[str, Any]]:
    """Run L1-L5 deep craft checks (`AW801`-`AW814`) on comment-stripped LaTeX source."""
    cleaned = strip_tex_comments_and_conditionals(raw_tex)
    findings: list[dict[str, Any]] = []

    def _emit(offset: int, rule_id: str, severity: str, match: str, message: str) -> None:
        findings.append(
            {
                "rule_id": rule_id,
                "severity": severity,
                "offset": max(0, offset),
                "line": _line_of_offset(cleaned, offset),
                "match": match[:70],
                "message": message,
            }
        )

    m_app = re.search(r"\\appendix\b|\\begin\s*\{\s*appendix\s*\}", cleaned, re.I)
    main_body = cleaned[: m_app.start()] if m_app else cleaned
    app_body = cleaned[m_app.start() :] if m_app else ""

    stmt_recs = _extract_statement_records(cleaned)
    main_stmts = [r for r in stmt_recs if not r["is_appendix"]]
    app_stmts = [r for r in stmt_recs if r["is_appendix"]]
    has_any_proof = bool(re.search(r"\\begin\s*\{\s*(?:proof|IEEEproof)\b", cleaned, re.I))
    sec_matches = list(re.finditer(r"\\section\*?\s*(?:\[[^\]]*\])?\s*\{([^{}]*)\}", main_body, re.I))

    # --- L1 / AW804: Main-Body vs. Appendix Theorem Restatement Drift ---
    if main_stmts and app_stmts:
        by_label = {r["label"]: r for r in main_stmts if r["label"]}
        for a_rec in app_stmts:
            matched_main: dict[str, Any] | None = None
            # Check explicit \ref{lbl} inside appendix theorem header/body or preceding 120 chars
            pre_win = cleaned[max(0, int(a_rec["offset"]) - 140) : int(a_rec["offset"]) + 160]
            for ref_m in re.finditer(r"\\(?:Cref|cref|ref)\s*\{\s*([^{}\s]+)\s*\}", pre_win):
                if ref_m.group(1) in by_label:
                    matched_main = by_label[ref_m.group(1)]
                    break
            if matched_main is None and len(a_rec["words"]) >= 6:
                best_j = 0.0
                for m_rec in main_stmts:
                    if m_rec["env"] != a_rec["env"] or not m_rec["words"]:
                        continue
                    inter = len(a_rec["words"] & m_rec["words"])
                    union = len(a_rec["words"] | m_rec["words"])
                    jac = inter / max(1, union)
                    if jac >= 0.58 and jac > best_j:
                        best_j = jac
                        matched_main = m_rec
            if matched_main is not None:
                q_diff = (matched_main["quantifiers"] - a_rec["quantifiers"]) or (a_rec["quantifiers"] - matched_main["quantifiers"])
                r_diff = (matched_main["relations"] - a_rec["relations"]) or (a_rec["relations"] - matched_main["relations"])
                n_diff = (matched_main["numbers"] - a_rec["numbers"]) or (a_rec["numbers"] - matched_main["numbers"])
                if q_diff or r_diff or n_diff:
                    _emit(
                        int(a_rec["offset"]),
                        "AW804",
                        "ERROR",
                        f"{a_rec['env']} restatement != {matched_main['id']}",
                        "Appendix theorem restatement differs in quantifiers, inequalities, or constants from main-text statement; use `thmtools` `\\begin{restatable}` (`thm-restate`) for single-source identity.",
                    )

    # --- L2 / AW801-AW803: Promise <-> Theorem <-> Experiment Spine & Caveat Diffusion ---
    if len(sec_matches) >= 2:
        # Locate Contributions list inside first section (Introduction)
        intro_end = sec_matches[1].start()
        intro_slice = main_body[sec_matches[0].start() : intro_end]
        m_contrib = re.search(
            r"(?:\\(?:subsection|subsubsection|paragraph)\*?\s*\{[^{}]*contribut[^{}]*\}|"
            r"\\(?:textbf|emph)\s*\{[^{}]{0,35}contribut[^{}]{0,25}\}|"
            r"\bour\s+(?:main\s+|key\s+|primary\s+)?contributions?\s+(?:are|include|can\s+be))",
            intro_slice,
            re.I,
        )
        if m_contrib:
            contrib_region = intro_slice[m_contrib.start() :]
            m_list = re.search(
                r"\\begin\s*\{\s*(?:itemize|enumerate)\s*\}(.*?)\\end\s*\{\s*(?:itemize|enumerate)\s*\}",
                contrib_region,
                re.I | re.S,
            )
            if m_list:
                items = [x.strip() for x in re.split(r"\\item(?:\s*\[[^\]]*\])?", m_list.group(1)) if len(x.strip()) >= 20]
                has_targets_in_paper = bool(main_stmts or re.search(r"\\begin\s*\{\s*(?:table|figure)\*?\s*\}", main_body, re.I))
                unanchored_cnt = sum(1 for it in items if not _FORWARD_ANCHOR_RE.search(it))
                if has_targets_in_paper and items and unanchored_cnt == len(items):
                    _emit(
                        sec_matches[0].start() + m_contrib.start(),
                        "AW801",
                        "REVIEW",
                        f"{unanchored_cnt}/{len(items)} unanchored contribution bullets",
                        "Contribution bullets lack forward pointers (`\\Cref{thm:...}`, `Section~\\ref{...}`, `Table~\\ref{...}`); anchor each refutable promise to its specific proof or table (Simon Peyton Jones rule).",
                    )
                for it in items:
                    if _STRONG_PROOF_CLAIM_RE.search(it) and not stmt_recs and not has_any_proof:
                        _emit(
                            sec_matches[0].start() + m_contrib.start(),
                            "AW802",
                            "WARNING",
                            "we prove (0 theorem/proof envs)",
                            "Contribution claims theoretical proof ('we prove'), but 0 theorem/proposition/proof environments exist in manuscript (claim modality > evidence modality).",
                        )

        # AW803: Disclaimer / caveat diffusion across >=3 distinct non-Discussion main sections
        disclaimer_secs: list[str] = []
        for idx_s, sm in enumerate(sec_matches):
            s_title = sm.group(1)
            if re.search(r"\b(?:limitation|discussion|conclusion|scope|broader\s+impact)\b", s_title, re.I):
                continue
            s_end = sec_matches[idx_s + 1].start() if idx_s + 1 < len(sec_matches) else len(main_body)
            if _DISCLAIMER_PHRASE_RE.search(main_body[sm.end() : s_end]):
                disclaimer_secs.append(s_title.strip() or f"Section {idx_s + 1}")
        if len(disclaimer_secs) >= 3:
            _emit(
                sec_matches[0].start(),
                "AW803",
                "REVIEW",
                f"disclaimers in {len(disclaimer_secs)} sections",
                f"Defensive scope disclaimers diffused across {len(disclaimer_secs)} sections ({', '.join(disclaimer_secs[:3])}); state scope boundaries once cleanly in Scope/Discussion.",
            )

    # --- L3 / AW805-AW807: Labeled Assumptions, Zombie Notation, & Standalone Theorems ---
    if has_any_proof:
        for ass_m in re.finditer(
            r"\\begin\s*\{\s*(?:assumption|ass|condition)\*?\s*\}(.*?)\\end\s*\{\s*(?:assumption|ass|condition)\*?\s*\}",
            cleaned,
            re.I | re.S,
        ):
            lbl_m = re.search(r"\\label\s*\{\s*([^{}\s]+)\s*\}", ass_m.group(1))
            if lbl_m:
                albl = lbl_m.group(1)
                ref_pat = re.compile(rf"\\(?:Cref|cref|autoref|ref|eqref)\s*\{{[^{{}}]*\b{re.escape(albl)}\b[^{{}}]*\}}")
                if not ref_pat.search(cleaned):
                    _emit(
                        ass_m.start(),
                        "AW805",
                        "REVIEW",
                        f"unused assumption label {albl}",
                        f"Labeled assumption `{albl}` is never referenced via `\\ref`/`\\Cref` in any theorem or proof; verify whether the assumption is needed or explicitly link where it enters.",
                    )

    if len(sec_matches) >= 2:
        sec1_slice = main_body[sec_matches[0].start() : sec_matches[1].start()]
        rest_of_paper = cleaned[sec_matches[1].start() :]
        for def_m in re.finditer(
            r"\b(?:[Ll]et|[Dd]enote\s+by)\s+\$(?P<sym>(?:\\[A-Za-z]+\s*\{[A-Za-z0-9]+\}|\\[A-Za-z]+|[A-Za-z])(?:[_^]\{?[A-Za-z0-9,]+\}?)*)\$\s+(?:denote|be|represent)\b",
            sec1_slice,
        ):
            sym = def_m.group("sym").strip()
            if len(sym) >= 2 and sym not in rest_of_paper:
                _emit(
                    sec_matches[0].start() + def_m.start(),
                    "AW806",
                    "REVIEW",
                    f"zombie symbol ${sym}$",
                    f"Symbol `${sym}$` is defined in the opening section but never used in any later section ('zombie notation'; define symbols at point of first substantive use).",
                )

    for st in main_stmts:
        if _OPAQUE_ABOVE_COND_RE.search(st["body"]) and not re.search(r"\\(?:Cref|cref|ref)\s*\{", st["body"]):
            _emit(
                int(st["offset"]),
                "AW807",
                "REVIEW",
                "under the above conditions",
                "Theorem statement relies on opaque 'under the above conditions/assumptions' without naming specific Assumption numbers/labels; make theorems readable in isolation (Higham/Halmos rule).",
            )

    # --- L4 / AW808-AW810: Generous Related-Work Attribution, Informative Captions, & Uncertainty Units ---
    for sent_m in re.finditer(r"[^.!?\n]{15,450}[.!?]", main_body):
        sent = sent_m.group(0)
        if not _CITE_CMD_ANY_RE.search(sent):
            continue
        # Exempt self-reference ("our naive baseline")
        if re.search(r"\bour\s+(?:own\s+)?naive\b", sent, re.I):
            continue
        hm = _HOSTILE_CITE_VERB_RE.search(sent)
        if hm:
            _emit(
                sent_m.start() + hm.start(),
                "AW808",
                "WARNING",
                hm.group(0),
                "Dismissive/antagonistic phrasing adjacent to citation (risks alienating cited reviewers); credit what prior work achieved under its regime, then state the changed condition requiring a new tool.",
            )

    for cap_m in re.finditer(r"\\caption\s*(?:\[[^\]]*\])?\s*\{(?P<cap>(?:[^{}]|\{[^{}]*\})*)\}", main_body):
        cap_txt = " ".join(re.sub(r"\\[A-Za-z@]+\*?", " ", cap_m.group("cap")).split())
        cap_words = _WORD_TOK_RE.findall(cap_txt)
        if len(cap_words) >= 6 and _LABEL_ONLY_CAPTION_START_RE.match(cap_txt) and not _CAPTION_FINITE_FINDING_VERB_RE.search(cap_txt):
            _emit(
                cap_m.start(),
                "AW809",
                "REVIEW",
                cap_txt[:65],
                "Label-only figure/table caption names the topic without stating the finding/mechanism; add a sentence-summary takeaway so skimming editors grasp the result (Doumont rule).",
            )

    pm_hit = _PM_NUMBER_RE.search(main_body)
    if pm_hit and len(sec_matches) >= 2 and not _UNCERTAINTY_UNIT_CUE_RE.search(cleaned):
        _emit(
            pm_hit.start(),
            "AW810",
            "REVIEW",
            pm_hit.group(0),
            "Results report `\\pm` intervals without specifying anywhere whether `\\pm` denotes standard error (SE), standard deviation (SD), or confidence interval (CI) and across how many seeds/replications.",
        )

    # --- L5 / AW812-AW814: Desk-Reject Layout Cheats, Unresolved `??`, & Double-Blind Repo Links ---
    layout_sev = "ERROR" if profile_name == "ml-conference" else "WARNING"
    for label_desc, pat in _FORBIDDEN_SPACING_PATTERNS:
        for fm in pat.finditer(cleaned):
            _emit(
                fm.start(),
                "AW812",
                layout_sev,
                fm.group(0).strip(),
                f"Layout/spacing override ({label_desc}) detected; conference style checkers desk-reject vertical-space/line-spread tampering—use legal prose/appendix compression instead.",
            )
    if profile_name == "ml-conference":
        for gm in re.finditer(r"\\usepackage\s*(?:\[[^\]]*\])?\s*\{\s*geometry\s*\}|\\geometry\s*\{", cleaned):
            _emit(
                gm.start(),
                "AW812",
                "ERROR",
                gm.group(0).strip(),
                "Explicit `geometry` margin override under `ml-conference` profile risks automatic formatting desk-rejection.",
            )

    # Check unresolved `??` / `[?]` outside math/URLs and URL shorteners
    prose_no_urls = re.sub(r"\\(?:url|href)\s*\{[^{}]*\}", " ", main_body)
    for qm in re.finditer(r"(?<![?A-Za-z])\?\?(?![?A-Za-z])|\[\s*\?\s*\]", prose_no_urls):
        _emit(
            qm.start(),
            "AW813",
            "ERROR",
            qm.group(0),
            "Unresolved LaTeX reference/citation marker (`??` or `[?]`) detected in manuscript text.",
        )
    for sm_url in _URL_SHORTENER_RE.finditer(cleaned):
        _emit(
            sm_url.start(),
            "AW813",
            "ERROR",
            sm_url.group(0),
            "Opaque URL shortener detected; double-blind submission rules forbid shortened external links.",
        )

    if profile_name == "ml-conference" and not _FINAL_CAMERA_READY_CUE_RE.search(cleaned):
        for rm in _NON_ANON_REPO_RE.finditer(main_body):
            _emit(
                rm.start(),
                "AW814",
                "WARNING",
                rm.group(0),
                "Non-anonymous GitHub/GitLab/HuggingFace URL in double-blind `ml-conference` main text; use `anonymous.4open.science` or supplementary zip upload unless preparing camera-ready/preprint.",
            )

    # --- AW815: Related Work Author-by-Author Laundry-List Detector ---
    rw_m = re.search(
        r"\\(?:section|subsection)\*?\s*\{[^{}]*(?:related\s+work|prior\s+work|literature\s+review)[^{}]*\}(.*?)(?=\\section\*?\s*\{|\\appendix\b|\Z)",
        main_body,
        re.I | re.S,
    )
    if rw_m:
        rw_body = rw_m.group(1)
        lead_cite_re = re.compile(r"^\s*(?:\\citet|\\textcite|[A-Z][A-Za-z\-]+\s+et\s+al\.)")
        rw_sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", " ".join(rw_body.split())) if len(s.split()) >= 6]
        s_run = 0
        max_s_run = 0
        for s in rw_sents:
            if lead_cite_re.search(s):
                s_run += 1
                max_s_run = max(max_s_run, s_run)
            else:
                s_run = 0
        if max_s_run >= 4:
            _emit(
                rw_m.start(),
                "AW815",
                "REVIEW",
                f"{max_s_run} consecutive author-led sentences",
                "Related Work lists >=4 consecutive author-led sentences ('A did X. B did Y. C did Z.'); group prior work by Assumption/Mechanism School and state the regime boundary of each school.",
            )

    # --- AW816: Filler `"We conduct extensive experiments"` Contribution Bullet ---
    for fm_exp in re.finditer(
        r"\\item\s*(?:Finally,?\s*)?we\s+(?:conduct|perform|carry\s+out)\s+(?:extensive|comprehensive)\s+experiments[^.\n]*\.",
        main_body,
        re.I,
    ):
        if not _FORWARD_ANCHOR_RE.search(fm_exp.group(0)):
            _emit(
                fm_exp.start(),
                "AW816",
                "REVIEW",
                fm_exp.group(0).strip()[:70],
                "Filler contribution bullet ('We conduct extensive experiments...') wastes a primary contribution slot; state the sharpest quantitative empirical finding anchored to `Table~\\ref` / `\\Cref`.",
            )

    # --- AW817: Observational Causal-Verb Overclaim Without Identification Design ---
    has_causal_id_design = bool(
        re.search(
            r"\b(?:randomized\s+(?:controlled|experiment|trial|assignment)|difference[- ]in[- ]differences|"
            r"instrumental\s+variables?|two[- ]stage\s+least\s+squares|regression\s+discontinuity|"
            r"potential\s+outcomes|do[- ]calculus|propensity\s+score|double\s+machine\s+learning)\b",
            cleaned,
            re.I,
        )
        or re.search(r"\b(?:RCT|DiD|DID|2SLS|RDD|DML)\b", cleaned)
    )
    has_obs_only = bool(re.search(r"\b(?:observational\s+(?:data|study|cohort)|cross[- ]sectional\s+survey)\b", main_body, re.I)) and not has_causal_id_design
    if has_obs_only:
        neg_pat = re.compile(
            r"\b(?:not|no|cannot|can\s+not|never|neither|without|unable\s+to|fail(?:s|ed)?\s+to|do(?:es|id)?\s+not|rather\s+than\s+causal|non[- ]?causal)\b",
            re.I,
        )
        causal_pat = re.compile(
            r"\b(?:causally\s+(?:drives?|improves?|reduces?|increases?)|causal\s+effect\s+of|proves?\s+that\s+[A-Za-z0-9_ -]{2,30}\s+causes?)\b",
            re.I,
        )
        for sent_m in re.finditer(r"[^.!?\n]+[.!?]?", main_body):
            s_txt = sent_m.group(0)
            cm_over = causal_pat.search(s_txt)
            clause_pre = re.split(r"[,;:]", s_txt[: cm_over.start()])[-1][-40:] if cm_over else ""
            if cm_over and not neg_pat.search(clause_pre):
                _emit(
                    sent_m.start() + cm_over.start(),
                    "AW817",
                    "WARNING",
                    cm_over.group(0),
                    "Manuscript describes observational/cross-sectional data without a causal identification design, yet asserts causal language; report associative/predictive estimands accurately.",
                )
                break

    return findings
