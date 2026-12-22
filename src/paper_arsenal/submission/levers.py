"""Versioned venue policies, abstract/contribution/scope diagnostics, reviewer routing, and pre-staged rebuttal bank."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
from typing import Any


@dataclass
class VenueSubmissionPolicy:
    venue: str
    policy_year: int
    double_blind: bool
    rebuttal_allows_new_experiments: bool
    rebuttal_format_note: str
    routing_mechanism: str
    preferred_code_trust_artifact: str


VENUE_POLICIES_2026: dict[str, VenueSubmissionPolicy] = {
    # ARR baseline only. Do not infer rules for an unverified future conference cycle.
    "acl": VenueSubmissionPolicy(
        "acl", 2026, True, False,
        "Verify cycle-specific response rules before planning additional experiments.",
        "ACL Rolling Review. Verify the target cycle and track separately.",
        "Anonymous evaluation scripts and data provenance.",
    ),
    "icml": VenueSubmissionPolicy(
        "icml",
        2026,
        True,
        True,
        "Text rebuttal (~5,000 chars); keep warm checkpoints ready for fast baseline/ablation requests.",
        "OpenReview + TPMS + ICML contribution-type tags (Theory / Method / Application).",
        "pip package + uv.lock (+ Triton/CUDA benchmark if claiming speed).",
    ),
    "neurips": VenueSubmissionPolicy(
        "neurips",
        2026,
        True,
        True,
        "Author-reviewer discussion window + mandatory NeurIPS Paper Checklist.",
        "OpenReview + SPECTER2 + subject areas.",
        "pip package + uv.lock + deterministic reproduction script.",
    ),
    "iclr": VenueSubmissionPolicy(
        "iclr",
        2026,
        True,
        True,
        "Public OpenReview multi-turn discussion & revision window; warm ablations can update manuscript PDF directly.",
        "OpenReview + SPECTER2 + primary/secondary keywords.",
        "pip package + uv.lock + clean public-review-ready benchmarks.",
    ),
    "cvpr": VenueSubmissionPolicy(
        "cvpr",
        2026,
        True,
        False,
        "1-page PDF rebuttal; unrequested new experimental results discouraged -> pre-inoculate anticipated objections in Appendix before initial submission!",
        "OpenReview + CVF subject areas.",
        "Pretrained weights + zero-GPU interactive Gradio / HF Spaces demo.",
    ),
    "jasa": VenueSubmissionPolicy(
        "jasa",
        2026,
        True,
        True,
        "Full journal Revise & Resubmit (point-by-point response letter + latexdiff + JASA AER reproducibility form).",
        "Explicit section choice (`Theory & Methods` vs `Applications & Case Studies`) + AE/referee nominations.",
        "R package (`Rcpp` core) + vignette reproducing main simulation & real-data tables.",
    ),
    "aos": VenueSubmissionPolicy(
        "aos",
        2026,
        False,
        True,
        "Full journal R&R focused on mathematical sharpness, proof completeness, and minimax optimality.",
        "IMS editorial board routing via MSC2020 subject classifications & foundational lineage.",
        "Clean self-contained proofs + minimal R/Python simulation supplement.",
    ),
    "management-science": VenueSubmissionPolicy(
        "management-science",
        2026,
        True,
        True,
        "INFORMS journal R&R + Code & Data Disclosure policy.",
        "Department Editor (DE) selection + 3 nominated AEs + up to 5 conflict-free referees.",
        "Python (`SciPy`/`CVXPY`/`HiGHS`) or Julia (`JuMP` + `HiGHS`) equal-time-limit benchmark harness.",
    ),
    "operations-research": VenueSubmissionPolicy(
        "operations-research",
        2026,
        True,
        True,
        "INFORMS soft double-anonymous R&R (Regular <=30pp; Focused Technical <=20pp keeps proofs in main text, not e-companion).",
        "Area Editor routing + methodological & operational contribution framing.",
        "Julia (`JuMP`) or Python/C++ solver instances in standard MPS/LP format.",
    ),
    "biometrika": VenueSubmissionPolicy(
        "biometrika",
        2026,
        False,
        True,
        "Journal R&R (Regular <20pp; Miscellanea <=8pp; technical derivations in separate Supplementary PDF).",
        "Editorial board statistical theory & methodology routing.",
        "R or Python reproducible simulation & data package.",
    ),
    "jrssb": VenueSubmissionPolicy(
        "jrssb",
        2026,
        False,
        True,
        "RSS Series B methodological R&R with formal proofs and substantive statistical motivation.",
        "RSS Series B Associate Editor routing.",
        "R/C++ or Python reproducible supplement.",
    ),
    "siam-juq": VenueSubmissionPolicy(
        "siam-juq",
        2026,
        False,
        True,
        "SIAM/ASA JUQ R&R bridging mathematical UQ theory and computational physics/surrogate experiments.",
        "SIAM/ASA joint editorial board routing.",
        "Python/Julia/C++ reproducible PDE & surrogate benchmark suite.",
    ),
    "bernoulli": VenueSubmissionPolicy(
        "bernoulli",
        2026,
        False,
        True,
        "Bernoulli mathematical statistics & probability R&R.",
        "IMS/Bernoulli Society AE routing.",
        "Complete self-contained mathematical proofs + optional simulation code.",
    ),
    "jmlr": VenueSubmissionPolicy(
        "jmlr",
        2026,
        False,
        True,
        "Long-form JMLR R&R (no hard page cap, zero decorative padding; optional MLOSS open-source track).",
        "JMLR Action Editor routing.",
        "Clean open-source Python/C++ library with unit tests.",
    ),
    "aistats": VenueSubmissionPolicy(
        "aistats",
        2026,
        True,
        True,
        "AISTATS 8-page double-blind conference submission + text rebuttal window.",
        "OpenReview + TPMS statistical-ML matching.",
        "pip package + uv.lock + multi-seed exact uncertainty intervals.",
    ),
    "technometrics": VenueSubmissionPolicy(
        "technometrics",
        2026,
        True,
        True,
        "Double-blind ASA/ASQ journal R&R requiring real physical/engineering case-study validation.",
        "Editor/AE routing in industrial & physical-science statistics.",
        "R or Python package reproducing case study and Monte Carlo tables.",
    ),
}

_VENUE_ALIASES: dict[str, str] = {
    "ms": "management-science",
    "mnsc": "management-science",
    "or": "operations-research",
    "opre": "operations-research",
    "jrss-b": "jrssb",
    "juq": "siam-juq",
    "siam-asa-juq": "siam-juq",
    "asa-siam-juq": "siam-juq",
    "annals-of-statistics": "aos",
    "emnlp": "acl",
    "naacl": "acl",
    "eacl": "acl",
}


def get_venue_policy(venue: str) -> VenueSubmissionPolicy:
    slug = re.sub(r"[^a-z0-9]+", "-", venue.strip().lower()).strip("-")
    slug = _VENUE_ALIASES.get(slug, slug)
    if slug.startswith("jasa"):
        slug = "jasa"
    if slug in VENUE_POLICIES_2026:
        return VENUE_POLICIES_2026[slug]
    return VenueSubmissionPolicy(
        "unknown",
        2026,
        True,
        True,
        f"Unrecognized venue {venue!r}; verify official call for papers before submission.",
        "Verify official submission portal.",
        "Reproducible source code & locked environment.",
    )


def diagnose_abstract_and_champion_kit(tex_text: str) -> dict[str, Any]:
    """Acceptance diagnostic: 4-beat abstract check, 3-site Champion echo, anchored non-filler contributions, & measured scope."""
    clean = re.sub(r"(?<!\\)%.*", "", tex_text)
    abs_m = re.search(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", clean, flags=re.DOTALL)
    abstract = " ".join((abs_m.group(1) if abs_m else "").split())
    abs_words = len(abstract.split())

    # 1. 4-Beat Abstract structural verification:
    # Beat 1: Practical failure / pain scenario; Beat 2: Deep math/mechanism root cause;
    # Beat 3: Our core mechanism/estimator; Beat 4: Grounded quantitative payoff.
    beat1_pain = bool(re.search(r"\b(?:degrade|fail|collapse|break|suffer|inflated|invalid|vulnerable|bottleneck|challenge|limitation|existing|conventional|classical)\b", abstract, re.I))
    beat2_root = bool(re.search(r"\b(?:because|due\s+to|stem(?:s|ming)\s+from|root\s+cause|coupling|bias|variance|dependence|non[- ]?exchangeab|rank|curvature|identifiab|correlation|mechanism)\b", abstract, re.I))
    beat3_move = bool(re.search(r"\b(?:we\s+(?:propose|introduce|develop|construct|derive|design)|our\s+(?:estimator|method|test|algorithm|framework))\b", abstract, re.I))
    beat4_gain = bool(
        re.search(
            r"(?:\b\d+(?:\.\d+)?\s*(?:\\%|%)|\b\d+(?:\.\d+)?\s*(?:x|times|fold)\b|\b(?:minimax|logarithmic|linear|sublinear|tight|valid\s+coverage|type-I\s+error)\b)",
            abstract,
            re.I,
        )
    )
    missing_beats = [
        name
        for name, ok in (
            ("beat1_failure_scenario", beat1_pain),
            ("beat2_root_mechanism", beat2_root),
            ("beat3_our_move", beat3_move),
            ("beat4_grounded_payoff", beat4_gain),
        )
        if not ok
    ]

    pct_claims = re.findall(r"\b\d+(?:\.\d+)?\s*(?:\\%|%)", abstract)
    has_comparison_anchor = bool(re.search(r"\b(?:over|compared to|relative to|against|vs\.?|power|coverage|accuracy|error)\b", abstract, re.I))

    # 2. Isolate Contribution bullets in main text (excluding \appendix!) & detect filler "extensive experiments" bullet
    main_only = re.split(r"\\appendix\b|\\begin\s*\{\s*appendix\s*\}", clean, maxsplit=1, flags=re.I)[0]
    m_contrib = re.search(
        r"(?:\\(?:subsection|subsubsection|paragraph)\*?\s*\{[^{}]*contribut[^{}]*\}|"
        r"\\(?:textbf|emph)\s*\{[^{}]{0,35}contribut[^{}]{0,25}\}|"
        r"\bour\s+(?:main\s+|key\s+|primary\s+)?contributions?\s+(?:are|include|can\s+be))(.*?)(?=\\section\*?\s*\{|\Z)",
        main_only,
        flags=re.I | re.S,
    )
    if m_contrib:
        contrib_scope = m_contrib.group(1)
    else:
        items_in_main = re.findall(r"\\item\b[^\n]*(?:\n(?!\\item\b|\\end\{)[^\n]*)*", main_only)
        contrib_scope = "\n".join(items_in_main)

    contrib_anchors = re.findall(
        r"(?:\\(?:Cref|cref|autoref|ref|eqref)\s*\{[^{}]+\}|"
        r"\b(?:Theorem|Proposition|Lemma|Corollary|Figure|Fig\.|Table|Section|Sec\.|Algorithm)\s*(?:\d+|\\ref))",
        contrib_scope,
    )
    filler_experiment_bullets = re.findall(
        r"\\item\s*(?:Finally,?\s*)?we\s+(?:conduct|perform|carry\s+out)\s+(?:extensive|comprehensive)\s+experiments[^.\n]*\.",
        contrib_scope,
        flags=re.I,
    )

    # 3. 3-Site Champion Core-Claim Echo across Abstract, Introduction tail, and Conclusion
    intro_m = re.search(r"\\section\*?\s*\{[^{}]*intro[^{}]*\}(.*?)(?=\\section\*?\s*\{|\Z)", main_only, re.I | re.S)
    concl_m = re.search(r"\\section\*?\s*\{[^{}]*(?:conclu|discuss)[^{}]*\}(.*?)(?=\\section\*?\s*\{|\Z)", main_only, re.I | re.S)
    intro_txt = intro_m.group(1) if intro_m else ""
    concl_txt = concl_m.group(1) if concl_m else ""
    stop_toks = {"this", "that", "with", "from", "under", "over", "into", "their", "these", "paper", "work", "method", "results", "show", "propose"}
    abs_terms = {w for w in re.findall(r"[a-z]{5,}", abstract.lower()) if w not in stop_toks}
    intro_terms = {w for w in re.findall(r"[a-z]{5,}", intro_txt[-1800:].lower()) if w not in stop_toks}
    concl_terms = {w for w in re.findall(r"[a-z]{5,}", concl_txt.lower()) if w not in stop_toks}
    shared_three_site = sorted(abs_terms & intro_terms & concl_terms)
    three_site_echo_ok = len(shared_three_site) >= 2 if (abstract and intro_txt and concl_txt) else False

    # 4. Fake-humble limitations vs measured quantitative scope boundaries
    fake_limitations = re.findall(
        r"([^.\n]*\b(?:requires? (?:a )?gpu|leave (?:all |this )?to future work)\b[^.\n]*\.)",
        clean,
        flags=re.IGNORECASE,
    )
    has_measured_boundary = bool(
        re.search(
            r"(?:limitation|scope|boundary|degrade|break).*?(?:<\s*\d|>\s*\d|\\le|\\ge|\bFigure\s*\\ref|\bTable\s*\\ref|\\Cref\{)",
            clean,
            re.I | re.S,
        )
    )

    suggestions: list[str] = []
    if abs_words > 250:
        suggestions.append(f"Abstract is {abs_words} words (>250); tighten to 4 crisp moves (pain point, root mechanism, our move, grounded result).")
    if missing_beats:
        suggestions.append(f"Abstract is missing structural beat(s): {', '.join(missing_beats)}.")
    if pct_claims and not has_comparison_anchor:
        suggestions.append("Abstract reports percentage gain without naming the comparison baseline/denominator.")
    if len(contrib_anchors) < 2:
        suggestions.append("Anchor contribution items directly to checkable locations (e.g. `Theorem 2, Figure 3`) to arm your Champion reviewer.")
    if filler_experiment_bullets:
        suggestions.append("Replace generic filler bullet (`We conduct extensive experiments...`) with the sharpest empirical finding + Table/Figure anchor.")
    if abstract and intro_txt and concl_txt and not three_site_echo_ok:
        suggestions.append("Echo the exact core contribution terms across Abstract, Introduction ending, and Conclusion so your Champion reviewer quotes your framing.")
    if fake_limitations or not has_measured_boundary:
        suggestions.append("State limitations as measured quantitative boundaries (e.g. sample/SNR threshold in Figure/Table) rather than fake-humble disclaimers.")

    return {
        "abstract_word_count": abs_words,
        "abstract_four_beats": {"missing_beats": missing_beats, "all_four_present": len(missing_beats) == 0},
        "three_site_champion_echo_ok": three_site_echo_ok,
        "shared_champion_terms": shared_three_site[:8],
        "evidence_anchors_found": len(contrib_anchors),
        "filler_experiment_bullets": [" ".join(b.split()) for b in filler_experiment_bullets],
        "fake_humble_limitations": [" ".join(x.split()) for x in fake_limitations],
        "has_measured_quantitative_boundary": has_measured_boundary,
        "advisory_suggestions": suggestions,
        "advisory_only": True,
    }


def audit_double_blind_self_citation_and_routing(
    bib_entries: list[dict[str, str]],
    target_venue: str,
    keywords: list[str] | None = None,
) -> dict[str, Any]:
    """Detect double-blind author-cluster leaks in `.bib` and provide AE/AC keyword routing diagnostics."""
    policy = get_venue_policy(target_venue)
    surname_counts: Counter[str] = Counter()
    for e in bib_entries:
        authors_raw = e.get("author", "")
        seen_in_work: set[str] = set()
        for person in authors_raw.split(" and "):
            p_clean = person.strip()
            if not p_clean or p_clean.lower() == "others":
                continue
            surname = p_clean.split(",")[0].strip() if "," in p_clean else p_clean.split()[-1].strip()
            if len(surname) >= 2:
                seen_in_work.add(surname)
        for surname in seen_in_work:
            surname_counts[surname] += 1

    total_refs = max(1, len(bib_entries))
    dominant_clusters: list[dict[str, Any]] = []
    for surname, cnt in surname_counts.most_common(5):
        share = cnt / total_refs
        if policy.double_blind and cnt >= 4 and share >= 0.25:
            dominant_clusters.append(
                {
                    "author_surname": surname,
                    "citation_count": cnt,
                    "share_of_bib": round(share, 3),
                    "risk": "High double-blind identity leak signal (>=4 citations & >=25% of bibliography).",
                }
            )

    kws = [k.strip() for k in (keywords or []) if k.strip()]
    too_generic = [k for k in kws if k.lower() in {"machine learning", "deep learning", "artificial intelligence", "statistics", "optimization"}]

    return {
        "venue": policy.venue,
        "double_blind": policy.double_blind,
        "routing_mechanism": policy.routing_mechanism,
        "double_blind_cluster_warnings": dominant_clusters,
        "overly_broad_routing_keywords": too_generic,
        "preferred_trust_interface": policy.preferred_code_trust_artifact,
    }


def build_rebuttal_bank_plan(
    venue: str,
    domain: str = "stats",  # "ml" | "cv" | "stats" | "or" | "math"
    custom_concerns: list[str] | None = None,
    tex_text: str = "",
) -> dict[str, Any]:
    """Build a venue-rule-aware & manuscript-specific Pre-Staged Rebuttal & Inoculation Ledger."""
    policy = get_venue_policy(venue)
    defaults_by_domain = {
        "ml": [
            "Equal hyperparameter tuning budget parity across baselines",
            "Multi-seed variance and paired statistical significance",
            "Wall-clock runtime & memory overhead table",
        ],
        "cv": [
            "Failure-case visual gallery and occlusion/scale breakdown",
            "FLOPs, parameter count, and inference latency parity",
        ],
        "stats": [
            "Finite-sample performance under model misspecification / heavy-tailed errors",
            "Sensitivity to tuning/bandwidth parameter choice",
            "Classical non-ML statistical competitor comparison + real-data case study",
        ],
        "or": [
            "Optimality gap & scaling curve under identical open-source solver (`HiGHS`/`SciPy`) thread and walltime caps",
            "Sensitivity of managerial prescription to cost/demand misspecification",
        ],
        "math": [
            "Sharpness counterexample showing each principal assumption cannot be dropped",
            "Exact delta vs prior Mathlib / classical textbook results",
        ],
    }
    manuscript_concerns: list[str] = []
    if tex_text.strip():
        clean_t = re.sub(r"(?<!\\)%.*", "", tex_text)
        for idx_a, am in enumerate(re.finditer(r"\\begin\{assumption\*?\}(?:\[([^\]]*)\])?(.*?)\\end\{assumption\*?\}", clean_t, re.I | re.S), start=1):
            a_title = (am.group(1) or f"Assumption {idx_a}").strip()
            a_snippet = " ".join(re.sub(r"\\label\{[^{}]*\}", "", am.group(2)).split())[:90]
            manuscript_concerns.append(f"Stress-test violation / relaxation of `{a_title}` ({a_snippet})")
        for c_key in sorted(set(re.findall(r"\\cite[A-Za-z*]*\{([^{},]+)\}", clean_t)))[:3]:
            manuscript_concerns.append(f"Direct matched-budget head-to-head sensitivity vs cited baseline `{c_key.strip()}`")

    concerns = manuscript_concerns + list(defaults_by_domain.get(domain.lower(), defaults_by_domain["stats"])) + list(custom_concerns or [])
    default_placement = (
        "inoculate_in_appendix_before_submission"
        if not policy.rebuttal_allows_new_experiments
        else "pre_run_and_hold_in_warm_rebuttal_bank"
    )
    entries = [
        {
            "concern_id": f"RB-{i:02d}",
            "objection": c,
            "source": "manuscript_extracted" if i <= len(manuscript_concerns) else "domain_canonical",
            "placement_strategy": default_placement,
            "status": "planned",
        }
        for i, c in enumerate(concerns, start=1)
    ]
    return {
        "venue": policy.venue,
        "policy_year": policy.policy_year,
        "rebuttal_allows_new_experiments": policy.rebuttal_allows_new_experiments,
        "rebuttal_format_note": policy.rebuttal_format_note,
        "manuscript_specific_count": len(manuscript_concerns),
        "concerns": entries,
    }


def build_routing_and_nomination_pack(
    *,
    venue: str,
    tex_text: str,
    bib_entries: list[dict[str, str]],
    paper_authors: list[str] | None = None,
    coi_surnames_or_institutions: list[str] | None = None,
) -> dict[str, Any]:
    """Recommend venue contribution/track routing (`ICML` tags, `JASA` T&M vs ACS, `MS` DE+3AE+5Ref) with COI filtering."""
    policy = get_venue_policy(venue)
    clean = re.sub(r"(?<!\\)%.*", "", tex_text)
    has_theorems = len(re.findall(r"\\begin\{(?:theorem|proposition|lemma)\*?\}", clean, re.I)) >= 2
    has_real_case = bool(re.search(r"\b(?:case\s+stud|real[- ]data|application\s+to|clinical|empiric\s+application)\b", clean, re.I))

    if policy.venue == "icml":
        track_rec = "Primary Tag: Theory + Methodology" if has_theorems else "Primary Tag: Applications / Empirical Benchmarks"
        req_counts = {"DE": 0, "AE": 0, "Reviewers": 0}
    elif policy.venue == "jasa":
        track_rec = (
            "JASA Theory & Methods (T&M)"
            if (has_theorems and not re.search(r"substantive\s+scientific\s+case\s+study", clean, re.I))
            else "JASA Applications & Case Studies (ACS)"
        )
        req_counts = {"DE": 0, "AE": 2, "Reviewers": 4}
    elif policy.venue in {"management-science", "operations-research"}:
        track_rec = "Data Science / Stochastic Models & Optimization Department"
        req_counts = {"DE": 1, "AE": 3, "Reviewers": 5}
    else:
        track_rec = f"{policy.venue.upper()} Main Track"
        req_counts = {"DE": 0, "AE": 2, "Reviewers": 4}

    # Build COI surname & institution blocklists from manuscript authors + declared COI list + co-authors in `.bib`!
    author_only_surnames: set[str] = set()
    blocked_surnames: set[str] = set()
    blocked_inst_phrases: list[str] = []
    for a in list(paper_authors or []):
        tok = a.split(",")[0].strip().lower() if "," in a else (a.split()[-1].strip().lower() if a.strip() else "")
        if tok:
            author_only_surnames.add(tok)
            blocked_surnames.add(tok)
    for item in list(coi_surnames_or_institutions or []):
        s_it = item.strip()
        if not s_it:
            continue
        if any(w in s_it.lower() for w in ("university", "institute", "college", "lab", "research", "corp", "inc")):
            blocked_inst_phrases.append(s_it.lower())
        else:
            tok = s_it.split(",")[0].strip().lower() if "," in s_it else s_it.split()[-1].strip().lower()
            if tok:
                author_only_surnames.add(tok)
                blocked_surnames.add(tok)

    # Co-author COI expansion: block every co-author appearing on any `.bib` work co-authored by any `author_only_surnames`!
    if author_only_surnames:
        for e in bib_entries:
            entry_surnames = [
                (p.split(",")[0].strip() if "," in p else p.split()[-1].strip()).lower()
                for p in e.get("author", "").split(" and ")
                if p.strip() and p.strip().lower() != "others"
            ]
            if any(sn in author_only_surnames for sn in entry_surnames):
                blocked_surnames.update(sn for sn in entry_surnames if len(sn) >= 2)

    # Rank candidate referees from recent (>=2018) cited works in `.bib`, excluding all COI surnames & known COI affiliations
    cand_counts: Counter[str] = Counter()
    cand_sample_work: dict[str, str] = {}
    cand_affil_verified: dict[str, bool] = {}
    for e in bib_entries:
        yr = str(e.get("year", ""))[:4]
        if yr.isdigit() and int(yr) < 2018:
            continue
        affil_raw = str(e.get("affiliation") or e.get("institution") or "").strip().lower()
        if affil_raw and any(inst in affil_raw for inst in blocked_inst_phrases):
            continue
        for person in e.get("author", "").split(" and "):
            p_clean = person.strip()
            if not p_clean or p_clean.lower() == "others":
                continue
            sname = (p_clean.split(",")[0].strip() if "," in p_clean else p_clean.split()[-1].strip()).lower()
            if len(sname) < 2 or sname in blocked_surnames:
                continue
            cand_counts[p_clean] += 1
            cand_sample_work.setdefault(p_clean, e.get("title", e.get("key", "")))
            cand_affil_verified[p_clean] = cand_affil_verified.get(p_clean, False) or bool(affil_raw)

    eligible_pool = [
        {
            "name": name,
            "cited_works_in_bib": cnt,
            "anchor_work": cand_sample_work[name],
            "coi_surname_clear": True,
            "affiliation_verified": cand_affil_verified.get(name, False),
            "coi_status": "verified_clear" if cand_affil_verified.get(name, False) else "surname_clear_verify_affiliation_manually",
        }
        for name, cnt in cand_counts.most_common(15)
    ]
    needed_rev = req_counts["Reviewers"]
    nominations = eligible_pool[:needed_rev] if needed_rev > 0 else eligible_pool[:4]

    return {
        "venue": policy.venue,
        "recommended_track_or_tag": track_rec,
        "required_nomination_cardinality": req_counts,
        "coi_blocked_surnames": sorted(blocked_surnames),
        "coi_screened_reviewer_candidates": nominations,
        "cardinality_satisfied": len(eligible_pool) >= needed_rev,
    }


def draft_cover_letter_template(
    title: str,
    venue: str,
    core_claim_one_sentence: str,
    recent_venue_anchors: list[str],
    section_or_department: str = "",
) -> str:
    """Draft a concise routing-aware journal Cover Letter anchored in recent target-journal lineage."""
    anchors_bullet = "\n".join(f"  - {a}" for a in recent_venue_anchors[:3]) or "  - [Insert 2–3 recent target-journal papers extended here]"
    sec_line = f" for consideration in the **{section_or_department}** section/department" if section_or_department else ""
    return "\n".join(
        [
            f"Dear Editor-in-Chief and Editorial Board of *{venue}*,",
            "",
            f"Please find enclosed our manuscript entitled **\"{title}\"**{sec_line}.",
            "",
            f"**Core contribution:** {core_claim_one_sentence}",
            "",
            f"**Direct connection to recent *{venue}* scholarship:**",
            anchors_bullet,
            "",
            "This manuscript is original, is not under consideration elsewhere, and includes a self-contained reproducibility package.",
            "",
            "Sincerely,",
            "The Authors",
            "",
        ]
    )
