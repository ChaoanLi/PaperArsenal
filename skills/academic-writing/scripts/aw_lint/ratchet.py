"""Six-layer (L0-L5) Monotonic Ratchet & Two-Sided Envelope Verifier for LaTeX/Markdown manuscripts.

Prevents multi-pass LLM 'whack-a-mole' regressions (where polishing skimmability breaks Intro flow
or Abstract plain-text safety, answering a referee limitation diffuses caveats across every section,
or squeezing 8.5 -> 8.0 pages injects illegal `\\vspace{-5mm}` or alters a theorem quantifier).

Modeled after LLVM `PreservedAnalyses` pass invalidation, `betterer` componentwise defect ratchets,
and two-sided `[floor, ceiling]` peer-calibrated tension envelopes.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from .craft_layers import extract_theorem_scoped_bindings
from .lexer import LexedDocument
from .rules import analyze_documents

ORDERED_LAYERS: tuple[str, ...] = ("L0", "L1", "L2", "L3", "L4", "L5")

RULE_TO_LAYER: dict[str, str] = {
    # L0: Security, protected spans, source & label integrity
    "AW901": "L0",
    "AW902": "L0",
    "AW903": "L0",
    "AW904": "L0",
    # L1: Mathematical & evidentiary truth, restatement identity
    "AW401": "L1",
    "AW402": "L1",
    "AW403": "L1",
    "AW804": "L1",
    # L2: Spine (Promise <-> Theorem <-> Experiment) & single-home scope boundary
    "AW204": "L2",
    "AW209": "L2",
    "AW801": "L2",
    "AW802": "L2",
    "AW803": "L2",
    # L3: Reader path, peer .tex section anatomy, proof roadmaps & notation lifetimes
    "AW301": "L3",
    "AW302": "L3",
    "AW303": "L3",
    "AW501": "L3",
    "AW502": "L3",
    "AW701": "L3",
    "AW702": "L3",
    "AW703": "L3",
    "AW704": "L3",
    "AW705": "L3",
    "AW710": "L3",
    "AW805": "L3",
    "AW806": "L3",
    "AW807": "L3",
    # L4: Prose clarity, generous attribution, informative captions & uncertainty units
    "AW101": "L4",
    "AW102": "L4",
    "AW103": "L4",
    "AW104": "L4",
    "AW201": "L4",
    "AW202": "L4",
    "AW203": "L4",
    "AW205": "L4",
    "AW206": "L4",
    "AW207": "L4",
    "AW208": "L4",
    "AW210": "L4",
    "AW601": "L4",
    "AW602": "L4",
    "AW603": "L4",
    "AW604": "L4",
    "AW605": "L4",
    "AW808": "L4",
    "AW809": "L4",
    "AW810": "L4",
    # L5: Layout compliance, page-squeeze legality & submission preflight
    "AW812": "L5",
    "AW813": "L5",
    "AW814": "L5",
}


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sha256_str(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def _merge_doc_counter(docs: list[LexedDocument], attr: str) -> dict[str, int]:
    c: Counter = Counter()
    for d in docs:
        c.update(getattr(d, attr))
    return dict(sorted((str(k), int(v)) for k, v in c.items() if v > 0))


def _compute_manuscript_snapshot(
    docs: list[LexedDocument],
    profile_name: str,
    profile: dict[str, Any],
    unresolved_inputs: list[str] | None = None,
    peer_fingerprint: dict[str, Any] | None = None,
) -> dict[str, Any]:
    rep = analyze_documents(docs, profile_name, profile, unresolved_inputs, peer_fingerprint=peer_fingerprint)
    raw_concat = "\n".join(d.raw for d in docs)
    ms_sha = _sha256_str(raw_concat)
    thm_scoped = (
        dict(sorted(extract_theorem_scoped_bindings([d.raw for d in docs]).items()))
        if (docs and docs[0].is_tex)
        else {}
    )

    invariants = {
        "protected_slices": [s for d in docs for s in d.protected_slices],
        "citations": _merge_doc_counter(docs, "cite_counts"),
        "labels": _merge_doc_counter(docs, "label_counts"),
        "numeric_literals": _merge_doc_counter(docs, "number_counts"),
        "math_expressions": _merge_doc_counter(docs, "math_counts"),
        "macro_definitions": _merge_doc_counter(docs, "macro_defs"),
        "theorem_scoped_bindings": thm_scoped,
    }

    # Componentwise defect counts across ERROR, WARNING, and structural REVIEW rules
    defect_counts: Counter = Counter()
    for f in rep["findings"]:
        if f["tag"] == "PROT":
            continue
        if f["severity"] in {"ERROR", "WARNING"} or f["rule_id"].startswith(("AW7", "AW8")):
            defect_counts[f["rule_id"]] += 1

    # Two-sided envelope readings
    tf_feats = ((rep.get("tex_fingerprint") or {}).get("features")) or {}
    scaff_mass = int((rep.get("metrics") or {}).get("total_scaffolding_mass") or 0)
    peer_scaff_max = int(((peer_fingerprint or {}).get("scaffolding_mass_summary") or {}).get("max") or 8)
    scaff_ceiling = max(4, peer_scaff_max + 2) if peer_fingerprint else (6 if profile_name == "ml-conference" else 3)

    abs_c_math = int(tf_feats.get("f02_abs_complex_math", 0))
    abs_ceiling = int(profile.get("abstract_max_complex_math", 1 if profile_name == "ml-conference" else 4))
    if peer_fingerprint:
        p_f02 = ((peer_fingerprint.get("features") or {}).get("f02_abs_complex_math")) or {}
        if p_f02.get("loo_calibrated"):
            abs_ceiling = int(round(float((p_f02.get("envelope") or {}).get("ceiling", abs_ceiling))))

    intro_runins = int(tf_feats.get("f05_intro_paragraph_headings", 0)) + int(tf_feats.get("f06_intro_pseudo_bold_headings", 0))
    intro_h_ceiling = int(profile.get("intro_max_runin_headings", 2 if profile_name == "ml-conference" else 0))

    envelopes = {
        "scaffolding_mass": {"value": scaff_mass, "floor": 0, "ceiling": scaff_ceiling},
        "abstract_complex_math": {"value": abs_c_math, "floor": 0, "ceiling": abs_ceiling},
        "intro_runin_headings": {"value": intro_runins, "floor": 0, "ceiling": intro_h_ceiling},
    }
    for env_d in envelopes.values():
        val = env_d["value"]
        env_d["d_low"] = max(0, env_d["floor"] - val)
        env_d["d_high"] = max(0, val - env_d["ceiling"])

    return {
        "manuscript_sha256": ms_sha,
        "profile": profile_name,
        "invariants": invariants,
        "defect_vector": dict(sorted(defect_counts.items())),
        "envelopes": envelopes,
        "report": rep,
    }


def init_ratchet_lock(
    docs: list[LexedDocument],
    profile_name: str,
    profile: dict[str, Any],
    lock_path: Path,
    unresolved_inputs: list[str] | None = None,
    peer_fingerprint: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Initialize a fresh `.ratchet.lock.json` baseline at L0."""
    snap = _compute_manuscript_snapshot(docs, profile_name, profile, unresolved_inputs, peer_fingerprint)
    state = {
        "schema": "aw.ratchet/1.1",
        "epoch": 1,
        "archive_id": "",
        "profile": profile_name,
        "highest_verified_layer": "L0",
        "head_sha256": snap["manuscript_sha256"],
        "history_hashes": [snap["manuscript_sha256"]],
        "invariants": snap["invariants"],
        "defect_vector": snap["defect_vector"],
        "envelopes": snap["envelopes"],
        "reopen_tickets": [],
    }
    state["state_digest"] = _sha256_str(_canonical_json(state))
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_p = lock_path.with_suffix(".tmp")
    tmp_p.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp_p, lock_path)
    return {"status": "INITIALIZED", "lock_path": str(lock_path), "state": state}


