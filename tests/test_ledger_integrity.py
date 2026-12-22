"""Transaction and replay regressions for ledger ownership, promotion and accounting."""

from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import time
from types import SimpleNamespace

import pytest

from paper_arsenal.autopilot.engine import (
    ClosedLoopBudget,
    _authoritative_reload_after_concurrent,
    _find_active_slurm_for_item,
    _reconcile_outstanding_slurm_intents,
    _resolve_persisted_slurm_job_name,
    execute_single_closed_loop_step,
    harvest_completed_slurm_experiments,
    poll_project_slurm_jobs,
    run_continuous_autonomous_team,
)
from paper_arsenal.gates import GateResult
from paper_arsenal.ledger.store import FoundryLedger


@pytest.fixture
def ledger(tmp_path: Path) -> FoundryLedger:
    db = FoundryLedger(tmp_path / "ledger.sqlite", tmp_path / "events")
    db.register_project("p", "Project", "existing_draft", "JASA", "stats", tmp_path)
    return db


def _item(ledger, name="trial"):
    return ledger.enqueue_backlog_item(
        project_id="p", fingerprint=name, tier=1,
        action_type="DESIGN_RUN_EXPERIMENT", problem_statement=name,
    )["item_id"]


def _snapshot(ledger):
    with closing(ledger._connect()) as conn:
        return list(conn.iterdump())


def _experiment(ledger, bid, eid="e", key="", status="PREREGISTERED", hours=1):
    ledger.record_preregistered_experiment(
        project_id="p", exp_id=eid, backlog_item_id=bid, base_epoch_id="base",
        manifest={"gpus": 1, "hours": hours}, execution_mode="slurm",
        slurm_job_key=key, status=status,
    )


def _reserve(ledger, bid, *, exclusive=False, lease=0, hours=1):
    return ledger.reserve_and_record_slurm_intent(
        project_id="p", exp_id="e", job_key="p:e", backlog_item_id=bid,
        base_epoch_id="base", manifest={"gpus": 1, "hours": 1},
        script_path="job.sh", epoch_id="trial", add_gpu_hours=hours, dispatch_lease_sec=lease,
        max_agent_calls=10, max_gpu_hours=10,
        enforce_single_inflight_per_item=exclusive,
    )


def test_reconcile_rejects_foreign_default_job(ledger, tmp_path):
    bid = _item(ledger)
    _experiment(ledger, bid, key="p:alternate")
    ledger.upsert_slurm_job("p:e", "p", "job.sh", "RUNNING", "12", backlog_item_id=_item(ledger, "other"))
    before = _snapshot(ledger)
    result = _reconcile_outstanding_slurm_intents(
        ledger=ledger, project_id="p", item_id_str=bid, inc_epoch_id="base", trial_dir=tmp_path,
    )
    assert result["ownership_conflict"] and result["stale_ignored"]
    assert _snapshot(ledger) == before


@pytest.mark.parametrize("conflict", ["binding", "job", "request", "repair", "reverse", "default", "missing"])
def test_transition_checks_reciprocal_ownership(ledger, conflict):
    bid, other = _item(ledger), _item(ledger, "other")
    _experiment(ledger, bid, key="p:alternate" if conflict in {"binding", "default"} else "")
    key = "p:alternate" if conflict == "default" else "p:e"
    if conflict == "reverse":
        _experiment(ledger, other, eid="other", key="p:e")
    if conflict == "default":
        ledger.upsert_slurm_job("p:e", "p", "default.sh", "RUNNING", "11", backlog_item_id=bid)
    ledger.upsert_slurm_job(key, "p", "job.sh", "RUNNING", "12", backlog_item_id=other if conflict == "job" else bid)
    if conflict == "missing":
        with closing(ledger._connect()) as conn:
            conn.execute("DELETE FROM research_backlog WHERE item_id = ?", (bid,))
    before = _snapshot(ledger)
    result = ledger.transition_slurm_intent_and_release_gpu(
        "p", exp_id="e", job_key=key, new_job_state="RUNNING", new_exp_status="RUNNING",
        ensure_exp_record={"backlog_item_id": other if conflict == "repair" else bid},
        in_flight_backlog_item_id=other if conflict == "request" else bid,
        autopilot_work_state="WAITING_SLURM",
    )
    assert result["stale_ignored"] and result["ownership_conflict"]
    assert _snapshot(ledger) == before


@pytest.mark.parametrize("padding", [" ", "\t\n", "\u2003\r"])
def test_active_replay_canonicalizes_before_harvest(ledger, padding):
    bid = _item(ledger)
    _experiment(ledger, bid, padding + "e" + padding, padding + "p:e", "RUNNING")
    ledger.upsert_slurm_job("p:e" + padding, "p", "job.sh", "RUNNING", "12", "trial", backlog_item_id=bid)
    result = _reserve(ledger, bid)
    assert result["allowed"] and result["idempotent_replay"] and result["existing_slurm_job_id"] == "12"
    assert result["gpu_hours_reserved"] == 0
    ledger.upsert_slurm_job("p:e", "p", "job.sh", "COMPLETED", "12", "trial")
    harvested = ledger.atomic_harvest_slurm_experiment(
        project_id="p", exp_id="e", new_exp_status="COMPLETED", resolved=True, epoch_id="trial",
    )
    assert harvested["claimed"] and harvested["backlog_applied"]
    project = ledger.list_projects()[0]
    assert [j["job_key"] for j in project["slurm_jobs"]] == ["p:e"]
    assert [(e["exp_id"], e["slurm_job_key"]) for e in project["experiments"]] == [("e", "p:e")]


def test_reservation_strips_whitespace_on_write(ledger):
    bid = _item(ledger)
    _experiment(ledger, bid, "\te\n")
    assert _reserve(ledger, bid)["exclusive_claim"]
    assert [e["exp_id"] for e in ledger.list_projects()[0]["experiments"]] == ["e"]


@pytest.fixture
def v5(ledger, tmp_path):
    """Build an independent database with only the v5 tables and their original constraints."""
    path = tmp_path / ".foundry" / "state" / "ledger.sqlite"
    path.parent.mkdir(parents=True)
    tables = (
        "schema_meta event_chain ingested_spool_files projects hypotheses sealed_holdouts "
        "blind_audit_seals directives project_autopilot_meta project_checklists slurm_jobs "
        "candidate_epochs seen_content_hashes research_backlog preregistered_experiments"
    )
    with closing(ledger._connect()) as source, closing(sqlite3.connect(path)) as db:
        for name in tables.split():
            db.execute(source.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()[0])
        db.execute("INSERT INTO schema_meta VALUES ('schema_version', '5')")
        db.commit()
    ledger.db_path = path
    ledger.register_project("p", "Project", "existing_draft", "JASA", "stats", tmp_path)
    return ledger


def _reopen(db):
    return FoundryLedger(db.db_path, db.events_dir)


def test_v5_clean_upgrade(v5):
    _experiment(v5, _item(v5), status="FAILED")
    before = v5.list_projects()
    db = _reopen(v5)
    assert db.list_projects() == before
    with closing(db._connect()) as conn:
        assert conn.execute("SELECT value FROM schema_meta WHERE key='schema_version'").fetchone()[0] == "6"
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert "promotion_receipts" in tables
    assert _snapshot(db) == _snapshot(_reopen(db))


@pytest.fixture
def v4(v5):
    """Two accepted submissions survived a crash before either failure was harvested."""
    bid = _item(v5)
    v5.record_backlog_attempt(bid, resolved=False, in_flight_slurm=True, count_attempt=False)
    for eid, jid in (("a", "101"), ("b", "102")):
        _experiment(v5, bid, eid, status="RUNNING")
        v5.upsert_slurm_job(f"p:{eid}", "p", "job.sh", "FAILED", jid, exit_code="1:0")
    with closing(v5._connect()) as conn:
        conn.execute("UPDATE schema_meta SET value='4' WHERE key='schema_version'")
        for table, columns in (
            ("preregistered_experiments", "harvested_by_backlog gpu_hours_charged local_claim_token local_lease_until local_owner_pid"),
            ("slurm_jobs", "reserved_gpu_hours gpu_released gpu_provenance_recorded backlog_item_id manifest_json dispatch_token dispatch_lease_until"),
        ):
            for column in columns.split():
                conn.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
    return v5


