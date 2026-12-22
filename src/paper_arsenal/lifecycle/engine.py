"""Five-mode paper lifecycle governance, Reverse-Outline & Crosswalk engine, and Zero-Sunk-Cost Overhaul Gate.

Supreme Governance Principle:
    "Preserve recoverability, scientific truth, and explicit obligations. Challenge everything else."
    (存档赋予大改的自由，比较验证决定大改是否值得保留。)
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import difflib
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
from typing import Any

from paper_arsenal.archive.manager import FoundryArchiveManager


UPSTREAM_CRITICAL_CHECKS: tuple[str, ...] = (
    "U0_discovery_and_scoop_refresh",
    "U1_core_contribution_and_kill_test",
    "U2_claim_to_code_and_uncertainty_provenance",
    "U3_packaging_title_abstract_figure1_portfolio",
    "U4_reverse_outline_and_section_architecture",
    "U5_peer_anchored_prosecutor_duel",
)


LIFECYCLE_POLICIES: dict[str, dict[str, Any]] = {
    "explore": {
        "mode": "explore",
        "label_zh": "纯探索期 (Greenfield & Fast Falsification)",
        "allowed_surgeries": [
            "pivot_research_question",
            "replace_method_or_estimator",
            "change_target_venue_and_tribe",
            "discard_failed_hypotheses_to_graveyard",
            "redesign_experiments_and_theory",
        ],
        "locked_obligations": [
            "empirical_number_provenance_macros",
            "portfolio_trial_counter_M_and_graveyard",
            "one_shot_sealed_holdout",
        ],
        "mandatory_upstream_checks": [
            "U0_discovery_and_scoop_refresh",
            "U1_core_contribution_and_kill_test",
            "U2_claim_to_code_and_uncertainty_provenance",
        ],
        "requires_verified_archive": False,
        "requires_champion_ledger": False,
        "requires_crosswalk": False,
        "forbid_premature_ratchet_lock": True,
        "exit_criteria": "Core claim survives 1-page kill test + >=1 verified tournament route -> transition to `pre_submit_overhaul`.",
    },
    "pre_submit_overhaul": {
        "mode": "pre_submit_overhaul",
        "label_zh": "已成型未投稿 — 先存档后破立大改期 (Zero-Sunk-Cost Pre-Submission Overhaul)",
        "allowed_surgeries": [
            "repackage_direction_and_target_tribe",
            "rewrite_title_and_abstract_from_scratch",
            "reorder_split_merge_or_cut_sections",
            "promote_buried_theorem_or_figure1",
            "redo_or_add_decisive_experiments",
            "switch_target_venue",
        ],
        "locked_obligations": [
            "verified_restorable_v0_archive",
            "scientific_and_numerical_truth",
            "author_protected_spans",
            "anti_slop_specificity_floor",
        ],
        "mandatory_upstream_checks": list(UPSTREAM_CRITICAL_CHECKS),
        "requires_verified_archive": True,
        "requires_champion_ledger": False,
        "requires_crosswalk": True,
        "forbid_premature_ratchet_lock": True,
        "exit_criteria": "Candidate beats (or ties + clarifies) archived v0 under order-swapped comparison gate -> open new Phase-II L0..L5 ratchet epoch.",
    },
    "post_review_rebuttal": {
        "mode": "post_review_rebuttal",
        "label_zh": "投稿后 — 顶会短周期 Author Response / Rebuttal (5-7 Days)",
        "allowed_surgeries": [
            "clarify_misunderstandings_with_existing_anchors",
            "run_fast_surgical_rebuttal_experiments_if_venue_permits",
            "record_camera_ready_revision_promises",
        ],
        "locked_obligations": [
            "submitted_v0_pdf_and_numbering_frozen",
            "venue_character_page_and_anonymity_rules",
            "zero_unverified_promises",
        ],
        "mandatory_upstream_checks": [
            "U2_claim_to_code_and_uncertainty_provenance",
            "U5_peer_anchored_prosecutor_duel",
        ],
        "requires_verified_archive": True,
        "requires_champion_ledger": True,
        "requires_crosswalk": False,
        "forbid_premature_ratchet_lock": False,
        "exit_criteria": "Every factual misreading & high-leverage objection answered within venue character/policy budget + shadow `post_review_relaunch` branch prepared.",
    },
    "post_review_invited_rr": {
        "mode": "post_review_invited_rr",
        "label_zh": "投稿后 — 期刊受邀 Major / Minor R&R (含延续审稿契约的 Reject & Resubmit)",
        "allowed_surgeries": [
            "add_or_redo_major_experiments_and_case_studies",
            "strengthen_or_restructure_proofs_and_sections",
            "sharpen_abstract_and_intro_framing",
            "propose_editor_flagged_title_refinement",
        ],
        "locked_obligations": [
            "verified_restorable_submitted_archive",
            "core_invited_paper_identity",
            "champion_ledger_praised_contributions",
            "100_percent_comment_disposition_and_diff_backed_promise_ledger",
            "deterministic_old_to_new_label_and_number_crosswalk",
        ],
        "mandatory_upstream_checks": list(UPSTREAM_CRITICAL_CHECKS),
        "requires_verified_archive": True,
        "requires_champion_ledger": True,
        "requires_crosswalk": True,
        "forbid_premature_ratchet_lock": False,
        "exit_criteria": "100% AE/Referee items resolved with diff-verified Promise Ledger + intact Champion Ledger + validated Crosswalk + L0..L5 ratchet pass.",
    },
    "post_review_relaunch": {
        "mode": "post_review_relaunch",
        "label_zh": "投稿后 — 被拒带审稿意见重塑包装 / 换刊大改 (Post-Rejection Full Relaunch)",
        "allowed_surgeries": [
            "full_direction_and_tribe_repackaging",
            "brand_new_title_abstract_and_story_arc",
            "complete_section_reorganization_and_cutting_dead_weight",
            "replace_criticized_toy_experiments_with_decisive_benchmarks",
            "switch_venue_and_rebuild_bibliography_tribe_fit",
        ],
        "locked_obligations": [
            "verified_restorable_rejected_archive_and_reviews",
            "every_fatal_referee_flaw_fixed_or_inoculated_in_body",
            "new_venue_resubmission_disclosure_policy",
        ],
        "mandatory_upstream_checks": list(UPSTREAM_CRITICAL_CHECKS),
        "requires_verified_archive": True,
        "requires_champion_ledger": False,
        "requires_crosswalk": True,
        "forbid_premature_ratchet_lock": True,
        "exit_criteria": "All prior fatal rejection causes eliminated + new draft beats archived v0 on new target venue's peer cohort -> Phase-II L0..L5 convergence.",
    },
    "needs_classification": {
        "mode": "needs_classification",
        "label_zh": "待确认决策类别 (Ambiguous Editorial Decision — Safe Diagnostic Hold)",
        "allowed_surgeries": [
            "create_immutable_archive",
            "run_read_only_diagnostics_and_reverse_outline",
        ],
        "locked_obligations": [
            "pause_destructive_or_contract_breaking_rewrites_until_classified",
        ],
        "mandatory_upstream_checks": [
            "U2_claim_to_code_and_uncertainty_provenance",
            "U4_reverse_outline_and_section_architecture",
        ],
        "requires_verified_archive": True,
        "requires_champion_ledger": False,
        "requires_crosswalk": False,
        "forbid_premature_ratchet_lock": True,
        "exit_criteria": "PI confirms whether decision carries `3A` rebuttal, `3B` invited R&R continuity, or `3C` clean relaunch semantics.",
    },
}


def get_lifecycle_policy(mode: str) -> dict[str, Any]:
    key = mode.strip().lower()
    if key not in LIFECYCLE_POLICIES:
        raise ValueError(f"Unknown lifecycle mode {mode!r}; expected one of {sorted(LIFECYCLE_POLICIES)}")
    return dict(LIFECYCLE_POLICIES[key])


# ---------------------------------------------------------------------------
# 1. Mode-Aware Decision Letter Parser, Champion Ledger & Rejection Autopsy
# ---------------------------------------------------------------------------

_ROLE_HEADER_RE = re.compile(
    r"(?m)^(?:#+\s*)?(Editor(?:-in-Chief)?|Associate\s+Editor|Area\s+Chair|Meta[-\s]?Reviewer|AE|AC|"
    r"Reviewer\s*#?\s*[A-Za-z0-9]+|Referee\s*#?\s*[A-Za-z0-9]+)\s*[:\-]?\s*$",
    flags=re.IGNORECASE,
)
_ANCHOR_RE = re.compile(r"\b(?:section|sec\.?|table|tab\.?|figure|fig\.?|theorem|thm\.?|lemma|proposition|assumption|appendix)\s*[A-Z0-9.]+", re.I)
_PRAISE_RE = re.compile(
    r"\b(?:strengths?\s*:|well[- ]written|convincing|impressive|novel|elegant|insightful|rigorous|strong\s+contribution|"
    r"appreciate|clear\s+and\s+compelling|solid\s+theoretical|valuable\s+addition)\b",
    re.I,
)
_AI_SLOP_TITLE_WORDS = {
    "delving", "unleashing", "harnessing", "unlocking", "demystifying", "revolutionizing",
    "synergistic", "holistic", "paradigm-shifting", "seamless", "tapestry",
}


def classify_and_parse_review_decision(letter_text: str, venue: str = "") -> dict[str, Any]:
    """Classify post-review letters into `3A` Rebuttal, `3B` Invited R&R, `3C` Relaunch, or `needs_classification`."""
    text = letter_text.strip()
    low = text.lower()

    # Detect explicit editorial regime signals
    is_rebuttal = bool(
        re.search(
            r"\b(?:author\s+response|rebuttal\s+period|rebuttal\s+window|respond\s+to\s+(?:the\s+)?reviewers\s+within\s+\d+\s+days|"
            r"character\s+limit|openreview\s+discussion\s+phase)\b",
            low,
        )
    )
    has_reject_and_resubmit = bool(re.search(r"\breject\s+and\s+resubmit\b", low))
    has_continuity_contract = bool(
        re.search(
            r"\b(?:point[- ]by[- ]point\s+response|same\s+reviewers|previous\s+manuscript\s+(?:id|number)|"
            r"track(?:ed)?\s+changes|detailing\s+how\s+you\s+have\s+addressed)\b",
            low,
        )
    )
    is_invited_rr = bool(
        re.search(
            r"\b(?:major\s+revisions?|minor\s+revisions?|revise\s+and\s+resubmit|conditional(?:ly)?\s+accept|"
            r"invite\s+you\s+to\s+submit\s+a\s+revised\s+version|submit\s+a\s+revision)\b",
            low,
        )
    )
    is_outright_reject = bool(
        re.search(
            r"\b(?:cannot\s+accept|unable\s+to\s+accept|decline\s+to\s+publish|regret\s+to\s+inform\s+you|"
            r"decision\s*:\s*reject\b|not\s+accepted\s+for\s+presentation|desk[- ]?reject)\b",
            low,
        )
    )

    if is_rebuttal and not is_outright_reject and not is_invited_rr:
        recommended_mode = "post_review_rebuttal"
        decision_class = "conference_author_response"
    elif has_reject_and_resubmit:
        if has_continuity_contract:
            recommended_mode = "post_review_invited_rr"
            decision_class = "contractual_reject_and_resubmit"
        else:
            recommended_mode = "post_review_relaunch"
            decision_class = "non_contractual_reject_and_resubmit"
    elif is_invited_rr and not is_outright_reject:
        recommended_mode = "post_review_invited_rr"
        decision_class = "invited_journal_revision"
    elif is_outright_reject:
        recommended_mode = "post_review_relaunch"
        decision_class = "rejected_free_for_relaunch"
    else:
        recommended_mode = "needs_classification"
        decision_class = "ambiguous_review_bundle"

    # Parse sections WITHOUT dropping pre-header editorial preamble!
    matches = list(_ROLE_HEADER_RE.finditer(text))
    sections_to_parse: list[tuple[str, str]] = []
    editorial_preamble = ""
    if not matches:
        sections_to_parse.append(("Reviewer_Bundle", text))
    else:
        preamble = text[: matches[0].start()].strip()
        if preamble:
            editorial_preamble = preamble
            sections_to_parse.append(("Editor", preamble))
        for idx_m, m in enumerate(matches):
            role_hdr = m.group(1).strip()
            st = m.end()
            en = matches[idx_m + 1].start() if (idx_m + 1) < len(matches) else len(text)
            sections_to_parse.append((role_hdr, text[st:en]))

    items: list[dict[str, Any]] = []
    champion_ledger: list[dict[str, Any]] = []
    item_seq = 0

    for role_hdr, body_txt in sections_to_parse:
        lh = role_hdr.lower()
        if "associate" in lh or "area chair" in lh or "meta" in lh or lh in {"ae", "ac"}:
            role, rank, label = "AE", 2, "AE"
        elif "editor" in lh:
            role, rank, label = "Editor", 1, "Editor"
        elif lh == "reviewer_bundle":
            role, rank, label = "Referee", 4, "Unlabeled_Review"
        else:
            id_m = re.search(r"([A-Za-z0-9]+)$", role_hdr.strip())
            suffix = id_m.group(1) if id_m else "1"
            label = suffix if suffix.upper().startswith("R") else f"R{suffix}"
            role, rank = "Referee", 4

        # Extract praised contributions into Champion Ledger before splitting action bullets
        for para in re.split(r"\n\s*\n", body_txt.strip()):
            p_clean = " ".join(para.split())
            if len(p_clean) >= 15 and _PRAISE_RE.search(p_clean):
                # Exclude sentences that immediately flip via 'however, ... fatal/flawed'
                if not re.search(r"\b(?:fundamentally\s+flawed|completely\s+unconvincing|incorrect)\b", p_clean, re.I):
                    anchors = sorted({" ".join(a.lower().split()) for a in _ANCHOR_RE.findall(p_clean)})
                    champion_ledger.append(
                        {
                            "reviewer": label,
                            "praised_anchors": anchors,
                            "verbatim_praise": p_clean[:280],
                            "protection_rule": "Keep intact in Mode 3B unless scientifically false or criticized by Editor/AE.",
                        }
                    )

        for bullet in re.split(r"(?m)^\s*(?:\d+[\.\)]|[-*])\s+", body_txt.strip()):
            b_clean = " ".join(bullet.split())
            if len(b_clean) < 4:
                continue
            # Skip pure salutation / praise-only opening blocks with zero critique signal
            if _PRAISE_RE.search(b_clean) and not re.search(
                r"\b(?:however|but|unclear|missing|should|please|why|weakness|concern|compare|add|fix|prove|clarify|\?)\b",
                b_clean,
                re.I,
            ):
                continue
            item_seq += 1
            bl = b_clean.lower()
            if any(w in bl for w in ("experiment", "simulation", "baseline", "dataset", "ablation", "runtime", "seed", "real data")):
                act = "experiment"
            elif any(w in bl for w in ("theorem", "proof", "assumption", "lemma", "proposition", "minimax", "asymptotic")):
                act = "proof_or_theory"
            elif any(w in bl for w in ("reorganize", "restructure", "framing", "title", "abstract", "move section", "story", "motivation")):
                act = "packaging_or_structure"
            elif any(w in bl for w in ("figure", "table", "plot", "font", "color", "caption", "legend")):
                act = "visual_or_table"
            else:
                act = "prose_clarification"
            items.append(
                {
                    "item_id": f"C-{item_seq:02d}",
                    "role": role,
                    "reviewer_label": label,
                    "priority_rank": rank,
                    "action_type": act,
                    "anchors": sorted({" ".join(a.lower().split()) for a in _ANCHOR_RE.findall(b_clean)}),
                    "verbatim_text": b_clean,
                }
            )

    # Upgrade Referee items to consensus rank 3 ONLY when >=2 referees share both an anchor AND same action category
    anc_cat_revs: dict[tuple[str, str], set[str]] = {}
    for it in items:
        if it["role"] == "Referee":
            for anc in it["anchors"]:
                anc_cat_revs.setdefault((anc, it["action_type"]), set()).add(it["reviewer_label"])
    consensus_keys = {k for k, revs in anc_cat_revs.items() if len(revs) >= 2}
    for it in items:
        if it["role"] == "Referee":
            if any((anc, it["action_type"]) in consensus_keys for anc in it["anchors"]):
                it["priority_rank"] = 3

    items.sort(key=lambda x: (x["priority_rank"], x["item_id"]))

    # Detect reviewer conflicts (shorten/cut vs expand/elaborate on same anchor)
    shorten_items = [i for i in items if re.search(r"\b(?:shorten|remove|cut|drop|condense|move\s+to\s+appendix)\b", i["verbatim_text"], re.I)]
    expand_items = [i for i in items if re.search(r"\b(?:expand|elaborate|more\s+detail|keep\s+in\s+main|extend)\b", i["verbatim_text"], re.I)]
    conflicts: list[dict[str, str]] = []
    for s_it in shorten_items:
        for e_it in expand_items:
            if s_it["reviewer_label"] == e_it["reviewer_label"]:
                continue
            ov = set(s_it["anchors"]) & set(e_it["anchors"])
            if ov:
                conflicts.append(
                    {
                        "target": ", ".join(sorted(ov)),
                        "shorten_comment": f"{s_it['item_id']} ({s_it['reviewer_label']}): {s_it['verbatim_text']}",
                        "expand_comment": f"{e_it['item_id']} ({e_it['reviewer_label']}): {e_it['verbatim_text']}",
                    }
                )

    # Rejection root-cause autopsy for Mode 3C relaunch routing
    autopsy_causes: list[str] = []
    if any(i["action_type"] == "packaging_or_structure" for i in items) or re.search(
        r"\b(?:motivation\s+is\s+unclear|hard\s+to\s+follow|buried|overclaimed|misleading\s+title|incremental\s+framing)\b",
        low,
    ):
        autopsy_causes.append("packaging_or_narrative_misalignment")
    if any(i["action_type"] == "experiment" for i in items):
        autopsy_causes.append("missing_decisive_empirical_evidence")
    if re.search(r"\b(?:out\s+of\s+scope|better\s+suited\s+for|not\s+appropriate\s+for\s+this\s+journal|specialized\s+audience)\b", low):
        autopsy_causes.append("venue_or_audience_mismatch")
    if any(i["action_type"] == "proof_or_theory" for i in items) and re.search(r"\b(?:incorrect|gap\s+in\s+the\s+proof|counterexample|violated)\b", low):
        autopsy_causes.append("theoretical_validity_gap")

    return {
        "venue": venue,
        "decision_class": decision_class,
        "recommended_lifecycle_mode": recommended_mode,
        "policy": get_lifecycle_policy(recommended_mode),
        "editorial_preamble": editorial_preamble,
        "ordered_items": items,
        "champion_ledger": champion_ledger,
        "contradictions_for_pi": conflicts,
        "rejection_autopsy_causes": autopsy_causes,
    }


# ---------------------------------------------------------------------------
# 2. Reverse-Outline & Structural Crosswalk Engine (Belcher / Cayley / Gopen-Swan / Noble)
# ---------------------------------------------------------------------------

_SEC_HEADING_RE = re.compile(r"\\(?P<lvl>section|subsection)\*?\s*(?:\[[^\]]*\])?\s*\{(?P<title>[^{}]+)\}")
_UNIT_ENV_RE = re.compile(
    r"\\begin\s*\{\s*(?P<env>theorem|thm|lemma|lem|proposition|prop|corollary|cor|assumption|figure\*?|table\*?)\s*\}"
    r"(?:\s*\[(?P<opt>[^\]]*)\])?(?P<body>.*?)\\end\s*\{\s*(?P=env)\s*\}",
    re.I | re.S,
)
_REF_TARGET_RE = re.compile(r"\\(?:Cref|cref|ref|eqref|autoref)\s*\{\s*([^{}]+)\s*\}")


def _strip_comments(tex: str) -> str:
    return re.sub(r"(?<!\\)%.*", "", tex)


def _word_tokens(text: str) -> list[str]:
    clean = re.sub(r"\\[A-Za-z@]+\*?", " ", text)
    clean = re.sub(r"[^A-Za-z0-9]+", " ", clean.lower())
    return [w for w in clean.split() if len(w) >= 2]


def _shingles(words: list[str], k: int = 4) -> set[tuple[str, ...]]:
    if len(words) < k:
        return {tuple(words)} if words else set()
    return {tuple(words[i : i + k]) for i in range(len(words) - k + 1)}


def _jaccard(a: set[Any], b: set[Any]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / float(len(a | b))


def _classify_section_role(title: str) -> str:
    low = title.lower()
    if "intro" in low:
        return "introduction"
    if any(k in low for k in ("prelim", "background", "notation", "problem setup", "setup", "related work", "prior work")):
        return "preliminaries_or_related"
    if any(k in low for k in ("exper", "empir", "simul", "evaluat", "numeric", "application", "case stud", "real data")):
        return "experiments"
    if any(k in low for k in ("conclu", "discuss", "limit", "future")):
        return "discussion"
    return "core_method_or_theory"


def build_reverse_outline(tex_source: str, doc_id: str = "manuscript") -> dict[str, Any]:
    """Build a paragraph- and section-level reverse outline and flag 6 structural overhaul pathologies."""
    clean = _strip_comments(tex_source)
    app_m = re.search(r"\\appendix\b|\\begin\s*\{\s*appendix\s*\}", clean, re.I)
    main_body = clean[: app_m.start()] if app_m else clean
    appendix_body = clean[app_m.end() :] if app_m else ""

    title_m = re.search(r"\\title\s*(?:\[[^\]]*\])?\s*\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}", main_body, re.S)
    title = " ".join(title_m.group(1).split()) if title_m else ""
    abs_m = re.search(r"\\begin\s*\{\s*abstract\s*\}(.*?)\\end\s*\{\s*abstract\s*\}", main_body, re.S | re.I)
    abstract = " ".join(abs_m.group(1).split()) if abs_m else ""

    sec_matches = [m for m in _SEC_HEADING_RE.finditer(main_body) if m.group("lvl") == "section"]
    sections: list[dict[str, Any]] = []
    paragraphs: list[dict[str, Any]] = []

    all_main_refs: set[str] = set()
    for rm in _REF_TARGET_RE.finditer(main_body):
        for t in rm.group(1).split(","):
            if t.strip():
                all_main_refs.add(t.strip())

    intro_refs: set[str] = set()
    cum_words = 0

    for idx, sm in enumerate(sec_matches):
        sec_title = " ".join(sm.group("title").split())
        st = sm.end()
        en = sec_matches[idx + 1].start() if (idx + 1) < len(sec_matches) else len(main_body)
        chunk = main_body[st:en]
        role = _classify_section_role(sec_title)
        sec_labels = [m.group(1).strip() for m in re.finditer(r"\\label\s*\{\s*([^{}\s]+)\s*\}", chunk)]
        has_theorem = bool(re.search(r"\\begin\s*\{\s*(?:theorem|thm|proposition|prop)\*?\s*\}", chunk, re.I))
        sec_words = len(_word_tokens(chunk))

        if role == "introduction":
            for rm in _REF_TARGET_RE.finditer(chunk):
                for t in rm.group(1).split(","):
                    if t.strip():
                        intro_refs.add(t.strip())

        para_idx = 0
        for raw_p in re.split(r"\n\s*\n", chunk.strip()):
            p_txt = " ".join(raw_p.split())
            p_words = _word_tokens(p_txt)
            if len(p_words) < 12:
                continue
            para_idx += 1
            first_sent_m = re.match(r"(.{20,240}?[.!?])(?:\s|$)", p_txt)
            topic_claim = first_sent_m.group(1) if first_sent_m else p_txt[:180]
            paragraphs.append(
                {
                    "para_id": f"S{idx + 1}.P{para_idx}",
                    "section_index": idx + 1,
                    "section_title": sec_title,
                    "role": role,
                    "word_count": len(p_words),
                    "topic_sentence": topic_claim,
                    "_shingles": _shingles(p_words, 4),
                }
            )

        sections.append(
            {
                "section_index": idx + 1,
                "title": sec_title,
                "role": role,
                "word_count": sec_words,
                "start_word_offset": cum_words,
                "labels": sec_labels,
                "has_main_theorem_or_prop": has_theorem,
            }
        )
        cum_words += sec_words

    total_main_words = max(1, cum_words)
    for s in sections:
        s["word_share"] = round(s["word_count"] / float(total_main_words), 3)
        s["start_share"] = round(s["start_word_offset"] / float(total_main_words), 3)

    # Detect 6 macro-structural overhaul pathologies
    diagnoses: list[dict[str, Any]] = []

    # 1. Buried punchline
    core_secs = [s for s in sections if s["role"] == "core_method_or_theory" or s["has_main_theorem_or_prop"]]
    prelim_before_core = 0
    if core_secs:
        first_core = core_secs[0]
        prelim_before_core = sum(
            1 for s in sections if s["section_index"] < first_core["section_index"] and s["role"] == "preliminaries_or_related"
        )
        if first_core["start_share"] > 0.50 or prelim_before_core >= 2:
            diagnoses.append(
                {
                    "code": "BURIED_PUNCHLINE",
                    "severity": "HIGH",
                    "location": f"Section {first_core['section_index']} ({first_core['title']})",
                    "detail": (
                        f"First core method/theorem section starts at {first_core['start_share']:.0%} of main body "
                        f"after {prelim_before_core} preliminary/background sections."
                    ),
                    "recommended_surgery": "Compress preliminaries to just-in-time definitions or move motivating visual/Theorem 1 preview before Section 3.",
                }
            )

    # 2. Bloated preliminaries
    prelim_words = sum(s["word_count"] for s in sections if s["role"] == "preliminaries_or_related")
    prelim_share = prelim_words / float(total_main_words)
    if prelim_share > 0.35:
        diagnoses.append(
            {
                "code": "BLOATED_PRELIMINARIES",
                "severity": "HIGH",
                "location": "Preliminaries / Related Work",
                "detail": f"Preliminary/background sections consume {prelim_share:.0%} (>35%) of main-body word budget.",
                "recommended_surgery": "Merge/trim textbook background or relocate secondary related-work taxonomy so core contribution gets primary budget.",
            }
        )

    # 3. Orphan section
    for s in sections:
        if s["role"] in {"introduction", "discussion", "experiments"}:
            continue
        lbls = set(s["labels"])
        # Check if any other section references this section's labels
        if lbls and lbls.isdisjoint(intro_refs):
            # Count references to these labels outside this section
            sec_pat = re.escape(s["title"])
            other_refs = all_main_refs & lbls
            # If even total refs is 0, definitely orphaned!
            if not other_refs:
                diagnoses.append(
                    {
                        "code": "ORPHAN_SECTION",
                        "severity": "MEDIUM",
                        "location": f"Section {s['section_index']} ({s['title']})",
                        "detail": f"Section labels {sorted(lbls)} are never referenced in Introduction or downstream sections ({sec_pat}).",
                        "recommended_surgery": "Either anchor this section explicitly in the Introduction's contribution arc or cut/move it to the Appendix.",
                    }
                )

    # 4. Duplicate exposition across paragraphs
    for i in range(len(paragraphs)):
        for j in range(i + 1, len(paragraphs)):
            sim = _jaccard(paragraphs[i]["_shingles"], paragraphs[j]["_shingles"])
            if sim >= 0.60:
                diagnoses.append(
                    {
                        "code": "DUPLICATE_EXPOSITION",
                        "severity": "MEDIUM",
                        "location": f"{paragraphs[i]['para_id']} <-> {paragraphs[j]['para_id']}",
                        "detail": f"Paragraphs share {sim:.0%} 4-gram overlap across `{paragraphs[i]['section_title']}` and `{paragraphs[j]['section_title']}`.",
                        "recommended_surgery": "Consolidate repeated explanation into one authoritative paragraph and reference it.",
                    }
                )

    # 5. Broken abstract-to-body delivery
    abs_low = abstract.lower()
    if re.search(r"\b(?:prove|theorem|minimax|rate|bound|regret|consistency)\b", abs_low) and not any(
        s["has_main_theorem_or_prop"] for s in sections
    ):
        diagnoses.append(
            {
                "code": "BROKEN_ABSTRACT_DELIVERY",
                "severity": "HIGH",
                "location": "Abstract -> Main Body",
                "detail": "Abstract promises formal theoretical guarantees/bounds, but main body has 0 theorem/proposition environments.",
                "recommended_surgery": "Promote the main formal guarantee from Appendix into the main text (via `restatable`) or recalibrate Abstract framing.",
            }
        )
    if re.search(r"\b(?:experiments?|benchmarks?|simulations?|datasets?|outperforms?)\b", abs_low) and not any(
        s["role"] == "experiments" for s in sections
    ):
        diagnoses.append(
            {
                "code": "BROKEN_ABSTRACT_DELIVERY",
                "severity": "HIGH",
                "location": "Abstract -> Main Body",
                "detail": "Abstract promises empirical evaluation, but no empirical/experiments section exists in main body.",
                "recommended_surgery": "Restore empirical validation section in main text or align Abstract.",
            }
        )

    # 6. Appendix burial of critical ablation / baseline comparison
    if appendix_body and re.search(r"\b(?:ablation\s+study|critical\s+baseline|failure\s+mode)\b", appendix_body, re.I):
        if not re.search(r"\bablation\b", main_body, re.I):
            diagnoses.append(
                {
                    "code": "APPENDIX_BURIAL",
                    "severity": "MEDIUM",
                    "location": "Appendix",
                    "detail": "Ablation study appears exclusively in the Appendix with zero mention in the main text.",
                    "recommended_surgery": "Promote a compact ablation summary table/paragraph into the main Experiments section.",
                }
            )

    clean_paragraphs = [{k: v for k, v in p.items() if not k.startswith("_")} for p in paragraphs]
    return {
        "schema": "foundry.reverse-outline/1.0",
        "doc_id": doc_id,
        "title": title,
        "abstract_word_count": len(_word_tokens(abstract)),
        "main_body_word_count": total_main_words,
        "preliminary_word_share": round(prelim_share, 3),
        "sections": sections,
        "paragraphs": clean_paragraphs,
        "diagnoses": diagnoses,
        "needs_structural_overhaul": any(d["severity"] == "HIGH" for d in diagnoses),
    }


def _extract_structural_units(tex_source: str) -> list[dict[str, Any]]:
    clean = _strip_comments(tex_source)
    app_m = re.search(r"\\appendix\b|\\begin\s*\{\s*appendix\s*\}", clean, re.I)
    app_pos = app_m.start() if app_m else len(clean) + 1

    events: list[tuple[int, str, dict[str, Any]]] = []
    for sm in _SEC_HEADING_RE.finditer(clean):
        lvl = sm.group("lvl").lower()
        title = " ".join(sm.group("title").split())
        # Look right after heading for `\label{...}`
        post = clean[sm.end() : sm.end() + 160]
        lbl_m = re.match(r"\s*\\label\s*\{\s*([^{}\s]+)\s*\}", post)
        lbl = lbl_m.group(1) if lbl_m else ""
        # Content until next heading for similarity matching
        next_h = _SEC_HEADING_RE.search(clean, sm.end())
        seg = clean[sm.end() : (next_h.start() if next_h else min(len(clean), sm.end() + 2500))]
        events.append(
            (
                sm.start(),
                lvl,
                {
                    "kind": lvl,
                    "title": title,
                    "label": lbl,
                    "in_appendix": sm.start() >= app_pos,
                    "text": f"{title} {seg}",
                },
            )
        )

    env_canonical = {
        "theorem": "theorem", "thm": "theorem",
        "lemma": "lemma", "lem": "lemma",
        "proposition": "proposition", "prop": "proposition",
        "corollary": "corollary", "cor": "corollary",
        "assumption": "assumption",
        "figure": "figure", "figure*": "figure",
        "table": "table", "table*": "table",
    }
    for um in _UNIT_ENV_RE.finditer(clean):
        kind = env_canonical.get(um.group("env").lower(), um.group("env").lower())
        body = um.group("body")
        lbl_m = re.search(r"\\label\s*\{\s*([^{}\s]+)\s*\}", body)
        lbl = lbl_m.group(1) if lbl_m else ""
        cap_m = re.search(r"\\caption\s*(?:\[[^\]]*\])?\s*\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}", body)
        title = " ".join((cap_m.group(1) if cap_m else (um.group("opt") or "")).split())[:120]
        events.append(
            (
                um.start(),
                kind,
                {
                    "kind": kind,
                    "title": title,
                    "label": lbl,
                    "in_appendix": um.start() >= app_pos,
                    "text": re.sub(r"\\label\s*\{[^{}]*\}", " ", body),
                },
            )
        )

    events.sort(key=lambda x: x[0])
    counters: dict[str, int] = {}
    main_sec_num = 0
    app_sec_idx = 0
    subsec_num = 0
    current_sec_disp = "§0"
    units: list[dict[str, Any]] = []

    display_prefix = {
        "theorem": "Theorem",
        "lemma": "Lemma",
        "proposition": "Proposition",
        "corollary": "Corollary",
        "assumption": "Assumption",
        "figure": "Figure",
        "table": "Table",
    }

    for order_idx, (_pos, kind, info) in enumerate(events, start=1):
        in_app = bool(info["in_appendix"])
        if kind == "section":
            subsec_num = 0
            if in_app:
                app_sec_idx += 1
                sec_code = chr(ord("A") + min(25, app_sec_idx - 1))
                disp = f"Appendix {sec_code}"
                current_sec_disp = disp
            else:
                main_sec_num += 1
                disp = f"Section {main_sec_num}"
                current_sec_disp = f"§{main_sec_num}"
        elif kind == "subsection":
            subsec_num += 1
            base = current_sec_disp.replace("Section ", "§")
            disp = f"{base}.{subsec_num}"
        else:
            counters[kind] = counters.get(kind, 0) + 1
            disp = f"{display_prefix.get(kind, kind.title())} {counters[kind]}"

        words = _word_tokens(info["text"])
        units.append(
            {
                "order": order_idx,
                "kind": kind,
                "display": disp,
                "host_section": current_sec_disp,
                "in_appendix": in_app,
                "label": info["label"],
                "title": info["title"],
                "_words": words,
                "_shingles": _shingles(words, 3),
            }
        )
    return units


def build_structural_crosswalk(
    before_tex: str,
    after_tex: str,
    champion_ledger: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compute a deterministic `Old -> New` structural crosswalk for reorganizations and Mode 3B R&R letters."""
    u_old = _extract_structural_units(before_tex)
    u_new = _extract_structural_units(after_tex)

    matched_old: set[int] = set()
    matched_new: set[int] = set()
    entries: list[dict[str, Any]] = []

    # Pass 1: Exact `\label` match
    new_by_label: dict[str, list[int]] = {}
    for j, un in enumerate(u_new):
        if un["label"]:
            new_by_label.setdefault(un["label"], []).append(j)

    for i, uo in enumerate(u_old):
        lbl = uo["label"]
        if lbl and len(new_by_label.get(lbl, [])) == 1:
            j = new_by_label[lbl][0]
            if j not in matched_new and u_new[j]["kind"] == uo["kind"]:
                matched_old.add(i)
                matched_new.add(j)
                entries.append((i, j, "label", 1.0))

    # Pass 2: Content-shingle similarity match within same `kind` (unambiguous greedy best >= 0.45)
    cand_pairs: list[tuple[float, int, int]] = []
    for i, uo in enumerate(u_old):
        if i in matched_old:
            continue
        for j, un in enumerate(u_new):
            if j in matched_new or uo["kind"] != un["kind"]:
                continue
            sim = _jaccard(uo["_shingles"], un["_shingles"])
            if sim >= 0.45:
                cand_pairs.append((sim, i, j))
    cand_pairs.sort(reverse=True)
    for sim, i, j in cand_pairs:
        if i not in matched_old and j not in matched_new:
            matched_old.add(i)
            matched_new.add(j)
            entries.append((i, j, "content_similarity", round(sim, 3)))

    crosswalk_rows: list[dict[str, Any]] = []
    label_map: dict[str, dict[str, Any]] = {}

    for i, j, via, sim in sorted(entries, key=lambda x: x[0]):
        uo, un = u_old[i], u_new[j]
        content_sim = _jaccard(uo["_shingles"], un["_shingles"])
        if uo["in_appendix"] and not un["in_appendix"]:
            op = "PROMOTED_TO_MAIN"
        elif not uo["in_appendix"] and un["in_appendix"]:
            op = "MOVED_TO_APPENDIX"
        elif uo["display"] != un["display"] or uo["host_section"] != un["host_section"]:
            op = "MOVED_OR_RENUMBERED"
        elif content_sim < 0.92:
            op = "MODIFIED_IN_PLACE"
        else:
            op = "UNCHANGED"

        rr_note = (
            f"{un['display']} ({un['host_section']})"
            if uo["display"] == un["display"] and uo["host_section"] == un["host_section"]
            else f"{un['display']} in {un['host_section']} (formerly {uo['display']} in {uo['host_section']})"
        )
        row = {
            "kind": uo["kind"],
            "old_display": uo["display"],
            "old_section": uo["host_section"],
            "old_label": uo["label"],
            "new_display": un["display"],
            "new_section": un["host_section"],
            "new_label": un["label"],
            "matched_via": via,
            "similarity": round(content_sim, 3),
            "operation": op,
            "response_letter_locator": rr_note,
        }
        crosswalk_rows.append(row)
        if uo["label"]:
            label_map[uo["label"]] = row

    deleted_units = [
        {
            "kind": u_old[i]["kind"],
            "old_display": u_old[i]["display"],
            "old_section": u_old[i]["host_section"],
            "old_label": u_old[i]["label"],
            "title": u_old[i]["title"],
            "operation": "DELETED",
        }
        for i in range(len(u_old))
        if i not in matched_old
    ]
    added_units = [
        {
            "kind": u_new[j]["kind"],
            "new_display": u_new[j]["display"],
            "new_section": u_new[j]["host_section"],
            "new_label": u_new[j]["label"],
            "title": u_new[j]["title"],
            "operation": "ADDED",
        }
        for j in range(len(u_new))
        if j not in matched_new
    ]

    # Verify zero dangling `\ref` / `\Cref` in `after_tex`
    after_clean = _strip_comments(after_tex)
    defined_after_labels = {m.group(1).strip() for m in re.finditer(r"\\label\s*\{\s*([^{}\s]+)\s*\}", after_clean)}
    referenced_after: set[str] = set()
    for rm in _REF_TARGET_RE.finditer(after_clean):
        for t in rm.group(1).split(","):
            if t.strip():
                referenced_after.add(t.strip())
    dangling_refs = sorted(referenced_after - defined_after_labels)

    # Check Champion Ledger survival (if Mode 3B Invited R&R)
    champion_violations: list[str] = []
    deleted_displays_low = {d["old_display"].lower() for d in deleted_units}
    for ch in champion_ledger or []:
        for anc in ch.get("praised_anchors") or []:
            if anc.lower() in deleted_displays_low:
                champion_violations.append(
                    f"Praised anchor `{anc}` ({ch.get('reviewer', 'Reviewer')}) was DELETED without replacement!"
                )

    return {
        "schema": "foundry.crosswalk/1.0",
        "matched_units": crosswalk_rows,
        "deleted_units": deleted_units,
        "added_units": added_units,
        "label_crosswalk": label_map,
        "dangling_references": dangling_refs,
        "champion_violations": champion_violations,
        "valid": len(dangling_refs) == 0 and len(champion_violations) == 0,
    }


