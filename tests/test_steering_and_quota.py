from contextlib import closing
import json
import subprocess
import time

import pytest

from paper_arsenal.agents.runners import AgentRosterConfig, _cli_usage
from paper_arsenal.autopilot import engine
from paper_arsenal.canon.authority_hierarchy import directive_action
from paper_arsenal.cli import main
from paper_arsenal.console.repl import FoundryConsoleSession
from paper_arsenal.gates import GateResult
from paper_arsenal.ledger.store import FoundryLedger
from paper_arsenal.progress import format_progress_report
from paper_arsenal.tui import build_dashboard_snapshot, render_tui_frame


def _open(root):
    return FoundryLedger(root / ".foundry/state/ledger.sqlite", root / "events")


def _projects(root, *ids):
    ledger = _open(root)
    for pid in ids:
        workspace = root / pid
        (workspace / "paper").mkdir(parents=True)
        (workspace / "paper/main.tex").write_text(
            "\\documentclass{article}\n\\begin{document}\n\\section{Theory}\nA short proof.\n\\end{document}\n")
        engine.onboard_project_to_foundry(ledger, workspace, venue="JASA", project_id=pid)
    return ledger


def _usage(ledger):
    with closing(ledger._connect()) as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM agent_invocations ORDER BY invocation_id")]


def test_pause_restart_resume_and_persistent_executor_controls(tmp_path, monkeypatch):
    ledger = _projects(tmp_path, "one", "two")
    for pid in ("one", "two"):
        ledger.queue_directive(pid, "Clarify the proof.")
    ledger.steer("one", "guidance", "Preserve compactness.")
    ledger.steer("one", "executor", "astra")
    ledger.steer("one", "effort", "low")
    calls, harvested, polled = [], [], []
    monkeypatch.setattr(engine, "_poll_slurm_jobs", lambda db, pid, b: polled.append(pid) or {"active_jobs": 0})
    monkeypatch.setattr(engine, "harvest_completed_slurm_experiments", lambda db, pid, wt: harvested.append(pid) or [])

    def execute(vendor, prompt, wt, cfg):
        pid = wt.parents[3].name
        calls.append(pid)
        if pid == "one":
            assert vendor == "astra" and cfg.astra_effort == "low"
            assert "Preserve compactness." in prompt and "T0-FACTUAL-DECIMAL" in prompt
            if calls.count("one") == 1:
                _open(tmp_path).steer(pid, "pause")
        else:
            assert "Preserve compactness." not in prompt
        path = wt / "paper/main.tex"
        path.write_text(path.read_text().replace("proof.", "proof. Details follow."))
        return GateResult(vendor, "PASS", evidence={"output": "{}"})

    def judge(vendor, prompt, directory, cfg):
        assert "Preserve compactness." not in prompt
        assert getattr(cfg, vendor + "_effort") == "high"
        if "Include more detail." in prompt:
            assert vendor != "astra"
        if "\n<UNTRUSTED_VERSION_A>\n" not in prompt:
            return GateResult(vendor, "PASS", evidence={"output": '{"converged":true,"proposals":[]}'})
        ver_a = prompt.split("\n<UNTRUSTED_VERSION_A>\n", 1)[1].split("\n</UNTRUSTED_VERSION_A>", 1)[0]
        ver_b = prompt.split("\n<UNTRUSTED_VERSION_B>\n", 1)[1].split("\n</UNTRUSTED_VERSION_B>", 1)[0]
        winner = "B" if len(ver_b) > len(ver_a) else "A"
        return GateResult(vendor, "PASS", evidence={"output": json.dumps({"winner": winner, "status": "APPROVE"})})

    monkeypatch.setattr(engine, "invoke_workspace_executor_agent", execute)
    monkeypatch.setattr(engine, "invoke_headless_vendor_agent", judge)

    def run():
        return engine.run_continuous_autonomous_team(
            _open(tmp_path), tmp_path, tmp_path / "scratch", budget=engine.ClosedLoopBudget(max_cycles=1),
            agent_cfg=AgentRosterConfig(), available_roles_override=["opus", "astra"])

    assert run()["final_project_states"]["one"] == "PAUSED"
    assert [r["role"] for r in _usage(ledger) if r["project_id"] == "one"] == ["executor"]
    ledger.queue_directive("two", "Explain the proof.")
    polled.clear()
    harvested.clear()
    restart = run()
    assert "one" in polled and "one" in harvested
    assert calls.count("one") == 1 and calls.count("two") == 2
    assert any(r["project_id"] == "two" and r["promoted"] for r in restart["history"])
    ledger.steer("one", "resume")
    assert run()["final_project_states"]["one"] != "PAUSED"
    ledger.queue_directive("one", "Include more detail.")
    run()
    assert calls.count("one") == 3
    assert any(r["role"] == "blind_judge" and r["project_id"] == "one" for r in _usage(ledger))
    assert any(d["status"] == "COMPLETED" for p in ledger.list_projects() if p["project_id"] == "one"
               for d in p["directives"] if d["kind"] == "task")


