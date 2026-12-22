from __future__ import annotations

from pathlib import Path

from paper_arsenal.lifecycle.engine import (
    adopt_existing_draft,
    parse_decision_letter,
    retarget_manuscript,
    verify_response_promise_ledger,
)
from paper_arsenal.radar.pitch import extract_collaborator_hooks, generate_pitch_cards
from paper_arsenal.scholar.citations import (
    audit_bibliography_hygiene,
    protect_bib_title_case,
    verify_claim_against_source,
)
from paper_arsenal.visuals.fig_lint import (
    audit_manuscript_visuals_and_tells,
    export_matplotlib_style_py,
    lint_compiled_pdf,
)


def test_collaborator_radar_and_four_modes(tmp_path: Path) -> None:
    hooks = extract_collaborator_hooks(
        ["We establish minimax rates under i.i.d. sampling. Extending to dependent time-series data remains an open problem."]
    )
    assert len(hooks) == 1
    cards = generate_pitch_cards("conformal prediction", ["JASA", "ICML"], collaborator="Prof. X", collaborator_texts=hooks)
    assert len(cards) == 3 and cards[2].playbook == "C_collaborator_bridge"

    # Adopt mode detects orphan numbers, skips `.foundry` snapshots on repeat runs, and flags LR drift
    draft = tmp_path / "half_draft"
    draft.mkdir()
    (draft / "main.tex").write_text(
        r"We use learning rate = 1e-3 and achieve 0.914 in Table 1 and 0.872 on hard split.",
        encoding="utf-8",
    )
    (draft / "results.json").write_text('{"acc": 0.914}', encoding="utf-8")
    (draft / "train.py").write_text("lr = 5e-4\n", encoding="utf-8")
    snap_dir = draft / ".foundry" / "adopt_snapshot"
    adopt_rep = adopt_existing_draft(draft, snap_dir)
    adopt_rep2 = adopt_existing_draft(draft, snap_dir)
    assert adopt_rep2["protected_tex_count"] == 1
    assert "0.914" in adopt_rep["reproduced_numbers"]
    assert "0.872" in adopt_rep["orphan_numbers_needing_rerun"]
    assert adopt_rep["hyperparameter_drift_detected"] is True

    # Retarget mode catches residual old-venue macros and normalizes venue names
    (draft / "main.tex").write_text(r"\icmltitlerunning{Old Title}", encoding="utf-8")
    ret = retarget_manuscript(draft, from_venue="icml", to_venue="Management Science")
    assert ret["clean_for_submission"] is False and ret["to_venue"] == "management-science"

    # Revise mode ranks Editor > AE > Consensus > Single Referee and detects inter-referee conflicts
    letter = """
Dear Authors, please respond to the editor and referees below.

# Associate Editor:
1. Please add a real healthcare benchmark experiment in Section 5.

Reviewer #1:
1. Section 3 is too long; please shorten Section 3 and move details to appendix.

Reviewer #2:
1. Please expand Section 3 with more detailed derivation of Theorem 1.
2. Minor typo on page 2 in the abstract introduction sentence.
"""
    rev = parse_decision_letter(letter)
    assert rev["ordered_items"][0]["role"] == "AE"
    # Both R1 and R2 target Section 3 -> upgraded to rank 3 (Consensus) ahead of R2's single minor item (rank 4)!
    assert rev["ordered_items"][1]["priority_rank"] == 3
    assert rev["ordered_items"][-1]["priority_rank"] == 4
    assert len(rev["contradictions_for_pi"]) == 1

    # Promise ledger catches unfulfilled response-letter claims
    prom = verify_response_promise_ledger(
        [{"comment_id": "C-01", "target_file": "sec5.tex", "must_contain_snippet": "MIMIC-IV"}],
        revised_tex_by_file={"sec5.tex": "Updated text without dataset."},
        original_tex_by_file={"sec5.tex": "Old text."},
    )
    assert prom["all_promises_kept"] is False


