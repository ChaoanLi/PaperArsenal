from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

from paper_arsenal.autopilot import engine
from paper_arsenal.autopilot.worktree import compute_original_tree_digest
from paper_arsenal.cli import main as arsenal_main
from paper_arsenal.gates import GateResult
from paper_arsenal.ledger.store import FoundryLedger
from paper_arsenal.scholar.vault import ScholarVault


REPO_ROOT = Path(__file__).resolve().parents[1]


def _minimal_pdf_bytes(text_body: str) -> bytes:
    """Build a valid minimal text-selectable PDF binary with zero third-party packages."""
    escaped = text_body.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 11 Tf 36 740 Td ({escaped}) Tj ET".encode("latin-1", errors="ignore")
    parts = [
        b"%PDF-1.4\n",
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >> endobj\n",
        f"4 0 obj << /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"\nendstream\nendobj\n",
        b"trailer << /Root 1 0 R >>\n%%EOF\n",
    ]
    return b"".join(parts)


def test_pypa_src_layout_singleton_alias_and_zero_gurobi() -> None:
    assert (REPO_ROOT / "src" / "paper_arsenal" / "__init__.py").is_file()
    assert not (REPO_ROOT / "foundry").exists()
    assert not (REPO_ROOT / "handbook").exists()
    assert (REPO_ROOT / "docs" / "SUPERVISOR_PLAYBOOK.md").is_file()

    # Legacy round/version-numbered test filenames must not exist
    test_names = {p.name for p in (REPO_ROOT / "tests").glob("test_*.py")}
    for legacy in (
        "test_round11_full_closure.py",
        "test_v02_full_contract_and_subsystems.py",
        "test_v100_all_in_one.py",
        "test_v110_closed_loop_autonomy.py",
    ):
        assert legacy not in test_names

    # `foundry.*` backward-compatibility shim must resolve to the exact same singleton module objects as `paper_arsenal.*`
    import foundry.autopilot.engine as f_eng
    import foundry.gates as f_gates
    import paper_arsenal.autopilot.engine as pa_eng
    import paper_arsenal.gates as pa_gates

    assert f_eng is pa_eng
    assert f_gates.GateResult is pa_gates.GateResult
    assert sys.modules["foundry.autopilot.engine"] is sys.modules["paper_arsenal.autopilot.engine"]

    # Zero Gurobi references anywhere in source, docs, or skills
    for root_sub in ("src", "docs", "skills", "README.md", "README.zh-CN.md"):
        target = REPO_ROOT / root_sub
        files = [target] if target.is_file() else sorted(target.rglob("*"))
        for fp in files:
            if not fp.is_file() or any(pt in {"__pycache__", ".pytest_cache"} for pt in fp.parts):
                continue
            txt = fp.read_text(encoding="utf-8", errors="ignore")
            assert "gurobi" not in txt.lower(), f"Residual Gurobi reference in {fp.relative_to(REPO_ROOT)}"


def test_non_blocking_paywall_and_zero_rename_pdf_inbox_matching(tmp_path: Path, capsys) -> None:
    proj = tmp_path / "paper_proj"
    (proj / "paper").mkdir(parents=True)
    bib_txt = (
        "@article{tibshirani1996,\n"
        "  author = {Tibshirani, Robert},\n"
        "  title = {Regression Shrinkage and Selection via the Lasso},\n"
        "  journal = {Journal of the Royal Statistical Society Series B},\n"
        "  year = {1996},\n"
        "  doi = {10.1111/j.2517-6161.1996.tb02080.x}\n"
        "}\n"
        "@article{hall1992bootstrap,\n"
        "  author = {Hall, Peter},\n"
        "  title = {Effect of Skewness on Coverage Accuracy of Bootstrap Confidence Intervals},\n"
        "  journal = {Journal of the Royal Statistical Society},\n"
        "  year = {1992}\n"
        "}\n"
    )
    (proj / "paper" / "refs.bib").write_text(bib_txt, encoding="utf-8")
    (proj / "paper" / "main.tex").write_text(
        "\\documentclass{article}\n\\begin{document}\n\\section{Intro}\n"
        "Conformal shrinkage builds on \\citet{tibshirani1996} and \\citet{hall1992bootstrap}.\n"
        "\\end{document}\n",
        encoding="utf-8",
    )

    baseline_digest = compute_original_tree_digest(proj)
    vault = ScholarVault(proj / ".foundry" / "vault")

    # 1. Paywalled works default to non-blocking `PROVISIONAL_METADATA` (`PASS`) during drafting
    g1 = vault.mark_provisional_paywalled("tibshirani1996", "10.1111/j.2517-6161.1996.tb02080.x", project_dir=proj)
    g2 = vault.mark_provisional_paywalled("hall1992bootstrap", "hall1992bootstrap", project_dir=proj)
    assert g1.status == "PASS" and g2.status == "PASS"
    assert vault.audit_release_coverage(["tibshirani1996", "hall1992bootstrap"], strict_submission=False).status == "PASS"
    # Final `--strict-submission` still reminds the author until PDFs are dropped
    assert vault.audit_release_coverage(["tibshirani1996", "hall1992bootstrap"], strict_submission=True).status == "BLOCKED"

    # 2. Author drags messy publisher-named PDFs into `pdf_inbox/` WITHOUT renaming them
    inbox = proj / "pdf_inbox"
    inbox.mkdir(exist_ok=True)
    (inbox / "1-s2.0-S251761619602080X-main.pdf").write_bytes(
        _minimal_pdf_bytes(
            "DOI: 10.1111/j.2517-6161.1996.tb02080.x. Regression Shrinkage and Selection via the Lasso. "
            "We propose a new method for estimation in linear models minimizing residual sum of squares."
        )
    )
    (inbox / "Downloaded_JSTOR_Scan_9981.pdf").write_bytes(
        _minimal_pdf_bytes(
            "Effect of Skewness on Coverage Accuracy of Bootstrap Confidence Intervals by Peter Hall (1992). "
            "Edgeworth expansion establishes skewness-adjusted Studentized bootstrap coverage accuracy."
        )
    )
    # Dropping PDFs into `pdf_inbox/` must NEVER alter original manuscript tree SHA-256!
    assert compute_original_tree_digest(proj) == baseline_digest

    rc = arsenal_main(
        [
            "--home",
            str(tmp_path / "home"),
            "--scratch",
            str(tmp_path / "scratch"),
            "cite",
            "ingest-inbox",
            "--project-dir",
            str(proj),
        ]
    )
    assert rc == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["ingested_count"] == 2
    matched_keys = {r["cite_key"] for r in rep["ingested"]}
    assert matched_keys == {"tibshirani1996", "hall1992bootstrap"}
    assert vault.audit_release_coverage(["tibshirani1996", "hall1992bootstrap"], strict_submission=True).status == "PASS"