def test_directive_receipts_and_classification(tmp_path):
    ledger = _projects(tmp_path, "one")
    msg = "Stop conducting experiments and focus on the theoretical argument"
    assert directive_action("Don't run experiments, redraw the figure") == "REDRAW_FIGURE_TABLE"
    assert directive_action("Skip the plot but run an ablation") == "DESIGN_RUN_EXPERIMENT"
    ledger.queue_directive("one", msg)

    def receipt():
        return ledger.list_projects()[0]["directives"][0]

    assert receipt()["status"] == "RECEIVED"
    ledger.consume_queued_directives("one", "planning")
    assert receipt()["status"] == "EFFECTIVE"
    engine.refresh_project_backlog_from_incumbent(_open(tmp_path), "one", tmp_path / "one", "JASA")
    bid = receipt()["backlog_item_id"]
    assert next(b for b in ledger.list_projects()[0]["backlog"] if b["item_id"] == bid)["action_type"] == "REVISE_PROSE_CLAIM"
    ledger.record_backlog_attempt(bid, resolved=False, hold_critique="Try again")
    assert receipt()["status"] == "EFFECTIVE"
    ledger.record_backlog_attempt(bid, resolved=False, override_status="AGENT_EXHAUSTED", hold_critique="Proof incomplete")
    assert receipt()["status"] == "REJECTED" and "Proof incomplete" in receipt()["reason"]


def test_shared_quota_usage_and_quorum(tmp_path, monkeypatch):
    ledger = _projects(tmp_path, "one", "two", "three")
    ledger.steer("one", "guidance", "Prioritize identifiability.")
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now)
    calls = []

    def review(pid, vendor, prompt, sb):
        assert ("Prioritize identifiability." in prompt) == (pid == "one")
        calls.append(vendor)
        if vendor == "opus" and calls.count("opus") == 1:
            return GateResult(vendor, "FAIL", evidence={"stdout_tail": "429 usage limit"})
        return GateResult(vendor, "PASS", evidence={"output": '{"converged":true,"proposals":[]}',
                                                   "usage": {"input_tokens": 12}, "retries": 1})

    def sweep(pid):
        return engine.discover_gaps_via_three_models(
            _open(tmp_path), pid, tmp_path / pid, tmp_path / pid, "JASA",
            engine.ClosedLoopBudget(quota_cooldown_sec=60), lambda *args: review(pid, *args), ["opus", "astra", "carbon"])

    for pid in ("one", "two", "three"):
        result = sweep(pid)
        assert result["infra_deferred"] and not result["all_voted_converged"]
    assert calls.count("opus") == 1
    assert {p["project_id"]: p["autopilot"]["agent_calls_used"] for p in ledger.list_projects()} == {
        "one": 3, "two": 2, "three": 2}
    rows = _usage(ledger)
    assert len(rows) == len(calls) == 7 and rows[0]["status"] == "FAIL"
    assert rows[1]["model"] == AgentRosterConfig().astra_model and rows[1]["effort"] == "high"
    assert rows[1]["role"] == "planner" and rows[1]["latency_sec"] >= 0 and rows[1]["retries"] == 1
    assert json.loads(rows[1]["usage_json"]) == {"input_tokens": 12}
    now += 61
    assert sweep("three")["all_voted_converged"] and calls.count("opus") == 2


