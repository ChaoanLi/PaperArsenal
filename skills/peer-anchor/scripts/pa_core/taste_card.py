"""Deterministic Venue Taste Card and Editorial / Desk-Reject Veto Screening.

Computed strictly BEFORE any LLM comparative ranking so candidate evaluation never
contaminates the empirical description of the target venue or funding program.
"""
from __future__ import annotations

import math
import re
import statistics

from .similarity import TOKEN_RE, tokenize_scientific

THEOREM_ENV_RE = re.compile(r"\\begin\s*\{\s*(?:theorem|thm|lemma|lem|proposition|prop|corollary|cor)\*?\s*\}", re.I)
PROOF_BLOCK_RE = re.compile(r"\\begin\s*\{\s*proof\b.*?\}(.*?)\\end\s*\{\s*proof\s*\}", re.I | re.S)
REAL_DATA_CUE_RE = re.compile(
    r"\b(?:real[- ]data|case\s+study|empirical\s+application|benchmark\s+datasets?|clinical\s+trial|observational\s+data)\b",
    re.I,
)
THEORY_CUE_RE = re.compile(
    r"\b(?:theorem|minimax|asymptotic|convergence\s+rate|consistency|lower\s+bound|upper\s+bound|lemma|proposition)\b",
    re.I,
)
REPRO_CUE_RE = re.compile(
    r"\b(?:github\.com|code\s+is\s+available|reproducib(?:le|ility)|open[- ]source|supplementary\s+code)\b",
    re.I,
)
BROADER_IMPACT_RE = re.compile(r"\b(?:broader\s+impacts?|education|outreach|open[- ]source\s+software|dissemination)\b", re.I)
REPLICATION_RE = re.compile(r"\b(\d{2,5})\s+(?:monte\s+carlo\s+)?(?:replications?|replicates?|trials?|runs?)\b", re.I)
MECHANISM_FIG_CUE_RE = re.compile(
    r"\b(?:overview|mechanism|architecture|pipeline|failure|contrast|schematic|diagram|illustration|workflow|geometry)\b",
    re.I,
)
FIG_ENV_RE = re.compile(r"\\begin\s*\{\s*(figure\*?)\s*\}(.*?)\\end\s*\{\s*\1\s*\}", re.I | re.S)


def _is_explanatory_mechanism_fig(fig_body: str) -> bool:
    low = fig_body.lower()
    is_pgfplot_axis = ("\\begin{axis}" in low) or ("\\addplot" in low) or ("pgfplots" in low)
    if "tikz" in low and not is_pgfplot_axis:
        return True
    return bool(MECHANISM_FIG_CUE_RE.search(fig_body)) and not is_pgfplot_axis


def extract_peer_title_and_figure1_norms(peers: list[dict]) -> dict:
    """Compute empirical peer title word/colon norms and Figure-1 hero/mechanism layout prevalence."""
    title_words: list[float] = []
    colon_titles = 0
    question_titles = 0
    tex_peers_with_fig = 0
    double_col_fig1 = 0
    mechanism_fig1 = 0

    for p in peers:
        t = str(p.get("title") or "").strip()
        if t:
            title_words.append(float(len(t.split())))
            if ":" in t:
                colon_titles += 1
            if "?" in t:
                question_titles += 1
        ft = str(p.get("full_text") or "")
        m_fig = FIG_ENV_RE.search(ft)
        if m_fig:
            tex_peers_with_fig += 1
            if m_fig.group(1).endswith("*"):
                double_col_fig1 += 1
            body = m_fig.group(2)
            if _is_explanatory_mechanism_fig(body):
                mechanism_fig1 += 1

    t_cnt = len(title_words)
    return {
        "peer_title_words_iqr": _median_iqr(title_words),
        "peer_colon_title_prevalence": round(colon_titles / t_cnt, 2) if t_cnt else None,
        "peer_question_title_prevalence": round(question_titles / t_cnt, 2) if t_cnt else None,
        "peers_with_tex_figure1": tex_peers_with_fig,
        "double_col_hero_fig1_prevalence": round(double_col_fig1 / tex_peers_with_fig, 2) if tex_peers_with_fig else None,
        "mechanism_fig1_prevalence": round(mechanism_fig1 / tex_peers_with_fig, 2) if tex_peers_with_fig else None,
    }