# ---------------------------------------------------------------------------
# 3. Multi-Option Packaging Portfolio, Experiment-Redo ROI & Blind v0 Gate
# ---------------------------------------------------------------------------

def _measure_packaging_specificity(title: str, abstract: str) -> dict[str, Any]:
    t_words = _word_tokens(title)
    a_words = _word_tokens(abstract)
    slop_hits = sorted({w for w in (t_words + a_words) if w in _AI_SLOP_TITLE_WORDS})
    has_quant_or_rate = bool(
        re.search(
            r"(?:\b\d+(?:\.\d+)?%|\b\d+(?:\.\d+)?\s*(?:x|times|fold)\b|\b(?:minimax|sqrt|log|linear|sublinear|polynomial|O\(|\\Theta|\\Omega)\b|\b\d{2,}\b)",
            abstract,
            re.I,
        )
    )
    vague_prefix = bool(re.match(r"^\s*(?:a\s+novel\s+approach\s+to|on\s+the\s+study\s+of|towards\s+a\s+unified\s+framework\s+for)\b", title, re.I))
    return {
        "title_word_count": len(t_words),
        "abstract_word_count": len(a_words),
        "slop_buzzwords": slop_hits,
        "has_quantitative_or_rate_anchor": has_quant_or_rate,
        "vague_generic_title_prefix": vague_prefix,
        "specificity_pass": (not slop_hits) and (not vague_prefix) and (4 <= len(t_words) <= 18) and has_quant_or_rate,
    }


