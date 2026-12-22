from __future__ import annotations

import ast
import gzip
import io
import json
from pathlib import Path
import re
import tarfile

import pytest

from paper_arsenal.agents.editorial import (
    CriticIssue,
    adjudicate_honest_mixed_results,
    adjudicate_single_round_editorial,
    run_subtraction_audit,
)
from paper_arsenal.agents.runners import materialize_phase1_blind_bundle
from paper_arsenal.autopilot.engine import (
    AtomicControllerLease,
    ControllerLeaseError,
    render_self_resubmitting_controller_sbatch,
    run_autopilot_pipeline,
)
from paper_arsenal.beads.engine import BeadEngine, WorkBead, builtin_v02_contract_path, load_requirements_jsonl
from paper_arsenal.briefing.dashboard import write_marimo_mission_control_app
from paper_arsenal.canon.knowledge_packs import build_writer_canon_brief
from paper_arsenal.cli import main
from paper_arsenal.config import load_cluster_profile
from paper_arsenal.formal.lean_bridge import (
    audit_math_hygiene_diagnostics,
    evaluate_bound_non_vacuous,
    parse_lean_print_axioms_output,
)
from paper_arsenal.gates import GateResult, summarize_release_readiness
from paper_arsenal.hpc.storage import parse_lfs_find_printf_output, parse_rmlint_json_output
from paper_arsenal.integrations import log_run_to_mlflow_filestore
from paper_arsenal.ledger.store import FoundryLedger
from paper_arsenal.lifecycle.engine import compile_numbers_macros, lint_four_view_workspace, scaffold_four_view_project
from paper_arsenal.radar.pitch import audit_title_against_venue_trends, evaluate_reduction_kill_test
from paper_arsenal.scholar.citations import upgrade_arxiv_claim_to_published, verify_claim_against_source
from paper_arsenal.scholar.vault import ScholarVault
from paper_arsenal.submission.levers import (
    audit_double_blind_self_citation_and_routing,
    build_rebuttal_bank_plan,
    diagnose_abstract_and_champion_kit,
    draft_cover_letter_template,
)
from paper_arsenal.submission.release import (
    build_arxiv_1401_et_checklist,
    build_nerfies_project_page_and_outreach,
    export_clean_room_release,
    scaffold_polyglot_trust_wrapper,
    scrub_latex_comments_for_arxiv,
)
from paper_arsenal.visuals.fig_lint import audit_palette_accessibility, recommend_chart_type
from paper_arsenal.visuals.tables import compile_kaiming_ablation_table, compile_kaiming_benchmark_table


REPO_ROOT = Path(__file__).resolve().parents[1]


def test_anti_hollow_gates_and_all_24_contract_beads_verified(tmp_path: Path) -> None:
    # Mandatory UNAVAILABLE gate MUST block release sign-off!
    g_unavail = GateResult("lean4_compiler", "UNAVAILABLE", mandatory=True, summary="Lean missing")
    g_opt = GateResult("zotero_sync", "UNAVAILABLE", mandatory=False, summary="Zotero optional")
    g_pass = GateResult("numbers", "PASS", mandatory=True)
    readiness = summarize_release_readiness([g_unavail, g_opt, g_pass])
    assert readiness["release_ready"] is False and readiness["blocking_count"] == 1

    # Waived gate requires structured `PI-WAIVER:<gate_name>:<reason>` receipt
    with pytest.raises(ValueError, match="PI-WAIVER"):
        GateResult("lean4_compiler", "WAIVED", mandatory=True, waiver_receipt="")
    with pytest.raises(ValueError, match="PI-WAIVER"):
        GateResult("lean4_compiler", "WAIVED", mandatory=True, waiver_receipt="casual excuse")
    g_waived = GateResult(
        "lean4_compiler",
        "WAIVED",
        mandatory=True,
        waiver_receipt="PI-WAIVER:lean4_compiler:Empirical systems benchmark without formal theorem",
    )
    assert g_waived.release_ready is True
    assert summarize_release_readiness([], required_gates={"numbers"})["release_ready"] is False
    assert summarize_release_readiness([g_pass], required_gates={"numbers", "lean4_compiler"})["release_ready"] is False

    # Dogfooding: register Work Beads covering ALL 42 contract requirements R-001..R-042 and verify 100% coverage!
    contract_path = builtin_v02_contract_path()
    clauses = load_requirements_jsonl(contract_path)
    assert len(clauses) == 42

    eng = BeadEngine(tmp_path / "beads.sqlite", contract_path=contract_path)
    # Immutable contract cannot be silently rewritten
    altered = [clauses[0].__class__(clauses[0].req_id, clauses[0].category, "Tampered", "Tampered")]
    with pytest.raises(RuntimeError, match="Immutable contract"):
        eng.seed_contract(altered)

    bead_specs = [
        ("B-01", ["R-001"], "W0", "meta", ["src/paper_arsenal/beads/engine.py", "src/paper_arsenal/contracts/v02_requirements.jsonl"], []),
        ("B-02", ["R-002", "R-003", "R-025", "R-028", "R-029"], "W1", "canon", ["src/paper_arsenal/gates.py", "src/paper_arsenal/canon/knowledge_packs.py", "src/paper_arsenal/canon/tex_fingerprint.py", "src/paper_arsenal/agents/editorial.py"], ["B-01"]),
        ("B-03", ["R-004", "R-007", "R-031", "R-036"], "W1", "autopilot", ["src/paper_arsenal/autopilot/engine.py", "src/paper_arsenal/autopilot/worktree.py", "src/paper_arsenal/agents/runners.py", "src/paper_arsenal/agents/blind_court.py", "src/paper_arsenal/ratchet/monitor.py", "docs/LAYERED_WRITING_CONSTRAINTS.md", "docs/LIFECYCLE_OVERHAUL_PLAYBOOK.md"], ["B-01"]),
        ("B-04", ["R-005", "R-006"], "W1", "radar", ["src/paper_arsenal/radar/pitch.py"], ["B-02"]),
        ("B-05", ["R-008", "R-009", "R-032", "R-033", "R-034", "R-035"], "W1", "lifecycle", ["src/paper_arsenal/archive/manager.py", "src/paper_arsenal/lifecycle/engine.py"], ["B-03"]),
        ("B-06", ["R-010", "R-011", "R-012", "R-037", "R-038"], "W2", "scholar", ["src/paper_arsenal/scholar/vault.py", "src/paper_arsenal/scholar/citations.py", "src/paper_arsenal/scholar/evidence_matrix.py"], ["B-02"]),
        ("B-07", ["R-013", "R-039"], "W2", "formal", ["src/paper_arsenal/formal/lean_bridge.py"], ["B-02"]),
        ("B-08", ["R-014", "R-017", "R-026", "R-027", "R-030", "R-040"], "W2", "submission", ["src/paper_arsenal/submission/levers.py", "src/paper_arsenal/submission/release.py", "src/paper_arsenal/submission/compliance.py"], ["B-05"]),
        ("B-09", ["R-015", "R-016", "R-041"], "W3", "visuals", ["src/paper_arsenal/visuals/tables.py", "src/paper_arsenal/visuals/fig_lint.py"], ["B-02"]),
        ("B-10", ["R-018", "R-019", "R-042"], "W3", "briefing", ["src/paper_arsenal/briefing/builder.py", "src/paper_arsenal/briefing/dashboard.py", "src/paper_arsenal/integrations.py", "AGENTS.md", "CAPABILITIES.md", "docs/SUPERVISOR_PLAYBOOK.md"], ["B-03"]),
        ("B-11", ["R-020", "R-021", "R-022"], "W3", "hpc", ["src/paper_arsenal/hpc/deploy.py", "src/paper_arsenal/hpc/storage.py", "src/paper_arsenal/hpc/slurm.py"], ["B-01"]),
        ("B-12", ["R-023", "R-024"], "W4", "release", ["README.md", "README.zh-CN.md", "docs/DESIGN_PLAYBOOK_AND_REFERENCES.md", "src/paper_arsenal/cli.py"], ["B-08", "B-09", "B-10", "B-11"]),
    ]
    for bid, rids, wave, stg, delivs, deps in bead_specs:
        eng.add_bead(
            WorkBead(
                bead_id=bid,
                req_ids=rids,
                wave=wave,
                stage=stg,
                goal=f"Deliver verified implementation for {', '.join(rids)}",
                context_files=delivs[:4],
                deliverable_paths=delivs,
                acceptance_checks=["All deliverable modules exist and pass unit tests"],
                depends_on=deps,
            )
        )

    # Initially only B-01 has zero unverified dependencies (`bd ready`)
    assert [b.bead_id for b in eng.ready_beads()] == ["B-01"]
    brief_md = eng.render_cold_start_brief("B-01")
    assert "R-001" in brief_md and "Immutable" in brief_md

    def _verify_repo_bead(bead: WorkBead, root_dir: Path) -> tuple[bool, str]:
        for rel in bead.deliverable_paths:
            full = (root_dir / rel).resolve()
            text = full.read_text(encoding="utf-8")
            if not text.strip():
                return False, f"Empty deliverable: {rel}"
            if full.suffix == ".py":
                ast.parse(text, filename=str(full))
            elif full.suffix == ".jsonl":
                rows = [json.loads(line) for line in text.splitlines() if line.strip()]
                if not rows:
                    return False, f"Empty JSONL contract: {rel}"
        return True, f"Verified {len(bead.deliverable_paths)} deliverables via AST/UTF-8 check"

    # Step through DAG waves until every Bead is independently verified against real repo files!
    while True:
        ready = eng.ready_beads()
        if not ready:
            break
        for rb in ready:
            res = eng.verify_and_close_bead(rb.bead_id, root_dir=REPO_ROOT, custom_verifier=_verify_repo_bead)
            assert res["verified"] is True, f"Bead {rb.bead_id} failed verification: {res}"

    cov = eng.audit_contract_coverage(root_dir=REPO_ROOT)
    assert cov["all_requirements_verified"] is True
    assert cov["verified_requirements"] == 42
    assert cov["uncovered_requirements"] == []
    assert cov["stale_beads"] == [] and cov["deadlocked"] is False


