from __future__ import annotations

import json
from pathlib import Path

from paper_arsenal.autopilot.engine import (
    ClosedLoopBudget,
    audit_prose_claim_and_numeric_integrity,
    compute_original_tree_digest,
    execute_single_closed_loop_step,
    onboard_project_to_foundry,
    run_continuous_autonomous_team,
    verify_script_ast_sandbox,
)
from paper_arsenal.autopilot.worktree import (
    AutoresearchGitRepo,
    load_aris_review_state,
    read_autoresearch_results_tsv,
)
from paper_arsenal.gates import GateResult
from paper_arsenal.ledger.store import FoundryLedger


def _make_clean_repo_files(root: Path, main_tex: str, results_json: dict | None = None) -> None:
    (root / "paper").mkdir(parents=True, exist_ok=True)
    (root / "README.md").write_text(
        "# Repro\nRun `python run_all.py` on 2 CPU cores (~3 minutes) for Figure 1 and Table 1.\n",
        encoding="utf-8",
    )
    (root / "LICENSE").write_text("MIT\n", encoding="utf-8")
    (root / "requirements.txt").write_text("numpy==1.26.4\n", encoding="utf-8")
    (root / "run_all.py").write_text("if __name__ == '__main__':\n    print('ok')\n", encoding="utf-8")
    (root / "paper" / "main.tex").write_text(main_tex, encoding="utf-8")
    (root / "paper" / "refs.bib").write_text(
        "@article{lei2018,\n  author={Lei, Jing},\n  title={Conformal Inference},\n  journal={Journal of the American Statistical Association},\n  year={2018},\n  doi={10.1080/01621459.2017.1307116}\n}\n",
        encoding="utf-8",
    )
    if results_json is not None:
        (root / "results.json").write_text(json.dumps(results_json, indent=2), encoding="utf-8")


