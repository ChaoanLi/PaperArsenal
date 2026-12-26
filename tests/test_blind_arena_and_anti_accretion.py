"""Tests for 3-vendor blind arena (`panel`, `duel`, `tournament`), abstract anti-accretion, and final cold gate."""

from __future__ import annotations

import json
from pathlib import Path

from paper_arsenal.agents.blind_arena import (
    parse_candidate_spec,
    run_blind_panel,
    run_blind_tournament,
    run_pairwise_blind_duel,
    sanitize_blind_manuscript,
)
from paper_arsenal.autopilot.engine import (
    ClosedLoopBudget,
    evaluate_final_cold_blind_gate,
    onboard_project_to_foundry,
)
from paper_arsenal.cli import build_parser
from paper_arsenal.craft.structure_and_math import audit_abstract_and_cumulative_bloat
from paper_arsenal.gates import GateResult
from paper_arsenal.ledger.store import FoundryLedger


def _write_minimal_tex(path: Path, title: str, abstract_body: str, body_extra: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tex = "\n".join(
        [
            r"\documentclass{article}",
            rf"\title{{{title}}}",
            r"\author{Alice Example \and Bob Sample}",
            r"\begin{document}",
            r"\maketitle",
            r"\begin{abstract}",
            abstract_body,
            r"\end{abstract}",
            r"\section{Introduction}",
            "We study minimax hypothesis testing under structured discrepancy. " * 25,
            body_extra,
            r"\section{Conclusion}",
            "Our bounds match the lower bound up to first-order constants.",
            r"\end{document}",
        ]
    )
    path.write_text(tex + "\n", encoding="utf-8")


def test_abstract_caveat_accretion_and_cumulative_v0_bloat() -> None:
    clean_v0 = "\n".join(
        [
            r"\documentclass{article}",
            r"\begin{document}",
            r"\begin{abstract}",
            "We establish exact first-order minimax sample complexity for sequential mechanism discrimination "
            "under convex simulator discrepancy sets and verify finite-sample error control on PDE benchmarks. " * 3,
            r"\end{abstract}",
            r"\section{Main Results}",
            "Formal derivation and simulation results across twelve sensor configurations. " * 60,
            r"\end{document}",
        ]
    )
    ok = audit_abstract_and_cumulative_bloat(clean_v0, baseline_v0_tex=clean_v0, venue="juq")
    assert ok["passed"] is True

    bloated_abs = clean_v0.replace(
        r"\end{abstract}",
        " (note that this holds in exploratory 4-seed controls only) "
        "(conditional on under checkpoint top-k truncation and subject to the caveat of fixed menus) "
        "(attenuated on model-adjudicated subsets; does not uniquely identify causal spillover) "
        "(we caution that it bears emphasizing these exploratory caveats).\n" + r"\end{abstract}",
    )
    bad_abs = audit_abstract_and_cumulative_bloat(bloated_abs, before_tex=clean_v0, baseline_v0_tex=clean_v0, venue="acl")
    assert bad_abs["passed"] is False
    codes = {f["code"] for f in bad_abs["findings"]}
    assert "ABSTRACT_CAVEAT_ACCRETION" in codes or "ABSTRACT_ITERATIVE_DRIFT" in codes

    inflated_v0 = clean_v0.replace(
        r"\end{document}",
        ("Additional verbose commentary paragraph repeating scope disclaimers. " * 40) + "\n" + r"\end{document}",
    )
    bad_cum = audit_abstract_and_cumulative_bloat(
        inflated_v0,
        baseline_v0_tex=clean_v0,
        venue="icml",
        max_cumulative_word_ratio=1.15,
    )
    assert bad_cum["passed"] is False
    assert any(f["code"] == "CUMULATIVE_V0_WORD_BLOAT" for f in bad_cum["findings"])


def test_blind_arena_panel_duel_and_tournament(tmp_path: Path) -> None:
    v0 = tmp_path / "v0" / "main.tex"
    va = tmp_path / "va" / "main.tex"
    vb = tmp_path / "vb" / "main.tex"
    _write_minimal_tex(v0, "Baseline Draft", "Baseline abstract with clear main claim.")
    _write_minimal_tex(va, "Theory Draft", "Sharper minimax theorem and mechanism-specific discrepancy extension.", "MARKER_VA_CHAMPION")
    _write_minimal_tex(vb, "Empirical Draft", "Expanded empirical calibration table.", "MARKER_VB_RUNNERUP")

    pkt = sanitize_blind_manuscript(v0)
    assert "Alice Example" not in pkt
    assert "[ANONYMIZED_AUTHOR_BLOCK]" in pkt

    def fake_invoke(role: str, prompt: str, work_dir: Path) -> GateResult:
        if "ANONYMIZED MANUSCRIPT" in prompt and "MANUSCRIPT_BETA" not in prompt:
            payload = {
                "venue": "ICML",
                "overall_score_10": 8.2 if role != "opus" else 7.9,
                "decision": "Weak Accept",
                "subscores": {
                    "originality_10": 8.0,
                    "rigor_soundness_10": 8.5,
                    "empirical_evidence_10": 8.0,
                    "presentation_10": 7.8,
                    "venue_fit_10": 8.5,
                },
                "top_strengths": ["Tight minimax characterization"],
                "major_weaknesses": [
                    {
                        "title": "Finite-sample block overhead",
                        "severity_10": 6.5,
                        "why_it_matters": "Practical probe count at alpha=0.05",
                        "concrete_fix": "Add adaptive short-period initial block",
                    }
                ],
            }
            return GateResult(gate_name=f"agent_{role}", status="PASS", summary="ok", evidence={"output": "Review\n```json\n" + json.dumps(payload) + "\n```"})

        if "MANUSCRIPT_ALPHA" in prompt and "MANUSCRIPT_BETA" in prompt:
            alpha_part, beta_part = prompt.split("================ MANUSCRIPT_BETA ================", 1)
            if "MARKER_VA_CHAMPION" in alpha_part:
                winner = "Alpha"
            elif "MARKER_VA_CHAMPION" in beta_part:
                winner = "Beta"
            elif "MARKER_VB_RUNNERUP" in alpha_part:
                winner = "Alpha"
            elif "MARKER_VB_RUNNERUP" in beta_part:
                winner = "Beta"
            else:
                winner = "Tie"
            payload = {
                "theory_rigor_winner": winner,
                "empirical_credibility_winner": winner,
                "clarity_presentation_winner": winner,
                "overall_winner": winner,
                "margin_10": 1.1,
                "alpha_score_10": 8.3 if winner == "Alpha" else 7.2,
                "beta_score_10": 8.3 if winner == "Beta" else 7.2,
                "decisive_reasons": ["Stronger mechanism-specific theorem without bloat"],
                "best_elements_of_alpha_to_keep": ["Clean notation"],
                "best_elements_of_beta_to_keep": ["Calibration table"],
            }
            return GateResult(gate_name=f"agent_{role}", status="PASS", summary="ok", evidence={"output": "```json\n" + json.dumps(payload) + "\n```"})

        rt_payload = {
            "champion_version": "VA",
            "beats_all_others_cleanly": True,
            "consensus_verdict": "VA wins all swapped AB/BA duels unanimously.",
            "discarded_false_positives": [],
            "pareto_surgical_merge_items": ["Merge VB calibration row into VA Table 2"],
        }
        return GateResult(gate_name=f"agent_{role}", status="PASS", summary="ok", evidence={"output": "```json\n" + json.dumps(rt_payload) + "\n```"})

    panel_res = run_blind_panel("ICML", va, None, tmp_path / "out_panel", invoke_fn=fake_invoke)
    assert panel_res["responded_count"] == 3
    assert panel_res["mean_score_10"] == 8.1
    assert (tmp_path / "out_panel" / "PANEL_SUMMARY.md").is_file()

    duel_res = run_pairwise_blind_duel(
        "ICML",
        "V0",
        sanitize_blind_manuscript(v0),
        "VA",
        sanitize_blind_manuscript(va),
        tmp_path / "out_duel",
        invoke_fn=fake_invoke,
    )
    assert duel_res["pair_winner"] == "VA"
    assert duel_res["votes"]["VA"] == 6

    cands = [
        parse_candidate_spec(f"V0={v0}"),
        parse_candidate_spec(f"VA={va}"),
        parse_candidate_spec(f"VB={vb}"),
    ]
    tourn_res = run_blind_tournament("ICML", cands, tmp_path / "out_tourn", invoke_fn=fake_invoke)
    assert tourn_res["roundtable_champion"] == "VA"
    assert tourn_res["ranking"] == ["VA", "VB", "V0"]
    assert (tmp_path / "out_tourn" / "TOURNAMENT_REPORT.md").is_file()


def test_final_cold_blind_gate_enqueues_fix_when_below_threshold(tmp_path: Path) -> None:
    proj_dir = tmp_path / "proj"
    _write_minimal_tex(proj_dir / "paper" / "main.tex", "Test Draft", "Short crisp abstract for testing.")
    ledger = FoundryLedger(
        db_path=tmp_path / "state" / "ledger.sqlite",
        events_dir=tmp_path / "events",
        snapshot_dir=tmp_path / "snaps",
    )
    onboard_project_to_foundry(ledger, proj_dir, venue="ICML", project_id="p_cold")
    inc_wt = proj_dir

    def low_score_invoke(role: str, prompt: str, work_dir: Path) -> GateResult:
        payload = {
            "venue": "ICML",
            "overall_score_10": 6.8,
            "decision": "Weak Reject",
            "subscores": {"presentation_10": 6.4, "rigor_soundness_10": 7.0},
            "major_weaknesses": [
                {
                    "title": "Missing matched-reference FPR replication",
                    "severity_10": 8.5,
                    "why_it_matters": "24 streams give wide Clopper-Pearson upper bound",
                    "concrete_fix": "Clarify exact Clopper-Pearson bound and scope in Section 5",
                }
            ],
        }
        return GateResult(gate_name=f"agent_{role}", status="PASS", summary="ok", evidence={"output": "```json\n" + json.dumps(payload) + "\n```"})

    budget = ClosedLoopBudget(enforce_final_cold_gate=True, min_cold_blind_score=7.8, min_cold_presentation_score=7.0)
    gate_low = evaluate_final_cold_blind_gate(
        ledger=ledger,
        project_id="p_cold",
        project_dir=proj_dir,
        incumbent_worktree=inc_wt,
        venue="ICML",
        budget=budget,
        available_roles=["carbon", "astra", "opus"],
        invoke_fn=low_score_invoke,
    )
    assert gate_low["passed"] is False
    assert gate_low["enqueued_items"] >= 1
    assert ledger.next_open_backlog_item("p_cold") is not None

    parser = build_parser()
    ns = parser.parse_args(["arena", "panel", "--venue", "JUQ", "--entry", "paper/main.tex", "--out", "/tmp/out"])
    assert ns.cmd == "arena" and ns.arena_cmd == "panel"
    ns_auto = parser.parse_args(["autopilot", "--continuous", "--final-cold-gate", "--min-cold-score", "8.0"])
    assert ns_auto.final_cold_gate is True and ns_auto.min_cold_score == 8.0
