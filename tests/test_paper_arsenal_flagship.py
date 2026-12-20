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
from foundry import __version__
from foundry.align import (
    build_socratic_interview_questions,
    discover_environment_and_workspace,
    run_interactive_alignment_wizard,
)
from foundry.autopilot.worktree import RESULTS_TSV_HEADER, compute_original_tree_digest
from foundry.console.repl import FoundryConsoleSession
from foundry.ledger.store import FoundryLedger
from foundry.serve import compute_default_user_port, create_dashboard_http_server
from foundry.tui import build_dashboard_snapshot, render_sparkline, render_tui_frame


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
    from foundry.serve import _render_live_web_app_html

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
    from foundry.cli import build_parser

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
    assert "Instant Read-Only Audit" in chk_out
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

    # 1. JSON inspection: v0 -> v1 -> v2 milestones, discarded trial collapsed, P(Accept) strictly climbs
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
    assert "Est. P(Accept)" in out_prog_en and "[v2]" in out_prog_en
    assert not cjk_re.search(out_prog_en)

    assert arsenal_main(["--home", str(home), "--scratch", str(scratch), "top", "--once", "--no-color", "--lang", "en"]) == 0
    out_top_en = capsys.readouterr().out
    assert "READINESS" in out_top_en and "EST. P(ACCEPT)" in out_top_en
    assert not cjk_re.search(out_top_en)

    # 3. Pure Chinese UX (`--lang zh`) across progress, history, top, check, and console REPL
    assert arsenal_main(["--home", str(home), "--scratch", str(scratch), "progress", "--lang", "zh"]) == 0
    out_prog_zh = capsys.readouterr().out
    assert "投稿完成度" in out_prog_zh and "预估接收率" in out_prog_zh and "大版本" in out_prog_zh

    assert arsenal_main(["--home", str(home), "--scratch", str(scratch), "history", "--lang", "zh"]) == 0
    out_hist_zh = capsys.readouterr().out
    assert "[v1]" in out_hist_zh and "[v2]" in out_hist_zh and "1 次" in out_hist_zh

    rc_chk_zh = arsenal_main(["--home", str(home), "--scratch", str(scratch), "check", str(p_dir), "--venue", "JASA", "--lang", "zh"])
    assert rc_chk_zh in {0, 2}
    out_chk_zh = capsys.readouterr().out
    assert "即时只读体检" in out_chk_zh and "预估接收率" in out_chk_zh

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
    from foundry.progress import _extract_peer_anchor_metrics
    from foundry.tui import _cell_width, build_demo_dashboard_snapshot, render_tui_frame, render_tui_frame_to_svg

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
    from foundry.submission.git_workflow import _redact_git_remote_url, promote_verified_incumbent_to_working_tree

    redacted = _redact_git_remote_url("HTTPS://alice:ghp_1234567890abcdefghij12345@github.com/alice/secret-paper.git?foo=1&token=my_secret_qp#frag")
    assert "alice:" not in redacted and "ghp_" not in redacted and "my_secret_qp" not in redacted and "***@github.com" in redacted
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
    from foundry.autopilot.worktree import compute_worktree_content_hash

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
    from foundry.formal.lean_bridge import (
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
    from foundry.progress import compute_project_progress_and_history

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
    from foundry.autopilot.engine import (
         execute_single_closed_loop_step,
        harvest_completed_slurm_experiments,
        onboard_project_to_foundry,
    )
    from foundry.ledger.store import FoundryLedger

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
        backlog_item_id="item-slurm-test",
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