@pytest.mark.parametrize("newest", ["a", "b"])
def test_r1_v4_competing_failures_share_one_attempt(v4, tmp_path, newest):
    with closing(v4._connect()) as conn:
        conn.execute("UPDATE preregistered_experiments SET created_at = (exp_id = ?)", (newest,))
    db = _reopen(v4)
    with closing(db._connect()) as conn:
        conn.execute("""CREATE TRIGGER interrupt_harvest BEFORE UPDATE ON preregistered_experiments
                        WHEN NEW.status = 'SUPERSEDED' BEGIN SELECT RAISE(ABORT, 'interrupted'); END""")
    before = _snapshot(db)
    with pytest.raises(sqlite3.IntegrityError, match="interrupted"):
        harvest_completed_slurm_experiments(db, "p", tmp_path)
    assert _snapshot(db) == before
    with closing(db._connect()) as conn:
        conn.execute("DROP TRIGGER interrupt_harvest")
    harvest_completed_slurm_experiments(db, "p", tmp_path)
    after = _snapshot(db)
    harvest_completed_slurm_experiments(_reopen(db), "p", tmp_path)
    assert _snapshot(db) == after
    project, = db.list_projects()
    item, = project["backlog"]
    assert (item["status"], item["attempt_count"]) == ("OPEN_RETRY", 1)
    assert len(json.loads(item["hold_history_json"])) == 1
    assert {e["exp_id"]: (e["status"], e["harvested_by_backlog"]) for e in project["experiments"]} == {
        "a": ("FAILED", 1), "b": ("SUPERSEDED", 1),
    }


def test_r2_v5_colon_project_dispatches_and_harvests(v5, tmp_path, monkeypatch):
    pid = "study:pilot"
    workspace = tmp_path / "pilot"
    (workspace / "paper").mkdir(parents=True)
    (workspace / "paper/main.tex").write_text(r"\section{Methods} A pilot study.", encoding="utf-8")
    v5.register_project(pid, "Pilot", "existing_draft", "JASA", "stats", workspace)
    db = _reopen(v5)
    item = db.enqueue_backlog_item(project_id=pid, fingerprint="pilot", tier=0, ev_score=100,
                                   action_type="DESIGN_RUN_EXPERIMENT", problem_statement="Estimate coverage.")
    spec = {
        "preregistration": {"hypothesis": "Nominal coverage", "estimand": "Coverage"},
        "execution_mode": "slurm", "gpus": 1, "hours": 1,
        "script_code": "import random\nrandom.seed(7)\nprint(random.random())\n",
    }
    which, run = shutil.which, subprocess.run
    submissions = []

    def submit(cmd, *args, **kwargs):
        if cmd[0] != "sbatch":
            return run(cmd, *args, **kwargs)
        submissions.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "1234\n", "")

    def compute(job, script, output, manifest):
        output.write_bytes(b'{"coverage": 0.95}')
        output.with_suffix(".json.verified").write_text(hashlib.sha256(output.read_bytes()).hexdigest(), encoding="ascii")

    monkeypatch.setattr(shutil, "which", lambda name: "sbatch" if name == "sbatch" else which(name))
    monkeypatch.setattr(subprocess, "run", submit)
    dispatched = execute_single_closed_loop_step(
        db, pid, budget=ClosedLoopBudget(slurm_adapter=compute), available_roles_override=["astra", "carbon"],
        agent_invoke_fn=lambda *_: GateResult("judge", "PASS", "ok", evidence={"output": '{"approved":true}'}),
        executor_invoke_fn=lambda *_: GateResult("executor", "PASS", "ok", evidence={"output": json.dumps(spec)}),
    )
    assert len(submissions) == 1 and dispatched["slurm_job_id"] == "1234", dispatched
    project = next(p for p in db.list_projects() if p["project_id"] == pid)
    job, = project["slurm_jobs"]
    assert job["job_key"] == f"{pid}:{dispatched['exp_id']}"
    db.upsert_slurm_job(job["job_key"], pid, job["script_path"], "COMPLETED")
    incumbent = workspace / ".foundry/candidates/epoch_000_v0/worktree"
    assert harvest_completed_slurm_experiments(db, pid, incumbent) == [
        {"exp_id": dispatched["exp_id"], "status": "COMPLETED_VERIFIED"}
    ]
    project = next(p for p in db.list_projects() if p["project_id"] == pid)
    assert next(b for b in project["backlog"] if b["item_id"] == item["item_id"])["status"] == "RESOLVED"


def test_colon_project_default_binding_uses_the_whole_prefix(ledger, tmp_path):
    pid = "study:pilot"
    ledger.register_project(pid, "Pilot", "existing_draft", "JASA", "stats", tmp_path)
    bid = ledger.enqueue_backlog_item(project_id=pid, fingerprint="run", tier=1,
                                      action_type="DESIGN_RUN_EXPERIMENT", problem_statement="Run trial.")["item_id"]
    ledger.record_preregistered_experiment(
        project_id=pid, exp_id="run:1", backlog_item_id=bid, base_epoch_id="base",
        manifest={}, execution_mode="slurm",
    )
    key = "study:pilot:run:1"
    ledger.upsert_slurm_job(key, pid, "job.sh", "INTENT_RECORDED", backlog_item_id=bid)
    assert ledger.transition_slurm_intent_and_release_gpu(
        pid, job_key=key, exp_id="other", new_job_state="RUNNING",
    )["ownership_conflict"]
    ledger.transition_slurm_intent_and_release_gpu(
        pid, job_key=key, new_job_state="RUNNING", new_exp_status="RUNNING", slurm_job_id="12",
    )
    project = next(p for p in ledger.list_projects() if p["project_id"] == pid)
    assert project["experiments"][0]["slurm_job_key"] == key


def test_r3_v5_distinct_registrations_remain_independent(v5, tmp_path, capsys):
    from arsenal.cli import main

    v5.register_project("paper", "Clean", "existing_draft", "JASA", "stats", tmp_path)
    with closing(v5._connect()) as conn:
        conn.execute("UPDATE projects SET project_id='paper ' WHERE project_id='p'")
        rowid, = conn.execute("SELECT rowid FROM projects WHERE project_id='paper '").fetchone()
    db = _reopen(v5)
    before = _snapshot(db)
    assert main(["--home", str(tmp_path), "--scratch", str(tmp_path), "doctor"]) == 0
    warnings = json.loads(capsys.readouterr().out)["warnings"]
    assert f"WARNING: non-canonical identifier in projects rowid={rowid}, project_id='paper '" in warnings
    assert _snapshot(db) == before
    for pid, hours in (("paper ", 1), ("paper", 2)):
        db.upsert_autopilot_meta(pid, work_state="ACTIVE_ITERATING")
        assert db.reserve_project_budget(pid, add_gpu_hours=hours)["allowed"]
    projects = {p["project_id"]: p["autopilot"] for p in _reopen(db).list_projects()}
    assert {pid: meta["gpu_hours_reserved"] for pid, meta in projects.items()} == {"paper ": 1, "paper": 2}
    assert all(meta["work_state"] == "ACTIVE_ITERATING" for meta in projects.values())


def test_r4_v5_padded_playbook_preserves_harvested_gpu_work(v5):
    bid = _item(v5)
    _experiment(v5, bid, key="p:e", status="COMPLETED_VERIFIED")
    v5.upsert_slurm_job("p:e", "p", "job.sh", "COMPLETED", "12", reserved_gpu_hours=1, backlog_item_id=bid)
    v5.reserve_project_budget("p", add_gpu_hours=1)
    v5.record_backlog_attempt(bid, resolved=True, epoch_id="trial")
    with closing(v5._connect()) as conn:
        conn.execute("UPDATE projects SET playbook='stats '")
        conn.execute("UPDATE preregistered_experiments SET harvested_by_backlog=1, gpu_hours_charged=1")
    before = v5.list_projects()
    db = _reopen(v5)
    assert db.list_projects() == before
    assert db.reserve_project_budget("p", add_gpu_hours=1)["gpu_hours_reserved"] == 2
    db.upsert_autopilot_meta("p", work_state="ACTIVE_ITERATING")
    assert _reopen(db).list_projects()[0]["autopilot"]["work_state"] == "ACTIVE_ITERATING"


def test_n01_padded_writes_enforce_frozen_manifest(ledger):
    bid = _item(ledger)
    _experiment(ledger, bid, "\te\u2003")
    before = _snapshot(ledger)
    with pytest.raises(RuntimeError):
        _experiment(ledger, bid, "e", hours=2)
    assert _snapshot(ledger) == before


