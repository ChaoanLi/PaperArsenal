from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from paper_arsenal import cli, integrations
from paper_arsenal.autopilot.engine import (
    compute_original_tree_digest,
    execute_project_active_cycle,
    onboard_project_to_foundry,
)
from paper_arsenal.console.repl import FoundryConsoleSession, run_interactive_console
from paper_arsenal.craft.structure_and_math import (
    audit_macro_structure_and_supplement,
    audit_math_cognitive_load,
    verify_theorem_math_preservation,
)
from paper_arsenal.hpc.deploy import find_dangling_skill_links, install_bundled_skills_to_agent_homes
from paper_arsenal.ledger.store import FoundryLedger


REPO_ROOT = Path(__file__).resolve().parents[1]


def test_bundled_six_skills_self_contained_and_safe_install(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # 1. Verify sync_bundled_skills.py --check passes on LF-normalized digests
    chk = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "sync_bundled_skills.py"), "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert chk.returncode == 0, chk.stderr

    # 2. Even on a machine with an empty $HOME and no sibling repos, all 7 verifier scripts resolve from the bundle!
    fake_home = tmp_path / "isolated_home"
    fake_home.mkdir()
    monkeypatch.setattr(Path, "home", staticmethod(lambda: fake_home))
    discovered = integrations.discover_sibling_scripts()
    assert set(discovered.keys()) == {
        "academic_writing_audit",
        "paper_rigor_trace",
        "paper_workbench_html",
        "paper_workbench_apply",
        "paper_workbench_latexdiff",
        "code_release_audit",
        "peer_anchor_cli",
    }
    for script_path in discovered.values():
        assert Path(script_path).is_file()

    # 3. Safe installation: never overwrite an unmanaged user directory, and repair dangling symlinks
    unmanaged = fake_home / ".claude" / "skills" / "academic-writing"
    unmanaged.mkdir(parents=True)
    (unmanaged / "custom_user_note.txt").write_text("do not overwrite", encoding="utf-8")

    res = install_bundled_skills_to_agent_homes(fake_home, apply_install=True)
    assert str(unmanaged) in res["preserved_unmanaged"]
    assert (unmanaged / "custom_user_note.txt").read_text(encoding="utf-8") == "do not overwrite"
    assert (fake_home / ".agents" / "skills" / "paper-arsenal" / "SKILL.md").is_file()
    assert (fake_home / ".codex" / "skills" / "peer-anchor" / "SKILL.md").is_file()
    assert find_dangling_skill_links(fake_home) == []


