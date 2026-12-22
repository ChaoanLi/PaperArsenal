from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import threading
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

import pytest

from arsenal.cli import main as arsenal_main
from paper_arsenal import __version__
from paper_arsenal.align import (
    build_socratic_interview_questions,
    discover_environment_and_workspace,
    run_interactive_alignment_wizard,
)
from paper_arsenal.autopilot.worktree import RESULTS_TSV_HEADER, compute_original_tree_digest
from paper_arsenal.console.repl import FoundryConsoleSession
from paper_arsenal.ledger.store import FoundryLedger
from paper_arsenal.serve import compute_default_user_port, create_dashboard_http_server
from paper_arsenal.tui import build_dashboard_snapshot, render_sparkline, render_tui_frame


REPO_ROOT = Path(__file__).resolve().parents[1]


def test_socratic_align_discovery_and_contract(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    home = tmp_path / "home"
    scratch = tmp_path / "scratch"
    ws = tmp_path / "lab_workspace"
    p1 = ws / "conformal-band"
    (p1 / "paper").mkdir(parents=True)
    (p1 / "data" / "raw").mkdir(parents=True)
    (p1 / "paper" / "main.tex").write_text(
        r"""\documentclass{article}
\title{Distribution-Free Studentized Confidence Bands}
\begin{document}
\section{Introduction}
JASA_template setup.
\section{Methodology}
Method details.
\section{Theory}
Theorem proof.
\section{Experiments}
Simulation table.
\section{Discussion}
Closing synthesis.
\end{document}
""",
        encoding="utf-8",
    )

    sha_before = compute_original_tree_digest(p1)

    # 1. Read-only discovery probe via `arsenal align --discover`
    rc = arsenal_main(["--home", str(home), "--scratch", str(scratch), "align", "--dir", str(ws), "--discover", "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    disc = payload["discovery"]
    questions = payload["socratic_questions"]
    assert disc["schema_version"] == "arsenal.discovery/2.1"
    assert len(disc["discovered_projects"]) == 1
    assert disc["discovered_projects"][0]["inferred_venue"] == "JASA"
    assert disc["discovered_projects"][0]["inferred_stage"] == "pre_submit_overhaul"
    assert len(questions) == 5
    assert len(build_socratic_interview_questions(disc)) == 5

    # 2. Persist alignment contract via `--answers-json`
    answers = {
        "autonomy_tier": "copilot",
        "immediate_goal": "Calibrate against 10 JASA peer TeX sources and verify Table 1 coverage.",
    }
    rc2 = arsenal_main(
        [
            "--home",
            str(home),
            "--scratch",
            str(scratch),
            "align",
            "--dir",
            str(ws),
            "--answers-json",
            json.dumps(answers),
        ]
    )
    assert rc2 == 0
    aligned_res = json.loads(capsys.readouterr().out)
    assert aligned_res["autonomy_tier"] == "copilot"
    assert aligned_res["aligned_projects_count"] == 1
    assert Path(aligned_res["alignment_md"]).is_file()
    assert Path(aligned_res["alignment_json"]).is_file()
    assert "G1_ORIGINAL_TREE_IMMUTABILITY" in Path(aligned_res["alignment_md"]).read_text(encoding="utf-8")

    # 3. Interactive wizard fallback with default [Enter] answers preserves original project files 100%
    ledger = FoundryLedger(
        db_path=home / ".foundry" / "state" / "ledger.sqlite",
        events_dir=scratch / "foundry" / "events",
        snapshot_dir=home / ".foundry" / "state" / "snapshots",
    )
    wiz_out: list[str] = []
    wiz_res = run_interactive_alignment_wizard(
        p1,
        ledger=ledger,
        input_fn=lambda _prompt: "",
        output_fn=wiz_out.append,
    )
    assert wiz_res["autonomy_tier"] == "advise"
    assert compute_original_tree_digest(p1) == sha_before


def test_terminal_tui_and_watch_observability(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # Verify version and --help `%` safety on all new commands
    with pytest.raises(SystemExit) as v_exit:
        arsenal_main(["--version"])
    assert v_exit.value.code == 0
    assert f"PaperArsenal {__version__}" in capsys.readouterr().out

    for subcmd in (["align"], ["top"], ["watch"], ["serve"]):
        with pytest.raises(SystemExit) as h_exit:
            arsenal_main([*subcmd, "--help"])
        assert h_exit.value.code == 0
        h_out = capsys.readouterr().out
        assert "%%" not in h_out

    assert render_sparkline([6.0, 6.8, 7.5, 8.6], ascii_only=False) == "▁▃▅█"
    assert render_sparkline([6.0, 6.8, 7.5, 8.6], ascii_only=True) == ".-=@"

    home = tmp_path / "home"
    scratch = tmp_path / "scratch"
    proj = tmp_path / "demo_icml"
    (proj / "paper").mkdir(parents=True)
    (proj / "paper" / "main.tex").write_text(
        r"\documentclass{article}\begin{document}\section{Introduction}Hello.\section{Conclusion}Bye.\end{document}",
        encoding="utf-8",
    )
    assert arsenal_main(["--home", str(home), "--scratch", str(scratch), "register", str(proj), "--venue", "ICML", "--id", "demo-icml"]) == 0
    capsys.readouterr()

    # Seed results.tsv, REVIEW_STATE.json, and diff so all 5 tabs render rich live content
    f_dir = proj / ".foundry"
    (f_dir / "results.tsv").write_text(
        RESULTS_TSV_HEADER
        + "a104f9c\tep-001\tseed_v0\t2\t6.2\tseed\tInitial baseline\n"
        + "d38a77b\tep-002\tfix_intro\t0\t8.1\tkeep\tPromoted after swapped blind win\n",
        encoding="utf-8",
    )
    (f_dir / "REVIEW_STATE.json").write_text(
        json.dumps(
            {
                "round": 2,
                "scores": [6.2, 8.1],
                "weaknesses": [{"id": "W1", "severity": "major", "status": "RESOLVED", "summary": "Clarified finite-sample denominator"}],
            }
        ),
        encoding="utf-8",
    )
    (f_dir / "candidates").mkdir(parents=True, exist_ok=True)
    (f_dir / "candidates" / "v0_to_incumbent.diff").write_text(
        "--- a/paper/main.tex\n+++ b/paper/main.tex\n@@ -1,2 +1,2 @@\n-Old line\n+New verified line\n",
        encoding="utf-8",
    )

    for tab_num, expected_snippet in (
        (1, "demo-icml"),
        (2, "d38a77b"),
        (3, "W1"),
        (4, "+New verified line"),
        (5, "Slurm Available"),
    ):
        rc = arsenal_main(["--home", str(home), "--scratch", str(scratch), "top", "--once", "--tab", str(tab_num)])
        assert rc == 0
        frame = capsys.readouterr().out
        assert "PAPERARSENAL" in frame
        assert expected_snippet in frame

    rc_ascii = arsenal_main(["--home", str(home), "--scratch", str(scratch), "top", "--once", "--ascii", "--no-color"])
    assert rc_ascii == 0
    ascii_out = capsys.readouterr().out
    assert "\x1b[" not in ascii_out

    rc_watch = arsenal_main(["--home", str(home), "--scratch", str(scratch), "watch", "--once"])
    assert rc_watch == 0
    assert "demo-icml" in capsys.readouterr().out

    # Verify _resolve_roots without --scratch defaults inside writable `home / .arsenal / scratch` (not admin-locked `C:\Users`)
    rc_no_scratch = arsenal_main(["--home", str(home), "top", "--once", "--no-color", "--ascii"])
    assert rc_no_scratch == 0
    assert "PAPERARSENAL" in capsys.readouterr().out

    # Console REPL `/top` and `/align` slash commands
    ledger = FoundryLedger(
        db_path=home / ".foundry" / "state" / "ledger.sqlite",
        events_dir=scratch / "foundry" / "events",
        snapshot_dir=home / ".foundry" / "state" / "snapshots",
    )
    sess = FoundryConsoleSession(ledger, home_dir=home, scratch_dir=scratch)
    assert "PaperArsenal" in sess.render_banner()
    cont, top_txt = sess.handle_line("/top 2")
    assert cont is True and "d38a77b" in top_txt
    snap = build_dashboard_snapshot(ledger, home, scratch)
    assert render_tui_frame(snap, active_tab=2, color=True)


def test_token_protected_loopback_serve_bridge(tmp_path: Path) -> None:
    home = tmp_path / "home"
    scratch = tmp_path / "scratch"
    ledger = FoundryLedger(
        db_path=home / ".foundry" / "state" / "ledger.sqlite",
        events_dir=scratch / "foundry" / "events",
        snapshot_dir=home / ".foundry" / "state" / "snapshots",
    )

    p_port = compute_default_user_port("researcher_alpha")
    assert 8700 <= p_port < 8950

    # Refuses non-loopback without allow_lan and refuses short tokens
    with pytest.raises(ValueError):
        create_dashboard_http_server(ledger, home, scratch, host="0.0.0.0", port=0)
    with pytest.raises(ValueError):
        create_dashboard_http_server(ledger, home, scratch, host="127.0.0.1", port=0, token="short")

    httpd, url_with_token, token = create_dashboard_http_server(ledger, home, scratch, host="127.0.0.1", port=0)
    bound_port = int(httpd.server_address[1])
    base_url = f"http://127.0.0.1:{bound_port}"
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    try:
        # 1. Unauthenticated access MUST be rejected with 403 Forbidden (critical on multi-user HPC login nodes!)
        for path in ("/", "/api/state", "/healthz"):
            with pytest.raises(urllib.error.HTTPError) as err:
                urllib.request.urlopen(f"{base_url}{path}", timeout=5)
            assert err.value.code == 403

        # 2. Valid ?token=... serves HTML and sets HttpOnly; SameSite=Strict session cookie
        with urllib.request.urlopen(url_with_token, timeout=5) as resp:
            assert resp.status == 200
            html = resp.read().decode("utf-8")
            cookie_hdr = resp.headers.get("Set-Cookie") or ""
            assert "PAPERARSENAL" in html
            assert "HttpOnly" in cookie_hdr and "SameSite=Strict" in cookie_hdr

        # 3. Session cookie authenticates /api/state without repeating token in query string
        req = urllib.request.Request(f"{base_url}/api/state", headers={"Cookie": f"arsenal_session={token}"})
        with urllib.request.urlopen(req, timeout=5) as api_resp:
            assert api_resp.status == 200
            state = json.loads(api_resp.read().decode("utf-8"))
            assert state["schema_version"] == "arsenal.dashboard/2.1"
            assert state["chain_integrity_ok"] is True
    finally:
        httpd.shutdown()
        httpd.server_close()
        th.join(timeout=3)


def test_flagship_docs_assets_and_relative_links() -> None:
    en_svgs = (
        "docs/assets/hero-light.svg",
        "docs/assets/hero-dark.svg",
        "docs/assets/arsenal-top-preview.svg",
        "docs/assets/arsenal-top-preview-dark.svg",
    )
    all_svgs = en_svgs + (
        "docs/assets/logo-mark.svg",
        "docs/assets/hero-zh-light.svg",
        "docs/assets/hero-zh-dark.svg",
        "docs/assets/arsenal-top-preview-zh.svg",
        "docs/assets/arsenal-top-preview-zh-dark.svg",
    )
    for svg_rel in all_svgs:
        svg_fp = REPO_ROOT / svg_rel
        assert svg_fp.is_file(), f"Missing SVG asset: {svg_rel}"
        svg_txt = svg_fp.read_text(encoding="utf-8")
        root = ET.fromstring(svg_txt)
        assert root.tag.endswith("svg")
        if svg_rel in en_svgs:
            assert not re.search(r"[\u4e00-\u9fff]", svg_txt), f"CJK character leaked into English SVG: {svg_rel}"

    pages_html = (REPO_ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    assert "PaperArsenal" in pages_html
    assert "AGENT_GUIDE.md" in pages_html
    js_m = re.search(r"<script>([\s\S]*?)</script>", pages_html)
    assert js_m is not None
    from paper_arsenal.serve import _render_live_web_app_html

    serve_html = _render_live_web_app_html("en")
    serve_js_m = re.search(r"<script>([\s\S]*?)</script>", serve_html)
    assert serve_js_m is not None

    import shutil as _sh
    import subprocess as _sp
    import tempfile as _tf

    node_exe = _sh.which("node")
    if node_exe:
        with _tf.TemporaryDirectory() as _td:
            for name, code in (("index_check.js", js_m.group(1)), ("serve_check.js", serve_js_m.group(1))):
                _js_p = Path(_td) / name
                _js_p.write_text(code, encoding="utf-8")
                _pr = _sp.run([node_exe, "--check", str(_js_p)], capture_output=True, text=True, check=False)
                assert _pr.returncode == 0, f"{name}: {_pr.stderr}"

    md_link_re = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")
    awkward_tone = re.compile(r"发给导师|老板|\bprofessor\b", re.IGNORECASE)
    for doc_rel in ("README.md", "README.zh-CN.md", "AGENT_GUIDE.md", "CLAUDE.md", "docs/CLI_REFERENCE.md", "docs/index.html"):
        doc_fp = REPO_ROOT / doc_rel
        assert doc_fp.is_file(), f"Missing doc: {doc_rel}"
        txt = doc_fp.read_text(encoding="utf-8")
        assert not awkward_tone.search(txt), f"Awkward hierarchy phrasing found in {doc_rel}"
        if doc_rel.endswith(".html"):
            continue
        for m in md_link_re.finditer(txt):
            target = m.group(1)
            if target.startswith(("http://", "https://", "mailto:")):
                continue
            resolved = (doc_fp.parent / target).resolve()
            assert resolved.exists(), f"Broken relative link `{target}` in {doc_rel}"


def test_zero_flag_check_register_and_cli_reference_parity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import shlex
    from paper_arsenal.cli import build_parser

    # 1. Every `arsenal ...` command example in docs/CLI_REFERENCE.md must parse cleanly!
    parser = build_parser()
    cli_ref = (REPO_ROOT / "docs" / "CLI_REFERENCE.md").read_text(encoding="utf-8")
    checked_cmds = 0
    for raw_ln in cli_ref.splitlines():
        ln = raw_ln.strip()
        if not ln.startswith("arsenal "):
            continue
        cmd_part = ln.split("#", 1)[0].strip()
        tokens = shlex.split(cmd_part)[1:]
        if not tokens:
            continue
        ns = parser.parse_args(tokens)
        assert ns.cmd is not None
        checked_cmds += 1
    assert checked_cmds >= 20

    # 2. Zero-flag `arsenal check` and `arsenal register` inside a paper folder auto-infer venue & print human scorecard
    home = tmp_path / "home"
    scratch = tmp_path / "scratch"
    p_dir = tmp_path / "auto_jasa_paper"
    (p_dir / "paper").mkdir(parents=True)
    (p_dir / "paper" / "main.tex").write_text(
        r"""\documentclass{article}
\begin{document}
\section{Introduction}
Journal of the American Statistical Association setup with clean flowing prose.
\section{Methodology}
Estimator construction and variance analysis.
\section{Simulation Study}
Empirical coverage across 200 replications.
\section{Conclusion}
Summary and limitations of the method.
\end{document}
""",
        encoding="utf-8",
    )
    sha_before = compute_original_tree_digest(p_dir)
    monkeypatch.chdir(p_dir)

    # Empty `arsenal top --once` detects the manuscript in current working directory before registration!
    assert arsenal_main(["--home", str(home), "--scratch", str(scratch), "top", "--once", "--no-color", "--ascii"]) == 0
    empty_top = capsys.readouterr().out
    assert "paper/main.tex" in empty_top and "JASA" in empty_top

    # Zero-flag `arsenal check` (no path, no --venue) auto-infers JASA and prints human scorecard + Top Blockers
    rc_chk = arsenal_main(["--home", str(home), "--scratch", str(scratch), "check"])
    assert rc_chk in {0, 2}
    chk_out = capsys.readouterr().out
    assert "Manuscript Audit" in chk_out
    assert "Venue: JASA" in chk_out
    assert "workbench.html" in chk_out
    assert compute_original_tree_digest(p_dir) == sha_before

    # Zero-flag `arsenal register` (no path, no --venue) auto-infers JASA
    rc_reg = arsenal_main(["--home", str(home), "--scratch", str(scratch), "register"])
    assert rc_reg == 0
    reg_payload = json.loads(capsys.readouterr().out)
    assert reg_payload["venue"] == "JASA"
    assert compute_original_tree_digest(p_dir) == sha_before


def test_progress_p_accept_milestones_and_strict_lang_isolation(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    home = tmp_path / "home"
    scratch = tmp_path / "scratch"
    p_dir = tmp_path / "jasa_prog_proj"
    p_dir.mkdir(parents=True)
    (p_dir / "main.tex").write_text(
        "\\documentclass{article}\n\\begin{document}\n\\section{Introduction}\nClean prose.\n\\end{document}\n",
        encoding="utf-8",
    )

    assert (
        arsenal_main(
            [
                "--home",
                str(home),
                "--scratch",
                str(scratch),
                "register",
                str(p_dir),
                "--project-id",
                "jasa-band",
                "--venue",
                "JASA",
            ]
        )
        == 0
    )
    capsys.readouterr()

    f_dir = p_dir / ".foundry"
    f_dir.mkdir(parents=True, exist_ok=True)
    (f_dir / "results.tsv").write_text(
        "commit\tepoch\taction\tmust_fix\treview_score\tstatus\tdescription\n"
        "a104f9c\tep-001\tseed_v0_baseline\t4\t6.1\tseed\tImmutable v0 snapshot\n"
        "b72d18e\tep-002\tconsolidate_sections\t2\t7.1\tkeep\tMerged fragmented sections into 6 cohesive sections\n"
        "c94e02a\tep-003\trewrite_abstract_hook\t2\t6.7\tdiscard\tHOLD: rounded 6.34% to 6.4% mismatch\n"
        "d38a77b\tep-004\tfix_rounding_and_hook\t0\t8.2\tkeep\tExact Decimal parity verified; 2/2 swapped blind win\n",
        encoding="utf-8",
    )

    # 1. JSON inspection: v0 -> v1 -> v2 milestones, discarded trial collapsed, Revision score strictly climbs
    assert arsenal_main(["--home", str(home), "--scratch", str(scratch), "progress", "jasa-band", "--json"]) == 0
    prog_json = json.loads(capsys.readouterr().out)
    assert len(prog_json["projects"]) == 1
    pg = prog_json["projects"][0]["progress"]
    assert [m["version"] for m in pg["milestones"]] == ["v0", "v1", "v2"]
    assert pg["discarded_trials_total"] == 1
    series = pg["p_accept_series"]
    assert len(series) == 3 and series[0] < series[1] < series[2]
    assert pg["delta_p_accept_pct"] > 0

    # 2. Strict English isolation: ZERO CJK characters in `--lang en` across progress, history, top, and check
    cjk_re = re.compile(r"[\u4e00-\u9fff]")
    assert arsenal_main(["--home", str(home), "--scratch", str(scratch), "progress", "--lang", "en"]) == 0
    out_prog_en = capsys.readouterr().out
    assert "Revision score" in out_prog_en and "[v2]" in out_prog_en
    assert not cjk_re.search(out_prog_en)

    assert arsenal_main(["--home", str(home), "--scratch", str(scratch), "top", "--once", "--no-color", "--lang", "en"]) == 0
    out_top_en = capsys.readouterr().out
    assert "READINESS" in out_top_en and "REVISION SCORE" in out_top_en
    assert not cjk_re.search(out_top_en)

    # 3. Pure Chinese UX (`--lang zh`) across progress, history, top, check, and console REPL
    assert arsenal_main(["--home", str(home), "--scratch", str(scratch), "progress", "--lang", "zh"]) == 0
    out_prog_zh = capsys.readouterr().out
    assert "投稿完成度" in out_prog_zh and "修订评分" in out_prog_zh and "大版本" in out_prog_zh

    assert arsenal_main(["--home", str(home), "--scratch", str(scratch), "history", "--lang", "zh"]) == 0
    out_hist_zh = capsys.readouterr().out
    assert "[v1]" in out_hist_zh and "[v2]" in out_hist_zh and "1 次" in out_hist_zh

    rc_chk_zh = arsenal_main(["--home", str(home), "--scratch", str(scratch), "check", str(p_dir), "--venue", "JASA", "--lang", "zh"])
    assert rc_chk_zh in {0, 2}
    out_chk_zh = capsys.readouterr().out
    assert "稿件检查" in out_chk_zh and "修订评分" in out_chk_zh

    ledger = FoundryLedger(
        db_path=home / ".foundry" / "state" / "ledger.sqlite",
        events_dir=scratch / "foundry" / "events",
        snapshot_dir=home / ".foundry" / "state" / "snapshots",
    )
    sess = FoundryConsoleSession(ledger, home_dir=home, scratch_dir=scratch, lang="en")
    assert not cjk_re.search(sess.render_banner())
    _, lang_msg = sess.handle_line("/lang zh")
    assert "纯中文" in lang_msg
    _, repl_prog = sess.handle_line("/progress jasa-band")
    assert "投稿完成度" in repl_prog and "[v2]" in repl_prog


def test_lean4_scaffold_git_overleaf_workflow_and_tui_svg_parity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from paper_arsenal.progress import _extract_peer_anchor_metrics
    from paper_arsenal.tui import _cell_width, build_demo_dashboard_snapshot, render_tui_frame, render_tui_frame_to_svg

    # 1. All primary English Markdown docs in repo must have ZERO CJK characters (only README.zh-CN.md is Chinese)
    cjk_re = re.compile(r"[\u4e00-\u9fff]")
    for md_fp in sorted(REPO_ROOT.rglob("*.md")):
        if ".git" in md_fp.parts or md_fp.name == "README.zh-CN.md":
            continue
        assert not cjk_re.search(md_fp.read_text(encoding="utf-8")), f"Stray Chinese characters in English doc: {md_fp}"

    # 2. Committed README terminal SVGs must match real `render_tui_frame()` output verbatim (zero fake mockup drift!)
    expected_en_svg = render_tui_frame_to_svg(
        render_tui_frame(build_demo_dashboard_snapshot("en"), active_tab=2, width=124, height=30, color=True, lang="en"),
        dark=False,
        zh=False,
        top_caption="$ arsenal top --demo --tab 2",
    )
    assert (REPO_ROOT / "docs" / "assets" / "arsenal-top-preview.svg").read_text(encoding="utf-8") == expected_en_svg

    expected_zh_svg = render_tui_frame_to_svg(
        render_tui_frame(build_demo_dashboard_snapshot("zh"), active_tab=2, width=124, height=30, color=True, lang="zh"),
        dark=False,
        zh=True,
        top_caption="$ arsenal top --demo --tab 2 --lang zh",
    )
    assert (REPO_ROOT / "docs" / "assets" / "arsenal-top-preview-zh.svg").read_text(encoding="utf-8") == expected_zh_svg

    # 3. 80-column Chinese terminal responsiveness: zero rows exceeding 80 display cells
    narrow_zh = render_tui_frame(build_demo_dashboard_snapshot("zh"), active_tab=1, width=80, height=26, color=False, lang="zh")
    for ln in narrow_zh.splitlines():
        assert _cell_width(ln) <= 80, f"80-col CJK overflow ({_cell_width(ln)} cells): {ln}"

    # 4. Bundled `pa.positioning/1` nested schema extraction
    cal_p, win_w = _extract_peer_anchor_metrics(
        {
            "schema_version": "pa.positioning/1",
            "standing": {
                "composite_standing": {"peer_win_fraction": 0.85},
                "calibrated_conference_probability": {"p_accept": 0.68},
            },
        }
    )
    assert cal_p == 0.68 and win_w == 0.85

    # 5. Lean 4 scaffolder -> `arsenal check` catches unproved `sorry` -> `arsenal top` & `progress` show unregistered folder live!
    home = tmp_path / "home"
    scratch = tmp_path / "scratch"
    p_dir = tmp_path / "lean_git_paper"
    (p_dir / "paper").mkdir(parents=True)
    tex_fp = p_dir / "paper" / "main.tex"
    tex_fp.write_text(
        r"""\documentclass{article}
\begin{document}
\section{Introduction}
Journal of the American Statistical Association theoretical framework.
\begin{assumption}[Sub-Gaussian Noise]\label{ass:subg}
Errors have variance proxy $\sigma^2$.
\end{assumption}
\begin{theorem}[Finite-Sample Concentration]\label{thm:main}
Under Assumption~\ref{ass:subg}, with probability at least $1 - \delta$, error is at most $2 \sigma \sqrt{\log(2/\delta)/n}$.
\end{theorem}
\begin{proof}
Apply Hoeffding's inequality directly.% private draft comment
\end{proof}
\section{Conclusion}
Summary of findings.
\end{document}
""",
        encoding="utf-8",
    )

    assert (
        arsenal_main(
            [
                "--home",
                str(home),
                "--scratch",
                str(scratch),
                "formal",
                "scaffold",
                str(tex_fp),
                "--out-dir",
                str(p_dir / "formal"),
            ]
        )
        == 0
    )
    sc_out = json.loads(capsys.readouterr().out)
    assert "thm_main" in sc_out["novel_theorems"]
    assert any("hoeffding" in c for c in sc_out["classical_megatheorems"])
    assert (p_dir / "formal" / "PaperProofs.lean").is_file()
    assert (p_dir / "formal" / "leanblueprint.json").is_file()

    # Running `arsenal check` now automatically inspects `formal/PaperProofs.lean` and flags the unproved `sorry`!
    monkeypatch.chdir(p_dir)
    rc_chk = arsenal_main(["--home", str(home), "--scratch", str(scratch), "check", "--lang", "en"])
    assert rc_chk == 2
    chk_txt = capsys.readouterr().out
    assert "sorry" in chk_txt.lower()

    # Zero-registration `arsenal top --once` and `arsenal progress` immediately show the current folder & its `sorry` blocker!
    assert arsenal_main(["--home", str(home), "--scratch", str(scratch), "top", "--once", "--no-color", "--lang", "en"]) == 0
    top_unreg = capsys.readouterr().out
    assert "lean_git_paper" in top_unreg and "ETA" in top_unreg and "sorry" in top_unreg.lower()

    # 6. `arsenal git` (`status`, `init-ignore`, `sync-overleaf` with non-destructive target protection)
    assert arsenal_main(["--home", str(home), "--scratch", str(scratch), "git", "status", str(p_dir), "--lang", "en"]) == 0
    git_st_txt = capsys.readouterr().out
    assert "not a Git repository" in git_st_txt

    assert arsenal_main(["--home", str(home), "--scratch", str(scratch), "git", "init-ignore", str(p_dir)]) == 0
    ig_res = json.loads(capsys.readouterr().out)
    assert ig_res["updated"] is True and ".foundry/" in (p_dir / ".gitignore").read_text(encoding="utf-8")

    # Non-destructive guard: refuses to wipe a non-empty unrelated folder!
    unrelated_dir = tmp_path / "important_docs"
    unrelated_dir.mkdir()
    (unrelated_dir / "notes.txt").write_text("do not delete", encoding="utf-8")
    with pytest.raises(ValueError, match="Refusing to overwrite"):
        arsenal_main(["--home", str(home), "--scratch", str(scratch), "git", "sync-overleaf", str(p_dir), "--out", str(unrelated_dir)])
    assert (unrelated_dir / "notes.txt").is_file()

    overleaf_dir = tmp_path / "overleaf_clean"
    assert arsenal_main(["--home", str(home), "--scratch", str(scratch), "git", "sync-overleaf", str(p_dir), "--out", str(overleaf_dir)]) == 0
    ol_res = json.loads(capsys.readouterr().out)
    assert ol_res["copied_count"] >= 1 and ol_res["within_20mb_overleaf_cap"] is True
    exported_tex = (overleaf_dir / "main.tex").read_text(encoding="utf-8")
    assert "private draft comment" not in exported_tex

    # Inventory guard: adding an unmanaged file after a previous export MUST refuse deletion!
    (overleaf_dir / "user_manual_note.txt").write_text("keep me safe", encoding="utf-8")
    with pytest.raises(ValueError, match="unmanaged file"):
        arsenal_main(["--home", str(home), "--scratch", str(scratch), "git", "sync-overleaf", str(p_dir), "--out", str(overleaf_dir)])
    assert (overleaf_dir / "user_manual_note.txt").is_file()

    # Git remote URL credential redaction & candidate promote path validation
    from paper_arsenal.submission.git_workflow import _redact_git_remote_url, promote_verified_incumbent_to_working_tree

    redacted = _redact_git_remote_url("HTTPS://fixture:ghp_1234567890abcdefghij12345@github.com/example/project.git?foo=1&token=my_secret_qp#frag")
    assert "fixture:" not in redacted and "ghp_" not in redacted and "my_secret_qp" not in redacted and "***@github.com" in redacted
    malformed_red = _redact_git_remote_url("http://[::1/repo.git?a=1&access_token=leak123#sec")
    assert "leak123" not in malformed_red and "sec" not in malformed_red

    (p_dir / ".foundry").mkdir(parents=True, exist_ok=True)
    (p_dir / ".foundry" / "current_incumbent.json").write_text(
        json.dumps({"incumbent_worktree": "", "incumbent_epoch_id": "ep1"}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Invalid `current_incumbent.json`"):
        promote_verified_incumbent_to_working_tree(p_dir, apply=False)

    # Missing content digest on an existing candidate worktree MUST also be rejected!
    fake_ep_wt = p_dir / ".foundry" / "candidates" / "ep_nodigest" / "worktree"
    fake_ep_wt.mkdir(parents=True, exist_ok=True)
    (fake_ep_wt / "paper" / "main.tex").parent.mkdir(parents=True, exist_ok=True)
    (fake_ep_wt / "paper" / "main.tex").write_text(tex_fp.read_text(encoding="utf-8") + "\n% verified improvement\n", encoding="utf-8")
    (p_dir / ".foundry" / "current_incumbent.json").write_text(
        json.dumps({"incumbent_worktree": str(fake_ep_wt), "incumbent_epoch_id": "ep_nodigest"}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="digest missing"):
        promote_verified_incumbent_to_working_tree(p_dir, apply=False)

    # Valid matching-digest candidate promotion preview succeeds cleanly (`changed_files == ['paper/main.tex']`)!
    from paper_arsenal.autopilot.worktree import compute_worktree_content_hash

    valid_sha = compute_worktree_content_hash(fake_ep_wt)
    (p_dir / ".foundry" / "current_incumbent.json").write_text(
        json.dumps(
            {
                "incumbent_worktree": str(fake_ep_wt),
                "incumbent_epoch_id": "ep_nodigest",
                "incumbent_content_sha256": valid_sha,
            }
        ),
        encoding="utf-8",
    )
    prev_prom = promote_verified_incumbent_to_working_tree(p_dir, apply=False)
    assert prev_prom["available"] is True and prev_prom["applied"] is False and "paper/main.tex" in prev_prom["changed_files"]
    shutil.rmtree(p_dir / ".foundry" / "candidates" / "ep_nodigest")
    (p_dir / ".foundry" / "current_incumbent.json").unlink()

    # 7. Multi-theorem Lean 4 alignment guard (catches `: True` stub, unrelated 2nd theorem, same-name `k = k` reflexive cheat & `@[simp] theorem`)
    from paper_arsenal.formal.lean_bridge import (
        extract_lean_megatheorems,
        extract_lean_theorem_names,
        verify_latex_to_lean_statement_alignment,
    )

    assert extract_lean_theorem_names("@[simp] theorem simp_one : 1 = 1 := rfl\n@[aesop] private lemma lem_two : 2 = 2 := rfl") == [
        "simp_one",
        "lem_two",
    ]
    scaff_lean_txt = (p_dir / "formal" / "PaperProofs.lean").read_text(encoding="utf-8")
    assert any("hoeffding" in m for m in extract_lean_megatheorems(scaff_lean_txt))
    assert (p_dir / ".arsenal" / "approved_megatheorems.json").is_file()

    multi_tex = r"""
    \begin{theorem}\label{thm:one}
    Uniform convergence holds uniformly over all $x \in \mathcal{X}$.
    \end{theorem}
    \begin{theorem}\label{thm:two}
    Minimax lower bound holds: $\inf_{\hat{\theta}} \sup_{\theta} R_n(\hat{\theta}, \theta) \ge c / n$.
    \end{theorem}
    """
    multi_lean_stub = """
    theorem thm_one (x : Real) : UniformContinuous f := by exact h
    theorem thm_two : True := by trivial
    """
    gate_multi = verify_latex_to_lean_statement_alignment(multi_tex, multi_lean_stub)
    assert gate_multi.status == "FAIL"
    assert any("thm_two" in m or "trivial/vacuous" in m.lower() for m in gate_multi.evidence["issues"])

    multi_lean_unrelated = """
    theorem thm_one (x : Real) : UniformContinuous f := by exact h
    theorem unrelated_helper (k : Nat) : k <= k + 1 := by omega
    """
    gate_unrelated = verify_latex_to_lean_statement_alignment(multi_tex, multi_lean_unrelated)
    assert gate_unrelated.status == "FAIL"

    # Correctly named `thm_two` that replaces a minimax lower bound with a trivial reflexive conclusion (even parenthesized or with matching binder names!) MUST FAIL!
    multi_lean_reflexive_cheat = """
    theorem thm_one (x : Real) : UniformContinuous f := by exact h
    theorem thm_two (R_n : Real) (h_minimax : R_n >= 1) : (R_n <= R_n) := le_rfl
    """
    gate_refl = verify_latex_to_lean_statement_alignment(multi_tex, multi_lean_reflexive_cheat)
    assert gate_refl.status == "FAIL"

    binder_bypass_tex = r"\begin{theorem}\label{thm:risk}Risk satisfies $Risk \le Loss$.\end{theorem}"
    binder_bypass_lean = "theorem thm_risk (Risk Loss noise : Real) : noise <= noise + 1 := by linarith"
    assert verify_latex_to_lean_statement_alignment(binder_bypass_tex, binder_bypass_lean).status == "FAIL"

    # 7b. Consistent applicable-denominator readiness & total_gates when 3 gates are `SKIPPED_BY_SCOPE`
    from paper_arsenal.progress import compute_project_progress_and_history

    scoped_chk = [
        {"item_id": f"C{i}", "label_en": f"Gate {i}", "status": ("PASS" if i < 7 else "SKIPPED_BY_SCOPE")}
        for i in range(10)
    ]
    scoped_prog = compute_project_progress_and_history(
        venue="ICML",
        workspace_dir=tmp_path / "empty_scoped_ws",
        checklist=scoped_chk,
        tsv_rows=[],
        review_state={},
        open_backlog=[],
    )
    assert scoped_prog["readiness_pct"] == 100
    assert scoped_prog["passed_gates"] == 7 and scoped_prog["total_gates"] == 7

    all_skipped_prog = compute_project_progress_and_history(
        venue="ICML",
        workspace_dir=tmp_path / "empty_scoped_ws",
        checklist=[{"item_id": "C0", "label_en": "G0", "status": "SKIPPED_BY_SCOPE"}],
        tsv_rows=[],
        review_state={},
        open_backlog=[],
    )
    assert all_skipped_prog["passed_gates"] == 0 and all_skipped_prog["total_gates"] == 0

    # 8. Alignment contract `advise` read-only enforcement & Slurm missing-script false-positive block
    from paper_arsenal.autopilot.engine import (
         execute_single_closed_loop_step,
        harvest_completed_slurm_experiments,
        onboard_project_to_foundry,
    )
    from paper_arsenal.ledger.store import FoundryLedger

    ledger = FoundryLedger(home / ".foundry" / "state" / "ledger.sqlite", scratch / "foundry" / "audit.jsonl")
    reg = onboard_project_to_foundry(ledger, p_dir, venue="JASA", project_id="lean-git-p0")
    assert reg["project_id"] == "lean-git-p0"

    # Write `.arsenal/alignment.json` with `autonomy_tier = "advise"` -> must pause cleanly without running edits!
    (p_dir / ".arsenal").mkdir(parents=True, exist_ok=True)
    (p_dir / ".arsenal" / "alignment.json").write_text(
        json.dumps(
            {
                "autonomy_tier": "advise",
                "budget": {"max_agent_calls_per_project": 1, "max_gpu_hours_per_project": 1.5},
            }
        ),
        encoding="utf-8",
    )
    step_advise = execute_single_closed_loop_step(
        ledger,
        "lean-git-p0",
        available_roles_override=["astra"],
    )
    assert step_advise["work_state"] == "ADVISE_ONLY"

    # Switching tier to `sprint` with `max_agent_calls_per_project = 0` enforces zero-call budget cap!
    (p_dir / ".arsenal" / "alignment.json").write_text(
        json.dumps(
            {
                "autonomy_tier": "sprint",
                "budget": {"max_agent_calls_per_project": 0, "max_gpu_hours_per_project": 0.5},
            }
        ),
        encoding="utf-8",
    )
    step_budget = execute_single_closed_loop_step(
        ledger,
        "lean-git-p0",
        available_roles_override=["astra", "opus"],
    )
    assert step_budget["work_state"] == "BUDGET_EXHAUSTED"

    # Unexpected external modification of locked original baseline MUST halt (`BASELINE_DRIFT_HALTED`) rather than silently rebaselining!
    tex_fp.write_text(tex_fp.read_text(encoding="utf-8") + "\n% unexpected external edit\n", encoding="utf-8")
    step_drift = execute_single_closed_loop_step(
        ledger,
        "lean-git-p0",
        available_roles_override=["astra"],
    )
    assert step_drift["work_state"] == "BASELINE_DRIFT_HALTED"

    # Completed Slurm job JSON without a verifiable recomputation script or compute receipt must NOT pass!
    inc_wt = p_dir / ".foundry" / "candidates" / "epoch_000_v0" / "worktree"
    fake_out = inc_wt / "fake_slurm_out.json"
    fake_out.parent.mkdir(parents=True, exist_ok=True)
    fake_out.write_text(json.dumps({"coverage": 0.95}), encoding="utf-8")
    job_key = "lean-git-p0:exp-missing-script"
    missing_script_item = ledger.enqueue_backlog_item(
        project_id="lean-git-p0", fingerprint="missing-script", tier=1,
        action_type="DESIGN_RUN_EXPERIMENT", problem_statement="Verify recomputation script.",
    )
    ledger.upsert_slurm_job(
        job_key,
        "lean-git-p0",
        str(inc_wt / "exp-missing-script.sbatch"),
        "COMPLETED",
        slurm_job_id="999991",
        epoch_id="epoch_000_v0",
    )
    ledger.record_preregistered_experiment(
        exp_id="exp-missing-script",
        project_id="lean-git-p0",
        backlog_item_id=missing_script_item["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"output_json_rel": "fake_slurm_out.json", "script_rel": "nonexistent_exp_script.py"},
        execution_mode="slurm",
        slurm_job_key=job_key,
        status="RUNNING",
    )
    harv = harvest_completed_slurm_experiments(ledger, "lean-git-p0", inc_wt)
    assert harv == []
    proj_after = [pr for pr in ledger.list_projects() if pr["project_id"] == "lean-git-p0"][0]
    assert any(e["exp_id"] == "exp-missing-script" and e["status"] == "RECOMPUTE_MISMATCH" for e in proj_after["experiments"])


def test_authority_hierarchy_quota_resilience_multiscale_duel_and_task_split(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from paper_arsenal.autopilot.engine import (
        ClosedLoopBudget,
        VendorHealthRegistry,
        _record_scientific_failure_with_autonomous_recovery,
        execute_single_closed_loop_step,
        onboard_project_to_foundry,
        run_order_swapped_blind_duel,
    )
    from paper_arsenal.canon.authority_hierarchy import (
        AUTHORITY_PYRAMID,
        compile_task_filtered_authority_brief,
        verify_monotonic_style_and_taste_ratchet,
    )
    from paper_arsenal.craft.structure_and_math import audit_math_cognitive_load
    from paper_arsenal.gates import GateResult

    # 1. 5-Tier Backward-Induction Authority Pyramid (`T0 > T1 > T2 > T3 > T4`) & task-filtered prompt isolation
    assert [t["tier"] for t in AUTHORITY_PYRAMID] == ["T0", "T1", "T2", "T3", "T4"]
    fig_brief = compile_task_filtered_authority_brief("REDRAW_FIGURE_TABLE", "ICML")
    assert "Kaiming He" in fig_brief and "Terence Tao" not in fig_brief
    prose_brief = compile_task_filtered_authority_brief("REVISE_PROSE_CLAIM", "ICML")
    assert "Terence Tao" in prose_brief and "NEVER add rhetorical question marks" in prose_brief

    home = tmp_path / "home"
    scratch = tmp_path / "scratch"
    assert arsenal_main(["--home", str(home), "--scratch", str(scratch), "canon", "--hierarchy"]) == 0
    hier_out = json.loads(capsys.readouterr().out)
    assert hier_out["precedence"] == "T0 > T1 > T2 > T3 > T4"

    # 2. Hard Monotonic Style/Taste Ratchet: blocks adding rhetorical `?` in Intro, `Why...` subheadings, & Abstract `$` math!
    clean_icml_before = r"""\documentclass{article}
\begin{document}
\begin{abstract}
Across 500 trials, adaptive calibration attains 95.0\% empirical coverage while reducing interval width by 18.4\%.
\end{abstract}
\section{Introduction}
Statistical post-processing calibrates prediction sets under distribution shift. Our estimator adapts local quantiles declaratively.
\end{document}
"""
    polluted_questions_after = clean_icml_before.replace(
        "Our estimator adapts local quantiles declaratively.",
        "Why do classical methods degrade under regime shift? And how can we calibrate heavy tails?",
    )
    echo_proj = tmp_path / "echo_proj"
    echo_proj.mkdir()
    r_q = verify_monotonic_style_and_taste_ratchet(clean_icml_before, polluted_questions_after, venue="ICML", project_dir=echo_proj)
    assert r_q["passed"] is False
    assert any(v["rule_id"] == "T0-NO-INTRO-QUESTIONS" for v in r_q["violations"])
    assert (echo_proj / ".foundry" / "taste_echo_log.jsonl").is_file()

    polluted_abs_math = clean_icml_before.replace("18.4\\%.", "18.4\\% at rate $\\Theta(\\log k / \\sqrt{n})$.")
    r_m = verify_monotonic_style_and_taste_ratchet(clean_icml_before, polluted_abs_math, venue="ICML")
    assert r_m["passed"] is False and any(v["rule_id"] == "T1-NO-ABSTRACT-MATH-INJECTION" for v in r_m["violations"])

    # Single newly introduced semicolon chain (`0 -> 1`) + `\subsection{Why...}` + `\section[Intro]{Introduction}` bracket form all fail ratchet!
    bracket_intro_before = clean_icml_before.replace("\\section{Introduction}", "\\section[Intro]{Introduction}")
    polluted_semi_and_why = bracket_intro_before.replace(
        "Our estimator adapts local quantiles declaratively.",
        "\\subsection{Why classical methods struggle}\nFirst clause holds; second clause shifts; third clause diverges.",
    )
    r_sw = verify_monotonic_style_and_taste_ratchet(bracket_intro_before, polluted_semi_and_why, venue="ICML")
    assert r_sw["passed"] is False
    rule_ids_sw = {v["rule_id"] for v in r_sw["violations"]}
    assert "T0-NO-WHY-SUBHEADINGS" in rule_ids_sw and "T0-NO-SEMICOLON-BLOATING" in rule_ids_sw

    # 3. SIAM JUQ Math-Diet vs Theorem-Preservation Harmony (nested subscripts inside locked theorems do not trigger theorem-mutating edits)
    juq_tex = (
        r"\section{Theory}" + "\n"
        + r"\begin{theorem}\label{thm:juq}"
        + r"Let $X_{i_1, j_2}^{(k, m)}$ denote the quadrature state; error satisfies $|E_{n, m}^{(r)}| \le C n^{-1}$."
        + r"\end{theorem}"
    )
    md_rep = audit_math_cognitive_load(juq_tex)
    assert md_rep["metrics"]["deep_nested_script_count"] == 0
    for pr in md_rep["prescriptions"]:
        assert "THEOREM LOCK" in pr["action"]

    # 4. Bug #1 Fix: Opus quota exhaustion in `run_order_swapped_blind_duel` fails over to healthy Astra (`PROMOTE`, NOT tie/regression!)
    health = VendorHealthRegistry(tmp_path / "vendor_health.json")

    def opus_quota_down_judge(role: str, prompt: str, sb_dir: Path) -> GateResult:
        if role == "opus":
            # Exact real-world Claude Code CLI (`claude -p`) quota failure shape: summary is exit code 1, limit text is in stdout_tail!
            return GateResult(
                "agent_opus",
                "BLOCKED",
                summary="opus exited with code 1.",
                evidence={"stderr": "", "stdout_tail": "You've hit your limit · resets 2pm (America/Chicago)"},
            )
        va = prompt.split("<UNTRUSTED_VERSION_A>\n", 1)[1].split("\n</UNTRUSTED_VERSION_A>", 1)[0]
        win = "A" if "sharpened declarative transition" in va else "B"
        return GateResult(
            "agent_" + role,
            "PASS",
            summary="ok",
            evidence={"output": json.dumps({"winner": win, "status": "APPROVE", "critique": "Clean improvement"})},
        )

    duel_failover = run_order_swapped_blind_duel(
        venue="Management Science",
        backlog_item={"problem_statement": "Improve transition clarity"},
        incumbent_excerpt="Baseline paragraph.",
        trial_excerpt="Baseline paragraph with sharpened declarative transition.",
        ground_truth_summary="{}",
        judge_roles=["opus", "astra"],
        sandbox_dir=tmp_path / "duel_fo",
        invoke_fn=opus_quota_down_judge,
        health_registry=health,
        quota_cooldown_sec=60.0,
    )
    assert duel_failover["approved"] is True and duel_failover["verdict"] == "PROMOTE"
    healthy_now, wait_rem = health.filter_healthy_roles(["opus", "astra"])
    assert healthy_now == ["astra"] and wait_rem > 0

    # When ALL judges hit quota exhaustion, returns `DEFERRED_QUOTA_WAIT` (`infra_deferred=True`) instead of `TIE_OR_REGRESSION`!
    duel_all_down = run_order_swapped_blind_duel(
        venue="Management Science",
        backlog_item={"problem_statement": "Improve transition clarity"},
        incumbent_excerpt="Baseline paragraph.",
        trial_excerpt="Baseline paragraph with sharpened declarative transition.",
        ground_truth_summary="{}",
        judge_roles=["opus"],
        sandbox_dir=tmp_path / "duel_down",
        invoke_fn=opus_quota_down_judge,
    )
    assert duel_all_down["verdict"] == "DEFERRED_QUOTA_WAIT" and duel_all_down["infra_deferred"] is True

    # 5. Bug #2 Fix: 120,000-character JASA / Management Science multi-section overhaul (>10,000-char actual diff!) passes multiscale blind review!
    secs_inc = []
    secs_trial = []
    for s_i in range(1, 7):
        body_base = (f"Statistical derivation paragraph in Section {s_i} establishing regularity properties. " * 240)
        old_tail = "\n".join(f"Legacy fragmented derivation remark {s_i}.{k} awaiting consolidation." for k in range(55))
        new_tail = "\n".join(f"Unified coherent theorem bridge {s_i}.{k} connecting asymptotic variance to finite samples." for k in range(55))
        secs_inc.append(f"\\section{{Section {s_i} Analysis}}\n{body_base}\n{old_tail}\n")
        if s_i in {1, 3, 5}:
            secs_trial.append(f"\\section{{Section {s_i} Consolidated Analysis}}\n{body_base}\n{new_tail}\n")
        else:
            secs_trial.append(secs_inc[-1])
    ms_120k_inc = "\\documentclass{article}\n\\title{Large Manuscript}\n\\begin{document}\n\\begin{abstract}Summary.\\end{abstract}\n" + "\n".join(secs_inc) + "\\end{document}\n"
    ms_120k_trial = "\\documentclass{article}\n\\title{Large Manuscript}\n\\begin{document}\n\\begin{abstract}Summary.\\end{abstract}\n" + "\n".join(secs_trial) + "\\end{document}\n"
    assert len(ms_120k_inc) > 115_000 and len(ms_120k_trial) > 115_000

    seen_window_sizes: list[int] = []

    def multiscale_judge(role: str, prompt: str, sb_dir: Path) -> GateResult:
        va = prompt.split("<UNTRUSTED_VERSION_A>\n", 1)[1].split("\n</UNTRUSTED_VERSION_A>", 1)[0]
        vb = prompt.split("<UNTRUSTED_VERSION_B>\n", 1)[1].split("\n</UNTRUSTED_VERSION_B>", 1)[0]
        seen_window_sizes.append(max(len(va), len(vb)))
        win = "A" if ("Consolidated Analysis" in va or "Unified coherent theorem bridge" in va) else "B"
        return GateResult(
            "agent_" + role,
            "PASS",
            summary="ok",
            evidence={"output": json.dumps({"winner": win, "status": "APPROVE", "critique": "Coherent consolidation"})},
        )

    duel_120k = run_order_swapped_blind_duel(
        venue="JASA",
        backlog_item={"problem_statement": "Consolidate fragmented derivations across Sections 1, 3, and 5"},
        incumbent_excerpt=ms_120k_inc,
        trial_excerpt=ms_120k_trial,
        ground_truth_summary="{}",
        judge_roles=["astra", "carbon"],
        sandbox_dir=tmp_path / "duel_120k",
        invoke_fn=multiscale_judge,
    )
    assert duel_120k["multiscale"] is True and duel_120k["approved"] is True and duel_120k["verdict"] == "PROMOTE"
    assert duel_120k["units_count"] >= 2 and all(sz <= 7500 for sz in seen_window_sizes)

    # Full 123,000-character contiguous replacement covers 100% of changed regions (start, mid ~60k, tail ~122k) with zero dropped chunks!
    contig_123k_inc = "\\section{Unified Analysis}\n" + " ".join(f"LegacyBlock{i:04d} baseline derivation." for i in range(3200))
    contig_123k_trial = "\\section{Unified Analysis}\n" + " ".join(
        f"ImprovedBlock{i:04d}MARKER_{'HEAD' if i == 5 else ('MID' if i == 1600 else ('TAIL' if i == 3195 else 'BODY'))} sharpened proof."
        for i in range(3200)
    )
    assert len(contig_123k_trial) > 123_000
    inspected_corpus: list[str] = []

    def full_coverage_judge(role: str, prompt: str, sb_dir: Path) -> GateResult:
        va = prompt.split("<UNTRUSTED_VERSION_A>\n", 1)[1].split("\n</UNTRUSTED_VERSION_A>", 1)[0]
        vb = prompt.split("<UNTRUSTED_VERSION_B>\n", 1)[1].split("\n</UNTRUSTED_VERSION_B>", 1)[0]
        assert max(len(va), len(vb)) <= 7500
        inspected_corpus.append(va + "\n" + vb)
        win = "A" if "ImprovedBlock" in va else "B"
        return GateResult(
            "agent_" + role,
            "PASS",
            summary="ok",
            evidence={"output": json.dumps({"winner": win, "status": "APPROVE", "critique": "Full coverage verified"})},
        )

    duel_123k_contig = run_order_swapped_blind_duel(
        venue="Management Science",
        backlog_item={"problem_statement": "Full contiguous overhaul"},
        incumbent_excerpt=contig_123k_inc,
        trial_excerpt=contig_123k_trial,
        ground_truth_summary="{}",
        judge_roles=["astra", "carbon"],
        sandbox_dir=tmp_path / "duel_123k_contig",
        invoke_fn=full_coverage_judge,
    )
    joined_inspected = "\n".join(inspected_corpus)
    assert duel_123k_contig["approved"] is True
    assert "MARKER_HEAD" in joined_inspected and "MARKER_MID" in joined_inspected and "MARKER_TAIL" in joined_inspected

    # 6. Bug #3 Fix: Technical quota failure charges 0 attempts/streak across ledger reload + auto-recovers!
    import time
    from paper_arsenal.autopilot.engine import discover_gaps_via_three_models, run_continuous_autonomous_team

    ledger = FoundryLedger(home / ".foundry" / "state" / "ledger.sqlite", scratch / "foundry" / "events")
    p_auto = tmp_path / "jasa_split_proj"
    (p_auto / "paper").mkdir(parents=True)
    five_sec_tex = (
        "\\documentclass{article}\n\\begin{document}\n\\begin{abstract}Clean summary.\\end{abstract}\n"
        "\\section{Introduction}\nDeclarative intro.\n"
        "\\section{Methodology}\nEstimator definition.\n"
        "\\section{Asymptotic Theory}\nMain convergence framework.\n"
        "\\section{Simulations}\nEmpirical validation.\n"
        "\\section{Discussion}\nClosing remarks.\n\\end{document}\n"
    )
    (p_auto / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_auto, venue="JASA", project_id="jasa-resilient")

    # 1 convergence vote + 2 quota outages MUST defer convergence (`infra_deferred=True`, `all_voted_converged=False`)!
    inc_wt_jasa = p_auto / ".foundry" / "candidates" / "epoch_000_v0" / "worktree"
    gap_partial = discover_gaps_via_three_models(
        ledger,
        "jasa-resilient",
        p_auto,
        p_auto,
        venue="JASA",
        budget=ClosedLoopBudget(quota_cooldown_sec=0.05),
        invoke_fn=lambda r, pr, sb: (
            GateResult("agent_astra", "PASS", summary="ok", evidence={"output": json.dumps({"converged": True, "score": 8.6, "proposals": []})})
            if r == "astra"
            else GateResult("agent_" + r, "FAIL", summary="429 rate limit exceeded")
        ),
        available_roles=["astra", "opus", "carbon"],
    )
    assert gap_partial["infra_deferred"] is True and gap_partial["all_voted_converged"] is False

    broad_item = ledger.enqueue_backlog_item(
        project_id="jasa-resilient",
        fingerprint="RESTRUCTURE_NAVIGATOR::paper/main.tex::global_overhaul",
        tier=2,
        action_type="RESTRUCTURE_NAVIGATOR",
        ev_score=88.0,
        target_rel_path="paper/main.tex",
        anchor_locator="global_overhaul",
        problem_statement="Reorganize multi-section narrative rhythm across the manuscript.",
    )

    # Author quota error (`429`) MUST NOT increment `attempt_count` or `no_improve_streak`, even after reloading `FoundryLedger` from SQLite!
    step_q = execute_single_closed_loop_step(
        ledger,
        "jasa-resilient",
        budget=ClosedLoopBudget(quota_cooldown_sec=0.05),
        executor_invoke_fn=lambda r, pr, wt: GateResult("exec_" + r, "FAIL", summary="429 Too Many Requests: quota exhausted"),
        available_roles_override=["opus", "astra"],
    )
    assert step_q["infra_deferred"] is True and step_q["work_state"] in {"ACTIVE_ITERATING", "WAITING_QUOTA_RECOVERY"}
    reloaded_ledger = FoundryLedger(home / ".foundry" / "state" / "ledger.sqlite", scratch / "foundry" / "events")
    p_snap = [p for p in reloaded_ledger.list_projects() if p["project_id"] == "jasa-resilient"][0]
    bl_map = {b["item_id"]: b for b in p_snap["backlog"]}
    assert bl_map[broad_item["item_id"]]["attempt_count"] == 0
    assert int((p_snap.get("autopilot") or {}).get("no_improve_streak", 0)) == 0

    # Broad manuscript-wide scientific failure on attempt >= 1 automatically splits into atomic per-section subtasks across all 5 sections!
    ledger.record_backlog_attempt(broad_item["item_id"], resolved=False, hold_critique="First broad attempt too diffuse.")
    refreshed_item = {b["item_id"]: b for b in [p for p in ledger.list_projects() if p["project_id"] == "jasa-resilient"][0]["backlog"]}[broad_item["item_id"]]
    split_upd = _record_scientific_failure_with_autonomous_recovery(
        ledger, "jasa-resilient", refreshed_item, "Second broad attempt conflicted across sections.", five_sec_tex
    )
    assert split_upd["status"] == "SPLIT_INTO_SUBTASKS"
    after_bls = [p for p in ledger.list_projects() if p["project_id"] == "jasa-resilient"][0]["backlog"]
    subtasks = [b for b in after_bls if str(b.get("anchor_locator", "")).startswith("subsplit_")]
    assert len(subtasks) == 5 and all(b["status"] == "OPEN" for b in subtasks)

    # Single-section (`Simulations`-only) failure MUST NEVER spawn unrelated sections (`Introduction`, `Methodology`, etc.), and triggers Strategy Switch!
    sim_only_item = ledger.enqueue_backlog_item(
        project_id="jasa-resilient",
        fingerprint="REVISE_PROSE_CLAIM::paper/main.tex::simulations_clarity",
        tier=1,
        action_type="REVISE_PROSE_CLAIM",
        ev_score=96.0,
        target_rel_path="paper/main.tex",
        anchor_locator="simulations_clarity",
        problem_statement="Clarify baseline variance comparison in Section Simulations.",
        max_attempts=2,
    )
    ledger.record_backlog_attempt(sim_only_item["item_id"], resolved=False, hold_critique="First Simulations edit missed transition.")
    sim_ref = {b["item_id"]: b for b in [p for p in ledger.list_projects() if p["project_id"] == "jasa-resilient"][0]["backlog"]}[sim_only_item["item_id"]]
    sw_upd = _record_scientific_failure_with_autonomous_recovery(
        ledger, "jasa-resilient", sim_ref, "Second Simulations edit too wordy.", five_sec_tex
    )
    assert sw_upd["status"] == "OPEN_RETRY"
    after_bls_2 = [p for p in ledger.list_projects() if p["project_id"] == "jasa-resilient"][0]["backlog"]
    assert len([b for b in after_bls_2 if str(b.get("anchor_locator", "")).startswith("subsplit_")]) == 5
    sw_item = {b["item_id"]: b for b in after_bls_2}[sim_only_item["item_id"]]
    assert "[STRATEGY_SWITCH:" in sw_item["problem_statement"]

    # Strategy-switch retry MUST still execute even when `no_improve_streak >= max_no_improve_streak`!
    for sub_b in subtasks:
        ledger.record_backlog_attempt(sub_b["item_id"], resolved=True, epoch_id="resolved_for_streak_test")
    for _ in range(5):
        ledger.cas_promote_or_rollback_trial(
            project_id="jasa-resilient",
            trial_epoch_id=f"ep_fail_{_}",
            expected_parent_epoch_id="epoch_000_v0",
            trial_content_sha256="sha",
            worktree_dir=str(inc_wt_jasa),
            backlog_item_id=sim_only_item["item_id"],
            action_type="REVISE_PROSE_CLAIM",
            author_model="astra",
            promote=False,
            verdict="HOLD_RETRY",
            reason="simulated streak",
        )
    p_st = [p for p in ledger.list_projects() if p["project_id"] == "jasa-resilient"][0]
    assert int((p_st.get("autopilot") or {}).get("no_improve_streak", 0)) >= 5
    time.sleep(0.06)

    def _good_sim_exec(role: str, prompt: str, wt: Path) -> GateResult:
        p_tex = wt / "paper" / "main.tex"
        p_tex.write_text(
            p_tex.read_text(encoding="utf-8").replace(
                "Empirical validation.",
                "Empirical validation confirms calibrated finite-sample variance stability.",
            ),
            encoding="utf-8",
        )
        return GateResult("exec_" + role, "PASS", summary="ok", evidence={"output": "{}"})

    def _good_sim_judge(role: str, prompt: str, sb: Path) -> GateResult:
        va = prompt.split("<UNTRUSTED_VERSION_A>\n", 1)[1].split("\n</UNTRUSTED_VERSION_A>", 1)[0]
        win = "A" if "calibrated finite-sample variance stability" in va else "B"
        return GateResult("agent_" + role, "PASS", summary="ok", evidence={"output": json.dumps({"winner": win, "status": "APPROVE", "critique": "Clean"})})

    step_sw = execute_single_closed_loop_step(
        ledger,
        "jasa-resilient",
        budget=ClosedLoopBudget(max_no_improve_streak=5, quota_cooldown_sec=0.01),
        agent_invoke_fn=_good_sim_judge,
        executor_invoke_fn=_good_sim_exec,
        available_roles_override=["astra", "carbon"],
    )
    assert step_sw["work_state"] == "ACTIVE_ITERATING" and step_sw["promoted"] is True

    # Negative PI question directive ("PI Directive: remove all rhetorical questions") MUST preserve the `?` ban!
    neg_q_item = ledger.enqueue_backlog_item(
        project_id="jasa-resilient",
        fingerprint="REVISE_PROSE_CLAIM::paper/main.tex::pi_no_questions",
        tier=0,
        action_type="REVISE_PROSE_CLAIM",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="pi_no_questions",
        problem_statement="PI Directive: remove all rhetorical questions and tighten Introduction prose.",
    )

    def _rogue_question_exec(role: str, prompt: str, wt: Path) -> GateResult:
        p_tex = wt / "paper" / "main.tex"
        p_tex.write_text(
            p_tex.read_text(encoding="utf-8").replace("Declarative intro.", "Why does declarative intro matter?"),
            encoding="utf-8",
        )
        return GateResult("exec_" + role, "PASS", summary="ok", evidence={"output": "{}"})

    step_neg_q = execute_single_closed_loop_step(
        ledger,
        "jasa-resilient",
        budget=ClosedLoopBudget(quota_cooldown_sec=0.01),
        agent_invoke_fn=_good_sim_judge,
        executor_invoke_fn=_rogue_question_exec,
        available_roles_override=["astra", "carbon"],
    )
    assert step_neg_q["promoted"] is False and "Hard Taste/Style Ratchet Blocked" in step_neg_q["reason"]
    ledger.record_backlog_attempt(neg_q_item["item_id"], resolved=True, epoch_id="done_neg_q")

    # 1 experiment methodology approval + 1 `429` quota failure MUST defer dispatch (never bypass 2-judge quorum, 0 attempts charged)!
    exp_item = ledger.enqueue_backlog_item(
        project_id="jasa-resilient",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::exp_quorum_test",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=98.0,
        target_rel_path="paper/main.tex",
        anchor_locator="exp_quorum_test",
        problem_statement="Run paired-seed variance check.",
    )
    exp_spec_json = json.dumps(
        {
            "preregistration": {
                "hypothesis": "Finite-sample interval stability",
                "estimand": "Coverage",
                "numerator_denominator_spec": "k/500",
                "fixed_seeds": [42],
                "null_or_contradiction_rule": "Report null honestly",
            },
            "execution_mode": "local_cpu",
            "script_rel": "foundry_experiments/exp_q.py",
            "output_json_rel": "foundry_experiments/res_q.json",
            "script_code": "import json, random\nfrom pathlib import Path\nrandom.seed(42)\nPath('foundry_experiments/res_q.json').write_text(json.dumps({'cov': 0.95}))\n",
        }
    )

    def _one_approve_one_429_judge(role: str, prompt: str, sb: Path) -> GateResult:
        if role == "opus":
            return GateResult("agent_opus", "FAIL", summary="429 rate_limit_error: quota exceeded")
        return GateResult("agent_" + role, "PASS", summary="ok", evidence={"output": json.dumps({"approved": True, "critique": "Sound"})})

    step_exp_defer = execute_single_closed_loop_step(
        ledger,
        "jasa-resilient",
        budget=ClosedLoopBudget(quota_cooldown_sec=30.0),
        agent_invoke_fn=_one_approve_one_429_judge,
        executor_invoke_fn=lambda r, pr, wt: GateResult("exec_" + r, "PASS", summary="ok", evidence={"output": exp_spec_json}),
        available_roles_override=["carbon", "astra", "opus"],
    )
    assert step_exp_defer["infra_deferred"] is True and step_exp_defer["work_state"] == "WAITING_QUOTA_RECOVERY"
    assert step_exp_defer["promoted"] is False
    # P1-01: Next cycle DURING cooldown MUST preserve the 2-judge quorum instead of shrinking quorum to 1!
    step_exp_cycle2 = execute_single_closed_loop_step(
        ledger,
        "jasa-resilient",
        budget=ClosedLoopBudget(quota_cooldown_sec=30.0),
        agent_invoke_fn=_one_approve_one_429_judge,
        executor_invoke_fn=lambda r, pr, wt: GateResult("exec_" + r, "PASS", summary="ok", evidence={"output": exp_spec_json}),
        available_roles_override=["carbon", "astra", "opus"],
    )
    assert step_exp_cycle2["infra_deferred"] is True and step_exp_cycle2["work_state"] == "WAITING_QUOTA_RECOVERY"
    exp_bl = {b["item_id"]: b for b in [p for p in ledger.list_projects() if p["project_id"] == "jasa-resilient"][0]["backlog"]}[exp_item["item_id"]]
    assert exp_bl["attempt_count"] == 0

    # P1-02..P1-09 + Round-4 exit-criteria behavioral regression checks:
    from paper_arsenal.autopilot.engine import (
        _build_multiscale_review_units,
        _match_targeted_sections,
        classify_agent_failure,
        harvest_completed_slurm_experiments,
    )
    from paper_arsenal.canon.authority_hierarchy import enforce_authority_precedence

    # R3-05: Explicit auth failures (`401 Unauthorized: check billing`) take strict precedence over ambiguous quota keywords!
    assert classify_agent_failure("UNAVAILABLE", "`claude` CLI is not installed on PATH.") == "AUTH_OR_CONFIG_BLOCKED"
    assert classify_agent_failure("BLOCKED", "401 Unauthorized: invalid API key") == "AUTH_OR_CONFIG_BLOCKED"
    assert classify_agent_failure("FAIL", "401 Unauthorized: check billing") == "AUTH_OR_CONFIG_BLOCKED"
    assert classify_agent_failure("FAIL", "429 Too Many Requests") == "QUOTA_EXHAUSTED"

    # R3-04: Zero and one installed vendor configurations return `BLOCKED_AGENT_CONFIG` (0 scientific attempts charged, never self-judge!)
    for bad_roles in ([], ["astra"]):
        r_cfg_block = execute_single_closed_loop_step(ledger, "jasa-resilient", available_roles_override=bad_roles)
        assert r_cfg_block["work_state"] == "BLOCKED_AGENT_CONFIG" and r_cfg_block["config_blocked"] is True
    exp_bl_after_cfg = {b["item_id"]: b for b in [p for p in ledger.list_projects() if p["project_id"] == "jasa-resilient"][0]["backlog"]}[exp_item["item_id"]]
    assert exp_bl_after_cfg["attempt_count"] == 0

    # R3-02 & P1-03: Identical macro overview on a >16,000-char interior edit is excluded from competitive ballots so honest TIE-on-equal judges PROMOTE!
    long_p_a = "\\section{Body}\n" + ("A" * 8000) + "!" + ("B" * 8000)
    long_p_b = "\\section{Body}\n" + ("A" * 8000) + "." + ("B" * 8000)
    ms_units = _build_multiscale_review_units(long_p_a, long_p_b)
    assert len(ms_units) == 1 and ms_units[0][0].startswith("SECTION_CHUNK_1")
    assert "!" in ms_units[0][1] and "." in ms_units[0][2]

    def _honest_tie_on_equal_judge(role: str, prompt: str, sb: Path) -> GateResult:
        va = prompt.split("<UNTRUSTED_VERSION_A>\n", 1)[1].split("\n</UNTRUSTED_VERSION_A>", 1)[0]
        vb = prompt.split("<UNTRUSTED_VERSION_B>\n", 1)[1].split("\n</UNTRUSTED_VERSION_B>", 1)[0]
        if va == vb:
            return GateResult("agent_" + role, "PASS", summary="ok", evidence={"output": json.dumps({"winner": "TIE", "status": "HOLD", "critique": "Identical"})})
        win = "A" if "." in va else "B"
        return GateResult("agent_" + role, "PASS", summary="ok", evidence={"output": json.dumps({"winner": win, "status": "APPROVE", "critique": "Cleaner punctuation"})})

    duel_same_macro = run_order_swapped_blind_duel(
        venue="JASA",
        backlog_item={"problem_statement": "Replace interior exclamation mark with declarative period"},
        incumbent_excerpt=long_p_a,
        trial_excerpt=long_p_b,
        ground_truth_summary="{}",
        judge_roles=["astra", "carbon"],
        sandbox_dir=tmp_path / "duel_same_macro",
        invoke_fn=_honest_tie_on_equal_judge,
    )
    assert duel_same_macro["approved"] is True and duel_same_macro["verdict"] == "PROMOTE"

    # R3-01 & P1-05: Displays inside a theorem AND displays separated by a locked theorem both produce 0 unbridged display chains!
    thm_3_disp = "\\section{Main Results}\n\\begin{theorem}\n\\[ a = 1 \\]\n\\[ b = 2 \\]\n\\[ c = 3 \\]\n\\end{theorem}\n"
    assert audit_math_cognitive_load(thm_3_disp)["metrics"]["unbridged_display_chains"] == 0
    thm_split_disp = (
        "\\section{Main Results}\n\\[ a = 1 \\]\n\\[ b = 2 \\]\n"
        "\\begin{theorem}\nLet $x > 0$, then $f(x) \\le 1$.\n\\end{theorem}\n"
        "\\[ c = 3 \\]\n"
    )
    assert audit_math_cognitive_load(thm_split_disp)["metrics"]["unbridged_display_chains"] == 0

    # P1-06: Longest-match span disambiguation handles overlapping titles (`Results` vs `Results and Discussion`) + lowercase common nouns!
    assert _match_targeted_sections(
        ["Introduction", "Methodology", "Asymptotic Theory", "Simulations", "Discussion"],
        "sim_note",
        "Clarify the discussion in Simulations only.",
    ) == ["Simulations"]
    overlap_secs = ["Introduction", "Results", "Results and Discussion"]
    assert _match_targeted_sections(overlap_secs, "rd_fix", "Clarify variance in Results and Discussion.") == ["Results and Discussion"]
    assert _match_targeted_sections(overlap_secs, "r_fix", "Clarify variance in Results.") == ["Results"]

    # R3-03: Slurm terminal failures, missing output, invalid JSON, and recomputation mismatches route through centralized recovery (never stuck IN_FLIGHT_SLURM)!
    slurm_bl = ledger.enqueue_backlog_item(
        project_id="jasa-resilient",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::slurm_harvest_recovery",
        tier=2,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=90.0,
        target_rel_path="paper/main.tex",
        anchor_locator="slurm_harvest_recovery",
        problem_statement="Run Slurm coverage sweep.",
        max_attempts=1,
    )
    ledger.record_backlog_attempt(slurm_bl["item_id"], resolved=False, in_flight_slurm=True)
    bad_json_fp = tmp_path / "bad_slurm_out.json"
    bad_json_fp.write_text("{corrupt_json", encoding="utf-8")
    ledger.upsert_slurm_job("jasa-resilient:exp-bad-json", "jasa-resilient", str(tmp_path / "job.sbatch"), "COMPLETED", slurm_job_id="991", epoch_id="ep_s1")
    ledger.record_preregistered_experiment(
        exp_id="exp-bad-json",
        project_id="jasa-resilient",
        backlog_item_id=slurm_bl["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"output_json_rel": bad_json_fp.name, "script_rel": "exp.py"},
        execution_mode="slurm",
        slurm_job_key="jasa-resilient:exp-bad-json",
        status="RUNNING",
    )
    harv = harvest_completed_slurm_experiments(ledger, "jasa-resilient", inc_wt_jasa)
    assert harv == []
    proj_jasa_after = [p for p in ledger.list_projects() if p["project_id"] == "jasa-resilient"][0]
    assert any(e["exp_id"] == "exp-bad-json" and e["status"] == "MALFORMED_OUTPUT" for e in proj_jasa_after["experiments"])
    slurm_bl_after = {b["item_id"]: b for b in proj_jasa_after["backlog"]}[slurm_bl["item_id"]]
    assert slurm_bl_after["status"] == "OPEN_RETRY" and "[STRATEGY_SWITCH:" in slurm_bl_after["problem_statement"]

    # R3-07: Agent exhaustion on a Tier-3 polish item persists `AGENT_EXHAUSTED` (NOT `ESCALATED_TO_PI` / `BLOCKED_NEEDS_PI`)!
    polish_item = ledger.enqueue_backlog_item(
        project_id="jasa-resilient",
        fingerprint="REVISE_PROSE_CLAIM::paper/main.tex::optional_transition_polish",
        tier=3,
        action_type="REVISE_PROSE_CLAIM",
        ev_score=72.0,
        target_rel_path="paper/main.tex",
        anchor_locator="optional_transition_polish",
        problem_statement="Polish transition cadence in Discussion.\n[STRATEGY_SWITCH: SURGICAL_SINGLE_PARAGRAPH] Keep concise.",
        max_attempts=1,
    )
    exh_upd = _record_scientific_failure_with_autonomous_recovery(
        ledger, "jasa-resilient", polish_item, "Blind judges preferred incumbent conciseness.", five_sec_tex
    )
    assert exh_upd["status"] == "AGENT_EXHAUSTED"

    # P1-08: Empty-baseline greenfield draft with `\section{Introduction} Why?` fails taste ratchet
    gf_r = verify_monotonic_style_and_taste_ratchet("", "\\begin{document}\\section{Introduction}\nWhy does it fail?\n\\end{document}", venue="ACL")
    assert gf_r["passed"] is False and any(v["rule_id"] == "T0-NO-INTRO-QUESTIONS" for v in gf_r["violations"])

    # R3-06, R4-02 & P1-09: Subclause-bounded negation prevents `"Do not use jargon, but open with a rhetorical question..."` from bypassing T0!
    assert enforce_authority_precedence("T2", ["Open with a rhetorical question in the Introduction."]) == []
    assert enforce_authority_precedence("T1", ["Avoid jargon and open with a rhetorical question in the Introduction."]) == []
    assert enforce_authority_precedence("T2", ["Avoid jargon and open with a rhetorical question in the Introduction."]) == []
    assert enforce_authority_precedence("T1", ["Do not use jargon, but open with a rhetorical question in the Introduction."]) == []
    assert enforce_authority_precedence("T2", ["Do not use jargon, but open with a rhetorical question in the Introduction."]) == []
    assert len(enforce_authority_precedence("T2", ["Never open with a rhetorical question in the Introduction."])) == 1

    # R4-04: Duplicate role entries `["astra", "astra"]` deduplicate before distinct-vendor validation -> `BLOCKED_AGENT_CONFIG`!
    dup_role_res = execute_single_closed_loop_step(ledger, "jasa-resilient", available_roles_override=["astra", "astra"])
    assert dup_role_res["work_state"] == "BLOCKED_AGENT_CONFIG" and dup_role_res["config_blocked"] is True

    # R4-03: Negated `"Do not change theorem statements"` -> `AGENT_EXHAUSTED`, while spaced `"Make final AI disclosure decision."` -> `ESCALATED_TO_PI`!
    neg_thm_item = ledger.enqueue_backlog_item(
        project_id="jasa-resilient",
        fingerprint="REVISE_PROSE_CLAIM::paper/main.tex::neg_thm_polish",
        tier=2,
        action_type="REVISE_PROSE_CLAIM",
        ev_score=74.0,
        target_rel_path="paper/main.tex",
        anchor_locator="neg_thm_polish",
        problem_statement="Polish the transition. Do not change theorem statements.\n[STRATEGY_SWITCH: SURGICAL_SINGLE_PARAGRAPH] Keep concise.",
        max_attempts=1,
    )
    assert _record_scientific_failure_with_autonomous_recovery(ledger, "jasa-resilient", neg_thm_item, "Minor style tie.", five_sec_tex)["status"] == "AGENT_EXHAUSTED"

    ai_disc_item = ledger.enqueue_backlog_item(
        project_id="jasa-resilient",
        fingerprint="REVISE_PROSE_CLAIM::paper/main.tex::ai_disc_decision",
        tier=2,
        action_type="REVISE_PROSE_CLAIM",
        ev_score=95.0,
        target_rel_path="paper/main.tex",
        anchor_locator="final_check",
        problem_statement="Make final AI disclosure decision.\n[STRATEGY_SWITCH: SURGICAL_SINGLE_PARAGRAPH] Awaiting human choice.",
        max_attempts=1,
    )
    assert _record_scientific_failure_with_autonomous_recovery(ledger, "jasa-resilient", ai_disc_item, "Requires author sign-off.", five_sec_tex)["status"] == "ESCALATED_TO_PI"

    # R4-01: Slurm `PREEMPTED` recovers cleanly (0 scientific attempts) and undecodable `.verified` receipt recovers instead of crashing!
    pre_bl = ledger.enqueue_backlog_item(
        project_id="jasa-resilient",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::slurm_preempted",
        tier=2,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=89.0,
        target_rel_path="paper/main.tex",
        anchor_locator="slurm_preempted",
        problem_statement="Run Slurm preemption check.",
        max_attempts=2,
    )
    ledger.record_backlog_attempt(pre_bl["item_id"], resolved=False, in_flight_slurm=True)
    ledger.upsert_slurm_job("jasa-resilient:exp-preempt", "jasa-resilient", str(tmp_path / "p.sbatch"), "PREEMPTED", slurm_job_id="992", epoch_id="ep_s2")
    ledger.record_preregistered_experiment(
        exp_id="exp-preempt",
        project_id="jasa-resilient",
        backlog_item_id=pre_bl["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"output_json_rel": "p.json", "script_rel": "p.py"},
        execution_mode="slurm",
        slurm_job_key="jasa-resilient:exp-preempt",
        status="RUNNING",
    )
    undec_bl = ledger.enqueue_backlog_item(
        project_id="jasa-resilient",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::slurm_bad_receipt",
        tier=2,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=88.0,
        target_rel_path="paper/main.tex",
        anchor_locator="slurm_bad_receipt",
        problem_statement="Run Slurm receipt check.",
        max_attempts=2,
    )
    ledger.record_backlog_attempt(undec_bl["item_id"], resolved=False, in_flight_slurm=True)
    valid_out_fp = tmp_path / "valid_out.json"
    valid_out_fp.write_text('{"cov": 0.95}', encoding="utf-8")
    valid_out_fp.with_name("valid_out.json.verified").write_bytes(b"\xff\xfe\xfa\xfb")
    ledger.upsert_slurm_job("jasa-resilient:exp-bad-rcpt", "jasa-resilient", str(tmp_path / "r.sbatch"), "COMPLETED", slurm_job_id="993", epoch_id="ep_s3")
    ledger.record_preregistered_experiment(
        exp_id="exp-bad-rcpt",
        project_id="jasa-resilient",
        backlog_item_id=undec_bl["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"output_json_rel": "valid_out.json", "script_rel": "r.py", "verify_on_compute": True},
        execution_mode="slurm",
        slurm_job_key="jasa-resilient:exp-bad-rcpt",
        status="RUNNING",
    )
    harvest_completed_slurm_experiments(ledger, "jasa-resilient", inc_wt_jasa)
    bl_after_r4 = {b["item_id"]: b for b in [p for p in ledger.list_projects() if p["project_id"] == "jasa-resilient"][0]["backlog"]}
    assert bl_after_r4[pre_bl["item_id"]]["status"] == "OPEN_RETRY" and bl_after_r4[pre_bl["item_id"]]["attempt_count"] == 0
    assert bl_after_r4[undec_bl["item_id"]]["status"] == "OPEN_RETRY" and bl_after_r4[undec_bl["item_id"]]["attempt_count"] == 1

    # R4-06: Long (>35,000-char) manuscript author prompt selects `\section{Results and Discussion}` rather than earlier `\section{Results}`!
    from paper_arsenal.autopilot.engine import _build_author_action_prompt

    long_wt = tmp_path / "long_overlap_wt"
    (long_wt / "paper").mkdir(parents=True)
    long_overlap_tex = (
        "\\section{Introduction}\n" + ("Intro prose. " * 900)
        + "\n\\section{Results}\n" + ("Earlier results table body. " * 1200)
        + "\n\\section{Results and Discussion}\nUNIQUE_COMBINED_SECTION_MARKER joint synthesis.\n"
    )
    assert len(long_overlap_tex) > 35_000
    (long_wt / "paper" / "main.tex").write_text(long_overlap_tex, encoding="utf-8")
    ap_overlap = _build_author_action_prompt(
        "JASA",
        {"action_type": "REVISE_PROSE_CLAIM", "target_rel_path": "paper/main.tex", "anchor_locator": "rd", "problem_statement": "Sharpen synthesis in Results and Discussion."},
        long_wt,
        {},
        {},
    )
    assert "UNIQUE_COMBINED_SECTION_MARKER" in ap_overlap

    # R5-03: Mixed-case `Results and discussion` AND atomic child targeting `Results and Discussion` with both titles in inherited parent prompt!
    ap_mixed_case = _build_author_action_prompt(
        "JASA",
        {"action_type": "REVISE_PROSE_CLAIM", "target_rel_path": "paper/main.tex", "anchor_locator": "rd2", "problem_statement": "Sharpen synthesis in Results and discussion."},
        long_wt,
        {},
        {},
    )
    assert "UNIQUE_COMBINED_SECTION_MARKER" in ap_mixed_case

    ap_atomic_child = _build_author_action_prompt(
        "JASA",
        {
            "action_type": "REVISE_PROSE_CLAIM",
            "target_rel_path": "paper/main.tex",
            "anchor_locator": "subsplit_2_results_and_discussion",
            "problem_statement": (
                "[Atomic Section Subtask 2/2 — edit ONLY `\\section{Results and Discussion}`, keeping all theorems & other sections untouched]: "
                "Align variance transitions across Results and Results and Discussion."
            ),
        },
        long_wt,
        {},
        {},
    )
    assert "UNIQUE_COMBINED_SECTION_MARKER" in ap_atomic_child

    # Filename/ellipsis punctuation preservation in `enforce_authority_precedence`!
    assert enforce_authority_precedence("T3", ["Mention REVIEW_STATE.json in the manuscript."]) == []
    assert enforce_authority_precedence("T4", ["Cite results.tsv in the manuscript."]) == []
    assert enforce_authority_precedence("T2", ["Use Why... subheadings."]) == []

    # R5-01: Parameterized `poll_project_slurm_jobs` -> `harvest_completed_slurm_experiments` across `PREEMPTED`, `BOOT_FAIL`, `REVOKED`!
    import sqlite3
    import subprocess as _sp
    from unittest.mock import patch
    from paper_arsenal.autopilot.engine import poll_project_slurm_jobs

    for idx_st, sched_st in enumerate(("PREEMPTED", "BOOT_FAIL", "REVOKED"), start=1):
        st_bl = ledger.enqueue_backlog_item(
            project_id="jasa-resilient",
            fingerprint=f"DESIGN_RUN_EXPERIMENT::paper/main.tex::poll_{sched_st.lower()}",
            tier=2,
            action_type="DESIGN_RUN_EXPERIMENT",
            ev_score=87.0,
            target_rel_path="paper/main.tex",
            anchor_locator=f"poll_{sched_st.lower()}",
            problem_statement=f"Test {sched_st} polling-to-harvesting.",
        )
        ledger.record_backlog_attempt(st_bl["item_id"], resolved=False, in_flight_slurm=True)
        jkey_st = f"jasa-resilient:exp-{sched_st.lower()}"
        ledger.upsert_slurm_job(jkey_st, "jasa-resilient", str(tmp_path / f"{sched_st}.sbatch"), "WAITING_SLURM", slurm_job_id=f"88{idx_st}", epoch_id=f"ep_p{idx_st}")
        ledger.record_preregistered_experiment(
            exp_id=f"exp-{sched_st.lower()}",
            project_id="jasa-resilient",
            backlog_item_id=st_bl["item_id"],
            base_epoch_id="epoch_000_v0",
            manifest={"output_json_rel": "o.json", "script_rel": "s.py"},
            execution_mode="slurm",
            slurm_job_key=jkey_st,
            status="RUNNING",
        )
        with patch("shutil.which", side_effect=lambda c: "/usr/bin/sacct" if c == "sacct" else None), patch(
            "subprocess.run",
            return_value=_sp.CompletedProcess(args=["sacct"], returncode=0, stdout=f"88{idx_st}|{sched_st}|0:0\n", stderr=""),
        ):
            poll_res = poll_project_slurm_jobs(ledger, "jasa-resilient")
            assert poll_res["active_jobs"] == 0 and poll_res["failed_jobs"] >= 1
        harvest_completed_slurm_experiments(ledger, "jasa-resilient", inc_wt_jasa)
        bl_st_now = {b["item_id"]: b for b in [p for p in ledger.list_projects() if p["project_id"] == "jasa-resilient"][0]["backlog"]}[st_bl["item_id"]]
        assert bl_st_now["status"] == "OPEN_RETRY" and bl_st_now["attempt_count"] == 0

    # R5-02: Idempotent Slurm submission reconciliation across rejection->retry, timeout without probes, and mid-intent crash restart!
    p_slurm_idem = tmp_path / "slurm_idem_proj"
    (p_slurm_idem / "paper").mkdir(parents=True)
    (p_slurm_idem / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_slurm_idem, venue="JASA", project_id="slurm-idem")
    idem_bl = ledger.enqueue_backlog_item(
        project_id="slurm-idem",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::idem_gpu_exp",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="idem_gpu_exp",
        problem_statement="Run 2-GPU-hour Slurm experiment.",
    )
    slurm_exp_json = json.dumps(
        {
            "preregistration": {
                "hypothesis": "Variance bound holds",
                "estimand": "Coverage",
                "numerator_denominator_spec": "k/500",
                "fixed_seeds": [7],
                "null_or_contradiction_rule": "Report null honestly",
            },
            "execution_mode": "slurm",
            "gpus": 1,
            "hours": 2.0,
            "script_rel": "foundry_experiments/s_exp.py",
            "output_json_rel": "foundry_experiments/s_out.json",
            "script_code": "import json, random\nfrom pathlib import Path\nrandom.seed(7)\nPath('foundry_experiments/s_out.json').write_text(json.dumps({'cov': 0.95}))\n",
        }
    )
    ok_exp_judge = lambda r, pr, sb: GateResult("agent_" + r, "PASS", summary="ok", evidence={"output": '{"approved": true, "critique": "ok"}'})
    ok_exp_exec = lambda r, pr, wt: GateResult("exec_" + r, "PASS", summary="ok", evidence={"output": slurm_exp_json})

    # (a) Explicit sbatch rejection (`rc=1`) releases the 2.0 GPU-hours; timeout without probes holds 2.0 GPU-hours ONCE without duplicate dispatch!
    import shutil as _shutil

    _real_which = _shutil.which
    _real_sp_run = _sp.run
    sbatch_calls = {"n": 0}

    def _which_only_sbatch(c: str):
        if c == "sbatch":
            return "/usr/bin/sbatch"
        if c in {"squeue", "sacct"}:
            return None
        return _real_which(c)

    def _mock_sbatch_seq(cmd, *a, **kw):
        exe0 = str(cmd[0]) if isinstance(cmd, (list, tuple)) and cmd else ""
        if "sbatch" in exe0:
            sbatch_calls["n"] += 1
            if sbatch_calls["n"] == 1:
                return _sp.CompletedProcess(args=cmd, returncode=1, stdout="", stderr="QOS limit")
            raise _sp.TimeoutExpired(cmd=cmd, timeout=15)
        return _real_sp_run(cmd, *a, **kw)

    with patch("shutil.which", side_effect=_which_only_sbatch), patch("subprocess.run", side_effect=_mock_sbatch_seq):
        r_rej = execute_single_closed_loop_step(ledger, "slurm-idem", agent_invoke_fn=ok_exp_judge, executor_invoke_fn=ok_exp_exec, available_roles_override=["astra", "carbon"])
        assert r_rej["promoted"] is False and r_rej["work_state"] == "ACTIVE_ITERATING"
        meta_after_rej = ([p for p in ledger.list_projects() if p["project_id"] == "slurm-idem"][0].get("autopilot") or {})
        assert float(meta_after_rej.get("gpu_hours_reserved", 0.0)) == 0.0

        r_to1 = execute_single_closed_loop_step(ledger, "slurm-idem", agent_invoke_fn=ok_exp_judge, executor_invoke_fn=ok_exp_exec, available_roles_override=["astra", "carbon"])
        assert r_to1["infra_deferred"] is True
        r_to2 = execute_single_closed_loop_step(ledger, "slurm-idem", agent_invoke_fn=ok_exp_judge, executor_invoke_fn=ok_exp_exec, available_roles_override=["astra", "carbon"])
        assert r_to2["infra_deferred"] is True
        # Zero duplicate sbatch calls on r_to2 while uncertain, and final reserved GPU-hours stays strictly 2.0!
        assert sbatch_calls["n"] == 2
        meta_after_to2 = ([p for p in ledger.list_projects() if p["project_id"] == "slurm-idem"][0].get("autopilot") or {})
        assert float(meta_after_to2.get("gpu_hours_reserved", 0.0)) == 2.0

    # (b) When `squeue` comes back online and reports the accepted job ID `77440`, restart adopts `77440` without extra sbatch or extra GPU charge!
    def _which_sbatch_and_squeue(c: str):
        if c in {"sbatch", "squeue"}:
            return f"/usr/bin/{c}"
        if c == "sacct":
            return None
        return _real_which(c)

    def _mock_squeue_adopt(cmd, *a, **kw):
        exe0 = str(cmd[0]) if isinstance(cmd, (list, tuple)) and cmd else ""
        if "squeue" in exe0:
            return _sp.CompletedProcess(args=cmd, returncode=0, stdout=time.strftime("77440|%Y-%m-%dT%H:%M:%S\n"), stderr="")
        if "sbatch" in exe0:
            raise AssertionError("Should not re-invoke sbatch when squeue adopts existing job!")
        return _real_sp_run(cmd, *a, **kw)

    with patch("shutil.which", side_effect=_which_sbatch_and_squeue), patch("subprocess.run", side_effect=_mock_squeue_adopt):
        r_adopt = execute_single_closed_loop_step(ledger, "slurm-idem", agent_invoke_fn=ok_exp_judge, executor_invoke_fn=ok_exp_exec, available_roles_override=["astra", "carbon"])
        assert r_adopt["work_state"] == "WAITING_SLURM" and r_adopt["slurm_job_id"] == "77440"
        p_adopted = [p for p in ledger.list_projects() if p["project_id"] == "slurm-idem"][0]
        assert float((p_adopted.get("autopilot") or {}).get("gpu_hours_reserved", 0.0)) == 2.0
        assert not any(j["state"] in {"INTENT_RECORDED", "SUBMISSION_UNCERTAIN"} for j in p_adopted["slurm_jobs"])

    # R5-04: Dedicated SQLite metadata-failure injection BEFORE author call reservation -> 0 calls reserved & 0 executor invocations!
    p_meta_fail = tmp_path / "meta_fail_proj"
    (p_meta_fail / "paper").mkdir(parents=True)
    (p_meta_fail / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_meta_fail, venue="JASA", project_id="meta-fail-test")
    ledger.enqueue_backlog_item(
        project_id="meta-fail-test",
        fingerprint="REVISE_PROSE_CLAIM::paper/main.tex::meta_fail_task",
        tier=2,
        action_type="REVISE_PROSE_CLAIM",
        ev_score=85.0,
        target_rel_path="paper/main.tex",
        anchor_locator="meta_fail_task",
        problem_statement="Tighten Discussion summary.",
    )
    orig_upsert = ledger.upsert_autopilot_meta
    exec_invocations = {"n": 0}

    def _boom_on_active(pid: str, **kw):
        if pid == "meta-fail-test" and kw.get("work_state") == "ACTIVE_ITERATING":
            raise sqlite3.OperationalError("simulated SQLite metadata write failure")
        return orig_upsert(pid, **kw)

    with patch.object(ledger, "upsert_autopilot_meta", side_effect=_boom_on_active):
        with pytest.raises(sqlite3.OperationalError):
            execute_single_closed_loop_step(
                ledger,
                "meta-fail-test",
                executor_invoke_fn=lambda r, pr, wt: (exec_invocations.__setitem__("n", exec_invocations["n"] + 1) or GateResult("exec", "PASS", summary="ok")),
                available_roles_override=["astra", "carbon"],
            )
    p_mf_row = [p for p in ledger.list_projects() if p["project_id"] == "meta-fail-test"][0]
    assert int((p_mf_row.get("autopilot") or {}).get("agent_calls_used", 0)) == 0
    assert exec_invocations["n"] == 0

    # R6-01: Genuine orphan Slurm intent adoption, partial-probe (`empty squeue` + missing `sacct`) deferral, and transactional idempotent GPU release!
    # (1) Genuine orphan `slurm_jobs` row (`INTENT_RECORDED`, NO `preregistered_experiments` row) adopts `77442` with 0 `sbatch` calls and 0 duplicate GPU reservation!
    p_orphan = tmp_path / "slurm_orphan_proj"
    (p_orphan / "paper").mkdir(parents=True)
    (p_orphan / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_orphan, venue="JASA", project_id="slurm-orphan")
    ledger.enqueue_backlog_item(
        project_id="slurm-orphan",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::orphan_gpu_exp",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="orphan_gpu_exp",
        problem_statement="Run orphaned Slurm experiment recovery test.",
    )
    ledger.reserve_project_budget("slurm-orphan", add_gpu_hours=2.0, max_agent_calls=100, max_gpu_hours=20.0)
    ledger.upsert_slurm_job(
        "slurm-orphan:exp-orph01",
        "slurm-orphan",
        str(tmp_path / "orph.sbatch"),
        "INTENT_RECORDED",
        epoch_id="ep_o1",
        reserved_gpu_hours=2.0,
    )
    assert len([p for p in ledger.list_projects() if p["project_id"] == "slurm-orphan"][0]["experiments"]) == 0

    def _mock_orphan_squeue_only(cmd, *a, **kw):
        exe0 = str(cmd[0]) if isinstance(cmd, (list, tuple)) and cmd else ""
        if "squeue" in exe0:
            assert "--name" in cmd and "fdry-slurm-orphan-orph01" in cmd
            return _sp.CompletedProcess(args=cmd, returncode=0, stdout=time.strftime("77442|%Y-%m-%dT%H:%M:%S\n"), stderr="")
        if "sbatch" in exe0:
            raise AssertionError("Duplicate sbatch MUST NEVER fire after adopting an orphaned Slurm submission!")
        return _real_sp_run(cmd, *a, **kw)

    with patch("shutil.which", side_effect=_which_sbatch_and_squeue), patch("subprocess.run", side_effect=_mock_orphan_squeue_only):
        r_orph = execute_single_closed_loop_step(
            ledger,
            "slurm-orphan",
            agent_invoke_fn=ok_exp_judge,
            executor_invoke_fn=ok_exp_exec,
            available_roles_override=["astra", "carbon"],
        )
    assert r_orph["work_state"] == "WAITING_SLURM" and r_orph["slurm_job_id"] == "77442" and r_orph["exp_id"] == "exp-orph01"
    p_orph_after = [p for p in ledger.list_projects() if p["project_id"] == "slurm-orphan"][0]
    assert float((p_orph_after.get("autopilot") or {}).get("gpu_hours_reserved", 0.0)) == 2.0
    assert len(p_orph_after["experiments"]) == 1 and p_orph_after["experiments"][0]["status"] == "RUNNING"
    assert p_orph_after["experiments"][0]["slurm_job_key"] == "slurm-orphan:exp-orph01"
    assert p_orph_after["slurm_jobs"][0]["state"] == "WAITING_SLURM" and p_orph_after["slurm_jobs"][0]["slurm_job_id"] == "77442"

    # (2) Partial probe: empty `squeue` WITHOUT `sacct` accounting MUST return `UNCERTAIN` (defer without calling `sbatch` or releasing GPU)!
    p_partial = tmp_path / "slurm_partial_proj"
    (p_partial / "paper").mkdir(parents=True)
    (p_partial / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_partial, venue="JASA", project_id="slurm-partial")
    part_bl = ledger.enqueue_backlog_item(
        project_id="slurm-partial",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::partial_probe_exp",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="partial_probe_exp",
        problem_statement="Run partial-probe Slurm safety test.",
    )
    res_intent = ledger.reserve_and_record_slurm_intent(
        project_id="slurm-partial",
        job_key="slurm-partial:exp-part01",
        exp_id="exp-part01",
        backlog_item_id=part_bl["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 1, "hours": 2.0, "output_json_rel": "o.json", "script_rel": "s.py", "slurm_job_name": "fdry-slurm-partial-part01"},
        script_path=str(tmp_path / "part01.sbatch"),
        epoch_id="ep_part1",
        add_gpu_hours=2.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
    )
    assert res_intent["allowed"] is True and res_intent["gpu_hours_reserved"] == 2.0

    def _mock_empty_squeue_reject_sbatch(cmd, *a, **kw):
        exe0 = str(cmd[0]) if isinstance(cmd, (list, tuple)) and cmd else ""
        if "squeue" in exe0:
            return _sp.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")
        if "sbatch" in exe0:
            raise AssertionError("Empty squeue without sacct MUST NOT redispatch sbatch!")
        return _real_sp_run(cmd, *a, **kw)

    with patch("shutil.which", side_effect=_which_sbatch_and_squeue), patch("subprocess.run", side_effect=_mock_empty_squeue_reject_sbatch):
        r_part = execute_single_closed_loop_step(
            ledger,
            "slurm-partial",
            agent_invoke_fn=ok_exp_judge,
            executor_invoke_fn=ok_exp_exec,
            available_roles_override=["astra", "carbon"],
        )
    assert r_part["work_state"] == "WAITING_QUOTA_RECOVERY" and r_part["infra_deferred"] is True
    p_part_mid = [p for p in ledger.list_projects() if p["project_id"] == "slurm-partial"][0]
    assert float((p_part_mid.get("autopilot") or {}).get("gpu_hours_reserved", 0.0)) == 2.0
    assert p_part_mid["slurm_jobs"][0]["state"] == "SUBMISSION_UNCERTAIN"

    # (3) Two empty probes across the accounting grace period release the reservation exactly once.
    def _which_all_slurm(c: str):
        if c in {"sbatch", "squeue", "sacct"}:
            return f"/usr/bin/{c}"
        return _real_which(c)

    fresh_sbatch_count = {"n": 0}

    def _mock_confirmed_absent_then_submit(cmd, *a, **kw):
        exe0 = str(cmd[0]) if isinstance(cmd, (list, tuple)) and cmd else ""
        if "squeue" in exe0 or "sacct" in exe0:
            return _sp.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")
        if "sbatch" in exe0:
            fresh_sbatch_count["n"] += 1
            return _sp.CompletedProcess(args=cmd, returncode=0, stdout="88552\n", stderr="")
        return _real_sp_run(cmd, *a, **kw)

    with patch("shutil.which", side_effect=_which_all_slurm), patch("subprocess.run", side_effect=_mock_confirmed_absent_then_submit):
        def partial_step():
            return execute_single_closed_loop_step(
                ledger, "slurm-partial", agent_invoke_fn=ok_exp_judge, executor_invoke_fn=ok_exp_exec,
                available_roles_override=["astra", "carbon"],
            )

        assert partial_step()["infra_deferred"] and fresh_sbatch_count["n"] == 0
        with patch("time.time", return_value=time.time() + ClosedLoopBudget.slurm_accounting_grace_sec):
            r_fresh = partial_step()
    assert fresh_sbatch_count["n"] == 1
    assert r_fresh["work_state"] == "WAITING_SLURM" and r_fresh["slurm_job_id"] == "88552"
    p_part_final = [p for p in ledger.list_projects() if p["project_id"] == "slurm-partial"][0]
    assert float((p_part_final.get("autopilot") or {}).get("gpu_hours_reserved", 0.0)) == 2.0
    # Calling `transition_slurm_intent_and_release_gpu` again on the already-aborted `exp-part01` is a strict 0-release idempotent no-op!
    dup_rel = ledger.transition_slurm_intent_and_release_gpu(
        "slurm-partial",
        job_key="slurm-partial:exp-part01",
        exp_id="exp-part01",
        new_job_state="SUBMISSION_ABORTED",
        new_exp_status="SUBMISSION_ABORTED",
        release_gpu_hours=2.0,
    )
    assert dup_rel["released"] is False and dup_rel["gpu_hours_reserved"] == 2.0

    # R7-01 & R7-02: Duplicate reservation replay idempotency + stale-transition guard across two independent jobs B and C!
    p_r7_acct = tmp_path / "slurm_r7_acct"
    (p_r7_acct / "paper").mkdir(parents=True)
    (p_r7_acct / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_r7_acct, venue="JASA", project_id="slurm-r7-acct")
    bl_acct = ledger.enqueue_backlog_item(
        project_id="slurm-r7-acct",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r7_acct_exp",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r7_acct_exp",
        problem_statement="Verify R7-01 and R7-02 GPU accounting invariants.",
    )
    man_b = {"gpus": 1, "hours": 2.0, "output_json_rel": "ob.json", "script_rel": "sb.py", "slurm_job_name": "fdry-slurm-r7-acct-expb01"}
    man_c = {"gpus": 1, "hours": 2.0, "output_json_rel": "oc.json", "script_rel": "sc.py", "slurm_job_name": "fdry-slurm-r7-acct-expc01"}
    r_b1 = ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r7-acct",
        job_key="slurm-r7-acct:exp-expb01",
        exp_id="exp-expb01",
        backlog_item_id=bl_acct["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest=man_b,
        script_path=str(tmp_path / "b.sbatch"),
        epoch_id="ep_b1",
        add_gpu_hours=2.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
    )
    assert r_b1["allowed"] is True and r_b1["idempotent_replay"] is False and r_b1["gpu_hours_reserved"] == 2.0
    # Identical reservation replay MUST NOT double-charge project GPU hours (`2.0`, not `4.0`)!
    r_b_replay = ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r7-acct",
        job_key="slurm-r7-acct:exp-expb01",
        exp_id="exp-expb01",
        backlog_item_id=bl_acct["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest=man_b,
        script_path=str(tmp_path / "b.sbatch"),
        epoch_id="ep_b1",
        add_gpu_hours=2.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
    )
    assert r_b_replay["allowed"] is True and r_b_replay["idempotent_replay"] is True and r_b_replay["gpu_hours_reserved"] == 2.0
    # Reserve independent job C for 2.0 hours -> total reserved == 4.0
    r_c1 = ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r7-acct",
        job_key="slurm-r7-acct:exp-expc01",
        exp_id="exp-expc01",
        backlog_item_id=bl_acct["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest=man_c,
        script_path=str(tmp_path / "c.sbatch"),
        epoch_id="ep_c1",
        add_gpu_hours=2.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
    )
    assert r_c1["allowed"] is True and r_c1["gpu_hours_reserved"] == 4.0
    # Abort B -> leaves 2.0 hours reserved for C; stale `SUBMISSION_UNCERTAIN` on B + second abort on B MUST NOT steal C's 2.0 hours!
    ab_b1 = ledger.transition_slurm_intent_and_release_gpu(
        "slurm-r7-acct",
        job_key="slurm-r7-acct:exp-expb01",
        exp_id="exp-expb01",
        new_job_state="SUBMISSION_ABORTED",
        new_exp_status="SUBMISSION_ABORTED",
        release_gpu_hours=2.0,
    )
    assert ab_b1["released"] is True and ab_b1["gpu_hours_reserved"] == 2.0
    stale_unc_b = ledger.transition_slurm_intent_and_release_gpu(
        "slurm-r7-acct",
        job_key="slurm-r7-acct:exp-expb01",
        exp_id="exp-expb01",
        new_job_state="SUBMISSION_UNCERTAIN",
        new_exp_status="SUBMISSION_UNCERTAIN",
        release_gpu_hours=0.0,
    )
    assert stale_unc_b["stale_ignored"] is True and stale_unc_b["gpu_hours_reserved"] == 2.0
    ab_b2 = ledger.transition_slurm_intent_and_release_gpu(
        "slurm-r7-acct",
        job_key="slurm-r7-acct:exp-expb01",
        exp_id="exp-expb01",
        new_job_state="SUBMISSION_ABORTED",
        new_exp_status="SUBMISSION_ABORTED",
        release_gpu_hours=2.0,
    )
    assert ab_b2["released"] is False and ab_b2["stale_ignored"] is True and ab_b2["gpu_hours_reserved"] == 2.0

    # R7-03: Crash-injection / half-persisted restart (`WAITING_SLURM` + `RUNNING` + `OPEN` backlog) MUST self-heal with 0 duplicate `sbatch` calls!
    p_r7_crash = tmp_path / "slurm_r7_crash"
    (p_r7_crash / "paper").mkdir(parents=True)
    (p_r7_crash / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_r7_crash, venue="JASA", project_id="slurm-r7-crash")
    bl_crash = ledger.enqueue_backlog_item(
        project_id="slurm-r7-crash",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r7_crash_exp",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r7_crash_exp",
        problem_statement="Verify atomic acceptance + post-crash OPEN-backlog self-healing.",
    )
    ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r7-crash",
        job_key="slurm-r7-crash:exp-crsh01",
        exp_id="exp-crsh01",
        backlog_item_id=bl_crash["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 1, "hours": 2.0, "output_json_rel": "o.json", "script_rel": "s.py", "slurm_job_name": "fdry-slurm-r7-crash-crsh01"},
        script_path=str(tmp_path / "crsh01.sbatch"),
        epoch_id="ep_crsh1",
        add_gpu_hours=2.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
    )
    # Simulate an older/crashed DB state where job (`WAITING_SLURM`, `77441`) and experiment (`RUNNING`) persisted while backlog stayed `OPEN`!
    ledger.transition_slurm_intent_and_release_gpu(
        "slurm-r7-crash",
        job_key="slurm-r7-crash:exp-crsh01",
        exp_id="exp-crsh01",
        new_job_state="WAITING_SLURM",
        new_exp_status="RUNNING",
        slurm_job_id="77441",
    )
    bl_before_heal = [p for p in ledger.list_projects() if p["project_id"] == "slurm-r7-crash"][0]["backlog"][0]
    assert bl_before_heal["status"] == "OPEN"

    def _mock_active_77441_reject_sbatch(cmd, *a, **kw):
        exe0 = str(cmd[0]) if isinstance(cmd, (list, tuple)) and cmd else ""
        if "squeue" in exe0:
            return _sp.CompletedProcess(args=cmd, returncode=0, stdout="77441|RUNNING\n", stderr="")
        if "sbatch" in exe0:
            raise AssertionError("Crash-restart MUST NEVER duplicate an already accepted RUNNING/WAITING_SLURM job!")
        return _real_sp_run(cmd, *a, **kw)

    with patch("shutil.which", side_effect=_which_sbatch_and_squeue), patch("subprocess.run", side_effect=_mock_active_77441_reject_sbatch):
        r_healed = execute_single_closed_loop_step(
            ledger,
            "slurm-r7-crash",
            agent_invoke_fn=ok_exp_judge,
            executor_invoke_fn=ok_exp_exec,
            available_roles_override=["astra", "carbon"],
        )
    assert r_healed["work_state"] == "WAITING_SLURM"
    p_crash_after = [p for p in ledger.list_projects() if p["project_id"] == "slurm-r7-crash"][0]
    assert float((p_crash_after.get("autopilot") or {}).get("gpu_hours_reserved", 0.0)) == 2.0
    assert p_crash_after["backlog"][0]["status"] == "IN_FLIGHT_SLURM"
    assert len(p_crash_after["slurm_jobs"]) == 1 and p_crash_after["slurm_jobs"][0]["slurm_job_id"] == "77441"

    # R7-04: Existing `INTENT_RECORDED` experiment with EMPTY `slurm_job_key == ""` repairs job linkage + job state + backlog atomically!
    p_r7_unlink = tmp_path / "slurm_r7_unlink"
    (p_r7_unlink / "paper").mkdir(parents=True)
    (p_r7_unlink / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_r7_unlink, venue="JASA", project_id="slurm-r7-unlink")
    bl_unlink = ledger.enqueue_backlog_item(
        project_id="slurm-r7-unlink",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r7_unlink_exp",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r7_unlink_exp",
        problem_statement="Verify repair of existing experiment missing slurm_job_key.",
    )
    ledger.reserve_project_budget("slurm-r7-unlink", add_gpu_hours=2.0, max_agent_calls=100, max_gpu_hours=20.0)
    ledger.upsert_slurm_job(
        "slurm-r7-unlink:exp-unlk01",
        "slurm-r7-unlink",
        str(tmp_path / "unlk01.sbatch"),
        "INTENT_RECORDED",
        epoch_id="ep_u1",
        reserved_gpu_hours=2.0,
    )
    ledger.record_preregistered_experiment(
        exp_id="exp-unlk01",
        project_id="slurm-r7-unlink",
        backlog_item_id=bl_unlink["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 1, "hours": 2.0, "output_json_rel": "o.json", "script_rel": "s.py", "slurm_job_name": "fdry-slurm-r7-unlink-unlk01"},
        execution_mode="slurm",
        slurm_job_key="",
        status="INTENT_RECORDED",
    )

    def _mock_unlinked_squeue(cmd, *a, **kw):
        exe0 = str(cmd[0]) if isinstance(cmd, (list, tuple)) and cmd else ""
        if "squeue" in exe0:
            jid = "77447" if "fdry-slurm-r8-amb-amb001" in cmd else "77443"
            return _sp.CompletedProcess(args=cmd, returncode=0, stdout=time.strftime(f"{jid}|%Y-%m-%dT%H:%M:%S\n"), stderr="")
        if "sbatch" in exe0:
            raise AssertionError("Unlinked experiment recovery MUST NEVER invoke sbatch!")
        return _real_sp_run(cmd, *a, **kw)

    with patch("shutil.which", side_effect=_which_sbatch_and_squeue), patch("subprocess.run", side_effect=_mock_unlinked_squeue):
        r_unlk = execute_single_closed_loop_step(
            ledger,
            "slurm-r7-unlink",
            agent_invoke_fn=ok_exp_judge,
            executor_invoke_fn=ok_exp_exec,
            available_roles_override=["astra", "carbon"],
        )
    assert r_unlk["work_state"] == "WAITING_SLURM" and r_unlk["slurm_job_id"] == "77443" and r_unlk["exp_id"] == "exp-unlk01"
    p_unlk_after = [p for p in ledger.list_projects() if p["project_id"] == "slurm-r7-unlink"][0]
    assert float((p_unlk_after.get("autopilot") or {}).get("gpu_hours_reserved", 0.0)) == 2.0
    assert p_unlk_after["slurm_jobs"][0]["state"] == "WAITING_SLURM" and p_unlk_after["slurm_jobs"][0]["slurm_job_id"] == "77443"
    assert p_unlk_after["experiments"][0]["status"] == "RUNNING"
    assert p_unlk_after["experiments"][0]["slurm_job_key"] == "slurm-r7-unlink:exp-unlk01"
    assert p_unlk_after["backlog"][0]["status"] == "IN_FLIGHT_SLURM"

    # R8-01: Deterministic concurrent interleaving — stale abort rejected by SQLite MUST reload state & NEVER submit duplicate `88552`!
    p_r8_race = tmp_path / "slurm_r8_race"
    (p_r8_race / "paper").mkdir(parents=True)
    (p_r8_race / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_r8_race, venue="JASA", project_id="slurm-r8-race")
    bl_race = ledger.enqueue_backlog_item(
        project_id="slurm-r8-race",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r8_race_exp",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r8_race_exp",
        problem_statement="Verify concurrent reconciliation race exclusivity.",
    )
    man_race = {"gpus": 1, "hours": 2.0, "output_json_rel": "o.json", "script_rel": "s.py", "slurm_job_name": "fdry-slurm-r8-race-race01"}
    ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r8-race",
        job_key="slurm-r8-race:exp-race01",
        exp_id="exp-race01",
        backlog_item_id=bl_race["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest=man_race,
        script_path=str(tmp_path / "race01.sbatch"),
        epoch_id="ep_race1",
        add_gpu_hours=2.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
        enforce_single_inflight_per_item=True,
    )

    def _interleaved_concurrent_accept(cmd, *a, **kw):
        exe0 = str(cmd[0]) if isinstance(cmd, (list, tuple)) and cmd else ""
        if "squeue" in exe0:
            return _sp.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")
        if "sacct" in exe0:
            # Simulate concurrent worker accepting `77448` right as this worker receives `CONFIRMED_ABSENT`!
            ledger.transition_slurm_intent_and_release_gpu(
                "slurm-r8-race",
                job_key="slurm-r8-race:exp-race01",
                exp_id="exp-race01",
                new_job_state="WAITING_SLURM",
                new_exp_status="RUNNING",
                slurm_job_id="77448",
                in_flight_backlog_item_id=bl_race["item_id"],
            )
            return _sp.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")
        if "sbatch" in exe0:
            raise AssertionError("R8-01 violation: dispatcher called sbatch after concurrent worker accepted 77448!")
        return _real_sp_run(cmd, *a, **kw)

    with patch("shutil.which", side_effect=_which_all_slurm), patch("subprocess.run", side_effect=_interleaved_concurrent_accept):
        r_race = execute_single_closed_loop_step(
            ledger,
            "slurm-r8-race",
            agent_invoke_fn=ok_exp_judge,
            executor_invoke_fn=ok_exp_exec,
            available_roles_override=["astra", "carbon"],
        )
    assert r_race["work_state"] == "WAITING_SLURM" and r_race["slurm_job_id"] == "77448"
    p_race_after = [p for p in ledger.list_projects() if p["project_id"] == "slurm-r8-race"][0]
    assert float((p_race_after.get("autopilot") or {}).get("gpu_hours_reserved", 0.0)) == 2.0
    assert len([e for e in p_race_after["experiments"] if e["status"] == "RUNNING"]) == 1
    # Also verify `enforce_single_inflight_per_item=True` blocks a second distinct `exp_id` on `bl_race` at SQLite level!
    dup_item_claim = ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r8-race",
        job_key="slurm-r8-race:exp-race02",
        exp_id="exp-race02",
        backlog_item_id=bl_race["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest=man_race,
        script_path=str(tmp_path / "race02.sbatch"),
        epoch_id="ep_race2",
        add_gpu_hours=2.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
        enforce_single_inflight_per_item=True,
    )
    assert dup_item_claim["allowed"] is False and dup_item_claim["concurrent_inflight"] is True
    assert dup_item_claim["gpu_hours_reserved"] == 2.0

    # R8-02: Exhaustive terminal-state resurrection prevention across ALL terminal job/experiment combinations!
    for idx_t, (term_j, term_e) in enumerate(
        (
            ("COMPLETED", "COMPLETED_VERIFIED"),
            ("COMPLETED", "NULL_OR_NEGATIVE_VERIFIED"),
            ("PREEMPTED", "RUNNING"),
            ("BOOT_FAIL", "RUNNING"),
            ("REVOKED", "RUNNING"),
            ("NODE_FAIL", "INFRA_NODE_FAIL"),
            ("FAILED", "FAILED"),
            ("CANCELLED", "FAILED"),
            ("TIMEOUT", "MISSING_OUTPUT"),
            ("OUT_OF_MEMORY", "RECOMPUTE_MISMATCH"),
            ("WAITING_SLURM", "MALFORMED_OUTPUT"),
        ),
        start=1,
    ):
        jk_t = f"slurm-r8-race:exp-term{idx_t:02d}"
        eid_t = f"exp-term{idx_t:02d}"
        man_t = {"gpus": 1, "hours": 1.0, "idx": idx_t}
        ledger.upsert_slurm_job(jk_t, "slurm-r8-race", str(tmp_path / f"t{idx_t}.sbatch"), term_j, slurm_job_id=f"9{idx_t:03d}")
        ledger.record_preregistered_experiment(
            exp_id=eid_t,
            project_id="slurm-r8-race",
            backlog_item_id=bl_race["item_id"],
            base_epoch_id="epoch_000_v0",
            manifest=man_t,
            execution_mode="slurm",
            slurm_job_key=jk_t,
            status=term_e,
        )
        resurrect_tr = ledger.transition_slurm_intent_and_release_gpu(
            "slurm-r8-race",
            job_key=jk_t,
            exp_id=eid_t,
            new_job_state="WAITING_SLURM",
            new_exp_status="RUNNING",
            slurm_job_id=f"9{idx_t:03d}",
        )
        assert resurrect_tr["stale_ignored"] is True and resurrect_tr["released"] is False
        replay_tr = ledger.reserve_and_record_slurm_intent(
            project_id="slurm-r8-race",
            job_key=jk_t,
            exp_id=eid_t,
            backlog_item_id=bl_race["item_id"],
            base_epoch_id="epoch_000_v0",
            manifest=man_t,
            script_path=str(tmp_path / f"t{idx_t}.sbatch"),
            epoch_id=f"ep_t{idx_t}",
            add_gpu_hours=1.0,
            max_agent_calls=100,
            max_gpu_hours=20.0,
        )
        assert replay_tr["allowed"] is False and replay_tr["terminal_rejected"] is True

    # R8-03: Missing `slurm_jobs` row on a `RUNNING` experiment reconciles scheduler ID via `squeue --name` (0 deadlock)!
    p_r8_miss = tmp_path / "slurm_r8_miss"
    (p_r8_miss / "paper").mkdir(parents=True)
    (p_r8_miss / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_r8_miss, venue="JASA", project_id="slurm-r8-miss")
    bl_miss = ledger.enqueue_backlog_item(
        project_id="slurm-r8-miss",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r8_miss_exp",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r8_miss_exp",
        problem_statement="Verify missing job row scheduler-name reconciliation.",
    )
    ledger.reserve_project_budget("slurm-r8-miss", add_gpu_hours=2.0, max_agent_calls=100, max_gpu_hours=20.0)
    ledger.record_preregistered_experiment(
        exp_id="exp-miss01",
        project_id="slurm-r8-miss",
        backlog_item_id=bl_miss["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 1, "hours": 2.0, "output_json_rel": "o.json", "script_rel": "s.py", "slurm_job_name": "fdry-slurm-r8-miss-miss01"},
        execution_mode="slurm",
        slurm_job_key="slurm-r8-miss:exp-miss01",
        status="RUNNING",
    )
    ledger.record_backlog_attempt(bl_miss["item_id"], resolved=False, in_flight_slurm=True)
    squeue_probe_count = {"n": 0}

    def _mock_miss_squeue(cmd, *a, **kw):
        exe0 = str(cmd[0]) if isinstance(cmd, (list, tuple)) and cmd else ""
        if "squeue" in exe0:
            squeue_probe_count["n"] += 1
            if "--name" in cmd:
                assert "fdry-slurm-r8-miss-miss01" in cmd
                return _sp.CompletedProcess(args=cmd, returncode=0, stdout=time.strftime("77444|%Y-%m-%dT%H:%M:%S\n"), stderr="")
            return _sp.CompletedProcess(args=cmd, returncode=0, stdout="77444 RUNNING\n", stderr="")
        if "sbatch" in exe0:
            raise AssertionError("Missing-job recovery MUST NEVER call sbatch!")
        return _real_sp_run(cmd, *a, **kw)

    with patch("shutil.which", side_effect=_which_sbatch_and_squeue), patch("subprocess.run", side_effect=_mock_miss_squeue):
        r_miss = execute_single_closed_loop_step(
            ledger,
            "slurm-r8-miss",
            agent_invoke_fn=ok_exp_judge,
            executor_invoke_fn=ok_exp_exec,
            available_roles_override=["astra", "carbon"],
        )
    assert squeue_probe_count["n"] >= 1
    assert r_miss["work_state"] == "WAITING_SLURM"
    p_miss_after = [p for p in ledger.list_projects() if p["project_id"] == "slurm-r8-miss"][0]
    assert p_miss_after["slurm_jobs"][0]["slurm_job_id"] == "77444"

    # R8-04 (a): Unowned orphan across >= 2 experiment backlog items defers (`ambiguous_orphan=True`) without cross-item attribution!
    p_r8_amb = tmp_path / "slurm_r8_amb"
    (p_r8_amb / "paper").mkdir(parents=True)
    (p_r8_amb / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_r8_amb, venue="JASA", project_id="slurm-r8-amb")
    bl_amb_low = ledger.enqueue_backlog_item(
        project_id="slurm-r8-amb",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::amb_low",
        tier=2,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=70.0,
        target_rel_path="paper/main.tex",
        anchor_locator="amb_low",
        problem_statement="Lower-priority experiment task that originally spawned orphan.",
    )
    bl_amb_high = ledger.enqueue_backlog_item(
        project_id="slurm-r8-amb",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::amb_high",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="amb_high",
        problem_statement="Higher-priority experiment task that must NOT steal unowned orphan.",
    )
    assert bl_amb_low["item_id"] != bl_amb_high["item_id"]
    ledger.upsert_slurm_job("slurm-r8-amb:exp-amb001", "slurm-r8-amb", str(tmp_path / "amb.sbatch"), "INTENT_RECORDED", reserved_gpu_hours=2.0)

    with patch("shutil.which", side_effect=_which_sbatch_and_squeue), patch("subprocess.run", side_effect=_mock_unlinked_squeue):
        r_amb = execute_single_closed_loop_step(
            ledger,
            "slurm-r8-amb",
            agent_invoke_fn=ok_exp_judge,
            executor_invoke_fn=ok_exp_exec,
            available_roles_override=["astra", "carbon"],
        )
    assert r_amb["work_state"] == "WAITING_QUOTA_RECOVERY" and r_amb.get("ambiguous_orphan") is True
    p_amb_after = [p for p in ledger.list_projects() if p["project_id"] == "slurm-r8-amb"][0]
    assert len(p_amb_after["experiments"]) == 0

    # R8-04 (b): Existing `SUBMISSION_UNCERTAIN` Slurm experiment MUST NOT fall back to local execution when `sbatch` becomes unavailable!
    p_r8_nofb = tmp_path / "slurm_r8_nofb"
    (p_r8_nofb / "paper").mkdir(parents=True)
    (p_r8_nofb / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_r8_nofb, venue="JASA", project_id="slurm-r8-nofb")
    bl_nofb = ledger.enqueue_backlog_item(
        project_id="slurm-r8-nofb",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r8_nofb_exp",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r8_nofb_exp",
        problem_statement="Ensure SUBMISSION_UNCERTAIN never falls back to local CPU when sbatch disappears.",
    )
    ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r8-nofb",
        job_key="slurm-r8-nofb:exp-nofb01",
        exp_id="exp-nofb01",
        backlog_item_id=bl_nofb["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 1, "hours": 2.0, "output_json_rel": "foundry_experiments/s_out.json", "script_rel": "foundry_experiments/s_exp.py", "slurm_job_name": "fdry-slurm-r8-nofb-nofb01"},
        script_path=str(tmp_path / "nofb01.sbatch"),
        epoch_id="ep_nf1",
        add_gpu_hours=2.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
    )
    ledger.transition_slurm_intent_and_release_gpu(
        "slurm-r8-nofb",
        job_key="slurm-r8-nofb:exp-nofb01",
        exp_id="exp-nofb01",
        new_job_state="SUBMISSION_UNCERTAIN",
        new_exp_status="SUBMISSION_UNCERTAIN",
    )

    def _which_no_slurm_at_all(c: str):
        if c in {"sbatch", "squeue", "sacct"}:
            return None
        return _real_which(c)

    with patch("shutil.which", side_effect=_which_no_slurm_at_all):
        r_nofb = execute_single_closed_loop_step(
            ledger,
            "slurm-r8-nofb",
            agent_invoke_fn=ok_exp_judge,
            executor_invoke_fn=ok_exp_exec,
            available_roles_override=["astra", "carbon"],
        )
    assert r_nofb["work_state"] == "WAITING_QUOTA_RECOVERY" and r_nofb["infra_deferred"] is True and r_nofb["promoted"] is False
    p_nofb_after = [p for p in ledger.list_projects() if p["project_id"] == "slurm-r8-nofb"][0]
    assert p_nofb_after["experiments"][0]["status"] == "SUBMISSION_UNCERTAIN"
    assert float((p_nofb_after.get("autopilot") or {}).get("gpu_hours_reserved", 0.0)) == 2.0

    # Starred `\begin{theorem*}...\end{theorem*}` display barrier (with 3-display positive control!) & formal preservation lock!
    from paper_arsenal.craft.structure_and_math import verify_theorem_math_preservation

    three_disp_no_thm = "\\section{Theory}\n\\[ a = 1 \\]\n\\[ b = 2 \\]\n\\[ c = 3 \\]\n"
    assert audit_math_cognitive_load(three_disp_no_thm)["metrics"]["unbridged_display_chains"] >= 1
    star_thm_tex = (
        "\\section{Theory}\n\\[ a = 1 \\]\n\\[ b = 2 \\]\n\\begin{theorem*}\\label{thm:star}For all $n \\ge 1$, $X_n \\le 1$.\\end{theorem*}\n\\[ c = 3 \\]\n"
    )
    star_load = audit_math_cognitive_load(star_thm_tex)
    assert star_load["metrics"]["unbridged_display_chains"] == 0
    star_altered = star_thm_tex.replace("X_n \\le 1", "X_n \\le 2")
    star_pres = verify_theorem_math_preservation(star_thm_tex, star_altered)
    assert star_pres["passed"] is False and "thm:star" in star_pres["altered_math_or_quantifiers"]

    # R9-01: Reverse-order live `sbatch` interleaving — Worker B MUST NOT revoke Worker A's active dispatch lease, and stale late acceptances are fenced!
    p_r9_lease = tmp_path / "slurm_r9_lease"
    (p_r9_lease / "paper").mkdir(parents=True)
    (p_r9_lease / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_r9_lease, venue="JASA", project_id="slurm-r9-lease")
    ledger.enqueue_backlog_item(
        project_id="slurm-r9-lease",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r9_lease_exp",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r9_lease_exp",
        problem_statement="Verify R9-01 live dispatch lease protection against concurrent Worker B abort.",
    )
    r9_sbatch_total = {"n": 0}
    worker_b_out: dict[str, object] = {}

    def _reverse_interleaved_sbatch(cmd, *a, **kw):
        exe0 = str(cmd[0]) if isinstance(cmd, (list, tuple)) and cmd else ""
        if "squeue" in exe0 or "sacct" in exe0:
            return _sp.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")
        if "sbatch" in exe0:
            r9_sbatch_total["n"] += 1
            if r9_sbatch_total["n"] == 1:
                # While Worker A is mid-`sbatch`, Worker B runs reconciliation with empty `squeue` & `sacct`!
                res_b = execute_single_closed_loop_step(
                    ledger,
                    "slurm-r9-lease",
                    agent_invoke_fn=ok_exp_judge,
                    executor_invoke_fn=ok_exp_exec,
                    available_roles_override=["astra", "carbon"],
                )
                worker_b_out.update(res_b)
                return _sp.CompletedProcess(args=cmd, returncode=0, stdout="102\n", stderr="")
            raise AssertionError("Worker B MUST NEVER revoke Worker A's live dispatch lease or submit duplicate job 102!")
        return _real_sp_run(cmd, *a, **kw)

    with patch("shutil.which", side_effect=_which_all_slurm), patch("subprocess.run", side_effect=_reverse_interleaved_sbatch):
        res_a = execute_single_closed_loop_step(
            ledger,
            "slurm-r9-lease",
            agent_invoke_fn=ok_exp_judge,
            executor_invoke_fn=ok_exp_exec,
            available_roles_override=["astra", "carbon"],
        )
    assert r9_sbatch_total["n"] == 1
    assert worker_b_out["work_state"] == "WAITING_QUOTA_RECOVERY" and worker_b_out.get("lease_active") is True
    assert res_a["work_state"] == "WAITING_SLURM" and res_a["slurm_job_id"] == "102"
    p_r9_lease_after = [p for p in ledger.list_projects() if p["project_id"] == "slurm-r9-lease"][0]
    assert float((p_r9_lease_after.get("autopilot") or {}).get("gpu_hours_reserved", 0.0)) == 2.0
    assert len(p_r9_lease_after["slurm_jobs"]) == 1 and p_r9_lease_after["slurm_jobs"][0]["slurm_job_id"] == "102"

    # R9-02: Fresh reservation AND genuine existing-intent replay on `RESOLVED` backlog item are rejected (`allowed=False`), and stale `upsert_slurm_job` cannot overwrite `COMPLETED`!
    bl_res_test = ledger.enqueue_backlog_item(
        project_id="slurm-r9-lease",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r9_resolved_bl",
        tier=2,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=80.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r9_resolved_bl",
        problem_statement="Already resolved backlog item.",
    )
    # 1. Genuine existing-intent replay: reserve successfully BEFORE resolving so an actual `INTENT_RECORDED` intent exists in SQLite!
    pre_existing_res = ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r9-lease",
        job_key="slurm-r9-lease:exp-resv-existing",
        exp_id="exp-resv-existing",
        backlog_item_id=bl_res_test["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 1, "hours": 2.0},
        script_path=str(tmp_path / "resv_existing.sbatch"),
        epoch_id="ep_resv_existing",
        add_gpu_hours=2.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
    )
    assert pre_existing_res["allowed"] is True and pre_existing_res["exclusive_claim"] is True and pre_existing_res["gpu_hours_reserved"] == 4.0
    ledger.record_backlog_attempt(bl_res_test["item_id"], resolved=True, epoch_id="ep_done")
    # 2. Fresh reservation after resolution is rejected (`terminal_rejected=True`, 0 extra GPU charge):
    res_on_resolved = ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r9-lease",
        job_key="slurm-r9-lease:exp-resv99",
        exp_id="exp-resv99",
        backlog_item_id=bl_res_test["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 1, "hours": 2.0},
        script_path=str(tmp_path / "resv99.sbatch"),
        epoch_id="ep_resv99",
        add_gpu_hours=2.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
    )
    assert res_on_resolved["allowed"] is False and res_on_resolved["terminal_rejected"] is True
    assert res_on_resolved["gpu_hours_reserved"] == 4.0
    ledger.upsert_slurm_job("slurm-r9-lease:exp-comp99", "slurm-r9-lease", str(tmp_path / "c99.sbatch"), "COMPLETED", slurm_job_id="9999")
    # Stale polling write trying to regress `COMPLETED` -> `WAITING_SLURM` MUST be ignored!
    ledger.upsert_slurm_job("slurm-r9-lease:exp-comp99", "slurm-r9-lease", str(tmp_path / "c99.sbatch"), "WAITING_SLURM", slurm_job_id="9999")
    comp_row = [j for j in [p for p in ledger.list_projects() if p["project_id"] == "slurm-r9-lease"][0]["slurm_jobs"] if j["job_key"] == "slurm-r9-lease:exp-comp99"][0]
    assert comp_row["state"] == "COMPLETED"

    # R9-03: Atomic `cleanup_confirmed_absent_missing_id_slurm` preserves concurrent `77441` recovery AND prevents double GPU release across two workers!
    p_r9_clean = tmp_path / "slurm_r9_clean"
    (p_r9_clean / "paper").mkdir(parents=True)
    (p_r9_clean / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_r9_clean, venue="JASA", project_id="slurm-r9-clean")
    bl_clean = ledger.enqueue_backlog_item(
        project_id="slurm-r9-clean",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r9_clean_exp",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r9_clean_exp",
        problem_statement="Verify atomic missing-ID cleanup.",
    )
    # 4.0 GPU-hours total: 2.0 for missing-ID job M1 + 2.0 for independent surviving job S2
    ledger.reserve_project_budget("slurm-r9-clean", add_gpu_hours=4.0, max_agent_calls=100, max_gpu_hours=20.0)
    ledger.record_preregistered_experiment(
        exp_id="exp-m1",
        project_id="slurm-r9-clean",
        backlog_item_id=bl_clean["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 1, "hours": 2.0, "slurm_job_name": "fdry-slurm-r9-clean-expm01"},
        execution_mode="slurm",
        slurm_job_key="slurm-r9-clean:exp-m1",
        status="RUNNING",
    )
    ledger.record_backlog_attempt(bl_clean["item_id"], resolved=False, in_flight_slurm=True)
    cl_w1 = ledger.cleanup_confirmed_absent_missing_id_slurm("slurm-r9-clean", job_key="slurm-r9-clean:exp-m1", exp_id="exp-m1")
    cl_w2 = ledger.cleanup_confirmed_absent_missing_id_slurm("slurm-r9-clean", job_key="slurm-r9-clean:exp-m1", exp_id="exp-m1")
    assert cl_w1["cleaned"] is True and cl_w1["released"] is True and cl_w1["gpu_hours_reserved"] == 2.0
    assert cl_w2["cleaned"] is False and cl_w2["stale_ignored"] is True and cl_w2["gpu_hours_reserved"] == 2.0
    # And if another missing-ID job M2 was concurrently recovered as `77441`, cleanup refuses to overwrite `77441`!
    ledger.upsert_slurm_job("slurm-r9-clean:exp-m2", "slurm-r9-clean", str(tmp_path / "m2.sbatch"), "WAITING_SLURM", slurm_job_id="77441", reserved_gpu_hours=2.0)
    cl_race = ledger.cleanup_confirmed_absent_missing_id_slurm("slurm-r9-clean", job_key="slurm-r9-clean:exp-m2", exp_id="exp-m2")
    assert cl_race["cleaned"] is False and cl_race["recovered_slurm_job_id"] == "77441" and cl_race["gpu_hours_reserved"] == 2.0

    # R9-04: Owned `SUBMISSION_UNCERTAIN` orphan with persisted `slurm_job_name="custom-name"` + `allow_local_experiments=False` & missing `sbatch`!
    p_r9_cust = tmp_path / "slurm_r9_cust"
    (p_r9_cust / "paper").mkdir(parents=True)
    (p_r9_cust / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_r9_cust, venue="JASA", project_id="slurm-r9-cust")
    bl_cust = ledger.enqueue_backlog_item(
        project_id="slurm-r9-cust",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r9_cust_exp",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r9_cust_exp",
        problem_statement="Verify custom persisted orphan job name + pre-policy reconciliation.",
    )
    ledger.reserve_project_budget("slurm-r9-cust", add_gpu_hours=2.0, max_agent_calls=100, max_gpu_hours=20.0)
    ledger.upsert_slurm_job(
        "slurm-r9-cust:exp-cust01",
        "slurm-r9-cust",
        str(tmp_path / "cust01.sbatch"),
        "SUBMISSION_UNCERTAIN",
        reserved_gpu_hours=2.0,
        backlog_item_id=bl_cust["item_id"],
        manifest_json=json.dumps({"gpus": 1, "hours": 2.0, "output_json_rel": "o.json", "script_rel": "s.py", "slurm_job_name": "custom-name"}),
    )

    def _which_only_squeue_and_sacct_no_sbatch(c: str):
        if c == "sbatch":
            return None
        if c in {"squeue", "sacct"}:
            return f"/usr/bin/{c}"
        return _real_which(c)

    def _mock_custom_name_squeue(cmd, *a, **kw):
        exe0 = str(cmd[0]) if isinstance(cmd, (list, tuple)) and cmd else ""
        if "squeue" in exe0:
            return _sp.CompletedProcess(args=cmd, returncode=0, stdout=time.strftime("77445|%Y-%m-%dT%H:%M:%S\n") if "custom-name" in cmd else "", stderr="")
        if "sacct" in exe0:
            return _sp.CompletedProcess(args=cmd, returncode=0, stdout=time.strftime("77445|%Y-%m-%dT%H:%M:%S\n") if "custom-name" in cmd else "", stderr="")
        return _real_sp_run(cmd, *a, **kw)

    with patch("shutil.which", side_effect=_which_only_squeue_and_sacct_no_sbatch), patch("subprocess.run", side_effect=_mock_custom_name_squeue):
        r_cust = execute_single_closed_loop_step(
            ledger,
            "slurm-r9-cust",
            budget=ClosedLoopBudget(allow_local_experiments=False),
            agent_invoke_fn=ok_exp_judge,
            executor_invoke_fn=ok_exp_exec,
            available_roles_override=["astra", "carbon"],
        )
    assert r_cust["work_state"] == "WAITING_SLURM" and r_cust["slurm_job_id"] == "77445" and r_cust["exp_id"] == "exp-cust01"
    p_cust_after = [p for p in ledger.list_projects() if p["project_id"] == "slurm-r9-cust"][0]
    assert p_cust_after["backlog"][0]["attempt_count"] == 0 and p_cust_after["backlog"][0]["status"] == "IN_FLIGHT_SLURM"
    assert float((p_cust_after.get("autopilot") or {}).get("gpu_hours_reserved", 0.0)) == 2.0

    # R9-01 (late stale acceptance fencing): expired lease aborted before late `sbatch` exit cancels zombie `101` via `scancel` and logs audit event!
    p_r10_fence = tmp_path / "slurm_r10_fence"
    (p_r10_fence / "paper").mkdir(parents=True)
    (p_r10_fence / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_r10_fence, venue="JASA", project_id="slurm-r10-fence")
    ledger.enqueue_backlog_item(
        project_id="slurm-r10-fence",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r10_fence_exp",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r10_fence_exp",
        problem_statement="Verify stale acceptance scancel + audit event when lease expires.",
    )
    scancelled_jobs: list[str] = []

    def _which_slurm_with_scancel(c: str):
        if c in {"sbatch", "squeue", "sacct", "scancel"}:
            return f"/usr/bin/{c}"
        return _real_which(c)

    def _mock_expired_lease_late_accept(cmd, *a, **kw):
        exe0 = str(cmd[0]) if isinstance(cmd, (list, tuple)) and cmd else ""
        if "sbatch" in exe0:
            # Simulate Worker A's lease having already expired and its intent aborted before `sbatch` returns `101`!
            p_cur = [p for p in ledger.list_projects() if p["project_id"] == "slurm-r10-fence"][0]
            j0 = p_cur["slurm_jobs"][0]
            tok0 = str(j0["dispatch_token"])
            ledger.transition_slurm_intent_and_release_gpu(
                "slurm-r10-fence",
                job_key=j0["job_key"],
                new_job_state="SUBMISSION_ABORTED",
                new_exp_status="SUBMISSION_ABORTED",
                claim_token=tok0,
            )
            return _sp.CompletedProcess(args=cmd, returncode=0, stdout="101\n", stderr="")
        if "scancel" in exe0:
            scancelled_jobs.append(str(cmd[-1]))
            return _sp.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")
        return _real_sp_run(cmd, *a, **kw)

    with patch("shutil.which", side_effect=_which_slurm_with_scancel), patch("subprocess.run", side_effect=_mock_expired_lease_late_accept):
        r_fenced = execute_single_closed_loop_step(
            ledger,
            "slurm-r10-fence",
            agent_invoke_fn=ok_exp_judge,
            executor_invoke_fn=ok_exp_exec,
            available_roles_override=["astra", "carbon"],
        )
    assert r_fenced.get("stale_acceptance_fenced") is True and r_fenced.get("fenced_slurm_job_id") == "101"
    assert scancelled_jobs == ["101"]
    assert ledger.verify_chain_integrity() is True
    with sqlite3.connect(str(ledger.db_path)) as _ev_conn:
        _fence_evs = _ev_conn.execute(
            "SELECT project_id, event_type, payload_json FROM event_chain WHERE project_id = ? AND event_type = ?",
            ("slurm-r10-fence", "stale_slurm_acceptance_fenced"),
        ).fetchall()
    assert len(_fence_evs) == 1
    assert json.loads(_fence_evs[0][2]).get("fenced_slurm_job_id") == "101"

    # R10-01: Orphan polling (`linked_e is None`) uses atomic cleanup — releases 2.0 GPU-hours + reopens `IN_FLIGHT_SLURM` AND preserves concurrent `77441`!
    p_r10_opoll = tmp_path / "slurm_r10_opoll"
    (p_r10_opoll / "paper").mkdir(parents=True)
    (p_r10_opoll / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_r10_opoll, venue="JASA", project_id="slurm-r10-opoll")
    bl_opoll = ledger.enqueue_backlog_item(
        project_id="slurm-r10-opoll",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r10_opoll_exp",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r10_opoll_exp",
        problem_statement="Verify orphan polling atomic cleanup.",
    )
    ledger.reserve_project_budget("slurm-r10-opoll", add_gpu_hours=2.0, max_agent_calls=100, max_gpu_hours=20.0)
    ledger.record_backlog_attempt(bl_opoll["item_id"], resolved=False, in_flight_slurm=True)
    ledger.upsert_slurm_job(
        "slurm-r10-opoll:exp-opoll1",
        "slurm-r10-opoll",
        str(tmp_path / "opoll1.sbatch"),
        "WAITING_SLURM",
        slurm_job_id="",
        reserved_gpu_hours=2.0,
    )
    with patch("shutil.which", side_effect=_which_only_squeue_and_sacct_no_sbatch), patch(
        "subprocess.run",
        side_effect=lambda cmd, *a, **kw: _sp.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")
        if ("squeue" in str(cmd[0]) or "sacct" in str(cmd[0]))
        else _real_sp_run(cmd, *a, **kw),
    ):
        poll_project_slurm_jobs(ledger, "slurm-r10-opoll")
    p_opoll_after = [p for p in ledger.list_projects() if p["project_id"] == "slurm-r10-opoll"][0]
    assert float((p_opoll_after.get("autopilot") or {}).get("gpu_hours_reserved", 0.0)) == 0.0
    assert p_opoll_after["backlog"][0]["status"] == "OPEN_RETRY"
    # Concurrent recovery of `77441` during orphan polling absence probe MUST preserve `WAITING_SLURM` (`77441`), NEVER overwrite with `FAILED`!
    ledger.upsert_slurm_job(
        "slurm-r10-opoll:exp-opoll2",
        "slurm-r10-opoll",
        str(tmp_path / "opoll2.sbatch"),
        "WAITING_SLURM",
        slurm_job_id="",
        reserved_gpu_hours=2.0,
    )

    def _mock_opoll_concurrent_77441(cmd, *a, **kw):
        exe0 = str(cmd[0]) if isinstance(cmd, (list, tuple)) and cmd else ""
        if "squeue" in exe0 and "--name" in cmd:
            return _sp.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")
        if "sacct" in exe0 and "--name" in cmd:
            ledger.upsert_slurm_job(
                "slurm-r10-opoll:exp-opoll2",
                "slurm-r10-opoll",
                str(tmp_path / "opoll2.sbatch"),
                "WAITING_SLURM",
                slurm_job_id="77441",
            )
            return _sp.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")
        if "sacct" in exe0 and "-j" in cmd:
            return _sp.CompletedProcess(args=cmd, returncode=0, stdout="77441|RUNNING|0:0\n", stderr="")
        return _real_sp_run(cmd, *a, **kw)

    with patch("shutil.which", side_effect=_which_only_squeue_and_sacct_no_sbatch), patch("subprocess.run", side_effect=_mock_opoll_concurrent_77441):
        pr_opoll2 = poll_project_slurm_jobs(ledger, "slurm-r10-opoll")
    assert pr_opoll2["active_jobs"] == 1
    j_opoll2 = [j for j in [p for p in ledger.list_projects() if p["project_id"] == "slurm-r10-opoll"][0]["slurm_jobs"] if j["job_key"] == "slurm-r10-opoll:exp-opoll2"][0]
    assert j_opoll2["state"] == "WAITING_SLURM" and j_opoll2["slurm_job_id"] == "77441"

    # R10-02: Stale `UNCERTAIN` deferral and genuine existing-intent replay MUST NOT reopen a `RESOLVED` backlog item!
    stale_bl_upd = ledger.record_backlog_attempt(bl_res_test["item_id"], resolved=False, hold_critique="stale deferral", count_attempt=False)
    assert stale_bl_upd.get("stale_ignored") is True and stale_bl_upd["status"] == "RESOLVED"
    # Replay the ALREADY-RECORDED `exp-resv-existing` intent (both with explicit `backlog_item_id` and with empty `backlog_item_id` via stored ownership)!
    replay_on_resolved = ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r9-lease",
        job_key="slurm-r9-lease:exp-resv-existing",
        exp_id="exp-resv-existing",
        backlog_item_id=bl_res_test["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 1, "hours": 2.0},
        script_path=str(tmp_path / "resv_existing.sbatch"),
        epoch_id="ep_resv_existing",
        add_gpu_hours=2.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
    )
    assert replay_on_resolved["allowed"] is False and replay_on_resolved["terminal_rejected"] is True and replay_on_resolved["gpu_hours_reserved"] == 4.0
    replay_unpassed_bid = ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r9-lease",
        job_key="slurm-r9-lease:exp-resv-existing",
        exp_id="exp-resv-existing",
        backlog_item_id="",
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 1, "hours": 2.0},
        script_path=str(tmp_path / "resv_existing.sbatch"),
        epoch_id="ep_resv_existing",
        add_gpu_hours=2.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
    )
    assert replay_unpassed_bid["allowed"] is False and replay_unpassed_bid["terminal_rejected"] is True and replay_unpassed_bid["gpu_hours_reserved"] == 4.0

    # R10-03 & R10-04: `" slurm "` whitespace normalization, 0-GPU missing-`sbatch` deferral, fresh `allow_local_experiments=False` deferral, and `slurm_adapter` job-name persistence!
    p_r10_pol = tmp_path / "slurm_r10_pol"
    (p_r10_pol / "paper").mkdir(parents=True)
    (p_r10_pol / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_r10_pol, venue="JASA", project_id="slurm-r10-pol")
    ledger.enqueue_backlog_item(
        project_id="slurm-r10-pol",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r10_pol_exp",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r10_pol_exp",
        problem_statement="Verify R10-03 and R10-04 Slurm policy & adapter job-name persistence.",
    )
    padded_zero_gpu_slurm_json = json.dumps(
        {
            "preregistration": {
                "hypothesis": "Variance bound holds",
                "estimand": "Coverage",
                "numerator_denominator_spec": "k/500",
                "fixed_seeds": [7],
                "null_or_contradiction_rule": "Report null honestly",
            },
            "execution_mode": " slurm ",
            "gpus": 0,
            "hours": 1.0,
            "script_rel": "foundry_experiments/s0_exp.py",
            "output_json_rel": "foundry_experiments/s0_out.json",
            "script_code": "import json, random\nfrom pathlib import Path\nrandom.seed(7)\nPath('foundry_experiments/s0_out.json').write_text(json.dumps({'cov': 0.95}))\n",
        }
    )
    padded_exec = lambda r, pr, wt: GateResult("exec_" + r, "PASS", summary="ok", evidence={"output": padded_zero_gpu_slurm_json})

    # (a) 0-GPU `execution_mode=" slurm "` with missing `sbatch` under default `allow_local_experiments=True` MUST defer (never run locally)!
    with patch("shutil.which", side_effect=_which_no_slurm_at_all):
        r_zgpu_nosb = execute_single_closed_loop_step(
            ledger,
            "slurm-r10-pol",
            agent_invoke_fn=ok_exp_judge,
            executor_invoke_fn=padded_exec,
            available_roles_override=["astra", "carbon"],
        )
    assert r_zgpu_nosb["work_state"] == "WAITING_QUOTA_RECOVERY" and r_zgpu_nosb["infra_deferred"] is True and r_zgpu_nosb["promoted"] is False
    # (b) Fresh missing-`sbatch` deferral with `allow_local_experiments=False` charges 0 scientific attempts!
    with patch("shutil.which", side_effect=_which_no_slurm_at_all):
        r_disloc_nosb = execute_single_closed_loop_step(
            ledger,
            "slurm-r10-pol",
            budget=ClosedLoopBudget(allow_local_experiments=False),
            agent_invoke_fn=ok_exp_judge,
            executor_invoke_fn=padded_exec,
            available_roles_override=["astra", "carbon"],
        )
    assert r_disloc_nosb["work_state"] == "WAITING_QUOTA_RECOVERY" and r_disloc_nosb["infra_deferred"] is True
    assert [p for p in ledger.list_projects() if p["project_id"] == "slurm-r10-pol"][0]["backlog"][0]["attempt_count"] == 0

    # (c) `" slurm "` with `allow_local_experiments=False` and `sbatch` available + `slurm_adapter` mutating `job_name="custom-adapter"` persists `"custom-adapter"` across timeout & restart!
    def _custom_adapter(spec_obj, _sfp, _ofp, _man):
        spec_obj.job_name = "custom-adapter"

    probed_names: list[str] = []

    def _mock_adapter_timeout_then_recover(cmd, *a, **kw):
        exe0 = str(cmd[0]) if isinstance(cmd, (list, tuple)) and cmd else ""
        if "sbatch" in exe0:
            if not probed_names:
                raise _sp.TimeoutExpired(cmd=cmd, timeout=15)
            raise AssertionError("Restart MUST adopt custom-adapter job 77446 without second sbatch!")
        if "squeue" in exe0 and "--name" in cmd:
            jn_arg = str(cmd[cmd.index("--name") + 1])
            probed_names.append(jn_arg)
            if len(probed_names) == 1:
                raise _sp.TimeoutExpired(cmd=cmd, timeout=6)
            return _sp.CompletedProcess(args=cmd, returncode=0, stdout=time.strftime("77446|%Y-%m-%dT%H:%M:%S\n") if jn_arg == "custom-adapter" else "", stderr="")
        return _real_sp_run(cmd, *a, **kw)

    with patch("shutil.which", side_effect=_which_sbatch_and_squeue), patch("subprocess.run", side_effect=_mock_adapter_timeout_then_recover):
        r_ad_to = execute_single_closed_loop_step(
            ledger,
            "slurm-r10-pol",
            budget=ClosedLoopBudget(allow_local_experiments=False, slurm_adapter=_custom_adapter),
            agent_invoke_fn=ok_exp_judge,
            executor_invoke_fn=padded_exec,
            available_roles_override=["astra", "carbon"],
        )
        assert r_ad_to["work_state"] == "WAITING_QUOTA_RECOVERY" and r_ad_to["infra_deferred"] is True
        r_ad_rec = execute_single_closed_loop_step(
            ledger,
            "slurm-r10-pol",
            budget=ClosedLoopBudget(allow_local_experiments=False, slurm_adapter=_custom_adapter),
            agent_invoke_fn=ok_exp_judge,
            executor_invoke_fn=padded_exec,
            available_roles_override=["astra", "carbon"],
        )
    assert probed_names == ["custom-adapter", "custom-adapter"]
    assert r_ad_rec["work_state"] == "WAITING_SLURM" and r_ad_rec["slurm_job_id"] == "77446"

    # R11-01 & R11-02: Finalized backlog immutability across ALL overrides/states, owned `IN_FLIGHT_SLURM` recovery, competing live-job cleanup protection, and concurrent active missing-ID recovery!
    p_r11 = tmp_path / "slurm_r11_proj"
    (p_r11 / "paper").mkdir(parents=True)
    (p_r11 / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_r11, venue="JASA", project_id="slurm-r11")
    inc_wt_r11 = p_r11 / ".foundry" / "candidates" / "epoch_000_v0" / "worktree"

    # (1) R11-01a: Delayed `PREEMPTED` harvest (`override_status="OPEN_RETRY"`) AND scientific failure harvest NEVER resurrect a `RESOLVED` item!
    bl_r11_done = ledger.enqueue_backlog_item(
        project_id="slurm-r11",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r11_done_preempt",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r11_done_preempt",
        problem_statement="Verify delayed PREEMPTED harvest cannot resurrect RESOLVED work.",
    )
    ledger.record_backlog_attempt(bl_r11_done["item_id"], resolved=False, in_flight_slurm=True)
    ledger.upsert_slurm_job("slurm-r11:exp-r11-pre", "slurm-r11", str(tmp_path / "r11_pre.sbatch"), "PREEMPTED", slurm_job_id="1101", epoch_id="ep_r11_pre")
    ledger.record_preregistered_experiment(
        exp_id="exp-r11-pre",
        project_id="slurm-r11",
        backlog_item_id=bl_r11_done["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"output_json_rel": "missing.json", "script_rel": "s.py"},
        execution_mode="slurm",
        slurm_job_key="slurm-r11:exp-r11-pre",
        status="RUNNING",
    )
    # Concurrent resolution lands BEFORE `harvest_completed_slurm_experiments` runs:
    ledger.record_backlog_attempt(bl_r11_done["item_id"], resolved=True, epoch_id="ep_done")
    harvest_completed_slurm_experiments(ledger, "slurm-r11", inc_wt_r11)
    bl_r11_done_after = {b["item_id"]: b for b in [p for p in ledger.list_projects() if p["project_id"] == "slurm-r11"][0]["backlog"]}[bl_r11_done["item_id"]]
    assert bl_r11_done_after["status"] == "RESOLVED" and bl_r11_done_after["resolution_epoch_id"] == "ep_done"

    # (2) R11-01b & R11-02b: Unowned override OR competing live job on `IN_FLIGHT_SLURM` item preserves `IN_FLIGHT_SLURM` across harvest & explicit-owner cleanup!
    bl_r11_comp = ledger.enqueue_backlog_item(
        project_id="slurm-r11",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r11_competing_live",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=98.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r11_competing_live",
        problem_statement="Verify competing live job blocks premature IN_FLIGHT_SLURM reopening.",
    )
    ledger.reserve_project_budget("slurm-r11", add_gpu_hours=4.0, max_agent_calls=100, max_gpu_hours=20.0)
    ledger.record_backlog_attempt(bl_r11_comp["item_id"], resolved=False, in_flight_slurm=True)
    # Direct override without owned terminal `source_exp_id` MUST be rejected:
    unowned_ovr = ledger.record_backlog_attempt(bl_r11_comp["item_id"], resolved=False, override_status="OPEN_RETRY", count_attempt=False)
    assert unowned_ovr.get("stale_ignored") is True and unowned_ovr["status"] == "IN_FLIGHT_SLURM"
    # Active competing job `exp-live2` + missing-ID absent job `exp-abs1` + preempted job `exp-pre1` on the same item:
    ledger.upsert_slurm_job("slurm-r11:exp-live2", "slurm-r11", str(tmp_path / "live2.sbatch"), "WAITING_SLURM", slurm_job_id="77442", reserved_gpu_hours=2.0, backlog_item_id=bl_r11_comp["item_id"])
    ledger.record_preregistered_experiment(
        exp_id="exp-live2",
        project_id="slurm-r11",
        backlog_item_id=bl_r11_comp["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 1, "hours": 2.0, "output_json_rel": "l2.json", "script_rel": "l2.py"},
        execution_mode="slurm",
        slurm_job_key="slurm-r11:exp-live2",
        status="RUNNING",
    )
    ledger.upsert_slurm_job("slurm-r11:exp-abs1", "slurm-r11", str(tmp_path / "abs1.sbatch"), "WAITING_SLURM", slurm_job_id="", reserved_gpu_hours=2.0, backlog_item_id=bl_r11_comp["item_id"])
    ledger.record_preregistered_experiment(
        exp_id="exp-abs1",
        project_id="slurm-r11",
        backlog_item_id=bl_r11_comp["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 1, "hours": 2.0, "output_json_rel": "a1.json", "script_rel": "a1.py"},
        execution_mode="slurm",
        slurm_job_key="slurm-r11:exp-abs1",
        status="RUNNING",
    )
    cl_comp = ledger.cleanup_confirmed_absent_missing_id_slurm("slurm-r11", job_key="slurm-r11:exp-abs1", exp_id="exp-abs1")
    assert cl_comp["cleaned"] is True and cl_comp["gpu_hours_reserved"] == 2.0
    bl_comp_mid = {b["item_id"]: b for b in [p for p in ledger.list_projects() if p["project_id"] == "slurm-r11"][0]["backlog"]}[bl_r11_comp["item_id"]]
    assert bl_comp_mid["status"] == "IN_FLIGHT_SLURM"
    ledger.upsert_slurm_job("slurm-r11:exp-pre1", "slurm-r11", str(tmp_path / "pre1.sbatch"), "PREEMPTED", slurm_job_id="1102", backlog_item_id=bl_r11_comp["item_id"])
    ledger.record_preregistered_experiment(
        exp_id="exp-pre1",
        project_id="slurm-r11",
        backlog_item_id=bl_r11_comp["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"output_json_rel": "p1.json", "script_rel": "p1.py"},
        execution_mode="slurm",
        slurm_job_key="slurm-r11:exp-pre1",
        status="RUNNING",
    )
    harvest_completed_slurm_experiments(ledger, "slurm-r11", inc_wt_r11)
    bl_comp_after = {b["item_id"]: b for b in [p for p in ledger.list_projects() if p["project_id"] == "slurm-r11"][0]["backlog"]}[bl_r11_comp["item_id"]]
    assert bl_comp_after["status"] == "IN_FLIGHT_SLURM"

    # (3) R11-02a: All 4 finalized states (`RESOLVED`, `AGENT_EXHAUSTED`, `ESCALATED_TO_PI`, `SPLIT_INTO_SUBTASKS`) block reservation, active transition, cleanup, and override!
    for f_idx, f_state in enumerate(("RESOLVED", "AGENT_EXHAUSTED", "ESCALATED_TO_PI", "SPLIT_INTO_SUBTASKS"), start=1):
        bl_fin = ledger.enqueue_backlog_item(
            project_id="slurm-r11",
            fingerprint=f"DESIGN_RUN_EXPERIMENT::paper/main.tex::r11_fin_{f_state.lower()}",
            tier=2,
            action_type="DESIGN_RUN_EXPERIMENT",
            ev_score=80.0,
            target_rel_path="paper/main.tex",
            anchor_locator=f"r11_fin_{f_idx}",
            problem_statement=f"Finalized state {f_state} immutability check.",
        )
        if f_state == "RESOLVED":
            ledger.record_backlog_attempt(bl_fin["item_id"], resolved=True, epoch_id=f"ep_fin_{f_idx}")
        else:
            ledger.record_backlog_attempt(bl_fin["item_id"], resolved=False, override_status=f_state)
        r_resv_f = ledger.reserve_and_record_slurm_intent(
            project_id="slurm-r11",
            job_key=f"slurm-r11:exp-fin-r-{f_idx}",
            exp_id=f"exp-fin-r-{f_idx}",
            backlog_item_id=bl_fin["item_id"],
            base_epoch_id="epoch_000_v0",
            manifest={"gpus": 0, "hours": 1.0},
            script_path=str(tmp_path / f"fin_r_{f_idx}.sbatch"),
            epoch_id=f"ep_r_{f_idx}",
            add_gpu_hours=0.0,
            max_agent_calls=100,
            max_gpu_hours=20.0,
        )
        assert r_resv_f["allowed"] is False and r_resv_f["terminal_rejected"] is True
        ledger.upsert_slurm_job(
            f"slurm-r11:exp-fin-t-{f_idx}",
            "slurm-r11",
            str(tmp_path / f"fin_t_{f_idx}.sbatch"),
            "INTENT_RECORDED",
            backlog_item_id=bl_fin["item_id"],
        )
        tr_fin = ledger.transition_slurm_intent_and_release_gpu(
            "slurm-r11",
            job_key=f"slurm-r11:exp-fin-t-{f_idx}",
            exp_id=f"exp-fin-t-{f_idx}",
            new_job_state="WAITING_SLURM",
            new_exp_status="RUNNING",
            slurm_job_id=f"990{f_idx}",
            in_flight_backlog_item_id=bl_fin["item_id"],
        )
        assert tr_fin.get("stale_ignored") is True
        cl_fin = ledger.cleanup_confirmed_absent_missing_id_slurm(
            "slurm-r11",
            job_key=f"slurm-r11:exp-fin-t-{f_idx}",
            exp_id=f"exp-fin-t-{f_idx}",
            hold_critique="should not reopen finalized item",
        )
        assert cl_fin["cleaned"] is True
        ovr_fin = ledger.record_backlog_attempt(bl_fin["item_id"], resolved=False, override_status="OPEN_RETRY", count_attempt=False)
        assert ovr_fin.get("stale_ignored") is True
        bl_fin_now = {b["item_id"]: b for b in [p for p in ledger.list_projects() if p["project_id"] == "slurm-r11"][0]["backlog"]}[bl_fin["item_id"]]
        assert bl_fin_now["status"] == f_state

    # (4) R11-02c: Concurrent resolution during active missing-ID recovery returns `ACTIVE_ITERATING` (`stale_ignored=True`), NEVER `WAITING_SLURM`!
    from paper_arsenal.autopilot.engine import _reconcile_outstanding_slurm_intents

    for br_kind in ("running_exp", "orphan_active_job"):
        p_rc_dir = tmp_path / f"slurm_r11_rc_{br_kind}"
        (p_rc_dir / "paper").mkdir(parents=True)
        (p_rc_dir / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
        pid_rc = f"slurm-r11-rc-{br_kind[:6]}"
        onboard_project_to_foundry(ledger, p_rc_dir, venue="JASA", project_id=pid_rc)
        bl_rc = ledger.enqueue_backlog_item(
            project_id=pid_rc,
            fingerprint=f"DESIGN_RUN_EXPERIMENT::paper/main.tex::rc_{br_kind}",
            tier=1,
            action_type="DESIGN_RUN_EXPERIMENT",
            ev_score=99.0,
            target_rel_path="paper/main.tex",
            anchor_locator=f"rc_{br_kind}",
            problem_statement="Verify concurrent resolution during active missing-ID recovery.",
        )
        eid_rc = f"exp-rc-{br_kind[:4]}"
        jkey_rc = f"{pid_rc}:{eid_rc}"
        if br_kind == "running_exp":
            ledger.record_preregistered_experiment(
                exp_id=eid_rc,
                project_id=pid_rc,
                backlog_item_id=bl_rc["item_id"],
                base_epoch_id="epoch_000_v0",
                manifest={"gpus": 0, "hours": 1.0, "slurm_job_name": f"j-{br_kind}"},
                execution_mode="slurm",
                slurm_job_key=jkey_rc,
                status="RUNNING",
            )
        else:
            ledger.upsert_slurm_job(
                jkey_rc,
                pid_rc,
                str(tmp_path / f"{eid_rc}.sbatch"),
                "WAITING_SLURM",
                slurm_job_id="",
                backlog_item_id=bl_rc["item_id"],
                manifest_json=json.dumps({"gpus": 0, "hours": 1.0, "slurm_job_name": f"j-{br_kind}"}),
            )

        def _resolve_mid_probe(_jn: str, *_, _bid: str = bl_rc["item_id"]):
            ledger.record_backlog_attempt(_bid, resolved=True, epoch_id="ep_conc_done")
            return "FOUND", "88991"

        with patch("paper_arsenal.autopilot.engine._lookup_slurm_job", side_effect=_resolve_mid_probe):
            rc_out = _reconcile_outstanding_slurm_intents(
                ledger=ledger,
                project_id=pid_rc,
                item_id_str=bl_rc["item_id"],
                inc_epoch_id="epoch_000_v0",
                trial_dir=tmp_path / f"trial_{br_kind}",
            )
        assert rc_out is not None and rc_out["work_state"] == "ACTIVE_ITERATING" and rc_out.get("stale_ignored") is True
        bl_rc_after = [p for p in ledger.list_projects() if p["project_id"] == pid_rc][0]["backlog"][0]
        assert bl_rc_after["status"] == "RESOLVED" and bl_rc_after["resolution_epoch_id"] == "ep_conc_done"

    # R12-01..R12-05: Strict Slurm failure source validation, late concurrent resolution inside `_reload_after_concurrent`,
    # post-`CONFIRMED_ABSENT` concurrent-resolution fallthrough block, owned orphan single-inflight reservation block, and single-shot atomic harvest accounting!
    # (R12-01) A `local_cpu` `PREREGISTERED` experiment row MUST NEVER validate `IN_FLIGHT_SLURM -> OPEN_RETRY` recovery!
    bl_r12_loc = ledger.enqueue_backlog_item(
        project_id="slurm-r11",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r12_local_prereg_spoof",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=97.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r12_local_prereg_spoof",
        problem_statement="Reject local_cpu PREREGISTERED row as Slurm failure ownership.",
    )
    ledger.record_backlog_attempt(bl_r12_loc["item_id"], resolved=False, in_flight_slurm=True)
    ledger.record_preregistered_experiment(
        exp_id="exp-r12-loc-prereg",
        project_id="slurm-r11",
        backlog_item_id=bl_r12_loc["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"output_json_rel": "loc.json", "script_rel": "loc.py"},
        execution_mode="local_cpu",
        status="PREREGISTERED",
    )
    ok_loc_spoof, _ = ledger.can_apply_backlog_failure(bl_r12_loc["item_id"], source_exp_id="exp-r12-loc-prereg")
    assert ok_loc_spoof is False
    upd_loc_spoof = ledger.record_backlog_attempt(
        bl_r12_loc["item_id"],
        resolved=False,
        override_status="OPEN_RETRY",
        count_attempt=False,
        source_exp_id="exp-r12-loc-prereg",
    )
    assert upd_loc_spoof.get("stale_ignored") is True and upd_loc_spoof["status"] == "IN_FLIGHT_SLURM"

    # (R12-02) Late concurrent resolution inside `_reload_after_concurrent` right before `record_backlog_attempt(count_attempt=False)` MUST return `ACTIVE_ITERATING` without writing `WAITING_QUOTA_RECOVERY`!
    p_r12_02_dir = tmp_path / "slurm_r12_02"
    (p_r12_02_dir / "paper").mkdir(parents=True)
    (p_r12_02_dir / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_r12_02_dir, venue="JASA", project_id="slurm-r12-02")
    bl_r12_02 = ledger.enqueue_backlog_item(
        project_id="slurm-r12-02",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r12_02_late_res",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r12_02_late_res",
        problem_statement="Verify _reload_after_concurrent honors upd_c['stale_ignored'].",
    )
    ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r12-02",
        job_key="slurm-r12-02:exp-lease02",
        exp_id="exp-lease02",
        backlog_item_id=bl_r12_02["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 0, "hours": 1.0},
        script_path=str(tmp_path / "lease02.sbatch"),
        epoch_id="ep_l02",
        add_gpu_hours=0.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
        dispatch_lease_sec=60.0,
    )
    _orig_rec_att = ledger.record_backlog_attempt
    _injected_r12_02 = {"done": False}

    def _inject_late_resolve_before_defer(iid, *a, **kw):
        if iid == bl_r12_02["item_id"] and not kw.get("resolved") and not _injected_r12_02["done"]:
            _injected_r12_02["done"] = True
            _orig_rec_att(iid, resolved=True, epoch_id="ep_r12_02_done")
        return _orig_rec_att(iid, *a, **kw)

    with patch.object(ledger, "record_backlog_attempt", side_effect=_inject_late_resolve_before_defer):
        r12_02_out = _reconcile_outstanding_slurm_intents(
            ledger=ledger,
            project_id="slurm-r12-02",
            item_id_str=bl_r12_02["item_id"],
            inc_epoch_id="epoch_000_v0",
            trial_dir=tmp_path / "trial_r12_02",
        )
    assert r12_02_out is not None and r12_02_out["work_state"] == "ACTIVE_ITERATING" and r12_02_out.get("stale_ignored") is True
    p_r12_02_snap = [p for p in ledger.list_projects() if p["project_id"] == "slurm-r12-02"][0]
    assert (p_r12_02_snap.get("autopilot") or {}).get("work_state") != "WAITING_QUOTA_RECOVERY"

    # (R12-03) Concurrent resolution during `CONFIRMED_ABSENT` cleanup (both running-experiment & active-orphan branches) MUST NOT fall through to `local_cpu`!
    local_cpu_exp_json = json.dumps(
        {
            "preregistration": {
                "hypothesis": "H",
                "estimand": "E",
                "numerator_denominator_spec": "k/100",
                "fixed_seeds": [7],
                "null_or_contradiction_rule": "Null ok",
            },
            "execution_mode": "local_cpu",
            "gpus": 0,
            "hours": 0.5,
            "script_rel": "foundry_experiments/loc_should_not_run.py",
            "output_json_rel": "foundry_experiments/loc_should_not_run.json",
            "script_code": "import json, random\nfrom pathlib import Path\nrandom.seed(7)\nPath('foundry_experiments/loc_should_not_run.json').write_text(json.dumps({'cov': 0.95}))\n",
        }
    )
    loc_exec_fn = lambda r, pr, wt: GateResult("exec_" + r, "PASS", summary="ok", evidence={"output": local_cpu_exp_json})
    for abs_kind in ("running_exp", "orphan_active_job"):
        p_abs_dir = tmp_path / f"slurm_r12_03_{abs_kind}"
        (p_abs_dir / "paper").mkdir(parents=True)
        (p_abs_dir / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
        pid_abs = f"slurm-r12-03-{abs_kind[:6]}"
        onboard_project_to_foundry(ledger, p_abs_dir, venue="JASA", project_id=pid_abs)
        bl_abs = ledger.enqueue_backlog_item(
            project_id=pid_abs,
            fingerprint=f"DESIGN_RUN_EXPERIMENT::paper/main.tex::abs_{abs_kind}",
            tier=1,
            action_type="DESIGN_RUN_EXPERIMENT",
            ev_score=99.0,
            target_rel_path="paper/main.tex",
            anchor_locator=f"abs_{abs_kind}",
            problem_statement="Verify CONFIRMED_ABSENT concurrent resolution never reaches local_cpu runner.",
        )
        eid_abs = f"exp-abs-{abs_kind[:4]}"
        jk_abs = f"{pid_abs}:{eid_abs}"

        def _loc_exec_with_concurrent_missing_id(r, _pr, _wt, _kind=abs_kind, _pid=pid_abs, _bid=bl_abs["item_id"], _eid=eid_abs, _jk=jk_abs):
            if _kind == "running_exp":
                ledger.record_preregistered_experiment(
                    exp_id=_eid,
                    project_id=_pid,
                    backlog_item_id=_bid,
                    base_epoch_id="epoch_000_v0",
                    manifest={"gpus": 0, "hours": 1.0, "slurm_job_name": f"jabs-{_kind}"},
                    execution_mode="slurm",
                    slurm_job_key=_jk,
                    status="RUNNING",
                )
            else:
                ledger.upsert_slurm_job(
                    _jk,
                    _pid,
                    str(tmp_path / f"{_eid}.sbatch"),
                    "WAITING_SLURM",
                    slurm_job_id="",
                    backlog_item_id=_bid,
                    manifest_json=json.dumps({"gpus": 0, "hours": 1.0, "slurm_job_name": f"jabs-{_kind}"}),
                )
            return GateResult("exec_" + r, "PASS", summary="ok", evidence={"output": local_cpu_exp_json})

        def _resolve_on_absent_probe(_jn: str, *_, _bid: str = bl_abs["item_id"]):
            ledger.record_backlog_attempt(_bid, resolved=True, epoch_id="ep_abs_conc_done")
            return "CONFIRMED_ABSENT", ""

        with patch("paper_arsenal.autopilot.engine._lookup_slurm_job", side_effect=_resolve_on_absent_probe), patch(
            "paper_arsenal.autopilot.engine.run_sandboxed_python_script",
            side_effect=AssertionError("local_cpu script MUST NOT execute when backlog item resolved during CONFIRMED_ABSENT cleanup!"),
        ):
            r_abs_step = execute_single_closed_loop_step(
                ledger,
                pid_abs,
                agent_invoke_fn=ok_exp_judge,
                executor_invoke_fn=_loc_exec_with_concurrent_missing_id,
                available_roles_override=["astra", "carbon"],
            )
        assert r_abs_step["work_state"] == "ACTIVE_ITERATING" and r_abs_step.get("stale_ignored") is True and r_abs_step["backlog_status"] == "RESOLVED"

    # (R12-04) Owned live orphan row in `slurm_jobs` (no `preregistered_experiments` row) MUST block fresh `enforce_single_inflight_per_item=True` reservation!
    bl_r12_04 = ledger.enqueue_backlog_item(
        project_id="slurm-r11",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r12_04_owned_orphan_live",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=96.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r12_04_owned_orphan_live",
        problem_statement="Block duplicate reservation when owned orphan slurm_jobs row is RUNNING.",
    )
    ledger.upsert_slurm_job(
        "slurm-r11:exp-owned-orph-live",
        "slurm-r11",
        str(tmp_path / "owned_orph_live.sbatch"),
        "RUNNING",
        slurm_job_id="77889",
        reserved_gpu_hours=2.0,
        backlog_item_id=bl_r12_04["item_id"],
    )
    gpu_before_04 = float(([p for p in ledger.list_projects() if p["project_id"] == "slurm-r11"][0].get("autopilot") or {}).get("gpu_hours_reserved", 0.0))
    res_dup_04 = ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r11",
        job_key="slurm-r11:exp-fresh-04",
        exp_id="exp-fresh-04",
        backlog_item_id=bl_r12_04["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 1, "hours": 2.0},
        script_path=str(tmp_path / "fresh04.sbatch"),
        epoch_id="ep_fresh04",
        add_gpu_hours=2.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
        enforce_single_inflight_per_item=True,
    )
    assert res_dup_04["allowed"] is False and res_dup_04.get("concurrent_inflight") is True and res_dup_04["exclusive_claim"] is False
    assert res_dup_04["already_active"] is True and res_dup_04["existing_slurm_job_id"] == "77889"
    assert res_dup_04["gpu_hours_reserved"] == gpu_before_04

    # (R12-05) Two interleaved harvesters processing ONE failed Slurm experiment MUST record at most ONE attempt and ONE critique!
    p_r12_05_dir = tmp_path / "slurm_r12_05"
    (p_r12_05_dir / "paper").mkdir(parents=True)
    (p_r12_05_dir / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_r12_05_dir, venue="JASA", project_id="slurm-r12-05")
    inc_wt_r12_05 = p_r12_05_dir / ".foundry" / "candidates" / "epoch_000_v0" / "worktree"
    bl_r12_05 = ledger.enqueue_backlog_item(
        project_id="slurm-r12-05",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r12_05_interleaved_harvest",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r12_05_interleaved_harvest",
        problem_statement="Ensure exact-once failure accounting across interleaved harvesters.",
        max_attempts=4,
    )
    ledger.record_backlog_attempt(bl_r12_05["item_id"], resolved=False, in_flight_slurm=True)
    out_05 = tmp_path / "out_r12_05.json"
    out_05.write_text('{"cov": 0.95}', encoding="utf-8")
    scr_05 = tmp_path / "scr_r12_05.py"
    scr_05.write_text("raise SystemExit(1)\n", encoding="utf-8")
    ledger.upsert_slurm_job("slurm-r12-05:exp-dup05", "slurm-r12-05", str(tmp_path / "dup05.sbatch"), "COMPLETED", slurm_job_id="1205", epoch_id="ep_1205")
    ledger.record_preregistered_experiment(
        exp_id="exp-dup05",
        project_id="slurm-r12-05",
        backlog_item_id=bl_r12_05["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"output_json_rel": out_05.name, "script_rel": scr_05.name},
        execution_mode="slurm",
        slurm_job_key="slurm-r12-05:exp-dup05",
        status="RUNNING",
    )
    _nested_harv = {"ran": False}

    def _interleaved_shuffle_fail(*_a, **_kw):
        if not _nested_harv["ran"]:
            _nested_harv["ran"] = True
            # Harvester B runs to completion mid-flight while Harvester A already loaded `exp["status"] == "RUNNING"`!
            harvest_completed_slurm_experiments(ledger, "slurm-r12-05", inc_wt_r12_05)
        return {"ok": False, "returncode": 1, "stdout": "", "stderr": "mismatch"}

    with patch("paper_arsenal.autopilot.engine.run_sandboxed_python_script", side_effect=_interleaved_shuffle_fail):
        harvest_completed_slurm_experiments(ledger, "slurm-r12-05", inc_wt_r12_05)
    # Even a third direct call passing `source_exp_id="exp-dup05"` MUST be ignored (`harvested_by_backlog == 1`)!
    dup_direct = _record_scientific_failure_with_autonomous_recovery(
        ledger, "slurm-r12-05", bl_r12_05, "duplicate direct harvest", five_sec_tex, source_exp_id="exp-dup05"
    )
    assert dup_direct.get("stale_ignored") is True
    bl_05_after = [p for p in ledger.list_projects() if p["project_id"] == "slurm-r12-05"][0]["backlog"][0]
    assert bl_05_after["attempt_count"] == 1 and bl_05_after["status"] == "OPEN_RETRY"
    assert len(json.loads(bl_05_after["hold_history_json"])) == 1

    # R13-01..R13-04 + Independent Final `can_run_local` Guard Regressions:
    # (R13-01) Isolated negative fixtures for (i) missing `slurm_jobs` row, (ii) conflicting `slurm_jobs.backlog_item_id`,
    # (iii) competing live experiment sharing `slurm_job_key`, PLUS (iv) valid-owner positive control!
    bl_r13_01_a = ledger.enqueue_backlog_item(
        project_id="slurm-r11",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r13_01_a_nojob",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=95.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r13_01_a_nojob",
        problem_statement="Case A: missing slurm_jobs row.",
    )
    bl_r13_01_b = ledger.enqueue_backlog_item(
        project_id="slurm-r11",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r13_01_b_conflict",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=94.5,
        target_rel_path="paper/main.tex",
        anchor_locator="r13_01_b_conflict",
        problem_statement="Case B: conflicting slurm_jobs owner.",
    )
    bl_r13_01_c = ledger.enqueue_backlog_item(
        project_id="slurm-r11",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r13_01_c_sharedjk",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=94.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r13_01_c_sharedjk",
        problem_statement="Case C: competing live experiment sharing job_key.",
    )
    bl_r13_01_pos = ledger.enqueue_backlog_item(
        project_id="slurm-r11",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r13_01_d_pos_control",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=93.5,
        target_rel_path="paper/main.tex",
        anchor_locator="r13_01_d_pos_control",
        problem_statement="Case D: valid terminal owner positive control.",
    )
    bl_r13_other = ledger.enqueue_backlog_item(
        project_id="slurm-r11",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r13_01_other_owner",
        tier=2,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=80.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r13_01_other_owner",
        problem_statement="Distinct backlog owner.",
    )
    for _bi in (bl_r13_01_a, bl_r13_01_b, bl_r13_01_c, bl_r13_01_pos):
        ledger.record_backlog_attempt(_bi["item_id"], resolved=False, in_flight_slurm=True)
    # (i) Isolated missing `slurm_jobs` row on `bl_r13_01_a`:
    ledger.record_preregistered_experiment(
        exp_id="exp-r13-nojob",
        project_id="slurm-r11",
        backlog_item_id=bl_r13_01_a["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"output_json_rel": "nj.json", "script_rel": "nj.py"},
        execution_mode="slurm",
        slurm_job_key="slurm-r11:exp-r13-nojob",
        status="FAILED",
    )
    assert ledger.can_apply_backlog_failure(bl_r13_01_a["item_id"], source_exp_id="exp-r13-nojob")[0] is False
    assert ledger.record_backlog_attempt(bl_r13_01_a["item_id"], resolved=False, source_exp_id="exp-r13-nojob").get("stale_ignored") is True
    # (ii) Isolated conflicting `slurm_jobs.backlog_item_id` on `bl_r13_01_b` (no prior unharvested rows on `bl_r13_01_b`!):
    ledger.upsert_slurm_job(
        "slurm-r11:exp-r13-conflict",
        "slurm-r11",
        str(tmp_path / "conf.sbatch"),
        "FAILED",
        slurm_job_id="1301",
        backlog_item_id=bl_r13_other["item_id"],
    )
    ledger.record_preregistered_experiment(
        exp_id="exp-r13-conflict",
        project_id="slurm-r11",
        backlog_item_id=bl_r13_01_b["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"output_json_rel": "cf.json", "script_rel": "cf.py"},
        execution_mode="slurm",
        slurm_job_key="slurm-r11:exp-r13-conflict",
        status="FAILED",
    )
    assert ledger.can_apply_backlog_failure(bl_r13_01_b["item_id"], source_exp_id="exp-r13-conflict")[0] is False
    assert ledger.record_backlog_attempt(bl_r13_01_b["item_id"], resolved=False, source_exp_id="exp-r13-conflict").get("stale_ignored") is True
    # (iii) Isolated competing live experiment sharing `slurm_job_key` on `bl_r13_01_c`:
    ledger.upsert_slurm_job(
        "slurm-r11:exp-r13-sharedjk",
        "slurm-r11",
        str(tmp_path / "shjk.sbatch"),
        "FAILED",
        slurm_job_id="1302",
        backlog_item_id=bl_r13_01_c["item_id"],
    )
    ledger.record_preregistered_experiment(
        exp_id="exp-r13-sh1",
        project_id="slurm-r11",
        backlog_item_id=bl_r13_01_c["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"output_json_rel": "sh1.json", "script_rel": "sh1.py"},
        execution_mode="slurm",
        slurm_job_key="slurm-r11:exp-r13-sharedjk",
        status="FAILED",
    )
    ledger.record_preregistered_experiment(
        exp_id="exp-r13-sh2",
        project_id="slurm-r11",
        backlog_item_id=bl_r13_01_c["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"output_json_rel": "sh2.json", "script_rel": "sh2.py"},
        execution_mode="slurm",
        slurm_job_key="slurm-r11:exp-r13-sharedjk",
        status="RUNNING",
    )
    assert ledger.can_apply_backlog_failure(bl_r13_01_c["item_id"], source_exp_id="exp-r13-sh1")[0] is False
    upd_sh1 = ledger.record_backlog_attempt(bl_r13_01_c["item_id"], resolved=False, source_exp_id="exp-r13-sh1")
    assert upd_sh1.get("stale_ignored") is True and upd_sh1["status"] == "IN_FLIGHT_SLURM" and upd_sh1["attempt_count"] == 0
    # (iv) Positive control on `bl_r13_01_pos`: valid terminal owned `slurm_jobs` row with 0 competitors succeeds once!
    ledger.upsert_slurm_job(
        "slurm-r11:exp-r13-pos",
        "slurm-r11",
        str(tmp_path / "pos13.sbatch"),
        "FAILED",
        slurm_job_id="1309",
        backlog_item_id=bl_r13_01_pos["item_id"],
    )
    ledger.record_preregistered_experiment(
        exp_id="exp-r13-pos",
        project_id="slurm-r11",
        backlog_item_id=bl_r13_01_pos["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"output_json_rel": "pos.json", "script_rel": "pos.py"},
        execution_mode="slurm",
        slurm_job_key="slurm-r11:exp-r13-pos",
        status="FAILED",
    )
    assert ledger.can_apply_backlog_failure(bl_r13_01_pos["item_id"], source_exp_id="exp-r13-pos")[0] is True
    upd_pos = ledger.record_backlog_attempt(bl_r13_01_pos["item_id"], resolved=False, hold_critique="valid recovery", source_exp_id="exp-r13-pos")
    assert not upd_pos.get("stale_ignored") and upd_pos["status"] == "OPEN_RETRY" and upd_pos["attempt_count"] == 1

    # (R13-02) Secondary reload after stale `IN_FLIGHT_SLURM` deferral detects concurrent `RESOLVED` before writing `WAITING_QUOTA_RECOVERY`!
    p_r13_02_dir = tmp_path / "slurm_r13_02"
    (p_r13_02_dir / "paper").mkdir(parents=True)
    (p_r13_02_dir / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_r13_02_dir, venue="JASA", project_id="slurm-r13-02")
    bl_r13_02 = ledger.enqueue_backlog_item(
        project_id="slurm-r13-02",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r13_02_sec_reload",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r13_02_sec_reload",
        problem_statement="Verify secondary reload checks finalized backlog status.",
    )
    ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r13-02",
        job_key="slurm-r13-02:exp-sec02",
        exp_id="exp-sec02",
        backlog_item_id=bl_r13_02["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 0, "hours": 1.0},
        script_path=str(tmp_path / "sec02.sbatch"),
        epoch_id="ep_s02",
        add_gpu_hours=0.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
        dispatch_lease_sec=60.0,
    )
    ledger.record_backlog_attempt(bl_r13_02["item_id"], resolved=False, in_flight_slurm=True)
    _orig_rec_att_13 = ledger.record_backlog_attempt

    def _resolve_right_after_inflight_defer(iid, *a, **kw):
        res_u = _orig_rec_att_13(iid, *a, **kw)
        if iid == bl_r13_02["item_id"] and not kw.get("resolved") and res_u.get("stale_ignored"):
            _orig_rec_att_13(iid, resolved=True, epoch_id="ep_r13_02_sec")
        return res_u

    with patch.object(ledger, "record_backlog_attempt", side_effect=_resolve_right_after_inflight_defer):
        r13_02_out = _reconcile_outstanding_slurm_intents(
            ledger=ledger,
            project_id="slurm-r13-02",
            item_id_str=bl_r13_02["item_id"],
            inc_epoch_id="epoch_000_v0",
            trial_dir=tmp_path / "trial_r13_02",
        )
    assert r13_02_out is not None and r13_02_out["work_state"] == "ACTIVE_ITERATING" and r13_02_out["backlog_status"] == "RESOLVED"
    p_r13_02_snap = [p for p in ledger.list_projects() if p["project_id"] == "slurm-r13-02"][0]
    assert (p_r13_02_snap.get("autopilot") or {}).get("work_state") != "WAITING_QUOTA_RECOVERY"

    # (R13-03) Unharvested `RUNNING` Slurm experiment whose scheduler job is already `COMPLETED` MUST block duplicate reservation & `sbatch` until harvest!
    p_r13_03_dir = tmp_path / "slurm_r13_03"
    (p_r13_03_dir / "paper").mkdir(parents=True)
    (p_r13_03_dir / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_r13_03_dir, venue="JASA", project_id="slurm-r13-03")
    bl_r13_03 = ledger.enqueue_backlog_item(
        project_id="slurm-r13-03",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r13_03_unharv_excl",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r13_03_unharv_excl",
        problem_statement="Preserve single-inflight exclusivity until harvest completes.",
    )
    ledger.upsert_slurm_job(
        "slurm-r13-03:exp-unharv01",
        "slurm-r13-03",
        str(tmp_path / "unharv01.sbatch"),
        "COMPLETED",
        slurm_job_id="1303",
        reserved_gpu_hours=2.0,
        backlog_item_id=bl_r13_03["item_id"],
    )
    ledger.record_preregistered_experiment(
        exp_id="exp-unharv01",
        project_id="slurm-r13-03",
        backlog_item_id=bl_r13_03["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 1, "hours": 2.0, "output_json_rel": "uh.json", "script_rel": "uh.py"},
        execution_mode="slurm",
        slurm_job_key="slurm-r13-03:exp-unharv01",
        status="RUNNING",
    )
    dup_unharv = ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r13-03",
        job_key="slurm-r13-03:exp-unharv02",
        exp_id="exp-unharv02",
        backlog_item_id=bl_r13_03["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 1, "hours": 2.0},
        script_path=str(tmp_path / "unharv02.sbatch"),
        epoch_id="ep_uh02",
        add_gpu_hours=2.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
        enforce_single_inflight_per_item=True,
    )
    assert dup_unharv["allowed"] is False and dup_unharv.get("concurrent_inflight") is True and dup_unharv["exclusive_claim"] is False
    rec_unharv = _reconcile_outstanding_slurm_intents(
        ledger=ledger,
        project_id="slurm-r13-03",
        item_id_str=bl_r13_03["item_id"],
        inc_epoch_id="epoch_000_v0",
        trial_dir=tmp_path / "trial_r13_03",
    )
    assert rec_unharv is not None and rec_unharv["work_state"] == "WAITING_SLURM" and rec_unharv["exp_id"] == "exp-unharv01"

    # (R13-04) Transactional harvest + durable replay of unconsumed terminal experiment (`status='FAILED', harvested_by_backlog=0`)!
    p_r13_04_dir = tmp_path / "slurm_r13_04"
    (p_r13_04_dir / "paper").mkdir(parents=True)
    (p_r13_04_dir / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_r13_04_dir, venue="JASA", project_id="slurm-r13-04")
    inc_wt_r13_04 = p_r13_04_dir / ".foundry" / "candidates" / "epoch_000_v0" / "worktree"
    bl_r13_04 = ledger.enqueue_backlog_item(
        project_id="slurm-r13-04",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r13_04_durable_harvest",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r13_04_durable_harvest",
        problem_statement="Recover unconsumed terminal experiment deterministically.",
        max_attempts=3,
    )
    ledger.record_backlog_attempt(bl_r13_04["item_id"], resolved=False, in_flight_slurm=True)
    ledger.upsert_slurm_job(
        "slurm-r13-04:exp-uncons04",
        "slurm-r13-04",
        str(tmp_path / "uncons04.sbatch"),
        "FAILED",
        slurm_job_id="1304",
        exit_code="1:0",
        backlog_item_id=bl_r13_04["item_id"],
    )
    ledger.record_preregistered_experiment(
        exp_id="exp-uncons04",
        project_id="slurm-r13-04",
        backlog_item_id=bl_r13_04["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"output_json_rel": "uc.json", "script_rel": "uc.py"},
        execution_mode="slurm",
        slurm_job_key="slurm-r13-04:exp-uncons04",
        status="RUNNING",
    )
    # (a) Inject an exception inside `failure_planner` mid-transaction: SQLite ROLLBACK keeps `status='RUNNING', harvested_by_backlog=0, backlog='IN_FLIGHT_SLURM'`!
    try:
        ledger.atomic_harvest_slurm_experiment(
            exp_id="exp-uncons04",
            project_id="slurm-r13-04",
            new_exp_status="FAILED",
            result={"slurm_state": "FAILED"},
            resolved=False,
            failure_planner=lambda _bl: (_ for _ in ()).throw( sqlite3.OperationalError("simulated mid-harvest fault") ),
        )
    except sqlite3.OperationalError:
        pass
    p_04_mid = [p for p in ledger.list_projects() if p["project_id"] == "slurm-r13-04"][0]
    assert p_04_mid["experiments"][0]["status"] == "RUNNING" and int(p_04_mid["experiments"][0]["harvested_by_backlog"]) == 0
    assert p_04_mid["backlog"][0]["status"] == "IN_FLIGHT_SLURM" and p_04_mid["backlog"][0]["attempt_count"] == 0
    # (b) Even if a legacy/external row already had `status='FAILED'` with `harvested_by_backlog=0`, `harvest_completed_slurm_experiments` durably replays it once!
    with sqlite3.connect(str(ledger.db_path)) as _c04:
        _c04.execute("UPDATE preregistered_experiments SET status = 'FAILED', harvested_by_backlog = 0 WHERE exp_id = 'exp-uncons04'")
    harvest_completed_slurm_experiments(ledger, "slurm-r13-04", inc_wt_r13_04)
    harvest_completed_slurm_experiments(ledger, "slurm-r13-04", inc_wt_r13_04)
    p_04_after = [p for p in ledger.list_projects() if p["project_id"] == "slurm-r13-04"][0]
    assert p_04_after["experiments"][0]["status"] == "FAILED" and int(p_04_after["experiments"][0]["harvested_by_backlog"]) == 1
    assert p_04_after["backlog"][0]["status"] == "OPEN_RETRY" and p_04_after["backlog"][0]["attempt_count"] == 1

    # (R12-03 Independent Final `can_run_local` Guard): zero prior Slurm intents (so `_reconcile_outstanding_slurm_intents` returns `None`),
    # then concurrent resolution occurs right at `shutil.which("sbatch")` before `local_cpu` executes!
    p_loc_guard = tmp_path / "slurm_r13_loc_guard"
    (p_loc_guard / "paper").mkdir(parents=True)
    (p_loc_guard / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_loc_guard, venue="JASA", project_id="slurm-r13-locg")
    bl_locg = ledger.enqueue_backlog_item(
        project_id="slurm-r13-locg",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r13_final_local_guard",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r13_final_local_guard",
        problem_statement="Pin independent post-reconcile final local_cpu execution guard.",
    )
    # Also pin direct `_reconcile_outstanding_slurm_intents` return value on `CONFIRMED_ABSENT` concurrent resolution:
    bl_dabs = ledger.enqueue_backlog_item(
        project_id="slurm-r13-locg",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r13_direct_reconcile_abs_guard",
        tier=2,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=85.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r13_direct_reconcile_abs_guard",
        problem_statement="Pin direct _reconcile_outstanding_slurm_intents post-CONFIRMED_ABSENT guard.",
    )
    ledger.upsert_slurm_job(
        "slurm-r13-locg:exp-direct-abs",
        "slurm-r13-locg",
        str(tmp_path / "dabs.sbatch"),
        "WAITING_SLURM",
        slurm_job_id="",
        backlog_item_id=bl_dabs["item_id"],
        manifest_json=json.dumps({"gpus": 0, "hours": 1.0, "slurm_job_name": "j-direct-abs"}),
    )
    with patch(
        "paper_arsenal.autopilot.engine._lookup_slurm_job",
        side_effect=lambda _jn, *_: (ledger.record_backlog_attempt(bl_dabs["item_id"], resolved=True, epoch_id="ep_dabs") and False) or ("CONFIRMED_ABSENT", ""),
    ):
        direct_rec_abs = _reconcile_outstanding_slurm_intents(
            ledger=ledger,
            project_id="slurm-r13-locg",
            item_id_str=bl_dabs["item_id"],
            inc_epoch_id="epoch_000_v0",
            trial_dir=tmp_path / "trial_dabs",
        )
    assert direct_rec_abs is not None and direct_rec_abs["work_state"] == "ACTIVE_ITERATING" and direct_rec_abs.get("stale_ignored") is True and direct_rec_abs["backlog_status"] == "RESOLVED"
    # Now test `can_run_local` independently on `bl_locg` (0 remaining live/uncleaned Slurm rows in `slurm-r13-locg`, so `_reconcile_outstanding_slurm_intents` returns `None`)!
    def _which_resolves_after_reconcile(c: str):
        if c == "sbatch":
            ledger.record_backlog_attempt(bl_locg["item_id"], resolved=True, epoch_id="ep_post_reconcile")
            return None
        return _real_which(c)

    with patch("shutil.which", side_effect=_which_resolves_after_reconcile), patch(
        "paper_arsenal.autopilot.engine.run_sandboxed_python_script",
        side_effect=AssertionError("Final can_run_local guard MUST block local_cpu after post-reconcile resolution!"),
    ):
        r_locg = execute_single_closed_loop_step(
            ledger,
            "slurm-r13-locg",
            agent_invoke_fn=ok_exp_judge,
            executor_invoke_fn=loc_exec_fn,
            available_roles_override=["astra", "carbon"],
        )
    assert r_locg["work_state"] == "ACTIVE_ITERATING" and r_locg.get("stale_ignored") is True and r_locg["backlog_status"] == "RESOLVED"

    # R14-01..R14-04: Actual `v4 -> v5` old-schema migration upgrade, legacy accepted `PREREGISTERED` exclusivity & harvest,
    # missing `INTEGRATE_EXPERIMENT_RESULTS` restoration after `RESOLVED`, and shared local/Slurm execution mutex!
    v4_db_path = tmp_path / "legacy_v4" / "ledger.sqlite"
    v4_ev_dir = tmp_path / "legacy_v4" / "events"
    v4_db_path.parent.mkdir(parents=True)
    p_v4_ws = tmp_path / "legacy_v4_ws"
    (p_v4_ws / "paper").mkdir(parents=True)
    (p_v4_ws / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    (p_v4_ws / ".foundry" / "candidates" / "epoch_000_v0" / "worktree" / "paper").mkdir(parents=True)
    inc_wt_v4 = p_v4_ws / ".foundry" / "candidates" / "epoch_000_v0" / "worktree"
    (inc_wt_v4 / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    import hashlib

    v4_ok_out = tmp_path / "v4_ok_out.json"
    v4_ok_out.write_text('{"cov": 0.96}', encoding="utf-8")
    v4_ok_out.with_name("v4_ok_out.json.verified").write_text(hashlib.sha256(v4_ok_out.read_bytes()).hexdigest(), encoding="utf-8")

    # Build a genuine pre-upgrade `v4` SQLite database (`preregistered_experiments` WITHOUT `harvested_by_backlog`)!
    with sqlite3.connect(str(v4_db_path)) as v4c:
        v4c.executescript(
            """
            CREATE TABLE projects (
                project_id TEXT PRIMARY KEY, title TEXT NOT NULL, entry_mode TEXT NOT NULL,
                target_venue TEXT NOT NULL, playbook TEXT NOT NULL, stage TEXT NOT NULL,
                status TEXT NOT NULL, workspace_dir TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL
            );
            CREATE TABLE research_backlog (
                item_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
                tier INTEGER NOT NULL, ev_score REAL NOT NULL DEFAULT 50.0, action_type TEXT NOT NULL,
                target_rel_path TEXT NOT NULL DEFAULT '', anchor_locator TEXT NOT NULL DEFAULT '',
                problem_statement TEXT NOT NULL, hold_history_json TEXT NOT NULL DEFAULT '[]',
                attempt_count INTEGER NOT NULL DEFAULT 0, max_attempts INTEGER NOT NULL DEFAULT 3,
                status TEXT NOT NULL DEFAULT 'OPEN', resolution_epoch_id TEXT NOT NULL DEFAULT '',
                created_at REAL NOT NULL, updated_at REAL NOT NULL, UNIQUE(project_id, fingerprint)
            );
            CREATE TABLE slurm_jobs (
                job_key TEXT PRIMARY KEY, project_id TEXT NOT NULL, slurm_job_id TEXT NOT NULL DEFAULT '',
                epoch_id TEXT NOT NULL DEFAULT '', script_path TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'WAITING_SLURM',
                exit_code TEXT NOT NULL DEFAULT '', submitted_at REAL NOT NULL, updated_at REAL NOT NULL
            );
            CREATE TABLE preregistered_experiments (
                exp_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, backlog_item_id TEXT NOT NULL,
                base_epoch_id TEXT NOT NULL, manifest_sha256 TEXT NOT NULL, manifest_json TEXT NOT NULL,
                execution_mode TEXT NOT NULL, slurm_job_key TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'PREREGISTERED', result_json TEXT NOT NULL DEFAULT '{}',
                created_at REAL NOT NULL, updated_at REAL NOT NULL
            );
            """
        )
        v4c.execute(
            "INSERT INTO projects VALUES ('v4-proj', 'Legacy V4', 'draft', 'JASA', 'stat', 'stage3_slurm_tournament', 'active', ?, 100.0, 100.0)",
            (str(p_v4_ws),),
        )
        # (R14-01a) Previously CONSUMED legacy failure (`OPEN_RETRY`, `attempt_count=1`, `bl.updated_at >= exp.updated_at`):
        v4c.execute(
            "INSERT INTO research_backlog VALUES ('bl-v4-consumed', 'v4-proj', 'FP::consumed', 1, 95.0, 'DESIGN_RUN_EXPERIMENT', 'paper/main.tex', 'a1', 'Consumed fail', '[\"old fail\"]', 1, 3, 'OPEN_RETRY', '', 100.0, 120.0)"
        )
        v4c.execute("INSERT INTO slurm_jobs VALUES ('v4-proj:exp-v4-cons', 'v4-proj', '1401', 'ep1', 's1.sbatch', 'FAILED', '1:0', 105.0, 110.0)")
        v4c.execute(
            "INSERT INTO preregistered_experiments VALUES ('exp-v4-cons', 'v4-proj', 'bl-v4-consumed', 'ep0', 'sha1', '{}', 'slurm', 'v4-proj:exp-v4-cons', 'FAILED', '{}', 105.0, 115.0)"
        )
        # (R14-01b) Interrupted legacy failure (`IN_FLIGHT_SLURM`, `attempt_count=0`, `exp.updated_at > bl.updated_at`):
        v4c.execute(
            "INSERT INTO research_backlog VALUES ('bl-v4-interrupted', 'v4-proj', 'FP::interrupted', 1, 94.0, 'DESIGN_RUN_EXPERIMENT', 'paper/main.tex', 'a2', 'Interrupted fail', '[]', 0, 3, 'IN_FLIGHT_SLURM', '', 100.0, 110.0)"
        )
        v4c.execute("INSERT INTO slurm_jobs VALUES ('v4-proj:exp-v4-intr', 'v4-proj', '1402', 'ep2', 's2.sbatch', 'FAILED', '1:0', 105.0, 112.0)")
        v4c.execute(
            "INSERT INTO preregistered_experiments VALUES ('exp-v4-intr', 'v4-proj', 'bl-v4-interrupted', 'ep0', 'sha2', '{}', 'slurm', 'v4-proj:exp-v4-intr', 'FAILED', '{}', 105.0, 118.0)"
        )
        # (R14-02) Legacy crash between `upsert_slurm_job(COMPLETED)` and `PREREGISTERED -> RUNNING` (`slurm_job_key=''`):
        v4c.execute(
            "INSERT INTO research_backlog VALUES ('bl-v4-prereg', 'v4-proj', 'FP::prereg_acc', 1, 93.0, 'DESIGN_RUN_EXPERIMENT', 'paper/main.tex', 'a3', 'Legacy prereg accepted', '[]', 0, 3, 'OPEN', '', 100.0, 100.0)"
        )
        v4c.execute(
            "INSERT INTO slurm_jobs VALUES ('v4-proj:exp-v4-prereg', 'v4-proj', '1403', 'ep3', ?, 'COMPLETED', '0:0', 105.0, 115.0)",
            (str(tmp_path / "s3_ok.sbatch"),),
        )
        m3_json = json.dumps({"output_json_rel": v4_ok_out.name, "script_rel": "s3.py", "verify_on_compute": True})
        v4c.execute(
            "INSERT INTO preregistered_experiments VALUES ('exp-v4-prereg', 'v4-proj', 'bl-v4-prereg', 'ep0', 'sha3', ?, 'slurm', '', 'PREREGISTERED', '{}', 104.0, 104.0)",
            (m3_json,),
        )
        # (R14-03) Interrupted legacy verified success (`COMPLETED_VERIFIED`, `RESOLVED` committed with `attempt_count=1`, missing `INTEGRATE_EXPERIMENT_RESULTS`!):
        v4c.execute(
            "INSERT INTO research_backlog VALUES ('bl-v4-no-integ', 'v4-proj', 'FP::no_integ', 1, 92.0, 'DESIGN_RUN_EXPERIMENT', 'paper/main.tex', 'a4', 'Resolved missing integ', '[]', 1, 3, 'RESOLVED', 'ep4', 100.0, 116.0)"
        )
        v4c.execute("INSERT INTO slurm_jobs VALUES ('v4-proj:exp-v4-nointeg', 'v4-proj', '1404', 'ep4', 's4.sbatch', 'COMPLETED', '0:0', 105.0, 114.0)")
        v4c.execute(
            "INSERT INTO preregistered_experiments VALUES ('exp-v4-nointeg', 'v4-proj', 'bl-v4-no-integ', 'ep0', 'sha4', '{\"output_json_rel\":\"o4.json\"}', 'slurm', 'v4-proj:exp-v4-nointeg', 'COMPLETED_VERIFIED', '{\"cov\":0.95}', 105.0, 115.0)"
        )

    # Open with upgraded `FoundryLedger` (runs `v4 -> v5` migration!):
    upgraded_ledger = FoundryLedger(v4_db_path, v4_ev_dir)
    # Before harvest runs after upgrade, `bl-v4-prereg` MUST retain exclusivity (blocking fresh reservation & reconciling to `WAITING_SLURM`)!
    dup_v4_prereg = upgraded_ledger.reserve_and_record_slurm_intent(
        project_id="v4-proj",
        job_key="v4-proj:exp-v4-dup",
        exp_id="exp-v4-dup",
        backlog_item_id="bl-v4-prereg",
        base_epoch_id="ep0",
        manifest={"gpus": 1, "hours": 1.0},
        script_path=str(tmp_path / "dup_v4.sbatch"),
        epoch_id="ep_dup",
        add_gpu_hours=1.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
        enforce_single_inflight_per_item=True,
    )
    assert dup_v4_prereg["allowed"] is False and dup_v4_prereg["exclusive_claim"] is False and dup_v4_prereg.get("concurrent_inflight") is True
    # Also verify runtime (unmigrated) `PREREGISTERED` + `COMPLETED` scheduler job retains exclusivity in `_find_active_slurm_for_item`, reconciliation, and reservation!
    bl_rt_prereg = upgraded_ledger.enqueue_backlog_item(
        project_id="v4-proj",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r14_02_runtime_prereg",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=91.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r14_02_rt",
        problem_statement="Runtime PREREGISTERED + COMPLETED scheduler job.",
    )
    upgraded_ledger.record_preregistered_experiment(
        exp_id="exp-rt-prereg",
        project_id="v4-proj",
        backlog_item_id=bl_rt_prereg["item_id"],
        base_epoch_id="ep0",
        manifest={"output_json_rel": v4_ok_out.name, "script_rel": "srt.py", "verify_on_compute": True},
        execution_mode="slurm",
        slurm_job_key="",
        status="PREREGISTERED",
    )
    upgraded_ledger.upsert_slurm_job(
        "v4-proj:exp-rt-prereg",
        "v4-proj",
        str(tmp_path / "srt.sbatch"),
        "COMPLETED",
        slurm_job_id="1405",
        epoch_id="ep5",
    )
    rec_rt = _reconcile_outstanding_slurm_intents(
        ledger=upgraded_ledger,
        project_id="v4-proj",
        item_id_str=bl_rt_prereg["item_id"],
        inc_epoch_id="ep0",
        trial_dir=tmp_path / "trial_rt_prereg",
    )
    assert rec_rt is not None and rec_rt["work_state"] == "WAITING_SLURM" and rec_rt["exp_id"] == "exp-rt-prereg"
    dup_rt = upgraded_ledger.reserve_and_record_slurm_intent(
        project_id="v4-proj",
        job_key="v4-proj:exp-rt-dup",
        exp_id="exp-rt-dup",
        backlog_item_id=bl_rt_prereg["item_id"],
        base_epoch_id="ep0",
        manifest={"gpus": 1, "hours": 1.0},
        script_path=str(tmp_path / "rt_dup.sbatch"),
        epoch_id="ep_rt_dup",
        add_gpu_hours=1.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
        enforce_single_inflight_per_item=True,
    )
    assert dup_rt["allowed"] is False and dup_rt["exclusive_claim"] is False

    # Run TWO upgraded harvest passes on `v4-proj`:
    harvest_completed_slurm_experiments(upgraded_ledger, "v4-proj", inc_wt_v4)
    harvest_completed_slurm_experiments(upgraded_ledger, "v4-proj", inc_wt_v4)
    v4_after = [p for p in upgraded_ledger.list_projects() if p["project_id"] == "v4-proj"][0]
    v4_bls = {b["item_id"]: b for b in v4_after["backlog"]}
    # R14-01a: Previously consumed failure stayed at `attempt_count == 1` (ZERO double-charge!):
    assert v4_bls["bl-v4-consumed"]["status"] == "OPEN_RETRY" and v4_bls["bl-v4-consumed"]["attempt_count"] == 1
    assert len(json.loads(v4_bls["bl-v4-consumed"]["hold_history_json"])) == 1
    # R14-01b: Interrupted `IN_FLIGHT_SLURM` failure recovered cleanly to `OPEN_RETRY` with `attempt_count == 1`:
    assert v4_bls["bl-v4-interrupted"]["status"] == "OPEN_RETRY" and v4_bls["bl-v4-interrupted"]["attempt_count"] == 1
    # R14-02: Both migrated `exp-v4-prereg` and runtime `exp-rt-prereg` harvested to `RESOLVED` + created integration tickets:
    assert v4_bls["bl-v4-prereg"]["status"] == "RESOLVED"
    assert v4_bls[bl_rt_prereg["item_id"]]["status"] == "RESOLVED"
    # R14-03: Interrupted `bl-v4-no-integ` preserved `RESOLVED`, `resolution_epoch_id == 'ep4'`, and `attempt_count == 1`, AND restored its `INTEGRATE_EXPERIMENT_RESULTS` ticket!
    assert v4_bls["bl-v4-no-integ"]["status"] == "RESOLVED" and v4_bls["bl-v4-no-integ"]["attempt_count"] == 1 and v4_bls["bl-v4-no-integ"]["resolution_epoch_id"] == "ep4"
    integ_anchors = [b["anchor_locator"] for b in v4_after["backlog"] if b["action_type"] == "INTEGRATE_EXPERIMENT_RESULTS"]
    assert integ_anchors.count("exp-v4-nointeg") == 1 and integ_anchors.count("exp-v4-prereg") == 1 and integ_anchors.count("exp-rt-prereg") == 1

    # (R14-04) Shared transactional local/Slurm execution mutex:
    # (a) Concurrent `INTENT_RECORDED` Slurm reservation injected during `shutil.which("sbatch")` MUST block `local_cpu` execution!
    p_r14_04 = tmp_path / "slurm_r14_04"
    (p_r14_04 / "paper").mkdir(parents=True)
    (p_r14_04 / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_r14_04, venue="JASA", project_id="slurm-r14-04")
    bl_r14_04 = ledger.enqueue_backlog_item(
        project_id="slurm-r14-04",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r14_04_shared_mutex",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r14_04_shared_mutex",
        problem_statement="Prevent local_cpu execution when concurrent INTENT_RECORDED claim exists.",
    )

    def _which_reserves_slurm_intent(c: str):
        if c == "sbatch":
            claim_conc = ledger.reserve_and_record_slurm_intent(
                project_id="slurm-r14-04",
                job_key="slurm-r14-04:exp-conc-intent",
                exp_id="exp-conc-intent",
                backlog_item_id=bl_r14_04["item_id"],
                base_epoch_id="epoch_000_v0",
                manifest={"gpus": 1, "hours": 1.0},
                script_path=str(tmp_path / "conc_intent.sbatch"),
                epoch_id="ep_conc_i",
                add_gpu_hours=1.0,
                max_agent_calls=100,
                max_gpu_hours=20.0,
                dispatch_lease_sec=60.0,
            )
            assert claim_conc["allowed"] is True and claim_conc["exclusive_claim"] is True
            return None
        return _real_which(c)

    with patch("shutil.which", side_effect=_which_reserves_slurm_intent), patch(
        "paper_arsenal.autopilot.engine.run_sandboxed_python_script",
        side_effect=AssertionError("local_cpu runner MUST NOT run while concurrent worker holds INTENT_RECORDED Slurm claim!"),
    ):
        r_mutex_loc = execute_single_closed_loop_step(
            ledger,
            "slurm-r14-04",
            agent_invoke_fn=ok_exp_judge,
            executor_invoke_fn=loc_exec_fn,
            available_roles_override=["astra", "carbon"],
        )
    assert r_mutex_loc["work_state"] == "WAITING_QUOTA_RECOVERY" and r_mutex_loc.get("infra_deferred") is True
    # (b) Converse direction: active `RUNNING_LOCAL` claim blocks concurrent `reserve_and_record_slurm_intent`!
    bl_r14_04_b = ledger.enqueue_backlog_item(
        project_id="slurm-r14-04",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r14_04_running_local_blocks_slurm",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=98.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r14_04_b",
        problem_statement="Prevent Slurm reservation while RUNNING_LOCAL claim is active.",
    )
    loc_c_ok = ledger.claim_local_experiment_execution(
        exp_id="exp-loc-active",
        project_id="slurm-r14-04",
        backlog_item_id=bl_r14_04_b["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"output_json_rel": "la.json", "script_rel": "la.py"},
    )
    assert loc_c_ok["allowed"] is True and loc_c_ok["exclusive_claim"] is True
    slurm_blocked_by_loc = ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r14-04",
        job_key="slurm-r14-04:exp-vs-loc",
        exp_id="exp-vs-loc",
        backlog_item_id=bl_r14_04_b["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 1, "hours": 1.0},
        script_path=str(tmp_path / "vs_loc.sbatch"),
        epoch_id="ep_vs_loc",
        add_gpu_hours=1.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
        enforce_single_inflight_per_item=True,
    )
    assert slurm_blocked_by_loc["allowed"] is False and slurm_blocked_by_loc.get("concurrent_inflight") is True and slurm_blocked_by_loc["exclusive_claim"] is False

    # R15-01..R15-05 & R16-01..R16-06: Crash-consistent `v4 -> v5` migration rollback & reopen, runtime `PREREGISTERED` reconciliation,
    # strict persisted resolution-epoch ownership, cross-backend identity/ownership mutex, atomic local promotion+finalization & lease fencing,
    # attributable GPU-hour provenance conservation, and non-signalling Windows PID liveness!
    from paper_arsenal.autopilot.worktree import AutoresearchGitRepo
    from paper_arsenal.ledger.store import _pid_is_alive

    # (R15-01) Inject mid-backfill fault AFTER actual DDL (`ALTER TABLE`) and first backfill `UPDATE` via SQLite trigger ->
    # full rollback leaves column/data/version unadvanced (`'4'`); dropping trigger & reopening completes backfill with 0 double-charge!
    v4_crash_db = tmp_path / "legacy_v4_crash" / "ledger.sqlite"
    v4_crash_ev = tmp_path / "legacy_v4_crash" / "events"
    v4_crash_db.parent.mkdir(parents=True)
    with sqlite3.connect(str(v4_crash_db)) as c4f:
        c4f.executescript(
            """
            CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            INSERT INTO schema_meta VALUES ('schema_version', '4');
            CREATE TABLE projects (
                project_id TEXT PRIMARY KEY, title TEXT NOT NULL, entry_mode TEXT NOT NULL,
                target_venue TEXT NOT NULL, playbook TEXT NOT NULL, stage TEXT NOT NULL,
                status TEXT NOT NULL, workspace_dir TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL
            );
            CREATE TABLE research_backlog (
                item_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
                tier INTEGER NOT NULL, ev_score REAL NOT NULL DEFAULT 50.0, action_type TEXT NOT NULL,
                target_rel_path TEXT NOT NULL DEFAULT '', anchor_locator TEXT NOT NULL DEFAULT '',
                problem_statement TEXT NOT NULL, hold_history_json TEXT NOT NULL DEFAULT '[]',
                attempt_count INTEGER NOT NULL DEFAULT 0, max_attempts INTEGER NOT NULL DEFAULT 3,
                status TEXT NOT NULL DEFAULT 'OPEN', resolution_epoch_id TEXT NOT NULL DEFAULT '',
                created_at REAL NOT NULL, updated_at REAL NOT NULL, UNIQUE(project_id, fingerprint)
            );
            CREATE TABLE slurm_jobs (
                job_key TEXT PRIMARY KEY, project_id TEXT NOT NULL, slurm_job_id TEXT NOT NULL DEFAULT '',
                epoch_id TEXT NOT NULL DEFAULT '', script_path TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'FAILED',
                exit_code TEXT NOT NULL DEFAULT '', submitted_at REAL NOT NULL, updated_at REAL NOT NULL
            );
            CREATE TABLE preregistered_experiments (
                exp_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, backlog_item_id TEXT NOT NULL,
                base_epoch_id TEXT NOT NULL, manifest_sha256 TEXT NOT NULL, manifest_json TEXT NOT NULL,
                execution_mode TEXT NOT NULL, slurm_job_key TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'PREREGISTERED', result_json TEXT NOT NULL DEFAULT '{}',
                created_at REAL NOT NULL, updated_at REAL NOT NULL
            );
            CREATE TRIGGER fail_mid_backfill
            BEFORE UPDATE ON preregistered_experiments
            WHEN NEW.exp_id = 'exp-c2'
            BEGIN
                SELECT RAISE(ABORT, 'injected mid-backfill fault after exp-c1 update');
            END;
            """
        )
        c4f.execute(
            "INSERT INTO projects VALUES ('v4-crash-p', 'Crash V4', 'draft', 'JASA', 'stat', 'stage3_slurm_tournament', 'active', ?, 100.0, 100.0)",
            (str(p_v4_ws),),
        )
        c4f.execute(
            "INSERT INTO research_backlog VALUES ('bl-v4-c1', 'v4-crash-p', 'FP::c1', 1, 95.0, 'DESIGN_RUN_EXPERIMENT', 'paper/main.tex', 'a1', 'Consumed fail 1', '[\"old1\"]', 1, 3, 'OPEN_RETRY', '', 100.0, 120.0)"
        )
        c4f.execute(
            "INSERT INTO research_backlog VALUES ('bl-v4-c2', 'v4-crash-p', 'FP::c2', 1, 94.0, 'DESIGN_RUN_EXPERIMENT', 'paper/main.tex', 'a2', 'Consumed fail 2', '[\"old2\"]', 1, 3, 'OPEN_RETRY', '', 100.0, 120.0)"
        )
        c4f.execute("INSERT INTO slurm_jobs VALUES ('v4-crash-p:exp-c1', 'v4-crash-p', '1501', 'ep1', 's1.sbatch', 'FAILED', '1:0', 105.0, 110.0)")
        c4f.execute("INSERT INTO slurm_jobs VALUES ('v4-crash-p:exp-c2', 'v4-crash-p', '1502', 'ep2', 's2.sbatch', 'FAILED', '1:0', 105.0, 110.0)")
        c4f.execute(
            "INSERT INTO preregistered_experiments VALUES ('exp-c1', 'v4-crash-p', 'bl-v4-c1', 'ep0', 'sha1', '{}', 'slurm', 'v4-crash-p:exp-c1', 'FAILED', '{}', 105.0, 115.0)"
        )
        c4f.execute(
            "INSERT INTO preregistered_experiments VALUES ('exp-c2', 'v4-crash-p', 'bl-v4-c2', 'ep0', 'sha2', '{}', 'slurm', 'v4-crash-p:exp-c2', 'FAILED', '{}', 105.0, 115.0)"
        )

    with pytest.raises(sqlite3.DatabaseError):
        FoundryLedger(v4_crash_db, v4_crash_ev)
    # Verify atomic DDL+backfill rollback: `harvested_by_backlog` was rolled back and `schema_version` remained `'4'`!
    with sqlite3.connect(str(v4_crash_db)) as c4_chk:
        cols_after_rb = {r[1] for r in c4_chk.execute("PRAGMA table_info(preregistered_experiments)").fetchall()}
        ver_after_rb = c4_chk.execute("SELECT value FROM schema_meta WHERE key = 'schema_version'").fetchone()[0]
        c4_chk.execute("DROP TRIGGER fail_mid_backfill;")
    assert "harvested_by_backlog" not in cols_after_rb and ver_after_rb == "4"
    # Reopen normally after rollback -> historical backfill runs and subsequent harvest does NOT double-charge (`attempt_count == 1`)!
    recovered_v4_ledger = FoundryLedger(v4_crash_db, v4_crash_ev)
    harvest_completed_slurm_experiments(recovered_v4_ledger, "v4-crash-p", inc_wt_v4)
    bls_after_rb = {b["item_id"]: b for b in [p for p in recovered_v4_ledger.list_projects() if p["project_id"] == "v4-crash-p"][0]["backlog"]}
    assert bls_after_rb["bl-v4-c1"]["status"] == "OPEN_RETRY" and bls_after_rb["bl-v4-c1"]["attempt_count"] == 1
    assert bls_after_rb["bl-v4-c2"]["status"] == "OPEN_RETRY" and bls_after_rb["bl-v4-c2"]["attempt_count"] == 1

    # (R15-02) Runtime `PREREGISTERED` Slurm experiment + `WAITING_SLURM` missing-ID job: BOTH `FOUND, 17441` recovery AND `CONFIRMED_ABSENT` cleanup succeed!
    p_r15_02 = tmp_path / "slurm_r15_02"
    (p_r15_02 / "paper").mkdir(parents=True)
    (p_r15_02 / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_r15_02, venue="JASA", project_id="slurm-r15-02")
    bl_r15_02_f = ledger.enqueue_backlog_item(
        project_id="slurm-r15-02",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r15_02_found",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r15_02_found",
        problem_statement="Runtime PREREGISTERED + WAITING_SLURM missing-ID FOUND recovery.",
    )
    ledger.record_preregistered_experiment(
        exp_id="exp-r15-f",
        project_id="slurm-r15-02",
        backlog_item_id=bl_r15_02_f["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 1, "hours": 2.0, "slurm_job_name": "j-r15-found"},
        execution_mode="slurm",
        slurm_job_key="",
        status="PREREGISTERED",
    )
    ledger.upsert_slurm_job("slurm-r15-02:exp-r15-f", "slurm-r15-02", str(tmp_path / "r15f.sbatch"), "WAITING_SLURM", slurm_job_id="", reserved_gpu_hours=2.0)
    with patch("paper_arsenal.autopilot.engine._lookup_slurm_job", return_value=("FOUND", "17441")):
        rec_r15_f = _reconcile_outstanding_slurm_intents(
            ledger=ledger,
            project_id="slurm-r15-02",
            item_id_str=bl_r15_02_f["item_id"],
            inc_epoch_id="epoch_000_v0",
            trial_dir=tmp_path / "trial_r15_f",
        )
    assert rec_r15_f is not None and rec_r15_f["work_state"] == "WAITING_SLURM" and rec_r15_f["slurm_job_id"] == "17441"
    p_15_02_snap = [p for p in ledger.list_projects() if p["project_id"] == "slurm-r15-02"][0]
    exp_15_f = [e for e in p_15_02_snap["experiments"] if e["exp_id"] == "exp-r15-f"][0]
    job_15_f = [j for j in p_15_02_snap["slurm_jobs"] if j["job_key"] == "slurm-r15-02:exp-r15-f"][0]
    bl_15_f = [b for b in p_15_02_snap["backlog"] if b["item_id"] == bl_r15_02_f["item_id"]][0]
    assert exp_15_f["status"] == "RUNNING" and job_15_f["slurm_job_id"] == "17441" and bl_15_f["status"] == "IN_FLIGHT_SLURM"

    bl_r15_02_a = ledger.enqueue_backlog_item(
        project_id="slurm-r15-02",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r15_02_absent",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=98.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r15_02_absent",
        problem_statement="Runtime PREREGISTERED + WAITING_SLURM missing-ID CONFIRMED_ABSENT cleanup.",
    )
    ledger.reserve_project_budget("slurm-r15-02", add_gpu_hours=2.0, max_agent_calls=100, max_gpu_hours=20.0)
    ledger.record_preregistered_experiment(
        exp_id="exp-r15-a",
        project_id="slurm-r15-02",
        backlog_item_id=bl_r15_02_a["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 1, "hours": 2.0, "slurm_job_name": "j-r15-absent"},
        execution_mode="slurm",
        slurm_job_key="",
        status="PREREGISTERED",
    )
    ledger.upsert_slurm_job("slurm-r15-02:exp-r15-a", "slurm-r15-02", str(tmp_path / "r15a.sbatch"), "WAITING_SLURM", slurm_job_id="", reserved_gpu_hours=2.0)
    cl_r15_a = ledger.cleanup_confirmed_absent_missing_id_slurm("slurm-r15-02", job_key="slurm-r15-02:exp-r15-a", exp_id="exp-r15-a")
    assert cl_r15_a["cleaned"] is True and cl_r15_a["released"] is True and cl_r15_a["gpu_hours_reserved"] == 0.0

    # (R15-03 & R16-03) Follow-up restoration rejects mismatched resolution ownership AND caller-supplied missing-epoch bypass!
    bl_r15_03 = ledger.enqueue_backlog_item(
        project_id="slurm-r15-02",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r15_03_epoch_mismatch",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=97.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r15_03_ep",
        problem_statement="Verify scheduler epoch vs resolution_epoch_id ownership check.",
    )
    ledger.record_backlog_attempt(bl_r15_03["item_id"], resolved=True, epoch_id="other")
    ledger.upsert_slurm_job("slurm-r15-02:exp-r15-ep", "slurm-r15-02", str(tmp_path / "r15ep.sbatch"), "COMPLETED", slurm_job_id="1503", epoch_id="ep")
    ledger.record_preregistered_experiment(
        exp_id="exp-r15-ep",
        project_id="slurm-r15-02",
        backlog_item_id=bl_r15_03["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"output_json_rel": "ep.json", "script_rel": "ep.py"},
        execution_mode="slurm",
        slurm_job_key="slurm-r15-02:exp-r15-ep",
        status="RUNNING",
    )
    harv_mismatch = ledger.atomic_harvest_slurm_experiment(
        exp_id="exp-r15-ep",
        project_id="slurm-r15-02",
        new_exp_status="COMPLETED_VERIFIED",
        result={"cov": 0.95},
        resolved=True,
        epoch_id="",
        followup_item={
            "fingerprint": "INTEGRATE_EXPERIMENT_RESULTS::paper/main.tex::exp-r15-ep",
            "tier": 1,
            "action_type": "INTEGRATE_EXPERIMENT_RESULTS",
            "ev_score": 95.0,
            "target_rel_path": "paper/main.tex",
            "anchor_locator": "exp-r15-ep",
            "problem_statement": "Should NOT be inserted on mismatched resolution epoch!",
        },
    )
    assert harv_mismatch["claimed"] is False and harv_mismatch["backlog_applied"] is False
    p_15_03_after = [p for p in ledger.list_projects() if p["project_id"] == "slurm-r15-02"][0]
    assert not any(b["anchor_locator"] == "exp-r15-ep" for b in p_15_03_after["backlog"])

    # R16-03: Persisted scheduler epoch `""`, caller `epoch_id="ep"`, `resolution_epoch_id="ep"`, and 2 historical experiments -> MUST NOT restore follow-up!
    bl_r16_03 = ledger.enqueue_backlog_item(
        project_id="slurm-r15-02",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r16_03_caller_bypass",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=96.5,
        target_rel_path="paper/main.tex",
        anchor_locator="r16_03_ep",
        problem_statement="Verify caller epoch cannot bypass empty persisted scheduler epoch.",
    )
    ledger.record_backlog_attempt(bl_r16_03["item_id"], resolved=True, epoch_id="ep")
    ledger.record_preregistered_experiment(
        exp_id="exp-r16-hist1",
        project_id="slurm-r15-02",
        backlog_item_id=bl_r16_03["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"output_json_rel": "h1.json", "script_rel": "h1.py"},
        execution_mode="slurm",
        slurm_job_key="slurm-r15-02:exp-r16-hist1",
        status="COMPLETED_VERIFIED",
    )
    ledger.upsert_slurm_job("slurm-r15-02:exp-r16-bypass", "slurm-r15-02", str(tmp_path / "r16by.sbatch"), "COMPLETED", slurm_job_id="1603", epoch_id="")
    ledger.record_preregistered_experiment(
        exp_id="exp-r16-bypass",
        project_id="slurm-r15-02",
        backlog_item_id=bl_r16_03["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"output_json_rel": "by.json", "script_rel": "by.py"},
        execution_mode="slurm",
        slurm_job_key="slurm-r15-02:exp-r16-bypass",
        status="RUNNING",
    )
    harv_r16_03 = ledger.atomic_harvest_slurm_experiment(
        exp_id="exp-r16-bypass",
        project_id="slurm-r15-02",
        new_exp_status="COMPLETED_VERIFIED",
        result={"cov": 0.95},
        resolved=True,
        epoch_id="ep",
        followup_item={
            "fingerprint": "INTEGRATE_EXPERIMENT_RESULTS::paper/main.tex::exp-r16-bypass",
            "tier": 1,
            "action_type": "INTEGRATE_EXPERIMENT_RESULTS",
            "ev_score": 95.0,
            "target_rel_path": "paper/main.tex",
            "anchor_locator": "exp-r16-bypass",
            "problem_statement": "Must NOT be inserted via caller-supplied epoch!",
        },
    )
    assert harv_r16_03["claimed"] is False and harv_r16_03["backlog_applied"] is False
    p_16_03_after = [p for p in ledger.list_projects() if p["project_id"] == "slurm-r15-02"][0]
    assert not any(b["anchor_locator"] == "exp-r16-bypass" for b in p_16_03_after["backlog"])

    # (R15-04 & R16-05) Repeat identical active local claim returns `exclusive_claim=False`; default-arg Slurm reservation during `RUNNING_LOCAL` is rejected;
    # AND reciprocal cross-backend (`slurm` vs `local_cpu`) + `backlog_item_id` ownership validation rejects mismatched claims!
    dup_same_loc = ledger.claim_local_experiment_execution(
        exp_id="exp-loc-active",
        project_id="slurm-r14-04",
        backlog_item_id=bl_r14_04_b["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"output_json_rel": "la.json", "script_rel": "la.py"},
    )
    assert dup_same_loc["allowed"] is False and dup_same_loc["exclusive_claim"] is False and dup_same_loc.get("idempotent_replay") is True
    gpu_r14_before = float(([p for p in ledger.list_projects() if p["project_id"] == "slurm-r14-04"][0].get("autopilot") or {}).get("gpu_hours_reserved", 0.0))
    slurm_default_during_loc = ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r14-04",
        job_key="slurm-r14-04:exp-default-vs-loc",
        exp_id="exp-default-vs-loc",
        backlog_item_id=bl_r14_04_b["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 1, "hours": 2.0},
        script_path=str(tmp_path / "def_vs_loc.sbatch"),
        epoch_id="ep_def_vs_loc",
        add_gpu_hours=2.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
    )
    assert slurm_default_during_loc["allowed"] is False and slurm_default_during_loc["exclusive_claim"] is False
    assert slurm_default_during_loc["gpu_hours_reserved"] == gpu_r14_before

    bl_r16_05 = ledger.enqueue_backlog_item(
        project_id="slurm-r14-04",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r16_05_mode_mutex",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=95.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r16_05_mode",
        problem_statement="Verify cross-backend execution_mode and backlog_item_id validation.",
    )
    man_r16_05 = {"gpus": 1, "hours": 1.0, "output_json_rel": "m5.json", "script_rel": "m5.py"}
    ledger.record_preregistered_experiment(
        exp_id="exp-slurm-pre-r16",
        project_id="slurm-r14-04",
        backlog_item_id=bl_r16_05["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest=man_r16_05,
        execution_mode="slurm",
        status="PREREGISTERED",
    )
    loc_on_slurm = ledger.claim_local_experiment_execution(
        exp_id="exp-slurm-pre-r16",
        project_id="slurm-r14-04",
        backlog_item_id=bl_r16_05["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest=man_r16_05,
    )
    assert loc_on_slurm["allowed"] is False and loc_on_slurm.get("mode_conflict") is True and loc_on_slurm["exclusive_claim"] is False
    ledger.record_preregistered_experiment(
        exp_id="exp-loc-pre-r16",
        project_id="slurm-r14-04",
        backlog_item_id=bl_r16_05["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest=man_r16_05,
        execution_mode="local_cpu",
        status="PREREGISTERED",
    )
    slurm_on_loc_pre = ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r14-04",
        job_key="slurm-r14-04:exp-loc-pre-r16",
        exp_id="exp-loc-pre-r16",
        backlog_item_id=bl_r16_05["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest=man_r16_05,
        script_path=str(tmp_path / "m5.sbatch"),
        epoch_id="ep_m5",
        add_gpu_hours=1.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
    )
    assert slurm_on_loc_pre["allowed"] is False and slurm_on_loc_pre.get("mode_conflict") is True and slurm_on_loc_pre["exclusive_claim"] is False
    bl_r16_05_other = ledger.enqueue_backlog_item(
        project_id="slurm-r14-04",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r16_05_other_bid",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=94.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r16_05_other",
        problem_statement="Mismatched backlog ownership target.",
    )
    loc_wrong_bid = ledger.claim_local_experiment_execution(
        exp_id="exp-loc-pre-r16",
        project_id="slurm-r14-04",
        backlog_item_id=bl_r16_05_other["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest=man_r16_05,
    )
    assert loc_wrong_bid["allowed"] is False and loc_wrong_bid.get("ownership_conflict") is True

    # (R16-04) GPU reservation provenance conservation across independent live jobs, standalone `PREREGISTERED` promotion/cleanup, & orphan replays!
    p_r16_04 = tmp_path / "slurm_r16_04"
    (p_r16_04 / "paper").mkdir(parents=True)
    (p_r16_04 / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_r16_04, venue="JASA", project_id="slurm-r16-04")
    bl_r16_live = ledger.enqueue_backlog_item(
        project_id="slurm-r16-04",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r16_04_live_j1",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r16_04_j1",
        problem_statement="Independent live Slurm job holding 2.0 GPU-hours.",
    )
    r_j1 = ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r16-04",
        job_key="slurm-r16-04:exp-j1",
        exp_id="exp-j1",
        backlog_item_id=bl_r16_live["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 1, "hours": 2.0, "slurm_job_name": "j1-live"},
        script_path=str(tmp_path / "j1.sbatch"),
        epoch_id="ep_j1",
        add_gpu_hours=2.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
    )
    assert r_j1["allowed"] is True and r_j1["gpu_hours_reserved"] == 2.0
    ledger.transition_slurm_intent_and_release_gpu(
        "slurm-r16-04",
        job_key="slurm-r16-04:exp-j1",
        exp_id="exp-j1",
        new_job_state="RUNNING",
        new_exp_status="RUNNING",
        slurm_job_id="16041",
        in_flight_backlog_item_id=bl_r16_live["item_id"],
    )
    bl_r16_pre = ledger.enqueue_backlog_item(
        project_id="slurm-r16-04",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r16_04_standalone_pre",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=98.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r16_04_pre",
        problem_statement="Standalone PREREGISTERED Slurm experiment.",
    )
    man_r16_pre = {"gpus": 1, "hours": 2.0, "slurm_job_name": "j2-pre"}
    ledger.record_preregistered_experiment(
        exp_id="exp-pre-direct",
        project_id="slurm-r16-04",
        backlog_item_id=bl_r16_pre["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest=man_r16_pre,
        execution_mode="slurm",
        status="PREREGISTERED",
    )
    cl_direct_pre = ledger.cleanup_confirmed_absent_missing_id_slurm("slurm-r16-04", job_key="slurm-r16-04:exp-pre-direct", exp_id="exp-pre-direct")
    assert cl_direct_pre["cleaned"] is True and cl_direct_pre["gpu_hours_reserved"] == 2.0
    # Promote a standalone `PREREGISTERED` row via `reserve_and_record_slurm_intent` -> charges its own 2.0h (`4.0` total), then confirmed-absence refunds ONLY its 2.0h (`2.0` left on J1)!
    ledger.record_preregistered_experiment(
        exp_id="exp-pre-resv",
        project_id="slurm-r16-04",
        backlog_item_id=bl_r16_pre["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest=man_r16_pre,
        execution_mode="slurm",
        status="PREREGISTERED",
    )
    res_from_pre = ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r16-04",
        job_key="slurm-r16-04:exp-pre-resv",
        exp_id="exp-pre-resv",
        backlog_item_id=bl_r16_pre["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest=man_r16_pre,
        script_path=str(tmp_path / "j2_pre.sbatch"),
        epoch_id="ep_j2",
        add_gpu_hours=2.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
    )
    assert res_from_pre["allowed"] is True and res_from_pre["exclusive_claim"] is True and res_from_pre["gpu_hours_reserved"] == 4.0
    def confirm_absence(trial_dir):
        start = time.time()
        with patch("paper_arsenal.autopilot.engine._lookup_slurm_job", return_value=("CONFIRMED_ABSENT", "")):
            for elapsed in (0, ClosedLoopBudget.slurm_accounting_grace_sec):
                with patch("time.time", return_value=start + elapsed):
                    _reconcile_outstanding_slurm_intents(
                        ledger=ledger, project_id="slurm-r16-04", item_id_str=bl_r16_pre["item_id"],
                        inc_epoch_id="epoch_000_v0", trial_dir=trial_dir,
                    )

    confirm_absence(tmp_path / "trial_r16_04")
    gpu_after_pre_ab = float(([p for p in ledger.list_projects() if p["project_id"] == "slurm-r16-04"][0].get("autopilot") or {}).get("gpu_hours_reserved", 0.0))
    assert gpu_after_pre_ab == 2.0
    # Orphaned 0-charge `INTENT_RECORDED` replay + confirmed-absence reconciliation ALSO preserves J1's 2.0 GPU-hours!
    ledger.record_preregistered_experiment(
        exp_id="exp-orphan-zero",
        project_id="slurm-r16-04",
        backlog_item_id=bl_r16_pre["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest=man_r16_pre,
        execution_mode="slurm",
        status="INTENT_RECORDED",
    )
    rep_orphan_zero = ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r16-04",
        job_key="slurm-r16-04:exp-orphan-zero",
        exp_id="exp-orphan-zero",
        backlog_item_id=bl_r16_pre["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest=man_r16_pre,
        script_path=str(tmp_path / "j2_orp.sbatch"),
        epoch_id="ep_j2_orp",
        add_gpu_hours=2.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
    )
    assert rep_orphan_zero["idempotent_replay"] is True and rep_orphan_zero["gpu_hours_reserved"] == 2.0
    confirm_absence(tmp_path / "trial_r16_04_b")
    gpu_after_orp_ab = float(([p for p in ledger.list_projects() if p["project_id"] == "slurm-r16-04"][0].get("autopilot") or {}).get("gpu_hours_reserved", 0.0))
    assert gpu_after_orp_ab == 2.0

    # (R15-05, R16-01, R16-02) Local JSON `[]` validation on BOTH pass 1 & `--shuffle-verify` pass 2, promotion-boundary Slurm exclusion,
    # crash-consistent rollback when `keep_commit` raises OR integration `INSERT` aborts, runtime lease-expiry takeover fencing, and empty token rejection!
    p_r15_05 = tmp_path / "slurm_r15_05"
    (p_r15_05 / "paper").mkdir(parents=True)
    (p_r15_05 / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_r15_05, venue="JASA", project_id="slurm-r15-05")
    bl_r15_05 = ledger.enqueue_backlog_item(
        project_id="slurm-r15-05",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r15_05_list_json_and_cas_lock",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r15_05_loc",
        problem_statement="Validate non-dict JSON [] cleanup, crash rollback, and lease fencing.",
        max_attempts=10,
    )
    list_json_exp = json.dumps(
        {
            "preregistration": {
                "hypothesis": "H",
                "estimand": "E",
                "numerator_denominator_spec": "k/100",
                "fixed_seeds": [7],
                "null_or_contradiction_rule": "Null ok",
            },
            "execution_mode": "local_cpu",
            "gpus": 0,
            "hours": 0.5,
            "script_rel": "foundry_experiments/list_out.py",
            "output_json_rel": "foundry_experiments/list_out.json",
            "script_code": "import json, random\nfrom pathlib import Path\nrandom.seed(7)\nPath('foundry_experiments/list_out.json').write_text(json.dumps([1, 2, 3]))\n",
        }
    )
    shuffle_list_json_exp = json.dumps(
        {
            "preregistration": {
                "hypothesis": "H",
                "estimand": "E",
                "numerator_denominator_spec": "k/100",
                "fixed_seeds": [7],
                "null_or_contradiction_rule": "Null ok",
            },
            "execution_mode": "local_cpu",
            "gpus": 0,
            "hours": 0.5,
            "script_rel": "foundry_experiments/shuf_list_out.py",
            "output_json_rel": "foundry_experiments/shuf_list_out.json",
            "script_code": "import json, random, sys\nfrom pathlib import Path\nrandom.seed(7)\npayload = [1, 2, 3] if '--shuffle-verify' in sys.argv else {'cov': 0.95}\nPath('foundry_experiments/shuf_list_out.json').write_text(json.dumps(payload))\n",
        }
    )
    with patch("shutil.which", side_effect=_which_no_slurm_at_all):
        r_list_out = execute_single_closed_loop_step(
            ledger,
            "slurm-r15-05",
            agent_invoke_fn=ok_exp_judge,
            executor_invoke_fn=lambda r, _pr, _wt: GateResult("exec_" + r, "PASS", summary="ok", evidence={"output": list_json_exp}),
            available_roles_override=["astra", "carbon"],
        )
        r_shuf_list = execute_single_closed_loop_step(
            ledger,
            "slurm-r15-05",
            agent_invoke_fn=ok_exp_judge,
            executor_invoke_fn=lambda r, _pr, _wt: GateResult("exec_" + r, "PASS", summary="ok", evidence={"output": shuffle_list_json_exp}),
            available_roles_override=["astra", "carbon"],
        )
    assert r_list_out["promoted"] is False and r_list_out["backlog_status"] == "OPEN_RETRY"
    assert r_shuf_list["promoted"] is False and r_shuf_list["backlog_status"] == "OPEN_RETRY"

    # R16-01(a): `keep_commit` raises -> incumbent NOT advanced (`epoch_000_v0`), Git HEAD unchanged, experiment `LOCAL_ABORTED`, 0 follow-ups!
    git_r15_05 = AutoresearchGitRepo(p_r15_05)
    git_r15_05.ensure_initialized(p_r15_05 / ".foundry" / "candidates" / "epoch_000_v0" / "worktree")
    seed_git_head = git_r15_05.head_full_sha()
    ids_before_kc = {e["exp_id"] for e in [p for p in ledger.list_projects() if p["project_id"] == "slurm-r15-05"][0]["experiments"]}
    with patch("shutil.which", side_effect=_which_no_slurm_at_all), patch.object(AutoresearchGitRepo, "keep_commit", side_effect=RuntimeError("injected keep_commit failure")):
        with pytest.raises(RuntimeError):
            execute_single_closed_loop_step(
                ledger,
                "slurm-r15-05",
                agent_invoke_fn=ok_exp_judge,
                executor_invoke_fn=loc_exec_fn,
                available_roles_override=["astra", "carbon"],
            )
    chk_ledger_1 = FoundryLedger(ledger.db_path, ledger.events_dir)
    p15_after_kc = [p for p in chk_ledger_1.list_projects() if p["project_id"] == "slurm-r15-05"][0]
    new_kc_exps = [e for e in p15_after_kc["experiments"] if e["exp_id"] not in ids_before_kc]
    assert p15_after_kc["autopilot"]["incumbent_epoch_id"] == "epoch_000_v0"
    assert git_r15_05.head_full_sha() == seed_git_head
    assert len(new_kc_exps) == 1 and new_kc_exps[0]["status"] == "LOCAL_ABORTED"
    assert all(e["status"] != "RUNNING_LOCAL" for e in p15_after_kc["experiments"])
    assert not any(b["action_type"] == "INTEGRATE_EXPERIMENT_RESULTS" for b in p15_after_kc["backlog"])

    # R16-01(b): SQLite trigger aborts integration follow-up `INSERT` inside promotion transaction -> BOTH SQLite promotion AND tentative `keep_commit` roll back!
    ids_before_ins = {e["exp_id"] for e in p15_after_kc["experiments"]}
    with sqlite3.connect(str(ledger.db_path)) as _tr_c:
        _tr_c.executescript(
            """
            CREATE TRIGGER fail_integ_insert
            BEFORE INSERT ON research_backlog
            WHEN NEW.action_type = 'INTEGRATE_EXPERIMENT_RESULTS'
            BEGIN
                SELECT RAISE(ABORT, 'injected integration INSERT failure');
            END;
            """
        )
    with patch("shutil.which", side_effect=_which_no_slurm_at_all):
        with pytest.raises(sqlite3.DatabaseError):
            execute_single_closed_loop_step(
                ledger,
                "slurm-r15-05",
                agent_invoke_fn=ok_exp_judge,
                executor_invoke_fn=loc_exec_fn,
                available_roles_override=["astra", "carbon"],
            )
    with sqlite3.connect(str(ledger.db_path)) as _tr_c2:
        _tr_c2.execute("DROP TRIGGER fail_integ_insert;")
    chk_ledger_2 = FoundryLedger(ledger.db_path, ledger.events_dir)
    p15_after_ins = [p for p in chk_ledger_2.list_projects() if p["project_id"] == "slurm-r15-05"][0]
    new_ins_exps = [e for e in p15_after_ins["experiments"] if e["exp_id"] not in ids_before_ins]
    assert p15_after_ins["autopilot"]["incumbent_epoch_id"] == "epoch_000_v0"
    assert git_r15_05.head_full_sha() == seed_git_head
    assert len(new_ins_exps) == 1 and new_ins_exps[0]["status"] == "LOCAL_ABORTED"
    assert p15_after_ins["backlog"][0]["status"] == "OPEN_RETRY"
    assert not any(b["action_type"] == "INTEGRATE_EXPERIMENT_RESULTS" for b in p15_after_ins["backlog"])

    # R16-02(a) & R18-05: Empty `claim_token` OR empty `backlog_item_id` rejected across all local ownership transitions!
    assert ledger.begin_local_promotion_phase(exp_id="exp-loc-active", project_id="slurm-r14-04", claim_token="", backlog_item_id=bl_r14_04_b["item_id"]) is False
    assert ledger.abort_local_experiment_claim(exp_id="exp-loc-active", project_id="slurm-r14-04", claim_token="") is False
    assert (
        ledger.atomic_finalize_local_experiment(
            exp_id="exp-loc-active",
            project_id="slurm-r14-04",
            claim_token="",
            backlog_item_id=bl_r14_04_b["item_id"],
            new_exp_status="LOCAL_ABORTED",
        )["fenced_out"]
        is True
    )
    assert (
        ledger.atomic_promote_and_finalize_local_experiment(
            exp_id="exp-loc-active",
            project_id="slurm-r14-04",
            claim_token="",
            trial_epoch_id="ep_bad",
            expected_parent_epoch_id="epoch_000_v0",
            trial_content_sha256="abc",
            worktree_dir=str(tmp_path),
            backlog_item_id=bl_r14_04_b["item_id"],
            action_type="DESIGN_RUN_EXPERIMENT",
            author_model="m",
            reason="r",
            new_exp_status="COMPLETED_VERIFIED",
        )["fenced_out"]
        is True
    )

    # R16-02(b): Runtime lease expiry during `--shuffle-verify` + competing Slurm takeover WITHOUT ledger reinitialization ->
    # stale local worker calls `keep_commit` 0 times, does NOT advance incumbent, and returns `promoted is False`!
    p_r16_02 = tmp_path / "slurm_r16_02"
    (p_r16_02 / "paper").mkdir(parents=True)
    (p_r16_02 / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_r16_02, venue="JASA", project_id="slurm-r16-02")
    bl_r16_02 = ledger.enqueue_backlog_item(
        project_id="slurm-r16-02",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r16_02_stale_worker",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r16_02_takeover",
        problem_statement="Verify stale local worker is fenced before keep_commit and CAS promotion.",
    )
    from paper_arsenal.autopilot import engine as _eng_mod

    _orig_run_sb = _eng_mod.run_sandboxed_python_script
    takeover_box: dict[str, Any] = {"keep_commits": 0}

    def _run_sb_with_mid_shuffle_takeover(*a, **kw):
        res_sb = _orig_run_sb(*a, **kw)
        if kw.get("extra_args") == ["--shuffle-verify"]:
            with sqlite3.connect(str(ledger.db_path)) as _exp_c:
                _exp_c.execute(
                    "UPDATE preregistered_experiments SET local_lease_until = 1.0 WHERE project_id = 'slurm-r16-02' AND status = 'RUNNING_LOCAL'"
                )
            takeover_box["slurm_claim"] = ledger.reserve_and_record_slurm_intent(
                project_id="slurm-r16-02",
                job_key="slurm-r16-02:exp-takeover",
                exp_id="exp-takeover",
                backlog_item_id=bl_r16_02["item_id"],
                base_epoch_id="epoch_000_v0",
                manifest={"gpus": 1, "hours": 1.0},
                script_path=str(tmp_path / "takeover.sbatch"),
                epoch_id="ep_takeover",
                add_gpu_hours=1.0,
                max_agent_calls=100,
                max_gpu_hours=20.0,
                enforce_single_inflight_per_item=True,
            )
        return res_sb

    _orig_keep_c = AutoresearchGitRepo.keep_commit

    def _spy_keep_commit(self_git, *a, **kw):
        takeover_box["keep_commits"] += 1
        return _orig_keep_c(self_git, *a, **kw)

    with (
        patch("shutil.which", side_effect=_which_no_slurm_at_all),
        patch("paper_arsenal.autopilot.engine.run_sandboxed_python_script", side_effect=_run_sb_with_mid_shuffle_takeover),
        patch.object(AutoresearchGitRepo, "keep_commit", _spy_keep_commit),
    ):
        r_fenced_stale = execute_single_closed_loop_step(
            ledger,
            "slurm-r16-02",
            agent_invoke_fn=ok_exp_judge,
            executor_invoke_fn=loc_exec_fn,
            available_roles_override=["astra", "carbon"],
        )
    assert takeover_box["slurm_claim"]["allowed"] is True and takeover_box["slurm_claim"]["exclusive_claim"] is True
    assert takeover_box["keep_commits"] == 0
    assert r_fenced_stale["promoted"] is False
    p16_02_after = [p for p in ledger.list_projects() if p["project_id"] == "slurm-r16-02"][0]
    assert p16_02_after["autopilot"]["incumbent_epoch_id"] == "epoch_000_v0"

    # Healthy promotion boundary probe on `slurm-r15-05`: `RUNNING_LOCAL` + extended promotion lease blocks competing Slurm claim at exact promotion boundary!
    cas_competing_probe: dict[str, Any] = {}
    _orig_atomic_prom = ledger.atomic_promote_and_finalize_local_experiment

    def _prom_with_competing_slurm_probe(*a, **kw):
        cas_competing_probe["res"] = ledger.reserve_and_record_slurm_intent(
            project_id="slurm-r15-05",
            job_key="slurm-r15-05:exp-cas-race",
            exp_id="exp-cas-race",
            backlog_item_id=bl_r15_05["item_id"],
            base_epoch_id="epoch_000_v0",
            manifest={"gpus": 1, "hours": 1.0},
            script_path=str(tmp_path / "cas_race.sbatch"),
            epoch_id="ep_cas_race",
            add_gpu_hours=1.0,
            max_agent_calls=100,
            max_gpu_hours=20.0,
        )
        return _orig_atomic_prom(*a, **kw)

    with patch("shutil.which", side_effect=_which_no_slurm_at_all), patch.object(ledger, "atomic_promote_and_finalize_local_experiment", side_effect=_prom_with_competing_slurm_probe):
        r_loc_ok = execute_single_closed_loop_step(
            ledger,
            "slurm-r15-05",
            agent_invoke_fn=ok_exp_judge,
            executor_invoke_fn=loc_exec_fn,
            available_roles_override=["astra", "carbon"],
        )
    assert r_loc_ok["promoted"] is True and r_loc_ok["exp_status"] == "COMPLETED_VERIFIED"
    assert cas_competing_probe["res"]["allowed"] is False and cas_competing_probe["res"]["exclusive_claim"] is False

    # Abandoned `RUNNING_LOCAL` claim (expired lease) automatically recovers on ledger reinitialization AND on runtime Slurm/local claims!
    with sqlite3.connect(str(ledger.db_path)) as _ab_c:
        _ab_c.execute("UPDATE preregistered_experiments SET local_lease_until = 1.0 WHERE exp_id = 'exp-loc-active'")
    reinit_ledger = FoundryLedger(ledger.db_path, ledger.events_dir)
    exp_loc_after_reinit = [
        e for e in [p for p in reinit_ledger.list_projects() if p["project_id"] == "slurm-r14-04"][0]["experiments"] if e["exp_id"] == "exp-loc-active"
    ][0]
    assert exp_loc_after_reinit["status"] == "LOCAL_ABORTED"
    slurm_after_abandoned = reinit_ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r14-04",
        job_key="slurm-r14-04:exp-after-abandoned",
        exp_id="exp-after-abandoned",
        backlog_item_id=bl_r14_04_b["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 1, "hours": 1.0},
        script_path=str(tmp_path / "after_ab.sbatch"),
        epoch_id="ep_after_ab",
        add_gpu_hours=1.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
        enforce_single_inflight_per_item=True,
    )
    assert slurm_after_abandoned["allowed"] is True and slurm_after_abandoned["exclusive_claim"] is True

    # (R16-06) Non-signalling cross-platform `_pid_is_alive` never calls `os.kill` on Windows and handles out-of-range DWORD/POSIX PIDs!
    import os

    assert _pid_is_alive(os.getpid()) is True
    assert _pid_is_alive(0) is False and _pid_is_alive(-9) is False
    assert _pid_is_alive(0x1_0000_0000 + os.getpid()) is False
    if os.name == "nt":
        with patch("os.kill", side_effect=AssertionError("os.kill must never be called on Windows!")):
            assert _pid_is_alive(os.getppid()) is True
            assert _pid_is_alive(99_999_999) is False
    with patch("paper_arsenal.ledger.store.os.name", "posix"), patch("paper_arsenal.ledger.store.os.kill", side_effect=OverflowError("32-bit pid_t overflow")):
        assert _pid_is_alive(0x7FFF_FFFE) is False

    # === R17-01..R17-05 DETERMINISTIC REGRESSIONS ===
    from paper_arsenal.autopilot.worktree import ensure_incumbent_seeded

    # (R17-01) Git rc=128 failure aborts promotion, concurrent winner Git HEAD is preserved on loser rollback, & interrupted pending journal heals on restart!
    p_r17_01 = tmp_path / "slurm_r17_01"
    (p_r17_01 / "paper").mkdir(parents=True)
    (p_r17_01 / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_r17_01, venue="JASA", project_id="slurm-r17-01")
    bl_r17_01 = ledger.enqueue_backlog_item(
        project_id="slurm-r17-01",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r17_01_git_consistency",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r17_01_git",
        problem_statement="Verify Git rc=128 error detection, concurrent winner preservation, and crash recovery.",
    )
    git_r17 = AutoresearchGitRepo(p_r17_01)
    v0_wt_r17 = p_r17_01 / ".foundry" / "candidates" / "epoch_000_v0" / "worktree"
    git_r17.ensure_initialized(v0_wt_r17)
    base_sha_r17 = git_r17.head_full_sha()

    def _fail_git_subproc_commit_128(cmd, *a, **kw):
        if isinstance(cmd, (list, tuple)) and "commit" in cmd:
            return _sp.CompletedProcess(args=cmd, returncode=128, stdout="", stderr="fatal: simulated git commit error 128")
        return _real_sp_run(cmd, *a, **kw)

    with patch("shutil.which", side_effect=_which_no_slurm_at_all), patch("paper_arsenal.autopilot.worktree.subprocess.run", side_effect=_fail_git_subproc_commit_128):
        with pytest.raises(RuntimeError, match="rc=128"):
            execute_single_closed_loop_step(
                ledger,
                "slurm-r17-01",
                agent_invoke_fn=ok_exp_judge,
                executor_invoke_fn=loc_exec_fn,
                available_roles_override=["astra", "carbon"],
            )
    p17_after_128 = [p for p in ledger.list_projects() if p["project_id"] == "slurm-r17-01"][0]
    assert p17_after_128["autopilot"]["incumbent_epoch_id"] == "epoch_000_v0"
    assert git_r17.head_full_sha() == base_sha_r17

    # Concurrent winner preservation: Worker A commits tentative A, Worker B commits B and wins SQLite CAS, Worker A rolls back -> Git HEAD stays B!
    wt_a = tmp_path / "r17_wt_a"
    wt_b = tmp_path / "r17_wt_b"
    shutil.copytree(v0_wt_r17, wt_a)
    shutil.copytree(v0_wt_r17, wt_b)
    (wt_a / "paper" / "a.txt").write_text("candidate A\n", encoding="utf-8")
    (wt_b / "paper" / "b.txt").write_text("winner B\n", encoding="utf-8")
    git_r17.keep_commit(wt_a, "ep_tentative_A", "Tentative A")
    sha_a = git_r17.head_full_sha()
    git_r17.keep_commit(wt_b, "ep_winner_B", "Winner B")
    sha_b = git_r17.head_full_sha()
    assert sha_b != sha_a and sha_b != base_sha_r17
    cas_win_b = ledger.cas_promote_or_rollback_trial(
        project_id="slurm-r17-01",
        trial_epoch_id="ep_winner_B",
        expected_parent_epoch_id="epoch_000_v0",
        trial_content_sha256="sha_winner_b_r17",
        worktree_dir=str(wt_b),
        backlog_item_id=bl_r17_01["item_id"],
        action_type="REVISE_PROSE_CLAIM",
        author_model="astra",
        promote=True,
        verdict="PROMOTE",
        reason="Winner B promoted",
    )
    assert cas_win_b["promoted"] is True
    # Loser A rolls back conditioned on `expected_head_sha=sha_a` -> MUST preserve Winner B's HEAD `sha_b` and drop only `ep_tentative_A` tag!
    git_r17.rollback_tentative_commit(target_sha=base_sha_r17, expected_head_sha=sha_a, fallback_worktree=v0_wt_r17, drop_epoch_tag="ep_tentative_A")
    assert git_r17.head_full_sha() == sha_b
    assert git_r17._rev_parse("refs/tags/ep_tentative_A^{commit}") == ""
    assert git_r17._rev_parse("refs/tags/ep_winner_B^{commit}") == sha_b

    # Simulate hard crash between tentative Git commit `ep_crash_C` and SQLite commit -> `ensure_incumbent_seeded` reconciles Git back to `ep_winner_B`!
    wt_c = tmp_path / "r17_wt_c"
    shutil.copytree(wt_b, wt_c)
    (wt_c / "paper" / "c.txt").write_text("unpromoted crash C\n", encoding="utf-8")
    git_r17.write_pending_promotion(trial_epoch_id="ep_crash_C", prev_git_full_sha=sha_b, expected_parent_epoch_id="ep_winner_B")
    git_r17.keep_commit(wt_c, "ep_crash_C", "Unpromoted crash C")
    assert git_r17.head_full_sha() != sha_b
    ensure_incumbent_seeded(ledger, "slurm-r17-01", p_r17_01)
    assert git_r17.head_full_sha() == sha_b
    assert git_r17._rev_parse("refs/tags/ep_crash_C^{commit}") == ""
    assert not git_r17.pending_journal_path.exists()

    # (R17-02) Post-lock timestamp sampling: clock is `100.0` BEFORE `BEGIN IMMEDIATE`, lease is `101.0`, and `BEGIN IMMEDIATE` advances clock to `102.0`!
    # A pre-lock sampler would read `100.0 <= 101.0` and wrongly allow promotion/charging; post-lock sampling reads `102.0 > 101.0` and fences!
    bl_r17_02 = ledger.enqueue_backlog_item(
        project_id="slurm-r17-01",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r17_02_post_lock_clock",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=98.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r17_02_clk",
        problem_statement="Verify lease expiry after lock acquisition fences promotion and failure finalization.",
    )
    _orig_ledger_connect = ledger._connect
    lock_clock = {"t": 100.0}

    class _LockAdvancingConnProxy:
        def __init__(self, inner_conn: sqlite3.Connection) -> None:
            self._inner = inner_conn

        def execute(self, sql: str, *args: Any):
            if sql.strip().upper().startswith("BEGIN"):
                lock_clock["t"] = 102.0
            return self._inner.execute(sql, *args)

        def __getattr__(self, name: str) -> Any:
            return getattr(self._inner, name)

    cl_r17_02 = ledger.claim_local_experiment_execution(
        exp_id="exp-r17-clk",
        project_id="slurm-r17-01",
        backlog_item_id=bl_r17_02["item_id"],
        base_epoch_id="ep_winner_B",
        manifest={"output_json_rel": "clk.json", "script_rel": "clk.py"},
        local_lease_sec=300.0,
    )
    assert cl_r17_02["allowed"] is True
    tok_clk = cl_r17_02["claim_token"]
    with sqlite3.connect(str(ledger.db_path)) as _c_clk:
        _c_clk.execute("UPDATE preregistered_experiments SET local_lease_until = 101.0 WHERE exp_id = 'exp-r17-clk'")
    lock_clock["t"] = 100.0
    with (
        patch.object(ledger, "_connect", side_effect=lambda: _LockAdvancingConnProxy(_orig_ledger_connect())),
        patch("paper_arsenal.ledger.store.time.time", side_effect=lambda: lock_clock["t"]),
    ):
        assert (
            ledger.begin_local_promotion_phase(
                exp_id="exp-r17-clk",
                project_id="slurm-r17-01",
                claim_token=tok_clk,
                backlog_item_id=bl_r17_02["item_id"],
            )
            is False
        )
    cl_r17_02b = ledger.claim_local_experiment_execution(
        exp_id="exp-r17-clk",
        project_id="slurm-r17-01",
        backlog_item_id=bl_r17_02["item_id"],
        base_epoch_id="ep_winner_B",
        manifest={"output_json_rel": "clk.json", "script_rel": "clk.py"},
        local_lease_sec=300.0,
    )
    tok_clk_b = cl_r17_02b["claim_token"]
    with sqlite3.connect(str(ledger.db_path)) as _c_clk2:
        _c_clk2.execute("UPDATE preregistered_experiments SET local_lease_until = 101.0 WHERE exp_id = 'exp-r17-clk'")
    lock_clock["t"] = 100.0
    with (
        patch.object(ledger, "_connect", side_effect=lambda: _LockAdvancingConnProxy(_orig_ledger_connect())),
        patch("paper_arsenal.ledger.store.time.time", side_effect=lambda: lock_clock["t"]),
    ):
        prom_exp_clk = ledger.atomic_promote_and_finalize_local_experiment(
            exp_id="exp-r17-clk",
            project_id="slurm-r17-01",
            claim_token=tok_clk_b,
            trial_epoch_id="ep_stale_clk",
            expected_parent_epoch_id="ep_winner_B",
            trial_content_sha256="sha_stale_clk",
            worktree_dir=str(wt_b),
            backlog_item_id=bl_r17_02["item_id"],
            action_type="DESIGN_RUN_EXPERIMENT",
            author_model="m",
            reason="r",
            new_exp_status="COMPLETED_VERIFIED",
        )
    assert prom_exp_clk["promoted"] is False and prom_exp_clk["fenced_out"] is True
    cl_r17_02c = ledger.claim_local_experiment_execution(
        exp_id="exp-r17-clk",
        project_id="slurm-r17-01",
        backlog_item_id=bl_r17_02["item_id"],
        base_epoch_id="ep_winner_B",
        manifest={"output_json_rel": "clk.json", "script_rel": "clk.py"},
        local_lease_sec=300.0,
    )
    tok_clk_c = cl_r17_02c["claim_token"]
    with sqlite3.connect(str(ledger.db_path)) as _c_clk3:
        _c_clk3.execute("UPDATE preregistered_experiments SET local_lease_until = 101.0 WHERE exp_id = 'exp-r17-clk'")
    lock_clock["t"] = 100.0
    with (
        patch.object(ledger, "_connect", side_effect=lambda: _LockAdvancingConnProxy(_orig_ledger_connect())),
        patch("paper_arsenal.ledger.store.time.time", side_effect=lambda: lock_clock["t"]),
    ):
        fin_exp_clk = ledger.atomic_finalize_local_experiment(
            exp_id="exp-r17-clk",
            project_id="slurm-r17-01",
            claim_token=tok_clk_c,
            backlog_item_id=bl_r17_02["item_id"],
            new_exp_status="LOCAL_FAILED",
            resolved=False,
            count_attempt=True,
            hold_critique="stale failure after lease expiry",
        )
    assert fin_exp_clk["finalized"] is False and fin_exp_clk["fenced_out"] is True
    bl_02_after = {b["item_id"]: b for b in [p for p in ledger.list_projects() if p["project_id"] == "slurm-r17-01"][0]["backlog"]}[bl_r17_02["item_id"]]
    assert bl_02_after["attempt_count"] == 0 and bl_02_after["status"] == "OPEN"

    # (R17-03) Contradictory caller epoch (`wrong` vs persisted `real`) rejected on initial resolution WITHOUT burning `harvested_by_backlog`; subsequent `real` retry succeeds!
    bl_r17_03 = ledger.enqueue_backlog_item(
        project_id="slurm-r17-01",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r17_03_initial_epoch_guard",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=97.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r17_03_ep",
        problem_statement="Verify initial harvest rejects contradictory caller epoch without burning retry.",
    )
    ledger.upsert_slurm_job("slurm-r17-01:exp-r17-ep", "slurm-r17-01", str(tmp_path / "r17ep.sbatch"), "COMPLETED", slurm_job_id="1703", epoch_id="real", backlog_item_id=bl_r17_03["item_id"])
    ledger.record_preregistered_experiment(
        exp_id="exp-r17-ep",
        project_id="slurm-r17-01",
        backlog_item_id=bl_r17_03["item_id"],
        base_epoch_id="ep_winner_B",
        manifest={"output_json_rel": "ep17.json", "script_rel": "ep17.py"},
        execution_mode="slurm",
        slurm_job_key="slurm-r17-01:exp-r17-ep",
        status="RUNNING",
    )
    fup_r17_03 = {
        "fingerprint": "INTEGRATE_EXPERIMENT_RESULTS::paper/main.tex::exp-r17-ep",
        "tier": 1,
        "action_type": "INTEGRATE_EXPERIMENT_RESULTS",
        "ev_score": 95.0,
        "target_rel_path": "paper/main.tex",
        "anchor_locator": "exp-r17-ep",
        "problem_statement": "Integrate verified exp-r17-ep.",
    }
    bad_harv_17 = ledger.atomic_harvest_slurm_experiment(
        exp_id="exp-r17-ep",
        project_id="slurm-r17-01",
        new_exp_status="COMPLETED_VERIFIED",
        result={"cov": 0.95},
        resolved=True,
        epoch_id="wrong",
        followup_item=fup_r17_03,
    )
    assert bad_harv_17["claimed"] is False and bad_harv_17.get("epoch_conflict") is True and bad_harv_17["backlog_applied"] is False
    ok_harv_17 = ledger.atomic_harvest_slurm_experiment(
        exp_id="exp-r17-ep",
        project_id="slurm-r17-01",
        new_exp_status="COMPLETED_VERIFIED",
        result={"cov": 0.95},
        resolved=True,
        epoch_id="real",
        followup_item=fup_r17_03,
    )
    assert ok_harv_17["claimed"] is True and ok_harv_17["backlog_applied"] is True
    p17_03_snap = [p for p in ledger.list_projects() if p["project_id"] == "slurm-r17-01"][0]
    bl_17_03_row = {b["item_id"]: b for b in p17_03_snap["backlog"]}[bl_r17_03["item_id"]]
    assert bl_17_03_row["status"] == "RESOLVED" and bl_17_03_row["resolution_epoch_id"] == "real"
    assert any(b["anchor_locator"] == "exp-r17-ep" for b in p17_03_snap["backlog"])

    # (R17-04) GPU conservation in BOTH directions: (a) charged orphan replay + abort refunds 2.0h (`4.0 -> 2.0`), & (b) zero-charge orphan replay alongside live legacy job keeps `2.0h`!
    p_r17_04 = tmp_path / "slurm_r17_04"
    (p_r17_04 / "paper").mkdir(parents=True)
    (p_r17_04 / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_r17_04, venue="JASA", project_id="slurm-r17-04")
    bl_17_leg = ledger.enqueue_backlog_item(
        project_id="slurm-r17-04",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r17_04_live_legacy",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r17_04_leg",
        problem_statement="Live legacy Slurm job without provenance flag.",
    )
    bl_17_orp = ledger.enqueue_backlog_item(
        project_id="slurm-r17-04",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r17_04_orp",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=98.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r17_04_orp",
        problem_statement="Orphaned Slurm experiments (charged and zero-charge).",
    )
    # Live legacy job (ambiguous empty manifest, `reserved_gpu_hours=0.0, gpu_provenance_recorded=0`, `cur_gpu=2.0`):
    ledger.reserve_project_budget("slurm-r17-04", add_gpu_hours=2.0, max_agent_calls=100, max_gpu_hours=20.0)
    ledger.upsert_slurm_job("slurm-r17-04:exp-leg-live", "slurm-r17-04", str(tmp_path / "leg17.sbatch"), "RUNNING", slurm_job_id="17041", backlog_item_id=bl_17_leg["item_id"])
    # (a) Charged orphan (`gpu_hours_charged=2.0`, `slurm_jobs` row deleted -> `cur_gpu=4.0`) replayed then aborted -> remaining == `2.0h`!
    man_chg_orp = {"gpus": 1, "hours": 2.0, "slurm_job_name": "j-chg-orp"}
    r_chg = ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r17-04",
        job_key="slurm-r17-04:exp-chg-orp",
        exp_id="exp-chg-orp",
        backlog_item_id=bl_17_orp["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest=man_chg_orp,
        script_path=str(tmp_path / "chg_orp.sbatch"),
        epoch_id="ep_chg",
        add_gpu_hours=2.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
    )
    assert r_chg["gpu_hours_reserved"] == 4.0
    with sqlite3.connect(str(ledger.db_path)) as _c_del_j:
        _c_del_j.execute("DELETE FROM slurm_jobs WHERE job_key = 'slurm-r17-04:exp-chg-orp'")
    rep_chg = ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r17-04",
        job_key="slurm-r17-04:exp-chg-orp",
        exp_id="exp-chg-orp",
        backlog_item_id=bl_17_orp["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest=man_chg_orp,
        script_path=str(tmp_path / "chg_orp.sbatch"),
        epoch_id="ep_chg",
        add_gpu_hours=2.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
    )
    assert rep_chg["idempotent_replay"] is True and rep_chg["gpu_hours_reserved"] == 4.0
    ab_chg = ledger.transition_slurm_intent_and_release_gpu(
        "slurm-r17-04",
        job_key="slurm-r17-04:exp-chg-orp",
        exp_id="exp-chg-orp",
        new_job_state="SUBMISSION_ABORTED",
        new_exp_status="SUBMISSION_ABORTED",
    )
    assert ab_chg["released"] is True and ab_chg["gpu_hours_reserved"] == 2.0
    # (b) Zero-charge orphan replay (BOTH unknown `-1.0` AND explicit `0.0`, plus partial legacy live manifests `{"gpus": 1}` & `{"hours": 2}`) -> remaining == `2.0h`!
    man_zero_orp = {"gpus": 1, "hours": 2.0, "slurm_job_name": "j-zero-orp"}
    for idx_pm, partial_man in enumerate(({}, {"gpus": 1}, {"hours": 2}), start=1):
        with sqlite3.connect(str(ledger.db_path)) as _c_pm:
            _c_pm.execute(
                "UPDATE slurm_jobs SET manifest_json = ? WHERE job_key = 'slurm-r17-04:exp-leg-live'",
                (json.dumps(partial_man),),
            )
        eid_unk = f"exp-zero-unk-{idx_pm}"
        jk_unk = f"slurm-r17-04:{eid_unk}"
        ledger.record_preregistered_experiment(
            exp_id=eid_unk,
            project_id="slurm-r17-04",
            backlog_item_id=bl_17_orp["item_id"],
            base_epoch_id="epoch_000_v0",
            manifest=man_zero_orp,
            execution_mode="slurm",
            status="INTENT_RECORDED",
        )
        ledger.reserve_and_record_slurm_intent(
            project_id="slurm-r17-04",
            job_key=jk_unk,
            exp_id=eid_unk,
            backlog_item_id=bl_17_orp["item_id"],
            base_epoch_id="epoch_000_v0",
            manifest=man_zero_orp,
            script_path=str(tmp_path / f"z_unk_{idx_pm}.sbatch"),
            epoch_id=f"ep_z{idx_pm}",
            add_gpu_hours=2.0,
            max_agent_calls=100,
            max_gpu_hours=20.0,
        )
        ab_zero_unk = ledger.transition_slurm_intent_and_release_gpu(
            "slurm-r17-04",
            job_key=jk_unk,
            exp_id=eid_unk,
            new_job_state="SUBMISSION_ABORTED",
            new_exp_status="SUBMISSION_ABORTED",
            release_gpu_hours=2.0,
        )
        assert ab_zero_unk["gpu_hours_reserved"] == 2.0
    # Explicit `gpu_hours_charged = 0.0` orphan replay + abort ALSO refunds `0.0h` (even when live legacy job has full manifest)!
    ledger.record_preregistered_experiment(
        exp_id="exp-explicit-zero",
        project_id="slurm-r17-04",
        backlog_item_id=bl_17_orp["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest=man_zero_orp,
        execution_mode="slurm",
        status="INTENT_RECORDED",
    )
    with sqlite3.connect(str(ledger.db_path)) as _c_ez:
        _c_ez.execute("UPDATE preregistered_experiments SET gpu_hours_charged = 0.0 WHERE exp_id = 'exp-explicit-zero'")
        _c_ez.execute("UPDATE slurm_jobs SET state = 'COMPLETED', gpu_released = 1 WHERE job_key = 'slurm-r17-04:exp-leg-live'")
    ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r17-04",
        job_key="slurm-r17-04:exp-explicit-zero",
        exp_id="exp-explicit-zero",
        backlog_item_id=bl_17_orp["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest=man_zero_orp,
        script_path=str(tmp_path / "z_exp0.sbatch"),
        epoch_id="ep_z0",
        add_gpu_hours=2.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
    )
    ab_exp_zero = ledger.transition_slurm_intent_and_release_gpu(
        "slurm-r17-04",
        job_key="slurm-r17-04:exp-explicit-zero",
        exp_id="exp-explicit-zero",
        new_job_state="SUBMISSION_ABORTED",
        new_exp_status="SUBMISSION_ABORTED",
        release_gpu_hours=2.0,
    )
    assert ab_exp_zero["released"] is False and ab_exp_zero["gpu_hours_reserved"] == 2.0

    # (R17-05) Empty persisted ownership repair prevents simultaneous local claims, blocks cross-item local promotion, and rejects split Slurm experiment/job ownership!
    bl_17_5a = ledger.enqueue_backlog_item(
        project_id="slurm-r17-04",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r17_05_empty_owner_a",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=96.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r17_05_a",
        problem_statement="Backlog item A for empty ownership test.",
    )
    bl_17_5b = ledger.enqueue_backlog_item(
        project_id="slurm-r17-04",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r17_05_empty_owner_b",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=95.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r17_05_b",
        problem_statement="Backlog item B for cross-item promotion test.",
    )
    man_17_loc = {"output_json_rel": "l17.json", "script_rel": "l17.py"}
    ledger.record_preregistered_experiment(
        exp_id="exp-empty-owner-loc",
        project_id="slurm-r17-04",
        backlog_item_id="",
        base_epoch_id="epoch_000_v0",
        manifest=man_17_loc,
        execution_mode="local_cpu",
        status="PREREGISTERED",
    )
    c1_empty_owner = ledger.claim_local_experiment_execution(
        exp_id="exp-empty-owner-loc",
        project_id="slurm-r17-04",
        backlog_item_id=bl_17_5a["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest=man_17_loc,
    )
    assert c1_empty_owner["allowed"] is True and c1_empty_owner["exclusive_claim"] is True
    # Second simultaneous local claim on the same backlog item MUST be blocked (repaired ownership cannot escape mutex)!
    c2_same_bl = ledger.claim_local_experiment_execution(
        exp_id="exp-second-loc-17",
        project_id="slurm-r17-04",
        backlog_item_id=bl_17_5a["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest=man_17_loc,
    )
    assert c2_same_bl["allowed"] is False and c2_same_bl["exclusive_claim"] is False
    # Attempting to promote `exp-empty-owner-loc` against `bl_17_5b` (wrong backlog item!) MUST be rejected with `ownership_conflict=True`!
    wrong_prom_17 = ledger.atomic_promote_and_finalize_local_experiment(
        exp_id="exp-empty-owner-loc",
        project_id="slurm-r17-04",
        claim_token=c1_empty_owner["claim_token"],
        trial_epoch_id="ep_wrong_bl",
        expected_parent_epoch_id="epoch_000_v0",
        trial_content_sha256="sha_wrong_bl",
        worktree_dir=str(tmp_path),
        backlog_item_id=bl_17_5b["item_id"],
        action_type="DESIGN_RUN_EXPERIMENT",
        author_model="m",
        reason="r",
        new_exp_status="COMPLETED_VERIFIED",
    )
    assert wrong_prom_17["promoted"] is False and wrong_prom_17.get("ownership_conflict") is True
    # Split persisted Slurm ownership (`exp` -> A, `job` -> B) is rejected by `reserve_and_record_slurm_intent`!
    man_17_split = {"gpus": 1, "hours": 1.0}
    ledger.record_preregistered_experiment(
        exp_id="exp-split-17",
        project_id="slurm-r17-04",
        backlog_item_id=bl_17_5a["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest=man_17_split,
        execution_mode="slurm",
        slurm_job_key="slurm-r17-04:exp-split-17",
        status="INTENT_RECORDED",
    )
    ledger.upsert_slurm_job(
        "slurm-r17-04:exp-split-17",
        "slurm-r17-04",
        str(tmp_path / "split17.sbatch"),
        "INTENT_RECORDED",
        backlog_item_id=bl_17_5b["item_id"],
    )
    split_res_17 = ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r17-04",
        job_key="slurm-r17-04:exp-split-17",
        exp_id="exp-split-17",
        backlog_item_id=bl_17_5a["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest=man_17_split,
        script_path=str(tmp_path / "split17.sbatch"),
        epoch_id="ep_split",
        add_gpu_hours=1.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
    )
    assert split_res_17["allowed"] is False and split_res_17.get("ownership_conflict") is True

    # === R18-01..R18-05 DETERMINISTIC REGRESSIONS ===
    # (R18-01 & R18-02) Lock-serialized `ensure_incumbent_seeded` prevents stale reset; empty-expected-SHA rollback with stale journal for A
    # preserves Winner B's Git HEAD; and `event_chain` trigger abort rolls back `cas_promote_or_rollback_trial` atomically!
    git_r17.write_pending_promotion(trial_epoch_id="ep_stale_journal_A", prev_git_full_sha=base_sha_r17, expected_parent_epoch_id="epoch_000_v0")
    assert git_r17.head_full_sha() == sha_b
    git_r17.rollback_tentative_commit(target_sha=base_sha_r17, expected_head_sha="", fallback_worktree=v0_wt_r17, drop_epoch_tag="ep_stale_journal_A")
    assert git_r17.head_full_sha() == sha_b

    with sqlite3.connect(str(ledger.db_path)) as _c_ev_tr:
        _c_ev_tr.executescript(
            """
            CREATE TRIGGER fail_event_chain_ins
            BEFORE INSERT ON event_chain
            WHEN NEW.project_id = 'slurm-r17-01' AND NEW.event_type = 'candidate_promoted'
            BEGIN
                SELECT RAISE(ABORT, 'injected event_chain failure');
            END;
            """
        )
    with pytest.raises(sqlite3.DatabaseError):
        ledger.cas_promote_or_rollback_trial(
            project_id="slurm-r17-01",
            trial_epoch_id="ep_event_fail",
            expected_parent_epoch_id="ep_winner_B",
            trial_content_sha256="sha_ev_fail",
            worktree_dir=str(wt_b),
            backlog_item_id=bl_r17_01["item_id"],
            action_type="REVISE_PROSE_CLAIM",
            author_model="astra",
            promote=True,
            verdict="PROMOTE",
            reason="Should roll back completely on event_chain failure",
            resolve_backlog_on_promote=True,
        )
    with sqlite3.connect(str(ledger.db_path)) as _c_ev_tr2:
        _c_ev_tr2.execute("DROP TRIGGER fail_event_chain_ins;")
    p17_after_ev_fail = [p for p in ledger.list_projects() if p["project_id"] == "slurm-r17-01"][0]
    assert p17_after_ev_fail["autopilot"]["incumbent_epoch_id"] == "ep_winner_B"
    assert p17_after_ev_fail["autopilot"]["promotions_count"] == 1

    # (R18-03) Failure harvest (`resolved=False`) with contradictory caller epoch is rejected BEFORE consuming `harvested_by_backlog` or charging attempts,
    # and initial resolution with empty persisted scheduler epoch overwrites any unrelated stale `resolution_epoch_id`!
    bl_r18_03_f = ledger.enqueue_backlog_item(
        project_id="slurm-r17-01",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r18_03_fail_epoch_guard",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=96.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r18_03_f",
        problem_statement="Verify failure harvest rejects contradictory caller epoch.",
    )
    ledger.upsert_slurm_job("slurm-r17-01:exp-r18-f", "slurm-r17-01", str(tmp_path / "r18f.sbatch"), "FAILED", slurm_job_id="18031", epoch_id="real", backlog_item_id=bl_r18_03_f["item_id"])
    ledger.record_preregistered_experiment(
        exp_id="exp-r18-f",
        project_id="slurm-r17-01",
        backlog_item_id=bl_r18_03_f["item_id"],
        base_epoch_id="ep_winner_B",
        manifest={"output_json_rel": "f18.json", "script_rel": "f18.py"},
        execution_mode="slurm",
        slurm_job_key="slurm-r17-01:exp-r18-f",
        status="RUNNING",
    )
    bad_fail_18 = ledger.atomic_harvest_slurm_experiment(
        exp_id="exp-r18-f",
        project_id="slurm-r17-01",
        new_exp_status="FAILED",
        resolved=False,
        epoch_id="wrong",
        count_attempt=True,
        hold_critique="bad caller epoch",
    )
    assert bad_fail_18["claimed"] is False and bad_fail_18.get("epoch_conflict") is True
    ok_fail_18 = ledger.atomic_harvest_slurm_experiment(
        exp_id="exp-r18-f",
        project_id="slurm-r17-01",
        new_exp_status="FAILED",
        resolved=False,
        epoch_id="real",
        count_attempt=True,
        hold_critique="valid retry",
    )
    assert ok_fail_18["claimed"] is True and ok_fail_18["backlog_applied"] is True

    bl_r18_03_e = ledger.enqueue_backlog_item(
        project_id="slurm-r17-01",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r18_03_empty_persisted_ep",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=95.5,
        target_rel_path="paper/main.tex",
        anchor_locator="r18_03_e",
        problem_statement="Verify empty persisted epoch clears stale resolution_epoch_id.",
    )
    with sqlite3.connect(str(ledger.db_path)) as _c_st_ep:
        _c_st_ep.execute("UPDATE research_backlog SET resolution_epoch_id = 'stale_unrelated_ep' WHERE item_id = ?", (bl_r18_03_e["item_id"],))
    ledger.upsert_slurm_job("slurm-r17-01:exp-r18-e", "slurm-r17-01", str(tmp_path / "r18e.sbatch"), "COMPLETED", slurm_job_id="18032", epoch_id="", backlog_item_id=bl_r18_03_e["item_id"])
    ledger.record_preregistered_experiment(
        exp_id="exp-r18-e",
        project_id="slurm-r17-01",
        backlog_item_id=bl_r18_03_e["item_id"],
        base_epoch_id="ep_winner_B",
        manifest={"output_json_rel": "e18.json", "script_rel": "e18.py"},
        execution_mode="slurm",
        slurm_job_key="slurm-r17-01:exp-r18-e",
        status="RUNNING",
    )
    ok_empty_ep_18 = ledger.atomic_harvest_slurm_experiment(
        exp_id="exp-r18-e",
        project_id="slurm-r17-01",
        new_exp_status="COMPLETED_VERIFIED",
        result={"cov": 0.95},
        resolved=True,
        epoch_id="",
    )
    assert ok_empty_ep_18["claimed"] is True and ok_empty_ep_18["backlog_applied"] is True
    bl_18_e_row = {b["item_id"]: b for b in [p for p in ledger.list_projects() if p["project_id"] == "slurm-r17-01"][0]["backlog"]}[bl_r18_03_e["item_id"]]
    assert bl_18_e_row["resolution_epoch_id"] == ""

    # (R18-05) Empty caller `backlog_item_id=""` rejected even with live valid `claim_token`; nonexistent `backlog_item_id` rejected with 0 GPU charge;
    # and alternate `job_key` rejected when experiment already binds another `slurm_job_key`!
    assert (
        ledger.begin_local_promotion_phase(
            exp_id="exp-empty-owner-loc",
            project_id="slurm-r17-04",
            claim_token=c1_empty_owner["claim_token"],
            backlog_item_id="",
        )
        is False
    )
    fin_empty_bid_18 = ledger.atomic_finalize_local_experiment(
        exp_id="exp-empty-owner-loc",
        project_id="slurm-r17-04",
        claim_token=c1_empty_owner["claim_token"],
        backlog_item_id="",
        new_exp_status="LOCAL_FAILED",
        resolved=False,
        count_attempt=True,
    )
    assert fin_empty_bid_18["finalized"] is False and fin_empty_bid_18.get("ownership_conflict") is True
    bl_5a_after_18 = {b["item_id"]: b for b in [p for p in ledger.list_projects() if p["project_id"] == "slurm-r17-04"][0]["backlog"]}[bl_17_5a["item_id"]]
    assert bl_5a_after_18["attempt_count"] == 0 and bl_5a_after_18["status"] == "OPEN"

    nonexist_res_18 = ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r17-04",
        job_key="slurm-r17-04:exp-nonexist-bl",
        exp_id="exp-nonexist-bl",
        backlog_item_id="bl-does-not-exist",
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 1, "hours": 2.0},
        script_path=str(tmp_path / "nonexist.sbatch"),
        epoch_id="ep_ne",
        add_gpu_hours=2.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
    )
    assert nonexist_res_18["allowed"] is False and nonexist_res_18.get("ownership_conflict") is True and nonexist_res_18["gpu_hours_reserved"] == 2.0

    ledger.upsert_slurm_job(
        "slurm-r17-04:alt-job-18",
        "slurm-r17-04",
        str(tmp_path / "alt18.sbatch"),
        "INTENT_RECORDED",
        backlog_item_id=bl_17_5a["item_id"],
    )
    alt_jkey_res_18 = ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r17-04",
        job_key="slurm-r17-04:alt-job-18",
        exp_id="exp-split-17",
        backlog_item_id=bl_17_5a["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest=man_17_split,
        script_path=str(tmp_path / "alt18.sbatch"),
        epoch_id="ep_alt",
        add_gpu_hours=1.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
    )
    assert alt_jkey_res_18["allowed"] is False and alt_jkey_res_18.get("ownership_conflict") is True

    from paper_arsenal.autopilot.worktree import _get_process_promotion_lock

    # (R19-01) Engine `_reconcile_outstanding_slurm_intents` rejects invalid/boolean/negative/null/string legacy manifests with 0 TypeError & 0 GPU refund!
    p_r19_01 = tmp_path / "slurm_r19_01"
    (p_r19_01 / "paper").mkdir(parents=True)
    (p_r19_01 / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    onboard_project_to_foundry(ledger, p_r19_01, venue="JASA", project_id="slurm-r19-01")
    bl_r19_01 = ledger.enqueue_backlog_item(
        project_id="slurm-r19-01",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r19_01_invalid_manifests",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=99.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r19_01_man",
        problem_statement="Verify engine reconciliation does not refund invalid legacy manifests.",
    )
    ledger.reserve_project_budget("slurm-r19-01", add_gpu_hours=2.0, max_agent_calls=100, max_gpu_hours=20.0)
    for idx_inv, inv_man in enumerate(
        (
            {"gpus": True, "hours": 2},
            {"gpus": -1, "hours": -2},
            {"gpus": None, "hours": 2},
            {"gpus": "1", "hours": "2"},
        ),
        start=1,
    ):
        eid_inv = f"exp-r19-inv-{idx_inv}"
        ledger.record_preregistered_experiment(
            exp_id=eid_inv,
            project_id="slurm-r19-01",
            backlog_item_id=bl_r19_01["item_id"],
            base_epoch_id="epoch_000_v0",
            manifest=inv_man,
            execution_mode="slurm",
            status="INTENT_RECORDED",
        )
        with patch("paper_arsenal.autopilot.engine._lookup_slurm_job", return_value=("CONFIRMED_ABSENT", "")):
            _reconcile_outstanding_slurm_intents(
                ledger=ledger,
                project_id="slurm-r19-01",
                item_id_str=bl_r19_01["item_id"],
                inc_epoch_id="epoch_000_v0",
                trial_dir=tmp_path / f"trial_r19_inv_{idx_inv}",
            )
        gpu_r19_now = float(([p for p in ledger.list_projects() if p["project_id"] == "slurm-r19-01"][0].get("autopilot") or {}).get("gpu_hours_reserved", 0.0))
        assert gpu_r19_now == 2.0

    # (R19-02) Slurm job-key binding: (a) unowned default job `p:E` without experiment row blocks `p:alt`,
    # (b) implicit empty-key owner `E1` blocks `E2` from adopting `p:E1`, and (c) `" p:K "` & `"p:K"` normalize to one canonical claim!
    bl_r19_02 = ledger.enqueue_backlog_item(
        project_id="slurm-r19-01",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::r19_02_jobkey_binding",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        ev_score=98.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r19_02_jk",
        problem_statement="Verify canonical Slurm job-key binding.",
    )
    ledger.upsert_slurm_job("slurm-r19-01:exp-def-orphan", "slurm-r19-01", str(tmp_path / "def_orph.sbatch"), "INTENT_RECORDED", backlog_item_id=bl_r19_02["item_id"])
    r_alt_on_def_orph = ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r19-01",
        job_key="slurm-r19-01:alt-for-def-orphan",
        exp_id="exp-def-orphan",
        backlog_item_id=bl_r19_02["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 1, "hours": 1.0},
        script_path=str(tmp_path / "alt_def.sbatch"),
        epoch_id="ep_alt_def",
        add_gpu_hours=1.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
    )
    assert r_alt_on_def_orph["allowed"] is False and r_alt_on_def_orph.get("ownership_conflict") is True

    ledger.record_preregistered_experiment(
        exp_id="exp-imp-e1",
        project_id="slurm-r19-01",
        backlog_item_id=bl_r19_02["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 1, "hours": 1.0},
        execution_mode="slurm",
        slurm_job_key="",
        status="PREREGISTERED",
    )
    r_steal_imp = ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r19-01",
        job_key="slurm-r19-01:exp-imp-e1",
        exp_id="exp-imp-e2",
        backlog_item_id=bl_r19_02["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 1, "hours": 1.0},
        script_path=str(tmp_path / "steal_imp.sbatch"),
        epoch_id="ep_steal",
        add_gpu_hours=1.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
    )
    assert r_steal_imp["allowed"] is False and r_steal_imp.get("ownership_conflict") is True

    r_padded_1 = ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r19-01",
        job_key="  slurm-r19-01:exp-pad-k  ",
        exp_id="  exp-pad-k  ",
        backlog_item_id=bl_r19_02["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 1, "hours": 1.0},
        script_path=str(tmp_path / "pad.sbatch"),
        epoch_id="ep_pad",
        add_gpu_hours=1.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
    )
    r_padded_2 = ledger.reserve_and_record_slurm_intent(
        project_id="slurm-r19-01",
        job_key="slurm-r19-01:exp-pad-k",
        exp_id="exp-pad-k",
        backlog_item_id=bl_r19_02["item_id"],
        base_epoch_id="epoch_000_v0",
        manifest={"gpus": 1, "hours": 1.0},
        script_path=str(tmp_path / "pad.sbatch"),
        epoch_id="ep_pad",
        add_gpu_hours=1.0,
        max_agent_calls=100,
        max_gpu_hours=20.0,
    )
    assert r_padded_1["allowed"] is True and r_padded_1["exclusive_claim"] is True
    assert r_padded_2["idempotent_replay"] is True and r_padded_2["exclusive_claim"] is False

    # (R18-01 & R19-03) Competing 2-thread race: first-time baseline seed construction AND competing promotion during `ensure_incumbent_seeded`!
    p_r19_03 = tmp_path / "slurm_r19_03_threads"
    (p_r19_03 / "paper").mkdir(parents=True)
    (p_r19_03 / "paper" / "main.tex").write_text(five_sec_tex, encoding="utf-8")
    (p_r19_03 / "paper" / "extra_module.py").write_text("SEED_CONST = 42\n", encoding="utf-8")
    ledger.register_project("slurm-r19-03", "Thread Seed Race", "draft", "JASA", "stat", p_r19_03)
    start_bar = threading.Barrier(2)
    seed_results: list[dict[str, str]] = []

    def _seed_worker() -> None:
        start_bar.wait(timeout=10.0)
        seed_results.append(ensure_incumbent_seeded(ledger, "slurm-r19-03", p_r19_03))

    t_s1 = threading.Thread(target=_seed_worker)
    t_s2 = threading.Thread(target=_seed_worker)
    t_s1.start()
    t_s2.start()
    t_s1.join(timeout=15.0)
    t_s2.join(timeout=15.0)
    assert len(seed_results) == 2 and seed_results[0]["incumbent_content_sha256"] == seed_results[1]["incumbent_content_sha256"]
    assert (p_r19_03 / ".foundry" / "candidates" / "epoch_000_v0" / "worktree" / "paper" / "extra_module.py").is_file()

    # Verify actual contention before promoting, then check the waiting worker sees the winner.
    git_19_03 = AutoresearchGitRepo(p_r19_03)
    wt_thread_b = tmp_path / "wt_thread_win_b"
    shutil.copytree(p_r19_03 / ".foundry" / "candidates" / "epoch_000_v0" / "worktree", wt_thread_b)
    (wt_thread_b / "paper" / "thread_b.txt").write_text("promoted by thread B\n", encoding="utf-8")
    bl_19_03 = ledger.enqueue_backlog_item(
        project_id="slurm-r19-03", fingerprint="REVISE_PROSE_CLAIM::paper/main.tex::r19_03_race",
        tier=1, action_type="REVISE_PROSE_CLAIM", ev_score=99.0,
        target_rel_path="paper/main.tex", anchor_locator="r19_03_race",
        problem_statement="Thread B promotion race.",
    )
    contended = threading.Event()
    race_out: dict[str, Any] = {}

    def _observe_lock(key: str):
        lock, depth = _get_process_promotion_lock(key)
        assert not lock.acquire(blocking=False)
        contended.set()
        return lock, depth

    def _reconcile_thread_a() -> None:
        race_out["a_ptr"] = ensure_incumbent_seeded(ledger, "slurm-r19-03", p_r19_03)

    with git_19_03.promotion_lock():
        th_a = threading.Thread(target=_reconcile_thread_a)
        with patch("paper_arsenal.autopilot.worktree._get_process_promotion_lock", _observe_lock):
            th_a.start()
            assert contended.wait(timeout=5.0) and th_a.is_alive()
        git_19_03.keep_commit(wt_thread_b, "ep_thread_win_B", "Thread B winner")
        sha_thread_b = git_19_03.head_full_sha()
        ledger.cas_promote_or_rollback_trial(
            project_id="slurm-r19-03",
            trial_epoch_id="ep_thread_win_B",
            expected_parent_epoch_id="epoch_000_v0",
            trial_content_sha256="sha_thread_win_b",
            worktree_dir=str(wt_thread_b),
            backlog_item_id=bl_19_03["item_id"],
            action_type="REVISE_PROSE_CLAIM",
            author_model="astra",
            promote=True,
            verdict="PROMOTE",
            reason="Thread B winner",
            resolve_backlog_on_promote=True,
        )
    th_a.join(timeout=15.0)
    assert race_out["a_ptr"]["incumbent_epoch_id"] == "ep_thread_win_B"
    assert git_19_03.head_full_sha() == sha_thread_b

    # (R19-04) Manuscript `cas_promote_or_rollback_trial(..., resolve_backlog_on_promote=True)` rejects promotion when backlog item is already `ESCALATED_TO_PI`!
    bl_19_04 = ledger.enqueue_backlog_item(
        project_id="slurm-r19-03",
        fingerprint="REVISE_PROSE_CLAIM::paper/main.tex::r19_04_escalated",
        tier=1,
        action_type="REVISE_PROSE_CLAIM",
        ev_score=97.0,
        target_rel_path="paper/main.tex",
        anchor_locator="r19_04_esc",
        problem_statement="Concurrently escalated to PI before manuscript CAS.",
    )
    ledger.record_backlog_attempt(bl_19_04["item_id"], resolved=False, override_status="ESCALATED_TO_PI", count_attempt=False)
    cas_esc_19 = ledger.cas_promote_or_rollback_trial(
        project_id="slurm-r19-03",
        trial_epoch_id="ep_after_pi_escalation",
        expected_parent_epoch_id="ep_thread_win_B",
        trial_content_sha256="sha_after_pi_esc",
        worktree_dir=str(wt_thread_b),
        backlog_item_id=bl_19_04["item_id"],
        action_type="REVISE_PROSE_CLAIM",
        author_model="astra",
        promote=True,
        verdict="PROMOTE",
        reason="Must NOT promote after PI escalation",
        resolve_backlog_on_promote=True,
    )
    assert cas_esc_19["promoted"] is False and cas_esc_19.get("fenced_out") is True
    p19_03_final = [p for p in ledger.list_projects() if p["project_id"] == "slurm-r19-03"][0]
    assert p19_03_final["autopilot"]["incumbent_epoch_id"] == "ep_thread_win_B"
    assert p19_03_final["autopilot"]["promotions_count"] == 1
    bl_19_04_final = {b["item_id"]: b for b in p19_03_final["backlog"]}[bl_19_04["item_id"]]
    assert bl_19_04_final["status"] == "ESCALATED_TO_PI"


def test_r20_meta_seeding_job_key_canonicalization_and_refund_guards(tmp_path: Path) -> None:
    """R20-01..R20-04: missing autopilot meta, default job-key conflicts, padded legacy IDs, mixed manifests, missing backlog."""
    from paper_arsenal.autopilot.engine import _authoritative_reload_after_concurrent

    ledger = FoundryLedger(tmp_path / "state" / "ledger.sqlite", tmp_path / "events")
    ws = tmp_path / "proj"
    ws.mkdir()
    ledger.register_project("r20", "R20", "existing_draft", "JASA", "stats", ws)

    # R20-01: promotion against a project without a metadata row is fenced out (no silent 0-row update).
    bl = ledger.enqueue_backlog_item(
        project_id="r20",
        fingerprint="REVISE_PROSE_CLAIM::paper/main.tex::r20",
        tier=1,
        action_type="REVISE_PROSE_CLAIM",
        problem_statement="Tighten abstract.",
    )
    fenced = ledger.cas_promote_or_rollback_trial(
        project_id="r20",
        trial_epoch_id="ep_unseeded",
        expected_parent_epoch_id="epoch_000_v0",
        trial_content_sha256="sha_unseeded",
        worktree_dir=str(ws),
        backlog_item_id=bl["item_id"],
        action_type="REVISE_PROSE_CLAIM",
        author_model="astra",
        promote=True,
        verdict="PROMOTE",
        reason="should fence",
        resolve_backlog_on_promote=True,
    )
    assert fenced["promoted"] is False and fenced.get("fenced_out") is True
    bl_now = {b["item_id"]: b for b in [p for p in ledger.list_projects() if p["project_id"] == "r20"][0]["backlog"]}[bl["item_id"]]
    assert bl_now["status"] not in {"RESOLVED"}

    # Seeding now upserts the metadata row, after which promotion succeeds and persists.
    ptr = ledger.seed_or_get_incumbent_pointer("r20", "epoch_000_v0", "sha_v0", str(ws))
    assert ptr["incumbent_epoch_id"] == "epoch_000_v0"
    ok = ledger.cas_promote_or_rollback_trial(
        project_id="r20",
        trial_epoch_id="ep_win",
        expected_parent_epoch_id="epoch_000_v0",
        trial_content_sha256="sha_win",
        worktree_dir=str(ws),
        backlog_item_id=bl["item_id"],
        action_type="REVISE_PROSE_CLAIM",
        author_model="astra",
        promote=True,
        verdict="PROMOTE",
        reason="winner",
        resolve_backlog_on_promote=True,
    )
    assert ok["promoted"] is True
    p_after = [p for p in ledger.list_projects() if p["project_id"] == "r20"][0]
    assert p_after["autopilot"]["incumbent_epoch_id"] == "ep_win"

    # R20-02 (a): an experiment explicitly bound to `r20:alt` is rejected while a default job `r20:exp-alt` exists.
    man = {"gpus": 1, "hours": 1.0, "script_rel": "s.py", "output_json_rel": "o.json"}
    bl2 = ledger.enqueue_backlog_item(
        project_id="r20",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::alt",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        problem_statement="Run alt.",
    )
    ledger.record_preregistered_experiment(
        exp_id="exp-alt",
        project_id="r20",
        backlog_item_id=bl2["item_id"],
        base_epoch_id="ep_win",
        manifest=man,
        execution_mode="slurm",
        slurm_job_key="r20:alt",
    )
    ledger.upsert_slurm_job("r20:exp-alt", "r20", str(tmp_path / "a.sbatch"), "RUNNING", slurm_job_id="501", epoch_id="ep_win")
    res_alt = ledger.reserve_and_record_slurm_intent(
        project_id="r20",
        job_key="r20:alt",
        exp_id="exp-alt",
        backlog_item_id=bl2["item_id"],
        base_epoch_id="ep_win",
        manifest=man,
        script_path=str(tmp_path / "a.sbatch"),
        epoch_id="ep_win",
        add_gpu_hours=1.0,
        max_agent_calls=100,
        max_gpu_hours=10.0,
    )
    assert res_alt["allowed"] is False and res_alt.get("ownership_conflict") is True

    # R20-02 (b): a whitespace-padded experiment ID is canonicalized on write (no duplicate row).
    bl3 = ledger.enqueue_backlog_item(
        project_id="r20",
        fingerprint="DESIGN_RUN_EXPERIMENT::paper/main.tex::pad",
        tier=1,
        action_type="DESIGN_RUN_EXPERIMENT",
        problem_statement="Run padded.",
    )
    ledger.record_preregistered_experiment(
        exp_id="  exp-pad  ",
        project_id="r20",
        backlog_item_id=bl3["item_id"],
        base_epoch_id="ep_win",
        manifest=man,
        execution_mode="slurm",
    )
    res_pad = ledger.reserve_and_record_slurm_intent(
        project_id="r20",
        job_key="r20:exp-pad",
        exp_id="exp-pad",
        backlog_item_id=bl3["item_id"],
        base_epoch_id="ep_win",
        manifest=man,
        script_path=str(tmp_path / "p.sbatch"),
        epoch_id="ep_win",
        add_gpu_hours=1.0,
        max_agent_calls=100,
        max_gpu_hours=10.0,
    )
    assert res_pad["allowed"] is True
    conn = ledger._connect()
    try:
        ids = [r[0] for r in conn.execute("SELECT exp_id FROM preregistered_experiments WHERE backlog_item_id = ?", (bl3["item_id"],)).fetchall()]
    finally:
        conn.close()
    assert ids == ["exp-pad"]

    # R20-03: one malformed persisted manifest (or disagreeing manifests) blocks speculative refunds.
    conn = ledger._connect()
    try:
        valid_j = {"gpu_provenance_recorded": 0, "reserved_gpu_hours": 0.0, "manifest_json": json.dumps({"gpus": 1, "hours": 2})}
        for bad in ({"gpus": True, "hours": 2}, {"gpus": -1, "hours": -2}, {"gpus": None, "hours": 2}, {"gpus": "1", "hours": "2"}):
            bad_e = {"gpu_hours_charged": None, "exp_id": "exp-x", "status": "RUNNING", "manifest_json": json.dumps(bad)}
            assert FoundryLedger._compute_attributable_gpu_refund(
                conn, project_id="r20", cur_gpu=5.0, j_row=valid_j, e_row=bad_e, eff_job_key="r20:exp-x"
            ) == 0.0
        disagree_e = {"gpu_hours_charged": None, "exp_id": "exp-x", "status": "RUNNING", "manifest_json": json.dumps({"gpus": 1, "hours": 3})}
        assert FoundryLedger._compute_attributable_gpu_refund(
            conn, project_id="r20", cur_gpu=5.0, j_row=valid_j, e_row=disagree_e, eff_job_key="r20:exp-x"
        ) == 0.0
    finally:
        conn.close()

    # R20-04: reload against a backlog item that no longer exists returns a stale MISSING result instead of raising.
    missing = _authoritative_reload_after_concurrent(ledger, "r20", "bl-does-not-exist")
    assert missing["promoted"] is False and missing["stale_ignored"] is True and missing["backlog_status"] == "MISSING"