def rebaseline_ratchet_epoch(
    docs: list[LexedDocument],
    profile_name: str,
    profile: dict[str, Any],
    lock_path: Path,
    archive_id: str,
    operation: str = "rebaseline_epoch",
    unresolved_inputs: list[str] | None = None,
    peer_fingerprint: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Start a new Ratchet Epoch after an archive-backed overhaul or explicit archive restore (zero oscillation penalty)."""
    if not archive_id.strip():
        raise ValueError("Ratchet epoch rebaseline/restore requires a non-empty `archive_id`.")
    prev_epoch = 0
    parent_digest = ""
    if lock_path.is_file():
        prev = json.loads(lock_path.read_text(encoding="utf-8"))
        prev_epoch = int(prev.get("epoch", 1))
        parent_digest = str(prev.get("state_digest", ""))
    snap = _compute_manuscript_snapshot(docs, profile_name, profile, unresolved_inputs, peer_fingerprint)
    state = {
        "schema": "aw.ratchet/1.1",
        "epoch": prev_epoch + 1,
        "parent_state_digest": parent_digest,
        "operation": operation,
        "archive_id": archive_id.strip(),
        "profile": profile_name,
        "highest_verified_layer": "L0",
        "head_sha256": snap["manuscript_sha256"],
        "history_hashes": [snap["manuscript_sha256"]],
        "invariants": snap["invariants"],
        "defect_vector": snap["defect_vector"],
        "envelopes": snap["envelopes"],
        "reopen_tickets": [],
    }
    state["state_digest"] = _sha256_str(_canonical_json(state))
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_p = lock_path.with_suffix(".tmp")
    tmp_p.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp_p, lock_path)
    return {"status": "EPOCH_REBASELINED", "epoch": state["epoch"], "archive_id": archive_id.strip(), "state": state}


def verify_and_advance_ratchet(
    docs: list[LexedDocument],
    profile_name: str,
    profile: dict[str, Any],
    lock_path: Path,
    target_layer: str,
    unresolved_inputs: list[str] | None = None,
    peer_fingerprint: dict[str, Any] | None = None,
    reopen_tickets: list[dict[str, str]] | None = None,
    advance: bool = False,
) -> dict[str, Any]:
    """Verify monotonic non-regression across L0..target_layer and optionally advance lock checkpoint."""
    if target_layer not in ORDERED_LAYERS:
        raise ValueError(f"Invalid layer {target_layer!r}; expected one of {ORDERED_LAYERS}")
    if not lock_path.is_file():
        raise FileNotFoundError(f"Ratchet lock file not found: {lock_path}")

    prev = json.loads(lock_path.read_text(encoding="utf-8"))
    check_copy = dict(prev)
    recorded_digest = check_copy.pop("state_digest", "")
    if recorded_digest and _sha256_str(_canonical_json(check_copy)) != recorded_digest:
        raise ValueError("Ratchet lock integrity check failed (tampered state_digest).")

    snap = _compute_manuscript_snapshot(docs, profile_name, profile, unresolved_inputs, peer_fingerprint)
    target_idx = ORDERED_LAYERS.index(target_layer)
    prev_idx = ORDERED_LAYERS.index(str(prev.get("highest_verified_layer", "L0")))

    tickets = list(reopen_tickets or [])
    reopened_invariants: set[str] = set()
    for tk in tickets:
        if tk.get("signed_by") == "PI" and len(str(tk.get("reason", "")).strip()) >= 5 and tk.get("invariant"):
            reopened_invariants.add(str(tk["invariant"]))

    # 1. Oscillation check (A -> B -> A loop)
    hist = list(prev.get("history_hashes") or [])
    oscillation = len(hist) >= 2 and snap["manuscript_sha256"] in hist[:-1] and snap["manuscript_sha256"] != hist[-1]

    # 2. Frozen lower-layer scientific invariants (frozen for L2..L5 unless reopened by signed PI ticket!)
    invariant_violations: list[str] = []
    old_inv = prev.get("invariants") or {}
    new_inv = snap["invariants"]
    if old_inv.get("protected_slices") != new_inv.get("protected_slices"):
        invariant_violations.append("L0.protected_slices modified")

    if target_idx >= 2:
        # Subtraction-safe distinct-set lock for citations & numeric_literals: cutting a duplicate repetition passes;
        # dropping a distinct citation key or dropping/altering/fabricating a distinct number is blocked!
        for inv_key in ("citations", "numeric_literals"):
            if inv_key in reopened_invariants or "*" in reopened_invariants:
                continue
            if set((old_inv.get(inv_key) or {}).keys()) != set((new_inv.get(inv_key) or {}).keys()):
                invariant_violations.append(f"L1.{inv_key} distinct set changed during {target_layer} pass without a signed PI reopen ticket")
        for inv_key in ("theorem_scoped_bindings", "math_expressions"):
            if inv_key in reopened_invariants or "*" in reopened_invariants:
                continue
            if old_inv.get(inv_key) != new_inv.get(inv_key):
                invariant_violations.append(f"L1.{inv_key} changed during {target_layer} pass without a signed PI reopen ticket")

    # 3. Componentwise defect monotonicity (`d'(r) <= d(r)` for all rules in L0..target_layer)
    active_layers = set(ORDERED_LAYERS[: target_idx + 1])
    old_def = prev.get("defect_vector") or {}
    new_def = snap["defect_vector"]
    defect_regressions: list[dict[str, Any]] = []
    for rid, new_c in sorted(new_def.items()):
        r_layer = RULE_TO_LAYER.get(rid, "L4")
        if r_layer in active_layers:
            old_c = int(old_def.get(rid, 0))
            if int(new_c) > old_c:
                defect_regressions.append({"rule_id": rid, "layer": r_layer, "before": old_c, "after": int(new_c)})

    # 4. Two-sided envelope distance non-regression (`d'_low <= d_low` and `d'_high <= d_high`)
    envelope_regressions: list[dict[str, Any]] = []
    if target_idx >= 3:
        old_env = prev.get("envelopes") or {}
        for ek, ev_new in snap["envelopes"].items():
            ev_old = old_env.get(ek) or {"d_low": 0, "d_high": 0}
            if ev_new["d_high"] > int(ev_old.get("d_high", 0)) or ev_new["d_low"] > int(ev_old.get("d_low", 0)):
                envelope_regressions.append(
                    {
                        "envelope": ek,
                        "value": ev_new["value"],
                        "bounds": [ev_new["floor"], ev_new["ceiling"]],
                        "old_excess": [ev_old.get("d_low", 0), ev_old.get("d_high", 0)],
                        "new_excess": [ev_new["d_low"], ev_new["d_high"]],
                    }
                )

    passed = not oscillation and not invariant_violations and not defect_regressions and not envelope_regressions

    # Reopening an L1 invariant or modifying text at a lower layer invalidates higher-layer approvals
    if reopened_invariants and target_idx >= 2:
        effective_layer = "L1"
    elif target_idx < prev_idx and snap["manuscript_sha256"] != prev.get("head_sha256"):
        effective_layer = target_layer
    else:
        effective_layer = ORDERED_LAYERS[max(prev_idx, target_idx)]

    if passed and advance:
        new_hist = list(hist)
        if not new_hist or new_hist[-1] != snap["manuscript_sha256"]:
            new_hist.append(snap["manuscript_sha256"])
        next_state = {
            "schema": "aw.ratchet/1.1",
            "epoch": int(prev.get("epoch", 1)),
            "archive_id": str(prev.get("archive_id", "")),
            "profile": profile_name,
            "highest_verified_layer": effective_layer,
            "head_sha256": snap["manuscript_sha256"],
            "history_hashes": new_hist,
            "invariants": snap["invariants"],
            "defect_vector": snap["defect_vector"],
            "envelopes": snap["envelopes"],
            "reopen_tickets": list(prev.get("reopen_tickets") or []) + tickets,
        }
        next_state["state_digest"] = _sha256_str(_canonical_json(next_state))
        tmp_p = lock_path.with_suffix(".tmp")
        tmp_p.write_text(json.dumps(next_state, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp_p, lock_path)

    return {
        "passed": passed,
        "status": "PASSED" if passed else "BLOCKED_BY_RATCHET",
        "target_layer": target_layer,
        "highest_verified_layer": effective_layer if (passed and advance) else prev.get("highest_verified_layer", "L0"),
        "oscillation_detected": oscillation,
        "invariant_violations": invariant_violations,
        "defect_regressions": defect_regressions,
        "envelope_regressions": envelope_regressions,
        "envelopes": snap["envelopes"],
    }