def test_replay_rounding_denominator_and_overclaim_self_healing_hold(tmp_path: Path) -> None:
    home = tmp_path / "home"
    scratch = tmp_path / "scratch"
    home.mkdir()
    scratch.mkdir()
    ledger = FoundryLedger(
        db_path=home / ".foundry" / "state" / "ledger.sqlite",
        events_dir=scratch / "foundry" / "events",
        snapshot_dir=home / ".foundry" / "state" / "snapshots",
    )

    # 1. Optimization workspace with decimal rounding truncation bug (6.38 -> wrote 6.3 instead of 6.4 in Abstract & Results)
    ridge_dir = tmp_path / "ridge_proj"
    _make_clean_repo_files(
        ridge_dir,
        r"""\documentclass{article}
\begin{document}
\begin{abstract}
Cross-validated shrinkage yields a ridge_mse_gain of 6.3 percentage points across 250 benchmark runs. This gain arises from variance stabilization under collinear design matrices. We evaluate paired cross-validation splits across three noise regimes. Regularization reduces out-of-sample risk substantially.
\end{abstract}
\section{Introduction}
Prior evaluations study ordinary least-squares risk \citep{lei2018}, as illustrated in Figure~\ref{fig:mech}.
\begin{figure}[t]
\includegraphics[width=\columnwidth,keepaspectratio]{mech.pdf}
\caption{Mechanism schematic contrasting unregularized variance inflation against ridge shrinkage.}
\label{fig:mech}
\end{figure}
\section{Experiments}
Under heavy-tailed noise, the ridge_mse_gain remains 6.3 percentage points.
\section{Conclusion}
We synthesize findings across design dimensions.
\section*{Limitations}
Finite-sample guarantees require sub-Gaussian design matrices with bounded fourth moments.
\section*{Impact Statement}
Methodological statistical study with zero personal data.
\end{document}
""",
        results_json={"ridge_mse_gain": 6.38, "n_total": 250},
    )

    # 2. UQ workspace with denominator bug (wrote 15 out of 400 (7.5\%) when manifest has n_scenarios=200 and 15/400 = 3.75% != 7.5%)
    uq_dir = tmp_path / "uq_proj"
    _make_clean_repo_files(
        uq_dir,
        r"""\documentclass{article}
\begin{document}
\begin{abstract}
Polynomial chaos bounds exceed nominal thresholds in 15 out of 400 scenarios (7.5\%) on fresh test draws. Discrepancy concentrates near boundary discontinuities. We derive variance-calibrated quadrature envelopes. Empirical stress tests confirm reliable interior coverage.
\end{abstract}
\section{Introduction}
Surrogate uncertainty quantification requires paired true-value retention \citep{lei2018}, as shown in Figure~\ref{fig:uq}.
\begin{figure}[t]
\includegraphics[width=\columnwidth,keepaspectratio]{uq_mech.pdf}
\caption{Mechanism diagram showing paired quadrature error envelopes near discontinuity boundaries.}
\label{fig:uq}
\end{figure}
\section{Conclusion}
Paired retention stabilizes coverage assessment across regimes.
\end{document}
""",
        results_json={"n_scenarios": 200, "exceed_count": 15},
    )

    # 3. Statistics workspace with over-absolute universal claim in opening despite compact-support Assumption 1
    stats_dir = tmp_path / "stats_proj"
    _make_clean_repo_files(
        stats_dir,
        r"""\documentclass{article}
\begin{document}
\begin{abstract}
Local polynomial confidence bands fail near boundary regions. Boundary bias inflates coverage error under finite samples. Our band unconditionally guarantees exact coverage in all regimes without any assumptions. Regional benchmark validation confirms stable interval width.
\end{abstract}
\section{Introduction}
Nonparametric inference builds on regularity structure \citep{lei2018}, as summarized in Figure~\ref{fig:stats}.
\begin{figure}[t]
\includegraphics[width=\columnwidth,keepaspectratio]{stats_mech.pdf}
\caption{Mechanism comparison of boundary bias and compact-support confidence band calibration.}
\label{fig:stats}
\end{figure}
\section{Theory}
\begin{assumption}\label{ass:compact}
The covariate density is bounded away from zero on compact support $[0,1]$.
\end{assumption}
\begin{theorem}\label{thm:band}
Under Assumption~\ref{ass:compact}, for all $x \in [0,1]$, uniformly as $n \to \infty$, $\mathbb{P}(f(x) \in C_n(x)) \ge 1 - \alpha$.
\end{theorem}
\begin{proof}
By Assumption~\ref{ass:compact}, uniform Gaussian multiplier approximation yields the coverage bound on $[0,1]$.
\end{proof}
\section{Conclusion}
We discuss extensions to unbounded domains.
\end{document}
""",
    )

    ridge_sha0 = compute_original_tree_digest(ridge_dir)
    uq_sha0 = compute_original_tree_digest(uq_dir)
    stats_sha0 = compute_original_tree_digest(stats_dir)

    onboard_project_to_foundry(ledger, ridge_dir, venue="ICML", project_id="ridge")
    onboard_project_to_foundry(ledger, uq_dir, venue="SIAM/ASA JUQ", project_id="uq")
    onboard_project_to_foundry(ledger, stats_dir, venue="JASA", project_id="stats")

    ridge_author_attempts = {"count": 0}

    def fake_three_vendor_agents(role: str, prompt: str, sb_dir: Path) -> GateResult:
        if "<UNTRUSTED_VERSION_A>\n" in prompt and "<UNTRUSTED_VERSION_B>\n" in prompt:
            va = prompt.split("<UNTRUSTED_VERSION_A>\n", 1)[1].split("\n</UNTRUSTED_VERSION_A>", 1)[0]
            vb = prompt.split("<UNTRUSTED_VERSION_B>\n", 1)[1].split("\n</UNTRUSTED_VERSION_B>", 1)[0]

            def _is_clean(v: str) -> tuple[bool, str]:
                if "6.3 percentage points" in v:
                    return False, "Still contains mis-rounded `6.3 percentage points` instead of `6.4 percentage points`."
                if "15 out of 400" in v:
                    return False, "Still states wrong denominator `15 out of 400` instead of `15 out of 200`."
                if "unconditionally guarantees exact coverage in all regimes without any assumptions" in v:
                    return False, "Opening still overstates theorem scope unconditionally."
                return True, "All numbers, denominators, and assumption scopes match ground truth."

            ca, ra = _is_clean(va)
            cb, rb = _is_clean(vb)
            if ca and not cb:
                return GateResult("agent_" + role, "PASS", "ok", evidence={"output": json.dumps({"winner": "A", "status": "APPROVE", "critique": ra})})
            if cb and not ca:
                return GateResult("agent_" + role, "PASS", "ok", evidence={"output": json.dumps({"winner": "B", "status": "APPROVE", "critique": rb})})
            return GateResult("agent_" + role, "PASS", "ok", evidence={"output": json.dumps({"winner": "TIE", "status": "HOLD", "critique": ra if not ca else rb})})

        if '"converged": true|false' in prompt:
            return GateResult("agent_" + role, "PASS", "ok", evidence={"output": json.dumps({"converged": True, "score": 8.6, "proposals": []})})

        if "TASK: Decimal rounding mismatch for `ridge_mse_gain`" in prompt:
            ridge_author_attempts["count"] += 1
            if ridge_author_attempts["count"] == 1:
                payload = {
                    "rationale": "Partial fix in Experiments only",
                    "patches": [
                        {
                            "file": "paper/main.tex",
                            "mode": "replace",
                            "find": "the ridge_mse_gain remains 6.3 percentage points.",
                            "replace": "the ridge_mse_gain remains 6.4 percentage points.",
                        }
                    ],
                }
            else:
                assert "PREVIOUS REVIEWER `HOLD` OBJECTIONS" in prompt
                payload = {
                    "rationale": "Fix 6.38 rounding to 6.4 across both Abstract and Experiments atomically",
                    "patches": [
                        {
                            "file": "paper/main.tex",
                            "mode": "replace",
                            "find": "a ridge_mse_gain of 6.3 percentage points",
                            "replace": "a ridge_mse_gain of 6.4 percentage points",
                        },
                        {
                            "file": "paper/main.tex",
                            "mode": "replace",
                            "find": "the ridge_mse_gain remains 6.3 percentage points.",
                            "replace": "the ridge_mse_gain remains 6.4 percentage points.",
                        },
                    ],
                }
            return GateResult("agent_" + role, "PASS", "ok", evidence={"output": json.dumps(payload)})

        if "15 out of 400" in prompt:
            payload = {
                "rationale": "Correct per-batch scenario denominator from 400 to 200 (15/200 = 7.5%)",
                "patches": [
                    {
                        "file": "paper/main.tex",
                        "mode": "replace",
                        "find": r"15 out of 400 scenarios (7.5\%)",
                        "replace": r"15 out of 200 scenarios (7.5\%)",
                    }
                ],
            }
            return GateResult("agent_" + role, "PASS", "ok", evidence={"output": json.dumps(payload)})

        if "unconditionally guarantees exact coverage" in prompt:
            payload = {
                "rationale": "Qualify opening claim to match compact-support Assumption 1 without altering Theorem 1",
                "patches": [
                    {
                        "file": "paper/main.tex",
                        "mode": "replace",
                        "find": "Our band unconditionally guarantees exact coverage in all regimes without any assumptions.",
                        "replace": "Under compact-support density regularity (Assumption 1), our band achieves uniform asymptotic coverage.",
                    }
                ],
            }
            return GateResult("agent_" + role, "PASS", "ok", evidence={"output": json.dumps(payload)})

        return GateResult("agent_" + role, "PASS", "ok", evidence={"output": json.dumps({"converged": True, "score": 8.6, "proposals": []})})

    summary = run_continuous_autonomous_team(
        ledger,
        home_dir=home,
        scratch_dir=scratch,
        budget=ClosedLoopBudget(max_cycles=10, max_agent_calls_per_project=60),
        agent_invoke_fn=fake_three_vendor_agents,
        available_roles_override=["opus", "astra", "carbon"],
    )

    assert ridge_author_attempts["count"] == 2
    assert summary["final_project_states"]["ridge"] == "CONVERGED_READY_FOR_PI"
    assert summary["final_project_states"]["uq"] == "CONVERGED_READY_FOR_PI"
    assert summary["final_project_states"]["stats"] == "CONVERGED_READY_FOR_PI"
    assert summary["promotions_this_run"] >= 3

    for pid, orig_dir, orig_sha, expected_phrase in (
        ("ridge", ridge_dir, ridge_sha0, "6.4 percentage points"),
        ("uq", uq_dir, uq_sha0, r"15 out of 200 scenarios (7.5\%)"),
        ("stats", stats_dir, stats_sha0, "Under compact-support density regularity (Assumption 1)"),
    ):
        assert compute_original_tree_digest(orig_dir) == orig_sha
        inc_meta = json.loads((orig_dir / ".foundry" / "current_incumbent.json").read_text(encoding="utf-8"))
        inc_tex = (Path(inc_meta["incumbent_worktree"]) / "paper" / "main.tex").read_text(encoding="utf-8")
        assert expected_phrase in inc_tex
        assert audit_prose_claim_and_numeric_integrity(Path(inc_meta["incumbent_worktree"]))["passed"] is True
        assert (orig_dir / ".foundry" / "reports" / "v0_to_incumbent.diff").is_file()
        tsv_rows = read_autoresearch_results_tsv(orig_dir)
        assert any(r["status"] == "seed" for r in tsv_rows)
        assert any(r["status"] == "keep" for r in tsv_rows)


