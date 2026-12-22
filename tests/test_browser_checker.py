"""Run the actual single-file browser rules against local and Python fixtures."""

from collections import Counter
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from paper_arsenal.canon.authority_hierarchy import measure_manuscript_taste_profile


def test_browser_checker_matches_style_counts_and_rounds_ratios():
    html = (Path(__file__).parents[1] / "docs/index.html").read_text(encoding="utf-8")
    assert "connect-src 'none'" in html and "P(Accept)" not in html
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is needed to execute the browser rules")
    script = html.split("<script>")[1].split("const el =")[0]
    tex = r"""\begin{abstract}$x$ and \(y\).\end{abstract}
\section{Introduction}
\paragraph{Why now?}
We delve into this; some agree; others disagree.
% Why? 3/4 (12\%)
\section{Results}
Why? $x?;y;z$ \cite{pivotal}
190/200 (94.8\%) and 95.0\% (190 out of 200)
1/8 (13\%) and 1/8 (12\%) and 1/0 (0\%)
\label{a}\label{a}\cref{a,b}"""
    code = script + "\nconsole.log(JSON.stringify([audit(example), audit(example, {allowAbstractMath: true}), audit(" + json.dumps(tex) + "), audit('')]))"
    demo, demo_stats, hits, empty = json.loads(subprocess.check_output([node, "-"], input=code.encode()))
    assert demo and not empty
    assert any(h["rule"] == "ratio" and "95.0%" in h["en"] for h in demo), "Preloaded example MUST detect 19 of 20 cases (94.8%)"
    assert demo[0]["severity"] == "error"
    assert not any(h["rule"] == "math" for h in demo_stats), "Stats/Math venue profile must not flag inline math in abstract"
    assert any(h["rule"] == "ratio" for h in demo_stats)
    counts = Counter(h["rule"] for h in hits)
    profile = measure_manuscript_taste_profile(tex)
    for rule, metric in [
        ("question", "intro_question_marks"), ("math", "abstract_inline_math"),
        ("chain", "semicolon_chain_sentences"), ("phrase", "ai_cliche_words"),
        ("why", "intro_why_headings"),
    ]:
        assert counts[rule] == profile[metric] > 0
    assert [h["line"] for h in hits if h["rule"] == "ratio"] == [8, 9]
    assert counts["zero"] == counts["duplicate"] == counts["reference"] == 1
    assert all(h["en"] and h["zh"] for h in hits)
