from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from paper_arsenal.agents.blind_court import run_blind_phase1_audit
from paper_arsenal.cli import main
from paper_arsenal.formal.lean_bridge import (
    audit_anti_mathiness_suite,
    extract_lean_megatheorems,
    verify_latex_to_lean_statement_alignment,
)
from paper_arsenal.gates import GateResult, summarize_release_readiness
from paper_arsenal.ledger.store import FoundryLedger
from paper_arsenal.radar.pitch import (
    audit_title_against_venue_trends,
    evaluate_reduction_kill_test,
    fetch_recent_venue_exemplar_titles,
    probe_community_pain_points,
)
from paper_arsenal.scholar.citations import (
    audit_related_work_laundry_list,
    compile_venue_styled_bib,
    discover_active_subtopic_reviewer_groups,
    parse_bibtex_entries,
    verify_bib_entries_doi_and_title,
)
from paper_arsenal.scholar.evidence_matrix import EvidenceMatrixManager
from paper_arsenal.submission.compliance import audit_submission_compliance
from paper_arsenal.submission.levers import (
    build_rebuttal_bank_plan,
    build_routing_and_nomination_pack,
    diagnose_abstract_and_champion_kit,
)
from paper_arsenal.submission.release import (
    build_arxiv_1401_et_checklist,
    scaffold_polyglot_trust_wrapper,
    verify_single_core_and_five_year_reuse_surface,
)
from paper_arsenal.visuals.fig_lint import (
    audit_manuscript_visuals_and_tells,
    extract_peer_figure1_trends,
)
from paper_arsenal.visuals.tables import compile_kaiming_benchmark_table


def test_promise_01_07_title_exemplars_kill_test_5d_and_community_probe() -> None:
    assert callable(fetch_recent_venue_exemplar_titles)
    exemplars = [
        "Anytime-Valid Conformal Risk Control Under Covariate Shift",
        "Variance-Reduced Stochastic Gradient Descent with Polyak Step Sizes",
        "Minimax Optimal Conformal Prediction Under Heavy-Tailed Noise",
        "Cross-Validated James-Stein Shrinkage for High-Dimensional Regression",
    ]

    hype = audit_title_against_venue_trends(
        "Unleashing Towards a Unified Paradigm for Adaptive Conformal Prediction",
        recent_oral_titles=exemplars,
        venue="ICML",
    )
    assert hype["passed"] is False and any("clich" in msg.lower() for msg in hype["issues"])

    textbook = audit_title_against_venue_trends(
        "A Study of Conditional Quantiles Under Martingale Dependence",
        recent_oral_titles=exemplars,
        venue="ICML",
    )
    assert textbook["passed"] is False and any("textbook" in msg.lower() for msg in textbook["issues"])

    crisp = audit_title_against_venue_trends(
        "Anytime-Valid Conformal Risk Control Under Sequential Covariate Shift",
        recent_oral_titles=exemplars,
        venue="ICML",
    )
    assert crisp["passed"] is True

    # 1-Page Reduction Kill Test: fails on algebraic collapse OR missing mathematical obstruction
    collapsed = evaluate_reduction_kill_test(
        "Weighted Conformal Score",
        "Romano 2019",
        distinct_mechanism_witness="Sequential covariate shift breaks exchangeability.",
        proposed_objective_or_bound=r"\alpha * x + \beta",
        prior_objective_or_bound=r"\lambda * z + \mu",
    )
    assert collapsed["killed"] is True and collapsed["algebraic_collapse_detected"] is True

    # Distinct variable structure preserved: `x + x` != `x + y` (no false algebraic collapse!)
    distinct_dep = evaluate_reduction_kill_test(
        "Cross-Term Martingale",
        "Prior 2024",
        distinct_mechanism_witness="Sequential covariate shift breaks martingale filtration independence.",
        proposed_objective_or_bound="x + y",
        prior_objective_or_bound="x + x",
    )
    assert distinct_dep["algebraic_collapse_detected"] is False and distinct_dep["killed"] is False

    # Generic >=35-char prose WITHOUT any mathematical/structural obstruction keyword is KILLED!
    fluff_witness = evaluate_reduction_kill_test(
        "Better Wrapper",
        "Prior 2024",
        distinct_mechanism_witness="Our method is much better and achieves superior empirical results on many tasks.",
    )
    assert fluff_witness["killed"] is True

    survived = evaluate_reduction_kill_test(
        "Shift-Safe Stopped Conformal Calibrator",
        "Tibshirani 2019",
        distinct_mechanism_witness="Covariate drift breaks optional stopping filtration independence.",
        proposed_objective_or_bound="sup_t M_t / sqrt(V_t + c)",
        prior_objective_or_bound="sum_t Z_t / sqrt(n)",
        novelty_axes={"stronger": True, "broader": True},
    )
    assert survived["killed"] is False and len(survived["supervisor_5d_active_axes"]) == 2

    # Optional Agent-Reach community probe: off by default and blocks draft-leaking long queries
    off_res = probe_community_pain_points("conformal drift", enabled=False)
    assert off_res["enabled"] is False
    with pytest.raises(ValueError, match="<=6 words"):
        probe_community_pain_points(
            "our secret unpublished theorem proves minimax rate log p over n for shrinkage regression",
            enabled=True,
        )