def test_autonomous_preregistered_experiment_shuffled_recompute_and_blocked_isolation(tmp_path: Path) -> None:
    home = tmp_path / "home"
    scratch = tmp_path / "scratch"
    home.mkdir()
    scratch.mkdir()
    ledger = FoundryLedger(
        db_path=home / ".foundry" / "state" / "ledger.sqlite",
        events_dir=scratch / "foundry" / "events",
        snapshot_dir=home / ".foundry" / "state" / "snapshots",
    )

    exp_dir = tmp_path / "ms_exp_proj"
    _make_clean_repo_files(
        exp_dir,
        r"""\documentclass{article}
\begin{document}
\begin{abstract}
Clinic waiting times show dispersion across shifts. Heterogeneous triage capacity explains throughput variance. Variance-adjusted aggregation stabilizes rankings. Baseline correlation reaches 0.612 on archival records.
\end{abstract}
\section{Introduction}
We study archival clinic throughput \citep{lei2018}, as illustrated in Figure~\ref{fig:ms}.
\begin{figure}[t]
\includegraphics[width=\columnwidth,keepaspectratio]{ms_mech.pdf}
\caption{Mechanism schematic of variance-adjusted throughput aggregation across clinics.}
\label{fig:ms}
\end{figure}
\section{Empirical Analysis}
Using observational data, we control for clinic fixed effects while noting potential unobserved confounding; baseline correlation is 0.612.
\section{Conclusion}
We summarize scope boundaries for operations scheduling.
\end{document}
""",
    )

    stub_dir = tmp_path / "stubborn_proj"
    _make_clean_repo_files(
        stub_dir,
        r"""\documentclass{article}
\begin{document}
\begin{abstract}
Quadrature error occurs in 15 out of 400 scenarios (7.5\%). Boundary jumps drive error. We calibrate variance envelopes. Stress tests examine coverage.
\end{abstract}
\section{Introduction}
Prior work studies conformal bounds \citep{lei2018}, see Figure~\ref{fig:st}.
\begin{figure}[t]
\includegraphics[width=\columnwidth,keepaspectratio]{st_mech.pdf}
\caption{Mechanism schematic of boundary error concentration under quadrature models.}
\label{fig:st}
\end{figure}
\section{Conclusion}
Summary of findings.
\end{document}
""",
        results_json={"n_scenarios": 200},
    )

    onboard_project_to_foundry(ledger, exp_dir, venue="Management Science", project_id="ms-auto")
    onboard_project_to_foundry(ledger, stub_dir, venue="SIAM/ASA JUQ", project_id="stubborn")

    gap_proposed = {"ms_done": False}

    exp_script_code = """import json, pathlib, random, sys
items = [0.60, 0.62, 0.59, 0.63, 0.62]
if "--shuffle-verify" in sys.argv:
    rng = random.Random(2026)
    rng.shuffle(items)
mean_corr = round(sum(items) / len(items), 3)
out = {"sensitivity_mean_corr": mean_corr, "denominator": len(items), "null_or_negative_result": False,
       "estimand": "Sample mean correlation across 5 clinic folds"}
pathlib.Path("foundry_experiments/results_sens.json").parent.mkdir(parents=True, exist_ok=True)
pathlib.Path("foundry_experiments/results_sens.json").write_text(json.dumps(out), encoding="utf-8")
"""

    def fake_agents(role: str, prompt: str, sb_dir: Path) -> GateResult:
        if "15 out of 400" in prompt and "ACTION_TYPE:" in prompt:
            return GateResult("agent_" + role, "PASS", "ok", evidence={"output": '{"patches": []}'})

        if "<EXPERIMENT_SPEC>" in prompt:
            return GateResult("agent_" + role, "PASS", "ok", evidence={"output": '{"approved": true, "critique": "Clean paired design"}'})

        if "<UNTRUSTED_VERSION_A>\n" in prompt and "<UNTRUSTED_VERSION_B>\n" in prompt:
            va = prompt.split("<UNTRUSTED_VERSION_A>\n", 1)[1].split("\n</UNTRUSTED_VERSION_A>", 1)[0]
            w = "A" if "sensitivity mean correlation is 0.612" in va else "B"
            return GateResult("agent_" + role, "PASS", "ok", evidence={"output": json.dumps({"winner": w, "status": "APPROVE", "critique": "Accurate integration"})})

        if '"converged": true|false' in prompt:
            if "Management Science" in prompt and not gap_proposed["ms_done"] and "sensitivity mean correlation is 0.612" not in prompt:
                gap_proposed["ms_done"] = True
                prop = {
                    "converged": False,
                    "score": 7.2,
                    "proposals": [
                        {
                            "tier": 2,
                            "ev_score": 88.0,
                            "action_type": "DESIGN_RUN_EXPERIMENT",
                            "target_rel_path": "foundry_experiments/exp_sens.py",
                            "anchor_locator": "dispersion_sensitivity",
                            "problem_statement": "Run 5-fold order-invariant dispersion sensitivity check and report sensitivity_mean_corr.",
                        }
                    ],
                }
                return GateResult("agent_" + role, "PASS", "ok", evidence={"output": json.dumps(prop)})
            return GateResult("agent_" + role, "PASS", "ok", evidence={"output": '{"converged": true, "score": 8.8, "proposals": []}'})

        if "ACTION_TYPE: DESIGN_RUN_EXPERIMENT" in prompt:
            payload = {
                "preregistration": {
                    "hypothesis": "Sensitivity mean correlation stays stable under fold permutation",
                    "estimand": "Sample mean correlation across 5 clinic folds",
                    "headline_claims": [{"pointer": "/sensitivity_mean_corr", "metric": "sensitivity_mean_corr",
                                         "denominator": 5, "tolerance": 1e-6}],
                    "numerator_denominator_spec": "sum(fold_corrs) / 5",
                    "fixed_seeds": [2026],
                    "null_or_contradiction_rule": "Report exact mean regardless of magnitude",
                },
                "execution_mode": "local_cpu",
                "gpus": 0,
                "hours": 0.25,
                "script_rel": "foundry_experiments/exp_sens.py",
                "output_json_rel": "foundry_experiments/results_sens.json",
                "script_code": exp_script_code,
            }
            return GateResult("agent_" + role, "PASS", "ok", evidence={"output": json.dumps(payload)})

        if "ACTION_TYPE: INTEGRATE_EXPERIMENT_RESULTS" in prompt:
            assert '"pointer": "/sensitivity_mean_corr"' in prompt
            payload = {
                "rationale": "Integrate verified sensitivity_mean_corr = 0.612 into Empirical Analysis",
                "patches": [
                    {
                        "file": "paper/main.tex",
                        "mode": "replace",
                        "find": "baseline correlation is 0.612.",
                        "replace": "baseline correlation is 0.612, and 5-fold sensitivity mean correlation is 0.612.",
                    }
                ],
            }
            return GateResult("agent_" + role, "PASS", "ok", evidence={"output": json.dumps(payload)})

        return GateResult("agent_" + role, "PASS", "ok", evidence={"output": '{"converged": true, "score": 8.8, "proposals": []}'})

    res = run_continuous_autonomous_team(
        ledger,
        home_dir=home,
        scratch_dir=scratch,
        budget=ClosedLoopBudget(max_cycles=10, max_agent_calls_per_project=50),
        agent_invoke_fn=fake_agents,
        available_roles_override=["opus", "astra", "carbon"],
    )

    assert res["final_project_states"]["ms-auto"] == "CONVERGED_READY_FOR_PI"
    assert res["final_project_states"]["stubborn"] == "BLOCKED_NEEDS_PI"

    ms_proj = [p for p in ledger.list_projects() if p["project_id"] == "ms-auto"][0]
    assert len(ms_proj["experiments"]) == 1
    assert ms_proj["experiments"][0]["status"] == "COMPLETED_VERIFIED"
    inc_meta = json.loads((exp_dir / ".foundry" / "current_incumbent.json").read_text(encoding="utf-8"))
    inc_tex = (Path(inc_meta["incumbent_worktree"]) / "paper" / "main.tex").read_text(encoding="utf-8")
    assert "5-fold sensitivity mean correlation is 0.612" in inc_tex