def _median_iqr(vals: list[float]) -> dict | None:
    if not vals:
        return None
    s = sorted(vals)
    n = len(s)
    med = statistics.median(s)
    q1 = s[max(0, (n - 1) // 4)]
    q3 = s[min(n - 1, (3 * (n - 1)) // 4)]
    return {"median": round(med, 1), "iqr": [round(q1, 1), round(q3, 1)], "n": n}


def inspect_candidate_structure(text: str, venue_meta: dict) -> dict:
    # Split main body vs appendix if LaTeX \appendix or Markdown # Appendix exists
    m_app = re.search(r"\\appendix\b|^#+\s+Appendix\b", text, flags=re.I | re.M)
    main_txt = text[: m_app.start()] if m_app else text
    app_txt = text[m_app.start() :] if m_app else ""

    main_words = len(TOKEN_RE.findall(main_txt))
    app_words = len(TOKEN_RE.findall(app_txt))
    # Approximate formatted pages (~360 raw tokens/page for single-col journal, ~550 for 2-col ML conference)
    w_per_page = 520.0 if venue_meta.get("kind") == "conference" else 350.0
    est_main_pages = round(max(1.0, main_words / w_per_page), 1)

    thm_count = len(THEOREM_ENV_RE.findall(text)) or len(re.findall(r"(?m)^\s*(?:\*\*|#+\s*)(?:Theorem|Proposition|Lemma)\s+\d+", text))
    main_proof_words = sum(len(TOKEN_RE.findall(m.group(1))) for m in PROOF_BLOCK_RE.finditer(main_txt))
    app_proof_words = sum(len(TOKEN_RE.findall(m.group(1))) for m in PROOF_BLOCK_RE.finditer(app_txt))

    fig_blocks = FIG_ENV_RE.findall(text)
    fig_count = len(fig_blocks) or len(re.findall(r"!\[[^\]]*\]\([^)]+\)", text))
    has_mechanism_fig = any(_is_explanatory_mechanism_fig(b) for _, b in fig_blocks)
    tab_count = len(re.findall(r"\\begin\s*\{\s*table\*?\s*\}", text))
    has_real_data = bool(REAL_DATA_CUE_RE.search(text))
    has_theory = thm_count > 0 or bool(THEORY_CUE_RE.search(text))
    has_repro = bool(REPRO_CUE_RE.search(text))
    has_broader = bool(BROADER_IMPACT_RE.search(text))
    reps = [int(m.group(1)) for m in REPLICATION_RE.finditer(text)]

    return {
        "main_words": main_words,
        "appendix_words": app_words,
        "estimated_main_pages": est_main_pages,
        "theorem_family_count": thm_count,
        "main_proof_words": main_proof_words,
        "appendix_proof_words": app_proof_words,
        "figure_count": fig_count,
        "has_mechanism_figure": has_mechanism_fig,
        "table_count": tab_count,
        "has_real_data_signal": has_real_data,
        "has_theory_signal": has_theory,
        "has_reproducibility_signal": has_repro,
        "has_broader_impacts_signal": has_broader,
        "detected_replications": max(reps) if reps else None,
    }


def _leave_one_out_scope_percentile(cand_text: str, peers: list[dict]) -> float | None:
    if len(peers) < 4:
        return None
    vecs: list[dict[str, float]] = []
    for p in peers:
        toks = set(tokenize_scientific(f"{p.get('title', '')} {p.get('abstract', '')}"))
        norm = math.sqrt(len(toks)) or 1.0
        vecs.append({t: 1.0 / norm for t in toks})

    c_toks = set(tokenize_scientific(cand_text[:10000]))
    c_norm = math.sqrt(len(c_toks)) or 1.0
    c_vec = {t: 1.0 / c_norm for t in c_toks}

    def _mean_cos_to_others(target: dict[str, float], others: list[dict[str, float]]) -> float:
        if not others:
            return 0.0
        tot = 0.0
        for ov in others:
            tot += sum(val * ov.get(k, 0.0) for k, val in target.items())
        return tot / len(others)

    cand_sim = _mean_cos_to_others(c_vec, vecs)
    loo_sims = [_mean_cos_to_others(vecs[i], vecs[:i] + vecs[i + 1 :]) for i in range(len(vecs))]
    below = sum(1 for s in loo_sims if s <= cand_sim)
    return round(100.0 * below / len(loo_sims), 1)


def compute_taste_card_and_vetoes(cand_text: str, cohort: dict, venue_meta: dict) -> tuple[dict, list[dict]]:
    peers = cohort.get("peers") or []
    cand_feat = inspect_candidate_structure(cand_text, venue_meta)

    abs_lengths: list[float] = []
    peer_real_data = 0
    peer_theory = 0
    peer_repro = 0
    peer_with_text = 0
    grant_amounts: list[float] = []

    for p in peers:
        blob = f"{p.get('title', '')} {p.get('abstract', '')} {p.get('full_text', '')}".strip()
        if p.get("abstract"):
            abs_lengths.append(float(len(TOKEN_RE.findall(p["abstract"]))))
        if len(blob) >= 60:
            peer_with_text += 1
            if REAL_DATA_CUE_RE.search(blob):
                peer_real_data += 1
            if THEORY_CUE_RE.search(blob):
                peer_theory += 1
            if REPRO_CUE_RE.search(blob):
                peer_repro += 1
        amt = str(p.get("amount_usd") or "").replace(",", "").replace("$", "").strip()
        if amt.isdigit():
            grant_amounts.append(float(amt))

    denom = max(1, peer_with_text)
    scope_pct = _leave_one_out_scope_percentile(cand_text, peers)
    title_fig1_norms = extract_peer_title_and_figure1_norms(peers)

    taste_card = {
        "venue_code": cohort.get("venue_code"),
        "venue_name": cohort.get("venue_name"),
        "venue_kind": venue_meta.get("kind", "journal"),
        "peers_analyzed": len(peers),
        "peers_with_abstract_or_text": peer_with_text,
        "historical_base_rate": venue_meta.get("base_rate"),
        "historical_base_rate_source": venue_meta.get("base_rate_source"),
        "typical_pages_iqr": venue_meta.get("typical_pages_iqr"),
        "peer_abstract_words": _median_iqr(abs_lengths),
        "peer_title_and_figure1_norms": title_fig1_norms,
        "peer_real_data_prevalence": round(peer_real_data / denom, 2) if peer_with_text else None,
        "peer_theory_prevalence": round(peer_theory / denom, 2) if peer_with_text else None,
        "peer_repro_mention_prevalence": round(peer_repro / denom, 2) if peer_with_text else None,
        "grant_award_usd_iqr": _median_iqr(grant_amounts),
        "candidate_scope_alignment_percentile": scope_pct,
        "candidate_features": cand_feat,
    }

    vetoes: list[dict] = []
    if scope_pct is None:
        vetoes.append(
            {
                "flag_id": "VETO_SCOPE_FIT",
                "severity": "moderate",
                "status": "unverified",
                "detail": "Topical cohesion percentile unavailable (<4 usable peers in cohort); verify venue scope manually rather than assuming fit.",
            }
        )
    elif scope_pct < 10.0:
        vetoes.append(
            {
                "flag_id": "VETO_SCOPE_FIT",
                "severity": "high",
                "status": "flagged",
                "detail": f"Candidate topical similarity to matched {cohort.get('venue_code')} cohort falls below the 10th percentile ({scope_pct}%) of leave-one-out peer cohesion; verify journal/program fit.",
            }
        )
    else:
        vetoes.append(
            {
                "flag_id": "VETO_SCOPE_FIT",
                "severity": "low",
                "status": "clear",
                "detail": "Topical alignment sits within the matched venue cohort envelope.",
            }
        )

    page_lim = venue_meta.get("main_body_page_limit")
    if page_lim and cand_feat["estimated_main_pages"] > page_lim + 1.5:
        vetoes.append(
            {
                "flag_id": "VETO_PAGE_BUDGET",
                "severity": "high",
                "status": "flagged",
                "detail": f"Estimated main-body length (~{cand_feat['estimated_main_pages']} pp) exceeds conference limit ({page_lim} pp); desk-reject risk.",
            }
        )
    elif page_lim and cand_feat["estimated_main_pages"] < max(3, page_lim - 2.5):
        vetoes.append(
            {
                "flag_id": "VETO_UNDERLENGTH_DRAFT",
                "severity": "high",
                "status": "flagged",
                "detail": f"Estimated main-body length (~{cand_feat['estimated_main_pages']} pp) is substantially shorter than typical {page_lim}-page submissions.",
            }
        )

    if venue_meta.get("expects_real_data") and not cand_feat["has_real_data_signal"]:
        vetoes.append(
            {
                "flag_id": "VETO_MISSING_APPLICATION",
                "severity": "high",
                "status": "flagged",
                "detail": f"{cohort.get('venue_code')} routinely expects a substantive real-data application or benchmark study, which was not detected in the draft.",
            }
        )

    if venue_meta.get("expects_formal_proofs") and cand_feat["theorem_family_count"] == 0:
        vetoes.append(
            {
                "flag_id": "VETO_MISSING_THEORY",
                "severity": "high",
                "status": "flagged",
                "detail": f"{cohort.get('venue_code')} expects formal theoretical statements and proofs, but 0 theorem/proposition environments were detected.",
            }
        )

    if venue_meta.get("requires_repro_statement") and not cand_feat["has_reproducibility_signal"]:
        vetoes.append(
            {
                "flag_id": "VETO_REPRODUCIBILITY_STATEMENT",
                "severity": "moderate",
                "status": "flagged",
                "detail": f"{cohort.get('venue_code')} expects reproducible code/data availability documentation (e.g., JASA ACS / NeurIPS checklist).",
            }
        )

    if venue_meta.get("requires_broader_impacts") and not cand_feat["has_broader_impacts_signal"]:
        vetoes.append(
            {
                "flag_id": "VETO_NSF_BROADER_IMPACTS",
                "severity": "high",
                "status": "flagged",
                "detail": "NSF proposals require an explicit Broader Impacts section alongside Intellectual Merit; no Broader Impacts heading/cue was detected.",
            }
        )

    mech_prev = title_fig1_norms.get("mechanism_fig1_prevalence")
    peer_fig1_n = int(title_fig1_norms.get("peers_with_tex_figure1") or 0)
    if cand_feat["figure_count"] >= 3 and not cand_feat["has_mechanism_figure"] and peer_fig1_n >= 3 and (mech_prev is not None and mech_prev >= 0.5):
        vetoes.append(
            {
                "flag_id": "VETO_ZERO_MECHANISM_FIGURE",
                "severity": "moderate",
                "status": "flagged",
                "detail": f"Draft contains {cand_feat['figure_count']} figures with 0 mechanism/failure-contrast diagram while {int(round(mech_prev * 100))}% of {peer_fig1_n} matched `.tex` peers open with one.",
            }
        )

    return taste_card, vetoes