def evaluate_packaging_portfolio(
    v0_packaging: dict[str, Any],
    alternatives: list[dict[str, Any]],
) -> dict[str, Any]:
    """Audit `v0` + candidate packaging options (`Option A`, `Option B`, ...) for distinctness and Anti-Slop Floor."""
    v0_title = str(v0_packaging.get("title", "")).strip()
    v0_abs = str(v0_packaging.get("abstract", "")).strip()
    v0_spec = _measure_packaging_specificity(v0_title, v0_abs)
    v0_t_set = set(_word_tokens(v0_title))
    v0_a_shingles = _shingles(_word_tokens(v0_abs), 3)

    evaluated_alts: list[dict[str, Any]] = []
    for alt in alternatives:
        aid = str(alt.get("option_id", "Option"))
        atitle = str(alt.get("title", "")).strip()
        aabs = str(alt.get("abstract", "")).strip()
        anchors = list(alt.get("evidence_anchors") or [])
        spec = _measure_packaging_specificity(atitle, aabs)

        title_jacc = _jaccard(v0_t_set, set(_word_tokens(atitle)))
        abs_jacc = _jaccard(v0_a_shingles, _shingles(_word_tokens(aabs), 3))
        is_cosmetic_clone = title_jacc > 0.80 and abs_jacc > 0.75
        # Anti-slop non-degradation relative to v0: if v0 had quantitative anchor, candidate MUST keep one
        regressed_vs_v0 = bool(v0_spec["has_quantitative_or_rate_anchor"] and not spec["has_quantitative_or_rate_anchor"])
        valid_option = (
            spec["specificity_pass"]
            and (not is_cosmetic_clone)
            and (not regressed_vs_v0)
            and len(anchors) >= 1
        )
        evaluated_alts.append(
            {
                "option_id": aid,
                "angle": str(alt.get("angle", "")),
                "title": atitle,
                "specificity": spec,
                "title_overlap_with_v0": round(title_jacc, 3),
                "abstract_overlap_with_v0": round(abs_jacc, 3),
                "is_cosmetic_clone": is_cosmetic_clone,
                "regressed_specificity_vs_v0": regressed_vs_v0,
                "evidence_anchors_count": len(anchors),
                "eligible_for_blind_gate": valid_option,
            }
        )

    eligible = [e["option_id"] for e in evaluated_alts if e["eligible_for_blind_gate"]]
    return {
        "schema": "foundry.packaging-portfolio/1.0",
        "v0_baseline": {"title": v0_title, "specificity": v0_spec},
        "alternatives": evaluated_alts,
        "eligible_option_ids": eligible,
        "portfolio_ready": len(eligible) >= 2,
    }