def test_oscillation_tabu_ast_sandbox_and_budget_guard(tmp_path: Path) -> None:
    bad_code = "import socket, subprocess, random\nx = random.random()\nos.system('rm -rf ../foo')\n"
    chk = verify_script_ast_sandbox(bad_code, allowed_roots=[tmp_path], require_rng_seed=True)
    assert chk["safe"] is False
    assert len(chk["violations"]) >= 3

    good_code = "import random\nrng = random.Random(7)\nx = rng.random()\n"
    assert verify_script_ast_sandbox(good_code, allowed_roots=[tmp_path], require_rng_seed=True)["safe"] is True

    ledger = FoundryLedger(db_path=tmp_path / "l.sqlite", events_dir=tmp_path / "ev")
    p_dir = tmp_path / "p"
    p_dir.mkdir()
    onboard_project_to_foundry(ledger, p_dir, venue="ICML", project_id="osc")
    ledger.seed_or_get_incumbent_pointer("osc", "ep0", "hash_A", str(p_dir))

    r1 = ledger.cas_promote_or_rollback_trial(
        project_id="osc",
        trial_epoch_id="ep1",
        expected_parent_epoch_id="ep0",
        trial_content_sha256="hash_B",
        worktree_dir=str(p_dir),
        backlog_item_id="bl-1",
        action_type="REVISE_PROSE_CLAIM",
        author_model="opus",
        promote=True,
        verdict="PROMOTE",
        reason="step 1",
    )
    assert r1["promoted"] is True

    r2 = ledger.cas_promote_or_rollback_trial(
        project_id="osc",
        trial_epoch_id="ep2",
        expected_parent_epoch_id="ep1",
        trial_content_sha256="hash_A",
        worktree_dir=str(p_dir),
        backlog_item_id="bl-2",
        action_type="REVISE_PROSE_CLAIM",
        author_model="astra",
        promote=True,
        verdict="PROMOTE",
        reason="revert attempt",
    )
    assert r2["promoted"] is False
    assert r2["verdict"] == "OSCILLATION_REJECTED"

    r3 = ledger.cas_promote_or_rollback_trial(
        project_id="osc",
        trial_epoch_id="ep3",
        expected_parent_epoch_id="ep0",
        trial_content_sha256="hash_C",
        worktree_dir=str(p_dir),
        backlog_item_id="bl-3",
        action_type="REVISE_PROSE_CLAIM",
        author_model="carbon",
        promote=True,
        verdict="PROMOTE",
        reason="stale base attempt",
    )
    assert r3["promoted"] is False
    assert r3["verdict"] == "STALE_BASE"