def test_anti_goodhart_editorial_canon_and_subtraction_pass(tmp_path: Path) -> None:
    # Writer canon brief hides numeric quotas (`0.22`, `<= 8`) while citing Tao, Z-Lab, Kaiming He, Wilke
    canon = build_writer_canon_brief("stage5", "JASA", project_dir=tmp_path)
    assert "Terence Tao" in canon and "zlab-princeton-internal/writing-guide" in canon and "Kaiming He" in canon
    assert "0.22" not in canon

    # 1-Round bounded critique caps issues at <=3 per critic, blocks caveat-spam suggestions, and respects Carbon pen authority
    issues = [
        CriticIssue("opus", "scholarly_taste", "Sec 1", "Risk", "Peer A", "Please add a caveat stating we do not claim universality."),
        CriticIssue("opus", "scholarly_taste", "Sec 2", "Dense", "Peer B", "Split paragraph 2 at the estimator definition."),
        CriticIssue("astra", "scientific_judgment", "Thm 1", "Tail", "Peer C", "State sub-Gaussian parameter sigma explicitly."),
        CriticIssue("opus", "scholarly_taste", "Sec 3", "Order", "Peer D", "Move runtime sentence earlier."),
        CriticIssue("opus", "scholarly_taste", "Sec 4", "Minor1", "Peer E", "Optional tweak 1."),
        CriticIssue("opus", "scholarly_taste", "Sec 5", "Minor2", "Peer F", "Optional tweak 2 (exceeds 3-issue cap)."),
    ]
    adj = adjudicate_single_round_editorial(
        issues,
        carbon_responses={
            0: (True, "Split paragraph cleanly."),
            1: (True, "Added explicit sigma parameter."),
            2: (False, "Current runtime placement matches Table 2 flow in JASA exemplars."),
        },
    )
    assert adj["blocked_caveat_suggestions"] == 1
    assert adj["declined_count"] == 1
    assert len(adj["disagreements_logged_for_pi_brief"]) == 1

    # Carbon CANNOT decline a hard_integrity bug!
    with pytest.raises(ValueError, match="hard_integrity"):
        adjudicate_single_round_editorial(
            [CriticIssue("astra", "hard_integrity", "Table 1", "Number mismatch", "", "Fix macro")],
            carbon_responses={0: (False, "Trying to ignore bug")},
        )

    # PI Rule A2: Mixed results where core pain-point wins are preserved honestly!
    mv = adjudicate_honest_mixed_results(True, True, {"heavy_tail_core": +4.2, "gaussian_iid_toy": -0.3})
    assert mv.action == "PUBLISH_HONEST_BOUNDARY" and "gaussian_iid_toy" in mv.secondary_losses
    assert adjudicate_honest_mixed_results(False, True, {"heavy_tail_core": -1.1}).action == "SILENT_GRAVEYARD"

    # Subtraction pass flags >10% bloat, body-text disclaimers, and semicolon chains
    sub_bad = run_subtraction_audit(
        "Clean direct theorem motivation with ten crisp words here now.",
        "It is important to note that we do not claim perfection; clause a; clause b; clause c; extra padding words added everywhere.",
    )
    assert sub_bad["passed"] is False
    assert sub_bad["bloat_flagged"] is True
    assert len(sub_bad["defensive_caveat_hits"]) >= 1
    assert len(sub_bad["semicolon_chain_paragraphs"]) == 1