def test_legacy_hint_and_cli_telemetry(tmp_path):
    ledger = _projects(tmp_path, "one")
    path = tmp_path / "one/.foundry/vendor_health.json"
    path.write_text(json.dumps({"opus": {"cooldown_until": time.time() + 60}}))
    assert not engine.VendorHealthRegistry(path, ledger=ledger).filter_healthy_roles(["opus"])[0]
    path.write_text(json.dumps({"astra": {"cooldown_until": time.time() + 90}}))
    before = path.read_bytes()
    registry = engine.VendorHealthRegistry(path, ledger=_open(tmp_path))
    assert registry.filter_healthy_roles(["astra", "opus"])[0] == ["astra"]
    registry.record_infra_failure("astra", "QUOTA_EXHAUSTED", "429")
    assert path.read_bytes() == before
    other = engine.VendorHealthRegistry(path, ledger=ledger, cfg=AgentRosterConfig(opus_model="other"))
    assert other.filter_healthy_roles(["opus"])[0] == ["opus"]
    stream = '{"event":"result","result":{"usage":{"output_tokens":42},"retries":2}}'
    assert _cli_usage(subprocess.CompletedProcess([], 0, stream, "")) == {"usage": {"output_tokens": 42}, "retries": 2}


def test_steer_cli_console_and_dashboard(tmp_path, capsys):
    ledger = _projects(tmp_path, "one")
    args = ["--home", str(tmp_path), "--scratch", str(tmp_path / "scratch")]
    assert main(args + ["steer", "one", "--pause"]) == 0
    assert json.loads(capsys.readouterr().out)["controls"]["paused"]
    session = FoundryConsoleSession(ledger, tmp_path, tmp_path / "scratch")
    session.handle_line('/steer one --guidance "Use the bound"')
    ledger.queue_directive("one", "Explain Lemma A")
    snapshot = build_dashboard_snapshot(ledger, tmp_path, tmp_path / "scratch")
    assert snapshot["projects"][0]["pending_directives"][0]["status"] == "RECEIVED"
    for view in (format_progress_report(snapshot), render_tui_frame(snapshot, color=False)):
        assert "PAUSED" in view and "Use the bound" in view and "Explain Lemma A" in view

@pytest.mark.parametrize("interrupt", ["quota", "pause"])
def test_no_promotion_when_verification_interrupted(tmp_path, interrupt):
    ledger = _projects(tmp_path, "one")
    ledger.queue_directive("one", "Clarify the proof.")

    def execute(vendor, prompt, wt):
        main = wt / "paper/main.tex"
        main.write_text(main.read_text().replace("short", "concise"))
        return GateResult(vendor, "PASS", evidence={"output": "{}"})

    judges = []

    def judge(vendor, prompt, sandbox):
        judges.append(vendor)
        if interrupt == "quota" and vendor == "opus":
            return GateResult(vendor, "FAIL", summary="429 quota exhausted")
        if len(judges) == 2:
            ledger.steer("one", "pause")
        ver_b = prompt.split("\n<UNTRUSTED_VERSION_B>\n", 1)[1].split("\n</UNTRUSTED_VERSION_B>", 1)[0]
        winner = "B" if "concise" in ver_b else "A"
        return GateResult(vendor, "PASS", evidence={"output": json.dumps({"winner": winner, "status": "APPROVE"})})

    step = engine.execute_single_closed_loop_step(
        ledger, "one", executor_invoke_fn=execute, agent_invoke_fn=judge,
        available_roles_override=["astra", "carbon", "opus"])
    assert judges == ["carbon", "opus"] and not step["promoted"]
    assert step["work_state"] == ("PAUSED" if interrupt == "pause" else "WAITING_QUOTA_RECOVERY")
    project = ledger.list_projects()[0]
    assert project["autopilot"]["promotions_count"] == 0
    assert next(d for d in project["directives"] if d["kind"] == "task")["status"] == "EFFECTIVE"