def test_promise_02_03_08_10_11_abstract_champion_routing_nominations_rebuttal() -> None:
    bad_tex = r"""
    \begin{abstract}
    We propose a new conformal predictor. It works well on benchmarks.
    \end{abstract}
    \section{Introduction}
    Our contributions are:
    \begin{itemize}
      \item We propose a new predictor.
      \item We conduct extensive experiments on several datasets to validate effectiveness.
    \end{itemize}
    \section{Limitations}
    A limitation of our method is that it requires a GPU for training.
    \section{Conclusion}
    Future work remains.
    """
    bad_diag = diagnose_abstract_and_champion_kit(bad_tex)
    assert bad_diag["abstract_four_beats"]["all_four_present"] is False
    assert bad_diag["three_site_champion_echo_ok"] is False
    assert len(bad_diag["filler_experiment_bullets"]) >= 1
    assert len(bad_diag["fake_humble_limitations"]) >= 1

    good_tex = r"""
    \begin{abstract}
    Existing split conformal predictors fail when test covariates drift sequentially across deployment batches.
    This breakdown stems from non-exchangeable likelihood ratios that invalidate classical empirical quantile bounds.
    We introduce a likelihood-weighted conformal martingale that restores finite-sample coverage under shift.
    Across 1,200 non-stationary benchmark runs, our estimator improves empirical coverage from 78.2\% to 90.4\%.
    \end{abstract}
    \section{Introduction}
    \begin{assumption}[Bounded Likelihood Ratio]\label{ass:a1}
    Radon-Nikodym density ratios remain bounded above by $B < \infty$.
    \end{assumption}
    Prior work \citep{tibshirani2019conformal} assumes static covariate shift.
    We introduce a likelihood-weighted conformal martingale that restores finite-sample coverage under shift:
    \begin{itemize}
      \item Optimal stopping filtration bound (\Cref{thm:main}).
      \item Matched-budget covariate-shift benchmark gains (\Cref{tab:main}, \Cref{fig:mech}).
    \end{itemize}
    \section{Limitations}
    Empirical coverage degrades below 0.85 when effective sample size drops under < 20 for calibration windows shorter than n < 24 samples (\Cref{fig:mech}).
    \section{Conclusion}
    We introduce a likelihood-weighted conformal martingale that restores finite-sample coverage under shift with finite-sample validity.
    """
    good_diag = diagnose_abstract_and_champion_kit(good_tex)
    assert good_diag["abstract_four_beats"]["all_four_present"] is True
    assert good_diag["three_site_champion_echo_ok"] is True
    assert good_diag["filler_experiment_bullets"] == []
    assert good_diag["has_measured_quantitative_boundary"] is True

    # Manuscript-aware Rebuttal Bank (`CVPR` 1-page inoculation vs `ICML` warm bank extracting Assumption + cited baseline)
    rb_cvpr = build_rebuttal_bank_plan("CVPR", domain="ml", tex_text=good_tex)
    assert rb_cvpr["rebuttal_allows_new_experiments"] is False
    rb_icml = build_rebuttal_bank_plan("ICML", domain="stats", tex_text=good_tex)
    assert rb_icml["manuscript_specific_count"] >= 2
    all_objs = " ".join(c["objection"] for c in rb_icml["concerns"])
    assert "Bounded Likelihood Ratio" in all_objs and "tibshirani2019conformal" in all_objs

    # COI-filtered nominations (`Management Science`: 1 DE + 3 AE + 5 Reviewers; excludes COI surname AND co-authors `Student`!)
    bib_entries = parse_bibtex_entries(
        """
        @article{coi2025, author={Coiauthor, Alice and Student, Bob}, title={Related}, journal={Management Science}, year={2025}}
        @article{coauth2, author={Student, Bob}, title={Solo}, journal={Management Science}, year={2025}}
        @article{p1, author={Alpha, Emma}, title={T1}, journal={Management Science}, year={2025}}
        @article{p2, author={Beta, Liam}, title={T2}, journal={Operations Research}, year={2024}}
        @article{p3, author={Gamma, Noah}, title={T3}, journal={Management Science}, year={2024}}
        @article{p4, author={Delta, Olivia}, title={T4}, journal={Annals of Statistics}, year={2025}}
        @article{p5, author={Epsilon, Sophia}, title={T5}, journal={JASA}, year={2024}}
        @article{p6, author={Zeta, Mason}, title={T6}, journal={Management Science}, year={2025}}
        @article{p7, author={Eta, Ava}, title={T7}, journal={Operations Research}, year={2025}}
        @article{p8, author={Theta, Lucas}, title={T8}, journal={Management Science}, year={2023}}
        @article{p9, author={Iota, Mia}, title={T9}, journal={JASA}, year={2025}}
        """
    )
    nom = build_routing_and_nomination_pack(
        venue="Management Science",
        tex_text=good_tex,
        bib_entries=bib_entries,
        coi_surnames_or_institutions=["Coiauthor"],
    )
    assert all("coiauthor" not in c["name"].lower() and "student" not in c["name"].lower() for c in nom["coi_screened_reviewer_candidates"])
    assert nom["required_nomination_cardinality"]["DE"] == 1