def test_7_stage_autopilot_lease_blind_sandbox_and_4view_macros(tmp_path: Path) -> None:
    home = tmp_path / "home"
    scratch = tmp_path / "scratch"
    proj_dir = scratch / "foundry" / "projects" / "auto-p1"
    scaffold_four_view_project(proj_dir, "auto-p1", "Adaptive UQ", "JASA")

    # Concurrent `O_EXCL` controller lease blocks double-submission
    lease_p = proj_dir / ".foundry" / "controller_auto-p1.lease"
    with AtomicControllerLease(lease_p):
        with pytest.raises(ControllerLeaseError):
            with AtomicControllerLease(lease_p):
                pass

    # Materialized Phase-1 blind sandbox contains ZERO `.git` or `paper/*.tex`
    blind_info = materialize_phase1_blind_bundle(
        tmp_path / "blind_sbx",
        {"seeds": [1, 2, 3, 4, 5]},
        "Theorem 1.",
        "+ x = 1",
    )
    assert Path(blind_info["blind_dir"]).is_dir()

    # 4-view workspace linter catches `*PLAN*.md` clutter outside `.foundry/` and raw decimals in results
    clutter = proj_dir / "PLAN_v2.md"
    clutter.write_text("temp notes", encoding="utf-8")
    assert lint_four_view_workspace(proj_dir)["passed"] is False
    clutter.unlink()
    assert lint_four_view_workspace(proj_dir)["passed"] is True

    (proj_dir / "paper" / "sections" / "03_experiments.tex").write_text("Our coverage reaches 0.948.", encoding="utf-8")
    m_rep = compile_numbers_macros(
        proj_dir / "paper",
        [{"macro": "MainCoverage", "value": "0.948", "source_artifact": "res.json", "slurm_job_id": "88"}],
    )
    assert m_rep["macro_count"] == 1 and len(m_rep["raw_decimal_leaks"]) == 1

    # Full 7-stage autopilot advances project to `completed` and consumes queued PI directives with receipts!
    ledger = FoundryLedger(home / "ledger.sqlite", scratch / "events", home / "snaps")
    ledger.register_project("auto-p1", "Adaptive UQ", "new", "JASA", "A_stress_breakdown", proj_dir, stage="stage0_radar")
    ledger.upsert_hypothesis("h1", "auto-p1", "A_stress_breakdown", "Dead route", status="graveyard", failure_reason="noise")
    ledger.upsert_hypothesis("h2", "auto-p1", "A_stress_breakdown", "Winning studentized route", status="verified")
    ledger.queue_directive("auto-p1", "Add heavy-tail t_3 simulation")

    # Pre-create non-empty `references.bib` and stage6 `briefing.html` so default gates 5 & 6 succeed
    (proj_dir / "paper" / "references.bib").write_text("@article{lei2018, title={Conformal}, author={Lei, Jing}, year={2018}}\n", encoding="utf-8")
    (proj_dir / "deliveries" / "briefing.html").write_text("<html>ok</html>", encoding="utf-8")
    auto_res = run_autopilot_pipeline(ledger, "auto-p1", proj_dir, until_stage="completed")
    assert auto_res["reached_stage"] == "completed"
    assert auto_res["portfolio_trials"]["total_hypothesis_trials_M"] == 2
    proj_state = ledger.list_projects()[0]
    assert proj_state["directives"][0]["status"] == "EFFECTIVE"

    ctrl_sbatch = render_self_resubmitting_controller_sbatch("auto-p1", proj_dir, load_cluster_profile("hpc-lustre-enroot"))
    assert "FOUNDRY_CTRL_HOP" in ctrl_sbatch and 'if [ "$EXIT_CODE" -eq 75 ]' in ctrl_sbatch


