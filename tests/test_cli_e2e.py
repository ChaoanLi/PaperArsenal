from __future__ import annotations

import json
from pathlib import Path

import pytest

from paper_arsenal.cli import main


@pytest.mark.parametrize(
    ("args", "expected"),
    [([], "100%"), (["beads"], "100%"), (["submission"], "`%`")],
)
def test_help_literal_percent(args, expected, capsys):
    with pytest.raises(SystemExit) as exit_info:
        main([*args, "--help"])
    assert exit_info.value.code == 0
    output = capsys.readouterr().out
    assert expected in output
    assert "%%" not in output


def test_cli_end_to_end_workflow(tmp_path: Path, capsys) -> None:
    home = tmp_path / "home"
    scratch = tmp_path / "scratch"
    base_flags = ["--home", str(home), "--scratch", str(scratch)]

    # 1. Initialize cluster layout
    assert main(base_flags + ["init"]) == 0
    capsys.readouterr()
    assert (home / ".foundry" / "env.sh").is_file()

    # 2. Scaffold a new project
    assert main(base_flags + ["new", "--id", "robust-cp", "--title", "Robust Conformal Prediction", "--venue", "JASA"]) == 0
    capsys.readouterr()
    assert (scratch / "foundry" / "projects" / "robust-cp" / "paper" / "main.tex").is_file()

    # 3. Queue a PI directive and check ledger hash-chain status
    assert main(base_flags + ["directive", "robust-cp", "Compare against studentized split conformal on heavy tails"]) == 0
    capsys.readouterr()

    assert main(base_flags + ["status"]) == 0
    st = json.loads(capsys.readouterr().out)
    assert st["chain_integrity_ok"] is True
    assert st["projects"][0]["project_id"] == "robust-cp"

    # 4. Generate PI anti-cognitive-debt briefing pack & Mission Control dashboard
    spec_path = tmp_path / "brief_spec.json"
    spec_path.write_text(
        json.dumps(
            {
                "title": "Robust Conformal Prediction",
                "venue": "JASA",
                "plain_summary_zh": "现有方法在重尾噪声下区间虚宽 3 倍，我们用学生化局部尺度恢复紧覆盖。",
                "core_mechanism_zh": "分离位置残差与条件方差波动。",
                "assumptions": [
                    {
                        "name": "Assumption 1 (可交换性)",
                        "intuition": "校准集与测试点同分布可互换",
                        "what_breaks": "出现时间趋势漂移时覆盖率掉到 1-alpha 以下",
                    }
                ],
                "graveyard_lessons": [{"route": "直接截断离群残差", "why_failed": "破坏有限样本秩对称性"}],
                "referee_qa": [{"q": "计算开销增加多少？", "a": "仅一次局部方差估计，额外耗时 <4%。"}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    deliv = tmp_path / "deliv"
    assert main(base_flags + ["brief", "--spec-json", str(spec_path), "--out-dir", str(deliv)]) == 0
    capsys.readouterr()
    assert (deliv / "briefing.html").is_file()
    assert (deliv / "chalk_talk.md").is_file()

    dash_out = tmp_path / "mc.html"
    assert main(base_flags + ["dashboard", "--out", str(dash_out)]) == 0
    capsys.readouterr()
    assert "robust-cp" in dash_out.read_text(encoding="utf-8")