def test_promise_04_16_17_18_19_citations_doi_iso4_groups_trace_and_related_work(tmp_path: Path) -> None:
    proj = tmp_path / "cardiff_proj"
    proj.mkdir()
    litdb = tmp_path / "global_litdb.sqlite"
    ev = EvidenceMatrixManager(proj, global_litdb_path=litdb)

    ev.init_protocol(
        research_question="Does sequential covariate shift inflate miscoverage in split conformal prediction?",
        study_design="observational",
        inclusion_criteria=["Peer-reviewed or arXiv full text verified"],
        exclusion_criteria=["Blog posts without formal analysis"],
    )
    ev.log_search_track("track_theory", "OpenAlex", "conformal martingale covariate shift", 42, 6, "Kept finite-sample proofs")
    for idx in range(3):
        ev.log_search_track("track_cap", "arXiv", f"query {idx}", 10, 2, "screen", max_queries_per_track=3)
    with pytest.raises(ValueError, match="budget cap"):
        ev.log_search_track("track_cap", "arXiv", "query overflow", 10, 2, "screen", max_queries_per_track=3)

    # Primary quote containing "The following theorem holds" MUST NOT be demoted to secondary citation!
    prim_following = ev.add_evidence_row(
        cite_key="ville1939primary",
        claim_type="AUTHOR_ORIGINAL_FINDING",
        main_findings="The following theorem holds for supermartingales.",
        methodology_family="Exchangeable Supermartingale School",
        verbatim_quote="The following theorem holds for nonnegative supermartingales.",
        source_full_text="The following theorem holds for nonnegative supermartingales.",
        locator="p. 1",
    )
    assert prim_following["row"]["claim_type"] == "AUTHOR_ORIGINAL_FINDING" and prim_following["row"]["verified"] is True

    # Secondary citation (`CITED_PRIOR_CLAIM`) automatically enqueues a blocking primary-source trace!
    sec_row = ev.add_evidence_row(
        cite_key="smith2024survey",
        claim_type="CITED_PRIOR_CLAIM",
        main_findings="As shown by Ville (1939), nonnegative supermartingales obey maximal tail bounds.",
        methodology_family="Exchangeable Supermartingale School",
        key_assumptions="Exchangeable increments",
        research_question="Survey of stopping bounds",
        author_stated_limitations="Does not study sequential covariate shift",
        doi="10.1214/24-AOS1001",
        locator="Page 4",
        verbatim_quote="As shown by Ville (1939), any nonnegative supermartingale satisfies maximal tail bounds.",
        study_design="observational",
    )
    ticket = sec_row["primary_trace_ticket"]
    assert ticket is not None and ticket["ticket_id"].startswith("TR-")

    # Inference row + open contradiction
    ev.add_evidence_row(
        cite_key="synth_note",
        claim_type="AGENT_INFERENCE",
        main_findings="Covariate drift likely degrades unweighted quantile intervals.",
        methodology_family="Sequential Shift School",
    )
    ev.register_contradiction(
        contradiction_id="C-01",
        topic="Finite-sample coverage of weighted conformal intervals under heavy tails",
        side_a_keys=["tibshirani2019"],
        side_b_keys=["barber2023"],
        mechanism_of_disagreement="Known likelihood ratio vs estimated density ratio error",
    )

    # Epistemological guard: blocks turning single-paper scope into field-wide gap!
    gap_check = ev.evaluate_field_gap_claim("To our knowledge, no prior work has studied sequential covariate shift.")
    assert gap_check["verified_field_gap"] is False

    # Cold-session paragraph auditor catches `[EVIDENCE NEEDED]`, unresolved trace, cited inference, causal inflation, and open contradiction!
    draft_bad = r"""
    Prior theory establishes maximal bounds \citep{smith2024survey}, and covariate drift degrades intervals \citep{synth_note}.

    Observational telemetry proves that covariate drift causes a 30\% drop [EVIDENCE NEEDED] and no prior work has studied it.
    """
    cold_bad = ev.run_cold_session_paragraph_audit(draft_bad)
    assert cold_bad.status == "FAIL"
    assert len(cold_bad.evidence["violations"]) >= 4

    # Resolve primary trace against real primary text + reuse persistent PhD `litdb.sqlite` from a second project!
    prim_text = "Theorem 1. Any nonnegative supermartingale satisfies P(sup M_t >= 1/alpha) <= alpha."
    res_tr = ev.resolve_primary_trace(
        ticket["ticket_id"],
        "ville1939etude",
        prim_text,
        "nonnegative supermartingale satisfies P(sup M_t >= 1/alpha) <= alpha",
        "Theorem 1",
    )
    assert res_tr["resolved"] is True
    ev_paper2 = EvidenceMatrixManager(tmp_path / "second_paper_proj", global_litdb_path=litdb)
    assert len(ev_paper2.query_global_literature("supermartingale")) >= 1

    # Empty audit_log MUST NOT fabricate an affirmative AI disclosure statement!
    assert ev_paper2.compile_ai_disclosure_statement("ICML") == ""
    # Unknown `\cite{absent}` against an empty evidence matrix MUST FAIL `cold-audit`!
    assert ev_paper2.run_cold_session_paragraph_audit(r"Claim \citep{absent2025}.").status == "FAIL"
    # Two verified rows from the SAME paper MUST NOT launder into `VERIFIED_FIELD_RESEARCH_GAP`!
    ev_paper2.log_search_track("t1", "openalex", "q1", 10, 2, "r")
    ev_paper2.log_search_track("t1", "arxiv", "q2", 10, 2, "r")
    ev_paper2.log_search_track("t1", "crossref", "q3", 10, 2, "r")
    ev_paper2.add_evidence_row(
        cite_key="same2025",
        doi="10.1000/same",
        claim_type="AUTHOR_ORIGINAL_FINDING",
        main_findings="Finding 1",
        methodology_family="FamA",
        verbatim_quote="Exact quote one.",
        source_full_text="Exact quote one. Exact quote two.",
        locator="p. 1",
    )
    ev_paper2.add_evidence_row(
        cite_key="same2025_alias",
        doi="10.1000/same",
        claim_type="AUTHOR_ORIGINAL_FINDING",
        main_findings="Finding 2",
        methodology_family="FamA",
        verbatim_quote="Exact quote two.",
        source_full_text="Exact quote one. Exact quote two.",
        locator="p. 2",
    )
    assert ev_paper2.evaluate_field_gap_claim("No prior work studied X.", methodology_family="FamA")["verified_field_gap"] is False

    ev.log_ai_audit_entry("stage5", "claude-opus", "Verified Ville primary locator", "PI")
    disc = ev.compile_ai_disclosure_statement("ICML")
    assert "AI Assistance Disclosure" in disc

    # `.bib` mismatched title/DOI detection + Full <-> ISO-4 bidirectional journal compiler + `{Bayesian}` + `et al.` ban
    hijacked_bib = "@article{bad1, author={Doe, John and others}, title={Completely Fabricated Title About Quantum Cats}, journal={Annals of Statistics}, year={2025}, doi={10.1214/25-AOS1001}}\n"
    doi_gate = verify_bib_entries_doi_and_title(
        hijacked_bib,
        metadata_registry={"10.1214/25-aos1001": {"title": "Martingale Stopping Bounds for Sequential Tests", "year": 2025}},
        online_lookup=False,
    )
    assert doi_gate.status == "FAIL"

    comp_iso = compile_venue_styled_bib(
        "@article{ok1, author={Doe, John}, title={Bayesian llm calibration}, journal={Annals of Statistics}, year={2025}, doi={10.1214/25-AOS1234}}\n",
        journal_style="iso4",
    )
    assert comp_iso["clean"] is True
    assert "Ann. Statist." in comp_iso["compiled_bib"]
    assert "{Bayesian}" in comp_iso["compiled_bib"] and "{LLM}" in comp_iso["compiled_bib"]

    comp_full = compile_venue_styled_bib(comp_iso["compiled_bib"], journal_style="full")
    assert "Annals of Statistics" in comp_full["compiled_bib"]

    groups = discover_active_subtopic_reviewer_groups(
        "conformal calibration",
        comp_full["compiled_bib"],
        recent_works=[
            {"title": "SplitConformalPlus", "year": 2025, "authors": ["A. First", "R. SeniorGroup"], "cited_by_count": 40},
            {"title": "Cited Work", "year": 2025, "authors": ["John Doe"], "cited_by_count": 20},
        ],
        online_lookup=False,
    )
    assert len(groups["missing_likely_referee_groups"]) == 1

    # Related Work laundry-list detector
    rw_bad = r"""
    \section{Related Work}
    \citet{smith2022} proposed split conformal intervals for regression models.
    \citet{jones2023} introduced quantile-weighted scores under covariate shift.
    \citet{lee2024} studied jackknife-plus intervals on small tabular datasets.
    \citet{wang2024} developed online conformal tracking for time series.
    However, none of them addresses sequential likelihood-ratio drift.
    """
    assert audit_related_work_laundry_list(rw_bad)["laundry_list_detected"] is True