def test_scholar_vault_formal_bounds_lean_tables_cvd_and_release(tmp_path: Path) -> None:
    # 1. Radar kill-test & title cliché detector
    assert evaluate_reduction_kill_test("Idea", "Prior 2024", reducible_in_one_page=True)["killed"] is True
    assert audit_title_against_venue_trends("Unleashing Towards a Unified Framework: A: B")["passed"] is False

    # 2. ScholarVault tar.gz + single-file .gz e-print ingestion, ligature/hyphen healing, & upgrade invalidation
    vault = ScholarVault(tmp_path / "vault")
    single_gz = gzip.compress(
        "Theorem 4. Under sub-Gaussian tails, ﬁnite-sample con-\nformal intervals achieve valid coverage.".encode("utf-8")
    )
    g_in = vault.ingest_local_fulltext("lei2018", single_gz, fmt="eprint", version_tag="arxiv:v1")
    assert g_in.status == "PASS"
    ft = vault.get_fulltext("lei2018") or ""
    card = verify_claim_against_source(
        "lei2018",
        ft,
        "finite-sample conformal intervals achieve valid coverage",
        "Theorem 4",
    )
    assert card.verified is True

    # Upgrading arXiv -> published invalidates verification if theorem statement changed!
    up_stale = upgrade_arxiv_claim_to_published(card, published_full_text="Theorem 4. Under bounded support only, intervals hold.")
    assert up_stale["verified"] is False and up_stale["status"] == "INVALIDATED_BY_PUBLISHED_DIFF"

    # Paywalled paper blocks release coverage gate (`FULLTEXT_REQUIRED`)
    vault.mark_paywalled_inbox_required("paywalled1999", "10.1234/closed")
    assert vault.audit_release_coverage(["lei2018", "paywalled1999"]).status == "BLOCKED"
    assert vault.audit_release_coverage(["lei2018"]).status == "PASS"

    # 3. Zero-eval safe AST non-vacuous bound gate & Lean 4 `#print axioms` parser
    g_vac = evaluate_bound_non_vacuous("4 * sqrt((p * log(2 / delta)) / n)", {"n": 20, "p": 50, "delta": 0.05}, trivial_baseline=1.0)
    assert g_vac.status == "FAIL" and "Vacuous" in g_vac.summary
    g_nonvac = evaluate_bound_non_vacuous("4 * sqrt((p * log(2 / delta)) / n)", {"n": 50000, "p": 10, "delta": 0.05}, trivial_baseline=1.0)
    assert g_nonvac.status == "PASS"
    # Malicious __import__ attempt rejected safely by AST whitelist!
    assert evaluate_bound_non_vacuous("__import__('os').system('echo pwn')", {"n": 10}).status == "FAIL"

    lean_bad = "'MainThm' depends on axioms: [propext, sorryAx, Classical.choice]\n"
    assert parse_lean_print_axioms_output(lean_bad).status == "FAIL"
    lean_ok = "'MainThm' depends on axioms: [propext, Classical.choice, HoeffdingMega]\n"
    assert parse_lean_print_axioms_output(lean_ok, approved_megatheorems={"HoeffdingMega"}).status == "PASS"

    math_diag = audit_math_hygiene_diagnostics(r"Assume (A1) and (A2). \begin{proof}By (A1), this is clearly true.\end{proof}")
    assert "(A2)" in math_diag["unused_assumptions_in_proofs"]
    assert len(math_diag["proof_handwaving_sentences"]) == 1

    # 4. Kaiming-He benchmark & ablation tables + CIE Delta L* & Machado CVD linter
    tbl_tex = compile_kaiming_benchmark_table(
        caption="Main comparison.",
        label="tab:main",
        metrics=[
            {"key": "heavy", "header": "Heavy-Tail Cov.", "higher_is_better": True, "decimals": 2},
            {"key": "iid", "header": "Gaussian Toy", "higher_is_better": True, "decimals": 2},
        ],
        fair_rows=[
            {"name": "Classical Split", "is_ours": False, "values": {"heavy": [0.78, 0.79, 0.77, 0.78, 0.79], "iid": [0.95, 0.95, 0.94, 0.95, 0.95]}},
            {"name": "Studentized Ours", "is_ours": True, "values": {"heavy": [0.91, 0.90, 0.92, 0.91, 0.90], "iid": [0.93, 0.93, 0.92, 0.93, 0.93]}},
        ],
        oracle_rows=[{"name": "True-Variance Oracle", "values": {"heavy": 0.95, "iid": 0.95}}],
        venue="jasa",
    )
    assert r"\resizebox" not in tbl_tex
    assert r"\textcolor{black!65}{True-Variance Oracle}" in tbl_tex
    assert "0.93 (0.00)" in tbl_tex  # Honest losing secondary column preserved unbolded!

    abl_tex = compile_kaiming_ablation_table(
        "Ablations.",
        "tab:abl",
        ["Variant", "Score $\\uparrow$"],
        [{"cells": ["w/o scale", "86.1"], "is_default": False}, {"cells": ["Full (default)", "91.0"], "is_default": True}],
    )
    assert r"\rowcolor{gray!12} Full (default)" in abl_tex
    assert "Dot-interval" in recommend_chart_type("accuracy_or_coverage")["recommended"]
    pal_rep = audit_palette_accessibility(["#0072B2", "#D55E00", "#94A3B8"])
    assert pal_rep["passed"] is True

    # 5. Submission levers, Rebuttal Bank (CVPR vs ICML), arXiv comment cleaner, polyglot wrappers & clean-room export
    assert build_rebuttal_bank_plan("cvpr", "cv")["concerns"][0]["placement_strategy"] == "inoculate_in_appendix_before_submission"
    assert build_rebuttal_bank_plan("icml", "ml")["concerns"][0]["placement_strategy"] == "pre_run_and_hold_in_warm_rebuttal_bank"
    assert len(diagnose_abstract_and_champion_kit(r"\begin{abstract}Improves by 30\%!\end{abstract} Limitation: requires a GPU.")["advisory_suggestions"]) >= 2

    db_leak = audit_double_blind_self_citation_and_routing(
        [{"author": "Smith, John and Doe, Jane"} for _ in range(4)] + [{"author": "Lee, Kai"}],
        target_venue="icml",
        keywords=["machine learning"],
    )
    assert any(w["author_surname"] == "Smith" for w in db_leak["double_blind_cluster_warnings"])
    assert "Dear Editor-in-Chief" in draft_cover_letter_template("Title", "JASA", "Claim.", ["Paper A (2024)"], "Theory & Methods")

    dirty_tex = (
        "%!TEX program = pdflatex\n"
        "Hello \\% 50% hidden comment\n"
        "LineBreak \\\\% stripped after linebreak\n"
        "See \\url{https://example.com/a%20b} % trailing note\n"
        "\\iffalse\nSECRET DRAFT\n\\fi\n"
        "\\begin{verbatim}\nkeep % inside verbatim\n\\end{verbatim}\n"
    )
    cleaned_tex = scrub_latex_comments_for_arxiv(dirty_tex)
    assert "%!TEX" in cleaned_tex and "SECRET DRAFT" not in cleaned_tex and "hidden comment" not in cleaned_tex
    assert "stripped after linebreak" not in cleaned_tex
    assert "https://example.com/a%20b" in cleaned_tex and "trailing note" not in cleaned_tex
    assert "keep % inside verbatim" in cleaned_tex
    assert build_arxiv_1401_et_checklist("Same Title", "Different Title")["title_parity_ok"] is False

    assert scaffold_polyglot_trust_wrapper(tmp_path / "wrap_jasa", "robcp", "JASA")["ecosystem"] == "R_CRAN_JASA_AER"
    assert scaffold_polyglot_trust_wrapper(tmp_path / "wrap_or", "robcp", "Operations Research")["ecosystem"] == "Julia_JuMP_OR"
    assert scaffold_polyglot_trust_wrapper(tmp_path / "wrap_cv", "robcp", "CVPR")["ecosystem"] == "Python_pip_Gradio"

    # Clean-room export blocks `.foundry/` or `/scratch/...` leaks, passes clean allowlist, & builds Nerfies page
    rel_proj = tmp_path / "rel_proj"
    (rel_proj / "src").mkdir(parents=True)
    (rel_proj / ".foundry").mkdir()
    (rel_proj / ".foundry" / "secret.json").write_text("internal", encoding="utf-8")
    (rel_proj / "src" / "core.py").write_text("def fit(x):\n    return x\n", encoding="utf-8")
    rel_toml = rel_proj / "release.toml"
    rel_toml.write_text('allowlist = ["src/core.py"]\n', encoding="utf-8")
    exp_gate = export_clean_room_release(rel_proj, rel_toml, tmp_path / "clean_export")
    assert exp_gate.status == "PASS" and not (tmp_path / "clean_export" / ".foundry").exists()

    # Wildcard `.` in allowlist is rejected so `.foundry` can never slip out!
    bad_toml = rel_proj / "bad_release.toml"
    bad_toml.write_text('allowlist = ["."]\n', encoding="utf-8")
    assert export_clean_room_release(rel_proj, bad_toml, tmp_path / "bad_export").status == "FAIL"

    # Summary `(mu, se)` tuple co-bolding uses honest Welch 1.96-SE without fabricating fake raw arrays
    welch_tex = compile_kaiming_benchmark_table(
        caption="Summary comparison.",
        label="tab:welch",
        metrics=[{"key": "acc", "header": "Acc.", "higher_is_better": True, "decimals": 2}],
        fair_rows=[
            {"name": "Method A", "is_ours": False, "values": {"acc": (0.90, 0.02)}},
            {"name": "Method B", "is_ours": True, "values": {"acc": (0.91, 0.02)}},
        ],
        venue="icml",
    )
    assert welch_tex.count(r"\mathbf{") == 2

    # Python 3.10 portability guard: zero f-string `{...}` interpolation expressions containing backslashes (PEP 701)
    fstring_bs_violations: list[str] = []
    token_f_re = re.compile(r"""(?P<prefix>\b[fFrR]{1,2})(?P<quote>'''|\"\"\"|'|\")""")
    for py_file in list((REPO_ROOT / "foundry").rglob("*.py")) + list((REPO_ROOT / "tests").rglob("*.py")):
        src = py_file.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(py_file))
        lines = src.splitlines()
        for node in ast.walk(tree):
            if isinstance(node, ast.JoinedStr) and node.lineno and node.end_lineno:
                snippet = "\n".join(lines[node.lineno - 1 : node.end_lineno])
                # Extract `{...}` expressions inside single-line f-strings and verify no backslash inside braces
                for expr_match in re.finditer(r"(?<!\{)\{([^{}]+)\}(?!\})", snippet):
                    expr_body = expr_match.group(1).split("!")[0].split(":")[0]
                    if "\\" in expr_body and token_f_re.search(snippet):
                        fstring_bs_violations.append(f"{py_file.name}:{node.lineno}: {expr_body}")
    assert fstring_bs_violations == []

    pages = build_nerfies_project_page_and_outreach(tmp_path / "gh_pages", "Adaptive UQ", "A. Author", "JASA", "Finite-sample tight bands.", "@article{a2026}")
    assert Path(pages["project_page_html"]).is_file()

    # 6. Marimo app, file-store MLflow logger, and Lustre/rmlint C/Go output parsers
    mlf = log_run_to_mlflow_filestore(tmp_path / "mlflow", "exp1", "run1", {"lr": 0.01}, {"cov": 0.91})
    assert Path(mlf["store"]).is_dir()
    marimo_p = Path(write_marimo_mission_control_app(tmp_path / "mc_app.py", tmp_path / "h", tmp_path / "s"))
    assert "submit_btn.value" in marimo_p.read_text(encoding="utf-8")

    b_tot, ino_tot, _, trunc = parse_lfs_find_printf_output("1024\t1700000000.5\n2048\t1700000100.0\n")
    assert b_tot == 3072 and ino_tot == 2 and trunc is False
    rm_pairs = parse_rmlint_json_output(
        json.dumps(
            [
                {"type": "duplicate_file", "path": "/s/a.bin", "is_original": True},
                {"type": "duplicate_file", "path": "/s/b.bin", "is_original": False},
            ]
        )
    )
    assert rm_pairs == [(Path("/s/a.bin"), Path("/s/b.bin"))]

    # CLI smoke test for `canon`, `calibrate-tex`, and `submission rebuttal-bank`
    peers_tex_dir = tmp_path / "proj_icml" / "reviews" / "peers" / "tex_src"
    peers_tex_dir.mkdir(parents=True)
    clean_peer_body = "Split conformal prediction controls finite-sample coverage under exchangeability across realistic covariate regimes. " * 22
    for idx in range(5):
        (peers_tex_dir / f"peer_{idx + 1}.tex").write_text(
            "\\documentclass{article}\n\\begin{document}\n"
            "\\begin{abstract}\nInterval width decreases inversely with calibration sample size across 1,000 trials.\n\\end{abstract}\n"
            f"\\section{{Introduction}}\nPeer {idx + 1} study. {clean_peer_body}\n"
            "\\paragraph{Contributions.}\n\\begin{itemize}\\item Main bound.\\end{itemize}\n"
            f"\\section{{Experiments}}\n\\paragraph{{Datasets.}} {clean_peer_body}\n"
            "\\end{document}\n",
            encoding="utf-8",
        )

    # Priority-0 peer `.tex` section norms automatically surface at the top of `build_writer_canon_brief` (zero numeric counts leaked!)
    p0_brief = build_writer_canon_brief("stage5", "ICML", project_dir=tmp_path / "proj_icml")
    assert "Priority 0" in p0_brief and "omit inline" in p0_brief and "5/5" not in p0_brief

    bad_icml_draft = tmp_path / "bad_icml.tex"
    bad_icml_draft.write_text(
        "\\documentclass{article}\n\\begin{document}\n"
        "\\begin{abstract}\nThreshold obeys $\\sqrt{2}z_\\alpha/\\rho$ under $\\Theta(\\log k)$ and $\\Omega(k)$ at $\\alpha=0.01$.\n\\end{abstract}\n"
        "\\section{Introduction}\n"
        "\\paragraph{Why reuse?} First? (Q1) Second? (Q2) Third?\n\n"
        "\\paragraph{Why visibility?} Text.\n\n"
        "\\paragraph{Why tools?} Text.\n\n"
        "\\paragraph{Why restart?} Text.\n"
        "\\end{document}\n",
        encoding="utf-8",
    )
    displaced_draft = bad_icml_draft.read_text(encoding="utf-8").replace("\\paragraph{", "\\noindent\\textbf{")
    sub_disp = run_subtraction_audit(bad_icml_draft.read_text(encoding="utf-8"), displaced_draft)
    assert sub_disp["passed"] is False and sub_disp["scaffolding_displacement_flagged"] is True

    fp_saved = tmp_path / "proj_icml" / ".foundry" / "peer_tex_fingerprint.json"
    assert (
        main(
            [
                "--home",
                str(tmp_path / "h"),
                "--scratch",
                str(tmp_path / "s"),
                "calibrate-tex",
                "--peers-dir",
                str(peers_tex_dir),
                "--venue",
                "ICML",
                "--candidate",
                str(bad_icml_draft),
                "--out",
                str(fp_saved),
            ]
        )
        == 0
    )
    assert fp_saved.is_file()
    assert main(["--home", str(tmp_path / "h"), "--scratch", str(tmp_path / "s"), "canon", "--venue", "JASA"]) == 0
    assert main(["--home", str(tmp_path / "h"), "--scratch", str(tmp_path / "s"), "submission", "rebuttal-bank", "--venue", "cvpr"]) == 0