def rank_experiment_redo_plan(candidates: list[dict[str, Any]]) -> dict[str, Any]:
    """Tier and ROI-rank proposed experiment redos/additions (`P0`..`P3`), blocking timid prose-hedging on P0/P1."""
    ranked: list[dict[str, Any]] = []
    for c in candidates:
        eid = str(c.get("exp_id", "EXP"))
        kind = str(c.get("issue_type", "mechanism_extension")).lower()
        p_flip = max(0.0, min(1.0, float(c.get("p_flips_judgment", 0.5))))
        claim_dep = max(0.1, min(1.0, float(c.get("claim_dependency", 0.5))))
        feas = max(0.05, min(1.0, float(c.get("feasibility", 0.8))))
        comp_days = max(0.05, float(c.get("compute_days", 0.5)))
        eng_days = max(0.05, float(c.get("engineering_days", 0.5)))
        delay_cost = max(0.0, float(c.get("deadline_risk_cost", 0.0)))

        roi = (p_flip * claim_dep * feas) / max(0.1, comp_days + eng_days + delay_cost)

        if kind in {"data_leakage", "irreproducible_headline_number", "unfair_baseline_tuning", "wrong_estimand", "under_3_seeds"}:
            tier = "P0_INTEGRITY_MUST_FIX"
            tier_order = 0
            forbid_prose_dodge = True
            action = "MUST_REDO_OR_RETRACT_CLAIM"
        elif kind in {"missing_strong_contemporary_baseline", "missing_core_ablation", "missing_stress_boundary", "referee_consensus_experiment"}:
            tier = "P1_DECISIVE_EVIDENCE"
            tier_order = 1
            forbid_prose_dodge = True
            action = "SCHEDULE_EXPERIMENT_DO_NOT_JUST_HEDGE_PROSE"
        elif kind in {"decorative_extra_dataset", "cosmetic_grid_sweep"} or roi < 0.08:
            tier = "P3_COSMETIC_CUT"
            tier_order = 3
            forbid_prose_dodge = False
            action = "SKIP_OR_DEFER"
        else:
            tier = "P2_MECHANISM_UPGRADE"
            tier_order = 2
            forbid_prose_dodge = False
            action = "RUN_IF_BUDGET_PERMITS"

        ranked.append(
            {
                "exp_id": eid,
                "description": str(c.get("description", "")),
                "issue_type": kind,
                "tier": tier,
                "_tier_order": tier_order,
                "roi_score": round(roi, 3),
                "forbid_prose_hedging_substitute": forbid_prose_dodge,
                "recommended_action": action,
                "estimated_total_days": round(comp_days + eng_days, 2),
            }
        )

    ranked.sort(key=lambda x: (x["_tier_order"], -x["roi_score"], x["exp_id"]))
    for r in ranked:
        r.pop("_tier_order", None)

    return {
        "schema": "foundry.experiment-redo-plan/1.0",
        "experiments": ranked,
        "must_run_ids": [r["exp_id"] for r in ranked if r["tier"] in {"P0_INTEGRITY_MUST_FIX", "P1_DECISIVE_EVIDENCE"}],
    }