def test_macro_structure_navigator_and_orphan_float(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    jasa_main = r"""
\documentclass{article}
\usepackage{hyperref}
\begin{document}
\section{Introduction}
We study nonparametric confidence bands across nine main sections.
\section{Model Setup}
Short setup prose.
\section{Kernel Construction}
Technical kernel derivation prose.
\section{Bias Expansion}
Technical bias derivation prose.
\section{Variance Bound}
\begin{theorem}[Uniform Band]\label{thm:band}
For all $x \in [0,1]$, $\mathbb{P}(f(x) \in \mathcal{C}_n(x)) \ge 1 - \alpha$.
\end{theorem}
\section{Bandwidth Selection}
Technical bandwidth prose.
\section{Computational Algorithm}
Implementation details.
\section{Simulation Study}
Monte Carlo simulation across 500 replications.
\section{Real-Data Application}
Regional air-quality monitoring benchmark analysis.
\section{Discussion}
Closing synthesis and future extensions.
\end{document}
"""
    jasa_supp = "\n".join(
        [r"\section{Part 1}\label{supp:p1} Proof of Theorem~\ref{thm:band}.", r"\section{Part 2}\label{supp:p2} Auxiliary bounds."]
        + [rf"\section{{Supplement Topic {k}}}\label{{supp:t{k}}} Details." for k in range(3, 16)]
    )
    rep = audit_macro_structure_and_supplement(jasa_main, supplement_tex=jasa_supp, venue="jasa")
    assert rep["main_section_count"] == 10
    assert rep["supplement_section_count"] == 15
    codes = {f["code"] for f in rep["findings"]}
    assert "MACRO_SECTION_FRAGMENTATION" in codes
    assert "OPAQUE_SUPPLEMENT_HEADINGS" in codes
    assert "LARGE_UNINDEXED_SUPPLEMENT" in codes
    # Simulation Study and Real-Data Application must NEVER be proposed for merging!
    assert not any("Simulation Study" in m and "Real-Data Application" in m for m in rep["merge_candidates"])
    nav = rep["supplement_navigator"]
    assert 1 <= nav["entry_point_count"] <= 5
    assert r"\section*{Supplement Roadmap and Proof Locator}" in nav["navigator_latex"]
    assert r"\hyperref[supp:p1]{Part 1}" in nav["navigator_latex"]

    # ACL missing Conclusion & starred Limitations + PDF trailing orphan float page
    acl_tex = r"\documentclass{article}\begin{document}\section{Introduction}Text.\section{Experiments}Results.\end{document}"

    class FakeDoc(list):
        def close(self):
            pass

    def make_page(lines_list, has_img=False):
        blks = [{"lines": [{"spans": [{"text": ln}]}]} for ln in lines_list]
        return SimpleNamespace(get_images=lambda: ([("img",)] if has_img else []), get_text=lambda kind: {"blocks": blks})

    dense_lines = [" ".join(["word"] * 12) for _ in range(25)]
    orphan_float_page = ["Table 4: Full benchmark results across models.", "tiny note"]
    refs_page = ["References", "Smith et al. 2024. Paper title."]
    fake_pdf = tmp_path / "acl.pdf"
    fake_pdf.write_bytes(b"%PDF-1.4")
    monkeypatch.setitem(
        sys.modules,
        "fitz",
        SimpleNamespace(open=lambda p: FakeDoc([make_page(dense_lines), make_page(dense_lines), make_page(orphan_float_page, True), make_page(refs_page)])),
    )

    acl_rep = audit_macro_structure_and_supplement(acl_tex, venue="acl", compiled_pdf=fake_pdf)
    acl_codes = {f["code"] for f in acl_rep["findings"]}
    assert "MISSING_CLOSING_SYNTHESIS" in acl_codes
    assert "ARR_MISSING_STARRED_LIMITATIONS" in acl_codes
    assert "PDF_ORPHAN_FLOAT_PAGE" in acl_codes
    assert acl_rep["pdf_orphan_float_check"]["orphan_float_pages"] == [3]


def test_math_diet_and_theorem_preservation_lock() -> None:
    heavy_tex = r"""
\documentclass{article}
\newcommand{\bX}{X_{i,j,k}^{(t,m)}}
\begin{document}
\section{Theory}
We track $\bX$, $Y_{a,b,c}^{(r,s)}$, and $Z_{p,q,u}^{(v,w)}$ across regimes.
\[ A_1 = B_1 \]
\[ A_2 = B_2 \]
\[ A_3 = B_3 \]
\begin{theorem}\label{thm:main}
For all $\theta \in \Theta$, uniformly over $t \ge 1$, we have $\mathbb{P}(\Delta_t \le \varepsilon) \ge 1 - \delta$.
\end{theorem}
\begin{proof}
\[ P_1 = Q_1 \]
\[ P_2 = Q_2 \]
\[ P_3 = Q_3 \]
\[ P_4 = Q_4 \]
\end{proof}
\end{document}
"""
    diet = audit_math_cognitive_load(heavy_tex)
    assert diet["cognitive_load_status"] == "NEEDS_MATH_DIET"
    p_codes = {p["code"] for p in diet["prescriptions"]}
    assert "MATH_DEEP_MULTI_INDEX" in p_codes
    assert "MATH_UNBRIDGED_DISPLAY_CHAIN" in p_codes
    assert len(diet["prescriptions"]) <= 3

    # Adding prose intuition bridges outside the theorem preserves 100% of theorem math:
    bridged_tex = heavy_tex.replace(
        r"\[ A_2 = B_2 \]",
        "This decomposition separates signal from noise across coordinates before bounding the tail.\n" + r"\[ A_2 = B_2 \]",
    )
    pres_ok = verify_theorem_math_preservation(heavy_tex, bridged_tex)
    assert pres_ok["passed"] is True

    # Silently weakening `uniformly` -> `pointwise` or altering `\varepsilon` inside the theorem MUST fail!
    weakened_tex = bridged_tex.replace("uniformly", "pointwise")
    pres_fail = verify_theorem_math_preservation(heavy_tex, weakened_tex)
    assert pres_fail["passed"] is False
    assert "thm:main" in pres_fail["altered_math_or_quantifiers"]


def test_active_autopilot_immutability_scope_lock_and_console_repl(tmp_path: Path) -> None:
    home = tmp_path / "home"
    scratch = tmp_path / "scratch"
    home.mkdir()
    scratch.mkdir()
    ledger = FoundryLedger(
        db_path=home / ".foundry" / "state" / "ledger.sqlite",
        events_dir=scratch / "foundry" / "events",
        snapshot_dir=home / ".foundry" / "state" / "snapshots",
    )

    # Project 1: Management Science observational study (with Related Work mentioning prior RCTs + archive legacy folder)
    ms_dir = tmp_path / "ms_study"
    (ms_dir / "paper").mkdir(parents=True)
    (ms_dir / "archive").mkdir(parents=True)
    (ms_dir / "README.md").write_text(
        "# MS Repro\nRun `python run_all.py` on 2 CPU cores (~5 minutes) for Figure 1 and Table 1.\n",
        encoding="utf-8",
    )
    (ms_dir / "LICENSE").write_text("MIT\n", encoding="utf-8")
    (ms_dir / "requirements.txt").write_text("numpy==1.26.4\n", encoding="utf-8")
    (ms_dir / "run_all.py").write_text("if __name__ == '__main__':\n    print('ok')\n", encoding="utf-8")
    (ms_dir / "archive" / "legacy_v1_final.py").write_text("OLD = '/scratch/fixture.csv'\n", encoding="utf-8")
    (ms_dir / "paper" / "main.tex").write_text(
        r"""\documentclass{article}
\begin{document}
\begin{abstract}
Hospital waiting times exhibit wide dispersion across 2,500 regional clinics. This dispersion stems from heterogeneous triage staffing schedules across shifts. We introduce variance-adjusted panel estimators to stabilize throughput rankings. Empirical validation improves out-of-sample forecast accuracy by 18.4 percent.
\end{abstract}
\section{Introduction}
Unlike prior randomized controlled trials \citep{smith2020}, we analyze archival administrative panel records across regional clinics.
\section{Related Work}
Prior work conducted a field experiment and randomized controlled trial \citep{smith2020}.
\section{Empirical Analysis}
Using observational data, we estimate associative relationships with clinic fixed effects while noting potential unobserved confounding.
\section{Conclusion}
We summarize boundary conditions and implications for healthcare operations.
\end{document}
""",
        encoding="utf-8",
    )
    (ms_dir / "paper" / "refs.bib").write_text(
        "@article{smith2020,\n  author={Smith, John},\n  title={Prior Trial},\n  journal={Management Science},\n  year={2020},\n  doi={10.1287/mnsc.2020.0001}\n}\n",
        encoding="utf-8",
    )

    # Project 2: Camera-ready layout-locked project (`scope="layout_only"`)
    lay_dir = tmp_path / "layout_locked_proj"
    (lay_dir / "paper").mkdir(parents=True)
    (lay_dir / "paper" / "main.tex").write_text(
        r"\documentclass{article}\begin{document}\section{Introduction}Stochastic optimization analysis.\section{Conclusion}Summary.\end{document}",
        encoding="utf-8",
    )

    ms_sha_before = compute_original_tree_digest(ms_dir)
    lay_sha_before = compute_original_tree_digest(lay_dir)

    onboard_project_to_foundry(ledger, ms_dir, venue="Management Science", project_id="ms-obs", scope="full", design="auto")
    onboard_project_to_foundry(ledger, lay_dir, venue="ICML", project_id="camera-ready", scope="layout_only")

    res_ms = execute_project_active_cycle(ledger, "ms-obs", allow_online_peers=False, invoke_agents=False)
    res_lay = execute_project_active_cycle(ledger, "camera-ready", allow_online_peers=False, invoke_agents=False)

    assert res_ms["work_state"] == "CANDIDATE_READY", res_ms
    assert res_ms["must_fix_count"] == 0
    assert res_lay["work_state"] == "SCOPE_LOCKED"

    # Zero original files modified in either project!
    assert compute_original_tree_digest(ms_dir) == ms_sha_before
    assert compute_original_tree_digest(lay_dir) == lay_sha_before
    assert (ms_dir / ".foundry" / "reports" / "workbench.html").is_file()

    # Interactive Console Session end-to-end test
    inputs = iter(
        [
            "/status",
            "/focus ms-obs",
            "/directive ms-obs 检查区域诊所面板的聚类稳健标准误",
            "/structure ms-obs",
            "/math-diet ms-obs",
            "/portal",
            "现在两个项目的真实状态分别是什么？",
            "/quit",
        ]
    )
    outputs: list[str] = []
    rc = run_interactive_console(
        ledger,
        home_dir=home,
        scratch_dir=scratch,
        input_fn=lambda prompt: next(inputs),
        output_fn=outputs.append,
    )
    assert rc == 0
    joined = "\n".join(outputs)
    assert "CANDIDATE_READY" in joined
    assert "SCOPE_LOCKED" in joined
    assert "STANDBY" in joined
    assert (scratch / "foundry" / "portal" / "index.html").is_file()

    # Non-TTY bare `foundry` (`main([])`) must print help and exit 0 without blocking!
    assert cli.main(["--home", str(home), "--scratch", str(scratch)]) == 0


def test_targeted_anti_ai_prose_rules_and_quantitative_safe_harbors(tmp_path: Path) -> None:
    import json
    import subprocess
    import sys

    from paper_arsenal.canon.authority_hierarchy import (
        measure_manuscript_taste_profile,
        verify_monotonic_style_and_taste_ratchet,
    )

    repo_root = Path(__file__).resolve().parents[1]
    audit_script = repo_root / "skills" / "academic-writing" / "scripts" / "audit_manuscript.py"

    # 1. Legitimate quantitative prose (Methods passive, math `functions`, `serves as a baseline`,
    #    statistical `pivotal quantity`, math triples, `-tion` domain nouns, deductive proof conclusion,
    #    and an evidence-bearing closing summary) must produce ZERO findings!
    clean_quant_tex = tmp_path / "clean_quant.tex"
    clean_quant_tex.write_text(
        r"""\documentclass{article}
\newtheorem{theorem}{Theorem}
\newenvironment{proof}{Proof.}{QED.}
\begin{document}
\section{Methodology and Simulation Design}
Convex loss functions and spline basis functions are evaluated across regularization, concentration, calibration, and identifiability regimes.
The plug-in estimator serves as a baseline, and the studentized ratio is an asymptotically pivotal statistic whose finite-sample distribution approximates a pivotal quantity.
Covariates are drawn independently from a Gaussian design, and bandwidths were selected by five-fold cross-validation across bias, variance, and covariance targets on train, validation, and test splits.
In parallel workers, the routine unlocks the mutex after updating shared weights.

\begin{theorem}
Suppose $n \ge 50$. Then the error is $O(n^{-1/2})$.
\end{theorem}
\begin{proof}
We split the proof into two steps. First we bound the empirical fluctuation term. Second we control the deterministic approximation error. Overall, these results show that the remainder is $O(n^{-1})$.
\end{proof}

Across 500 replications, empirical coverage stays near the nominal level. Under heavy-tailed noise, interval width grows sublinearly. Overall, these results reduce miscoverage by 14.2 percent relative to least squares.
\end{document}
""",
        encoding="utf-8",
    )
    proc_clean = subprocess.run(
        [sys.executable, str(audit_script), str(clean_quant_tex), "--profile", "snippet", "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    rep_clean = json.loads(proc_clean.stdout)
    flagged_ids_clean = [f["rule_id"] for f in rep_clean["findings"]]
    assert "AW201" not in flagged_ids_clean, rep_clean["findings"]
    assert "AW211" not in flagged_ids_clean, rep_clean["findings"]
    assert "AW212" not in flagged_ids_clean, rep_clean["findings"]

    # Also verify `authority_hierarchy` counts 0 AI clichés on statistical `pivotal statistic/quantity`!
    prof_clean = measure_manuscript_taste_profile(clean_quant_tex.read_text(encoding="utf-8"))
    assert prof_clean["ai_cliche_words"] == 0, prof_clean

    # 2. Promotional copula-avoiding verbs, hollow light-verb wrappers, and content-free paragraph-tail recaps ARE caught!
    slop_tex = tmp_path / "slop_quant.tex"
    slop_tex.write_text(
        r"""\documentclass{article}
\begin{document}
\section{Experiments}
Our benchmark boasts large-scale diversity and stands as a unified framework that harnesses adaptive weighting and serves as a cornerstone for inference.
To conduct an investigation of tail drift, we make use of synthetic streams due to the fact that real labels arrive late.
Taken together, these findings confirm that our approach achieves superior stability across settings.
\end{document}
""",
        encoding="utf-8",
    )
    proc_slop = subprocess.run(
        [sys.executable, str(audit_script), str(slop_tex), "--profile", "snippet", "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    rep_slop = json.loads(proc_slop.stdout)
    by_rule: dict[str, list[str]] = {}
    for f in rep_slop["findings"]:
        by_rule.setdefault(f["rule_id"], []).append(f["match"].lower())

    assert "AW201" in by_rule, rep_slop["findings"]
    for expected_promo in ("boasts", "stands as a", "harnesses", "serves as a cornerstone"):
        assert any(expected_promo in m for m in by_rule["AW201"]), (expected_promo, by_rule["AW201"])

    assert "AW211" in by_rule, rep_slop["findings"]
    for expected_wrap in ("conduct an investigation of", "make use of", "due to the fact that"):
        assert any(expected_wrap in m for m in by_rule["AW211"]), (expected_wrap, by_rule["AW211"])

    assert "AW212" in by_rule, rep_slop["findings"]
    assert any("taken together, these findings confirm" in m for m in by_rule["AW212"]), by_rule["AW212"]

    # Authority T0 ratchet blocks injecting `boasts` / `stands as a` / `harnesses` during candidate revision!
    ratchet = verify_monotonic_style_and_taste_ratchet(
        clean_quant_tex.read_text(encoding="utf-8"),
        slop_tex.read_text(encoding="utf-8"),
        venue="JASA",
    )
    assert ratchet["passed"] is False
    assert any(v["rule_id"] == "T0-NO-AI-CLICHE-WORDS" for v in ratchet["violations"])