def test_promise_06_20_lean_statement_equivalence_and_anti_mathiness_blind_court(tmp_path: Path) -> None:
    latex_thm = r"""
    \begin{theorem}[Uniform Stopped Martingale Control]
    Under Assumption (A1), uniformly over $x$,
    $\Pr(\sup_{x} |M_n(x)| \ge t) \le \delta$.
    \end{theorem}
    """
    lean_weakened = """
    @[megatheorem]
    theorem main_bound (x : X) (h_extra1 : Bounded x) (h_extra2 : Smooth x) (h_extra3 : Convex x) (h_extra4 : Lip x) :
      ∀ ε > 0, ∃ N, ∀ n ≥ N, Prob (abs (M_n x) >= ε) <= delta := by
      exact trivial
    """
    assert extract_lean_megatheorems(lean_weakened) == {"main_bound"}
    # Commented-out `-- @[megatheorem] axiom fake_ax` MUST NEVER be extracted!
    assert extract_lean_megatheorems("-- @[megatheorem]\naxiom fake_ax : 1 = 2\n/- @[megatheorem] axiom block_ax : False -/") == set()
    align_fail = verify_latex_to_lean_statement_alignment(latex_thm, lean_weakened)
    assert align_fail.status == "FAIL"

    lean_aligned = """
    @[megatheorem]
    theorem main_bound (hA1 : AssumptionA1) :
      Prob (sSup (fun x => abs (M_n x)) >= t) <= delta := by
      exact trivial
    """
    assert verify_latex_to_lean_statement_alignment(latex_thm, lean_aligned).status == "PASS"
    # Unrelated `: True` stub MUST FAIL statement alignment against uniform bound!
    assert verify_latex_to_lean_statement_alignment(latex_thm, "theorem unrelated : True := by trivial").status == "FAIL"
    # Legitimate Markov-chain theorem MUST NOT trigger repackaged Markov's inequality false positive!
    mc_tex = r"\section{Theory}\begin{theorem}[Ergodic Mixing]\label{thm:mc}For an ergodic Markov chain $X_t$, $|\hat{\mu}_n - \mu| \le 1/n$.\end{theorem}"
    assert audit_anti_mathiness_suite(mc_tex)["textbook_repackaged_theorem1"] is False

    # Full 6-trap Anti-Mathiness suite
    mathy_tex = r"""
    \section{Theory}
    Assume (A1) and (A2).
    \begin{theorem}[Concentration]
    For linear model loss, by Hoeffding's inequality $\Pr(|S| \ge t) \le 2$,
    where true parameter $\theta$ satisfies $\mathbb{E}[\theta] = 0$ with high probability.
    \end{theorem}
    \begin{proof}
    By (A1), clearly this holds for empirical estimator $\theta$.
    \end{proof}
    \section{Experiments}
    We train a 12-layer Transformer and ResNet-50 on CIFAR-100.
    """
    am = audit_anti_mathiness_suite(mathy_tex)
    assert am["passed"] is False
    assert am["theory_experiment_disconnect"] is True
    assert am["textbook_repackaged_theorem1"] is True
    assert am["unindexed_expectation_count"] >= 1 and len(am["advisory_warnings"]) >= 1
    assert len(am["bare_whp_theorems"]) >= 1
    assert len(am["population_vs_sample_symbol_drift"]) >= 1
    assert "(A2)" in am["unused_assumptions"]

    # Verify BlindCourt static guard vetoes bare `with high probability` (`math_quantifier_ok = False`)
    ledger = FoundryLedger(tmp_path / "l.sqlite", tmp_path / "ev", tmp_path / "sn")
    pdir = tmp_path / "bc_proj"
    (pdir / "paper").mkdir(parents=True)
    (pdir / "paper" / "main.tex").write_text(mathy_tex, encoding="utf-8")
    ledger.register_project("p1", "Test", "new", "ICML", "A", pdir)
    bc_res = run_blind_phase1_audit(
        ledger=ledger,
        project_id="p1",
        hypothesis_id="H1",
        raw_metrics={"seeds": [0, 1, 2, 3, 4]},
        theorem_skeleton=mathy_tex,
        code_diff="",
        work_dir=pdir,
        execute_cli=False,
    )
    assert bc_res["verdict"] == "VETO" and bc_res["findings"]["math_quantifier_ok"] is False

    # Mandatory release gate profile blocks partial gate lists AND blocks `mandatory=False, status='UNAVAILABLE'` bypass!
    from paper_arsenal.gates import MANDATORY_RELEASE_GATE_PROFILE

    partial = summarize_release_readiness([GateResult("number_provenance", "PASS")], enforce_mandatory_profile=True)
    assert partial["release_ready"] is False and len(partial["missing_required_gates"]) >= 4
    bypass_attempt = [GateResult(g, "UNAVAILABLE", mandatory=False) for g in MANDATORY_RELEASE_GATE_PROFILE]
    assert summarize_release_readiness(bypass_attempt, enforce_mandatory_profile=True)["release_ready"] is False