def evaluate_overhaul_comparison_gate(
    *,
    v0_archive_id: str,
    v0_archive_restorable: bool,
    candidate_id: str,
    forward_verdict: str,   # Blind duel order 1 `(v0, candidate)` -> "CANDIDATE" | "V0" | "TIE"
    reverse_verdict: str,   # Blind duel order 2 `(candidate, v0)` -> "CANDIDATE" | "V0" | "TIE"
    value_delta: float = 0.0,
    credibility_delta: float = 0.0,
    clarity_win: bool = False,
    integrity_pass: bool = True,
    contract_pass: bool = True,
    anti_slop_specificity_pass: bool = True,
    unresolved_critical_objections: int = 0,
    v0_scientifically_invalid: bool = False,
    element_winners: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Decide whether an overhaul candidate replaces archived `v0`, merges element-wise, or reverts to `v0`."""
    blockers: list[str] = []
    if not v0_archive_id or not v0_archive_restorable:
        blockers.append("Missing verified `RESTORABLE` v0 archive snapshot.")
    if not integrity_pass:
        blockers.append("Candidate failed factual/mathematical integrity checks.")
    if not contract_pass:
        blockers.append("Candidate violated lifecycle contractual obligations (e.g. Mode 3B Champion Ledger or Crosswalk).")
    if not anti_slop_specificity_pass:
        blockers.append("Candidate failed Anti-Slop Specificity Floor (generic buzzwords or lost quantitative anchors).")
    if unresolved_critical_objections > 0:
        blockers.append(f"Candidate still has {unresolved_critical_objections} unresolved critical Prosecutor objection(s).")
    if credibility_delta < -0.02 and not v0_scientifically_invalid:
        blockers.append(f"Material credibility regression vs. v0 (delta_H = {credibility_delta:.3f}).")

    f_v = forward_verdict.strip().upper()
    r_v = reverse_verdict.strip().upper()
    order_consistent_win = (f_v == "CANDIDATE" and r_v == "CANDIDATE")
    order_consistent_tie_plus_clarity = (
        f_v in {"CANDIDATE", "TIE"}
        and r_v in {"CANDIDATE", "TIE"}
        and clarity_win
        and value_delta >= 0.0
        and credibility_delta >= 0.0
    )

    if blockers:
        decision = "KEEP_V0" if not v0_scientifically_invalid else "BLOCKED_FIX_CANDIDATE"
        promote = False
    elif v0_scientifically_invalid:
        # Never restore a scientifically buggy/leaked v0 once integrity_pass is True on the corrected candidate!
        decision = "PROMOTE_CANDIDATE_BUGFIX_OVERRIDE"
        promote = True
    elif order_consistent_win and (value_delta >= 0.0 or credibility_delta > 0.0):
        decision = "PROMOTE_CANDIDATE"
        promote = True
    elif order_consistent_tie_plus_clarity:
        decision = "PROMOTE_CANDIDATE_ON_CLARITY"
        promote = True
    else:
        ew = element_winners or {}
        winning_elems = [k for k, v in ew.items() if str(v).upper() == "CANDIDATE"]
        if winning_elems and f_v != "V0" and r_v != "V0":
            decision = "ELEMENTWISE_SELECTIVE_MERGE"
            promote = True
        else:
            decision = "KEEP_V0"
            promote = False

    return {
        "schema": "foundry.overhaul-gate-receipt/1.0",
        "v0_archive_id": v0_archive_id,
        "candidate_id": candidate_id,
        "decision": decision,
        "approved_for_phase2_ratchet_rebaseline": promote,
        "order_swap_verdicts": {"v0_first": f_v, "candidate_first": r_v},
        "value_delta": round(value_delta, 3),
        "credibility_delta": round(credibility_delta, 3),
        "blockers": blockers,
        "winning_elements": [k for k, v in (element_winners or {}).items() if str(v).upper() == "CANDIDATE"],
    }


# ---------------------------------------------------------------------------
# 6. 4-View Workspace Scaffolding, Draft Adoption, Venue Retargeting & R&R Promise Ledger
# ---------------------------------------------------------------------------

_VENUE_RESIDUAL_PATTERNS: dict[str, list[str]] = {
    "icml": [r"\\icmltitlerunning", r"\\usepackage(?:\[[^\]]*\])?\{icml20\d\d\}", r"\\icmlaffiliation"],
    "neurips": [r"\\usepackage(?:\[[^\]]*\])?\{neurips_20\d\d\}", r"NeurIPS Paper Checklist"],
    "iclr": [r"\\usepackage(?:\[[^\]]*\])?\{iclr20\d\d_conference\}", r"\\iclrfinalcopy"],
    "cvpr": [r"\\usepackage(?:\[[^\]]*\])?\{cvpr\}", r"\\cvprfinalcopy", r"\\def\\cvprPaperID"],
    "jasa": [r"\\spacingset\{", r"JASA_template"],
    "aos": [r"\\documentclass(?:\[[^\]]*\])?\{imsart\}", r"\\arxiv\{"],
    "biometrika": [r"\\documentclass(?:\[[^\]]*\])?\{biometrika\}"],
    "management-science": [r"\\documentclass(?:\[[^\]]*\])?\{informs\d?\}", r"\\HISTORY\{", r"\\AREA\{"],
    "operations-research": [r"\\documentclass(?:\[[^\]]*\])?\{informs\d?\}", r"\\OR\{"],
}
_SKIP_ADOPT_DIRS = {".foundry", ".git", ".venv", "venv", "env", "node_modules", "__pycache__", ".pytest_cache"}
_MAX_ADOPT_FILE_BYTES = 10 * 1024 * 1024
_CLUTTER_MD_RE = re.compile(r"(?:^|/)(?:PLAN|NOTES|SUMMARY|TODO|SCRATCH|DRAFT_NOTES)[_\-A-Za-z0-9]*\.md$", re.I)
_MACRO_NAME_RE = re.compile(r"^[A-Za-z]+$")


def _normalize_venue_slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")


@dataclass
class ReviewCommentItem:
    item_id: str
    role: str
    reviewer_label: str
    priority_rank: int
    action_type: str
    verbatim_text: str


def scaffold_four_view_project(project_dir: Path, project_id: str, title: str, target_venue: str) -> dict[str, str]:
    """Create the conflict-free 4-view project layout (`.foundry/`, Overleaf `<20MB` `paper/`, `experiments/`, `deliveries/`)."""
    foundry_hidden = project_dir / ".foundry"
    paper_human = project_dir / "paper" / "sections"
    paper_generated = project_dir / "paper" / "generated" / "figures"
    exp_dir = project_dir / "experiments" / "configs"
    deliv_dir = project_dir / "deliveries"

    for d in (foundry_hidden, paper_human, paper_generated, exp_dir, deliv_dir):
        d.mkdir(parents=True, exist_ok=True)

    main_tex = project_dir / "paper" / "main.tex"
    if not main_tex.exists():
        main_tex.write_text(
            "\n".join(
                [
                    "\\documentclass[11pt]{article}",
                    "\\usepackage{booktabs,siunitx,graphicx,amsmath,amssymb,natbib}",
                    "\\input{generated/metrics_macros.tex}",
                    f"\\title{{{title}}}",
                    "\\begin{document}",
                    "\\maketitle",
                    "\\input{sections/01_intro.tex}",
                    "\\input{sections/02_method.tex}",
                    "\\input{sections/03_experiments.tex}",
                    "\\bibliographystyle{plainnat}",
                    "\\bibliography{references}",
                    "\\end{document}",
                    "",
                ]
            ),
            encoding="utf-8",
        )

    macros_tex = project_dir / "paper" / "generated" / "metrics_macros.tex"
    if not macros_tex.exists():
        macros_tex.write_text("% Machine-generated verified metrics; do not hand-edit.\n", encoding="utf-8")

    for sec_name, heading in (
        ("01_intro.tex", "Introduction"),
        ("02_method.tex", "Methodology and Theoretical Guarantees"),
        ("03_experiments.tex", "Empirical Evaluation"),
    ):
        sp = paper_human / sec_name
        if not sp.exists():
            sp.write_text(f"\\section{{{heading}}}\n% Human-editable prose section ({target_venue}).\n", encoding="utf-8")

    (project_dir / "paper" / "references.bib").touch(exist_ok=True)
    cfg = exp_dir / "default.toml"
    if not cfg.exists():
        cfg.write_text(
            f'project_id = "{project_id}"\ntarget_venue = "{target_venue}"\nseeds = [11, 23, 37, 53, 71]\n',
            encoding="utf-8",
        )

    return {
        "project_dir": str(project_dir),
        "foundry_state": str(foundry_hidden),
        "overleaf_paper_root": str(project_dir / "paper"),
        "experiments_root": str(project_dir / "experiments"),
        "deliveries_root": str(deliv_dir),
    }


def _iter_clean_project_files(draft_dir: Path, suffixes: set[str], snapshot_dir: Path) -> list[Path]:
    out: list[Path] = []
    snap_resolved = snapshot_dir.resolve()
    for p in sorted(draft_dir.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        rel_parts = set(p.relative_to(draft_dir).parts)
        if rel_parts & _SKIP_ADOPT_DIRS:
            continue
        pr = p.resolve()
        if pr == snap_resolved or snap_resolved in pr.parents:
            continue
        if p.suffix.lower() not in suffixes:
            continue
        try:
            if p.stat().st_size > _MAX_ADOPT_FILE_BYTES:
                continue
        except OSError:
            continue
        out.append(p)
    return out


def adopt_existing_draft(draft_dir: Path, snapshot_dir: Path) -> dict[str, Any]:
    """Read-only snapshot an unfinished/existing project (skipping `.foundry`/`.venv`/huge files) and detect drift."""
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    tex_files = _iter_clean_project_files(draft_dir, {".tex"}, snapshot_dir)
    data_files = _iter_clean_project_files(draft_dir, {".json", ".csv"}, snapshot_dir)
    code_files = _iter_clean_project_files(draft_dir, {".py", ".toml", ".yaml", ".yml"}, snapshot_dir)

    file_hashes: dict[str, str] = {}
    for fp in tex_files + data_files + code_files:
        rel = fp.relative_to(draft_dir).as_posix()
        digest = hashlib.sha256(fp.read_bytes()).hexdigest()
        file_hashes[rel] = digest
        if fp.suffix.lower() == ".tex":
            dest = snapshot_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(fp, dest)

    known_data_numbers: set[str] = set()
    num_re = re.compile(r"\b\d+\.\d{2,}\b")
    for df in data_files:
        txt = df.read_text(encoding="utf-8", errors="ignore")
        known_data_numbers.update(num_re.findall(txt))

    reproduced_nums: list[str] = []
    orphan_nums: list[str] = []
    tex_corpus = "\n".join(tf.read_text(encoding="utf-8", errors="ignore") for tf in tex_files)
    for num in sorted(set(num_re.findall(tex_corpus))):
        if num in known_data_numbers:
            reproduced_nums.append(num)
        else:
            orphan_nums.append(num)

    paper_lrs = set(re.findall(r"(?:learning rate|lr)\s*(?:=|is)\s*([0-9.eE\-]+)", tex_corpus, flags=re.IGNORECASE))
    code_corpus = "\n".join(cf.read_text(encoding="utf-8", errors="ignore") for cf in code_files)
    code_lrs = set(re.findall(r"\blr\s*[:=]\s*([0-9.eE\-]+)", code_corpus, flags=re.IGNORECASE))
    lr_drift = bool(paper_lrs and code_lrs and paper_lrs != code_lrs)

    paper_root = (draft_dir / "paper").resolve()
    arch_root = (
        draft_dir / ".foundry" / "archives"
        if not (paper_root.exists() and (draft_dir / ".foundry").resolve().is_relative_to(paper_root))
        else snapshot_dir.parent / "archives"
    )
    arch_mgr = FoundryArchiveManager(draft_dir, archive_root=arch_root)
    arch_snap = arch_mgr.create_snapshot(tag="adopt-v0", lifecycle_mode="pre_submit_overhaul")
    rev_outline = build_reverse_outline(tex_corpus, doc_id=draft_dir.name) if tex_corpus.strip() else {"diagnoses": [], "needs_structural_overhaul": False}

    report = {
        "snapshot_dir": str(snapshot_dir),
        "archive_snapshot_id": arch_snap["snapshot_id"],
        "archive_restorable": arch_snap["restorable"],
        "external_large_files": arch_snap["external_large_files"],
        "lifecycle_mode": "pre_submit_overhaul",
        "protected_tex_count": len(tex_files),
        "file_sha256": file_hashes,
        "reproduced_numbers": reproduced_nums,
        "orphan_numbers_needing_rerun": orphan_nums,
        "hyperparameter_drift_detected": lr_drift,
        "paper_learning_rates": sorted(paper_lrs),
        "code_learning_rates": sorted(code_lrs),
        "reverse_outline_diagnoses": rev_outline.get("diagnoses", []),
        "needs_structural_overhaul": bool(rev_outline.get("needs_structural_overhaul")),
    }
    (snapshot_dir / "adopt_inventory.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def retarget_manuscript(tex_dir: Path, from_venue: str, to_venue: str) -> dict[str, Any]:
    """Audit residual old-venue macros/leaks and generate a clean migration checklist to `to_venue`."""
    to_slug = _normalize_venue_slug(to_venue)
    residuals: list[dict[str, str]] = []
    for tf in sorted(tex_dir.rglob("*.tex")):
        if ".foundry" in tf.parts:
            continue
        content = tf.read_text(encoding="utf-8", errors="ignore")
        for venue_key, patterns in _VENUE_RESIDUAL_PATTERNS.items():
            if venue_key == to_slug:
                continue
            for pat in patterns:
                if re.search(pat, content):
                    residuals.append(
                        {"file": tf.relative_to(tex_dir).as_posix(), "leaked_venue": venue_key, "pattern": pat}
                    )

    checklist = [
        f"Archive current pre-retarget baseline (`arsenal archive create --project-dir . --tag pre-retarget-{_normalize_venue_slug(from_venue)}`).",
        f"Remove {len(residuals)} residual macro(s) from prior venue `{from_venue}`.",
        f"Run Mode `post_review_relaunch` / `pre_submit_overhaul` packaging portfolio (Title + Abstract + Figure-1 + Reverse Outline) tailored to `{to_slug}`.",
        f"Benchmark v0 vs. repackaged candidate against K=10 `{to_slug}` peers (`peer-anchor fetch-cohort --venue {to_slug.upper()}`) and run missing decisive experiments.",
        f"Re-run `arsenal cite audit-bib --tex paper/main.tex --bib paper/references.bib --venue {to_slug}` to align Tribe-Fit.",
        f"Re-run `arsenal fig-lint --venue {to_slug} --tex paper/main.tex` to enforce `{to_slug}` column widths, SE style, and fonts.",
    ]
    return {
        "from_venue": from_venue,
        "to_venue": to_slug,
        "lifecycle_mode": "post_review_relaunch",
        "residual_leaks": residuals,
        "macros_clean": len(residuals) == 0,
        "requires_overhaul_repackaging": True,
        "clean_for_submission": False,
        "migration_checklist": checklist,
    }


def parse_decision_letter(letter_text: str) -> dict[str, Any]:
    """Parse Editor / AE / Referee decision letters with `Editor > AE > Consensus > Single` priority & conflict detection."""
    header_re = re.compile(
        r"(?m)^(?:#+\s*)?(Editor(?:-in-Chief)?|Associate\s+Editor|AE|Reviewer\s*#?\s*\d+|Referee\s*#?\s*\d+)\s*[:\-]?\s*$",
        flags=re.IGNORECASE,
    )
    matches = list(header_re.finditer(letter_text))
    items: list[ReviewCommentItem] = []
    idx = 0

    sections_to_parse: list[tuple[str, str]] = []
    if not matches:
        sections_to_parse.append(("Reviewer 1", letter_text))
    else:
        for m_idx, m in enumerate(matches):
            role_header = m.group(1).strip()
            start_pos = m.end()
            end_pos = matches[m_idx + 1].start() if (m_idx + 1) < len(matches) else len(letter_text)
            sections_to_parse.append((role_header, letter_text[start_pos:end_pos]))

    for role_header, body_text in sections_to_parse:
        low_head = role_header.lower()
        if "associate" in low_head or low_head == "ae":
            role, rank, label = "AE", 2, "AE"
        elif "editor" in low_head:
            role, rank, label = "Editor", 1, "Editor"
        else:
            num_m = re.search(r"(\d+)", low_head)
            label = f"R{num_m.group(1)}" if num_m else "R1"
            role, rank = "Referee", 4

        for bullet in re.split(r"(?m)^\s*(?:\d+[\.\)]|[-*])\s+", body_text.strip()):
            b_clean = " ".join(bullet.split())
            if len(b_clean) < 4:
                continue
            idx += 1
            b_low = b_clean.lower()
            if any(w in b_low for w in ("experiment", "simulation", "baseline", "dataset", "ablation", "runtime")):
                act = "experiment"
            elif any(w in b_low for w in ("theorem", "proof", "assumption", "lemma", "bound", "proposition")):
                act = "proof_or_theory"
            elif any(w in b_low for w in ("figure", "table", "plot", "font", "color", "legend")):
                act = "visual_or_table"
            else:
                act = "prose_clarification"
            items.append(
                ReviewCommentItem(
                    item_id=f"C-{idx:02d}",
                    role=role,
                    reviewer_label=label,
                    priority_rank=rank,
                    action_type=act,
                    verbatim_text=b_clean,
                )
            )

    anchor_reviewers: dict[str, set[str]] = {}
    for it in items:
        if it.role == "Referee":
            for anc in re.findall(r"(?:section|table|figure|theorem|assumption)\s*\d+", it.verbatim_text.lower()):
                anchor_reviewers.setdefault(" ".join(anc.split()), set()).add(it.reviewer_label)
    consensus_anchors = {anc for anc, revs in anchor_reviewers.items() if len(revs) >= 2}
    if consensus_anchors:
        for it in items:
            if it.role == "Referee":
                it_ancs = {" ".join(a.split()) for a in re.findall(r"(?:section|table|figure|theorem|assumption)\s*\d+", it.verbatim_text.lower())}
                if it_ancs & consensus_anchors:
                    it.priority_rank = 3

    items.sort(key=lambda x: (x.priority_rank, x.item_id))

    shorten_refs = [i for i in items if re.search(r"\b(shorten|remove|cut|drop|condense|move to appendix)\b", i.verbatim_text, re.I)]
    expand_refs = [i for i in items if re.search(r"\b(expand|elaborate|more detail|keep in main|extend)\b", i.verbatim_text, re.I)]
    conflicts: list[dict[str, str]] = []
    for s_item in shorten_refs:
        s_sec = set(re.findall(r"section\s*\d+|table\s*\d+|figure\s*\d+|theorem\s*\d+", s_item.verbatim_text.lower()))
        for e_item in expand_refs:
            if s_item.reviewer_label == e_item.reviewer_label:
                continue
            e_sec = set(re.findall(r"section\s*\d+|table\s*\d+|figure\s*\d+|theorem\s*\d+", e_item.verbatim_text.lower()))
            overlap = s_sec & e_sec
            if overlap:
                conflicts.append(
                    {
                        "target": ", ".join(sorted(overlap)),
                        "shorten_comment": f"{s_item.item_id} ({s_item.reviewer_label}): {s_item.verbatim_text}",
                        "expand_comment": f"{e_item.item_id} ({e_item.reviewer_label}): {e_item.verbatim_text}",
                    }
                )

    classified = classify_and_parse_review_decision(letter_text)
    return {
        "decision_class": classified["decision_class"],
        "recommended_lifecycle_mode": classified["recommended_lifecycle_mode"],
        "editorial_preamble": classified["editorial_preamble"],
        "ordered_items": [asdict(i) for i in items],
        "champion_ledger": classified["champion_ledger"],
        "rejection_autopsy_causes": classified["rejection_autopsy_causes"],
        "contradictions_for_pi": conflicts,
    }


def verify_response_promise_ledger(
    promises: list[dict[str, str]],
    revised_tex_by_file: dict[str, str],
    original_tex_by_file: dict[str, str] | None = None,
    label_crosswalk: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Ensure every R&R response-letter promise maps to a real change & anchor (supporting Crosswalk moves)."""
    broken: list[dict[str, str]] = []
    verified: list[str] = []
    resolved_locators: dict[str, str] = {}
    for p in promises:
        cid = p.get("comment_id", "?")
        target_file = p.get("target_file", "")
        target_label = p.get("target_label", "").strip()
        must_contain = p.get("must_contain_snippet", "")

        if target_label and not target_file:
            lbl_needle = f"\\label{{{target_label}}}"
            for cand_f, cand_txt in revised_tex_by_file.items():
                if lbl_needle in cand_txt:
                    target_file = cand_f
                    break
        if target_label and label_crosswalk and target_label in label_crosswalk:
            resolved_locators[cid] = str(label_crosswalk[target_label].get("response_letter_locator", target_label))

        if target_file not in revised_tex_by_file:
            if target_label:
                lbl_needle = f"\\label{{{target_label}}}"
                moved_to = next((cf for cf, ct in revised_tex_by_file.items() if lbl_needle in ct), "")
                if moved_to:
                    target_file = moved_to
            if target_file not in revised_tex_by_file:
                broken.append({"comment_id": cid, "error": f"Target file `{target_file}` (label `{target_label}`) missing in manuscript."})
                continue
        rev_txt = revised_tex_by_file[target_file]
        if must_contain and must_contain not in rev_txt:
            broken.append({"comment_id": cid, "error": f"Promised text/macro `{must_contain}` not found in `{target_file}`."})
            continue
        if original_tex_by_file is not None and target_file in original_tex_by_file:
            orig_txt = original_tex_by_file[target_file]
            if rev_txt == orig_txt and p.get("disposition") != "already_present":
                broken.append({"comment_id": cid, "error": f"`{target_file}` is byte-identical to original draft despite promised revision!"})
                continue
            if must_contain and p.get("disposition") != "already_present":
                orig_lines = orig_txt.splitlines()
                rev_lines = rev_txt.splitlines()
                sm = difflib.SequenceMatcher(a=orig_lines, b=rev_lines)
                changed_rev_chunks: list[str] = []
                for tag, _i1, _i2, j1, j2 in sm.get_opcodes():
                    if tag in ("replace", "insert"):
                        changed_rev_chunks.append("\n".join(rev_lines[j1:j2]))
                changed_blob = "\n".join(changed_rev_chunks)
                if must_contain not in changed_blob:
                    broken.append(
                        {
                            "comment_id": cid,
                            "error": f"Snippet `{must_contain}` was already unchanged in `{target_file}`; no diff hunk modified that region!",
                        }
                    )
                    continue
        verified.append(cid)

    return {
        "all_promises_kept": len(broken) == 0,
        "verified_ids": verified,
        "broken_promises": broken,
        "resolved_locators": resolved_locators,
    }


def lint_four_view_workspace(project_dir: Path, max_overleaf_file_mb: float = 1.0) -> dict[str, Any]:
    """Enforce the 4-view separation: zero AI markdown clutter outside `.foundry/` & `<1 MB` per file in Overleaf `paper/`."""
    clutter_files: list[str] = []
    oversized_paper_files: list[str] = []
    limit_bytes = int(max_overleaf_file_mb * 1024 * 1024)

    for p in sorted(project_dir.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        rel = p.relative_to(project_dir).as_posix()
        if rel.startswith(".foundry/") or rel.startswith(".git/"):
            continue
        if _CLUTTER_MD_RE.search(rel):
            clutter_files.append(rel)
        if rel.startswith("paper/") and p.stat().st_size > limit_bytes:
            oversized_paper_files.append(f"{rel} ({p.stat().st_size / (1024 * 1024):.2f} MB)")

    paper_dir = project_dir / "paper"
    total_paper_bytes = sum(
        f.stat().st_size for f in paper_dir.rglob("*") if f.is_file() and not f.is_symlink()
    ) if paper_dir.is_dir() else 0

    ok = not clutter_files and not oversized_paper_files and total_paper_bytes <= 20 * 1024 * 1024
    return {
        "passed": ok,
        "clutter_files_outside_foundry": clutter_files,
        "oversized_overleaf_files": oversized_paper_files,
        "overleaf_total_mb": round(total_paper_bytes / (1024.0 * 1024.0), 3),
    }


def compile_numbers_macros(
    paper_dir: Path,
    records: list[dict[str, Any]],
    check_raw_decimals_in_sections: bool = True,
) -> dict[str, Any]:
    """Compile `paper/generated/numbers.tex` + `numbers.provenance.json` sidecar (zero leaked comments, collision-safe)."""
    gen_dir = paper_dir / "generated"
    gen_dir.mkdir(parents=True, exist_ok=True)

    seen_names: set[str] = set()
    tex_lines = ["% Machine-compiled verified metrics; do not edit manually."]
    prov_entries: list[dict[str, Any]] = []

    for rec in records:
        name = str(rec["macro"])
        if not _MACRO_NAME_RE.match(name):
            raise ValueError(f"LaTeX macro name `{name}` must contain only letters A-Z/a-z (no digits/underscores).")
        if name in seen_names:
            raise ValueError(f"Duplicate metric macro collision: `\\{name}`")
        seen_names.add(name)
        val_str = str(rec["value"])
        tex_lines.append(f"\\newcommand{{\\{name}}}{{{val_str}}}")
        prov_entries.append(
            {
                "macro": f"\\{name}",
                "value": val_str,
                "source_artifact": str(rec.get("source_artifact", "")),
                "slurm_job_id": str(rec.get("slurm_job_id", "")),
                "git_commit": str(rec.get("git_commit", "")),
            }
        )

    numbers_tex = gen_dir / "numbers.tex"
    numbers_tex.write_text("\n".join(tex_lines) + "\n", encoding="utf-8", newline="\n")
    prov_path = paper_dir.parent / ".foundry" / "numbers.provenance.json"
    prov_path.parent.mkdir(parents=True, exist_ok=True)
    prov_path.write_text(json.dumps({"macros": prov_entries}, indent=2, ensure_ascii=False), encoding="utf-8")

    raw_decimal_leaks: list[str] = []
    if check_raw_decimals_in_sections and (paper_dir / "sections").is_dir():
        for sec in sorted((paper_dir / "sections").rglob("*.tex")):
            rel = sec.relative_to(paper_dir).as_posix()
            if "03_experiments" in rel or "result" in rel.lower():
                txt = re.sub(r"(?<!\\)%.*", "", sec.read_text(encoding="utf-8", errors="ignore"))
                for num in re.findall(r"\b\d+\.\d{2,}\b", txt):
                    raw_decimal_leaks.append(f"{rel}: raw decimal `{num}` (bind via `\\MacroName` in `generated/numbers.tex`)")

    return {
        "numbers_tex": str(numbers_tex),
        "provenance_json": str(prov_path),
        "macro_count": len(seen_names),
        "raw_decimal_leaks": raw_decimal_leaks,
    }