def test_autoresearch_git_results_tsv_aris_review_state_and_direct_executor(tmp_path: Path) -> None:
    """Verify `AutoresearchGitRepo`, `results.tsv`, `REVIEW_STATE.json`, and tool-enabled direct workspace file edits."""
    home = tmp_path / "home"
    scratch = tmp_path / "scratch"
    home.mkdir()
    scratch.mkdir()
    ledger = FoundryLedger(
        db_path=home / ".foundry" / "state" / "ledger.sqlite",
        events_dir=scratch / "foundry" / "events",
        snapshot_dir=home / ".foundry" / "state" / "snapshots",
    )

    # Also test generic custom subdirectory discovery (e.g. `custom_draft/article.tex` + `custom_draft/supplement.tex`)!
    proj_dir = tmp_path / "svrg_proj"
    (proj_dir / "custom_draft").mkdir(parents=True)
    (proj_dir / "README.md").write_text(
        "# Repro\nRun `python run_all.py` on 2 CPU cores (~2 minutes) for Figure 1 and Table 1.\n",
        encoding="utf-8",
    )
    (proj_dir / "LICENSE").write_text("MIT\n", encoding="utf-8")
    (proj_dir / "requirements.txt").write_text("numpy==1.26.4\n", encoding="utf-8")
    (proj_dir / "run_all.py").write_text("if __name__ == '__main__':\n    print('ok')\n", encoding="utf-8")
    (proj_dir / "custom_draft" / "article.tex").write_text(
        r"""\documentclass{article}
\begin{document}
\begin{abstract}
Stochastic variance-reduced gradient descent converges slowly under step-size misspecification. Variance spikes stall inner-loop iterates. Polyak step sizes restore linear convergence under strong convexity. Across 200 quadratic benchmarks, iteration count drops by 42.0\%.
\end{abstract}
\section{Introduction}
Variance reduction accelerates empirical risk minimization \citep{lei2018}, see Figure~\ref{fig:svrg}.
\begin{figure}[t]
\includegraphics[width=\columnwidth,keepaspectratio]{svrg_mech.pdf}
\caption{Mechanism schematic contrasting constant-step oscillation with Polyak step adaptation.}
\label{fig:svrg}
\end{figure}
\section{Conclusion}
Summary of convergence guarantees.
\section*{Limitations}
Linear convergence rates require strongly convex objectives with Lipschitz gradients.
\section*{Impact Statement}
Optimization methodology study with zero societal risk.
\end{document}
""",
        encoding="utf-8",
    )
    (proj_dir / "custom_draft" / "supplement.tex").write_text(
        r"\documentclass{article}\begin{document}\section{Proofs}Details.\end{document}",
        encoding="utf-8",
    )
    (proj_dir / "custom_draft" / "refs.bib").write_text(
        "@article{lei2018,\n  author={Lei, Jing},\n  title={Optimization},\n  journal={ICML},\n  year={2018},\n  doi={10.1080/01621459.2017.1307116}\n}\n",
        encoding="utf-8",
    )

    orig_sha = compute_original_tree_digest(proj_dir)
    onboard_project_to_foundry(ledger, proj_dir, venue="ICML", project_id="svrg")

    gap_called = {"n": 0}
    exec_attempts = {"n": 0}

    def fake_reviewer(role: str, prompt: str, sb_dir: Path) -> GateResult:
        if '"converged": true|false' in prompt:
            gap_called["n"] += 1
            if gap_called["n"] == 1:
                return GateResult(
                    "agent_" + role,
                    "PASS",
                    "ok",
                    evidence={
                        "output": json.dumps(
                            {
                                "converged": False,
                                "score": 6.8,
                                "proposals": [
                                    {
                                        "tier": 3,
                                        "ev_score": 82.0,
                                        "action_type": "REVISE_PROSE_CLAIM",
                                        "target_rel_path": "custom_draft/article.tex",
                                        "anchor_locator": "svrg_condition_number_scope",
                                        "problem_statement": "Clarify strong-convexity condition-number regime in Conclusion.",
                                    }
                                ],
                            }
                        )
                    },
                )
            return GateResult(
                "agent_" + role,
                "PASS",
                "ok",
                evidence={"output": json.dumps({"converged": True, "score": 8.9, "verified_fixed_ids": ["W1"], "proposals": []})},
            )

        if "<UNTRUSTED_VERSION_A>\n" in prompt:
            va = prompt.split("<UNTRUSTED_VERSION_A>\n", 1)[1].split("\n</UNTRUSTED_VERSION_A>", 1)[0]
            w = "A" if "bounded condition number" in va else "B"
            return GateResult("agent_" + role, "PASS", "ok", evidence={"output": json.dumps({"winner": w, "status": "APPROVE", "critique": "Clearer scope"})})
        return GateResult("agent_" + role, "PASS", "ok", evidence={"output": "{}"})

    def fake_workspace_executor(role: str, prompt: str, trial_wt: Path) -> GateResult:
        """Simulate `codex -s workspace-write` / `claude --allowedTools` editing files directly on disk without JSON `patches`!"""
        exec_attempts["n"] += 1
        target_tex = trial_wt / "custom_draft" / "article.tex"
        cur = target_tex.read_text(encoding="utf-8")
        if exec_attempts["n"] == 1:
            # First attempt introduces an unclosed `{` brace -> deterministic LaTeX balance gate discards & logs `discard` in results.tsv!
            target_tex.write_text(cur.replace("Summary of convergence guarantees.", "Summary under \\textbf{broken brace"), encoding="utf-8")
            return GateResult("executor_" + role, "PASS", "direct edit 1", evidence={"output": "Edited custom_draft/article.tex directly."})
        # Second attempt makes a clean direct workspace edit!
        target_tex.write_text(
            cur.replace(
                "Summary of convergence guarantees.",
                "Summary of linear convergence guarantees under bounded condition number.",
            ),
            encoding="utf-8",
        )
        return GateResult("executor_" + role, "PASS", "direct edit 2", evidence={"output": "Fixed Conclusion directly in workspace."})

    # Step 1: Gap sweep populates W1 in REVIEW_STATE.json -> Attempt 1 fails LaTeX balance (`discard`)
    s1 = execute_single_closed_loop_step(
        ledger,
        "svrg",
        agent_invoke_fn=fake_reviewer,
        executor_invoke_fn=fake_workspace_executor,
        available_roles_override=["opus", "astra"],
    )
    assert s1["promoted"] is False

    # Step 2: Retry resolves W1 via direct workspace edit (`keep` commit in `autoresearch_repo`!)
    s2 = execute_single_closed_loop_step(
        ledger,
        "svrg",
        agent_invoke_fn=fake_reviewer,
        executor_invoke_fn=fake_workspace_executor,
        available_roles_override=["opus", "astra"],
    )
    assert s2["promoted"] is True
    assert len(s2["autoresearch_commit"]) >= 7
    prior = load_aris_review_state(proj_dir)
    kept = read_autoresearch_results_tsv(proj_dir)[-1]
    assert kept["review_score"] is None and prior["score_source"] == "inherited"
    assert kept["draft_sha256"] and kept["draft_sha256"] != prior["draft_sha256"]

    # Step 3: Next review sweep verifies W1 FIXED and reaches CONVERGED_READY_FOR_PI
    s3 = execute_single_closed_loop_step(
        ledger,
        "svrg",
        agent_invoke_fn=fake_reviewer,
        executor_invoke_fn=fake_workspace_executor,
        available_roles_override=["opus", "astra"],
    )
    assert s3["work_state"] == "CONVERGED_READY_FOR_PI"

    # Verify original project untouched, Git repo intact, `results.tsv` has seed+discard+keep, and `REVIEW_STATE.json` has W1 FIXED!
    assert compute_original_tree_digest(proj_dir) == orig_sha
    git_mgr = AutoresearchGitRepo(proj_dir)
    assert (git_mgr.repo_dir / ".git").exists()

    tsv_rows = read_autoresearch_results_tsv(proj_dir)
    statuses = [r["status"] for r in tsv_rows]
    assert "seed" in statuses and "discard" in statuses and "keep" in statuses

    r_state = load_aris_review_state(proj_dir)
    assert r_state["positive_consensus"] is True
    assert r_state["latest_score"] == 8.9
    assert r_state["score_history"][-1]["draft_sha256"] == kept["draft_sha256"]
    assert any(w["id"] == "W1" and w["status"] == "FIXED" for w in r_state["weaknesses"])