def test_n02_padded_abort_excludes_own_legacy_demand(ledger):
    bid = _item(ledger)
    ledger.reserve_project_budget("p", add_gpu_hours=2)
    _experiment(ledger, bid, key="p:e", status="INTENT_RECORDED", hours=2)
    ledger.upsert_slurm_job("\tp:e ", "p", "job.sh", "INTENT_RECORDED", backlog_item_id=bid,
                            manifest_json='{"gpus":1,"hours":2}')
    result = ledger.transition_slurm_intent_and_release_gpu("p", job_key="p:e")
    assert result["released_gpu_hours"] == 2 and result["gpu_hours_reserved"] == 0
    assert not ledger.transition_slurm_intent_and_release_gpu("p", exp_id="e")["released"]


@pytest.mark.parametrize("conflict", ["binding", "reverse", "owner", "missing", "project", "mode"])
def test_n03_confirmed_absence_rechecks_ownership(ledger, tmp_path, conflict):
    bid, other = _item(ledger), _item(ledger, "other")
    ledger.reserve_project_budget("p", add_gpu_hours=1)
    ledger.record_preregistered_experiment(
        project_id="p", exp_id="e", backlog_item_id=bid, base_epoch_id="base", manifest={},
        execution_mode="local_cpu" if conflict == "mode" else "slurm", status="RUNNING",
        slurm_job_key="p:other" if conflict == "binding" else "p:e",
    )
    if conflict == "reverse":
        _experiment(ledger, other, "other", "p:e")
    if conflict == "project":
        ledger.register_project("q", "Other", "existing_draft", "JASA", "stats", tmp_path)
    ledger.upsert_slurm_job("p:e", "q" if conflict == "project" else "p", "job.sh", "RUNNING",
                            backlog_item_id=other if conflict == "owner" else bid, reserved_gpu_hours=1)
    if conflict == "missing":
        with closing(ledger._connect()) as conn:
            conn.execute("DELETE FROM research_backlog WHERE item_id = ?", (bid,))
    before = _snapshot(ledger)
    result = ledger.cleanup_confirmed_absent_missing_id_slurm("p", exp_id="e", job_key="p:e")
    assert not result["cleaned"] and result["ownership_conflict"] and not result["released"]
    assert _snapshot(ledger) == before


def test_n03_engine_defers_conflicting_absence(ledger, monkeypatch, tmp_path):
    bid = _item(ledger)
    _experiment(ledger, bid, key="p:e", status="RUNNING")
    ledger.upsert_slurm_job("p:e", "p", "job.sh", "RUNNING", backlog_item_id=_item(ledger, "other"))
    monkeypatch.setattr("paper_arsenal.autopilot.engine._lookup_slurm_job", lambda name, *_: ("CONFIRMED_ABSENT", ""))
    before = _snapshot(ledger)
    result = _reconcile_outstanding_slurm_intents(
        ledger=ledger, project_id="p", item_id_str=bid, inc_epoch_id="base", trial_dir=tmp_path,
    )
    assert result["ownership_conflict"] and result["stale_ignored"]
    assert poll_project_slurm_jobs(ledger, "p")["active_jobs"] == 1
    assert _snapshot(ledger) == before


def test_n03_absence_reuses_padded_job_and_refunds_once(ledger):
    bid = _item(ledger)
    ledger.reserve_project_budget("p", add_gpu_hours=1)
    _experiment(ledger, bid, key="p:e", status="RUNNING")
    ledger.upsert_slurm_job("\tp:e ", "p", "job.sh", "RUNNING", backlog_item_id=bid, reserved_gpu_hours=1)
    result = ledger.cleanup_confirmed_absent_missing_id_slurm("p", job_key="p:e", exp_id="e")
    assert result["cleaned"] and result["released_gpu_hours"] == 1
    project = ledger.list_projects()[0]
    job, = project["slurm_jobs"]
    assert job["job_key"] == "p:e" and job["state"] == "SUBMISSION_ABORTED"
    assert project["backlog"][0]["status"] == "OPEN_RETRY"
    before = _snapshot(ledger)
    assert not ledger.cleanup_confirmed_absent_missing_id_slurm("p", job_key=" p:e", exp_id=" e")["released"]
    assert _snapshot(ledger) == before


def test_n04_tab_padded_mode_blocks_competing_local_claim(ledger):
    bid = _item(ledger)
    ledger.record_preregistered_experiment(
        project_id="p", exp_id="e", backlog_item_id=bid, base_epoch_id="base",
        manifest={}, execution_mode="\tSlUrM\n", status="\u2003running ",
    )
    result = ledger.claim_local_experiment_execution(
        project_id="p", exp_id="local", backlog_item_id=bid, base_epoch_id="base", manifest={},
    )
    assert not result["allowed"] and result["concurrent_inflight"]


def test_n05_padded_owner_and_epoch_survive_harvest(ledger):
    bid = _item(ledger)
    _experiment(ledger, "\t" + bid, key=" p:e", status=" running ")
    ledger.upsert_slurm_job("p:e\n", "p", "job.sh", " completed\t", " 12", " trial", backlog_item_id=bid)
    result = ledger.atomic_harvest_slurm_experiment(
        project_id="p", exp_id="e", epoch_id="trial", new_exp_status=" completed\n", resolved=True,
    )
    assert result["claimed"] and result["backlog_applied"]
    project = ledger.list_projects()[0]
    assert project["backlog"][0]["resolution_epoch_id"] == "trial"
    assert project["slurm_jobs"][0]["slurm_job_id"] == "12"


@pytest.mark.parametrize("foreign,mode", [(True, "slurm"), (False, "local_cpu")])
@pytest.mark.parametrize("key", ["p:e", "custom"])
def test_n06_job_only_inference_ignores_unrelated_experiments(ledger, tmp_path, foreign, mode, key):
    bid = _item(ledger)
    ledger.register_project("q", "Other", "existing_draft", "JASA", "stats", tmp_path)
    ledger.record_preregistered_experiment(
        project_id="q" if foreign else "p", exp_id="e", backlog_item_id="unrelated", base_epoch_id="base",
        manifest={}, execution_mode=mode, slurm_job_key=key if key == "custom" else "",
    )
    if key == "custom":
        _experiment(ledger, bid, "linked", key, "INTENT_RECORDED")
    ledger.upsert_slurm_job(key, "p", "job.sh", "INTENT_RECORDED", backlog_item_id=bid)
    result = ledger.transition_slurm_intent_and_release_gpu("p", job_key=key, new_job_state="RUNNING")
    assert not result.get("stale_ignored")
    projects = {p["project_id"]: p for p in ledger.list_projects()}
    assert projects["p"]["slurm_jobs"][0]["state"] == "RUNNING"
    states = {e["exp_id"]: e["status"] for p in projects.values() for e in p["experiments"]}
    assert states["e"] == "PREREGISTERED"
    if key == "custom":
        assert states["linked"] == "RUNNING"
    before = _snapshot(ledger)
    explicit = ledger.transition_slurm_intent_and_release_gpu("p", job_key=key, exp_id="e", new_job_state="RUNNING")
    assert explicit["ownership_conflict"] and _snapshot(ledger) == before


def test_n07_local_claim_and_promotion_share_canonical_epoch(ledger):
    bid = _item(ledger)
    ledger.seed_or_get_incumbent_pointer("p", "\tbase", "old", "seed")
    claim = ledger.claim_local_experiment_execution(
        project_id="p", exp_id=" e\n", backlog_item_id=bid, base_epoch_id="base\t", manifest={},
    )
    result = ledger.atomic_promote_and_finalize_local_experiment(
        project_id="p", exp_id="e", claim_token=claim["claim_token"], trial_epoch_id="\ttrial ",
        expected_parent_epoch_id="base", trial_content_sha256="new", worktree_dir="trial",
        backlog_item_id=bid, action_type="DESIGN_RUN_EXPERIMENT", author_model="model",
        reason="Improved", new_exp_status="completed",
    )
    assert result["promoted"] and result["finalized"]
    project = ledger.list_projects()[0]
    assert project["autopilot"]["incumbent_epoch_id"] == project["backlog"][0]["resolution_epoch_id"] == "trial"
    assert {e["epoch_id"] for e in project["epochs"]} == {"base", "trial"}