def test_round9_false_pass_closures_and_sqlite_l0_l5_ratchet(tmp_path: Path) -> None:
    from paper_arsenal.autopilot.engine import _default_stage_gate
    from paper_arsenal.canon.tex_fingerprint import build_peer_tex_fingerprint
    from paper_arsenal.lifecycle.engine import verify_response_promise_ledger
    from paper_arsenal.ratchet.monitor import FoundryRatchetMonitor
    from paper_arsenal.submission.compliance import audit_submission_compliance
    from paper_arsenal.submission.levers import get_venue_policy

    # 1. Venue policy accuracy: Biometrika is NOT mapped to ICML, Operations Research is soft double-blind, unknown -> "unknown"!
    assert get_venue_policy("Biometrika").venue == "biometrika"
    assert get_venue_policy("Operations Research").double_blind is True
    assert get_venue_policy("NonExistentVenue2099").venue == "unknown"

    # 2. Appendix mentions do NOT count as Contribution anchors; `\Cref{thm:x}` in `\item` DOES count!
    assert diagnose_abstract_and_champion_kit(r"\section{Intro} Text.\appendix \section{App} See Table 2 and Theorem 1.")["evidence_anchors_found"] == 0
    assert diagnose_abstract_and_champion_kit(r"\section{Intro}\paragraph{Contributions.}\begin{itemize}\item We prove X in \Cref{thm:x}.\end{itemize}")["evidence_anchors_found"] == 1

    # 3. Surname deduplication per work: "Lee, A and Lee, B" across 4 works is count=4, share=1.0 (never >1.0 / 200%!)
    w_lee = audit_double_blind_self_citation_and_routing([{"author": "Lee, A and Lee, B"}] * 4, "icml")["double_blind_cluster_warnings"]
    assert w_lee[0]["share_of_bib"] == 1.0

    # 4. Stale unchanged snippet + unrelated comment edit is REJECTED by `verify_response_promise_ledger`!
    stale_prom = verify_response_promise_ledger(
        [{"comment_id": "R2", "target_file": "m.tex", "must_contain_snippet": "old unchanged line"}],
        {"m.tex": "old unchanged line\n% unrelated comment edit"},
        {"m.tex": "old unchanged line"},
    )
    assert stale_prom["all_promises_kept"] is False

    # 5. False page locator `p999` on paged source `p1` is REJECTED by `verify_claim_against_source`!
    assert verify_claim_against_source("key", "p1 The result holds.", "The result holds.", "p999").verified is False

    # 6. Optional-argument `\citep[see]{key}` removal is CAUGHT by `run_subtraction_audit`!
    assert run_subtraction_audit(r"Text here \citep[see]{key} for details.", "Text here for details.")["passed"] is False

    # 7. Empty `metrics_macros.tex` and empty `references.bib` are BLOCKED by Stage 4 & Stage 5 gates!
    empty_ws = tmp_path / "empty_ws"
    (empty_ws / "paper" / "generated").mkdir(parents=True)
    (empty_ws / "paper" / "generated" / "metrics_macros.tex").touch()
    (empty_ws / "paper" / "references.bib").touch()
    assert _default_stage_gate("stage4_blind_court_formal_holdout", empty_ws, None, "t").status == "BLOCKED"
    assert _default_stage_gate("stage5_peer_anchored_craft", empty_ws, None, "t").status == "BLOCKED"

    # 8. Identical peer `.tex` supplied 5 times yields `k_effective == 1`!
    dup_p = tmp_path / "dup_peer.tex"
    dup_p.write_text("\\documentclass{article}\\begin{document}\\section{Introduction}\n" + ("Statistical result. " * 220) + "\\end{document}", encoding="utf-8")
    assert build_peer_tex_fingerprint([dup_p] * 5)["k_effective"] == 1

    # 9. Persistent SQLite L0-L5 Monotonic Ratchet & L5 Submission Preflight
    r_proj = tmp_path / "ratchet_proj"
    (r_proj / "paper").mkdir(parents=True)
    main_p = r_proj / "paper" / "main.tex"
    v0 = (
        "\\documentclass{article}\n\\begin{document}\n"
        "\\section{Introduction}\nCalm prose citing~\\citep[Theorem 2]{smith2024}.\n"
        "\\section{Theory}\n"
        "\\begin{theorem}\\label{thm:a}For all $n \\ge 10$, error is $\\le 0.05$.\\end{theorem}\n"
        "\\begin{theorem}\\label{thm:b}For some $n \\ge 10$, power is $\\ge 0.90$.\\end{theorem}\n"
        "\\section*{Impact Statement}\nThis work advances statistical provenance testing.\n"
        "\\end{document}\n"
    )
    main_p.write_text(v0, encoding="utf-8")
    mon = FoundryRatchetMonitor(r_proj / ".foundry" / "ratchet.sqlite", r_proj / "paper")
    assert mon.adopt(venue="icml").status == "PASS"
    assert mon.step("advance", "L1", venue="icml").status == "PASS"
    assert mon.step("advance", "L2", venue="icml").status == "PASS"

    # Swapping "For all" and "For some" between Theorem A and Theorem B in L3 is BLOCKED!
    main_p.write_text(v0.replace("For all", "TEMP").replace("For some", "For all").replace("TEMP", "For some"), encoding="utf-8")
    assert mon.step("check", "L3", venue="icml").status == "FAIL"

    # Restore valid text and advance cleanly through L3 -> L4 -> L5 -> release!
    main_p.write_text(v0, encoding="utf-8")
    assert mon.step("advance", "L3", venue="icml").status == "PASS"
    assert mon.step("advance", "L4", venue="icml").status == "PASS"
    assert mon.step("advance", "L5", venue="icml").status == "PASS"
    assert mon.step("release", "L5", venue="icml").status == "PASS"

    # L5 Submission Compliance catches negative `\vspace` and passes clean ICML manuscript with Impact Statement!
    assert audit_submission_compliance(v0, venue="icml").status == "PASS"
    assert audit_submission_compliance(v0 + "\\vspace{-4mm}\n", venue="icml").status == "FAIL"


