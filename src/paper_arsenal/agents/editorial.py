"""PI-approved Anti-Goodhart 1-Round Bounded Comparative Editorial & Subtraction Protocol.

PI Ground Rules (Locked):
1. At most 1 critique-and-revision round on prose/structure/taste; <= 3 material issues per critic (Astra & Opus).
2. Zero criticisms is valid. Critics are FORBIDDEN from proposing 'add a defensive caveat/disclaimer'.
3. Carbon holds final editorial authority on non-integrity taste disagreements (logs a 1-line rationale surfaced in `briefing.html`).
4. Mixed benchmark outcomes where the core targeted regime wins honestly are PRESERVED (never fabricated or hidden).
5. Final fresh-context Subtraction Pass only deletes/merges/tightens defensive hedges, buzzwords, and bloat (>10% expansion flagged).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import re
from typing import Any

from paper_arsenal.canon.tex_fingerprint import compare_candidate_to_peer_fingerprint, extract_tex_structural_features


_DEFENSIVE_CAVEAT_PATTERNS = (
    re.compile(r"\bit is (?:important|worth|crucial) to (?:note|emphasize|mention) that\b", re.I),
    re.compile(r"\bwe (?:do not|don't) claim (?:that|to)\b", re.I),
    re.compile(r"\bwhile our (?:method|approach|framework) may not\b", re.I),
    re.compile(r"\bit should be noted,?\s*however,?\s*that\b", re.I),
    re.compile(r"\bcaveat lector\b", re.I),
)

_CAVEAT_SUGGESTION_RE = re.compile(
    r"\b(?:add a caveat|add a disclaimer|hedge this claim|qualify every|insert a note stating we do not claim)\b",
    re.I,
)


@dataclass
class CriticIssue:
    critic: str  # "astra" | "opus"
    category: str  # "hard_integrity" | "scientific_judgment" | "scholarly_taste"
    anchor: str
    reader_risk: str
    exemplar_contrast: str
    minimal_remedy: str
    issue_id: str = ""


@dataclass
class EditorialDecision:
    issue: CriticIssue
    action: str  # "accepted" | "declined_by_author_authority" | "blocked_caveat_spam"
    carbon_rationale: str


@dataclass
class MixedOutcomeVerdict:
    action: str  # "PUBLISH_HONEST_BOUNDARY" | "SILENT_GRAVEYARD"
    core_regime_won: bool
    secondary_losses: list[str] = field(default_factory=list)
    framing_guidance_zh: str = ""


def filter_and_cap_critic_issues(raw_issues: list[CriticIssue], max_per_critic: int = 3) -> tuple[list[CriticIssue], list[EditorialDecision]]:
    """Enforce `<= 3` issues per critic and automatically block critic requests demanding defensive caveat spam."""
    accepted_pool: list[CriticIssue] = []
    auto_decisions: list[EditorialDecision] = []
    counts: dict[str, int] = {}

    for iss in raw_issues:
        # Hard integrity bugs are NEVER dropped by the 3-issue taste cap!
        if iss.category == "hard_integrity":
            accepted_pool.append(iss)
            continue
        if _CAVEAT_SUGGESTION_RE.search(iss.minimal_remedy):
            auto_decisions.append(
                EditorialDecision(
                    issue=iss,
                    action="blocked_caveat_spam",
                    carbon_rationale="Blocked by Anti-Caveat Rule: express scope boundaries once in Scope/Limitations or via empirical curve, never body-text disclaimers.",
                )
            )
            continue
        c_key = iss.critic.lower()
        if counts.get(c_key, 0) >= max_per_critic:
            continue
        counts[c_key] = counts.get(c_key, 0) + 1
        accepted_pool.append(iss)

    return accepted_pool, auto_decisions


def adjudicate_single_round_editorial(
    issues: list[CriticIssue],
    carbon_responses: dict[int | str, tuple[bool, str]] | None = None,
) -> dict[str, Any]:
    """Run the 1-round bounded editorial adjudication where Carbon holds final pen authority on non-integrity items."""
    filtered, pre_decisions = filter_and_cap_critic_issues(issues, max_per_critic=3)
    decisions: list[EditorialDecision] = list(pre_decisions)
    responses = carbon_responses or {}

    for idx, iss in enumerate(filtered):
        lookup_key: int | str = iss.issue_id if (iss.issue_id and iss.issue_id in responses) else idx
        accept, rationale = responses.get(lookup_key, (True, "Adopted minimal concrete improvement."))
        if iss.category == "hard_integrity" and not accept:
            raise ValueError(f"Carbon cannot override a `hard_integrity` defect ({iss.anchor}): {iss.reader_risk}")
        if not accept and len(rationale.strip()) < 10:
            raise ValueError("Declining a critic suggestion requires a clear 1-line scholarly rationale for the PI brief.")
        decisions.append(
            EditorialDecision(
                issue=iss,
                action="accepted" if accept else "declined_by_author_authority",
                carbon_rationale=rationale.strip(),
            )
        )

    disagreements_for_pi = [
        {
            "critic": d.issue.critic,
            "anchor": d.issue.anchor,
            "suggestion": d.issue.minimal_remedy,
            "carbon_why_declined": d.carbon_rationale,
        }
        for d in decisions
        if d.action == "declined_by_author_authority"
    ]
    return {
        "rounds_executed": 1,
        "max_rounds_allowed": 1,
        "accepted_count": sum(1 for d in decisions if d.action == "accepted"),
        "declined_count": len(disagreements_for_pi),
        "blocked_caveat_suggestions": sum(1 for d in decisions if d.action == "blocked_caveat_spam"),
        "disagreements_logged_for_pi_brief": disagreements_for_pi,
        "decisions": [asdict(d) for d in decisions],
    }


def adjudicate_honest_mixed_results(
    core_pain_point_won: bool,
    mechanism_coherent: bool,
    benchmark_outcomes: dict[str, float],
) -> MixedOutcomeVerdict:
    """PI Rule A2: If core pain-point wins & mechanism holds, keep secondary losing columns honestly as measured scope boundaries."""
    losses = [name for name, delta in sorted(benchmark_outcomes.items()) if delta < 0.0]
    if not core_pain_point_won or not mechanism_coherent:
        return MixedOutcomeVerdict(
            action="SILENT_GRAVEYARD",
            core_regime_won=False,
            secondary_losses=losses,
            framing_guidance_zh="核心痛点场景未取得实质优势或理论机理不自洽 -> 直接静默淘汰归档，不浪费人工审阅时间。",
        )
    if losses:
        return MixedOutcomeVerdict(
            action="PUBLISH_HONEST_BOUNDARY",
            core_regime_won=True,
            secondary_losses=losses,
            framing_guidance_zh=(
                f"核心目标场景显著胜出！在 `{', '.join(losses)}` 上的落后数据必须原样诚实保留在主对比表中（严禁删列或重调基线作弊），"
                "并在正文用一句话点明该场景违反了哪条适用边界条件，将其转化为极高可信度的实测边界。"
            ),
        )
    return MixedOutcomeVerdict(
        action="PUBLISH_HONEST_BOUNDARY",
        core_regime_won=True,
        secondary_losses=[],
        framing_guidance_zh="全场景一致胜出，在 Discussion 中补充理论极端失效阈值图以确保边界透明。",
    )


def run_subtraction_audit(
    before_tex: str,
    after_tex: str,
    peer_fingerprint: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Final Subtraction Pass check: catches >10% bloat, over-deletion, dropped citations, body disclaimers, & scaffolding displacement."""
    w_before = max(1, len(before_tex.split()))
    w_after = len(after_tex.split())
    growth_ratio = (w_after - w_before) / w_before
    over_deleted = w_after < max(1, int(0.40 * w_before))

    # Ensure subtraction pass never deletes `\cite{...}` or optional-argument `\citep[see]{...}` keys!
    cite_opt_re = re.compile(r"\\(?:cite[a-zA-Z*]*|parencite|textcite)\s*(?:\[[^\]]*\]\s*)*\{([^}]+)\}")
    cites_before = {k.strip() for grp in cite_opt_re.findall(before_tex) for k in grp.split(",") if k.strip()}
    cites_after = {k.strip() for grp in cite_opt_re.findall(after_tex) for k in grp.split(",") if k.strip()}
    dropped_citations = sorted(cites_before - cites_after)

    body_only = re.split(r"\\(?:sub)?section\*?\{(?:Limitations|Scope|Discussion)", after_tex, maxsplit=1)[0]
    defensive_hits: list[str] = []
    for pat in _DEFENSIVE_CAVEAT_PATTERNS:
        for m in pat.finditer(body_only):
            snippet = " ".join(body_only[max(0, m.start() - 20) : min(len(body_only), m.end() + 45)].split())
            defensive_hits.append(snippet)

    # Strip inline `$...$` math and `\;` spacing before counting prose semicolons (so `p(y; \theta)` isn't penalized!)
    prose_no_math = re.sub(r"\$[^$]*\$", " ", body_only).replace(r"\;", " ")
    semicolon_chains = [
        " ".join(s.split())[:100]
        for s in re.split(r"\n\s*\n", prose_no_math)
        if s.count(";") >= 3 and "\\begin{" not in s
    ]

    # Anti-displacement scaffolding check: ensure deleted `\paragraph` headings were NOT converted into `\textbf{...}` pseudo-headings!
    b_struct = extract_tex_structural_features(before_tex, doc_id="before")
    a_struct = extract_tex_structural_features(after_tex, doc_id="after")
    b_para = int(b_struct["features"]["f05_intro_paragraph_headings"])
    a_para = int(a_struct["features"]["f05_intro_paragraph_headings"])
    b_pseudo = int(b_struct["features"]["f06_intro_pseudo_bold_headings"])
    a_pseudo = int(a_struct["features"]["f06_intro_pseudo_bold_headings"])
    scaffolding_displaced = a_para < b_para and a_pseudo > b_pseudo

    peer_directives: list[dict[str, str]] = []
    if peer_fingerprint is not None:
        cal = compare_candidate_to_peer_fingerprint(after_tex, peer_fingerprint, before_source=before_tex)
        peer_directives = list(cal.get("directives") or [])
        if cal.get("displacement_check") and cal["displacement_check"].get("displacement_detected"):
            scaffolding_displaced = True

    return {
        "passed": (
            growth_ratio <= 0.10
            and not over_deleted
            and not dropped_citations
            and not defensive_hits
            and not semicolon_chains
            and not scaffolding_displaced
            and not peer_directives
        ),
        "words_before": w_before,
        "words_after": w_after,
        "growth_pct": round(100.0 * growth_ratio, 2),
        "bloat_flagged": growth_ratio > 0.10,
        "over_deleted": over_deleted,
        "dropped_citations": dropped_citations,
        "defensive_caveat_hits": defensive_hits,
        "semicolon_chain_paragraphs": semicolon_chains,
        "before_scaffolding_mass": b_struct["total_scaffolding_mass"],
        "after_scaffolding_mass": a_struct["total_scaffolding_mass"],
        "scaffolding_displacement_flagged": scaffolding_displaced,
        "peer_tex_directives": peer_directives,
        "subtraction_prompt": (
            "Read the manuscript fresh WITHOUT critic logs. You may ONLY delete, merge, or tighten sentences: "
            "remove defensive throat-clearing ('It is important to note...', 'We do not claim...'), promotional verbs "
            "('boasts', 'unleashes', 'harnesses', 'spearheads', 'stands as a' -> plain 'is'/'has'/'uses'), verbose wrappers "
            "('make use of' -> 'use', 'due to the fact that' -> 'because'), empty paragraph-closing recaps ('Overall / Taken "
            "together, these findings confirm...'), semicolon chains, fragmented `Why...` subheadings/pseudo-headings, "
            "`(Q1)/(Q2)` question barrages, mid-sentence bolding, and coined hyphenated buzzwords. Enforce the two-sided "
            "register floor: NEVER add contractions, colloquialisms, or rhetorical questions, and preserve agentless passive "
            "voice in Methods/Simulation Setup, mathematical triples, deductive proof signposts, and all `\\MacroName` numbers and `\\cite` keys."
        ),
    }