def test_n08_seed_cannot_adopt_fenced_trial(ledger):
    ledger.upsert_autopilot_meta("p")
    promote, args = _promotion(ledger, False, "epoch_000_v0")
    assert promote(**args)["fenced_out"]
    before = _snapshot(ledger)
    with pytest.raises(RuntimeError):
        ledger.seed_or_get_incumbent_pointer("p", "epoch_000_v0", "seed-hash", "seed-dir")
    assert _snapshot(ledger) == before


def test_existing_seed_restores_its_persisted_content_and_worktree(ledger):
    original = ledger.seed_or_get_incumbent_pointer("p", "base", "old", "seed")
    with closing(ledger._connect()) as conn:
        conn.execute("DELETE FROM project_autopilot_meta")
    restored = ledger.seed_or_get_incumbent_pointer("p", "base", "different", "elsewhere")
    assert restored == original
    assert ledger.list_projects()[0]["autopilot"]["incumbent_content_sha256"] == "old"


def test_reservation_uses_indexed_lookups(ledger, monkeypatch):
    bid = _item(ledger)
    statements = []
    connect = ledger._connect

    def trace_connection():
        conn = connect()
        conn.set_trace_callback(statements.append)
        return conn

    monkeypatch.setattr(ledger, "_connect", trace_connection)
    assert _reserve(ledger, bid, exclusive=True)["exclusive_claim"]
    queries = [sql for sql in statements if sql.lstrip().upper().startswith("SELECT")]
    reverse = [sql for sql in queries if "WHERE slurm_job_key =" in sql and "exp_id !=" in sql]
    assert reverse
    assert any("FROM slurm_jobs" in sql for sql in queries)
    with closing(connect()) as conn:
        for sql in queries:
            plan = [row["detail"] for row in conn.execute("EXPLAIN QUERY PLAN " + sql)]
            if sql in reverse:
                assert any("experiments_by_job" in step and "slurm_job_key=?" in step for step in plan), plan
            assert all("SCAN" not in step for step in plan), (sql, plan)
            assert any("SEARCH" in step and "INDEX" in step for step in plan), (sql, plan)


@pytest.mark.parametrize("kind", ["experiment", "job"])
@pytest.mark.parametrize("padding", [" ", "\t\n"])
@pytest.mark.parametrize("padded_first", [False, True])
def test_canonical_writes_reuse_one_identity(ledger, kind, padding, padded_first):
    bid = _item(ledger)
    for prefix in ([padding, ""] if padded_first else ["", padding]):
        if kind == "experiment":
            _experiment(ledger, bid, prefix + "e")
        else:
            ledger.upsert_slurm_job(prefix + "p:e", "p", "job.sh", "RUNNING", "12", backlog_item_id=bid)
    result = _reserve(ledger, bid)
    assert result["allowed"]
    project = ledger.list_projects()[0]
    assert [row["exp_id"] for row in project["experiments"]] == ["e"]
    assert [row["job_key"] for row in project["slurm_jobs"]] == ["p:e"]


@pytest.mark.parametrize("job_manifest,exp_hours,expected", [
    ('{"gpus":1,"hours":1}', 5, 0),
    ('{"gpus":1,"hours":1}', "bad", 0),
    ('{"gpus":true,"hours":1}', 1, 0),
    ('{"gpus":1,"hours":1}', 1, 4),
])
def test_refund_protects_competing_live_reservation(ledger, job_manifest, exp_hours, expected):
    ledger.upsert_autopilot_meta("p")
    ledger.reserve_project_budget("p", add_gpu_hours=5)
    bid = _item(ledger)
    _experiment(ledger, bid, status="INTENT_RECORDED", hours=4)
    other = _item(ledger, "other")
    _experiment(ledger, other, "other", "p:other", "RUNNING", exp_hours)
    ledger.upsert_slurm_job("p:other", "p", "other.sh", "RUNNING", "12",
                            backlog_item_id=other, manifest_json=job_manifest)
    result = ledger.transition_slurm_intent_and_release_gpu("p", exp_id="e")
    assert result["released_gpu_hours"] == expected
    assert ledger.list_projects()[0]["autopilot"]["gpu_hours_reserved"] == 5 - expected


@pytest.mark.parametrize("bad", ["{", '{"gpus":false,"hours":2}', '{"gpus":1}'])
def test_malformed_job_manifest_blocks_refund(ledger, bad):
    ledger.upsert_autopilot_meta("p")
    ledger.reserve_project_budget("p", add_gpu_hours=2)
    bid = _item(ledger)
    _experiment(ledger, bid, status="INTENT_RECORDED", hours=2)
    ledger.upsert_slurm_job("p:e", "p", "job.sh", "INTENT_RECORDED", backlog_item_id=bid, manifest_json=bad)
    result = ledger.transition_slurm_intent_and_release_gpu("p", exp_id="e", release_gpu_hours=2)
    assert not result["released"] and result["gpu_hours_reserved"] == 2


def _promotion(ledger, local, epoch="trial"):
    bid = _item(ledger, epoch)
    args = dict(
        project_id="p", trial_epoch_id=epoch, expected_parent_epoch_id="base",
        trial_content_sha256="new", worktree_dir="trial", backlog_item_id=bid,
        action_type="DESIGN_RUN_EXPERIMENT" if local else "REVISE_PROSE_CLAIM",
        author_model="model", reason="Improved",
    )
    if local:
        claim = ledger.claim_local_experiment_execution(
            project_id="p", exp_id=epoch, backlog_item_id=bid, base_epoch_id="base", manifest={},
        )
        args.update(exp_id=epoch, claim_token=claim["claim_token"], new_exp_status="COMPLETED", result={"ok": True})
        return ledger.atomic_promote_and_finalize_local_experiment, args
    args.update(promote=True, verdict="PROMOTE", resolve_backlog_on_promote=True)
    return ledger.cas_promote_or_rollback_trial, args


@pytest.mark.parametrize("local", [False, True])
@pytest.mark.parametrize("parent", ["base", ""])
def test_empty_incumbent_fences_promotion(ledger, local, parent):
    ledger.upsert_autopilot_meta("p")
    promote, args = _promotion(ledger, local)
    args["expected_parent_epoch_id"] = parent
    result = promote(**args)
    assert not result["promoted"] and result["fenced_out"] and result["verdict"] == "FENCED_OUT"
    project = ledger.list_projects()[0]
    assert project["autopilot"]["incumbent_epoch_id"] == ""
    assert project["autopilot"]["no_improve_streak"] == project["autopilot"]["promotions_count"] == 0
    assert project["backlog"][0]["attempt_count"] == 0


def test_local_missing_metadata_fences_and_keeps_result(ledger):
    promote, args = _promotion(ledger, True)
    result = promote(**args)
    assert result["finalized"] and result["fenced_out"] and not result["promoted"]
    project = ledger.list_projects()[0]
    assert project["backlog"][0]["status"] == "OPEN_RETRY"
    assert project["backlog"][0]["attempt_count"] == 0
    assert json.loads(project["experiments"][0]["result_json"]) == args["result"]
    assert project["epochs"][0]["verdict"] == "FENCED_OUT"


@pytest.mark.parametrize("local", [False, True])
def test_zero_row_promotion_rolls_back(ledger, local):
    ledger.seed_or_get_incumbent_pointer("p", "base", "old", "seed")
    promote, args = _promotion(ledger, local)
    with closing(ledger._connect()) as conn:
        conn.execute("""CREATE TRIGGER skip_pointer BEFORE UPDATE OF incumbent_epoch_id
                        ON project_autopilot_meta BEGIN SELECT RAISE(IGNORE); END""")
    before = _snapshot(ledger)
    with pytest.raises(RuntimeError):
        promote(**args)
    assert _snapshot(ledger) == before


@pytest.mark.parametrize("local", [False, True])
def test_identical_promotion_replays_immutable_outcome(ledger, local):
    ledger.seed_or_get_incumbent_pointer("p", "base", "old", "seed")
    promote, args = _promotion(ledger, local)
    first = promote(**args)
    assert first["promoted"] and first["verdict"] == "PROMOTED"
    before = _snapshot(ledger)
    assert promote(**args) == first
    assert _snapshot(ledger) == before
    trial = next(e for e in ledger.list_projects()[0]["epochs"] if e["epoch_id"] == args["trial_epoch_id"])
    assert trial["verdict"] == "PROMOTED"
    changed = {"claim_token": "wrong"} if local else {"trial_content_sha256": "different"}
    conflict = promote(**{**args, **changed})
    assert conflict["fenced_out"] and not conflict["promoted"]
    assert _snapshot(ledger) == before