def test_autopilot_lean4_require_mode_blocks_sorry_and_promotes_verified_proof(tmp_path: Path, monkeypatch) -> None:
    proj = tmp_path / "lean_auto_proj"
    (proj / "paper").mkdir(parents=True)
    (proj / "paper" / "main.tex").write_text(
        "\\documentclass{article}\n\\begin{document}\n\\section{Introduction}\n"
        "Finite-sample error decays smoothly across regimes.\n"
        "\\section{Theory}\n"
        "\\begin{theorem}\\label{thm:rate}\n"
        "For all $n \\ge 1$, the estimation risk satisfies $R_n \\le C / n$.\n"
        "\\end{theorem}\n"
        "\\section{Conclusion}\nFinite-sample error decays smoothly.\n\\end{document}\n",
        encoding="utf-8",
    )
    ledger = FoundryLedger(tmp_path / "home/.foundry/state/ledger.sqlite", tmp_path / "scratch/events")
    engine.onboard_project_to_foundry(ledger, proj, venue="JASA", project_id="lean-auto")
    ledger.queue_directive("lean-auto", "Tighten the discussion of Theorem 1 and supply its Lean 4 proof.")

    attempt = {"n": 0}

    def mock_verify_lean(lean_fp: Path, theorem_names=None, approved_megatheorems=None):
        txt = lean_fp.read_text(encoding="utf-8")
        if "sorry" in txt:
            return GateResult("lean4_axioms", "FAIL", summary="sorryAx present")
        return GateResult("lean4_axioms", "PASS", summary="0 sorryAx verified", evidence={"verified_theorems": {"thm_rate": []}})

    monkeypatch.setattr("paper_arsenal.formal.lean_bridge.verify_lean4_file", mock_verify_lean)

    def executor(vendor: str, prompt: str, wt: Path):
        attempt["n"] += 1
        assert "LEAN 4 FORMAL VERIFICATION MANDATE" in prompt
        # Scaffolded `formal/PaperProofs.lean` was created automatically before executor ran!
        lean_fp = wt / "formal" / "PaperProofs.lean"
        assert lean_fp.is_file()
        tex_p = wt / "paper" / "main.tex"
        tex_p.write_text(tex_p.read_text(encoding="utf-8").replace("smoothly across regimes.", "at the parametric rate across regimes."), encoding="utf-8")
        if attempt["n"] == 1:
            # Attempt 1 leaves `sorry` in `PaperProofs.lean` -> MUST be blocked by Hard Lean 4 Gate!
            return GateResult(vendor, "PASS", evidence={"output": "{}"})
        # Attempt 2 discharges `sorry` with an aligned non-reflexive Lean 4 proof
        lean_fp.write_text(
            "theorem thm_rate (n : Nat) (R_n C : Nat) (h_bound : R_n * n <= C) : R_n * n <= C + 1 := by\n"
            "  exact Nat.le_succ_of_le h_bound\n"
            "#print axioms thm_rate\n",
            encoding="utf-8",
        )
        return GateResult(vendor, "PASS", evidence={"output": "{}"})

    def judge(vendor: str, prompt: str, sandbox: Path):
        ver_b = prompt.split("\n<UNTRUSTED_VERSION_B>\n", 1)[1].split("\n</UNTRUSTED_VERSION_B>", 1)[0]
        winner = "B" if "parametric rate" in ver_b else "A"
        return GateResult(vendor, "PASS", evidence={"output": json.dumps({"winner": winner, "status": "APPROVE"})})

    budget = engine.ClosedLoopBudget(max_cycles=1, lean_mode="require")
    step1 = engine.execute_single_closed_loop_step(
        ledger,
        "lean-auto",
        budget=budget,
        executor_invoke_fn=executor,
        agent_invoke_fn=judge,
        available_roles_override=["astra", "carbon", "opus"],
    )
    assert step1["promoted"] is False and "Lean 4" in step1["reason"]

    step2 = engine.execute_single_closed_loop_step(
        ledger,
        "lean-auto",
        budget=budget,
        executor_invoke_fn=executor,
        agent_invoke_fn=judge,
        available_roles_override=["astra", "carbon", "opus"],
    )
    assert step2["promoted"] is True