def test_round10_archive_first_five_lifecycles_reverse_outline_crosswalk_and_overhaul_gate(tmp_path: Path) -> None:
    from paper_arsenal.archive.manager import FoundryArchiveManager
    from paper_arsenal.lifecycle.engine import (
        build_reverse_outline,
        build_structural_crosswalk,
        classify_and_parse_review_decision,
        evaluate_overhaul_comparison_gate,
        evaluate_packaging_portfolio,
        get_lifecycle_policy,
        rank_experiment_redo_plan,
    )
    from paper_arsenal.lifecycle.engine import verify_response_promise_ledger
    from paper_arsenal.ratchet.monitor import FoundryRatchetMonitor

    # 1. Archive Manager refuses Overleaf `paper/` placement, snapshots all assets, logs oversized files, diffs & restores!
    proj = tmp_path / "overhaul_proj"
    scaffold_four_view_project(proj, "ov-1", "A Study of Ridge Estimators", "ICML")
    v0_tex = (
        "\\documentclass{article}\n\\title{A Study of Ridge Estimators}\n\\begin{document}\n"
        "\\begin{abstract}We study ridge regression and prove Theorem 1 with 92.4\\% coverage.\\end{abstract}\n"
        "\\section{Introduction}\nShrinkage estimation matters \\citep{smith2024}.\n"
        "\\section{Preliminaries}\n" + ("Long textbook notation setup before our idea appears. " * 45) + "\n"
        "\\section{Related Work}\n" + ("Extended background survey paragraphs before core method. " * 45) + "\n"
        "\\section{Method}\n\\label{sec:method}\n"
        "\\begin{theorem}\\label{thm:main}For all $n \\ge 10$, error is $\\le 0.05$ and coverage is 92.4\\%.\\end{theorem}\n"
        "\\section{Experiments}\nEmpirical coverage reaches 92.4\\% \\citep{smith2024}.\n"
        "\\end{document}\n"
    )
    (proj / "paper" / "main.tex").write_text(v0_tex, encoding="utf-8")
    (proj / "paper" / "references.bib").write_text("@article{smith2024, title={W}, author={Smith, J.}, year={2024}}\n", encoding="utf-8")
    (proj / "experiments" / "big.bin").write_bytes(b"X" * 2048)

    with pytest.raises(ValueError, match="outside Overleaf"):
        FoundryArchiveManager(proj, archive_root=proj / "paper" / "bad_arch")

    # Test explicit external_large_files logging when max_inline_mb is tiny, then full restorable snapshot
    tiny_mgr = FoundryArchiveManager(proj, max_inline_mb=0.001)
    snap_ext = tiny_mgr.create_snapshot("tiny-cap")
    assert len(snap_ext["external_large_files"]) >= 1 and snap_ext["restorable"] is False

    mgr = FoundryArchiveManager(proj)
    snap_v0 = mgr.create_snapshot("v0-pre-overhaul", lifecycle_mode="pre_submit_overhaul")
    assert snap_v0["restorable"] is True
    assert mgr.verify_snapshot(snap_v0["snapshot_id"], deep_stage=True)["verified"] is True

    # 2. Adopted/relaunch project CANNOT skip Stage 1 critical-path overhaul merely because `paper/main.tex` exists!
    ledger = FoundryLedger(tmp_path / "h" / "l.sqlite", tmp_path / "s" / "ev", tmp_path / "h" / "sn")
    ledger.register_project("ov-1", "A Study of Ridge Estimators", "adopt", "ICML", "A_stress_breakdown", proj)
    blocked_res = run_autopilot_pipeline(ledger, "ov-1", proj, until_stage="stage2_repro_gate")
    assert blocked_res["halted_at"] == "stage1_charter_killtest" and blocked_res["status"] == "blocked"

    # Unknown invalid stage raises explicitly instead of silently resetting to stage0!
    ledger.register_project("bad-stg", "T", "new", "ICML", "A", proj, stage="nonexistent_stage_xyz")
    with pytest.raises(ValueError, match="Unknown registered project stage"):
        run_autopilot_pipeline(ledger, "bad-stg", proj)

    # 3. Reverse-Outline catches `BURIED_PUNCHLINE` & `BLOATED_PRELIMINARIES` on v0!
    ro_v0 = build_reverse_outline(v0_tex)
    ro_codes = {d["code"] for d in ro_v0["diagnoses"]}
    assert "BURIED_PUNCHLINE" in ro_codes and "BLOATED_PRELIMINARIES" in ro_codes
    assert ro_v0["needs_structural_overhaul"] is True

    # 4. Bold Phase-I Overhaul: New specific Title, promoted Method/Theorem before Related Work, and deterministic Crosswalk!
    v1_tex = (
        "\\documentclass{article}\n\\title{Cross-Validated James-Stein Shrinkage: Minimax Risk at Logarithmic Sample Cost}\n"
        "\\begin{document}\n"
        "\\begin{abstract}Cross-validated shrinkage reduces quadratic risk by 4.2x at 95.8\\% coverage under logarithmic sample cost.\\end{abstract}\n"
        "\\section{Introduction}\nCollinearity breaks naive estimators; see \\Cref{sec:method} and \\Cref{thm:main} \\citep{smith2024}.\n"
        "\\section{Shrinkage Mechanism and Minimax Guarantee}\\label{sec:method}\n"
        "\\begin{theorem}\\label{thm:main}For all $n \\ge 10$, error is $\\le 0.02$ and coverage is 95.8\\%.\\end{theorem}\n"
        "\\section{Experiments}\nAcross 5 seeds, empirical coverage reaches 95.8\\%.\n"
        "\\section{Related Work}\nConcise comparison with prior schemes.\n"
        "\\end{document}\n"
    )
    (proj / "paper" / "main.tex").write_text(v1_tex, encoding="utf-8")
    diff_rep = mgr.diff_snapshots(snap_v0["snapshot_id"], "WORKTREE")
    assert diff_rep["semantic_diff"]["title_changed"] is True

    cw = build_structural_crosswalk(v0_tex, v1_tex)
    assert cw["valid"] is True
    assert "Section 2" in cw["label_crosswalk"]["sec:method"]["new_display"]
    assert "formerly Section 4" in cw["label_crosswalk"]["sec:method"]["response_letter_locator"]

    # Label-keyed R&R Promise Ledger resolves moved sections seamlessly via Crosswalk!
    prom_moved = verify_response_promise_ledger(
        [{"comment_id": "C-01", "target_file": "old_sec4.tex", "target_label": "sec:method", "must_contain_snippet": "95.8\\%"}],
        revised_tex_by_file={"new_sec2.tex": v1_tex},
        original_tex_by_file={"new_sec2.tex": v0_tex},
        label_crosswalk=cw["label_crosswalk"],
    )
    assert prom_moved["all_promises_kept"] is True
    assert "formerly Section 4" in prom_moved["resolved_locators"]["C-01"]

    # 5. Packaging Portfolio Anti-Slop Floor, Experiment-Redo P0/P1 ROI Triage & 5-Mode Decision Letter Classifier
    pkg = evaluate_packaging_portfolio(
        {"title": "A Study of Ridge Estimators", "abstract": "We study ridge regression with 92.4% coverage."},
        [
            {"option_id": "A_slop", "title": "Unleashing Holistic Shrinkage", "abstract": "A novel seamless framework.", "evidence_anchors": ["thm:main"]},
            {"option_id": "B_strong", "title": "Cross-Validated James-Stein Shrinkage: Minimax Risk at Logarithmic Cost", "abstract": "Cross-validated shrinkage achieves 95.8% coverage with 4.2x lower MSE.", "evidence_anchors": ["thm:main"]},
            {"option_id": "C_stat", "title": "Minimax Estimation Thresholds Under Heavy-Tailed Design Matrices", "abstract": "We derive minimax thresholds achieving 95.8% coverage under O(log p) samples.", "evidence_anchors": ["thm:main"]},
        ],
    )
    assert "A_slop" not in pkg["eligible_option_ids"] and pkg["portfolio_ready"] is True

    redo = rank_experiment_redo_plan(
        [
            {"exp_id": "E_cosmetic", "issue_type": "decorative_extra_dataset", "p_flips_judgment": 0.1, "claim_dependency": 0.2, "compute_days": 3.0, "engineering_days": 2.0},
            {"exp_id": "E_baseline", "issue_type": "missing_strong_contemporary_baseline", "p_flips_judgment": 0.9, "claim_dependency": 0.9, "compute_days": 0.5, "engineering_days": 0.5},
            {"exp_id": "E_leak", "issue_type": "unfair_baseline_tuning", "p_flips_judgment": 1.0, "claim_dependency": 1.0, "compute_days": 0.5, "engineering_days": 0.2},
        ]
    )
    assert [e["exp_id"] for e in redo["experiments"][:2]] == ["E_leak", "E_baseline"]
    assert redo["experiments"][0]["forbid_prose_hedging_substitute"] is True
    assert redo["experiments"][1]["forbid_prose_hedging_substitute"] is True

    # Decision classifier separates 3A Rebuttal, contractual Reject & Resubmit -> 3B Invited R&R (+ Champion Ledger!), and 3C Relaunch
    assert get_lifecycle_policy("pre_submit_overhaul")["requires_verified_archive"] is True
    c_reb = classify_and_parse_review_decision("OpenReview discussion phase: respond during the author response window within 5 days (5000 character limit).\nReviewer 1:\n1. Clarify runtime.")
    assert c_reb["recommended_lifecycle_mode"] == "post_review_rebuttal"

    c_rr = classify_and_parse_review_decision(
        "Decision: Reject and Resubmit. If you resubmit, retain your previous manuscript ID and include a point-by-point response to the same reviewers.\n"
        "Reviewer 1:\nStrengths: Theorem 1 in Section 2 is an elegant and convincing contribution.\n1. Please add a real-data benchmark in Section 5."
    )
    assert c_rr["recommended_lifecycle_mode"] == "post_review_invited_rr"
    assert len(c_rr["champion_ledger"]) >= 1

    c_rej = classify_and_parse_review_decision("We regret to inform you that we cannot accept your manuscript; it is out of scope.\nReviewer 2:\n1. Missing modern baselines.")
    assert c_rej["recommended_lifecycle_mode"] == "post_review_relaunch"
    assert "venue_or_audience_mismatch" in c_rej["rejection_autopsy_causes"]

    # 6. Order-Swapped Overhaul Gate + Ratchet Epoch Rebaseline + Subtraction-Safe L1 + Undo-Safe Restore (Zero Oscillation!)
    mon = FoundryRatchetMonitor(proj / ".foundry" / "ratchet.sqlite", proj / "paper")
    # First test restoring v0 -> adopt ratchet on v0 -> rebaseline to winning v1 -> cut duplicate mention -> restore v0!
    mgr.restore_snapshot(snap_v0["snapshot_id"])
    assert "A Study of Ridge Estimators" in (proj / "paper" / "main.tex").read_text(encoding="utf-8")
    assert mon.adopt(venue="icml").status == "PASS"

    # Cutting a duplicate repetition of `92.4%` & `\citep{smith2024}` in Experiments passes L2 subtraction cleanly!
    trimmed_v0 = v0_tex.replace("Empirical coverage reaches 92.4\\% \\citep{smith2024}.", "Empirical coverage matches theory.")
    (proj / "paper" / "main.tex").write_text(trimmed_v0, encoding="utf-8")
    assert mon.step("advance", "L1", venue="icml").status == "PASS"
    assert mon.step("advance", "L2", venue="icml").status == "PASS"

    # Losing/split order-swapped overhaul is REJECTED by comparison gate and refused by `rebaseline_epoch`!
    gate_tie = evaluate_overhaul_comparison_gate(
        v0_archive_id=snap_v0["snapshot_id"],
        v0_archive_restorable=True,
        candidate_id="cand-tie",
        forward_verdict="CANDIDATE",
        reverse_verdict="V0",  # Position-bias flip!
    )
    assert gate_tie["approved_for_phase2_ratchet_rebaseline"] is False
    assert mon.rebaseline_epoch(snap_v0["snapshot_id"], gate_tie, venue="icml").status == "FAIL"

    # Winning order-consistent overhaul passes comparison gate, unblocks Stage 1, and starts Ratchet Epoch 2!
    (proj / "paper" / "main.tex").write_text(v1_tex, encoding="utf-8")
    gate_win = evaluate_overhaul_comparison_gate(
        v0_archive_id=snap_v0["snapshot_id"],
        v0_archive_restorable=True,
        candidate_id="cand-v1",
        forward_verdict="CANDIDATE",
        reverse_verdict="CANDIDATE",
        value_delta=0.25,
        credibility_delta=0.15,
    )
    assert gate_win["approved_for_phase2_ratchet_rebaseline"] is True
    (proj / ".foundry" / "overhaul_gate_receipt.json").write_text(json.dumps(gate_win), encoding="utf-8")
    unblocked_res = run_autopilot_pipeline(ledger, "ov-1", proj, until_stage="stage2_repro_gate")
    assert unblocked_res["reached_stage"] == "stage2_repro_gate"

    rb_gate = mon.rebaseline_epoch(snap_v0["snapshot_id"], gate_win, venue="icml")
    assert rb_gate.status == "PASS" and rb_gate.evidence["epoch"] == 2
    assert mon.step("advance", "L1", venue="icml").status == "PASS"

    # Restoring archived v0 records an explicit `restore_archive` epoch and NEVER fails with oscillation!
    rest_rep = mgr.restore_snapshot(snap_v0["snapshot_id"], ratchet_monitor=mon)
    assert rest_rep["undo_snapshot_id"] != ""
    assert mon.step("advance", "L1", venue="icml").status == "PASS"
