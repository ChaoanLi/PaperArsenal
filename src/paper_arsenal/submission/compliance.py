"""L5 Submission Compliance Preflight, Portal Abstract Sync, & 5-Step Legal Page-Squeeze Planner.

Inspired by `zch6a/submit-check`, `ChkTeX`, and 2026 official submission handbooks for
ICML, NeurIPS, ICLR, CVPR, AoS, JASA, Biometrika, Management Science, and Operations Research.
"""
from __future__ import annotations

import re
from typing import Any

from paper_arsenal.canon.tex_fingerprint import strip_tex_comments_and_conditionals
from paper_arsenal.gates import GateResult
from paper_arsenal.submission.levers import get_venue_policy

_SPACING_HACKS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("negative_vspace", re.compile(r"\\vspace\*?\s*\{\s*-\s*\d")),
    ("negative_vskip", re.compile(r"\\vskip\s*-\s*\d")),
    ("baselinestretch", re.compile(r"\\renewcommand\s*\{\s*\\baselinestretch\s*\}")),
    ("linespread", re.compile(r"\\linespread\s*\{")),
    ("enlargethispage", re.compile(r"\\enlargethispage\*?\s*\{")),
    (
        "float_or_page_setlength",
        re.compile(
            r"\\(?:setlength|addtolength)\s*\{\s*\\(?:textfloatsep|floatsep|intextsep|abovedisplayskip|belowdisplayskip|textwidth|textheight|columnsep)\s*\}"
        ),
    ),
)
_SHORTENER_RE = re.compile(r"https?://(?:bit\.ly|tinyurl\.com|goo\.gl|t\.co|ow\.ly)/[A-Za-z0-9_-]+", re.I)
_NON_ANON_REPO_RE = re.compile(
    r"https?://(?:www\.)?(?:github\.com|gitlab\.com|huggingface\.co)/(?!anonymous\b)[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",
    re.I,
)
_RAW_LATEX_IN_PORTAL_RE = re.compile(r"\\(?:textbf|emph|textit|cite[A-Za-z*]*|ref|Cref|Theta|Omega|sqrt|frac)\b|\$[^$]+\$")


def audit_submission_compliance(
    tex_source: str,
    venue: str,
    portal_plain_abstract: str = "",
    is_camera_ready: bool = False,
    ai_assisted: bool = False,
    ai_disclosure_text: str = "",
) -> GateResult:
    """Run L5 pre-submission formatting, anonymity, required-section, AI-disclosure, and portal-abstract parity checks."""
    policy = get_venue_policy(venue)
    if policy.venue == "unknown":
        return GateResult(
            "submission_compliance",
            "BLOCKED",
            summary=f"Unrecognized target venue {venue!r}; register explicit venue policy instead of guessing.",
        )

    cleaned = strip_tex_comments_and_conditionals(tex_source)
    violations: list[str] = []
    warnings: list[str] = []

    is_conf = policy.venue in {"icml", "neurips", "iclr", "cvpr", "aistats", "acl"}
    for name, pat in _SPACING_HACKS:
        hits = pat.findall(cleaned)
        if hits:
            msg = f"Layout spacing override `{name}` ({len(hits)}x)"
            if is_conf:
                violations.append(msg)
            else:
                warnings.append(msg)

    if is_conf and re.search(r"\\usepackage\s*(?:\[[^\]]*\])?\s*\{\s*geometry\s*\}|\\geometry\s*\{", cleaned):
        violations.append("Explicit `geometry` margin override in conference submission")

    prose_no_url = re.sub(r"\\(?:url|href)\s*\{[^{}]*\}", " ", cleaned)
    if re.search(r"(?<![?A-Za-z])\?\?(?![?A-Za-z])|\[\s*\?\s*\]", prose_no_url):
        violations.append("Unresolved `??` or `[?]` reference/citation marker")

    for sh in _SHORTENER_RE.findall(cleaned):
        violations.append(f"Forbidden opaque URL shortener: {sh}")

    if policy.double_blind and not is_camera_ready:
        m_bib = re.search(r"\\bibliography\b|\\begin\s*\{\s*thebibliography\s*\}", cleaned, re.I)
        non_bib_txt = cleaned[: m_bib.start()] if m_bib else cleaned
        for rp in _NON_ANON_REPO_RE.findall(non_bib_txt):
            violations.append(f"Non-anonymous repository URL in double-blind submission (main body or appendix): {rp}")
        if re.search(r"\\section\*?\s*\{\s*acknowledg", non_bib_txt, re.I):
            violations.append("Unmasked `Acknowledgments` section present in double-blind build")

    # Mandatory venue-specific sections & AI-assistance verification statement
    if policy.venue == "acl":
        warnings.append("ARR baseline only. Verify the target cycle at https://aclrollingreview.org/authorchecklist")
        if not re.search(r"\\section\*?\s*\{\s*Limitations\s*\}", cleaned, re.I):
            violations.append("Missing ARR Limitations section")
    if policy.venue == "icml" and not re.search(r"\bimpact\s+statement\b", cleaned, re.I):
        violations.append("Missing mandatory ICML `Impact Statement` section before references")
    if policy.venue == "neurips" and not re.search(r"\bneurips\s+paper\s+checklist\b|\\begin\s*\{\s*checklist\s*\}", cleaned, re.I):
        violations.append("Missing mandatory `NeurIPS Paper Checklist`")

    if ai_assisted:
        combined_disc = f"{cleaned}\n{ai_disclosure_text}"
        if not re.search(
            r"\b(?:AI[- ]assist\w*|large\s+language\s+model\w*|LLM[- ]assist\w*|generative\s+AI|coding\s+assistant|AI\s+usage\s+disclosure)\b",
            combined_disc,
            re.I,
        ):
            violations.append(
                f"Missing mandatory AI-assistance verification disclosure for `{policy.venue}` (`ai_assisted=True`; compile from `audit_log.md`)."
            )

    # Portal plain-text abstract check (OpenReview / arXiv form field)
    if portal_plain_abstract.strip():
        if _RAW_LATEX_IN_PORTAL_RE.search(portal_plain_abstract):
            violations.append("OpenReview/arXiv plain-text abstract field still contains raw LaTeX macros or `$...$` math")

    status = "FAIL" if violations else "PASS"
    return GateResult(
        gate_name="submission_compliance",
        status=status,
        summary=(
            f"L5 compliance passed for `{policy.venue}` ({len(warnings)} advisory note(s))."
            if status == "PASS"
            else f"L5 compliance failed for `{policy.venue}` with {len(violations)} desk-reject/policy violation(s)."
        ),
        evidence={
            "venue": policy.venue,
            "double_blind": policy.double_blind,
            "ai_assisted": ai_assisted,
            "violations": violations,
            "warnings": warnings,
        },
        remediation="Use `plan_legal_page_squeeze` instead of negative `\\vspace`/`\\linespread`, mask identifying links, include required venue sections, and attach `audit_log.md` AI disclosure when AI-assisted.",
    )


