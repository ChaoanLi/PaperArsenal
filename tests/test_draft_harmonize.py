import json
import subprocess

import pytest

from paper_arsenal.agents import runners
from paper_arsenal import integrations


@pytest.fixture
def manuscript(tmp_path, monkeypatch):
    def fake(key, args):
        if key == "paper_workbench_html":
            return {"available": False}
        data = {"paper_rigor_trace": {"empirical_design_audit": {"passed": True}},
                "academic_writing_audit": {"findings": []}, "code_release_audit": {"issues": []}}
        return {"available": True, "returncode": 0, "stdout": json.dumps(data[key])}
    monkeypatch.setattr(integrations, "run_sibling_script", fake)
    root = tmp_path / "project"
    draft = root / "paper_draft"
    draft.mkdir(parents=True)
    (draft / "main.tex").write_text(r"\documentclass{article}\begin{document}Test.\end{document}")
    return root


def test_missing_or_unknown_blocks(manuscript):
    check = integrations.run_harmonized_cross_repo_check
    assert check(manuscript, venue="unknown")["status"] == "BLOCKED"
    (manuscript / "paper_draft/main.tex").unlink()
    (manuscript / "archive").mkdir()
    (manuscript / "archive/main.tex").write_text("old draft")
    r = check(manuscript, venue="jasa")
    assert r["status"] == "BLOCKED" and not r["passed"]
    assert not r["main_tex"]


def test_deferral_is_draft_only(manuscript):
    check = integrations.run_harmonized_cross_repo_check
    r = check(manuscript, venue="jasa", draft=True, ai_assisted=True)
    assert r["disclosure_status"] == "DEFERRED_TO_AUTHOR"
    assert r["submission_compliance"]["status"] == "PASS"
    assert r["main_tex"] == "paper_draft/main.tex"
    assert r["peer_calibration"] == "NO_SOURCES"
    assert not r["doi_online_verified"]
    assert check(manuscript, venue="jasa", ai_assisted=True)["submission_compliance"]["status"] == "FAIL"


@pytest.mark.parametrize("payload", ["{}", "bad", '{"empirical_design_audit":{"passed":false}}'])
def test_zero_return_code_not_enough(manuscript, monkeypatch, payload):
    normal = integrations.run_sibling_script
    def fake(key, args):
        if key == "paper_rigor_trace":
            return {"available": True, "returncode": 0, "stdout": payload}
        return normal(key, args)
    monkeypatch.setattr(integrations, "run_sibling_script", fake)
    r = integrations.run_harmonized_cross_repo_check(manuscript, venue="jasa", draft=True)
    assert not r["passed"] and r["must_fix_count"] >= 1


def test_carbon_stream(monkeypatch, tmp_path):
    monkeypatch.setattr(runners.shutil, "which", lambda x: x)
    model = "gemini-4-carbon-high"
    def run(cmd, **kw):
        assert "private" not in cmd
        assert json.loads(kw["input"])["message"]["content"][0]["text"] == "private"
        assert "high" in cmd and "gemini-4-carbon-high" in cmd
        return subprocess.CompletedProcess(cmd, 0, stdout="\n".join(map(json.dumps, [
            {"event": "init", "init": {"model": model}},
            {"event": "result", "result": {"status": "SUCCESS", "response": "review"}}])), stderr="")
    monkeypatch.setattr(runners.subprocess, "run", run)
    assert runners.invoke_headless_vendor_agent("carbon", "private", tmp_path).evidence["output"] == "review"
    model = "unexpected"
    assert runners.invoke_headless_vendor_agent("carbon", "private", tmp_path).status == "FAIL"


def test_arr_baseline():
    from paper_arsenal.submission.compliance import audit_submission_compliance
    assert audit_submission_compliance("Body", "acl").status == "FAIL"
    assert audit_submission_compliance(r"\section*{Limitations}", "acl").status == "PASS"


def test_nested_release_errors_and_peer_coverage():
    def verdict(key, data):
        run = {"available": True, "returncode": 0, "stdout": json.dumps(data)}
        return integrations._sibling_verdict(key, run)[0]
    assert verdict("code_release_audit", {"issues": [{"severity": "ERROR"}]}) == "FAIL"
    assert verdict("academic_writing_audit", {"findings": [{"severity": "WARNING"}]}) == "PASS"
    assert verdict("peer_anchor_tex_fingerprint", {}) == "BLOCKED"
    assert verdict("peer_anchor_tex_fingerprint", {"peer_fingerprint": {"k_effective": 2},
                   "candidate_calibration": {}}) == "INSUFFICIENT_SOURCES"


def test_dense_page_reports_partial_collision_coverage(tmp_path, monkeypatch):
    import sys
    from types import SimpleNamespace
    from paper_arsenal.visuals.fig_lint import lint_compiled_pdf

    class Document(list):
        def close(self):
            pass

    def page(n):
        spans = [{"text": "word", "size": 10, "bbox": [0, i * 15, 12, i * 15 + 10]} for i in range(n)]
        return SimpleNamespace(get_fonts=lambda: [], get_images=lambda **kw: [],
                               get_text=lambda kind: {"blocks": [{"lines": [{"spans": spans}]}]})

    pdf = tmp_path / "synthetic.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    monkeypatch.setitem(sys.modules, "fitz", SimpleNamespace(open=lambda path: Document([page(2), page(251)])))
    monkeypatch.setattr("paper_arsenal.visuals.fig_lint.shutil.which", lambda cmd: None)
    r = lint_compiled_pdf(pdf, waive_ink_density=True)
    assert r["collision_check_skipped_pages"] == [2]
    assert r["collision_check_complete"] is False
    assert not r["passed"] and r["gate_status"] == "UNAVAILABLE"
