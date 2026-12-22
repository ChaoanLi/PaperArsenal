"""Tests for v2.2 multi-anchor research synthesis, cell-coordinate table provenance, and `arsenal check --demo`."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import pytest

from paper_arsenal import cli
from paper_arsenal.console.repl import FoundryConsoleSession
from paper_arsenal.ledger.store import FoundryLedger
from paper_arsenal.radar.synthesis import (
    _parse_bibtex_records,
    classify_mastery_zone,
    rank_venue_sweet_spots,
    resolve_scholar_profile,
    run_multi_anchor_synthesis,
    scaffold_seed_working_paper,
)


def _load_number_trace():
    nt_dir = Path(__file__).resolve().parents[1] / "skills" / "paper-rigor" / "scripts"
    if str(nt_dir) not in sys.path:
        sys.path.insert(0, str(nt_dir))
    import importlib
    import number_trace

    return importlib.reload(number_trace)


def test_cell_coordinate_provenance_adversarial_matrix(tmp_path: Path) -> None:
    nt = _load_number_trace()
    (tmp_path / "results").mkdir()
    (tmp_path / "paper").mkdir()
    (tmp_path / "results" / "sim.csv").write_text(
        "method,coverage\nA,0.9482\nB,0.9513\n",
        encoding="utf-8",
    )

    # 1. Swapped rows in LaTeX: A displays 95.1%, B displays 94.8%
    (tmp_path / "paper" / "main.tex").write_text(
        r"""
        \documentclass{article}
        \begin{document}
        \begin{table}[t]
        \label{tab:main}
        \begin{tabular}{lc}
        \toprule
        Method & Reported coverage \\
        \midrule
        A & 95.1\% \\
        B & 94.8\% \\
        \bottomrule
        \end{tabular}
        \end{table}
        \end{document}
        """,
        encoding="utf-8",
    )
    manifest_legacy = tmp_path / "trace_legacy.json"
    manifest_legacy.write_text(
        json.dumps(
            {
                "numbers": [
                    {
                        "id": "method_a_cov",
                        "path": "paper/main.tex",
                        "displayed": "94.8\\%",
                        "source": "results/sim.csv",
                        "select": {"method": "A"},
                        "column": "coverage",
                        "transform": "percent",
                        "decimals": 1,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    v_leg, _ = nt.verify_trace_manifest(manifest_legacy, tmp_path)
    assert v_leg[0].status == "CONTRADICTED"

    manifest_bound = tmp_path / "trace_bound.json"
    manifest_bound.write_text(
        json.dumps(
            {
                "numbers": [
                    {
                        "id": "method_a_bound",
                        "path": "paper/main.tex",
                        "table_label": "tab:main",
                        "row": "A",
                        "table_col": "Reported coverage",
                        "displayed": "94.8\\%",
                        "source": "results/sim.csv",
                        "select": {"method": "A"},
                        "column": "coverage",
                        "transform": "percent",
                        "decimals": 1,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    v_bnd, _ = nt.verify_trace_manifest(manifest_bound, tmp_path)
    assert v_bnd[0].status == "CONTRADICTED"

    # 2. Identifier boundary collision: row `A_baseline` must NOT match selector `A`
    (tmp_path / "paper" / "main.tex").write_text(
        r"""
        \documentclass{article}
        \begin{document}
        \begin{table}[t]\label{tab:main}
        \begin{tabular}{lc}
        Method & Reported coverage \\
        A_baseline & 94.8\% \\
        \end{tabular}
        \end{table}
        \end{document}
        """,
        encoding="utf-8",
    )
    assert nt.verify_trace_manifest(manifest_legacy, tmp_path)[0][0].status == "UNBOUND"
    assert nt.verify_trace_manifest(manifest_bound, tmp_path)[0][0].status == "UNBOUND"

    # 3. Number inside \multicolumn or repeated across rows without cell binding -> UNBOUND / AMBIGUOUS
    (tmp_path / "paper" / "main.tex").write_text(
        r"""
        \documentclass{article}
        \begin{document}
        \begin{table}[t]\label{tab:main}
        \begin{tabular}{lc}
        Method & Reported coverage \\
        \multicolumn{2}{c}{94.8\%} \\
        \end{tabular}
        \end{table}
        \end{document}
        """,
        encoding="utf-8",
    )
    assert nt.verify_trace_manifest(manifest_legacy, tmp_path)[0][0].status == "UNBOUND"

    (tmp_path / "paper" / "main.tex").write_text(
        r"""
        \documentclass{article}
        \begin{document}
        We saw 94.8\% in prose and 94.8\% again later.
        \end{document}
        """,
        encoding="utf-8",
    )
    assert nt.verify_trace_manifest(manifest_legacy, tmp_path)[0][0].status == "AMBIGUOUS"

    # 4. Nonexistent table_label -> UNBOUND
    bad_lbl = tmp_path / "trace_bad_lbl.json"
    bad_lbl.write_text(
        json.dumps(
            {
                "numbers": [
                    {
                        "id": "missing_tbl",
                        "path": "paper/main.tex",
                        "table_label": "tab:does_not_exist",
                        "displayed": "94.8\\%",
                        "source": "results/sim.csv",
                        "select": {"method": "A"},
                        "column": "coverage",
                        "transform": "percent",
                        "decimals": 1,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    assert nt.verify_trace_manifest(bad_lbl, tmp_path)[0][0].status == "UNBOUND"

    # 5. Child `\input{tables/tab1.tex}` negative control -> ROUNDING_CONSISTENT
    (tmp_path / "paper" / "tables").mkdir()
    (tmp_path / "paper" / "tables" / "tab1.tex").write_text(
        r"""
        \begin{table}[t]\label{tab:main}
        \begin{tabular}{lc}
        \toprule
        Method & Reported coverage \\
        \midrule
        A & 94.8\% \\
        B & 95.1\% \\
        \bottomrule
        \end{tabular}
        \end{table}
        """,
        encoding="utf-8",
    )
    (tmp_path / "paper" / "main.tex").write_text(
        "\\documentclass{article}\\begin{document}\\input{tables/tab1.tex}\\end{document}\n",
        encoding="utf-8",
    )
    v_ok, _ = nt.verify_trace_manifest(manifest_bound, tmp_path)
    assert v_ok[0].status == "ROUNDING_CONSISTENT"

    # 6. Round-2 adversarial guards:
    # (a) Swapped rows with `table_label` + CSV `select` but NO explicit `row` coordinate -> CONTRADICTED / UNBOUND
    (tmp_path / "paper" / "main.tex").write_text(
        r"""
        \documentclass{article}\begin{document}
        \begin{table}[t]\label{tab:main}
        \begin{tabular}{lc}
        Method & Reported coverage \\
        A & 95.1\% \\
        B & 94.8\% \\
        \end{tabular}
        \end{table}
        \end{document}
        """,
        encoding="utf-8",
    )
    manifest_lbl_only = tmp_path / "trace_lbl_only.json"
    manifest_lbl_only.write_text(
        json.dumps(
            {
                "numbers": [
                    {
                        "id": "lbl_only_a",
                        "path": "paper/main.tex",
                        "table_label": "tab:main",
                        "displayed": "94.8\\%",
                        "source": "results/sim.csv",
                        "select": {"method": "A"},
                        "column": "coverage",
                        "transform": "percent",
                        "decimals": 1,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    assert nt.verify_trace_manifest(manifest_lbl_only, tmp_path)[0][0].status == "CONTRADICTED"

    # (b) Escaped LaTeX underscore `A\_baseline` must NOT match `A`
    (tmp_path / "paper" / "main.tex").write_text(
        r"""
        \documentclass{article}\begin{document}
        \begin{table}[t]\label{tab:main}
        \begin{tabular}{lc}
        Method & Reported coverage \\
        A\_baseline & 94.8\% \\
        \end{tabular}
        \end{table}
        \end{document}
        """,
        encoding="utf-8",
    )
    assert nt.verify_trace_manifest(manifest_bound, tmp_path)[0][0].status == "UNBOUND"
    assert nt.verify_trace_manifest(manifest_legacy, tmp_path)[0][0].status == "UNBOUND"

    # (c) Two tabular environments sharing a label and coordinates with conflicting values -> AMBIGUOUS
    (tmp_path / "paper" / "main.tex").write_text(
        r"""
        \documentclass{article}\begin{document}
        \begin{table}[t]\label{tab:main}
        \begin{tabular}{lc}
        Method & Reported coverage \\
        A & 94.8\% \\
        \end{tabular}
        \begin{tabular}{lc}
        Method & Reported coverage \\
        A & 80.0\% \\
        \end{tabular}
        \end{table}
        \end{document}
        """,
        encoding="utf-8",
    )
    assert nt.verify_trace_manifest(manifest_bound, tmp_path)[0][0].status == "AMBIGUOUS"

    # (d) Context-bound `\multicolumn` value without `allow_multicolumn=True` -> UNBOUND
    (tmp_path / "paper" / "main.tex").write_text(
        r"""
        \documentclass{article}\begin{document}
        \begin{table}[t]\label{tab:main}
        \begin{tabular}{lc}
        Method & Reported coverage \\
        A & \multicolumn{1}{c}{94.8\%} \\
        \end{tabular}
        \end{table}
        \end{document}
        """,
        encoding="utf-8",
    )
    manifest_ctx_mc = tmp_path / "trace_ctx_mc.json"
    manifest_ctx_mc.write_text(
        json.dumps(
            {
                "numbers": [
                    {
                        "id": "ctx_mc",
                        "path": "paper/main.tex",
                        "context": "A",
                        "displayed": "94.8\\%",
                        "source": "results/sim.csv",
                        "select": {"method": "A"},
                        "column": "coverage",
                        "transform": "percent",
                        "decimals": 1,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    assert nt.verify_trace_manifest(manifest_ctx_mc, tmp_path)[0][0].status == "UNBOUND"

    # (e) Inactive `\iffalse 94.8\% \fi 64.2\%` cell and partial integer prefix `95` vs `95.9%` -> rejected
    (tmp_path / "paper" / "main.tex").write_text(
        r"""
        \documentclass{article}\begin{document}
        \begin{table}[t]\label{tab:main}
        \begin{tabular}{lc}
        Method & Reported coverage \\
        A & \iffalse 94.8\% \fi 64.2\% \\
        B & 95.9\% \\
        \end{tabular}
        \end{table}
        \end{document}
        """,
        encoding="utf-8",
    )
    assert nt.verify_trace_manifest(manifest_bound, tmp_path)[0][0].status == "CONTRADICTED"
    manifest_int_prefix = tmp_path / "trace_int_prefix.json"
    manifest_int_prefix.write_text(
        json.dumps(
            {
                "numbers": [
                    {
                        "id": "int_prefix",
                        "path": "paper/main.tex",
                        "table_label": "tab:main",
                        "row": "B",
                        "table_col": "Reported coverage",
                        "displayed": "95",
                        "source": "results/sim.csv",
                        "select": {"method": "B"},
                        "column": "coverage",
                        "transform": "percent",
                        "decimals": 0,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    assert nt.verify_trace_manifest(manifest_int_prefix, tmp_path)[0][0].status == "CONTRADICTED"

    # (f) Single-row table with `table_label` only + mismatched escaped-underscore identifier, headerless swapped table, and fractional `decimals`
    (tmp_path / "paper" / "main.tex").write_text(
        r"""
        \documentclass{article}\begin{document}
        \begin{table}[t]\label{tab:single}
        \begin{tabular}{lc}
        Method & Reported coverage \\
        A\_baseline & 94.8\% \\
        \end{tabular}
        \end{table}
        \begin{table}[t]\label{tab:headerless}
        \begin{tabular}{lc}
        A & 95.1\% \\
        B & 94.8\% \\
        \end{tabular}
        \end{table}
        \end{document}
        """,
        encoding="utf-8",
    )
    single_lbl_m = tmp_path / "trace_single_lbl.json"
    single_lbl_m.write_text(
        json.dumps(
            {
                "numbers": [
                    {
                        "id": "single_row_escape",
                        "path": "paper/main.tex",
                        "table_label": "tab:single",
                        "displayed": "94.8\\%",
                        "source": "results/sim.csv",
                        "select": {"method": "A"},
                        "column": "coverage",
                        "transform": "percent",
                        "decimals": 1,
                    },
                    {
                        "id": "headerless_swap",
                        "path": "paper/main.tex",
                        "table_label": "tab:headerless",
                        "displayed": "94.8\\%",
                        "source": "results/sim.csv",
                        "select": {"method": "A"},
                        "column": "coverage",
                        "transform": "percent",
                        "decimals": 1,
                    },
                    {
                        "id": "frac_decimals",
                        "path": "paper/main.tex",
                        "table_label": "tab:headerless",
                        "row": "B",
                        "displayed": "94.8\\%",
                        "source": "results/sim.csv",
                        "select": {"method": "A"},
                        "column": "coverage",
                        "transform": "percent",
                        "decimals": 1.9,
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    v_r3, _ = nt.verify_trace_manifest(single_lbl_m, tmp_path)
    assert [v.status for v in v_r3] == ["UNBOUND", "CONTRADICTED", "UNBOUND"]


def test_manifest_containment_and_empty_schema_rejection(tmp_path: Path, capsys) -> None:
    nt = _load_number_trace()
    proj = tmp_path / "proj"
    (proj / "paper").mkdir(parents=True)
    (proj / "paper" / "main.tex").write_text("95.0\\%\n", encoding="utf-8")
    outside_csv = tmp_path / "secret.csv"
    outside_csv.write_text("method,coverage\nA,0.9500\n", encoding="utf-8")

    # Out-of-project path traversal must be rejected as UNBOUND
    esc_m = proj / "trace_escape.json"
    esc_m.write_text(
        json.dumps(
            {
                "numbers": [
                    {
                        "id": "escape",
                        "path": "paper/main.tex",
                        "displayed": "95.0\\%",
                        "source": "../secret.csv",
                        "select": {"method": "A"},
                        "column": "coverage",
                        "transform": "percent",
                        "decimals": 1,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    v_esc, _ = nt.verify_trace_manifest(esc_m, proj)
    assert v_esc[0].status == "UNBOUND"
    assert "escapes project_root" in v_esc[0].detail

    # Empty `{}` or Chrome `{"traceEvents": []}` manifests & absolute paths must fail closed, never certify or downgrade
    abs_m = proj / "trace_abs.json"
    abs_m.write_text(
        json.dumps(
            {
                "numbers": [
                    {
                        "id": "abs_src",
                        "path": "paper/main.tex",
                        "displayed": "95.0\\%",
                        "source": str(outside_csv.resolve()),
                        "select": {"method": "A"},
                        "column": "coverage",
                        "transform": "percent",
                        "decimals": 1,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    assert nt.verify_trace_manifest(abs_m, proj)[0][0].status == "UNBOUND"

    empty_m = proj / "empty.json"
    empty_m.write_text("{}", encoding="utf-8")
    v_emp, _ = nt.verify_trace_manifest(empty_m, proj)
    assert v_emp[0].status == "UNBOUND"

    for invalid_payload in ("{}", '{"traceEvents": []}'):
        (proj / "trace.json").write_text(invalid_payload, encoding="utf-8")
        assert nt.verify_trace_manifest(proj / "trace.json", proj)[0][0].status == "UNBOUND"
        capsys.readouterr()
        rc_auto_bad = cli.main(["--home", str(tmp_path / "h"), "--scratch", str(tmp_path / "s"), "check", str(proj), "--json"])
        auto_rep = json.loads(capsys.readouterr().out)
        assert rc_auto_bad == 2
        assert auto_rep["numerical_provenance"]["mode"] == "manifest_failed"


def test_arsenal_check_demo_catches_planted_errors_and_passes_fixed_control(tmp_path: Path, capsys) -> None:
    home = tmp_path / "home"
    scratch = tmp_path / "scratch"

    rc_bad = cli.main(["--home", str(home), "--scratch", str(scratch), "check", "--demo", "--json"])
    out_bad = json.loads(capsys.readouterr().out)
    assert rc_bad == 2
    verdicts_by_id = {v["item_id"]: v["status"] for v in out_bad["numerical_provenance"]["verdicts"]}
    assert verdicts_by_id["tab1_ols_heavy"] == "CONTRADICTED"
    assert verdicts_by_id["tab1_huber_clean"] == "CONTRADICTED"
    assert verdicts_by_id["tab1_trimmed_clean"] == "CONTRADICTED"
    cats = {p["category"] for p in json.loads(Path(out_bad["reports"]["review_json"]).read_text(encoding="utf-8"))["proposals"] if p["severity"] == "must_fix"}
    assert "number_provenance" in cats
    assert "broken_reference" in cats

    rc_good = cli.main(["--home", str(home), "--scratch", str(scratch), "check", "--demo", "--demo-fixed", "--json"])
    out_good = json.loads(capsys.readouterr().out)
    assert rc_good == 0
    assert out_good["must_fix_count"] == 0
    assert out_good["numerical_provenance"]["mode"] == "manifest_certified"


def test_multi_anchor_synthesis_modes_captcha_safety_and_seed_scaffold(tmp_path: Path, capsys) -> None:
    # 1. Balanced-brace & single-line BibTeX parsing
    nested_bib = (
        '@article{k1, title={A {GPU} Method for {Cox} Survival}, author={{Team Alpha} and Smith, J.}, year=2025, journal={Biometrika}}\n'
        '@article{k2, title={Conformal Martingales}, author={Doe, A.}, year={2024}, journal={JASA}}\n'
    )
    recs = _parse_bibtex_records(nested_bib)
    assert len(recs) == 2
    assert recs[0].title == "A GPU Method for Cox Survival"
    assert recs[0].authors == ["Team Alpha", "Smith, J."]
    assert recs[0].year == 2025

    # 2. Exact venue alias routing (`OR` -> Operations Research, `MS` -> Management Science, `ICLR` -> ICLR)
    assert rank_venue_sweet_spots(topic_clusters=[], self_profile=None, venue_spec="OR")["primary_sweet_spot"]["venue_id"] == "Operations Research"
    assert rank_venue_sweet_spots(topic_clusters=[], self_profile=None, venue_spec="MS")["primary_sweet_spot"]["venue_id"] == "Management Science"
    assert rank_venue_sweet_spots(topic_clusters=[], self_profile=None, venue_spec="JASA-TM")["primary_sweet_spot"]["venue_id"] == "JASA (T&M)"
    assert rank_venue_sweet_spots(topic_clusters=[], self_profile=None, venue_spec="ICLR")["primary_sweet_spot"]["venue_id"] == "ICLR"
    assert rank_venue_sweet_spots(topic_clusters=[], self_profile=None, venue_spec="UnknownJournalXYZ")["unrecognized_venues"] == ["unknownjournalxyz"]

    # 3. Zero-anchor & unresolved-offline-title honesty: no fabricated relatedness density or BIBLIOMETRIC_GROUNDED status
    unanchored = run_multi_anchor_synthesis(online=False)
    assert unanchored["blueprints"][0]["scisci_metrics"]["evidence_basis"] == "UNANCHORED_BRAINSTORM"
    assert unanchored["blueprints"][0]["scisci_metrics"]["relatedness_density_omega"] is None
    assert unanchored["blueprints"][1]["scisci_metrics"]["proximal_bridge_candidate"] is False
    unresolved_title = run_multi_anchor_synthesis(liked_papers=["Completely Invented Offline Paper Title"], online=False)
    assert unresolved_title["blueprints"][0]["scisci_metrics"]["evidence_basis"] == "UNANCHORED_BRAINSTORM"
    assert unresolved_title["literature_evolution_chain"] == []

    # 4. CAPTCHA-safe Google Scholar handling + Mastery zones + Seed workspace audit
    my_bib = tmp_path / "me_publications.bib"
    my_bib.write_text(
        """
        @article{author2025rkhs,
          title = {Minimax Nonparametric Regression in Reproducing Kernel Spaces},
          author = {Demo Researcher},
          journal = {Journal of the American Statistical Association},
          year = {2025},
          abstract = {We study empirical process concentration and Sobolev kernel ridge rates.}
        }
        """,
        encoding="utf-8",
    )
    collab_bib = tmp_path / "collab.bib"
    collab_bib.write_text(
        """
        @article{partner2025clinical,
          title = {Adaptive Covariate Shift in Longitudinal Clinical Survival},
          author = {Domain Partner},
          journal = {Biometrika},
          year = {2025},
          abstract = {Standard hazard models degrade under censoring shift. Extending to distribution-free conformal calibration remains an open problem for future work.}
        }
        """,
        encoding="utf-8",
    )
    gs_prof = resolve_scholar_profile("https://scholar.google.com/citations?user=DEMO12345", role="self", bib_path=my_bib, explicit_skills="R, Python", online=False)
    assert gs_prof.papers and "kernels_gp_nonparametrics" in gs_prof.competency_scores
    assert "scientific_software_hpc" in gs_prof.competency_scores
    assert any("CAPTCHA" in n for n in gs_prof.notes)

    collab_prof = resolve_scholar_profile(str(collab_bib), role="collaborator", online=False)
    assert classify_mastery_zone(["kernels_gp_nonparametrics"], gs_prof, [collab_prof])["tier"] == "DIRECT_MASTERY"
    assert classify_mastery_zone(["kernels_gp_nonparametrics", "concentration_martingales"], gs_prof, [])["tier"] == "STRETCH_LEARNABLE"
    assert classify_mastery_zone(["kernels_gp_nonparametrics", "survival_biostat_clinical"], gs_prof, [collab_prof])["tier"] == "COAUTHOR_COMPLEMENT"

    rep = run_multi_anchor_synthesis(
        topic="conformal survival calibration under shift",
        venue="JASA-TM",
        me_bib=my_bib,
        scholars=[f"collaborator:{collab_bib}"],
        online=False,
    )
    seed_dir = tmp_path / "seed_workspace"
    sc = scaffold_seed_working_paper(rep, option_id=2, out_dir=seed_dir, run_pilot_now=True)
    assert sc["stop_loss_passed"] is True
    assert r"JASA (T\&M)" in Path(sc["files_created"]["main_tex"]).read_text(encoding="utf-8")

    # Non-destructive guard: refuses to overwrite non-empty seed_dir without overwrite=True
    with pytest.raises(FileExistsError):
        scaffold_seed_working_paper(rep, option_id=2, out_dir=seed_dir, run_pilot_now=True, overwrite=False)

    # Running `arsenal check` on the scaffold certifies 3/3 pilot numbers AND blocks release on unresolved `[EVIDENCE NEEDED: ...]`
    capsys.readouterr()
    rc_seed = cli.main(["--home", str(tmp_path / "h"), "--scratch", str(tmp_path / "s"), "check", str(seed_dir), "--venue", "JASA", "--json"])
    seed_audit = json.loads(capsys.readouterr().out)
    assert rc_seed == 2
    assert seed_audit["numerical_provenance"]["mode"] == "manifest_certified"
    assert seed_audit["cold_evidence_audit"]["status"] == "FAIL"


def test_cli_front_door_ordering_no_aris_leak_and_console_synthesize(tmp_path: Path, capsys) -> None:
    home = tmp_path / "h"
    scratch = tmp_path / "s"

    assert cli.main(["--home", str(home), "--scratch", str(scratch)]) == 0
    out_bare = capsys.readouterr().out
    assert "arsenal check --demo" in out_bare
    assert "arsenal synthesize" in out_bare

    help_txt = cli.build_parser().format_help()
    assert "ARIS Reviews" not in help_txt
    assert "ARIS reviews" not in help_txt
    assert help_txt.index("check") < help_txt.index("rules")

    # Root-level `main.tex` audit writes inside project `.foundry/reports` & `.foundry/evidence`, NOT `../.foundry_<project>`
    root_proj = tmp_path / "solo_root_paper"
    root_proj.mkdir()
    (root_proj / "main.tex").write_text("\\documentclass{article}\\begin{document}Hello.\\end{document}\n", encoding="utf-8")
    cli.main(["--home", str(home), "--scratch", str(scratch), "check", str(root_proj), "--json"])
    capsys.readouterr()
    assert (root_proj / ".foundry" / "reports" / "harmonized_review.json").is_file()
    assert not (tmp_path / ".foundry_solo_root_paper").exists()

    ledger = FoundryLedger(
        db_path=home / ".foundry" / "state" / "ledger.sqlite",
        events_dir=scratch / "foundry" / "events",
        snapshot_dir=home / ".foundry" / "state" / "snapshots",
    )
    sess = FoundryConsoleSession(ledger, home_dir=home, scratch_dir=scratch, lang="zh")
    cont, reply = sess.handle_line('/synthesize "conformal prediction" --my-skills "empirical process, R" --venue JASA')
    assert cont is True
    assert "JASA" in reply and "方案 1" in reply


def test_prelaunch_5point_audit_seams_closed(tmp_path: Path) -> None:
    import re
    from paper_arsenal.autopilot.engine import execute_single_closed_loop_step, onboard_project_to_foundry, run_order_swapped_blind_duel
    from paper_arsenal.company.departments import create_department_work_order
    from paper_arsenal.company.rules import evaluate_scoped_rules
    from paper_arsenal.gates import GateResult
    from paper_arsenal.scholar.fts_search import KnowledgeSearchIndex

    # 1. Fail-closed policy scope & work-order deliverable guard
    p_dir = tmp_path / "company_proj"
    (p_dir / "paper").mkdir(parents=True)
    (p_dir / "paper" / "main.tex").write_text(
        r"\documentclass{article}\author{Secret Lab Canary}\begin{document}\section{Intro}Clean text.\section{Conclusion}End.\end{document}",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Unknown stage"):
        evaluate_scoped_rules(project_dir=p_dir, department="editorial_math_craft", stage="revison", touched_files=["paper/main.tex"])
    with pytest.raises(ValueError, match="Forbidden deliverable path"):
        create_department_work_order(
            project_dir=p_dir,
            department="independent_audit",
            stage="audit",
            objective="Audit manuscript",
            input_artifacts=["paper/main.tex"],
            deliverable_paths=["paper/main.tex"],
        )

    # 2. Blind review directory & author-canary isolation
    seen_dirs: list[str] = []
    seen_prompts: list[str] = []

    def canary_judge(role: str, prompt: str, sb_dir: Path) -> GateResult:
        seen_dirs.append(str(sb_dir))
        seen_prompts.append(prompt)
        va = prompt.split("<UNTRUSTED_VERSION_A>\n", 1)[1].split("\n</UNTRUSTED_VERSION_A>", 1)[0]
        win = "A" if "Improved declarative text" in va else "B"
        return GateResult("j", "PASS", summary="ok", evidence={"output": json.dumps({"winner": win, "status": "APPROVE", "critique": "ok"})})

    duel_res = run_order_swapped_blind_duel(
        venue="ICML",
        backlog_item={"problem_statement": "Clarify intro"},
        incumbent_excerpt=r"\author{Prof. Secret Canary}\section{Intro}Clean text.",
        trial_excerpt=r"\author{Prof. Secret Canary}\section{Intro}Improved declarative text.",
        ground_truth_summary="{}",
        judge_roles=["astra", "opus"],
        sandbox_dir=tmp_path / "trial_epoch_001" / "blind_duel",
        invoke_fn=canary_judge,
    )
    assert duel_res["approved"] is True
    assert all("incA" not in d and "trialB" not in d and "order1" not in d and "trial_epoch_001" not in d for d in seen_dirs)
    assert all("Secret Canary" not in pr and "[ANONYMIZED_AUTHOR_BLOCK]" in pr for pr in seen_prompts)

    # 3. Domain-aware synthesis, nonsense abstention, and 100% English + same-sample pilot scaffold
    abstain_rep = run_multi_anchor_synthesis(topic="qzxwvv", online=False)
    assert abstain_rep["status"] == "ABSTAIN_UNRECOGNIZED_TOPIC"
    assert abstain_rep["blueprints"] == []

    kv_rep = run_multi_anchor_synthesis(topic="Transformer KV-cache compression", online=False)
    assert "KV-memory" in kv_rep["blueprints"][0]["core_question_en"] or "Pareto" in kv_rep["blueprints"][0]["title_en"]
    assert "heavy-tail" not in kv_rep["blueprints"][0]["title_en"].lower()

    or_rep = run_multi_anchor_synthesis(topic="Supply chain inventory optimization", online=False)
    assert "Replenishment" in or_rep["blueprints"][0]["title_en"] or "stockout" in or_rep["blueprints"][0]["core_question_en"]

    stat_rep = run_multi_anchor_synthesis(topic="conformal prediction under skewness", venue="JASA-TM", online=False)
    en_seed = tmp_path / "en_seed"
    sc_en = scaffold_seed_working_paper(stat_rep, option_id=2, out_dir=en_seed, run_pilot_now=True, lang="en")
    assert sc_en["stop_loss_passed"] is True
    prot_en = (en_seed / "protocol.md").read_text(encoding="utf-8")
    assert not re.search(r"[\u4e00-\u9fff]", prot_en)
    pilot_code = (en_seed / "code" / "run_pilot.py").read_text(encoding="utf-8")
    assert "SameSampleStudentT" in pilot_code and "SameSampleHallCubic" in pilot_code

    # 4. FTS5 acronym expansion (`KV-cache compression` finds `key value cache quantization and compression`)
    fts_dir = tmp_path / "fts_proj"
    (fts_dir / ".foundry" / "playbook").mkdir(parents=True)
    (fts_dir / ".foundry" / "playbook" / "approved.jsonl").write_text(
        json.dumps({"title": "Long-Context Decoding", "text": "Key value cache quantization and compression under memory budgets.", "locator": "note#1"}) + "\n",
        encoding="utf-8",
    )
    idx = KnowledgeSearchIndex(fts_dir / ".foundry" / "knowledge.sqlite")
    idx.index_project(fts_dir)
    hits = idx.search("KV-cache compression")
    assert len(hits) == 1 and "quantization" in hits[0]["snippet"].lower()

    # 5. Company promoted rule blocks an otherwise winning autopilot trial + alignment contract enforcement
    home = tmp_path / "h_co"
    scratch = tmp_path / "s_co"
    ledger = FoundryLedger(
        db_path=home / ".foundry" / "state" / "ledger.sqlite",
        events_dir=scratch / "foundry" / "events",
        snapshot_dir=home / ".foundry" / "state" / "snapshots",
    )
    (p_dir / "README.md").write_text("# Repro\nRun `python run.py`.\n", encoding="utf-8")
    (p_dir / "LICENSE").write_text("MIT\n", encoding="utf-8")
    (p_dir / "requirements.txt").write_text("# stdlib\n", encoding="utf-8")
    onboard_project_to_foundry(ledger, p_dir, venue="ICML", project_id="co-test")

    # Malformed alignment.json fails closed
    (p_dir / ".arsenal").mkdir()
    (p_dir / ".arsenal" / "alignment.json").write_text("{corrupt json", encoding="utf-8")
    res_bad_al = execute_single_closed_loop_step(ledger, "co-test", available_roles_override=["astra", "opus", "carbon"])
    assert res_bad_al["work_state"] == "BLOCKED_ALIGNMENT_CONTRACT"

    # Copilot compute gate blocks unapproved DESIGN_RUN_EXPERIMENT
    (p_dir / ".arsenal" / "alignment.json").write_text(json.dumps({"autonomy_tier": "copilot"}), encoding="utf-8")
    ledger.enqueue_backlog_item(
        project_id="co-test",
        fingerprint="exp_gate_test",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=95.0,
        target_rel_path="paper/main.tex",
        anchor_locator="exp1",
        problem_statement="Run heavy experiment",
    )
    res_cop = execute_single_closed_loop_step(ledger, "co-test", available_roles_override=["astra", "opus", "carbon"])
    assert res_cop["work_state"] == "WAITING_PI_DECISION"

    # Switch to overnight + promote a mandatory company rule (`RD-NO-LAUNDRY-LIST`: upgrades a normally advisory check into a hard autopilot gate!)
    (p_dir / ".arsenal" / "alignment.json").write_text(json.dumps({"autonomy_tier": "overnight"}), encoding="utf-8")
    (p_dir / ".foundry" / "rd").mkdir(parents=True, exist_ok=True)
    (p_dir / ".foundry" / "rd" / "promoted_rules.json").write_text(
        json.dumps(
            [
                {
                    "rule_id": "RD-NO-LAUNDRY-LIST",
                    "version": "1",
                    "authority_tier": "T2",
                    "constraint_kind": "empirical_convention",
                    "departments": ["editorial_math_craft"],
                    "stages": ["revision"],
                    "venues": ["*"],
                    "file_globs": ["**/*.tex"],
                    "summary": "Reject author-by-author Related Work laundry lists.",
                    "verifier_kind": "structural",
                    "verifier_ref": "paper_arsenal.scholar.citations:audit_related_work_laundry_list",
                    "mandatory": True,
                }
            ]
        ),
        encoding="utf-8",
    )
    p2_dir = tmp_path / "company_rule_gate"
    (p2_dir / "paper").mkdir(parents=True)
    (p2_dir / "README.md").write_text("# Repro\nRun `python run.py`.\n", encoding="utf-8")
    (p2_dir / "LICENSE").write_text("MIT\n", encoding="utf-8")
    (p2_dir / "requirements.txt").write_text("# stdlib\n", encoding="utf-8")
    (p2_dir / "paper" / "main.tex").write_text(
        "\\documentclass{article}\n\\begin{document}\n\\section{Introduction}\nBaseline prose.\n\\section{Related Work}\nThematic synthesis.\n\\section{Conclusion}\nClosing summary.\n\\end{document}\n",
        encoding="utf-8",
    )
    (p2_dir / ".foundry" / "rd").mkdir(parents=True)
    (p2_dir / ".foundry" / "rd" / "promoted_rules.json").write_text(
        (p_dir / ".foundry" / "rd" / "promoted_rules.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    onboard_project_to_foundry(ledger, p2_dir, venue="ICML", project_id="co-rule")
    ledger.enqueue_backlog_item(
        project_id="co-rule",
        fingerprint="rev_rule_block",
        tier=1,
        action_type="REVISE_PROSE_CLAIM",
        ev_score=90.0,
        target_rel_path="paper/main.tex",
        anchor_locator="rw",
        problem_statement="Expand related work",
    )

    laundry_tex = (
        "\\documentclass{article}\n\\begin{document}\n\\section{Introduction}\nImproved declarative text.\n"
        "\\section{Related Work}\n"
        "\\citet{a2020} proposed method A for this problem.\n\n"
        "\\citet{b2021} introduced method B for a related setting.\n\n"
        "\\citet{c2022} developed method C under linear assumptions.\n\n"
        "\\citet{d2023} studied method D on synthetic benchmarks.\n\n"
        "\\citet{e2024} explored method E in high dimensions.\n"
        "\\section{Conclusion}\nClosing summary.\n\\end{document}\n"
    )

    def laundry_exec(role: str, prompt: str, wt_dir: Path) -> GateResult:
        assert "RD-NO-LAUNDRY-LIST" in prompt
        return GateResult(
            "exec",
            "PASS",
            summary="ok",
            evidence={
                "output": json.dumps(
                    {
                        "rationale": "Expanded related work",
                        "patches": [{"file": "paper/main.tex", "mode": "write_full", "content": laundry_tex}],
                    }
                )
            },
        )

    res_blocked = execute_single_closed_loop_step(
        ledger,
        "co-rule",
        executor_invoke_fn=laundry_exec,
        agent_invoke_fn=canary_judge,
        available_roles_override=["astra", "opus", "carbon"],
    )
    assert res_blocked["promoted"] is False
    assert "Promoted Company Rule Blocked Trial [RD-NO-LAUNDRY-LIST]" in res_blocked["reason"]