def test_replay_preserves_original_response_after_later_promotion(ledger):
    ledger.seed_or_get_incumbent_pointer("p", "base", "old", "seed")
    promote, args = _promotion(ledger, False)
    original = promote(**args)
    _, later = _promotion(ledger, False, "later")
    later.update(expected_parent_epoch_id="trial", trial_content_sha256="later-content")
    assert promote(**later)["promotions_count"] == 2
    before = _snapshot(ledger)
    assert promote(**args) == original
    assert _snapshot(ledger) == before


@pytest.mark.parametrize("local", [False, True])
def test_epoch_collision_cannot_replace_seed(ledger, local):
    ledger.seed_or_get_incumbent_pointer("p", "base", "old", "seed")
    promote, args = _promotion(ledger, local, "base")
    before = _snapshot(ledger)
    result = promote(**args)
    assert result["fenced_out"] and not result["promoted"]
    assert _snapshot(ledger) == before


def test_budget_seeds_metadata_and_enforces_ceiling(ledger):
    assert ledger.reserve_project_budget("p", add_agent_calls=1, max_agent_calls=1)["allowed"]
    second = ledger.reserve_project_budget("p", add_agent_calls=1, max_agent_calls=1)
    assert not second["allowed"] and second["agent_calls_used"] == 1
    assert ledger.list_projects()[0]["autopilot"]["agent_calls_used"] == 1


def test_zero_row_budget_update_rolls_back_seed(ledger):
    with closing(ledger._connect()) as conn:
        conn.execute("""CREATE TRIGGER skip_budget BEFORE UPDATE OF agent_calls_used
                        ON project_autopilot_meta BEGIN SELECT RAISE(IGNORE); END""")
    before = _snapshot(ledger)
    with pytest.raises(RuntimeError):
        ledger.reserve_project_budget("p", add_agent_calls=1)
    assert _snapshot(ledger) == before


@pytest.mark.parametrize("when", ["first_reload", "before_attempt", "secondary_reload"])
def test_deleted_backlog_returns_missing_without_metadata_write(ledger, monkeypatch, when):
    bid = _item(ledger)
    ledger.upsert_autopilot_meta("p", work_state="ACTIVE_ITERATING")
    ledger.record_backlog_attempt(bid, resolved=False, in_flight_slurm=True, count_attempt=False)
    original = ledger.record_backlog_attempt

    def delete():
        with closing(ledger._connect()) as conn:
            assert conn.execute("DELETE FROM research_backlog WHERE item_id = ?", (bid,)).rowcount == 1

    def attempt(*args, **kwargs):
        if when == "before_attempt":
            delete()
        row = original(*args, **kwargs)
        assert row["stale_ignored"] and row["status"] == "IN_FLIGHT_SLURM"
        if when == "secondary_reload":
            delete()
        return row

    if when == "first_reload":
        delete()
    monkeypatch.setattr(ledger, "record_backlog_attempt", attempt)
    before = ledger.list_projects()[0]["autopilot"]
    result = _authoritative_reload_after_concurrent(ledger, "p", bid)
    assert result["stale_ignored"] and result["backlog_status"] == "MISSING"
    assert result["work_state"] == "ACTIVE_ITERATING" and not result["promoted"]
    assert ledger.list_projects()[0]["autopilot"] == before


@pytest.mark.parametrize("shared", [False, True])
def test_r05_healing_and_harvest_require_reciprocal_owners(ledger, shared):
    bid, other = _item(ledger), _item(ledger, "other")
    _experiment(ledger, bid, key="job")
    if shared:
        _experiment(ledger, other, "other", "job")
    ledger.upsert_slurm_job("job", "p", "job.sh", "COMPLETED", "12", backlog_item_id="" if shared else other)
    before = _snapshot(ledger)
    db = _reopen(ledger)
    assert _snapshot(db) == before
    for exp in db.list_projects()[0]["experiments"]:
        assert not db.atomic_harvest_slurm_experiment(
            project_id="p", exp_id=exp["exp_id"], new_exp_status="COMPLETED_VERIFIED", resolved=True,
        )["claimed"]
    assert _snapshot(db) == before


@pytest.mark.parametrize("source", ["job", "request"])
def test_r06_recover_owner_and_harvest(ledger, source):
    bid = _item(ledger)
    if source == "job":
        ledger.record_backlog_attempt(bid, resolved=False, in_flight_slurm=True, count_attempt=False)
    _experiment(ledger, "", key="p:e", status="INTENT_RECORDED")
    ledger.upsert_slurm_job("p:e", "p", "job.sh", "INTENT_RECORDED", backlog_item_id=bid if source == "job" else "")
    ledger.transition_slurm_intent_and_release_gpu(
        "p", job_key="p:e", exp_id="e", new_job_state="RUNNING", slurm_job_id="12",
        in_flight_backlog_item_id=bid if source == "request" else "",
    )
    project, = ledger.list_projects()
    assert project["experiments"][0]["backlog_item_id"] == project["slurm_jobs"][0]["backlog_item_id"] == bid
    assert project["backlog"][0]["status"] == "IN_FLIGHT_SLURM"
    ledger.upsert_slurm_job("p:e", "p", "job.sh", "COMPLETED")
    assert ledger.atomic_harvest_slurm_experiment(
        project_id="p", exp_id="e", new_exp_status="COMPLETED_VERIFIED", resolved=True,
    )["backlog_applied"]
    assert ledger.list_projects()[0]["backlog"][0]["status"] == "RESOLVED"


@pytest.mark.parametrize("competing", ["RUNNING", "COMPLETED", "missing_job", None])
def test_r06_no_consumption_without_backlog_transition(ledger, competing):
    bid = _item(ledger) if competing else ""
    _experiment(ledger, bid, key="job", status="RUNNING")
    ledger.upsert_slurm_job("job", "p", "job.sh", "FAILED", "12", backlog_item_id=bid)
    if competing:
        _experiment(ledger, bid, "other", "other", "RUNNING")
        if competing != "missing_job":
            ledger.upsert_slurm_job("other", "p", "other.sh", competing, "13", backlog_item_id=bid)
    before = _snapshot(ledger)
    assert not ledger.atomic_harvest_slurm_experiment(project_id="p", exp_id="e", new_exp_status="FAILED")["claimed"]
    assert _snapshot(ledger) == before


def test_r07_foreign_upserts_leave_rows_untouched(ledger, tmp_path):
    ledger.register_project("q", "Other", "existing_draft", "JASA", "stats", tmp_path)
    _experiment(ledger, _item(ledger))
    ledger.upsert_slurm_job("job", "p", "job.sh", "RUNNING")
    ledger.upsert_hypothesis("h", "p", "stats", "Original")
    before = _snapshot(ledger)
    with pytest.raises(ValueError):
        ledger.upsert_slurm_job("job", "q", "other.sh", "FAILED")
    with pytest.raises(ValueError):
        ledger.record_preregistered_experiment(
            project_id="q", exp_id="e", backlog_item_id="", base_epoch_id="base", execution_mode="slurm",
            manifest={"gpus": 1, "hours": 1}, status="FAILED",
        )
    with pytest.raises(ValueError):
        ledger.upsert_hypothesis("h", "q", "stats", "Changed")
    assert _snapshot(ledger) == before


@pytest.mark.parametrize("lease", [True, False])
def test_r08_abort_fences_live_lease_and_scheduler_id(ledger, lease):
    _reserve(ledger, _item(ledger), lease=60 if lease else 0)
    if not lease:
        ledger.upsert_slurm_job("p:e", "p", "job.sh", "INTENT_RECORDED", "12")
    before = _snapshot(ledger)
    if lease:
        result = ledger.cleanup_confirmed_absent_missing_id_slurm("p", job_key="p:e", exp_id="e")
        assert not result["cleaned"] and result["lease_active"]
    else:
        result = ledger.transition_slurm_intent_and_release_gpu("p", job_key="p:e")
    assert result["stale_ignored"] and not result["released"]
    assert _snapshot(ledger) == before