def test_native_git_branch_commits_promotions_without_touching_main(tmp_path: Path, capsys) -> None:
    proj = tmp_path / "git_branch_proj"
    (proj / "paper").mkdir(parents=True)
    orig_tex = "\\documentclass{article}\n\\begin{document}\n\\section{Theory}\nInitial baseline argument.\n\\end{document}\n"
    (proj / "paper" / "main.tex").write_text(orig_tex, encoding="utf-8")

    subprocess.run(["git", "init", "-b", "main"], cwd=proj, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test Author"], cwd=proj, check=True)
    subprocess.run(["git", "config", "user.email", "author@example.org"], cwd=proj, check=True)
    subprocess.run(["git", "add", "paper/main.tex"], cwd=proj, check=True)
    subprocess.run(["git", "commit", "-m", "init: baseline manuscript"], cwd=proj, check=True, capture_output=True)

    ledger = FoundryLedger(tmp_path / "home/.foundry/state/ledger.sqlite", tmp_path / "scratch/events")
    engine.onboard_project_to_foundry(ledger, proj, venue="JASA", project_id="branch-demo")
    ledger.queue_directive("branch-demo", "Clarify the baseline argument.")

    def executor(vendor: str, prompt: str, wt: Path):
        p = wt / "paper" / "main.tex"
        p.write_text(p.read_text(encoding="utf-8").replace("Initial baseline argument.", "Sharpened minimax risk decomposition."), encoding="utf-8")
        return GateResult(vendor, "PASS", evidence={"output": "{}"})

    def judge(vendor: str, prompt: str, sandbox: Path):
        ver_b = prompt.split("\n<UNTRUSTED_VERSION_B>\n", 1)[1].split("\n</UNTRUSTED_VERSION_B>", 1)[0]
        winner = "B" if "Sharpened minimax" in ver_b else "A"
        return GateResult(vendor, "PASS", evidence={"output": json.dumps({"winner": winner, "status": "APPROVE"})})

    step = engine.execute_single_closed_loop_step(
        ledger,
        "branch-demo",
        executor_invoke_fn=executor,
        agent_invoke_fn=judge,
        available_roles_override=["astra", "carbon", "opus"],
    )
    assert step["promoted"] is True

    # 1. `main` working tree is 100% untouched!
    assert (proj / "paper" / "main.tex").read_text(encoding="utf-8") == orig_tex
    cur_br = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=proj, capture_output=True, text=True, check=True).stdout.strip()
    assert cur_br == "main"

    # 2. Native Git branch `arsenal/branch-demo` exists in `proj/.git` with real diff against `main`!
    diff_out = subprocess.run(
        ["git", "diff", "main..arsenal/branch-demo", "--", "paper/main.tex"],
        cwd=proj,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "+Sharpened minimax risk decomposition." in diff_out

    # 3. `arsenal git branch --worktree` checks out a live external Git worktree cleanly
    wt_ext = tmp_path / "branch_demo_wt"
    rc = arsenal_main(
        [
            "--home",
            str(tmp_path / "home"),
            "--scratch",
            str(tmp_path / "scratch"),
            "git",
            "branch",
            str(proj),
            "--name",
            "arsenal/branch-demo",
            "--worktree",
            str(wt_ext),
        ]
    )
    assert rc == 0
    capsys.readouterr()
    assert "Sharpened minimax risk decomposition." in (wt_ext / "paper" / "main.tex").read_text(encoding="utf-8")


def test_readme_demo_terminal_output_is_verbatim_reproducible(tmp_path: Path, capsys) -> None:
    rc = arsenal_main(["--home", str(tmp_path / "h"), "--scratch", str(tmp_path / "s"), "check", "--demo"])
    assert rc == 2
    stdout = capsys.readouterr().out
    readme_txt = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    for snippet in (
        "Manuscript  : paper/main.tex  |  Venue: JASA",
        "[number_provenance] [CONTRADICTED] tab1_ols_heavy",
        "[number_provenance] [CONTRADICTED] tab1_huber_clean",
        "[number_provenance] [CONTRADICTED] tab1_trimmed_clean",
        "[broken_reference] [AW903]",
    ):
        assert snippet in stdout
        assert snippet in readme_txt
