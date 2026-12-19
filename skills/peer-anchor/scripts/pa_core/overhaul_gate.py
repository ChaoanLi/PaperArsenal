"""Order-Swapped Blind `v0` vs. `Overhaul` Head-to-Head Comparison Gate (`compare-drafts`).

Prevents both Sunk-Cost Conservatism and AI Destructive Churn:
1. Symmetrically blinds `archived_v0` and `overhaul_candidate` into `Draft_Alpha` and `Draft_Beta`,
   sealing identity assignments inside `.sealed_overhaul_manifest.json` (never exposed to evaluators).
2. Runs deterministic Anti-Slop Specificity & Quantitative-Anchor checks so vague buzzword rewrites fail
   before wasting blind evaluation tokens.
3. Plans bidirectional `(Draft_Alpha, Draft_Beta)` and `(Draft_Beta, Draft_Alpha)` Prosecutor ->
   Evidence-Bound Defender -> Judge duels and emits a signed `foundry.overhaul-gate-receipt/1.0` JSON
   consumable directly by `foundry ratchet rebaseline`.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import random
import re
from typing import Any

_SLOP_WORDS = {
    "delving", "unleashing", "harnessing", "unlocking", "demystifying",
    "revolutionizing", "synergistic", "holistic", "paradigm-shifting", "seamless", "tapestry",
}


def _strip_identifying_tex(tex: str) -> str:
    no_comments = re.sub(r"(?<!\\)%.*", "", tex)
    no_auth = re.sub(r"\\(?:author|affiliation|icmlaffiliation|address|thanks|acknowledg(?:e)?ments?)\s*\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}", "", no_comments, flags=re.I | re.S)
    no_urls = re.sub(r"https?://(?:www\.)?(?:github|gitlab|huggingface)\.[A-Za-z0-9./_-]+", "[ANONYMIZED_REPO_URL]", no_auth, flags=re.I)
    return no_urls.strip()


def _extract_title_and_abstract(tex: str) -> tuple[str, str]:
    clean = re.sub(r"(?<!\\)%.*", "", tex)
    tm = re.search(r"\\title\s*(?:\[[^\]]*\])?\s*\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}", clean, re.S)
    title = " ".join(tm.group(1).split()) if tm else ""
    am = re.search(r"\\begin\s*\{\s*abstract\s*\}(.*?)\\end\s*\{\s*abstract\s*\}", clean, re.S | re.I)
    abstract = " ".join(am.group(1).split()) if am else ""
    return title, abstract


def check_anti_slop_specificity(v0_tex: str, cand_tex: str) -> dict[str, Any]:
    v0_t, v0_a = _extract_title_and_abstract(v0_tex)
    c_t, c_a = _extract_title_and_abstract(cand_tex)
    c_words = re.findall(r"[A-Za-z]{3,}", (c_t + " " + c_a).lower())
    slop_hits = sorted({w for w in c_words if w in _SLOP_WORDS})
    vague_prefix = bool(re.match(r"^\s*(?:a\s+novel\s+approach\s+to|on\s+the\s+study\s+of|towards\s+a\s+unified\s+framework)\b", c_t, re.I))

    quant_re = re.compile(r"(?:\b\d+(?:\.\d+)?%|\b\d+(?:\.\d+)?\s*(?:x|times|fold)\b|\b(?:minimax|linear|logarithmic|sublinear|sqrt|O\()\b|\b\d{2,}\b)", re.I)
    v0_has_quant = bool(quant_re.search(v0_a))
    c_has_quant = bool(quant_re.search(c_a))
    dropped_quant = bool(v0_has_quant and not c_has_quant)

    passed = (not slop_hits) and (not vague_prefix) and (not dropped_quant)
    return {
        "passed": passed,
        "slop_buzzwords": slop_hits,
        "vague_title_prefix": vague_prefix,
        "dropped_quantitative_anchor_vs_v0": dropped_quant,
        "v0_title": v0_t,
        "candidate_title": c_t,
    }


def plan_head_to_head_overhaul_duel(
    v0_path: pathlib.Path,
    candidate_path: pathlib.Path,
    venue: str,
    work_dir: pathlib.Path,
    seed: int | None = None,
) -> dict[str, Any]:
    """Create blinded bidirectional `(Draft_Alpha, Draft_Beta)` & `(Draft_Beta, Draft_Alpha)` overhaul duel packets."""
    work_dir.mkdir(parents=True, exist_ok=True)
    v0_raw = v0_path.read_text(encoding="utf-8", errors="ignore")
    cand_raw = candidate_path.read_text(encoding="utf-8", errors="ignore")

    v0_sha = hashlib.sha256(v0_raw.encode("utf-8")).hexdigest()
    cand_sha = hashlib.sha256(cand_raw.encode("utf-8")).hexdigest()
    spec_check = check_anti_slop_specificity(v0_raw, cand_raw)

    rng = random.Random(seed if seed is not None else int.from_bytes(hashlib.sha256(f"{v0_sha}:{cand_sha}".encode()).digest()[:8], "big"))
    alpha_is_cand = rng.choice([True, False])
    slot_map = (
        {"Draft_Alpha": "CANDIDATE", "Draft_Beta": "V0"}
        if alpha_is_cand
        else {"Draft_Alpha": "V0", "Draft_Beta": "CANDIDATE"}
    )
    blinded_texts = {
        "Draft_Alpha": _strip_identifying_tex(cand_raw if alpha_is_cand else v0_raw),
        "Draft_Beta": _strip_identifying_tex(v0_raw if alpha_is_cand else cand_raw),
    }

    tasks = [
        {
            "task_id": "overhaul_duel_forward",
            "venue": venue,
            "slot_first": "Draft_Alpha",
            "slot_second": "Draft_Beta",
            "text_first": blinded_texts["Draft_Alpha"],
            "text_second": blinded_texts["Draft_Beta"],
            "instructions": (
                f"Compare Draft_Alpha and Draft_Beta blindly for {venue}. Run Prosecutor -> Evidence-Bound Defender -> Judge. "
                "Return JSON with `winner` ('Draft_Alpha', 'Draft_Beta', or 'TIE'), `credibility_regression_in_winner` (bool), "
                "`clarity_winner` ('Draft_Alpha', 'Draft_Beta', or 'TIE'), `unresolved_critical_objections_against_Alpha` (int), "
                "`unresolved_critical_objections_against_Beta` (int), and `element_winners` ({'title': ..., 'abstract': ..., 'structure': ...})."
            ),
        },
        {
            "task_id": "overhaul_duel_reverse",
            "venue": venue,
            "slot_first": "Draft_Beta",
            "slot_second": "Draft_Alpha",
            "text_first": blinded_texts["Draft_Beta"],
            "text_second": blinded_texts["Draft_Alpha"],
            "instructions": (
                f"Compare Draft_Beta and Draft_Alpha blindly for {venue} (reversed order). Run Prosecutor -> Evidence-Bound Defender -> Judge. "
                "Return JSON with `winner` ('Draft_Alpha', 'Draft_Beta', or 'TIE'), `credibility_regression_in_winner` (bool), "
                "`clarity_winner` ('Draft_Alpha', 'Draft_Beta', or 'TIE'), `unresolved_critical_objections_against_Alpha` (int), "
                "`unresolved_critical_objections_against_Beta` (int), and `element_winners` ({'title': ..., 'abstract': ..., 'structure': ...})."
            ),
        },
    ]

    sealed = {
        "venue": venue,
        "v0_sha256": v0_sha,
        "candidate_sha256": cand_sha,
        "slot_to_role": slot_map,
        "anti_slop_check": spec_check,
    }
    (work_dir / ".sealed_overhaul_manifest.json").write_text(json.dumps(sealed, indent=2), encoding="utf-8")
    tasks_fp = work_dir / "tasks_overhaul_duel.json"
    tasks_fp.write_text(json.dumps({"tasks": tasks}, indent=2, ensure_ascii=False), encoding="utf-8")
    return {
        "work_dir": str(work_dir),
        "tasks_file": str(tasks_fp),
        "anti_slop_specificity_pass": spec_check["passed"],
        "anti_slop_details": spec_check,
    }


def ingest_head_to_head_overhaul_duel(
    work_dir: pathlib.Path,
    responses: dict[str, Any],
    v0_archive_id: str = "archived-v0",
    v0_scientifically_invalid: bool = False,
) -> dict[str, Any]:
    """Unseal bidirectional overhaul duel responses and emit `foundry.overhaul-gate-receipt/1.0`."""
    sealed = json.loads((work_dir / ".sealed_overhaul_manifest.json").read_text(encoding="utf-8"))
    slot_to_role: dict[str, str] = sealed["slot_to_role"]
    cand_slot = next(s for s, r in slot_to_role.items() if r == "CANDIDATE")

    r_fwd = responses.get("overhaul_duel_forward") or {}
    r_rev = responses.get("overhaul_duel_reverse") or {}
    if not r_fwd or not r_rev:
        raise ValueError("Missing `overhaul_duel_forward` or `overhaul_duel_reverse` in responses JSON.")

    def _map_slot(val: str) -> str:
        v = str(val).strip()
        if v in slot_to_role:
            return slot_to_role[v]
        if v.upper() == "TIE":
            return "TIE"
        raise ValueError(f"Invalid duel winner slot {val!r}; expected 'Draft_Alpha', 'Draft_Beta', or 'TIE'.")

    fwd_role = _map_slot(r_fwd.get("winner", ""))
    rev_role = _map_slot(r_rev.get("winner", ""))
    clarity_fwd = _map_slot(r_fwd.get("clarity_winner", "TIE"))
    clarity_rev = _map_slot(r_rev.get("clarity_winner", "TIE"))
    clarity_win = (clarity_fwd == "CANDIDATE" and clarity_rev in {"CANDIDATE", "TIE"}) or (
        clarity_rev == "CANDIDATE" and clarity_fwd in {"CANDIDATE", "TIE"}
    )

    obj_key = f"unresolved_critical_objections_against_{cand_slot}"
    unresolved_cand = max(int(r_fwd.get(obj_key, 0)), int(r_rev.get(obj_key, 0)))
    cred_reg = bool(r_fwd.get("credibility_regression_in_winner") or r_rev.get("credibility_regression_in_winner"))
    spec_ok = bool((sealed.get("anti_slop_check") or {}).get("passed", True))

    elem_out: dict[str, str] = {}
    ew1 = r_fwd.get("element_winners") or {}
    ew2 = r_rev.get("element_winners") or {}
    for ek in sorted(set(ew1) | set(ew2)):
        m1 = _map_slot(ew1.get(ek, "TIE")) if ew1.get(ek) else "TIE"
        m2 = _map_slot(ew2.get(ek, "TIE")) if ew2.get(ek) else "TIE"
        elem_out[ek] = m1 if m1 == m2 else "TIE"

    blockers: list[str] = []
    if not spec_ok:
        blockers.append("Candidate failed Anti-Slop Specificity Floor.")
    if unresolved_cand > 0:
        blockers.append(f"Candidate has {unresolved_cand} unresolved critical Prosecutor objection(s).")
    if cred_reg and not v0_scientifically_invalid:
        blockers.append("Credibility regression flagged against archived v0.")

    if blockers:
        decision = "KEEP_V0" if not v0_scientifically_invalid else "BLOCKED_FIX_CANDIDATE"
        approve = False
    elif v0_scientifically_invalid:
        decision = "PROMOTE_CANDIDATE_BUGFIX_OVERRIDE"
        approve = True
    elif fwd_role == "CANDIDATE" and rev_role == "CANDIDATE":
        decision = "PROMOTE_CANDIDATE"
        approve = True
    elif fwd_role in {"CANDIDATE", "TIE"} and rev_role in {"CANDIDATE", "TIE"} and clarity_win:
        decision = "PROMOTE_CANDIDATE_ON_CLARITY"
        approve = True
    elif any(v == "CANDIDATE" for v in elem_out.values()) and fwd_role != "V0" and rev_role != "V0":
        decision = "ELEMENTWISE_SELECTIVE_MERGE"
        approve = True
    else:
        decision = "KEEP_V0"
        approve = False

    receipt = {
        "schema": "foundry.overhaul-gate-receipt/1.0",
        "venue": sealed.get("venue", ""),
        "v0_archive_id": v0_archive_id,
        "v0_sha256": sealed["v0_sha256"],
        "candidate_sha256": sealed["candidate_sha256"],
        "decision": decision,
        "approved_for_phase2_ratchet_rebaseline": approve,
        "order_swap_verdicts": {"forward": fwd_role, "reverse": rev_role},
        "clarity_win": clarity_win,
        "element_winners": elem_out,
        "blockers": blockers,
    }
    (work_dir / "overhaul_gate_receipt.json").write_text(json.dumps(receipt, indent=2, ensure_ascii=False), encoding="utf-8")
    return receipt