@pytest.mark.parametrize("probe", ["UNCERTAIN", "CONFIRMED_ABSENT"])
def test_r09_conflict_never_adopts_foreign_job(ledger, monkeypatch, tmp_path, probe):
    bid, other = _item(ledger), _item(ledger, "other")
    _experiment(ledger, bid, key="p:e", status="INTENT_RECORDED")
    ledger.upsert_slurm_job("p:e", "p", "job.sh", "RUNNING", "12", backlog_item_id=other)
    monkeypatch.setattr("paper_arsenal.autopilot.engine._lookup_slurm_job", lambda name, *_: (probe, ""))
    before = _snapshot(ledger)
    result = _reconcile_outstanding_slurm_intents(
        ledger=ledger, project_id="p", item_id_str=bid, inc_epoch_id="base", trial_dir=tmp_path,
    )
    assert result["ownership_conflict"] and "slurm_job_id" not in result
    assert _find_active_slurm_for_item(ledger.list_projects()[0], "p", bid, "e") is None
    assert _snapshot(ledger) == before


def test_r10_completed_legacy_demand_is_protected(ledger):
    ledger.reserve_project_budget("p", add_gpu_hours=2)
    _experiment(ledger, _item(ledger), status="INTENT_RECORDED", hours=2)
    other = _item(ledger, "other")
    _experiment(ledger, other, "done", "p:done", "COMPLETED_VERIFIED", 2)
    ledger.upsert_slurm_job("p:done", "p", "job.sh", "COMPLETED", "12", backlog_item_id=other)
    result = ledger.transition_slurm_intent_and_release_gpu("p", exp_id="e")
    assert not result["released"] and result["gpu_hours_reserved"] == 2


@pytest.mark.parametrize("epoch", ["", "\t \n"])
@pytest.mark.parametrize("api", ["seed", "cas", "local"])
def test_r11_reject_blank_epoch_before_mutation(ledger, epoch, api):
    if api != "seed":
        ledger.seed_or_get_incumbent_pointer("p", "base", "old", "seed")
        promote, args = _promotion(ledger, api == "local")
    before = _snapshot(ledger)
    with pytest.raises(ValueError, match="epoch"):
        if api == "seed":
            ledger.seed_or_get_incumbent_pointer("p", epoch, "old", "seed")
        else:
            promote(**{**args, "trial_epoch_id": epoch})
    assert _snapshot(ledger) == before


def test_r12_local_claim_cannot_change_base(ledger):
    ledger.seed_or_get_incumbent_pointer("p", "base", "old", "seed")
    local, args = _promotion(ledger, True)
    advance, other = _promotion(ledger, False, "next")
    assert advance(**other)["promoted"]
    result = local(**{**args, "expected_parent_epoch_id": "next", "trial_content_sha256": "newer"})
    assert not result["promoted"] and result["verdict"] == "STALE_BASE"
    assert ledger.list_projects()[0]["autopilot"]["incumbent_epoch_id"] == "next"


@pytest.mark.parametrize("amount", [-1, float("nan"), float("inf"), -float("inf")])
@pytest.mark.parametrize("field", ["add_agent_calls", "add_gpu_hours", "slurm"])
def test_r13a_invalid_budget_additions(ledger, amount, field):
    bid = _item(ledger)
    before = _snapshot(ledger)
    with pytest.raises(ValueError):
        if field == "slurm":
            _reserve(ledger, bid, hours=amount)
        else:
            ledger.reserve_project_budget("p", **{field: amount})
    assert _snapshot(ledger) == before


@pytest.mark.parametrize("output", [None, b"invalid", b'{"coverage": 0.95}'])
def test_f1_competing_slurm_outcomes_survive_restart(v4, tmp_path, output):
    with closing(v4._connect()) as conn:
        if output:
            conn.execute("UPDATE slurm_jobs SET state='RUNNING' WHERE job_key='p:a'")
        conn.execute("UPDATE slurm_jobs SET state='COMPLETED', script_path=? WHERE job_key='p:b'",
                     (str(tmp_path / "job.sh"),))
        conn.execute("UPDATE preregistered_experiments SET manifest_json=? WHERE exp_id='b'",
                     (json.dumps({"output_json_rel": "out.json", "verify_on_compute": True}),))
    verified = output and output.startswith(b"{")
    path = tmp_path / "out.json"
    if output:
        path.write_bytes(output)
        path.with_suffix(".json.verified").write_text(hashlib.sha256(output).hexdigest(), encoding="ascii")
    db = _reopen(v4)
    expected = "COMPLETED_VERIFIED" if verified else ("MALFORMED_OUTPUT" if output else "MISSING_OUTPUT")
    if output:
        harvest_completed_slurm_experiments(db, "p", tmp_path)
        project, = db.list_projects()
        pending = next(e for e in project["experiments"] if e["exp_id"] == "b")
        assert (pending["status"], pending["harvested_by_backlog"]) == (expected, 0)
        assert project["backlog"][0]["status"] == "IN_FLIGHT_SLURM"
        path.unlink()
        db.upsert_slurm_job("p:a", "p", "job.sh", "FAILED")
    harvest_completed_slurm_experiments(_reopen(db), "p", tmp_path)
    project, = db.list_projects()
    item = next(b for b in project["backlog"] if b["action_type"] == "DESIGN_RUN_EXPERIMENT")
    assert (item["status"], item["attempt_count"]) == ("RESOLVED" if verified else "OPEN_RETRY", 1)
    assert {e["exp_id"]: e["status"] for e in project["experiments"]} == (
        {"a": "SUPERSEDED", "b": expected} if verified else {"a": "FAILED", "b": "SUPERSEDED"})
    assert all(e["harvested_by_backlog"] for e in project["experiments"])
    other = next(e for e in project["experiments"] if e["status"] == "SUPERSEDED")
    assert json.loads(other["result_json"])["terminal_status"] == ("FAILED" if verified else expected)
    assert sum(b["action_type"] == "INTEGRATE_EXPERIMENT_RESULTS" for b in project["backlog"]) == int(bool(verified))
    before = _snapshot(db)
    harvest_completed_slurm_experiments(_reopen(db), "p", tmp_path)
    assert _snapshot(db) == before


def _slurm_step(db, pid, budget):
    spec = {
        "preregistration": {"hypothesis": "Nominal coverage", "estimand": "Coverage"},
        "execution_mode": "slurm", "gpus": 1, "hours": 1,
        "script_code": "import random\nrandom.seed(7)\nprint(random.random())\n",
    }
    return execute_single_closed_loop_step(
        db, pid, budget=budget, available_roles_override=["astra", "carbon"],
        agent_invoke_fn=lambda *_: GateResult("judge", "PASS", "ok", evidence={"output": '{"approved":true}'}),
        executor_invoke_fn=lambda *_: GateResult("executor", "PASS", "ok", evidence={"output": json.dumps(spec)}),
    )


@pytest.mark.parametrize("delayed", [True, False])
def test_f2_timeout_waits_for_accounting(ledger, tmp_path, monkeypatch, delayed):
    workspace = tmp_path / "trial"
    (workspace / "paper").mkdir(parents=True)
    (workspace / "paper/main.tex").write_text("Methods", encoding="utf-8")
    ledger.register_project("p", "Trial", "existing_draft", "JASA", "stats", workspace)
    _item(ledger)
    which, run, now = shutil.which, subprocess.run, time.time()
    commands = {"sbatch", "squeue", "sacct"}
    submissions = []
    probes = []

    def scheduler(cmd, *args, **kwargs):
        if cmd[0] not in commands:
            return run(cmd, *args, **kwargs)
        if cmd[0] == "sbatch":
            submissions.append(Path(cmd[-1]).read_text(encoding="utf-8"))
            if len(submissions) == 1:
                raise subprocess.TimeoutExpired(cmd, 15)
            return subprocess.CompletedProcess(cmd, 0, "222\n", "")
        probes.append(cmd[cmd.index("--name") + 1])
        found = delayed and cmd[0] == "sacct" and now >= start + 120
        return subprocess.CompletedProcess(cmd, 0, f"111|{_stamp(start)}\n" if found else "", "")

    start = now
    monkeypatch.setattr(time, "time", lambda: now)
    monkeypatch.setattr(shutil, "which", lambda name: name if name in commands else which(name))
    monkeypatch.setattr(subprocess, "run", scheduler)
    budget = ClosedLoopBudget(max_gpu_hours_per_project=1)
    if not delayed:
        budget.slurm_accounting_grace_sec = 0
    for elapsed in (0, 60 if delayed else 0):
        now = start + elapsed
        step = _slurm_step(_reopen(ledger), "p", budget)
        assert step.get("infra_deferred"), step
        project, = ledger.list_projects()
        job, = project["slurm_jobs"]
        assert job["state"] == "SUBMISSION_UNCERTAIN" and not job["gpu_released"]
        assert project["autopilot"]["gpu_hours_reserved"] == 1
        assert len(submissions) == 1
    now = start + 120
    assert _slurm_step(_reopen(ledger), "p", budget)["slurm_job_id"] == ("111" if delayed else "222")
    assert len(submissions) == (1 if delayed else 2)
    assert len(set(probes)) == 1 and probes[0] in submissions[0]
    assert ledger.list_projects()[0]["autopilot"]["gpu_hours_reserved"] == 1