def test_promise_05_09_21_22_table1_trust_peer_fig1_and_visual_amateurism(tmp_path: Path) -> None:
    # Unpaired seed_ids raises ValueError
    with pytest.raises(ValueError, match="seed_ids"):
        compile_kaiming_benchmark_table(
            caption="Main benchmark.",
            label="tab:t1",
            metrics=[{"key": "tpr", "header": "TPR", "higher_is_better": True, "decimals": 1}],
            fair_rows=[
                {"name": "Baseline", "is_ours": False, "seed_ids": [0, 1, 2], "values": {"tpr": [80.0, 81.0, 79.0]}},
                {"name": "Ours", "is_ours": True, "seed_ids": [1, 2, 3], "values": {"tpr": [88.0, 89.0, 87.0]}},
            ],
        )

    # Requiring honest boundary column rejects cherry-picked all-win table, passes with boundary column + dual Reported/Re-run!
    with pytest.raises(ValueError, match="honest boundary"):
        compile_kaiming_benchmark_table(
            caption="Cherry-picked.",
            label="tab:cp",
            metrics=[{"key": "tpr", "header": "TPR", "higher_is_better": True, "decimals": 1}],
            fair_rows=[
                {"name": "Baseline", "is_ours": False, "values": {"tpr": [70.0, 71.0, 72.0]}},
                {"name": "Ours", "is_ours": True, "values": {"tpr": [90.0, 91.0, 92.0]}},
            ],
            require_honest_boundary_col=True,
        )

    honest_tab = compile_kaiming_benchmark_table(
        caption="Matched-budget comparison (mean ± SE over 3 paired seeds).",
        label="tab:honest",
        metrics=[
            {"key": "adaptive", "header": "Adaptive Reuse", "higher_is_better": True, "decimals": 1},
            {"key": "iid_short", "header": "Short i.i.d. (n=12)", "higher_is_better": True, "decimals": 1},
        ],
        fair_rows=[
            {
                "name": "GreenList",
                "is_ours": False,
                "seed_ids": [0, 1, 2],
                "values": {"adaptive": [61.0, 62.0, 60.0], "iid_short": [78.0, 79.0, 78.5]},
                "reported_values": {"adaptive": 64.0},
            },
            {
                "name": "Ours",
                "is_ours": True,
                "seed_ids": [0, 1, 2],
                "values": {"adaptive": [91.0, 92.0, 90.5], "iid_short": [74.0, 74.5, 73.5]},
            },
        ],
        require_honest_boundary_col=True,
    )
    assert "64.0" in honest_tab

    trends = extract_peer_figure1_trends(
        [r"\begin{figure*}[t]\includegraphics[width=\textwidth]{fig1_overview.pdf}\caption{Failure contrast and architecture overview.}\end{figure*}"]
    )
    assert trends["double_col_hero_rate"] == 1.0 and trends["mechanism_fig1_rate"] == 1.0

    amateur_tex = r"""
    We evaluate our large-scale scalable algorithm exclusively on MNIST and Boston Housing.
    \begin{table}[t]
    \caption{Ablation results.}
    \begin{tabular}{lc}
    Full & 90.0 \pm 1.2 \\
    w/o A & 88.8 \pm 1.1 \\
    w/o B & 87.6 \pm 1.1 \\
    w/o C & 86.4 \pm 1.2 \\
    \end{tabular}
    \end{table}
    \begin{figure}[t]
    \includegraphics[width=3in,height=2in]{acc_curve1.png}
    \caption{Benchmark accuracy across token budgets.}
    \end{figure}
    \begin{figure}[t]
    \includegraphics[width=0.9\linewidth]{acc_curve2.pdf}
    \caption{Runtime scaling on synthetic benchmarks.}
    \end{figure}
    \begin{figure}[t]
    \includegraphics[width=0.9\linewidth]{acc_curve3.pdf}
    \caption{Sensitivity to temperature parameter.}
    \end{figure}
    """
    amateur_code = """
    import matplotlib.pyplot as plt
    plt.plot([1, 2], [3, 4], color='#1f77b4')
    ax.set_title('Benchmark accuracy across token budgets')
    try:
        data = load_real()
    except Exception:
        pass
    x = dummy_data
    """
    vis_rep = audit_manuscript_visuals_and_tells(amateur_tex, code_text=amateur_code, venue="icml")
    assert vis_rep["passed"] is False
    joined_issues = "\n".join(vis_rep["table_issues"] + vis_rep["figure_issues"] + vis_rep["five_surface_ai_tells"]).lower()
    assert "uniform ablation" in joined_issues
    assert "large-scale" in joined_issues
    assert "0 mechanism" in joined_issues
    assert "tab10" in joined_issues
    assert "keepaspectratio" in joined_issues
    assert "duplicates latex" in joined_issues
    assert "synthetic/dummy" in joined_issues