@pytest.mark.parametrize("failure", ["401", "malformed", "invalid ballot", "unavailable"])
def test_duel_requires_distinct_valid_judges(tmp_path, failure):
    ledger = _projects(tmp_path, "one")
    ledger.queue_directive("one", "Clarify the proof.")

    def execute(vendor, prompt, wt):
        main = wt / "paper/main.tex"
        main.write_text(main.read_text().replace("short", "concise"))
        return GateResult(vendor, "PASS", evidence={"output": "{}"})

    def judge(vendor, prompt, sandbox):
        if vendor == "opus":
            if failure == "401":
                return GateResult(vendor, "FAIL", summary="401 Unauthorized")
            if failure == "unavailable":
                return GateResult(vendor, "UNAVAILABLE")
            output = "{" if failure == "malformed" else '{"status":"APPROVE"}'
        else:
            ver_b = prompt.split("\n<UNTRUSTED_VERSION_B>\n", 1)[1].split("\n</UNTRUSTED_VERSION_B>", 1)[0]
            winner = "B" if "concise" in ver_b else "A"
            output = json.dumps({"winner": winner, "status": "APPROVE"})
        return GateResult(vendor, "PASS", evidence={"output": output})

    step = engine.execute_single_closed_loop_step(
        ledger, "one", executor_invoke_fn=execute, agent_invoke_fn=judge,
        available_roles_override=["astra", "carbon", "opus"])
    assert not step["promoted"] and (step.get("config_blocked") or step.get("infra_deferred"))
    assert [r["vendor"] for r in _usage(ledger) if r["role"] == "blind_judge"] == ["carbon", "opus"]
    project = ledger.list_projects()[0]
    assert project["autopilot"]["no_improve_streak"] == 0
    assert ledger.next_open_backlog_item("one")["attempt_count"] == 0


def test_config_reprobe_and_reset_preserve_quota(tmp_path, monkeypatch):
    ledger = _projects(tmp_path, "one", "two")
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now)
    monkeypatch.setenv("ARSENAL_CONFIG_REPROBE_SEC", "60")
    registry = engine.VendorHealthRegistry(tmp_path / "one/vendor_health.json", ledger=ledger)
    registry.invoke("one", "opus", "planner", "", tmp_path, lambda *_: GateResult("opus", "UNAVAILABLE"))
    other = engine.VendorHealthRegistry(tmp_path / "two/vendor_health.json", ledger=_open(tmp_path))
    assert other.config_blocked_roles(["opus"]) == ["opus"]
    now += 61
    assert other.filter_healthy_roles(["opus"])[0] == ["opus"]
    assert not other.config_blocked_roles(["opus"])
    until = other.record_infra_failure("opus", "QUOTA_EXHAUSTED", "429", base_cooldown_sec=300)
    registry.record_config_blocked("opus", "401")
    assert other.config_blocked_roles(["opus"]) == ["opus"]
    assert main(["--home", str(tmp_path), "--scratch", str(tmp_path), "steer", "--reset-vendor", "opus"]) == 0
    assert not other.config_blocked_roles(["opus"])
    assert other.filter_healthy_roles(["opus"]) == ([], until - now)
    assert other.filter_healthy_roles(["opus"], now=until)[0] == ["opus"]