def test_f3_readopt_exact_padded_v5_project(v5, tmp_path, capsys):
    from arsenal.cli import main

    a, b = tmp_path / "A", tmp_path / "B"
    a.mkdir()
    b.mkdir()
    v5.register_project("paper", "Clean", "existing_draft", "JASA", "stats", a)
    with closing(v5._connect()) as conn:
        conn.execute("UPDATE projects SET project_id='paper ' WHERE project_id='p'")
    assert main(["--home", str(tmp_path), "--scratch", str(tmp_path), "adopt", str(b), "--id", "paper "]) == 0
    assert json.loads(capsys.readouterr().out)["project_id"] == "paper "
    assert {p["project_id"]: Path(p["workspace_dir"]) for p in _reopen(v5).list_projects()} == {"paper": a, "paper ": b}


def test_f4_adopted_id_dispatch_and_render_error(v5, tmp_path, monkeypatch, capsys):
    from arsenal.cli import main

    workspace = tmp_path / "Paper+Data"
    (workspace / "paper").mkdir(parents=True)
    (workspace / "paper/main.tex").write_text("Methods", encoding="utf-8")
    args = ["--home", str(tmp_path), "--scratch", str(tmp_path)]
    assert main([*args, "adopt", str(workspace)]) == 0
    pid = json.loads(capsys.readouterr().out)["project_id"]
    assert pid.startswith("Paper+Data-")
    db = _reopen(v5)
    which, run = shutil.which, subprocess.run
    scripts = []

    def submit(cmd, *args, **kwargs):
        if cmd[0] != "sbatch":
            return run(cmd, *args, **kwargs)
        scripts.append(Path(cmd[-1]).read_text(encoding="utf-8"))
        return subprocess.CompletedProcess(cmd, 0, "456\n", "")

    monkeypatch.setattr(shutil, "which", lambda name: name if name == "sbatch" else which(name))
    monkeypatch.setattr(subprocess, "run", submit)
    for label in ("invalid", "normal"):
        db.enqueue_backlog_item(project_id=pid, fingerprint=label, tier=0, ev_score=100,
                                action_type="DESIGN_RUN_EXPERIMENT", problem_statement=label)
        if label == "invalid":
            budget = ClosedLoopBudget(slurm_adapter=lambda job, *_: setattr(job, "partition", "bad partition"))
            result = _slurm_step(db, pid, budget)
            assert result["config_blocked"] and not scripts and db.next_open_backlog_item(pid) is None
            assert main([*args, "progress", pid, "--ascii"]) == 0
            assert "Unsafe Slurm partition" in capsys.readouterr().out
            assert main([*args, "doctor"]) == 0
            assert any("Unsafe Slurm partition" in w for w in json.loads(capsys.readouterr().out)["warnings"])
    assert _slurm_step(db, pid, ClosedLoopBudget())["slurm_job_id"] == "456"
    project = next(p for p in db.list_projects() if p["project_id"] == pid)
    job, = project["slurm_jobs"]
    assert job["job_key"].startswith(pid + ":")
    name = json.loads(job["manifest_json"])["slurm_job_name"]
    assert "Paper-Data" in name and name in scripts[0] and len(scripts) == 1
    assert name == _resolve_persisted_slurm_job_name(pid, project["experiments"][0]["exp_id"])


@pytest.fixture
def cluster(v5, tmp_path, monkeypatch):
    workspace = tmp_path / "trial"
    (workspace / "paper").mkdir(parents=True)
    (workspace / "paper/main.tex").write_text("Methods", encoding="utf-8")
    db = _reopen(v5)
    db.register_project("p", "Trial", "existing_draft", "JASA", "stats", workspace)
    c = SimpleNamespace(db=db, bid=_item(db), now=time.time(), scripts=[],
                        submit=(0, "111\n", ""), queue="", accounting="", unavailable=False)
    which, run = shutil.which, subprocess.run
    commands = {"sbatch", "squeue", "sacct"}

    def scheduler(cmd, *args, **kwargs):
        if cmd[0] not in commands:
            return run(cmd, *args, **kwargs)
        if cmd[0] == "sbatch":
            c.scripts.append(Path(cmd[-1]).read_text(encoding="utf-8"))
            if c.submit is None:
                raise subprocess.TimeoutExpired(cmd, 15)
            return subprocess.CompletedProcess(cmd, *c.submit)
        if cmd[0] == "squeue":
            return subprocess.CompletedProcess(cmd, 0, c.queue, "")
        output = c.accounting(cmd) if callable(c.accounting) else c.accounting
        return subprocess.CompletedProcess(cmd, int(c.unavailable), output, "")

    monkeypatch.setattr(time, "time", lambda: c.now)
    monkeypatch.setattr(shutil, "which", lambda name: name if name in commands else which(name))
    monkeypatch.setattr(subprocess, "run", scheduler)
    c.step = lambda **kw: _slurm_step(_reopen(db), "p", ClosedLoopBudget(**kw))
    c.project = lambda: db.list_projects()[0]
    return c


def _stamp(ts):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(ts))


def test_g1_accounting_crosses_midnight(cluster):
    c = cluster
    c.now = start = time.mktime((2026, 1, 12, 23, 50, 0, 0, 0, -1))
    c.submit = None
    assert c.step()["infra_deferred"]
    c.now += 1200

    def prior_day(cmd):
        if "--starttime" not in cmd:
            return ""
        assert cmd[cmd.index("--starttime") + 1] == _stamp(start - 3600)
        assert cmd[cmd.index("--endtime") + 1] == "now"
        return f"111|{_stamp(start)}\n" if "--name" in cmd else "111|COMPLETED|0:0\n"

    c.accounting = prior_day
    assert c.step().get("slurm_job_id") == "111"
    assert poll_project_slurm_jobs(c.db, "p")["completed_jobs"] == 1
    assert len(c.scripts) == 1 and c.project()["autopilot"]["gpu_hours_reserved"] == 1


@pytest.mark.parametrize("error", ["Socket timed out on send/recv operation", "Unable to contact slurm controller",
                                   "Zero Bytes were transmitted or received", "Invalid partition name specified"])
def test_g2_transport_failure_preserves_intent(cluster, error):
    c = cluster
    c.submit = (1, "", "sbatch: error: " + error)
    c.step()
    job, = c.project()["slurm_jobs"]
    if error.startswith("Invalid"):
        assert job["state"] == "SUBMISSION_FAILED" and job["gpu_released"]
        return
    assert job["state"] == "SUBMISSION_UNCERTAIN" and not job["gpu_released"]
    assert c.project()["backlog"][0]["attempt_count"] == 0
    c.queue = f"111|{_stamp(c.now)}\n"
    assert c.step()["slurm_job_id"] == "111"
    assert len(c.scripts) == 1 and c.project()["autopilot"]["gpu_hours_reserved"] == 1


@pytest.mark.parametrize("unavailable", [False, True])
def test_g3_unknown_outcome_reopens_without_refund(cluster, unavailable, tmp_path, capsys):
    from arsenal.cli import main

    c = cluster
    assert c.step()["slurm_job_id"] == "111"
    c.unavailable = unavailable
    c.now += 60 if unavailable else 7 * 86400
    c.queue = "111 RUNNING\n"
    assert c.step()["work_state"] == "WAITING_SLURM"
    c.queue = ""
    if unavailable:
        for elapsed in (1, 3599):
            c.now += elapsed
            assert c.step()["work_state"] == "WAITING_SLURM"
    c.now += 1
    c.step()
    p = c.project()
    exp, = p["experiments"]
    assert exp["status"] == "OUTCOME_UNKNOWN" and exp["harvested_by_backlog"]
    assert p["autopilot"]["gpu_hours_reserved"] == 1 and not p["slurm_jobs"][0]["gpu_released"]
    item = c.db.next_open_backlog_item("p")
    assert item["status"] == "OPEN_RETRY" and item["attempt_count"] == 0
    assert "OUTCOME_UNKNOWN" in item["hold_history_json"] and len(c.scripts) == 1
    for args in (["doctor"], ["progress", "p", "--ascii"]):
        assert main(["--home", str(tmp_path), "--scratch", str(tmp_path), *args]) == 0
        assert "OUTCOME_UNKNOWN" in capsys.readouterr().out