def test_promise_12_13_14_15_24_wrappers_reuse_arxiv_clock_ai_disclosure_and_harmonize(tmp_path: Path) -> None:
    # Single-core wrapper + 5-year reuse surface (30s / 3m / 30m)
    w_proj = tmp_path / "reuse_proj"
    scaffold_polyglot_trust_wrapper(w_proj, "conformalpack", "ICML")
    (w_proj / "README.md").write_text(
        "# conformalpack\n\n## 30-Second Core Takeaway\nShift-robust conformal risk calibration.\n\n"
        "```bash\npython demo/app.py --input data.csv\n```\n",
        encoding="utf-8",
    )
    clean_tex = (
        r"\begin{theorem}[Sequential Conformal Coverage Theorem]\label{thm:vr} Bound holds.\end{theorem}"
        "\n\\section{Impact Statement}\nEthical statistical methodology analysis with LLM-assisted verification.\n"
    )
    reuse_ok = verify_single_core_and_five_year_reuse_surface(w_proj, tex_text=clean_tex)
    assert reuse_ok.status == "PASS"

    # Duplicating core algorithm definition in a second file triggers single-core violation!
    dup_file = w_proj / "second_impl.py"
    dup_file.write_text((w_proj / "core_engine.py").read_text(encoding="utf-8"), encoding="utf-8")
    assert verify_single_core_and_five_year_reuse_surface(w_proj, tex_text=clean_tex).status == "FAIL"

    # Timezone-aware 14:01 ET window check using pure UTC timestamps + pure-stdlib DST fallback (works on Windows without tzdata!)
    from paper_arsenal.submission.release import _utc_to_us_eastern_fallback

    mon_1405_et_in_utc = datetime(2026, 5, 4, 18, 5, tzinfo=timezone.utc)  # Monday 14:05 EDT (UTC-4)
    fri_1405_et_in_utc = datetime(2026, 5, 8, 18, 5, tzinfo=timezone.utc)  # Friday 14:05 EDT (UTC-4)
    assert _utc_to_us_eastern_fallback(mon_1405_et_in_utc).hour == 14
    assert build_arxiv_1401_et_checklist("Same Title", "Same Title", submission_utc=mon_1405_et_in_utc)["in_1401_et_golden_window"] is True
    assert build_arxiv_1401_et_checklist("Same Title", "Same Title", submission_utc=fri_1405_et_in_utc)["in_1401_et_golden_window"] is False

    # Mandatory AI-assistance disclosure check
    no_ai_tex = "\\section{Introduction}\nHello.\n\\section{Impact Statement}\nBroad impact.\n"
    assert audit_submission_compliance(no_ai_tex, venue="ICML", ai_assisted=True).status == "FAIL"
    assert (
        audit_submission_compliance(
            no_ai_tex,
            venue="ICML",
            ai_assisted=True,
            ai_disclosure_text="We used an LLM coding assistant with full human verification.",
        ).status
        == "PASS"
    )

    # End-to-end `foundry harmonize` CLI: even when `--project-dir` points directly to `.../paper`,
    # `.foundry/reports/workbench.html` MUST be built OUTSIDE `paper/` and return exact `rc == 0` on clean project!
    h_proj = tmp_path / "harm_proj"
    (h_proj / "paper").mkdir(parents=True)
    (h_proj / "requirements.txt").write_text("numpy==2.0.0\n", encoding="utf-8")
    (h_proj / "LICENSE").write_text("MIT\n", encoding="utf-8")
    (h_proj / "CITATION.cff").write_text("cff-version: 1.2.0\n", encoding="utf-8")
    (h_proj / "README.md").write_text("# Clean Repo\nReproduces Figure 1 in 2 minutes on CPU.\n", encoding="utf-8")
    (h_proj / "paper" / "main.tex").write_text(
        r"""
        \documentclass{article}
        \begin{document}
        \begin{abstract}
        Existing conformal calibrators fail under sequential covariate drift.
        This failure stems from non-exchangeable density ratios across batches.
        We introduce a likelihood-weighted conformal calibrator with finite-sample control.
        Across 500 runs, empirical coverage rises from 76.0\% to 90.5\%.
        \end{abstract}
        \section{Introduction}
        We introduce a likelihood-weighted conformal calibrator with finite-sample control:
        \begin{itemize}
          \item Finite-sample bound (\Cref{thm:main}).
        \end{itemize}
        \begin{theorem}[Weighted Conformal Bound]\label{thm:main}
        For all $\delta \in (0,1)$, $\Pr(M_n \ge 1/\delta) \le \delta$.
        \end{theorem}
        \begin{figure}[t]
        \includegraphics[width=0.9\linewidth]{fig1_mechanism.pdf}
        \caption{Failure contrast and weighting mechanism restores finite-sample coverage.}
        \label{fig:1}
        \end{figure}
        As shown in Figure~\ref{fig:1}, weighting preserves coverage.
        \section{Conclusion}
        We introduce a likelihood-weighted conformal calibrator with finite-sample control.
        \section*{Impact Statement}
        This paper includes an LLM-assisted code and proof verification disclosure.
        \end{document}
        """,
        encoding="utf-8",
    )
    rc = main(
        [
            "--home",
            str(tmp_path / "h"),
            "--scratch",
            str(tmp_path / "s"),
            "harmonize",
            "--project-dir",
            str(h_proj / "paper"),
            "--venue",
            "icml",
            "--ai-assisted",
        ]
    )
    assert rc == 0
    assert (h_proj / ".foundry" / "reports" / "harmonized_review.json").is_file()
    assert (h_proj / ".foundry" / "reports" / "workbench.html").is_file()
    assert (h_proj / ".foundry" / "reports" / "harmonized_checkpoint.md").is_file()
    assert not (h_proj / "paper" / ".foundry").exists()
    assert not any((h_proj / "paper").rglob("*.html"))
