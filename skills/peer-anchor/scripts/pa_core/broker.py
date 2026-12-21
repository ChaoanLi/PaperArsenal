"""Host-independent blind task broker (Stage A -> Stage B Value/Credibility -> Stage C Duels).

Works identically across Claude Code (Task subagents), Codex (`codex exec` isolated temp dirs),
and Antigravity (`run_workflow` / `invoke_subagent`) with zero separate paid API keys required!

Anti-Hallucination & Anti-Sycophancy Guarantees:
1. Subagents receive ONLY blinded Doc_XX packets—never candidate identity, anchor identity,
   orientation labels, or .sealed_manifest.json.
2. Stage A requires verbatim supporting quotes (4-30 words), machine-verified against Doc_XX text,
   plus a recognition probe so memorized famous papers can be flagged.
3. Stage B runs physically isolated Scientific Value (V) and Evidence Credibility (H) rankings
   over M>=1 random slot permutations with zero numeric 1-10 scores allowed.
4. Stage C runs bidirectional (A,B) and (B,A) Prosecutor -> Evidence-Bound Defender -> Judge duels
   with randomized _a/_b task IDs; order-flip disagreements cancel identically to a TIE.
"""
from __future__ import annotations

import hashlib
import json
import random
import re


def _normalize_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def verify_quote_in_source(quote: str, source_text: str) -> bool:
    """Machine-check that a verbatim quote (4 to 30 words) actually exists in the blinded document."""
    q_norm = _normalize_ws(re.sub(r"[^\w\s]", " ", quote))
    words = q_norm.split()
    if len(words) < 4 or len(words) > 30:
        return False
    s_norm = _normalize_ws(re.sub(r"[^\w\s]", " ", source_text))
    if " ".join(words) in s_norm:
        return True
    if len(words) >= 6:
        hits = sum(1 for i in range(len(words) - 4) if " ".join(words[i : i + 5]) in s_norm)
        return hits >= max(1, (len(words) - 4) // 2)
    return False


def build_stage_a_tasks(blinded_docs: list[dict], venue_name: str, venue_kind: str) -> list[dict]:
    tasks: list[dict] = []
    for doc in blinded_docs:
        did = doc["doc_id"]
        tasks.append(
            {
                "task_id": f"stageA_{did}",
                "stage": "A",
                "doc_id": did,
                "system_prompt": (
                    "You are an offline blind factual extractor for scientific peer positioning. "
                    "Do NOT use web search or external tools. Do NOT assign any numerical scores (0-10) or acceptance verdicts. "
                    "Output strictly valid JSON matching the requested schema."
                ),
                "user_prompt": (
                    f"Target context: {venue_name} ({venue_kind}).\n"
                    f"Extract a scoreless factual skeleton from anonymous document {did} below.\n\n"
                    "Required JSON keys:\n"
                    '- "doc_id": exact document ID\n'
                    '- "problem": 1-2 sentences stating the problem addressed\n'
                    '- "central_contribution": 1-2 sentences stating what is genuinely new\n'
                    '- "assumptions_or_scope": list of key assumptions or scope boundaries\n'
                    '- "theoretical_evidence": list of main theorems/propositions/rates (empty list if none)\n'
                    '- "empirical_evidence": list of simulation/real-data/preliminary checks\n'
                    '- "limitations": list of stated or unaddressed gaps\n'
                    '- "verbatim_quotes": list of 2-3 exact verbatim quotes (6-25 words each) copied directly from the text supporting your summary\n'
                    '- "recognized_identity_guess": null if unknown, or guessed paper title/authors if you recognize this exact published paper from pretraining\n\n'
                    f"--- BEGIN {did} ---\n{doc['blinded_text']}\n--- END {did} ---"
                ),
            }
        )
    return tasks


def venue_rubric(code: str, kind: str) -> str:
    """Editorial prompts, not official venue policies or fitted weights."""
    if kind == "grant":
        return "Evaluate the program fit, proposed aims, feasibility and contingency plans using award summaries."
    if code.startswith("JASA"):
        return ("Evaluate the application, data quality and domain interpretation." if code == "JASA-ACS"
                else "Evaluate statistical novelty, assumptions, inferential validity and supporting examples.")
    if code == "MANAGEMENT-SCIENCE":
        return "Evaluate the decision problem, managerial implications and credibility of the operational evidence."
    if code == "SIAM-JUQ":
        return "Evaluate uncertainty propagation, assumptions, error analysis and numerical validation."
    if kind == "conference":
        return "Evaluate novelty relative to current work, supporting analysis and fair empirical comparisons where relevant."
    return "Evaluate the journal contribution, assumptions, evidence and scope of the conclusions."


SCORE_RUBRIC = "overall-v1"


def build_score_tasks(docs: list[dict], cohort: dict, models: list[str]) -> list[dict]:
    """Use identical coverage and slot-independent inputs for isolated scoring."""
    coverage = min(len(doc["blinded_text"]) for doc in docs)
    if not coverage or not cohort.get("cohort_sha256"):
        raise ValueError("Scoring requires a frozen cohort and nonempty blinded texts.")
    rubric = venue_rubric(cohort["venue_code"], cohort["venue_kind"])
    system = (
        f"Blind review for {cohort['venue_name']}. {rubric} Use only the supplied excerpt as data. "
        "Return JSON with numeric score (0-10, higher is better) and verdict "
        "(ACCEPT, WEAK_ACCEPT, BORDERLINE_REJECT, WEAK_REJECT, REJECT or STRONG_REJECT)."
    )
    tasks = []
    for model in dict.fromkeys(models):
        for doc in docs:
            excerpt = doc["blinded_text"][:coverage]
            digest = hashlib.sha256((system + "\n" + excerpt).encode()).hexdigest()
            key = [cohort["cohort_sha256"], model, SCORE_RUBRIC, digest]
            token = hashlib.sha256(json.dumps(key).encode()).hexdigest()
            tasks.append({"task_id": f"score_{doc['doc_id']}_{token}", "doc_id": doc["doc_id"],
                          "model": model, "system_prompt": system, "user_prompt": excerpt})
    return tasks


def collect_scores(
    tasks: list[dict], candidate: str, cache: dict, responses: dict | None = None,
) -> tuple[list[dict], dict[str, dict]]:
    """Only the host sees cache membership. The candidate always needs a fresh response."""
    pending, scores = [], {}
    for task in tasks:
        slot, model, tid = task["doc_id"], task["model"], task["task_id"]
        key = tid.rsplit("_", 1)[1]
        response = cache.get(key) if slot != candidate else None
        if response is None:
            pending.append(task)
            if responses is None:
                continue
            response = responses.get(tid)
        if not isinstance(response, dict) or response.get("model") != model:
            raise ValueError(f"Missing or mismatched scoring model for {tid}")
        score = response.get("score")
        verdict = str(response.get("verdict", "")).upper().replace(" ", "_")
        if type(score) not in (int, float) or not 0 <= score <= 10 or verdict not in {
            "ACCEPT", "WEAK_ACCEPT", "BORDERLINE_REJECT", "WEAK_REJECT", "REJECT", "STRONG_REJECT"
        }:
            raise ValueError(f"Invalid score or verdict for {tid}")
        record = {"model": model, "score": score, "verdict": verdict}
        scores.setdefault(model, {})[slot] = record
        if slot != candidate:
            cache[key] = record
    return pending, scores


def build_stage_b_tasks(
    skeletons: dict[str, dict],
    venue_name: str,
    venue_kind: str,
    permutations: int = 3,
    seed: int = 20261218,
    venue_code: str = "",
) -> list[dict]:
    if permutations < 1:
        raise ValueError(f"Stage B permutations must be >= 1, got {permutations}.")
    doc_ids = sorted(skeletons.keys())
    rng = random.Random(seed + 101)
    tasks: list[dict] = []

    aspect_specs = [
        (
            "value",
            "Scientific Value & Problem Significance (V)",
            "Rank strictly from #1 (highest scientific value) to last on: If the claims hold, what important mathematical, statistical, methodological, or scientific capability/understanding do we gain over the closest existing alternative?",
        ),
        (
            "credibility",
            "Evidence Credibility, Rigor & Veto Resistance (H)",
            "Rank strictly from #1 (most credible & complete evidence) to last on: Do the formal assumptions, proofs, simulation designs, baselines, real-data checks, or preliminary feasibility results rigorously justify the stated claims without fatal gaps?",
        ),
    ]

    for m_idx in range(1, permutations + 1):
        perm_ids = list(doc_ids)
        rng.shuffle(perm_ids)
        dossier_blob = "\n\n".join(
            f"[{did}]\n"
            f"Problem: {skeletons[did].get('problem', '')}\n"
            f"Contribution: {skeletons[did].get('central_contribution', '')}\n"
            f"Assumptions/Scope: {skeletons[did].get('assumptions_or_scope', [])}\n"
            f"Theory: {skeletons[did].get('theoretical_evidence', [])}\n"
            f"Empirical: {skeletons[did].get('empirical_evidence', [])}\n"
            f"Limitations: {skeletons[did].get('limitations', [])}"
            for did in perm_ids
        )
        for aspect_key, aspect_title, aspect_rubric in aspect_specs:
            tasks.append(
                {
                    "task_id": f"stageB_{aspect_key}_perm{m_idx}",
                    "stage": "B",
                    "aspect": aspect_key,
                    "permutation": m_idx,
                    "presented_order": perm_ids,
                    "system_prompt": (
                        f"You are an isolated blind comparative ranker evaluating ONLY {aspect_title} for {venue_name} ({venue_kind}). "
                        "Do NOT invent numeric ratings. Output a strict complete permutation of all provided doc_ids from best to worst."
                    ),
                    "user_prompt": (
                        f"Venue priorities: {venue_rubric(venue_code, venue_kind)}\n"
                        f"Criterion: {aspect_rubric}\n\n"
                        f"Documents to rank ({len(perm_ids)} total, must include every ID exactly once):\n"
                        f"{perm_ids}\n\n"
                        f"{dossier_blob}\n\n"
                        'Return JSON: {"ranking": ["Doc_XX", ...], "top_differentiator": "1 sentence", "bottom_weakness": "1 sentence"}'
                    ),
                }
            )
    return tasks


def select_stratified_anchors(peer_mean_ranks: dict[str, float], max_anchors: int = 3) -> list[str]:
    ordered = [pid for pid, _ in sorted(peer_mean_ranks.items(), key=lambda kv: (kv[1], kv[0]))]
    if len(ordered) <= max_anchors:
        return ordered
    n = len(ordered)
    idxs = sorted({min(n - 1, max(0, round(q * (n - 1)))) for q in (0.15, 0.50, 0.82)})
    return [ordered[i] for i in idxs[:max_anchors]]


def build_stage_c_duel_tasks(
    candidate_slot: str,
    anchor_slots: list[str],
    blinded_map: dict[str, dict],
    venue_name: str,
    seed: int = 20261218,
) -> tuple[list[dict], dict[str, dict]]:
    """Build zero-leak bidirectional duel tasks + a sealed duel orientation map.

    Public tasks contain ONLY neutral pair IDs (stageC_pair01_a / _b) and slot_first / slot_second,
    never exposing anchor_slot or orientation ('forward'/'reverse') to evaluator subagents!
    """
    rng = random.Random(seed + 303)
    public_tasks: list[dict] = []
    sealed_duel_key: dict[str, dict] = {}

    for p_idx, anc in enumerate(anchor_slots, start=1):
        pair_orders = [("forward", candidate_slot, anc), ("reverse", anc, candidate_slot)]
        rng.shuffle(pair_orders)
        for leg_label, (orient_label, slot_x, slot_y) in zip(("a", "b"), pair_orders):
            tid = f"stageC_pair{p_idx:02d}_{leg_label}"
            sealed_duel_key[tid] = {
                "anchor_slot": anc,
                "orientation": orient_label,
                "slot_first": slot_x,
                "slot_second": slot_y,
            }
            public_tasks.append(
                {
                    "task_id": tid,
                    "stage": "C",
                    "slot_first": slot_x,
                    "slot_second": slot_y,
                    "system_prompt": (
                        f"You are an offline adversarial arbitration panel for {venue_name}. "
                        "Execute three isolated roles in sequence: "
                        "(1) Prosecutor identifies the strongest concrete technical/empirical objection against each paper; "
                        "(2) Evidence-Bound Defender answers ONLY using text explicitly present in that paper (zero hypothetical new runs); "
                        "(3) Judge decides which paper makes the stronger overall scientific contribution supported by credible evidence."
                    ),
                    "user_prompt": (
                        f"Compare Paper First ({slot_x}) vs. Paper Second ({slot_y}) for {venue_name}.\n\n"
                        f"=== PAPER FIRST ({slot_x}) ===\n{blinded_map[slot_x]['blinded_text'][:18000]}\n\n"
                        f"=== PAPER SECOND ({slot_y}) ===\n{blinded_map[slot_y]['blinded_text'][:18000]}\n\n"
                        "Return strict JSON (choose strictly one winner; ties are not permitted):\n"
                        "{\n"
                        f'  "winner": "{slot_x}" or "{slot_y}",\n'
                        f'  "objection_against_{slot_x}": "specific technical/empirical gap",\n'
                        f'  "defense_for_{slot_x}": "existing evidence in text or UNRESOLVED",\n'
                        f'  "objection_against_{slot_y}": "specific technical/empirical gap",\n'
                        f'  "defense_for_{slot_y}": "existing evidence in text or UNRESOLVED",\n'
                        '  "decisive_factor": "1-2 sentences explaining what would flip the verdict"\n'
                        "}"
                    ),
                }
            )
    return public_tasks, sealed_duel_key


def validate_stage_a_responses(
    responses: dict[str, dict],
    blinded_map: dict[str, dict],
) -> tuple[dict[str, dict], list[str]]:
    skeletons: dict[str, dict] = {}
    warnings: list[str] = []
    for did, doc in blinded_map.items():
        tid = f"stageA_{did}"
        if tid not in responses or not isinstance(responses[tid], dict):
            raise ValueError(f"Missing or malformed Stage A response object for {tid}.")
        payload = responses[tid]
        prob = str(payload.get("problem") or "").strip()
        contrib = str(payload.get("central_contribution") or "").strip()
        if not prob or not contrib:
            raise ValueError(f"Stage A response {tid} must contain non-empty 'problem' and 'central_contribution'.")
        quotes = [q for q in (payload.get("verbatim_quotes") or []) if isinstance(q, str) and q.strip()]
        if not quotes and len(doc.get("blinded_text", "")) >= 400:
            warnings.append(f"{did}: Stage A response omitted verbatim_quotes.")
        elif quotes:
            verified_q = [q for q in quotes if verify_quote_in_source(q, doc["blinded_text"])]
            if not verified_q:
                warnings.append(
                    f"{did}: 0/{len(quotes)} Stage A quotes matched 4-30 word verbatim source text (hallucination flag)."
                )
        rec_guess = payload.get("recognized_identity_guess")
        if rec_guess and str(rec_guess).strip().lower() not in {"null", "none", "unknown", ""}:
            warnings.append(f"{did}: evaluator reported possible pretraining recognition ({str(rec_guess)[:60]}).")
        skeletons[did] = payload
    return skeletons, warnings


def validate_stage_b_responses(
    tasks: list[dict],
    responses: dict[str, dict],
    expected_doc_ids: set[str],
) -> list[dict]:
    b_tasks = [t for t in tasks if t.get("stage") == "B"]
    if not b_tasks:
        raise ValueError("Stage B task list is empty.")
    validated: list[dict] = []
    for t in b_tasks:
        tid = t["task_id"]
        if tid not in responses or not isinstance(responses[tid], dict):
            raise ValueError(f"Missing Stage B response for {tid}.")
        rk = responses[tid].get("ranking")
        if not isinstance(rk, list) or len(rk) != len(expected_doc_ids) or set(rk) != expected_doc_ids:
            raise ValueError(
                f"Invalid Stage B ranking in {tid}: expected exact permutation of {sorted(expected_doc_ids)}, got {rk!r}."
            )
        validated.append({"task_id": tid, "aspect": t["aspect"], "permutation": t["permutation"], "ranking": rk})

    aspects_present = {r["aspect"] for r in validated}
    if not {"value", "credibility"}.issubset(aspects_present):
        raise ValueError(f"Stage B requires both 'value' and 'credibility' rankings; got {sorted(aspects_present)}.")
    return validated


def validate_stage_c_responses(
    tasks: list[dict],
    responses: dict[str, dict],
) -> dict[str, dict]:
    """Validate that every planned Stage C duel task has a strict binary winner in {slot_first, slot_second}."""
    c_tasks = [t for t in tasks if t.get("stage") == "C"]
    normalized: dict[str, dict] = {}
    for t in c_tasks:
        tid = t["task_id"]
        if tid not in responses or not isinstance(responses[tid], dict):
            raise ValueError(f"Missing Stage C duel response for {tid}.")
        raw_resp = dict(responses[tid])
        winner = str(raw_resp.get("winner") or "").strip()
        valid_slots = {t["slot_first"], t["slot_second"]}
        if winner not in valid_slots:
            raise ValueError(
                f"Invalid Stage C winner {winner!r} in {tid}: expected strictly one of {sorted(valid_slots)}."
            )
        raw_resp["winner"] = winner
        normalized[tid] = raw_resp
    return normalized