def plan_legal_page_squeeze(tex_source: str, venue: str = "icml") -> list[dict[str, Any]]:
    """Propose ordered, style-compliant page-budget reductions (zero `\\vspace` or assumption deletion!)."""
    cleaned = strip_tex_comments_and_conditionals(tex_source)
    policy = get_venue_policy(venue)
    steps: list[dict[str, Any]] = []

    meta_previews = len(
        re.findall(r"\bin\s+this\s+(?:sub)?section,?\s+we\s+(?:will\s+)?(?:present|introduce|discuss|describe)\b", cleaned, re.I)
    )
    steps.append(
        {
            "step": 1,
            "action": "Trim 1-3 word widow lines at paragraph endings & remove section-preview meta-narration",
            "detected_candidates": meta_previews,
            "frozen_invariants": "Preserves 100% of claims, citations, numbers, and theorem statements.",
        }
    )

    m_app = re.search(r"\\appendix\b", cleaned, re.I)
    main_part = cleaned[: m_app.start()] if m_app else cleaned
    main_proofs = len(re.findall(r"\\begin\s*\{\s*proof\b", main_part, re.I))
    allow_proof_defer = not (policy.venue == "operations-research" and "Focused Technical" in policy.rebuttal_format_note)
    if allow_proof_defer:
        steps.append(
            {
                "step": 2,
                "action": "Defer technical lemma proofs to Appendix via `thmtools` `\\begin{restatable}`, keeping a 2-sentence proof sketch + `\\Cref` in main body",
                "detected_candidates": main_proofs,
                "frozen_invariants": "Single-source `restatable` macro guarantees zero main-vs-appendix statement drift.",
            }
        )

    steps.append(
        {
            "step": 3,
            "action": "Render multi-panel figures at exact `1:1` column width (`3.25 in` single-col / `6.75 in` double-col) and tighten verbose captions down to 1 takeaway sentence",
            "detected_candidates": len(re.findall(r"\\begin\s*\{\s*figure\*?\s*\}", main_part, re.I)),
            "frozen_invariants": "Forbidden: `\\resizebox` on tables, negative `\\vspace`, `\\linespread`, or `\\small` around body prose.",
        }
    )
    return steps
