"""Average permutation ranks for value and credibility, then combine them.

Tier A reports relative standing. Tier C adds an illustrative ICLR model.
Tier D has insufficient evidence for numerical rankings.
"""
from __future__ import annotations

import math
import statistics


def _log_beta(a: float, b: float) -> float:
    return math.lgamma(a) + math.lgamma(b) - math.lgamma(a + b)


def _betacf(a: float, b: float, x: float) -> float:
    max_it = 200
    eps = 3.0e-12
    fpmin = 1.0e-30
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, max_it + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def regularized_incomplete_beta(a: float, b: float, x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(a * math.log(x) + b * math.log(1.0 - x) - _log_beta(a, b))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def jeffreys_interval(wins_equiv: float, k_peers: int, level: float = 0.90) -> tuple[float, float]:
    """Compute exact two-sided Beta(w + 0.5, K - w + 0.5) Jeffreys interval via bisection."""
    if k_peers <= 0:
        return (0.0, 1.0)
    w = max(0.0, min(float(k_peers), float(wins_equiv)))
    a = w + 0.5
    b = (k_peers - w) + 0.5
    alpha_tail = (1.0 - level) / 2.0

    def _quantile(p: float) -> float:
        lo, hi = 0.0, 1.0
        for _ in range(52):
            mid = 0.5 * (lo + hi)
            if regularized_incomplete_beta(a, b, mid) < p:
                lo = mid
            else:
                hi = mid
        return 0.5 * (lo + hi)

    q_lo = 0.0 if w == 0.0 else _quantile(alpha_tail)
    q_hi = 1.0 if w == float(k_peers) else _quantile(1.0 - alpha_tail)
    return (round(q_lo, 3), round(q_hi, 3))


def _logistic(z: float) -> float:
    if z >= 0:
        ez = math.exp(-z)
        return 1.0 / (1.0 + ez)
    ez = math.exp(z)
    return ez / (1.0 + ez)


def _logit(p: float) -> float:
    p_c = max(1e-6, min(1.0 - 1e-6, p))
    return math.log(p_c / (1.0 - p_c))


def judge_harshness(candidate: str, scores: dict[str, dict]) -> list[dict]:
    diagnostics = []
    for model, rows in scores.items():
        score = rows[candidate]["score"]
        peers = [row for slot, row in rows.items() if slot != candidate]
        values = [row["score"] for row in peers]
        q1, median, q3 = statistics.quantiles(values, n=4, method="inclusive") if len(values) > 1 else values * 3
        diagnostics.append({
            "model": model, "candidate_score": score, "peer_median": median, "peer_iqr": q3 - q1,
            "peer_reject_fraction": sum(p["verdict"].endswith("REJECT") for p in peers) / len(peers),
            "candidate_percentile": 100 * sum((v < score) + 0.5 * (v == score) for v in values) / len(values),
        })
    return diagnostics


def summarize_rankings_and_duels(
    candidate_slot: str,
    stage_b_records: list[dict],
    stage_c_tasks: list[dict],
    stage_c_responses: dict[str, dict],
    sealed_manifest: dict,
    venue_meta: dict,
    tier_mode: str,
    calibrator: dict | None = None,
    include_prior_scenarios: bool = False,
    *,
    judge_scores: dict[str, dict] | None = None,
) -> dict:
    all_slots = set(sealed_manifest["slot_to_internal"].keys())
    k_peers = len(all_slots) - 1
    if k_peers < 1 or tier_mode == "D":
        return {
            "tier_mode": "D",
            "k_peers": k_peers,
            "probability": None,
            "status_note": "Descriptive Taste Card only (fewer than 6 verified usable-text peers available).",
        }

    if any(set(rows) != all_slots for rows in (judge_scores or {}).values()):
        raise ValueError("Each scoring judge must review the candidate and every frozen peer.")
    by_aspect: dict[str, list[float]] = {"value": [], "credibility": []}
    for rec in stage_b_records:
        rk = rec["ranking"]
        asp = rec["aspect"]
        c_pos = rk.index(candidate_slot) + 1
        borda_win = 1.0 - (c_pos - 1.0) / k_peers
        by_aspect.setdefault(asp, []).append(borda_win)

    if not by_aspect["value"] or not by_aspect["credibility"]:
        raise ValueError("Stage B records must include both 'value' and 'credibility' rankings.")

    q_val = sum(by_aspect["value"]) / len(by_aspect["value"])
    q_cred = sum(by_aspect["credibility"]) / len(by_aspect["credibility"])
    q_borda = 0.5 * (q_val + q_cred)
    # Supermodular harmonic-mean guard against "polished trivial safe-toy" papers!
    vh_harmonic = (2.0 * q_val * q_cred / (q_val + q_cred)) if (q_val + q_cred) > 0 else 0.0
    q_overall = 0.50 * vh_harmonic + 0.25 * q_val + 0.25 * q_cred
    safe_toy_flag = (q_cred >= 0.60 and q_val < 0.32)

    perm_spread_val = max(by_aspect["value"]) - min(by_aspect["value"])
    perm_spread_cred = max(by_aspect["credibility"]) - min(by_aspect["credibility"])

    # Stage C bidirectional antisymmetric duel aggregation (reads sealed stage_c_duels map)
    sealed_duels = sealed_manifest.get("stage_c_duels") or {}
    duels_by_anchor: dict[str, dict[str, dict]] = {}
    for t in stage_c_tasks:
        tid = t["task_id"]
        if tid not in stage_c_responses:
            continue
        meta = sealed_duels.get(tid) or t
        anc_slot = meta.get("anchor_slot")
        orient = meta.get("orientation")
        if not anc_slot or not orient:
            s1, s2 = t["slot_first"], t["slot_second"]
            if s1 == candidate_slot:
                anc_slot, orient = s2, "forward"
            elif s2 == candidate_slot:
                anc_slot, orient = s1, "reverse"
            else:
                continue
        duels_by_anchor.setdefault(anc_slot, {})[orient] = stage_c_responses[tid]

    duel_summaries: list[dict] = []
    bottlenecks: list[dict] = []
    win_credits: list[float] = []
    swap_consistent_cnt = 0

    for anc, orient_map in sorted(duels_by_anchor.items()):
        fwd = orient_map.get("forward")
        rev = orient_map.get("reverse")
        if not fwd or not rev:
            continue
        fwd_w = str(fwd.get("winner") or "").strip()
        rev_w = str(rev.get("winner") or "").strip()
        if fwd_w not in {candidate_slot, anc} or rev_w not in {candidate_slot, anc}:
            raise ValueError(f"Invalid duel winner against {anc}: forward={fwd_w!r}, reverse={rev_w!r}.")
        fwd_win = 1 if fwd_w == candidate_slot else -1
        rev_win = 1 if rev_w == candidate_slot else -1
        is_swap_consistent = fwd_win == rev_win
        if is_swap_consistent:
            swap_consistent_cnt += 1
        anti_vote = (fwd_win + rev_win) / 2.0  # +1 WIN, 0 order-flip TIE, -1 LOSS
        u_credit = 0.5 * (1.0 + anti_vote)
        win_credits.append(u_credit)

        outcome_lbl = "WIN" if u_credit == 1.0 else ("TIE" if u_credit == 0.5 else "LOSS")
        int_key = sealed_manifest["slot_to_internal"].get(anc, anc)
        p_info = (sealed_manifest.get("peer_metadata") or {}).get(int_key, {})

        obj_fwd = fwd.get(f"objection_against_{candidate_slot}", "")
        obj_rev = rev.get(f"objection_against_{candidate_slot}", "")
        def_fwd = fwd.get(f"defense_for_{candidate_slot}", "") or rev.get(f"defense_for_{candidate_slot}", "")
        dec_factor = fwd.get("decisive_factor") or rev.get("decisive_factor") or ""

        duel_summaries.append(
            {
                "anchor_slot": anc,
                "peer_title": p_info.get("title", int_key),
                "peer_year": p_info.get("year"),
                "outcome": outcome_lbl,
                "win_credit": u_credit,
                "swap_consistent": is_swap_consistent,
                "objection_raised": obj_fwd or obj_rev,
                "evidence_bound_defense": def_fwd,
                "decisive_flip_factor": dec_factor,
            }
        )
        if u_credit < 1.0 and (obj_fwd or obj_rev):
            bottlenecks.append(
                {
                    "bottleneck_id": f"BN-{len(bottlenecks) + 1:02d}",
                    "impact_weight": 1.0 if u_credit == 0.0 else 0.5,
                    "against_peer": p_info.get("title", anc),
                    "objection": obj_fwd or obj_rev,
                    "defense_gap": def_fwd,
                    "counterfactual_fix": dec_factor,
                }
            )

    bottlenecks.sort(key=lambda b: -b["impact_weight"])
    duel_win_rate = (sum(win_credits) / len(win_credits)) if win_credits else None
    swap_rate = (swap_consistent_cnt / len(win_credits)) if win_credits else None

    val_ci = jeffreys_interval(q_val * k_peers, k_peers, level=0.90)
    cred_ci = jeffreys_interval(q_cred * k_peers, k_peers, level=0.90)
    ov_ci = jeffreys_interval(q_overall * k_peers, k_peers, level=0.90)
    borda_ci = jeffreys_interval(q_borda * k_peers, k_peers, level=0.90)

    if q_overall >= 0.72 and not safe_toy_flag:
        band = "High composite standing (at least 0.72)"
    elif q_overall >= 0.42 and not safe_toy_flag:
        band = "Intermediate composite standing (0.42 to below 0.72)"
    elif safe_toy_flag:
        band = "Credible Execution / Below-Cohort Novelty (Safe-Toy Warning)"
    else:
        band = "Low composite standing (below 0.42)"

    # Tier C calibrator MUST consume symmetric Borda win-share q_borda = 0.5 * (q_val + q_cred) for the illustrative model.
    calibrated_prob = None
    if tier_mode == "C" and calibrator is not None:
        pi_v = float(venue_meta.get("base_rate") or 0.317)
        pi_tr = float(calibrator.get("source_base_rate", 0.318))
        b0 = float(calibrator.get("intercept", -2.42))
        s1 = float(calibrator.get("slope_borda", 3.35))
        prior_shift = _logit(pi_v) - _logit(pi_tr)
        p_mid = _logistic(b0 + s1 * q_borda + prior_shift)
        p_lo = _logistic(b0 + s1 * borda_ci[0] + prior_shift)
        p_hi = _logistic(b0 + s1 * borda_ci[1] + prior_shift)
        calibrated_prob = {
            "p_accept": round(p_mid, 3),
            "ci_90": [round(p_lo, 3), round(p_hi, 3)],
            "borda_win_share_input": round(q_borda, 3),
            "venue_base_rate": pi_v,
            "provenance": calibrator.get("validation_provenance"),
        }

    scenarios = None
    if include_prior_scenarios:
        pi_base = float(venue_meta.get("base_rate") or 0.15)
        scenarios = {
            "disclaimer": "Illustrative Bayes prior-odds sensitivity table ONLY (unobserved reject distribution f_0 is non-identifiable from accepted-only cohorts).",
            "assumed_prior": pi_base,
            "hypothetical_lr_0_5": round((pi_base * 0.5) / (1.0 - pi_base + pi_base * 0.5), 3),
            "hypothetical_lr_1_0": round(pi_base, 3),
            "hypothetical_lr_2_5": round((pi_base * 2.5) / (1.0 - pi_base + pi_base * 2.5), 3),
        }

    return {
        "tier_mode": tier_mode,
        "k_peers": k_peers,
        "positioning_band": band,
        "safe_toy_warning": safe_toy_flag,
        "scientific_value": {
            "peer_win_fraction": round(q_val, 3),
            "equiv_wins": f"{q_val * k_peers:.1f}/{k_peers}",
            "jeffreys_90_ci": list(val_ci),
            "permutation_spread": round(perm_spread_val, 3),
        },
        "evidence_credibility": {
            "peer_win_fraction": round(q_cred, 3),
            "equiv_wins": f"{q_cred * k_peers:.1f}/{k_peers}",
            "jeffreys_90_ci": list(cred_ci),
            "permutation_spread": round(perm_spread_cred, 3),
        },
        "composite_standing": {
            "peer_win_fraction": round(q_overall, 3),
            "jeffreys_90_ci": list(ov_ci),
        },
        "pairwise_arbitration": {
            "anchors_tested": len(win_credits),
            "antisymmetric_win_rate": round(duel_win_rate, 3) if duel_win_rate is not None else None,
            "order_swap_consistency": round(swap_rate, 3) if swap_rate is not None else None,
            "duels": duel_summaries,
        },
        "bottlenecks": bottlenecks,
        "judge_harshness": judge_harshness(candidate_slot, judge_scores or {}),
        "calibrated_conference_probability": calibrated_prob,
        "illustrative_prior_scenarios": scenarios,
    }


def compare_frozen_cohort_runs(run_v1: dict, run_v2: dict, strict_frozen: bool = False) -> dict:
    """Compare baseline positioning.json vs. revised positioning.json on a frozen peer cohort."""
    coh1 = run_v1.get("cohort") or {}
    coh2 = run_v2.get("cohort") or {}
    if coh1.get("venue_code") != coh2.get("venue_code"):
        raise ValueError(
            f"Cannot compare runs across different venues: {coh1.get('venue_code')!r} vs. {coh2.get('venue_code')!r}."
        )

    s1 = run_v1.get("standing") or {}
    s2 = run_v2.get("standing") or {}
    if s1.get("tier_mode") == "D" or s2.get("tier_mode") == "D":
        raise ValueError("Cannot compute numeric rank deltas on Tier D (Descriptive Taste-Card-only) runs.")

    c1 = [p.get("id") for p in (coh1.get("peers") or [])]
    c2 = [p.get("id") for p in (coh2.get("peers") or [])]
    sha1, sha2 = coh1.get("cohort_sha256"), coh2.get("cohort_sha256")
    sha_match = bool(sha1 and sha2 and sha1 == sha2)
    cohort_frozen = bool(c1 == c2 and len(c1) > 0 and sha_match)
    if strict_frozen and not cohort_frozen:
        raise ValueError("Strict frozen-cohort comparison failed: peer IDs or full-text `cohort_sha256` changed between runs!")

    v1_val = (s1.get("scientific_value") or {}).get("peer_win_fraction", 0.0)
    v2_val = (s2.get("scientific_value") or {}).get("peer_win_fraction", 0.0)
    v1_cred = (s1.get("evidence_credibility") or {}).get("peer_win_fraction", 0.0)
    v2_cred = (s2.get("evidence_credibility") or {}).get("peer_win_fraction", 0.0)
    v1_ov = (s1.get("composite_standing") or {}).get("peer_win_fraction", 0.0)
    v2_ov = (s2.get("composite_standing") or {}).get("peer_win_fraction", 0.0)

    b1_set = {(b.get("against_peer", ""), b.get("objection", "")) for b in (s1.get("bottlenecks") or [])}
    b2_set = {(b.get("against_peer", ""), b.get("objection", "")) for b in (s2.get("bottlenecks") or [])}

    return {
        "schema_version": "pa.delta/1",
        "venue_code": coh1.get("venue_code"),
        "cohort_frozen": cohort_frozen,
        "warning": None if cohort_frozen else "Peer cohorts differ between v1 and v2 (use --freeze-from v1/cohort.json for strictly paired deltas)!",
        "scientific_value_delta": round(v2_val - v1_val, 3),
        "evidence_credibility_delta": round(v2_cred - v1_cred, 3),
        "composite_standing_delta": round(v2_ov - v1_ov, 3),
        "before_band": s1.get("positioning_band"),
        "after_band": s2.get("positioning_band"),
        "resolved_objections_count": len(b1_set - b2_set),
        "remaining_objections_count": len(b1_set & b2_set),
        "new_objections_count": len(b2_set - b1_set),
    }