def test_pause_at_dispatch_releases_reservation(tmp_path, monkeypatch):
    ledger = _projects(tmp_path, "one")
    registry = engine.VendorHealthRegistry(tmp_path / "vendor_health.json", ledger=ledger)
    assert ledger.reserve_project_budget("one", add_agent_calls=1)["allowed"]
    read = ledger.effective_controls

    def pause_after_read(pid):
        controls = read(pid)
        if not controls["paused"]:
            _open(tmp_path).steer(pid, "pause")
        return controls

    monkeypatch.setattr(ledger, "effective_controls", pause_after_read)
    with pytest.raises(engine.ProjectPaused):
        registry.invoke("one", "opus", "planner", "", tmp_path, lambda *_: pytest.fail("paid call"), reserved=True)
    assert not _usage(ledger)
    assert ledger.list_projects()[0]["autopilot"]["agent_calls_used"] == 0


def test_coordinated_negation_in_backlog(tmp_path):
    ledger = _projects(tmp_path, "one")
    messages = ["Avoid simulations and recomputing metrics.", "Do not run experiments and ablations",
                "Skip plots, simulations, or recomputing metrics.", "Don't run experiments or recompute metrics."]
    for message in messages:
        ledger.queue_directive("one", message)
    engine.refresh_project_backlog_from_incumbent(ledger, "one", tmp_path / "one", "JASA")
    project = ledger.list_projects()[0]
    actions = {b["item_id"]: b["action_type"] for b in project["backlog"]}
    assert [actions[d["backlog_item_id"]] for d in project["directives"]] == ["REVISE_PROSE_CLAIM"] * len(messages)
    for join in (" but ", ", instead ", ". ", " and focus on "):
        assert directive_action("Avoid plots" + join + "run simulations.") == "DESIGN_RUN_EXPERIMENT"


def test_legacy_cooldowns_merge_by_maximum(tmp_path):
    ledger = _open(tmp_path)
    now = time.time()
    for i, seconds in enumerate((60, 600, 120)):
        path = tmp_path / f"hint-{i}.json"
        path.write_text(json.dumps({"opus": {"cooldown_until": now + seconds}}))
        registry = engine.VendorHealthRegistry(path, ledger=ledger)
    assert registry.filter_healthy_roles(["opus"], now=now) == ([], 600)


def test_focused_chat_respects_pause_and_records_project(tmp_path, monkeypatch):
    ledger = _projects(tmp_path, "one")
    session = FoundryConsoleSession(ledger, tmp_path, tmp_path / "scratch", lead_agent="opus")
    session.probed_agents = {"opus": {"installed": True}}
    calls = []
    monkeypatch.setattr("paper_arsenal.console.repl.invoke_headless_vendor_agent",
                        lambda *a, **kw: calls.append(a[0]) or GateResult("opus", "PASS", evidence={"output": "ok"}))
    ledger.steer("one", "pause")
    assert "paused" in session.handle_line("Status?")[1].lower()
    assert not calls and not _usage(ledger)
    ledger.steer("one", "resume")
    assert session.handle_line("Status?")[1] == "ok"
    assert [r["project_id"] for r in _usage(ledger)] == ["one"]


def test_conflicting_guidance_rejected_without_supersession(tmp_path):
    ledger = _projects(tmp_path, "one")
    ledger.steer("one", "guidance", "Preserve compactness.")
    session = FoundryConsoleSession(ledger, tmp_path, tmp_path / "scratch")
    reply = json.loads(session.handle_line('/steer one --guidance "Change the theorem statement."')[1])
    rejected, previous = ledger.list_projects()[0]["directives"]
    assert rejected["status"] == reply["status"] == "REJECTED"
    assert "T0" in rejected["reason"] == reply["reason"]
    assert previous["status"] == "EFFECTIVE"
    assert reply["controls"]["guidance"] == "Preserve compactness."


def test_standalone_registry_persists_health(tmp_path):
    path = tmp_path / "state/vendor_health.json"
    engine.VendorHealthRegistry(path).record_infra_failure("opus", "QUOTA_EXHAUSTED", "429", now=100)
    registry = engine.VendorHealthRegistry(path)
    assert registry.filter_healthy_roles(["opus"], now=110) == ([], 110)
    registry.record_success("opus")
    assert engine.VendorHealthRegistry(path).filter_healthy_roles(["opus"], now=110)[0] == ["opus"]