def test_scholar_citation_verification_and_bib_hygiene() -> None:
    paper_full_text = (
        "Theorem 3.2. Under sub-Gaussian tails, the empirical risk concentrator satisfies "
        "deviation bound O(sqrt(log(1/delta)/n)) uniformly over the class."
    )
    ok_card = verify_claim_against_source(
        "smith2024",
        paper_full_text,
        "empirical risk concentrator satisfies deviation bound O(sqrt(log(1/delta)/n)) uniformly",
        "Theorem 3.2",
    )
    assert ok_card.verified is True and ok_card.is_secondary_citation is False

    fake_card = verify_claim_against_source(
        "smith2024",
        paper_full_text,
        "proves exact finite-sample minimax optimality under heavy-tailed Cauchy noise",
        "Theorem 3.2",
    )
    assert fake_card.verified is False and "BLOCKED" in fake_card.message

    sec_text = "As shown by Neyman (1937), confidence intervals invert hypothesis tests."
    sec_card = verify_claim_against_source("doe2022", sec_text, "As shown by Neyman (1937), confidence intervals invert", "p. 2")
    assert sec_card.verified is True and sec_card.is_secondary_citation is True

    bib = """
@article{gauss1809,
  author = {Gauss, Carl and others},
  title = {Theory of Motion},
  journal = {Classic Press},
  note = {Archive contact: archive@example.org},
  year = 1809
}
@misc{preprint2025,
  author = {Zou, Ming},
  title = {Working Draft},
  year = 2025
}
@inproceedings{ml2024,
  author = {Lee, Alice and Kim, Bob},
  title = {Fast Attention},
  booktitle = {ICML},
  year = {2024}
}
"""
    tex = r"We minimize loss via ordinary least squares \cite{gauss1809} and compare against \cite{ml2024}."
    hyg = audit_bibliography_hygiene(tex, bib, target_venue="jasa", dependency_files_text="dependencies = ['torch', 'scipy']")
    assert "gauss1809" in hyg["truncated_authors"]
    assert len(hyg["antique_padding_warnings"]) == 1
    assert len(hyg["missing_software_citations"]) == 2
    assert hyg["tribe_fit_ok"] is False  # 0% stats journals for a JASA target!

    assert "{Bayesian}" in protect_bib_title_case("Nonparametric Bayesian Inference with LLMs")


def test_two_layer_visual_and_pdf_linter(tmp_path: Path) -> None:
    bad_tex = r"""
\begin{table}[t]
\resizebox{\textwidth}{!}{
\begin{tabular}{l|cc}
Method & Acc & Loss \\
Baseline & 84.10 \pm 0.50 & 0.213456 \\
Ours & \textbf{84.30 \pm 0.50} & 0.201100 \\
\end{tabular}}
\end{table}
We evaluate on Boston Housing \cite{a,b,c,d,e,f}.
"""
    rep = audit_manuscript_visuals_and_tells(
        bad_tex,
        venue="management-science",
        readme_text="# Super Project 🚀🔥",
        code_text="try:\n    run()\nexcept:\n    pass\n",
    )
    assert rep["passed"] is False
    assert any("resizebox" in i for i in rep["table_issues"])
    assert any("overlapping error bars" in i for i in rep["table_issues"])
    assert any("Note." in i for i in rep["table_issues"])
    assert len(rep["five_surface_ai_tells"]) == 4

    style_code = export_matplotlib_style_py("icml")
    assert '"pdf.fonttype": 42' in style_code and "(3.25," in style_code

    fake_type3_pdf = tmp_path / "bad_fig.pdf"
    fake_type3_pdf.write_bytes(b"%PDF-1.4\n1 0 obj << /Type /Font /Subtype /Type3 >> endobj\n")
    pdf_rep = lint_compiled_pdf(fake_type3_pdf)
    assert pdf_rep["passed"] is False and pdf_rep["has_type3_fonts"] is True