def test_g4_adapter_resources_control_reservation(cluster):
    c = cluster

    def resize(job, *_):
        job.gpus, job.hours = 2, 1.5

    assert c.step(slurm_adapter=resize, max_gpu_hours_per_project=2)["work_state"] == "BUDGET_EXHAUSTED"
    assert not c.scripts and not c.project()["slurm_jobs"]
    assert c.step(slurm_adapter=resize, max_gpu_hours_per_project=3)["slurm_job_id"] == "111"
    p = c.project()
    job, = p["slurm_jobs"]
    assert "--gres=gpu:2" in c.scripts[0] and job["reserved_gpu_hours"] == p["autopilot"]["gpu_hours_reserved"] == 3
    for row in (job, p["experiments"][0]):
        manifest = json.loads(row["manifest_json"])
        assert (manifest["gpus"], manifest["hours"]) == (2, 1.5)


def test_g5_register_exact_padded_id(v5, tmp_path, capsys):
    from arsenal.cli import main

    a, b = tmp_path / "A", tmp_path / "B"
    a.mkdir()
    b.mkdir()
    v5.register_project("paper", "Clean", "existing_draft", "JASA", "stats", a)
    with closing(v5._connect()) as conn:
        conn.execute("UPDATE projects SET project_id='paper ' WHERE project_id='p'")
    assert main(["--home", str(tmp_path), "--scratch", str(tmp_path), "register", str(b), "--id", "paper "]) == 0
    assert json.loads(capsys.readouterr().out)["project_id"] == "paper "
    projects = {p["project_id"]: p for p in _reopen(v5).list_projects()}
    assert Path(projects["paper"]["workspace_dir"]) == a and not projects["paper"]["checklist"]
    assert Path(projects["paper "]["workspace_dir"]) == b and projects["paper "]["checklist"]


@pytest.mark.parametrize("source", ["queue", "accounting"])
def test_g6_stable_name_rejects_old_or_bound_job(cluster, source):
    c = cluster
    c.db.upsert_slurm_job("p:prior", "p", "old.sh", "FAILED", slurm_job_id="111")
    c.submit = None

    def adapter(job, *_):
        job.job_name = "stable"

    setattr(c, source, f"111|{_stamp(c.now)}\n")
    assert c.step(slurm_adapter=adapter).get("infra_deferred")
    c.now += 900
    setattr(c, source, f"112|{_stamp(c.now - 7200)}\n")
    assert c.step(slurm_adapter=adapter).get("infra_deferred")
    assert c.project()["backlog"][0]["attempt_count"] == 0
    setattr(c, source, f"222|{_stamp(c.now - 900)}\n")
    assert c.step(slurm_adapter=adapter)["slurm_job_id"] == "222"
    assert len(c.scripts) == 1


def test_g7_corrected_config_retries_same_item(cluster):
    c = cluster
    assert c.step(slurm_adapter=lambda job, *_: setattr(job, "partition", "bad partition"))["config_blocked"]
    assert not c.scripts and not c.project()["slurm_jobs"]
    assert c.step().get("slurm_job_id") == "111"
    item, = c.project()["backlog"]
    assert item["item_id"] == c.bid and item["status"] == "IN_FLIGHT_SLURM"
    assert item["attempt_count"] == 0 and len(c.scripts) == 1


@pytest.mark.parametrize("rc, error", [
    (-9, ""), (1, "sbatch: error: Batch job submission failed: Unexpected message received"), (2, "unknown error"),
])
def test_g2_01_ambiguous_exit_holds_reservation(cluster, rc, error):
    c = cluster
    c.submit = (rc, "", error)
    assert c.step().get("infra_deferred")
    job, = c.project()["slurm_jobs"]
    assert job["state"] == "SUBMISSION_UNCERTAIN" and not job["gpu_released"]
    assert c.step().get("infra_deferred") and len(c.scripts) == 1
    assert c.project()["autopilot"]["gpu_hours_reserved"] == 1


def test_g4_01_reserve_rendered_walltime(cluster):
    c = cluster

    def resize(job, *_):
        job.gpus, job.hours = 2, 0.01

    assert c.step(slurm_adapter=resize, max_gpu_hours_per_project=0.19)["work_state"] == "BUDGET_EXHAUSTED"
    assert not c.scripts
    assert c.step(slurm_adapter=resize, max_gpu_hours_per_project=0.2)["slurm_job_id"] == "111"
    assert "--time=00:06:00" in c.scripts[0]
    p = c.project()
    assert p["slurm_jobs"][0]["reserved_gpu_hours"] == p["autopilot"]["gpu_hours_reserved"] == 0.2


def test_g6_01_excluded_matches_bound_idless_wait(cluster):
    c = cluster
    c.db.upsert_slurm_job("p:prior", "p", "old.sh", "FAILED", slurm_job_id="111")
    c.submit = None
    c.accounting = f"111|{_stamp(c.now)}\n112|{_stamp(c.now - 7200)}\n"
    assert c.step().get("infra_deferred")
    with closing(c.db._connect()) as conn:
        assert conn.execute("SELECT first_absent_at FROM slurm_jobs WHERE slurm_job_id = ''").fetchone()[0] == c.now
    c.now += 7 * 86400
    c.step()
    exp, = c.project()["experiments"]
    assert exp["status"] == "OUTCOME_UNKNOWN" and exp["harvested_by_backlog"]
    assert c.db.next_open_backlog_item("p")["attempt_count"] == 0
    assert len(c.scripts) == 1 and c.project()["autopilot"]["gpu_hours_reserved"] == 1


def test_g6_02_scheduler_id_rollover(cluster):
    c = cluster
    c.db.upsert_slurm_job("p:prior", "p", "old.sh", "FAILED", slurm_job_id="111")
    c.now += 300 * 86400
    assert c.step().get("slurm_job_id") == "111"
    current, prior = c.project()["slurm_jobs"]
    assert current["slurm_job_id"] == prior["slurm_job_id"] == "111"
    assert current["state"] == "WAITING_SLURM" and prior["state"] == "FAILED"


def test_g7_01_untried_config_precedes_stall(cluster):
    c = cluster
    assert c.step(slurm_adapter=lambda job, *_: setattr(job, "partition", "bad partition"))["config_blocked"]
    c.db.record_backlog_attempt(_item(c.db, "retry"), resolved=False, hold_critique="rejected")
    with closing(c.db._connect()) as conn:
        conn.execute("UPDATE project_autopilot_meta SET no_improve_streak = 5 WHERE project_id = 'p'")
    assert c.step().get("slurm_job_id") == "111"
    assert c.project()["slurm_jobs"][0]["backlog_item_id"] == c.bid
    assert next(b for b in c.project()["backlog"] if b["item_id"] == c.bid)["attempt_count"] == 0


def test_g7_02_controller_waits_and_continues_after_config_block(cluster, tmp_path, monkeypatch):
    c = cluster
    waits = []

    def advance(*args, **kwargs):
        if waits and not c.scripts:
            _item(c.db, "running")
            assert c.step()["slurm_job_id"] == "111"
            c.submit = (0, "222\n", "")
            _item(c.db, "blocked")
            _item(c.db, "ready")
        elif c.scripts:
            return c.step()
        return c.step(slurm_adapter=lambda job, *_: setattr(job, "partition", "bad partition"))

    def _record_wait(_seconds):
        # Other code paths (e.g. SQLite busy retries on slower runners) may also sleep; only controller waits carry a summary.
        summary = c.project()["autopilot"]["last_summary"]
        if summary:
            waits.append(summary)

    monkeypatch.setattr("paper_arsenal.autopilot.engine.execute_single_closed_loop_step", advance)
    monkeypatch.setattr("paper_arsenal.autopilot.engine._controller_poll_sleep", _record_wait)
    result = run_continuous_autonomous_team(
        c.db, tmp_path, tmp_path, budget=ClosedLoopBudget(max_cycles=3, poll_interval_sec=0.05),
    )
    assert result["stop_reason"] == "MAX_CYCLES_REACHED"
    assert len(waits) == 1 and "Unsafe Slurm partition" in waits[0]
    assert result["history"][1]["config_blocked"]
    assert result["history"][-1]["slurm_job_id"] == "222"
    assert len(c.scripts) == 2
