"""Append-only SHA-256 hash-chained event spool + NFS-safe single-writer SQLite state machine."""

from __future__ import annotations

from contextlib import closing
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import time
from typing import Any
import uuid

from paper_arsenal.canon.authority_hierarchy import enforce_authority_precedence

SLURM_HOLD_STATES: frozenset[str] = frozenset({"INTENT_RECORDED", "SUBMISSION_UNCERTAIN"})
SLURM_ACTIVE_STATES: frozenset[str] = frozenset(
    {
        "WAITING_SLURM",
        "SUBMITTED",
        "PENDING",
        "RUNNING",
        "COMPLETING",
        "CONFIGURING",
        "REQUEUED",
        "RESIZING",
        "SUSPENDED",
    }
)
SLURM_ABORT_STATES: frozenset[str] = frozenset({"SUBMISSION_ABORTED", "SUBMISSION_FAILED"})
FINALIZED_BACKLOG_STATES: frozenset[str] = frozenset(
    {"RESOLVED", "SPLIT_INTO_SUBTASKS", "ESCALATED_TO_PI", "AGENT_EXHAUSTED"}
)
SLURM_FAILURE_RECOVERY_EXP_STATES: frozenset[str] = frozenset(
    {
        "MISSING_OUTPUT",
        "MALFORMED_OUTPUT",
        "RECOMPUTE_MISMATCH",
        "INFRA_NODE_FAIL",
        "INFRA_PREEMPTED",
        "FAILED",
        "SUBMISSION_ABORTED",
        "SUBMISSION_FAILED",
        "TIMEOUT",
        "CANCELLED",
        "OUT_OF_MEMORY",
        "NODE_FAIL",
        "PREEMPTED",
        "BOOT_FAIL",
        "REVOKED",
        "DEADLINE",
    }
)


def _canon_id(value: str | None) -> str:
    return str(value).strip() if value is not None else ""


def _default_job_key(project_id: str, exp_id: str) -> str:
    return f"{project_id}:{exp_id}" if exp_id else ""


def _budget_addition(amount: float) -> float:
    if not math.isfinite(amount) or amount < 0:
        raise ValueError("Budget additions must be finite and non-negative.")
    return amount


def _canon_enum(value: str | None, *, lower: bool = False) -> str:
    token = _canon_id(value)
    return token.lower() if lower else token.upper()


def is_slurm_terminal_state(state: str) -> bool:
    """Any non-empty job state outside `SLURM_HOLD_STATES` and `SLURM_ACTIVE_STATES` is finalized/terminal."""
    st = _canon_enum(state)
    return bool(st) and (st not in SLURM_HOLD_STATES) and (st not in SLURM_ACTIVE_STATES)


def is_slurm_experiment_terminal_state(status: str) -> bool:
    """Return True iff a Slurm `preregistered_experiments.status` is terminal (excluding pre-run `'PREREGISTERED'`, `R15-02`)."""
    st = _canon_enum(status)
    if not st or st == "PREREGISTERED":
        return False
    return (st not in SLURM_HOLD_STATES) and (st not in SLURM_ACTIVE_STATES)


def _pid_is_alive(pid: int) -> bool:
    """Non-signalling cross-platform process-liveness query (`OpenProcess`+`WaitForSingleObject` on Windows, `kill(pid, 0)` on POSIX, `R16-06`)."""
    if pid <= 0 or pid > 0xFFFFFFFF:
        return False
    if pid == os.getpid():
        return True
    if os.name == "nt":
        if pid > 0xFFFFFFFF:
            return False
        import ctypes
        from ctypes import wintypes

        SYNCHRONIZE = 0x00100000
        PROCESS_QUERY_LIMITED_INFORMATION = 0x00001000
        ERROR_ACCESS_DENIED = 5
        WAIT_TIMEOUT = 0x00000102
        STILL_ACTIVE = 259
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k32.WaitForSingleObject.restype = wintypes.DWORD
        k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        k32.GetExitCodeProcess.restype = wintypes.BOOL
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        k32.CloseHandle.restype = wintypes.BOOL

        sync_handle = k32.OpenProcess(SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if sync_handle:
            try:
                return int(k32.WaitForSingleObject(sync_handle, 0)) == WAIT_TIMEOUT
            finally:
                k32.CloseHandle(sync_handle)
        if ctypes.get_last_error() != ERROR_ACCESS_DENIED:
            return False

        handle = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not handle:
            return ctypes.get_last_error() == ERROR_ACCESS_DENIED
        try:
            exit_code = wintypes.DWORD(0)
            if not k32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return ctypes.get_last_error() == ERROR_ACCESS_DENIED
            return int(exit_code.value) == STILL_ACTIVE
        finally:
            k32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except (OSError, OverflowError):
        return False


def _is_local_claim_abandoned(row_dict: dict[str, Any], now_ts: float) -> bool:
    """Return True if a `RUNNING_LOCAL` claim has an expired/missing lease or belongs to a dead OS PID (`R15-05`)."""
    lease_until = float(row_dict.get("local_lease_until") or 0.0)
    if lease_until <= now_ts:
        return True
    owner_pid = int(row_dict.get("local_owner_pid") or 0)
    if owner_pid > 0 and owner_pid != os.getpid() and not _pid_is_alive(owner_pid):
        return True
    return False


def slurm_job_has_scheduler_acceptance(jrow: Any) -> bool:
    """Return True if a `slurm_jobs` row (`dict` or `sqlite3.Row`) carries durable evidence of scheduler acceptance (`R14-02`)."""
    if jrow is None:
        return False
    d = dict(jrow) if not isinstance(jrow, dict) else jrow
    if int(d.get("gpu_released") or 0) != 0:
        return False
    if _canon_id(d.get("slurm_job_id")):
        return True
    jst = _canon_enum(d.get("state"))
    return bool(jst) and (jst not in SLURM_HOLD_STATES) and (jst not in SLURM_ABORT_STATES)


class ProjectPaused(Exception):
    """A PI pause fenced an in-progress controller step."""


class FoundryLedger:
    """Deterministic research state machine with immutable sealed holdouts, blind-audit locks, and `$HOME` snapshots."""

    def __init__(self, db_path: Path, events_dir: Path, snapshot_dir: Path | None = None) -> None:
        self.db_path = db_path
        self.events_dir = events_dir
        self.snapshot_dir = snapshot_dir
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.events_dir.mkdir(parents=True, exist_ok=True)
        if self.snapshot_dir is not None:
            self.snapshot_dir.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        # `isolation_level=None` lets us explicitly manage atomic `BEGIN IMMEDIATE` transactions!
        conn = sqlite3.connect(str(self.db_path), timeout=20.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=DELETE;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _project_ref(self, project_id: str) -> str:
        """An exact legacy registration takes precedence over a stripped input."""
        clean = _canon_id(project_id)
        if clean != project_id:
            with closing(self._connect()) as conn:
                if conn.execute("SELECT 1 FROM projects WHERE project_id = ?", (project_id,)).fetchone():
                    return project_id
        return clean

    def _init_schema(self) -> None:
        conn = self._connect()
        try:
            conn.executescript(
                """
                BEGIN IMMEDIATE;

                CREATE TABLE IF NOT EXISTS schema_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS event_chain (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    project_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    prev_hash TEXT NOT NULL,
                    event_hash TEXT NOT NULL UNIQUE
                );

                CREATE TABLE IF NOT EXISTS ingested_spool_files (
                    spool_filename TEXT PRIMARY KEY,
                    ingested_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS projects (
                    project_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    entry_mode TEXT NOT NULL,
                    target_venue TEXT NOT NULL,
                    playbook TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    status TEXT NOT NULL,
                    workspace_dir TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS hypotheses (
                    hypothesis_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    playbook TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    status TEXT NOT NULL,
                    failure_reason TEXT DEFAULT '',
                    metrics_json TEXT DEFAULT '{}',
                    updated_at REAL NOT NULL,
                    FOREIGN KEY(project_id) REFERENCES projects(project_id)
                );

                CREATE TABLE IF NOT EXISTS sealed_holdouts (
                    project_id TEXT PRIMARY KEY,
                    holdout_sha256 TEXT NOT NULL,
                    opened_count INTEGER NOT NULL DEFAULT 0,
                    opened_by_hypothesis TEXT DEFAULT '',
                    opened_at REAL DEFAULT 0.0
                );

                CREATE TABLE IF NOT EXISTS blind_audit_seals (
                    seal_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    hypothesis_id TEXT NOT NULL,
                    auditor_model TEXT NOT NULL,
                    is_authenticated_cli INTEGER NOT NULL DEFAULT 0,
                    raw_evidence_sha256 TEXT NOT NULL,
                    verdict TEXT NOT NULL,
                    findings_json TEXT NOT NULL,
                    sealed_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS directives (
                    directive_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id TEXT NOT NULL,
                    message TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'queued',
                    receipt TEXT DEFAULT '',
                    created_at REAL NOT NULL,
                    applied_at REAL DEFAULT 0.0,
                    kind TEXT NOT NULL DEFAULT 'task',
                    backlog_item_id TEXT NOT NULL DEFAULT '',
                    reason TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS vendor_health (
                    vendor TEXT NOT NULL, model TEXT NOT NULL, state_json TEXT NOT NULL,
                    PRIMARY KEY (vendor, model)
                );

                CREATE TABLE IF NOT EXISTS agent_invocations (
                    invocation_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id TEXT NOT NULL, vendor TEXT NOT NULL, model TEXT NOT NULL,
                    effort TEXT NOT NULL, role TEXT NOT NULL, latency_sec REAL NOT NULL,
                    retries INTEGER NOT NULL, usage_json TEXT, status TEXT NOT NULL, created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS project_autopilot_meta (
                    project_id TEXT PRIMARY KEY,
                    scope TEXT NOT NULL DEFAULT 'full',
                    empirical_design TEXT NOT NULL DEFAULT 'auto',
                    work_state TEXT NOT NULL DEFAULT 'IDLE',
                    baseline_tree_sha256 TEXT NOT NULL DEFAULT '',
                    latest_epoch_id TEXT NOT NULL DEFAULT '',
                    last_heartbeat_at REAL NOT NULL DEFAULT 0.0,
                    last_summary TEXT NOT NULL DEFAULT '',
                    FOREIGN KEY(project_id) REFERENCES projects(project_id)
                );

                CREATE TABLE IF NOT EXISTS project_checklists (
                    project_id TEXT NOT NULL,
                    item_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    evidence_sha256 TEXT NOT NULL DEFAULT '',
                    summary TEXT NOT NULL DEFAULT '',
                    artifact_path TEXT NOT NULL DEFAULT '',
                    updated_at REAL NOT NULL,
                    PRIMARY KEY(project_id, item_id),
                    FOREIGN KEY(project_id) REFERENCES projects(project_id)
                );

                CREATE TABLE IF NOT EXISTS slurm_jobs (
                    job_key TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    slurm_job_id TEXT NOT NULL DEFAULT '',
                    epoch_id TEXT NOT NULL DEFAULT '',
                    script_path TEXT NOT NULL,
                    state TEXT NOT NULL DEFAULT 'INTENT_RECORDED',
                    exit_code TEXT NOT NULL DEFAULT '',
                    reserved_gpu_hours REAL NOT NULL DEFAULT 0.0,
                    gpu_released INTEGER NOT NULL DEFAULT 0,
                    gpu_provenance_recorded INTEGER NOT NULL DEFAULT 0,
                    backlog_item_id TEXT NOT NULL DEFAULT '',
                    manifest_json TEXT NOT NULL DEFAULT '',
                    dispatch_token TEXT NOT NULL DEFAULT '',
                    dispatch_lease_until REAL NOT NULL DEFAULT 0.0,
                    submitted_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    FOREIGN KEY(project_id) REFERENCES projects(project_id)
                );

                CREATE TABLE IF NOT EXISTS candidate_epochs (
                    project_id TEXT NOT NULL,
                    epoch_id TEXT NOT NULL,
                    parent_epoch_id TEXT NOT NULL,
                    content_sha256 TEXT NOT NULL,
                    worktree_dir TEXT NOT NULL,
                    backlog_item_id TEXT NOT NULL DEFAULT '',
                    action_type TEXT NOT NULL DEFAULT '',
                    author_model TEXT NOT NULL DEFAULT '',
                    verdict TEXT NOT NULL DEFAULT 'CREATED',
                    verdict_reason TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    PRIMARY KEY(project_id, epoch_id),
                    FOREIGN KEY(project_id) REFERENCES projects(project_id)
                );

                CREATE TABLE IF NOT EXISTS promotion_receipts (
                    project_id TEXT NOT NULL,
                    epoch_id TEXT NOT NULL,
                    request_sha256 TEXT NOT NULL,
                    outcome_json TEXT NOT NULL,
                    PRIMARY KEY(project_id, epoch_id),
                    FOREIGN KEY(project_id, epoch_id) REFERENCES candidate_epochs(project_id, epoch_id)
                );

                CREATE TABLE IF NOT EXISTS seen_content_hashes (
                    project_id TEXT NOT NULL,
                    content_sha256 TEXT NOT NULL,
                    first_epoch_id TEXT NOT NULL,
                    recorded_at REAL NOT NULL,
                    PRIMARY KEY(project_id, content_sha256),
                    FOREIGN KEY(project_id) REFERENCES projects(project_id)
                );

                CREATE TABLE IF NOT EXISTS research_backlog (
                    item_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    fingerprint TEXT NOT NULL,
                    tier INTEGER NOT NULL,
                    ev_score REAL NOT NULL DEFAULT 50.0,
                    action_type TEXT NOT NULL,
                    target_rel_path TEXT NOT NULL DEFAULT '',
                    anchor_locator TEXT NOT NULL DEFAULT '',
                    problem_statement TEXT NOT NULL,
                    hold_history_json TEXT NOT NULL DEFAULT '[]',
                    attempt_count INTEGER NOT NULL DEFAULT 0,
                    max_attempts INTEGER NOT NULL DEFAULT 3,
                    status TEXT NOT NULL DEFAULT 'OPEN',
                    resolution_epoch_id TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    UNIQUE(project_id, fingerprint),
                    FOREIGN KEY(project_id) REFERENCES projects(project_id)
                );

                CREATE TABLE IF NOT EXISTS preregistered_experiments (
                    exp_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    backlog_item_id TEXT NOT NULL,
                    base_epoch_id TEXT NOT NULL,
                    manifest_sha256 TEXT NOT NULL,
                    manifest_json TEXT NOT NULL,
                    execution_mode TEXT NOT NULL,
                    slurm_job_key TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'PREREGISTERED',
                    result_json TEXT NOT NULL DEFAULT '{}',
                    harvested_by_backlog INTEGER NOT NULL DEFAULT 0,
                    gpu_hours_charged REAL NOT NULL DEFAULT -1.0,
                    local_claim_token TEXT NOT NULL DEFAULT '',
                    local_lease_until REAL NOT NULL DEFAULT 0.0,
                    local_owner_pid INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    FOREIGN KEY(project_id) REFERENCES projects(project_id)
                );
                """
            )
            try:
                ver_row = conn.execute("SELECT value FROM schema_meta WHERE key = 'schema_version'").fetchone()
                prev_schema_ver = str(ver_row["value"] or "").strip() if ver_row is not None else ""
                cols = {r["name"] for r in conn.execute("PRAGMA table_info(directives)").fetchall()}
                if "receipt" not in cols:
                    conn.execute("ALTER TABLE directives ADD COLUMN receipt TEXT DEFAULT '';")
                for name, default in (("kind", "task"), ("backlog_item_id", ""), ("reason", "")):
                    if name not in cols:
                        conn.execute(f"ALTER TABLE directives ADD COLUMN {name} TEXT NOT NULL DEFAULT '{default}'")
                conn.execute("CREATE INDEX IF NOT EXISTS directive_controls ON directives(project_id, status, kind)")
                # All resolution paths (including CAS and Slurm harvest) settle receipts in the same transaction.
                conn.execute("""
                    CREATE TRIGGER IF NOT EXISTS settle_directive AFTER UPDATE OF status ON research_backlog
                    WHEN NEW.status IN ('RESOLVED','ESCALATED_TO_PI','AGENT_EXHAUSTED','SPLIT_INTO_SUBTASKS')
                    BEGIN
                        UPDATE directives SET
                            status = CASE WHEN NEW.status = 'RESOLVED' THEN 'COMPLETED' ELSE 'REJECTED' END,
                            receipt = NEW.status || ' ' || NEW.item_id,
                            reason = CASE WHEN NEW.status = 'RESOLVED' THEN ''
                                     ELSE NEW.status || ': ' || NEW.hold_history_json END
                        WHERE project_id = NEW.project_id AND backlog_item_id = NEW.item_id AND status = 'EFFECTIVE';
                    END
                """)
                meta_cols = {r["name"] for r in conn.execute("PRAGMA table_info(project_autopilot_meta)").fetchall()}
                for col_name, col_def in (
                    ("incumbent_epoch_id", "TEXT NOT NULL DEFAULT ''"),
                    ("incumbent_content_sha256", "TEXT NOT NULL DEFAULT ''"),
                    ("promotions_count", "INTEGER NOT NULL DEFAULT 0"),
                    ("no_improve_streak", "INTEGER NOT NULL DEFAULT 0"),
                    ("agent_calls_used", "INTEGER NOT NULL DEFAULT 0"),
                    ("gpu_hours_reserved", "REAL NOT NULL DEFAULT 0.0"),
                ):
                    if col_name not in meta_cols:
                        conn.execute(f"ALTER TABLE project_autopilot_meta ADD COLUMN {col_name} {col_def};")
                sj_cols = {r["name"] for r in conn.execute("PRAGMA table_info(slurm_jobs)").fetchall()}
                if "reserved_gpu_hours" not in sj_cols:
                    conn.execute("ALTER TABLE slurm_jobs ADD COLUMN reserved_gpu_hours REAL NOT NULL DEFAULT 0.0;")
                if "gpu_released" not in sj_cols:
                    conn.execute("ALTER TABLE slurm_jobs ADD COLUMN gpu_released INTEGER NOT NULL DEFAULT 0;")
                if "backlog_item_id" not in sj_cols:
                    conn.execute("ALTER TABLE slurm_jobs ADD COLUMN backlog_item_id TEXT NOT NULL DEFAULT '';")
                if "manifest_json" not in sj_cols:
                    conn.execute("ALTER TABLE slurm_jobs ADD COLUMN manifest_json TEXT NOT NULL DEFAULT '';")
                if "dispatch_token" not in sj_cols:
                    conn.execute("ALTER TABLE slurm_jobs ADD COLUMN dispatch_token TEXT NOT NULL DEFAULT '';")
                if "dispatch_lease_until" not in sj_cols:
                    conn.execute("ALTER TABLE slurm_jobs ADD COLUMN dispatch_lease_until REAL NOT NULL DEFAULT 0.0;")
                if "first_absent_at" not in sj_cols:
                    conn.execute("ALTER TABLE slurm_jobs ADD COLUMN first_absent_at REAL")
                if "queue_misses" not in sj_cols:
                    conn.execute("ALTER TABLE slurm_jobs ADD COLUMN queue_misses INTEGER NOT NULL DEFAULT 0")
                if "gpu_provenance_recorded" not in sj_cols:
                    conn.execute("ALTER TABLE slurm_jobs ADD COLUMN gpu_provenance_recorded INTEGER NOT NULL DEFAULT 0;")
                pe_cols = {r["name"] for r in conn.execute("PRAGMA table_info(preregistered_experiments)").fetchall()}
                added_harvested_col = "harvested_by_backlog" not in pe_cols
                if added_harvested_col:
                    conn.execute("ALTER TABLE preregistered_experiments ADD COLUMN harvested_by_backlog INTEGER NOT NULL DEFAULT 0;")
                if "gpu_hours_charged" not in pe_cols:
                    conn.execute("ALTER TABLE preregistered_experiments ADD COLUMN gpu_hours_charged REAL NOT NULL DEFAULT -1.0;")
                if "local_claim_token" not in pe_cols:
                    conn.execute("ALTER TABLE preregistered_experiments ADD COLUMN local_claim_token TEXT NOT NULL DEFAULT '';")
                if "local_lease_until" not in pe_cols:
                    conn.execute("ALTER TABLE preregistered_experiments ADD COLUMN local_lease_until REAL NOT NULL DEFAULT 0.0;")
                if "local_owner_pid" not in pe_cols:
                    conn.execute("ALTER TABLE preregistered_experiments ADD COLUMN local_owner_pid INTEGER NOT NULL DEFAULT 0;")
                version = int(prev_schema_ver or 0)
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS experiments_by_job "
                    "ON preregistered_experiments(slurm_job_key, execution_mode, project_id)"
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS experiments_by_item "
                    "ON preregistered_experiments(project_id, backlog_item_id, execution_mode, status)"
                )
                conn.execute("CREATE INDEX IF NOT EXISTS jobs_by_scheduler_id ON slurm_jobs(slurm_job_id)")
                conn.execute("CREATE INDEX IF NOT EXISTS jobs_by_item ON slurm_jobs(project_id, backlog_item_id)")
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS experiments_by_state ON preregistered_experiments(execution_mode, status)"
                )
                needs_v5_backfill = added_harvested_col or version < 5
                self._heal_and_migrate_legacy_experiments(conn, backfill_legacy_consumed=needs_v5_backfill)
                if version < 6:
                    conn.execute("INSERT OR REPLACE INTO schema_meta (key, value) VALUES ('schema_version', '6')")
                conn.execute("COMMIT")
            except Exception:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise
        finally:
            conn.close()

    @classmethod
    def _resolution_epoch_owned_by_experiment(
        cls,
        conn: sqlite3.Connection,
        *,
        project_id: str,
        item_id: str,
        exp_id: str,
        src_jkey: str,
        persisted_job_ep: str,
        caller_ep: str,
        cur_res_ep: str,
        attempt_count: int,
    ) -> bool:
        """Verify strict persisted resolution ownership before restoring an `INTEGRATE_EXPERIMENT_RESULTS` follow-up (`R15-03`/`R16-03`)."""
        p_ep = _canon_id(persisted_job_ep)
        c_ep = _canon_id(caller_ep)
        r_ep = _canon_id(cur_res_ep)
        if c_ep and c_ep != p_ep:
            # R16-03: Caller-supplied epoch can never substitute for or contradict a missing/different persisted scheduler epoch!
            return False
        if p_ep and r_ep:
            return p_ep == r_ep
        if p_ep or r_ep:
            return False
        # Legacy exception: BOTH persisted epochs (`p_ep == ''` and `r_ep == ''`) are genuinely empty AND `exp_id` is proven unique owner!
        if int(attempt_count or 0) < 1:
            return False
        exp_cnt = int(
            conn.execute(
                "SELECT COUNT(*) AS c FROM preregistered_experiments WHERE project_id = ? AND backlog_item_id = ?",
                (project_id, item_id),
            ).fetchone()["c"]
        )
        if exp_cnt != 1:
            return False
        other_j_cnt = int(
            conn.execute(
                "SELECT COUNT(*) AS c FROM slurm_jobs WHERE project_id = ? AND backlog_item_id = ? AND job_key != ?",
                (project_id, item_id, src_jkey),
            ).fetchone()["c"]
        )
        return other_j_cnt == 0

    def _heal_and_migrate_legacy_experiments(self, conn: sqlite3.Connection, *, backfill_legacy_consumed: bool) -> None:
        """Heal legacy `PREREGISTERED` Slurm rows (`R14-02`), recover abandoned `RUNNING_LOCAL` claims (`R15-05`), & backfill `v4` history (`R14-01`/`R15-01`)."""
        now = time.time()
        # 0. R15-05: Recover any abandoned `RUNNING_LOCAL` claims (expired lease or dead PID) on ledger initialization!
        loc_rows = conn.execute(
            """
            SELECT exp_id, project_id, local_lease_until, local_owner_pid
            FROM preregistered_experiments
            WHERE execution_mode = 'local_cpu' AND status = 'RUNNING_LOCAL'
            """
        ).fetchall()
        for lr in loc_rows:
            if _is_local_claim_abandoned(dict(lr), now):
                conn.execute(
                    """
                    UPDATE preregistered_experiments
                    SET status = 'LOCAL_ABORTED', local_lease_until = 0.0, updated_at = ?
                    WHERE exp_id = ? AND project_id = ? AND status = 'RUNNING_LOCAL'
                    """,
                    (now, str(lr["exp_id"]), str(lr["project_id"])),
                )

        # 1. R14-02: Heal any Slurm `PREREGISTERED` row whose matching `slurm_jobs` row proves scheduler acceptance!
        prereg_rows = conn.execute(
            """
            SELECT exp_id, project_id
            FROM preregistered_experiments
            WHERE execution_mode = 'slurm' AND status = 'PREREGISTERED' AND harvested_by_backlog = 0
            """
        ).fetchall()
        for pr_r in prereg_rows:
            pid = str(pr_r["project_id"])
            eid = str(pr_r["exp_id"])
            _, jr, bid, _, conflict = self._validate_slurm_owners(conn, pid, eid, "")
            if not conflict and slurm_job_has_scheduler_acceptance(jr):
                eff_jk = jr["job_key"]
                conn.execute(
                    """UPDATE preregistered_experiments SET status = 'RUNNING', slurm_job_key = ?,
                       backlog_item_id = ?, updated_at = ? WHERE exp_id = ? AND project_id = ?""",
                    (eff_jk, bid, now, eid, pid),
                )
                if bid and not jr["backlog_item_id"]:
                    conn.execute(
                        "UPDATE slurm_jobs SET backlog_item_id = ?, updated_at = ? WHERE job_key = ? AND project_id = ?",
                        (bid, now, eff_jk, pid),
                    )
                if bid:
                    conn.execute(
                        """
                        UPDATE research_backlog
                        SET status = 'IN_FLIGHT_SLURM', updated_at = ?
                        WHERE item_id = ? AND project_id = ? AND status IN ('OPEN', 'OPEN_RETRY')
                        """,
                        (now, bid, pid),
                    )

        # 2. R14-01, R14-03 & R15-03: Mark ALREADY-CONSUMED historical rows `harvested_by_backlog = 1`
        # while leaving genuinely interrupted harvests (`IN_FLIGHT_SLURM` failure or owned `RESOLVED` missing `INTEGRATE_EXPERIMENT_RESULTS`) at `0`!
        if backfill_legacy_consumed:
            all_pe = conn.execute(
                "SELECT rowid, exp_id, project_id, backlog_item_id, execution_mode, slurm_job_key, status, updated_at, created_at FROM preregistered_experiments"
            ).fetchall()
            latest_by_item: dict[tuple[str, str], str] = {}
            has_live_by_item: set[tuple[str, str]] = set()
            for r in sorted(all_pe, key=lambda x: (float(x["updated_at"] or 0.0), float(x["created_at"] or 0.0), int(x["rowid"]))):
                k_item = (str(r["project_id"]), r["backlog_item_id"])
                if r["execution_mode"] == "slurm":
                    latest_by_item[k_item] = str(r["exp_id"])
                    st_u = r["status"]
                    if st_u in (SLURM_HOLD_STATES | SLURM_ACTIVE_STATES):
                        has_live_by_item.add(k_item)

            for r in all_pe:
                eid = str(r["exp_id"])
                pid = str(r["project_id"])
                bid = r["backlog_item_id"]
                emode = r["execution_mode"]
                est = r["status"]
                if emode != "slurm":
                    if est not in ("", "PREREGISTERED", "RUNNING_LOCAL"):
                        conn.execute("UPDATE preregistered_experiments SET harvested_by_backlog = 1 WHERE exp_id = ?", (eid,))
                    continue
                if est in (SLURM_HOLD_STATES | SLURM_ACTIVE_STATES | {"", "PREREGISTERED"}):
                    continue
                if est in SLURM_ABORT_STATES:
                    conn.execute("UPDATE preregistered_experiments SET harvested_by_backlog = 1 WHERE exp_id = ?", (eid,))
                    continue
                _, jr, bid, bl_r, conflict = self._validate_slurm_owners(conn, pid, eid, "")
                if conflict or not bl_r:
                    continue
                bl_st = bl_r["status"]
                if est in ("COMPLETED_VERIFIED", "NULL_OR_NEGATIVE_VERIFIED"):
                    if bl_st == "IN_FLIGHT_SLURM":
                        continue
                    integ_r = conn.execute(
                        "SELECT 1 FROM research_backlog WHERE project_id = ? AND action_type = 'INTEGRATE_EXPERIMENT_RESULTS' AND anchor_locator = ?",
                        (pid, eid),
                    ).fetchone()
                    if bl_st == "RESOLVED" and integ_r is None:
                        eff_jk = r["slurm_job_key"] or _default_job_key(pid, eid)
                        jb_ep = jr["epoch_id"] if jr is not None else ""
                        bl_ep = bl_r["resolution_epoch_id"]
                        if self._resolution_epoch_owned_by_experiment(
                            conn,
                            project_id=pid,
                            item_id=bid,
                            exp_id=eid,
                            src_jkey=eff_jk,
                            persisted_job_ep=jb_ep,
                            caller_ep="",
                            cur_res_ep=bl_ep,
                            attempt_count=int(bl_r["attempt_count"] or 0),
                        ):
                            continue
                    conn.execute("UPDATE preregistered_experiments SET harvested_by_backlog = 1 WHERE exp_id = ?", (eid,))
                    continue
                k_item = (pid, bid)
                is_interrupted_inflight = (
                    bl_st == "IN_FLIGHT_SLURM"
                    and k_item not in has_live_by_item
                    and latest_by_item.get(k_item) == eid
                    and float(r["updated_at"] or 0.0) >= float(bl_r["updated_at"] or 0.0) - 1e-6
                )
                if not is_interrupted_inflight:
                    conn.execute("UPDATE preregistered_experiments SET harvested_by_backlog = 1 WHERE exp_id = ?", (eid,))

    @staticmethod
    def _append_event_in_tx(
        conn: sqlite3.Connection,
        *,
        project_id: str,
        event_type: str,
        payload: dict[str, Any],
        ts: float,
    ) -> str:
        payload_json = json.dumps(payload, sort_keys=True, ensure_ascii=False)
        row = conn.execute("SELECT event_hash FROM event_chain ORDER BY seq DESC LIMIT 1").fetchone()
        prev_hash = str(row["event_hash"]) if row else ("0" * 64)
        digest_input = f"{prev_hash}|{ts:.6f}|{project_id}|{event_type}|{payload_json}".encode("utf-8")
        ev_hash = hashlib.sha256(digest_input).hexdigest()
        conn.execute(
            """
            INSERT INTO event_chain (ts, project_id, event_type, payload_json, prev_hash, event_hash)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (ts, project_id, event_type, payload_json, prev_hash, ev_hash),
        )
        return ev_hash

    def append_event(self, project_id: str, event_type: str, payload: dict[str, Any]) -> str:
        """Append a cryptographically hash-chained event inside an atomic `BEGIN IMMEDIATE` write lock."""
        project_id = self._project_ref(project_id)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            ts = time.time()
            ev_hash = self._append_event_in_tx(conn, project_id=project_id, event_type=event_type, payload=payload, ts=ts)
            conn.execute("COMMIT")
            return ev_hash
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()


    def verify_chain_integrity(self) -> bool:
        """Verify that zero historical events in `event_chain` were tampered with or deleted."""
        conn = self._connect()
        try:
            rows = conn.execute("SELECT * FROM event_chain ORDER BY seq ASC").fetchall()
        finally:
            conn.close()

        expected_prev = "0" * 64
        for row in rows:
            if row["prev_hash"] != expected_prev:
                return False
            digest_input = (
                f"{row['prev_hash']}|{row['ts']:.6f}|{row['project_id']}|"
                f"{row['event_type']}|{row['payload_json']}"
            ).encode("utf-8")
            if hashlib.sha256(digest_input).hexdigest() != row["event_hash"]:
                return False
            expected_prev = row["event_hash"]
        return True

    def ingest_spool_events(self) -> int:
        """Ingest atomic `.json` / `.jsonl` event files published by compute nodes without losing events."""
        ingested = 0
        candidates = sorted(
            p
            for p in list(self.events_dir.glob("*.json")) + list(self.events_dir.glob("*.jsonl"))
            if not p.name.startswith(".tmp_")
        )
        for jf in candidates:
            conn = self._connect()
            try:
                seen = conn.execute(
                    "SELECT 1 FROM ingested_spool_files WHERE spool_filename = ?",
                    (jf.name,),
                ).fetchone()
            finally:
                conn.close()
            if seen is not None:
                continue

            raw_lines = [ln.strip() for ln in jf.read_text(encoding="utf-8", errors="ignore").splitlines() if ln.strip()]
            parsed_events: list[dict[str, Any]] = []
            malformed = False
            for line in raw_lines:
                try:
                    parsed_events.append(json.loads(line))
                except json.JSONDecodeError:
                    malformed = True
                    break
            if malformed:
                # Skip partially written file until writer completes
                continue

            for ev in parsed_events:
                proj = str(ev.get("project_id", "_cluster"))
                etype = str(ev.get("event", "slurm_event"))
                self.append_event(proj, etype, ev)
                ingested += 1

            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute(
                    "INSERT OR IGNORE INTO ingested_spool_files (spool_filename, ingested_at) VALUES (?, ?)",
                    (jf.name, time.time()),
                )
                conn.execute("COMMIT")
            finally:
                conn.close()
            done_marker = jf.with_name(f"{jf.name}.ingested")
            if not done_marker.exists():
                try:
                    jf.rename(done_marker)
                except OSError:
                    pass
        return ingested

    def register_project(
        self,
        project_id: str,
        title: str,
        entry_mode: str,
        target_venue: str,
        playbook: str,
        workspace_dir: Path,
        stage: str = "stage1_charter_killtest",
    ) -> None:
        project_id = self._project_ref(project_id)
        playbook = _canon_id(playbook)
        entry_mode = _canon_enum(entry_mode, lower=True)
        stage = _canon_enum(stage, lower=True)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            now = time.time()
            conn.execute(
                """
                INSERT INTO projects
                (project_id, title, entry_mode, target_venue, playbook, stage, status, workspace_dir, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)
                ON CONFLICT(project_id) DO UPDATE SET
                    title = excluded.title,
                    entry_mode = excluded.entry_mode,
                    target_venue = excluded.target_venue,
                    playbook = excluded.playbook,
                    stage = excluded.stage,
                    workspace_dir = excluded.workspace_dir,
                    updated_at = excluded.updated_at
                """,
                (project_id, title, entry_mode, target_venue, playbook, stage, str(workspace_dir), now, now),
            )
            conn.execute("COMMIT")
        finally:
            conn.close()

        self.append_event(
            project_id,
            "project_registered",
            {"title": title, "entry_mode": entry_mode, "target_venue": target_venue, "playbook": playbook},
        )
        self.backup_snapshot(tag=f"{project_id}_{stage}")

    def upsert_hypothesis(
        self,
        hypothesis_id: str,
        project_id: str,
        playbook: str,
        summary: str,
        status: str = "running",
        failure_reason: str = "",
        metrics: dict[str, Any] | None = None,
    ) -> None:
        """Record active tournament hypothesis or silently bury failed routes in the Graveyard."""
        project_id = self._project_ref(project_id)
        hypothesis_id = _canon_id(hypothesis_id)
        playbook = _canon_id(playbook)
        status = _canon_enum(status, lower=True)
        now = time.time()
        m_json = json.dumps(metrics or {}, sort_keys=True, ensure_ascii=False)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            updated = conn.execute(
                """
                INSERT INTO hypotheses
                (hypothesis_id, project_id, playbook, summary, status, failure_reason, metrics_json, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(hypothesis_id) DO UPDATE SET
                    playbook = excluded.playbook,
                    summary = excluded.summary,
                    status = excluded.status,
                    failure_reason = excluded.failure_reason,
                    metrics_json = excluded.metrics_json,
                    updated_at = excluded.updated_at
                WHERE hypotheses.project_id = excluded.project_id
                """,
                (hypothesis_id, project_id, playbook, summary, status, failure_reason, m_json, now),
            )
            if not updated.rowcount:
                raise ValueError(f"Hypothesis {hypothesis_id!r} belongs to another project.")
            conn.execute("COMMIT")
        finally:
            conn.close()

        self.append_event(
            project_id,
            f"hypothesis_{status}",
            {"hypothesis_id": hypothesis_id, "playbook": playbook, "failure_reason": failure_reason},
        )

    def register_sealed_holdout(self, project_id: str, holdout_bytes_or_path: bytes | Path) -> str:
        """Immutably lock test-set SHA-256 at project start (refuses resetting `opened_count`!)."""
        project_id = self._project_ref(project_id)
        if isinstance(holdout_bytes_or_path, Path):
            digest = hashlib.sha256(holdout_bytes_or_path.read_bytes()).hexdigest()
        else:
            digest = hashlib.sha256(holdout_bytes_or_path).hexdigest()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute(
                "SELECT holdout_sha256, opened_count FROM sealed_holdouts WHERE project_id = ?",
                (project_id,),
            ).fetchone()
            if existing is not None:
                conn.execute("ROLLBACK")
                if existing["holdout_sha256"] != digest:
                    raise RuntimeError(
                        f"Immutable holdout violation: project {project_id} already sealed a different test set!"
                    )
                if int(existing["opened_count"]) > 0:
                    raise RuntimeError(
                        f"Immutable holdout violation: project {project_id} holdout was already opened and cannot be re-sealed!"
                    )
                return digest
            conn.execute(
                "INSERT INTO sealed_holdouts (project_id, holdout_sha256, opened_count) VALUES (?, ?, 0)",
                (project_id, digest),
            )
            conn.execute("COMMIT")
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()

        self.append_event(project_id, "holdout_sealed", {"holdout_sha256": digest})
        return digest

    def open_sealed_holdout_once(
        self,
        project_id: str,
        hypothesis_id: str,
        current_sha256: str,
        allow_static_guard: bool = False,
    ) -> None:
        """Atomically allow at most ONE final evaluation on the sealed holdout after blind audit passes."""
        project_id = self._project_ref(project_id)
        hypothesis_id = _canon_id(hypothesis_id)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM sealed_holdouts WHERE project_id = ?",
                (project_id,),
            ).fetchone()
            if row is None:
                raise RuntimeError(f"No sealed holdout registered for project {project_id}")
            if row["holdout_sha256"] != current_sha256:
                raise RuntimeError("Sealed holdout SHA-256 mismatch! Test set was altered.")
            if int(row["opened_count"]) >= 1:
                raise RuntimeError(
                    f"Reusable-holdout violation: sealed test set for {project_id} was already opened once "
                    f"by {row['opened_by_hypothesis']}!"
                )

            if allow_static_guard:
                audit_row = conn.execute(
                    """
                    SELECT verdict FROM blind_audit_seals
                    WHERE project_id = ? AND hypothesis_id = ? AND verdict = 'PASS'
                    """,
                    (project_id, hypothesis_id),
                ).fetchone()
            else:
                audit_row = conn.execute(
                    """
                    SELECT verdict FROM blind_audit_seals
                    WHERE project_id = ? AND hypothesis_id = ? AND verdict = 'PASS' AND is_authenticated_cli = 1
                    """,
                    (project_id, hypothesis_id),
                ).fetchone()
            if audit_row is None:
                raise RuntimeError(
                    f"Hypothesis {hypothesis_id} cannot unseal holdout before passing authenticated Phase-1 blind audit!"
                )

            cur = conn.execute(
                """
                UPDATE sealed_holdouts
                SET opened_count = 1, opened_by_hypothesis = ?, opened_at = ?
                WHERE project_id = ? AND opened_count = 0
                """,
                (hypothesis_id, time.time(), project_id),
            )
            if cur.rowcount != 1:
                raise RuntimeError("Concurrent holdout unseal race rejected!")
            conn.execute("COMMIT")
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()

        self.append_event(project_id, "holdout_unsealed_once", {"hypothesis_id": hypothesis_id})

    def record_blind_audit_seal(
        self,
        project_id: str,
        hypothesis_id: str,
        auditor_model: str,
        raw_evidence_bytes: bytes,
        verdict: str,
        findings: dict[str, Any],
        is_authenticated_cli: bool = False,
    ) -> str:
        """Immutably seal Phase-1 blind technical/math audit bound to `(project_id, hypothesis_id, evidence_sha)`."""
        project_id = self._project_ref(project_id)
        hypothesis_id = _canon_id(hypothesis_id)
        verdict = _canon_enum(verdict)
        ev_sha = hashlib.sha256(raw_evidence_bytes).hexdigest()
        bind_sha = hashlib.sha256(f"{project_id}|{hypothesis_id}|{auditor_model}|{ev_sha}".encode("utf-8")).hexdigest()
        seal_id = f"seal-{bind_sha[:14]}"
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                INSERT INTO blind_audit_seals
                (seal_id, project_id, hypothesis_id, auditor_model, is_authenticated_cli, raw_evidence_sha256, verdict, findings_json, sealed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    seal_id,
                    project_id,
                    hypothesis_id,
                    auditor_model,
                    1 if is_authenticated_cli else 0,
                    ev_sha,
                    verdict,
                    json.dumps(findings, ensure_ascii=False),
                    time.time(),
                ),
            )
            conn.execute("COMMIT")
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()

        self.append_event(
            project_id,
            "blind_audit_sealed",
            {
                "seal_id": seal_id,
                "hypothesis_id": hypothesis_id,
                "auditor_model": auditor_model,
                "authenticated_cli": is_authenticated_cli,
                "verdict": verdict,
            },
        )
        return seal_id

    def import_vendor_health(self, path: Path, models: dict[str, str]) -> None:
        """Import live legacy cooldowns once. A stale hint must never replace newer ledger state."""
        if not path.is_file():
            return
        key = "vendor_hint_" + hashlib.sha256(str(path.resolve()).encode()).hexdigest()
        with closing(self._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute("SELECT 1 FROM schema_meta WHERE key=?", (key,)).fetchone():
                return
            try:
                hints = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return
            if not isinstance(hints, dict):
                return
            for vendor, model in models.items():
                entry = hints.get(vendor)
                if not isinstance(entry, dict):
                    continue
                until = entry.get("cooldown_until")
                if type(until) in (int, float) and math.isfinite(until) and until > time.time():
                    row = conn.execute("SELECT state_json FROM vendor_health WHERE vendor=? AND model=?",
                                       (vendor, model)).fetchone()
                    state = json.loads(row[0]) if row else {}
                    if until > state.get("cooldown_until", 0):
                        state["cooldown_until"] = until
                        if state.get("status") != "CONFIG_BLOCKED":
                            state["status"] = "COOLDOWN"
                        conn.execute("INSERT OR REPLACE INTO vendor_health VALUES (?,?,?)",
                                     (vendor, model, json.dumps(state)))
            conn.execute("INSERT INTO schema_meta(key,value) VALUES (?, '1')", (key,))
            conn.execute("COMMIT")

    def vendor_health(self, models: dict[str, str]) -> dict[str, dict[str, Any]]:
        with closing(self._connect()) as conn:
            return {v: json.loads(state) for v, m, state in conn.execute("SELECT * FROM vendor_health")
                    if models.get(v, "") == m}

    def save_vendor_health(self, vendor: str, model: str, state: dict[str, Any]) -> None:
        with closing(self._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT state_json FROM vendor_health WHERE vendor=? AND model=?", (vendor, model)).fetchone()
            # A concurrent success from an already running call cannot clear a newer cooldown.
            previous = json.loads(row[0]) if row else {}
            if previous.get("cooldown_until", 0) > max(time.time(), state["cooldown_until"]):
                if state["status"] != "CONFIG_BLOCKED":
                    return
                state = {**state, "cooldown_until": previous["cooldown_until"]}
            conn.execute("INSERT OR REPLACE INTO vendor_health VALUES (?,?,?)", (vendor, model, json.dumps(state)))
            conn.execute("COMMIT")

    def reset_vendor_config(self, vendor: str) -> int:
        """Clear auth/config blocks for this vendor's models without changing quota expiry."""
        with closing(self._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            count = 0
            rows = conn.execute("SELECT model, state_json FROM vendor_health WHERE vendor=?", (vendor,)).fetchall()
            for model, raw in rows:
                state = json.loads(raw)
                if state.get("status") != "CONFIG_BLOCKED":
                    continue
                state["status"] = "COOLDOWN" if state.get("cooldown_until", 0) > time.time() else "HEALTHY"
                state.pop("failure_kind", None)
                state.pop("reason", None)
                conn.execute("UPDATE vendor_health SET state_json=? WHERE vendor=? AND model=?",
                             (json.dumps(state), vendor, model))
                count += 1
            conn.execute("COMMIT")
            return count

    def record_agent_invocation(self, project_id: str, vendor: str, model: str, effort: str, role: str,
                                latency_sec: float, status: str, evidence: dict[str, Any]) -> None:
        usage = evidence.get("usage") or evidence.get("token_usage")
        retries = evidence.get("retries", 0)
        with closing(self._connect()) as conn:
            conn.execute("""INSERT INTO agent_invocations
                         (project_id,vendor,model,effort,role,latency_sec,retries,usage_json,status,created_at)
                         VALUES (?,?,?,?,?,?,?,?,?,?)""",
                         (project_id, vendor, model, effort, role, latency_sec, retries if type(retries) is int else 0,
                          json.dumps(usage) if usage is not None else None, status, time.time()))

    @staticmethod
    def _controls(conn: sqlite3.Connection, project_id: str) -> dict[str, Any]:
        rows = conn.execute("SELECT kind, message FROM directives WHERE project_id=? AND status='EFFECTIVE' AND kind!='task'",
                            (project_id,))
        values = dict(rows)
        return {"paused": values.get("paused") == "pause", **{k: values.get(k, "") for k in ("guidance", "executor", "effort")}}

    def effective_controls(self, project_id: str) -> dict[str, Any]:
        with closing(self._connect()) as conn:
            return self._controls(conn, self._project_ref(project_id))

    def steer(self, project_id: str, kind: str, value: str = "") -> int:
        return self.steer_with_receipt(project_id, kind, value)["directive_id"]

    def steer_with_receipt(self, project_id: str, kind: str, value: str = "") -> dict[str, Any]:
        """Only accepted controls supersede the previous effective directive."""
        if kind in ("pause", "resume"):
            kind, value = "paused", kind
        choices = {"paused": ("pause", "resume"), "executor": ("astra", "opus", "carbon"),
                   "effort": ("low", "medium", "high")}
        value = value.strip()
        if not value or (kind != "guidance" and value not in choices.get(kind, ())):
            raise ValueError("Invalid steering control or value")
        reason = ""
        if kind == "guidance" and not enforce_authority_precedence("T1", [value]):
            reason = "Guidance conflicts with T0 integrity rules."
        status = "REJECTED" if reason else "EFFECTIVE"
        project_id = self._project_ref(project_id)
        with closing(self._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            if not conn.execute("SELECT 1 FROM projects WHERE project_id=?", (project_id,)).fetchone():
                raise ValueError(f"Unknown project {project_id!r}")
            now = time.time()
            if not reason:
                conn.execute("""UPDATE directives SET status='COMPLETED', reason='Superseded'
                                WHERE project_id=? AND kind=? AND status='EFFECTIVE'""", (project_id, kind))
            did = conn.execute("""INSERT INTO directives(project_id, kind, message, status, created_at, applied_at, receipt, reason)
                                  VALUES (?,?,?,?,?,?,'steer',?)""",
                               (project_id, kind, value, status, now, 0 if reason else now, reason)).lastrowid
            conn.execute("COMMIT")
        self.append_event(project_id, "pi_control_" + status.lower(), {"directive_id": did, "kind": kind, "value": value})
        return {"directive_id": int(did), "status": status, **({"reason": reason} if reason else {})}

    def queue_directive(self, project_id: str, message: str) -> int:
        """Queue a non-disruptive PI steering note/idea for the next safe stage checkpoint."""
        project_id = self._project_ref(project_id)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            now = time.time()
            cur = conn.execute(
                "INSERT INTO directives (project_id, message, status, created_at, receipt) VALUES (?, ?, 'RECEIVED', ?, 'queued')",
                (project_id, message, now),
            )
            did = int(cur.lastrowid)
            conn.execute("COMMIT")
        finally:
            conn.close()

        self.append_event(project_id, "pi_directive_queued", {"directive_id": did, "message": message})
        return did

    def consume_queued_directives(self, project_id: str, stage_name: str) -> list[dict[str, Any]]:
        """Atomically consume queued PI directives at a safe stage boundary with persisted execution receipts."""
        project_id = self._project_ref(project_id)
        now = time.time()
        consumed: list[dict[str, Any]] = []
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute(
                """SELECT directive_id, message FROM directives WHERE project_id=? AND kind='task'
                   AND (status IN ('queued','RECEIVED') OR (? AND status='EFFECTIVE' AND backlog_item_id=''))
                   ORDER BY directive_id""", (project_id, stage_name == "closed_loop_backlog_sync"),
            ).fetchall()
            for r in rows:
                did = int(r["directive_id"])
                receipt = f"effective_at_{stage_name}_{int(now)}"
                conn.execute(
                    "UPDATE directives SET status = 'EFFECTIVE', receipt = ?, applied_at = ? WHERE directive_id = ?",
                    (receipt, now, did),
                )
                consumed.append({"directive_id": did, "message": str(r["message"]), "status": "EFFECTIVE", "receipt": receipt})
            conn.execute("COMMIT")
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()

        for item in consumed:
            self.append_event(project_id, "pi_directive_effective", item)
        return consumed

    def update_project_stage(self, project_id: str, new_stage: str, status: str = "active") -> None:
        project_id = self._project_ref(project_id)
        new_stage = _canon_enum(new_stage, lower=True)
        status = _canon_enum(status, lower=True)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            now = time.time()
            conn.execute(
                "UPDATE projects SET stage = ?, status = ?, updated_at = ? WHERE project_id = ?",
                (new_stage, status, now, project_id),
            )
            conn.execute("COMMIT")
        finally:
            conn.close()

        self.append_event(project_id, "stage_transition", {"stage": new_stage, "status": status})
        self.backup_snapshot(tag=f"{project_id}_{new_stage}")

    def count_portfolio_trials(self, project_id: str) -> dict[str, Any]:
        """Return total Stage-3 hypothesis trials `M` (surviving + graveyard) and Holm-Bonferroni alpha multiplier."""
        project_id = self._project_ref(project_id)
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT status FROM hypotheses WHERE project_id = ?",
                (project_id,),
            ).fetchall()
        finally:
            conn.close()

        m_total = max(1, len(rows))
        graveyard_count = sum(1 for r in rows if r["status"] == "graveyard")
        return {
            "total_hypothesis_trials_M": m_total,
            "graveyard_count": graveyard_count,
            "bonferroni_alpha_005": round(0.05 / m_total, 6),
        }

    def list_projects(self) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute("SELECT * FROM projects ORDER BY updated_at DESC").fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                hyps = conn.execute(
                    "SELECT hypothesis_id, playbook, summary, status, failure_reason FROM hypotheses WHERE project_id = ?",
                    (r["project_id"],),
                ).fetchall()
                d["hypotheses"] = [dict(h) for h in hyps]
                dirs = conn.execute(
                    "SELECT directive_id, kind, message, status, receipt, reason, backlog_item_id FROM directives WHERE project_id = ? ORDER BY directive_id DESC",
                    (r["project_id"],),
                ).fetchall()
                d["directives"] = [dict(x) for x in dirs]
                d["controls"] = self._controls(conn, r["project_id"])
                meta_row = conn.execute(
                    "SELECT * FROM project_autopilot_meta WHERE project_id = ?",
                    (r["project_id"],),
                ).fetchone()
                d["autopilot"] = dict(meta_row) if meta_row else {
                    "project_id": r["project_id"],
                    "scope": "full",
                    "empirical_design": "auto",
                    "work_state": "IDLE",
                    "baseline_tree_sha256": "",
                    "latest_epoch_id": "",
                    "last_heartbeat_at": 0.0,
                    "last_summary": "",
                }
                chk_rows = conn.execute(
                    "SELECT item_id, status, evidence_sha256, summary, artifact_path, updated_at FROM project_checklists WHERE project_id = ? ORDER BY item_id ASC",
                    (r["project_id"],),
                ).fetchall()
                d["checklist"] = [dict(c) for c in chk_rows]
                job_rows = conn.execute(
                    "SELECT job_key, slurm_job_id, epoch_id, script_path, state, exit_code, reserved_gpu_hours, gpu_released, backlog_item_id, manifest_json, dispatch_token, dispatch_lease_until, submitted_at, updated_at FROM slurm_jobs WHERE project_id = ? ORDER BY submitted_at DESC",
                    (r["project_id"],),
                ).fetchall()
                d["slurm_jobs"] = [dict(j) for j in job_rows]
                bl_rows = conn.execute(
                    "SELECT * FROM research_backlog WHERE project_id = ? ORDER BY tier ASC, ev_score DESC, created_at ASC",
                    (r["project_id"],),
                ).fetchall()
                d["backlog"] = [dict(b) for b in bl_rows]
                ep_rows = conn.execute(
                    "SELECT * FROM candidate_epochs WHERE project_id = ? ORDER BY created_at DESC LIMIT 25",
                    (r["project_id"],),
                ).fetchall()
                d["epochs"] = [dict(e) for e in ep_rows]
                exp_rows = conn.execute(
                    "SELECT * FROM preregistered_experiments WHERE project_id = ? ORDER BY created_at DESC",
                    (r["project_id"],),
                ).fetchall()
                d["experiments"] = [dict(ex) for ex in exp_rows]
                out.append(d)
            return out
        finally:
            conn.close()


    def upsert_autopilot_meta(
        self,
        project_id: str,
        *,
        scope: str | None = None,
        empirical_design: str | None = None,
        work_state: str | None = None,
        baseline_tree_sha256: str | None = None,
        latest_epoch_id: str | None = None,
        last_summary: str | None = None,
    ) -> None:
        project_id = self._project_ref(project_id)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            now = time.time()
            cur = conn.execute(
                "SELECT * FROM project_autopilot_meta WHERE project_id = ?",
                (project_id,),
            ).fetchone()
            prev = dict(cur) if cur else {}
            conn.execute(
                """
                INSERT INTO project_autopilot_meta
                (project_id, scope, empirical_design, work_state, baseline_tree_sha256, latest_epoch_id, last_heartbeat_at, last_summary)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(project_id) DO UPDATE SET
                    scope = excluded.scope,
                    empirical_design = excluded.empirical_design,
                    work_state = excluded.work_state,
                    baseline_tree_sha256 = excluded.baseline_tree_sha256,
                    latest_epoch_id = excluded.latest_epoch_id,
                    last_heartbeat_at = excluded.last_heartbeat_at,
                    last_summary = excluded.last_summary
                """,
                (
                    project_id,
                    _canon_enum(scope, lower=True) if scope is not None else prev.get("scope", "full"),
                    _canon_enum(empirical_design, lower=True) if empirical_design is not None else prev.get("empirical_design", "auto"),
                    _canon_enum(work_state) if work_state is not None else prev.get("work_state", "IDLE"),
                    baseline_tree_sha256 if baseline_tree_sha256 is not None else prev.get("baseline_tree_sha256", ""),
                    _canon_id(latest_epoch_id) if latest_epoch_id is not None else prev.get("latest_epoch_id", ""),
                    now,
                    last_summary if last_summary is not None else prev.get("last_summary", ""),
                ),
            )
            conn.execute("COMMIT")
        finally:
            conn.close()


    def upsert_checklist_item(
        self,
        project_id: str,
        item_id: str,
        status: str,
        summary: str,
        evidence_sha256: str = "",
        artifact_path: str = "",
    ) -> None:
        project_id = self._project_ref(project_id)
        item_id = _canon_id(item_id)
        status = _canon_enum(status)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            now = time.time()
            conn.execute(
                """
                INSERT INTO project_checklists
                (project_id, item_id, status, evidence_sha256, summary, artifact_path, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(project_id, item_id) DO UPDATE SET
                    status = excluded.status,
                    evidence_sha256 = excluded.evidence_sha256,
                    summary = excluded.summary,
                    artifact_path = excluded.artifact_path,
                    updated_at = excluded.updated_at
                """,
                (project_id, item_id, status, evidence_sha256, summary, artifact_path, now),
            )
            conn.execute("COMMIT")
        finally:
            conn.close()


    def upsert_slurm_job(
        self,
        job_key: str,
        project_id: str,
        script_path: str,
        state: str,
        slurm_job_id: str = "",
        epoch_id: str = "",
        exit_code: str = "",
        reserved_gpu_hours: float | None = None,
        backlog_item_id: str | None = None,
        manifest_json: str | None = None,
        allow_terminal_overwrite: bool = False,
    ) -> None:
        project_id = self._project_ref(project_id)
        job_key = _canon_id(job_key)
        slurm_job_id = _canon_id(slurm_job_id)
        epoch_id = _canon_id(epoch_id)
        state = _canon_enum(state)
        now = time.time()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute(
                "SELECT project_id, state, submitted_at, slurm_job_id, reserved_gpu_hours, backlog_item_id, manifest_json FROM slurm_jobs WHERE job_key = ?",
                (job_key,),
            ).fetchone()
            if existing and existing["project_id"] != project_id:
                raise ValueError(f"Job {job_key!r} belongs to another project.")
            if existing is not None and not allow_terminal_overwrite:
                cur_st_norm = existing["state"]
                if is_slurm_terminal_state(cur_st_norm) and state != cur_st_norm:
                    conn.execute("COMMIT")
                    return
                if (cur_st_norm in SLURM_ACTIVE_STATES) and (state in SLURM_HOLD_STATES):
                    conn.execute("COMMIT")
                    return
            sub_at = float(existing["submitted_at"]) if existing else now
            jid = slurm_job_id or (str(existing["slurm_job_id"]) if existing else "")
            res_gpu = (
                max(0.0, float(reserved_gpu_hours))
                if reserved_gpu_hours is not None
                else (float(existing["reserved_gpu_hours"] or 0.0) if existing else 0.0)
            )
            b_id = _canon_id(backlog_item_id) if backlog_item_id is not None else (str(existing["backlog_item_id"] or "") if existing else "")
            m_js = manifest_json if manifest_json is not None else (str(existing["manifest_json"] or "") if existing else "")
            conn.execute(
                """
                INSERT INTO slurm_jobs
                (job_key, project_id, slurm_job_id, epoch_id, script_path, state, exit_code, reserved_gpu_hours, gpu_provenance_recorded, backlog_item_id, manifest_json, submitted_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_key) DO UPDATE SET
                    slurm_job_id = excluded.slurm_job_id,
                    queue_misses = 0,
                    state = excluded.state,
                    exit_code = excluded.exit_code,
                    reserved_gpu_hours = excluded.reserved_gpu_hours,
                    gpu_provenance_recorded = CASE WHEN excluded.reserved_gpu_hours > 0.0 THEN 1 ELSE slurm_jobs.gpu_provenance_recorded END,
                    backlog_item_id = CASE WHEN excluded.backlog_item_id != '' THEN excluded.backlog_item_id ELSE slurm_jobs.backlog_item_id END,
                    manifest_json = CASE WHEN excluded.manifest_json != '' THEN excluded.manifest_json ELSE slurm_jobs.manifest_json END,
                    updated_at = excluded.updated_at
                """,
                (job_key, project_id, jid, epoch_id, script_path, state, exit_code, res_gpu, 1 if res_gpu > 0.0 else 0, b_id, m_js, sub_at, now),
            )
            conn.execute("COMMIT")
        finally:
            conn.close()


    def seed_or_get_incumbent_pointer(
        self,
        project_id: str,
        seed_epoch_id: str,
        seed_content_sha256: str,
        worktree_dir: str,
    ) -> dict[str, str]:
        """Atomically initialize `epoch_000_v0` as the project's incumbent candidate if none exists yet."""
        project_id = self._project_ref(project_id)
        seed_epoch_id = _canon_id(seed_epoch_id)
        if not seed_epoch_id:
            raise ValueError("seed_epoch_id must be non-empty.")
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            now = time.time()
            row = conn.execute(
                "SELECT incumbent_epoch_id, incumbent_content_sha256 FROM project_autopilot_meta WHERE project_id = ?",
                (project_id,),
            ).fetchone()
            if row and str(row["incumbent_epoch_id"]):
                cur_ep = conn.execute(
                    "SELECT worktree_dir FROM candidate_epochs WHERE project_id = ? AND epoch_id = ?",
                    (project_id, row["incumbent_epoch_id"]),
                ).fetchone()
                conn.execute("COMMIT")
                return {
                    "incumbent_epoch_id": str(row["incumbent_epoch_id"]),
                    "incumbent_content_sha256": str(row["incumbent_content_sha256"]),
                    "worktree_dir": str(cur_ep["worktree_dir"]) if cur_ep else worktree_dir,
                }
            seed = conn.execute(
                "SELECT verdict, content_sha256, worktree_dir FROM candidate_epochs WHERE project_id = ? AND epoch_id = ?",
                (project_id, seed_epoch_id),
            ).fetchone()
            if seed:
                if seed["verdict"] != "SEED":
                    raise RuntimeError(f"Seed epoch conflict: `{seed_epoch_id}` is an existing {seed['verdict']} trial.")
                seed_content_sha256 = seed["content_sha256"]
                worktree_dir = seed["worktree_dir"]
            else:
                conn.execute(
                    """
                    INSERT INTO candidate_epochs
                    (project_id, epoch_id, parent_epoch_id, content_sha256, worktree_dir, verdict, verdict_reason, created_at)
                    VALUES (?, ?, '', ?, ?, 'SEED', 'Initial v0 baseline seed', ?)
                    """,
                    (project_id, seed_epoch_id, seed_content_sha256, worktree_dir, now),
                )
            conn.execute(
                """
                INSERT OR IGNORE INTO seen_content_hashes
                (project_id, content_sha256, first_epoch_id, recorded_at)
                VALUES (?, ?, ?, ?)
                """,
                (project_id, seed_content_sha256, seed_epoch_id, now),
            )
            # R20-01: upsert so a project registered without onboarding still gets a metadata row.
            conn.execute(
                """
                INSERT INTO project_autopilot_meta
                (project_id, work_state, incumbent_epoch_id, incumbent_content_sha256, latest_epoch_id, last_heartbeat_at)
                VALUES (?, 'SEEDED', ?, ?, ?, ?)
                ON CONFLICT(project_id) DO UPDATE SET
                    incumbent_epoch_id = excluded.incumbent_epoch_id,
                    incumbent_content_sha256 = excluded.incumbent_content_sha256,
                    latest_epoch_id = excluded.latest_epoch_id,
                    last_heartbeat_at = excluded.last_heartbeat_at
                """,
                (project_id, seed_epoch_id, seed_content_sha256, seed_epoch_id, now),
            )
            conn.execute("COMMIT")
            return {
                "incumbent_epoch_id": seed_epoch_id,
                "incumbent_content_sha256": seed_content_sha256,
                "worktree_dir": worktree_dir,
            }
        finally:
            conn.close()


    @staticmethod
    def _promotion_replay(
        conn: sqlite3.Connection, project_id: str, epoch_id: str, meta: sqlite3.Row | None,
        *, local: bool, request: tuple[Any, ...],
    ) -> tuple[str, dict[str, Any] | None]:
        """Return the original response only for the same request, before rechecking mutable state."""
        encoded = json.dumps((local, request), sort_keys=True, ensure_ascii=False)
        digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
        prior = conn.execute(
            """SELECT r.request_sha256, r.outcome_json FROM candidate_epochs AS c
               LEFT JOIN promotion_receipts AS r USING (project_id, epoch_id)
               WHERE c.project_id = ? AND c.epoch_id = ?""",
            (project_id, epoch_id),
        ).fetchone()
        if prior is None:
            return digest, None
        if prior["request_sha256"] == digest:
            return digest, json.loads(prior["outcome_json"])
        # Seeds and legacy epochs without a verifiable request are immutable too.
        conflict = {
            "promoted": False, "fenced_out": True, "verdict": "FENCED_OUT",
            "reason": f"Candidate epoch `{epoch_id}` already exists.",
            "incumbent_epoch_id": meta["incumbent_epoch_id"] if meta else "",
        }
        if local:
            conflict.update(finalized=False, stale_ignored=True)
        else:
            conflict.update(
                promotions_count=meta["promotions_count"] if meta else 0,
                no_improve_streak=meta["no_improve_streak"] if meta else 0,
            )
        return digest, conflict

    @staticmethod
    def _record_promotion_receipt(
        conn: sqlite3.Connection, project_id: str, epoch_id: str, digest: str, outcome: dict[str, Any],
    ) -> None:
        conn.execute(
            "INSERT INTO promotion_receipts (project_id, epoch_id, request_sha256, outcome_json) VALUES (?, ?, ?, ?)",
            (project_id, epoch_id, digest, json.dumps(outcome, sort_keys=True, ensure_ascii=False)),
        )

    def cas_promote_or_rollback_trial(
        self,
        *,
        project_id: str,
        trial_epoch_id: str,
        expected_parent_epoch_id: str,
        trial_content_sha256: str,
        worktree_dir: str,
        backlog_item_id: str,
        action_type: str,
        author_model: str,
        promote: bool,
        verdict: str,
        reason: str,
        count_against_streak: bool = True,
        resolve_backlog_on_promote: bool = False,
    ) -> dict[str, Any]:
        """Atomically promote `trial_epoch_id` (plus event & optional backlog resolution) in ONE `BEGIN IMMEDIATE` transaction (`R18-02`)."""
        project_id = self._project_ref(project_id)
        trial_epoch_id = _canon_id(trial_epoch_id)
        if not trial_epoch_id:
            raise ValueError("trial_epoch_id must be non-empty.")
        expected_parent_epoch_id = _canon_id(expected_parent_epoch_id)
        action_type = _canon_enum(action_type)
        verdict = _canon_enum(verdict)
        conn = self._connect()
        resolved_backlog: dict[str, Any] | None = None
        try:
            conn.execute("BEGIN IMMEDIATE")
            now = time.time()
            meta = conn.execute(
                "SELECT incumbent_epoch_id, promotions_count, no_improve_streak FROM project_autopilot_meta WHERE project_id = ?",
                (project_id,),
            ).fetchone()
            cur_inc = str(meta["incumbent_epoch_id"]) if meta else ""
            promos = int(meta["promotions_count"]) if meta else 0
            streak = int(meta["no_improve_streak"]) if meta else 0

            final_promote = promote
            final_verdict = verdict
            final_reason = reason
            fenced_out = False
            eff_count_streak = count_against_streak
            req_bid_cas = _canon_id(backlog_item_id)
            bl_r_pre = None
            digest, replay = self._promotion_replay(
                conn, project_id, trial_epoch_id, meta, local=False,
                request=(expected_parent_epoch_id, trial_content_sha256, worktree_dir, req_bid_cas,
                         action_type, author_model, promote, verdict, reason, count_against_streak,
                         resolve_backlog_on_promote),
            )
            if replay is not None:
                conn.execute("COMMIT")
                return replay
            if promote and self._controls(conn, project_id)["paused"]:
                raise ProjectPaused(project_id)

            if not cur_inc:
                final_promote = False
                final_verdict = "FENCED_OUT"
                final_reason = "Project incumbent has not been seeded; promotion fenced out."
                fenced_out = True
                eff_count_streak = False

            if resolve_backlog_on_promote and not fenced_out:
                # R19-04: Verify target backlog item exists and remains actionable BEFORE advancing the incumbent!
                bl_r_pre = (
                    conn.execute(
                        "SELECT * FROM research_backlog WHERE item_id = ? AND project_id = ?",
                        (req_bid_cas, project_id),
                    ).fetchone()
                    if req_bid_cas
                    else None
                )
                pre_bl_st = bl_r_pre["status"] if bl_r_pre is not None else ""
                if (
                    not req_bid_cas
                    or bl_r_pre is None
                    or pre_bl_st in FINALIZED_BACKLOG_STATES
                    or pre_bl_st == "IN_FLIGHT_SLURM"
                ):
                    final_promote = False
                    final_verdict = "FENCED_OUT"
                    final_reason = f"Backlog item `{req_bid_cas}` missing or already finalized/claimed (`{pre_bl_st}`) prior to promotion."
                    fenced_out = True
                    eff_count_streak = False
                    if bl_r_pre is not None:
                        resolved_backlog = {**dict(bl_r_pre), "stale_ignored": True}

            if final_promote:
                if cur_inc != expected_parent_epoch_id:
                    final_promote = False
                    final_verdict = "STALE_BASE"
                    final_reason = f"Stale base: incumbent advanced from `{expected_parent_epoch_id}` to `{cur_inc}`; rebase required."
                else:
                    seen = conn.execute(
                        "SELECT first_epoch_id FROM seen_content_hashes WHERE project_id = ? AND content_sha256 = ?",
                        (project_id, trial_content_sha256),
                    ).fetchone()
                    if seen is not None:
                        final_promote = False
                        final_verdict = "OSCILLATION_REJECTED"
                        final_reason = f"Content hash matches prior epoch `{seen['first_epoch_id']}` (A->B->A cycle blocked)."

            conn.execute(
                """
                INSERT INTO candidate_epochs
                (project_id, epoch_id, parent_epoch_id, content_sha256, worktree_dir, backlog_item_id, action_type, author_model, verdict, verdict_reason, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project_id,
                    trial_epoch_id,
                    expected_parent_epoch_id,
                    trial_content_sha256,
                    worktree_dir,
                    req_bid_cas,
                    action_type,
                    author_model,
                    "PROMOTED" if final_promote else final_verdict,
                    final_reason,
                    now,
                ),
            )

            if final_promote:
                conn.execute(
                    "INSERT OR IGNORE INTO seen_content_hashes (project_id, content_sha256, first_epoch_id, recorded_at) VALUES (?, ?, ?, ?)",
                    (project_id, trial_content_sha256, trial_epoch_id, now),
                )
                promos += 1
                streak = 0
                upd_meta = conn.execute(
                    """
                    UPDATE project_autopilot_meta
                    SET incumbent_epoch_id = ?, incumbent_content_sha256 = ?, latest_epoch_id = ?,
                        promotions_count = ?, no_improve_streak = 0, last_heartbeat_at = ?, last_summary = ?
                    WHERE project_id = ?
                    """,
                    (trial_epoch_id, trial_content_sha256, trial_epoch_id, promos, now, final_reason[:240], project_id),
                )
                if upd_meta.rowcount != 1:
                    raise RuntimeError(f"R20-01: incumbent pointer update affected {upd_meta.rowcount} rows for `{project_id}`.")
                if resolve_backlog_on_promote and bl_r_pre is not None:
                    bl_d = dict(bl_r_pre)
                    next_att = int(bl_d["attempt_count"]) + 1
                    conn.execute(
                        """
                        UPDATE research_backlog
                        SET attempt_count = ?, status = 'RESOLVED', resolution_epoch_id = ?, updated_at = ?
                        WHERE item_id = ? AND project_id = ?
                        """,
                        (next_att, trial_epoch_id, now, req_bid_cas, project_id),
                    )
                    resolved_backlog = dict(
                        conn.execute("SELECT * FROM research_backlog WHERE item_id = ?", (req_bid_cas,)).fetchone()
                    )
            else:
                if eff_count_streak:
                    streak += 1
                conn.execute(
                    """
                    UPDATE project_autopilot_meta
                    SET latest_epoch_id = ?, no_improve_streak = ?, last_heartbeat_at = ?, last_summary = ?
                    WHERE project_id = ?
                    """,
                    (trial_epoch_id, streak, now, final_reason[:240], project_id),
                )
            self._append_event_in_tx(
                conn,
                project_id=project_id,
                event_type="candidate_promoted" if final_promote else "candidate_rolled_back",
                payload={
                    "epoch_id": trial_epoch_id,
                    "parent_epoch_id": expected_parent_epoch_id,
                    "backlog_item_id": req_bid_cas,
                    "verdict": "PROMOTED" if final_promote else final_verdict,
                    "reason": final_reason,
                },
                ts=now,
            )
            out_res: dict[str, Any] = {
                "promoted": final_promote,
                "fenced_out": fenced_out,
                "verdict": "PROMOTED" if final_promote else final_verdict,
                "reason": final_reason,
                "incumbent_epoch_id": trial_epoch_id if final_promote else cur_inc,
                "promotions_count": promos,
                "no_improve_streak": streak,
            }
            if resolved_backlog is not None:
                out_res["resolved_backlog"] = resolved_backlog
            self._record_promotion_receipt(conn, project_id, trial_epoch_id, digest, out_res)
            conn.execute("COMMIT")
            return out_res
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()

    def reserve_project_budget(
        self,
        project_id: str,
        *,
        add_agent_calls: int = 0,
        add_gpu_hours: float = 0.0,
        max_agent_calls: int = 300,
        max_gpu_hours: float = 48.0,
    ) -> dict[str, Any]:
        """Transactionally reserve `agent_calls` and `gpu_hours` BEFORE execution to prevent async double-spending."""
        project_id = self._project_ref(project_id)
        _budget_addition(add_agent_calls)
        _budget_addition(add_gpu_hours)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """INSERT INTO project_autopilot_meta (project_id, last_heartbeat_at) VALUES (?, ?)
                   ON CONFLICT(project_id) DO NOTHING""",
                (project_id, time.time()),
            )
            row = conn.execute(
                "SELECT agent_calls_used, gpu_hours_reserved FROM project_autopilot_meta WHERE project_id = ?",
                (project_id,),
            ).fetchone()
            if row is None:
                raise RuntimeError(f"Missing budget metadata for `{project_id}`.")
            cur_calls = int(row["agent_calls_used"])
            cur_gpu = float(row["gpu_hours_reserved"])
            if (cur_calls + add_agent_calls) > max_agent_calls:
                conn.execute("ROLLBACK")
                return {
                    "allowed": False,
                    "reason": f"Agent-call budget reached ({cur_calls} + {add_agent_calls} > {max_agent_calls}).",
                    "agent_calls_used": cur_calls,
                    "gpu_hours_reserved": cur_gpu,
                }
            if (cur_gpu + add_gpu_hours) > max_gpu_hours:
                conn.execute("ROLLBACK")
                return {
                    "allowed": False,
                    "reason": f"GPU-hour budget reached ({cur_gpu:.2f} + {add_gpu_hours:.2f} > {max_gpu_hours:.2f}).",
                    "agent_calls_used": cur_calls,
                    "gpu_hours_reserved": cur_gpu,
                }
            updated = conn.execute(
                """
                UPDATE project_autopilot_meta
                SET agent_calls_used = ?, gpu_hours_reserved = ?, last_heartbeat_at = ?
                WHERE project_id = ?
                """,
                (cur_calls + add_agent_calls, cur_gpu + add_gpu_hours, time.time(), project_id),
            )
            if updated.rowcount != 1:
                raise RuntimeError(f"Project budget update affected {updated.rowcount} rows for `{project_id}`.")
            conn.execute("COMMIT")
            return {
                "allowed": True,
                "agent_calls_used": cur_calls + add_agent_calls,
                "gpu_hours_reserved": round(cur_gpu + add_gpu_hours, 4),
            }
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            conn.close()


    def release_project_budget(
        self,
        project_id: str,
        *,
        release_agent_calls: int = 0,
        release_gpu_hours: float = 0.0,
    ) -> dict[str, Any]:
        """Release undispatched `agent_calls` or aborted/unaccepted `gpu_hours` reservations atomically."""
        project_id = self._project_ref(project_id)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT agent_calls_used, gpu_hours_reserved FROM project_autopilot_meta WHERE project_id = ?",
                (project_id,),
            ).fetchone()
            cur_calls = int(row["agent_calls_used"]) if row else 0
            cur_gpu = float(row["gpu_hours_reserved"]) if row else 0.0
            new_calls = max(0, cur_calls - max(0, int(release_agent_calls)))
            new_gpu = max(0.0, round(cur_gpu - max(0.0, float(release_gpu_hours)), 6))
            conn.execute(
                """
                UPDATE project_autopilot_meta
                SET agent_calls_used = ?, gpu_hours_reserved = ?, last_heartbeat_at = ?
                WHERE project_id = ?
                """,
                (new_calls, new_gpu, time.time(), project_id),
            )
            conn.execute("COMMIT")
            return {"agent_calls_used": new_calls, "gpu_hours_reserved": round(new_gpu, 4)}
        finally:
            conn.close()


    @staticmethod
    def _slurm_binding(
        conn: sqlite3.Connection, project_id: str, exp_id: str, job_key: str,
    ) -> tuple[sqlite3.Row | None, sqlite3.Row | None, str]:
        """Resolve explicit and default bindings by indexed keys under the write lock."""
        inferred = not exp_id
        if inferred:
            linked = conn.execute(
                """SELECT * FROM preregistered_experiments
                   WHERE slurm_job_key = ? AND project_id = ? AND execution_mode = 'slurm' LIMIT 2""",
                (job_key, project_id),
            ).fetchall() if job_key else []
            if len(linked) > 1:
                return None, None, f"Ambiguous experiment ownership of Slurm job `{job_key}`."
            exp = linked[0] if linked else None
            if exp is None and job_key.startswith(f"{project_id}:"):
                exp = conn.execute(
                    """SELECT * FROM preregistered_experiments
                       WHERE exp_id = ? AND project_id = ? AND execution_mode = 'slurm'""",
                    (job_key[len(project_id) + 1:], project_id),
                ).fetchone()
            exp_id = exp["exp_id"] if exp else ""
        else:
            exp = conn.execute("SELECT * FROM preregistered_experiments WHERE exp_id = ?", (exp_id,)).fetchone()

        bound = exp["slurm_job_key"] if exp else ""
        default = _default_job_key(project_id, exp_id)
        key = job_key or bound or default
        job = conn.execute("SELECT * FROM slurm_jobs WHERE job_key = ?", (key,)).fetchone() if key else None
        if bound and bound != key:
            return exp, job, f"Experiment `{exp_id}` is already bound to job key `{bound}`, not `{key}`."
        if default and default != key and conn.execute(
            "SELECT 1 FROM slurm_jobs WHERE job_key = ?", (default,),
        ).fetchone():
            return exp, job, f"Default Slurm job `{default}` already exists for `{exp_id}`; refusing alternate `{key}`."
        # Inference is project-scoped. Explicit claims must also reject keys
        # already bound to a Slurm experiment in another project.
        if not inferred and key:
            other = conn.execute(
                """SELECT exp_id FROM preregistered_experiments INDEXED BY experiments_by_job
                   WHERE slurm_job_key = ? AND execution_mode = 'slurm' AND exp_id != ? LIMIT 1""",
                (key, exp_id),
            ).fetchone()
            if other:
                return exp, job, f"Slurm job key `{key}` is already owned by experiment `{other['exp_id']}`."
        # A default binding has no stored job key. Probe the experiment PK
        # instead of concatenating columns across the experiment history.
        if key != default and key.startswith(f"{project_id}:"):
            other = conn.execute(
                """SELECT exp_id FROM preregistered_experiments
                   WHERE exp_id = ? AND project_id = ? AND execution_mode = 'slurm' AND slurm_job_key = ''""",
                (key[len(project_id) + 1:], project_id),
            ).fetchone()
            if other:
                return exp, job, f"Slurm job key `{key}` is the default for experiment `{other['exp_id']}`."
        return exp, job, ""

    @classmethod
    def _validate_slurm_owners(
        cls, conn: sqlite3.Connection, project_id: str, exp_id: str, job_key: str, *requested_items: str,
    ) -> tuple[sqlite3.Row | None, sqlite3.Row | None, str, sqlite3.Row | None, str]:
        """Require one experiment, job and backlog owner across persisted and requested links."""
        exp, job, conflict = cls._slurm_binding(conn, project_id, exp_id, job_key)
        owners = {row["backlog_item_id"] for row in (exp, job) if row}
        owners.update(requested_items)
        owners.discard("")
        bid = next(iter(owners), "")
        backlog = conn.execute(
            "SELECT * FROM research_backlog WHERE item_id = ? AND project_id = ?",
            (bid, project_id),
        ).fetchone() if bid else None
        if (
            (exp and (exp["project_id"] != project_id or exp["execution_mode"] != "slurm"))
            or (job and job["project_id"] != project_id)
            or len(owners) > 1
            or (bid and backlog is None)
        ):
            conflict = conflict or f"Conflicting or missing ownership for Slurm job `{job_key or exp_id}`."
        return exp, job, bid, backlog, conflict

    def reserve_and_record_slurm_intent(
        self,
        *,
        project_id: str,
        job_key: str,
        exp_id: str,
        backlog_item_id: str,
        base_epoch_id: str,
        manifest: dict[str, Any],
        script_path: str,
        epoch_id: str,
        add_gpu_hours: float,
        max_agent_calls: int,
        max_gpu_hours: float,
        enforce_single_inflight_per_item: bool = False,
        dispatch_lease_sec: float = 0.0,
    ) -> dict[str, Any]:
        """Atomically and idempotently reserve GPU budget and persist linked `slurm_jobs` + `preregistered_experiments` `INTENT_RECORDED` rows."""
        project_id = self._project_ref(project_id)
        base_epoch_id = _canon_id(base_epoch_id)
        epoch_id = _canon_id(epoch_id)
        gpu_req = _budget_addition(float(add_gpu_hours))
        lease_dur = max(0.0, float(dispatch_lease_sec))
        req_bid = _canon_id(backlog_item_id)
        req_jkey = _canon_id(job_key)
        req_eid = _canon_id(exp_id)
        m_json = json.dumps(manifest, sort_keys=True, ensure_ascii=False)
        m_sha = hashlib.sha256(m_json.encode("utf-8")).hexdigest()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            now = time.time()
            row = conn.execute(
                "SELECT agent_calls_used, gpu_hours_reserved FROM project_autopilot_meta WHERE project_id = ?",
                (project_id,),
            ).fetchone()
            cur_calls = int(row["agent_calls_used"]) if row else 0
            cur_gpu = float(row["gpu_hours_reserved"]) if row else 0.0
            existing_exp, existing_job, conflict = self._slurm_binding(conn, project_id, req_eid, req_jkey)
            if conflict:
                conn.execute("ROLLBACK")
                return {
                    "allowed": False,
                    "ownership_conflict": True,
                    "terminal_rejected": True,
                    "exclusive_claim": False,
                    "reason": conflict,
                    "agent_calls_used": cur_calls,
                    "gpu_hours_reserved": round(cur_gpu, 4),
                }
            if row is None:
                conn.execute(
                    "INSERT INTO project_autopilot_meta (project_id, last_heartbeat_at) VALUES (?, ?)",
                    (project_id, now),
                )

            if not req_jkey or not req_eid:
                conn.execute("COMMIT")
                return {
                    "allowed": False,
                    "ownership_conflict": True,
                    "terminal_rejected": True,
                    "exclusive_claim": False,
                    "reason": "Slurm reservation requires non-empty canonical `job_key` and `exp_id`.",
                    "agent_calls_used": cur_calls,
                    "gpu_hours_reserved": round(cur_gpu, 4),
                }

            if existing_exp is not None:
                if str(existing_exp["manifest_sha256"]) != m_sha:
                    conn.execute("ROLLBACK")
                    raise RuntimeError(f"Pre-registration violation: cannot alter frozen manifest for `{req_eid}`!")
                if str(existing_exp["project_id"] or "") != project_id:
                    conn.execute("COMMIT")
                    return {
                        "allowed": False,
                        "mode_conflict": True,
                        "terminal_rejected": True,
                        "exclusive_claim": False,
                        "reason": f"Experiment `{req_eid}` belongs to project `{existing_exp['project_id']}`, not `{project_id}`.",
                        "agent_calls_used": cur_calls,
                        "gpu_hours_reserved": round(cur_gpu, 4),
                    }
                ex_exp_mode = existing_exp["execution_mode"]
                if ex_exp_mode != "slurm":
                    conn.execute("COMMIT")
                    return {
                        "allowed": False,
                        "mode_conflict": True,
                        "terminal_rejected": True,
                        "exclusive_claim": False,
                        "reason": f"Experiment `{req_eid}` is registered with `execution_mode={ex_exp_mode}`; refusing Slurm reservation.",
                        "agent_calls_used": cur_calls,
                        "gpu_hours_reserved": round(cur_gpu, 4),
                    }

            if existing_job is not None and str(existing_job["project_id"] or "") != project_id:
                conn.execute("COMMIT")
                return {
                    "allowed": False,
                    "mode_conflict": True,
                    "terminal_rejected": True,
                    "exclusive_claim": False,
                    "reason": f"Slurm job `{existing_job['job_key']}` belongs to project `{existing_job['project_id']}`, not `{project_id}`.",
                    "agent_calls_used": cur_calls,
                    "gpu_hours_reserved": round(cur_gpu, 4),
                }

            # R17-05 & R18-05: Strict reciprocal ownership & backlog-existence validation!
            exp_bid = existing_exp["backlog_item_id"] if existing_exp is not None else ""
            job_bid = existing_job["backlog_item_id"] if existing_job is not None else ""
            if exp_bid and job_bid and exp_bid != job_bid:
                conn.execute("COMMIT")
                return {
                    "allowed": False,
                    "ownership_conflict": True,
                    "terminal_rejected": True,
                    "exclusive_claim": False,
                    "reason": f"Inconsistent persisted ownership between experiment `{exp_id}` (`{exp_bid}`) and job `{req_jkey}` (`{job_bid}`).",
                    "agent_calls_used": cur_calls,
                    "gpu_hours_reserved": round(cur_gpu, 4),
                }
            persisted_bid = exp_bid or job_bid
            if persisted_bid and req_bid and persisted_bid != req_bid:
                conn.execute("COMMIT")
                return {
                    "allowed": False,
                    "ownership_conflict": True,
                    "terminal_rejected": True,
                    "exclusive_claim": False,
                    "reason": f"Existing Slurm experiment `{exp_id}` belongs to `{persisted_bid}`, not `{req_bid}`.",
                    "agent_calls_used": cur_calls,
                    "gpu_hours_reserved": round(cur_gpu, 4),
                }
            eff_owner_bid = persisted_bid or req_bid
            if not eff_owner_bid:
                conn.execute("COMMIT")
                return {
                    "allowed": False,
                    "ownership_conflict": True,
                    "terminal_rejected": True,
                    "exclusive_claim": False,
                    "reason": f"Slurm reservation `{exp_id}` requires non-empty backlog item ownership.",
                    "agent_calls_used": cur_calls,
                    "gpu_hours_reserved": round(cur_gpu, 4),
                }
            bl_row = conn.execute(
                "SELECT status FROM research_backlog WHERE item_id = ? AND project_id = ?",
                (eff_owner_bid, project_id),
            ).fetchone()
            if bl_row is None:
                conn.execute("COMMIT")
                return {
                    "allowed": False,
                    "ownership_conflict": True,
                    "terminal_rejected": True,
                    "exclusive_claim": False,
                    "reason": f"Backlog item `{eff_owner_bid}` does not exist in project `{project_id}`.",
                    "agent_calls_used": cur_calls,
                    "gpu_hours_reserved": round(cur_gpu, 4),
                }
            bl_st = bl_row["status"]
            if bl_st in FINALIZED_BACKLOG_STATES:
                conn.execute("COMMIT")
                return {
                    "allowed": False,
                    "terminal_rejected": True,
                    "exclusive_claim": False,
                    "reason": f"Backlog item `{eff_owner_bid}` is already finalized (`{bl_st}`); refusing Slurm reservation.",
                    "agent_calls_used": cur_calls,
                    "gpu_hours_reserved": round(cur_gpu, 4),
                }

            # R15-04, R15-05 & R17-05: Unconditional cross-backend exclusion against live `RUNNING_LOCAL` claims (including empty-owner legacy rows)!
            loc_rows = conn.execute(
                """
                SELECT exp_id, local_lease_until, local_owner_pid FROM preregistered_experiments
                WHERE project_id = ? AND (backlog_item_id = ? OR backlog_item_id = '')
                  AND execution_mode = 'local_cpu' AND status = 'RUNNING_LOCAL'
                """,
                (project_id, eff_owner_bid),
            ).fetchall()
            for loc_r in loc_rows:
                if _is_local_claim_abandoned(dict(loc_r), now):
                    conn.execute(
                        """
                        UPDATE preregistered_experiments
                        SET status = 'LOCAL_ABORTED', local_lease_until = 0.0, updated_at = ?
                        WHERE exp_id = ? AND project_id = ? AND status = 'RUNNING_LOCAL'
                        """,
                        (now, str(loc_r["exp_id"]), project_id),
                    )
                else:
                    conn.execute("COMMIT")
                    return {
                        "allowed": False,
                        "concurrent_inflight": True,
                        "exclusive_claim": False,
                        "already_active": False,
                        "existing_exp_id": str(loc_r["exp_id"]),
                        "existing_slurm_job_id": "",
                        "reason": f"Backlog item `{eff_owner_bid}` already has an active `local_cpu` execution `{loc_r['exp_id']}`.",
                        "agent_calls_used": cur_calls,
                        "gpu_hours_reserved": round(cur_gpu, 4),
                    }

            if existing_job is not None or existing_exp is not None:
                ex_j_st = existing_job["state"] if existing_job is not None else ""
                ex_e_st = existing_exp["status"] if existing_exp is not None else ""
                if (
                    is_slurm_terminal_state(ex_j_st)
                    or is_slurm_experiment_terminal_state(ex_e_st)
                    or (existing_job is not None and int(existing_job["gpu_released"] or 0) != 0)
                ):
                    conn.execute("COMMIT")
                    return {
                        "allowed": False,
                        "terminal_rejected": True,
                        "exclusive_claim": False,
                        "reason": f"Slurm intent `{job_key}` / `{exp_id}` is already finalized (`{ex_j_st or ex_e_st}`); create a fresh `exp_id`.",
                        "agent_calls_used": cur_calls,
                        "gpu_hours_reserved": round(cur_gpu, 4),
                    }
                is_unreserved_prereg = (
                    existing_job is None
                    and existing_exp is not None
                    and ex_e_st == "PREREGISTERED"
                )
                if not is_unreserved_prereg:
                    # Idempotent replay of an active/holding intent: preserve positive charges AND explicit 0.0 (`R17-04`), and repair ownership (`R17-05`)!
                    raw_ex_chg = existing_exp["gpu_hours_charged"] if existing_exp is not None else None
                    ex_e_chg = float(raw_ex_chg) if raw_ex_chg is not None else -1.0
                    if existing_job is None:
                        rec_resv = max(0.0, ex_e_chg) if ex_e_chg >= 0.0 else 0.0
                        rec_prov = 1 if ex_e_chg >= 0.0 else 0
                        conn.execute(
                            """
                            INSERT INTO slurm_jobs
                            (job_key, project_id, slurm_job_id, epoch_id, script_path, state, exit_code, reserved_gpu_hours, gpu_released, gpu_provenance_recorded, backlog_item_id, manifest_json, submitted_at, updated_at)
                            VALUES (?, ?, '', ?, ?, 'INTENT_RECORDED', '', ?, 0, ?, ?, ?, ?, ?)
                            """,
                            (req_jkey, project_id, epoch_id, script_path, rec_resv, rec_prov, eff_owner_bid, m_json, now, now),
                        )
                    else:
                        conn.execute(
                            """
                            UPDATE slurm_jobs
                            SET backlog_item_id = ?,
                                manifest_json = CASE WHEN manifest_json = '' THEN ? ELSE manifest_json END,
                                updated_at = ?
                            WHERE job_key = ?
                            """,
                            (eff_owner_bid, m_json, now, req_jkey),
                        )
                    if existing_exp is None:
                        ex_j_prov = int(existing_job["gpu_provenance_recorded"] or 0) != 0 if existing_job is not None else False
                        ex_j_resv = float(existing_job["reserved_gpu_hours"] or 0.0) if existing_job is not None else 0.0
                        rep_charged = max(0.0, ex_j_resv) if (ex_j_prov or ex_j_resv > 0.0) else -1.0
                        conn.execute(
                            """
                            INSERT INTO preregistered_experiments
                            (exp_id, project_id, backlog_item_id, base_epoch_id, manifest_sha256, manifest_json,
                             execution_mode, slurm_job_key, status, result_json, gpu_hours_charged, created_at, updated_at)
                            VALUES (?, ?, ?, ?, ?, ?, 'slurm', ?, 'INTENT_RECORDED', '{}', ?, ?, ?)
                            """,
                            (req_eid, project_id, eff_owner_bid, base_epoch_id, m_sha, m_json, req_jkey, rep_charged, now, now),
                        )
                    else:
                        ex_j_prov2 = int(existing_job["gpu_provenance_recorded"] or 0) != 0 if existing_job is not None else False
                        ex_j_resv2 = float(existing_job["reserved_gpu_hours"] or 0.0) if existing_job is not None else 0.0
                        has_j_prov = 1 if (existing_job is not None and (ex_j_prov2 or ex_j_resv2 > 0.0)) else 0
                        conn.execute(
                            """
                            UPDATE preregistered_experiments
                            SET backlog_item_id = ?, slurm_job_key = ?,
                                gpu_hours_charged = CASE WHEN gpu_hours_charged < 0.0 AND ? THEN ? ELSE gpu_hours_charged END,
                                updated_at = ?
                            WHERE exp_id = ?
                            """,
                            (eff_owner_bid, req_jkey, has_j_prov, max(0.0, ex_j_resv2), now, req_eid),
                        )
                    already_act = bool((ex_j_st in SLURM_ACTIVE_STATES) or (ex_e_st in SLURM_ACTIVE_STATES))
                    ex_jid = str(existing_job["slurm_job_id"] or "") if existing_job is not None else ""
                    ex_lease_active = bool(existing_job is not None and float(existing_job["dispatch_lease_until"] or 0.0) > now)
                    conn.execute("COMMIT")
                    return {
                        "allowed": True,
                        "idempotent_replay": True,
                        "exclusive_claim": False,
                        "lease_active": ex_lease_active,
                        "already_active": already_act,
                        "existing_slurm_job_id": ex_jid,
                        "agent_calls_used": cur_calls,
                        "gpu_hours_reserved": round(cur_gpu, 4),
                    }

            eff_target_bid = eff_owner_bid
            if enforce_single_inflight_per_item and eff_target_bid:
                other_exps = conn.execute(
                    """
                    SELECT exp_id, status, slurm_job_key, harvested_by_backlog FROM preregistered_experiments
                    WHERE project_id = ? AND backlog_item_id = ? AND execution_mode = 'slurm' AND exp_id != ?
                    """,
                    (project_id, eff_target_bid, req_eid),
                ).fetchall()
                for o_row in other_exps:
                    o_st = o_row["status"]
                    o_jk = o_row["slurm_job_key"] or _default_job_key(project_id, o_row['exp_id'])
                    o_jr = conn.execute(
                        "SELECT state, slurm_job_id, gpu_released FROM slurm_jobs WHERE job_key = ? AND project_id = ?",
                        (o_jk, project_id),
                    ).fetchone()
                    o_jst = o_jr["state"] if o_jr is not None else ""
                    o_legacy_accepted = (
                        o_st == "PREREGISTERED"
                        and int(o_row["harvested_by_backlog"] or 0) == 0
                        and slurm_job_has_scheduler_acceptance(o_jr)
                    )
                    o_unharvested = (
                        int(o_row["harvested_by_backlog"] or 0) == 0
                        and o_st not in (SLURM_ABORT_STATES | {"", "PREREGISTERED"})
                    ) or o_legacy_accepted
                    if (o_st in SLURM_HOLD_STATES) or (o_st in SLURM_ACTIVE_STATES) or o_unharvested:
                        if o_jr is not None and ((o_jst in SLURM_ABORT_STATES) or int(o_jr["gpu_released"] or 0) != 0):
                            continue
                        o_jid = str(o_jr["slurm_job_id"] or "") if o_jr is not None else ""
                        conn.execute("COMMIT")
                        return {
                            "allowed": False,
                            "concurrent_inflight": True,
                            "exclusive_claim": False,
                            "already_active": bool((o_st in SLURM_ACTIVE_STATES) or (o_jst in SLURM_ACTIVE_STATES) or o_unharvested),
                            "existing_exp_id": str(o_row["exp_id"]),
                            "existing_slurm_job_id": o_jid,
                            "reason": f"Backlog item `{backlog_item_id}` already has an unharvested/active Slurm experiment `{o_row['exp_id']}` (`{o_st}`).",
                            "agent_calls_used": cur_calls,
                            "gpu_hours_reserved": round(cur_gpu, 4),
                        }
                other_jobs = conn.execute(
                    """
                    SELECT job_key, state, slurm_job_id, gpu_released FROM slurm_jobs
                    WHERE project_id = ? AND backlog_item_id = ? AND job_key != ?
                    """,
                    (project_id, eff_target_bid, req_jkey),
                ).fetchall()
                for oj_row in other_jobs:
                    if int(oj_row["gpu_released"] or 0) != 0:
                        continue
                    oj_st = oj_row["state"]
                    if (oj_st in SLURM_HOLD_STATES) or (oj_st in SLURM_ACTIVE_STATES):
                        oj_jk = str(oj_row["job_key"])
                        oj_eid = oj_jk.removeprefix(f"{project_id}:")
                        oj_jid = str(oj_row["slurm_job_id"] or "")
                        conn.execute("COMMIT")
                        return {
                            "allowed": False,
                            "concurrent_inflight": True,
                            "exclusive_claim": False,
                            "already_active": bool(oj_st in SLURM_ACTIVE_STATES),
                            "existing_exp_id": oj_eid,
                            "existing_slurm_job_id": oj_jid,
                            "reason": f"Backlog item `{backlog_item_id}` already has an active/holding Slurm job `{oj_jk}` (`{oj_st}`).",
                            "agent_calls_used": cur_calls,
                            "gpu_hours_reserved": round(cur_gpu, 4),
                        }

            if cur_calls > max_agent_calls or (cur_gpu + gpu_req) > max_gpu_hours + 1e-9:
                conn.execute("COMMIT")
                return {
                    "allowed": False,
                    "exclusive_claim": False,
                    "reason": (
                        f"Budget ceiling reached (`calls={cur_calls}/{max_agent_calls}`, "
                        f"`gpu_hrs={cur_gpu + gpu_req:.2f}/{max_gpu_hours:.2f}`)."
                    ),
                    "agent_calls_used": cur_calls,
                    "gpu_hours_reserved": cur_gpu,
                }

            claim_token = uuid.uuid4().hex
            lease_until = (now + lease_dur) if lease_dur > 0.0 else 0.0
            new_gpu = round(cur_gpu + gpu_req, 6)
            conn.execute(
                """
                UPDATE project_autopilot_meta
                SET gpu_hours_reserved = ?, last_heartbeat_at = ?
                WHERE project_id = ?
                """,
                (new_gpu, now, project_id),
            )
            conn.execute(
                """
                INSERT INTO slurm_jobs
                (job_key, project_id, slurm_job_id, epoch_id, script_path, state, exit_code, reserved_gpu_hours, gpu_released, gpu_provenance_recorded,
                 backlog_item_id, manifest_json, dispatch_token, dispatch_lease_until, submitted_at, updated_at)
                VALUES (?, ?, '', ?, ?, 'INTENT_RECORDED', '', ?, 0, 1, ?, ?, ?, ?, ?, ?)
                """,
                (req_jkey, project_id, epoch_id, script_path, gpu_req, eff_target_bid, m_json, claim_token, lease_until, now, now),
            )
            conn.execute(
                """
                INSERT INTO preregistered_experiments
                (exp_id, project_id, backlog_item_id, base_epoch_id, manifest_sha256, manifest_json,
                 execution_mode, slurm_job_key, status, result_json, gpu_hours_charged, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, 'slurm', ?, 'INTENT_RECORDED', '{}', ?, ?, ?)
                ON CONFLICT(exp_id) DO UPDATE SET
                    backlog_item_id = excluded.backlog_item_id,
                    slurm_job_key = excluded.slurm_job_key,
                    status = 'INTENT_RECORDED',
                    gpu_hours_charged = excluded.gpu_hours_charged,
                    updated_at = excluded.updated_at
                WHERE preregistered_experiments.execution_mode = 'slurm'
                """,
                (req_eid, project_id, eff_target_bid, base_epoch_id, m_sha, m_json, req_jkey, gpu_req, now, now),
            )
            conn.execute("COMMIT")
            return {
                "allowed": True,
                "idempotent_replay": False,
                "exclusive_claim": True,
                "submitted_at": now,
                "claim_token": claim_token,
                "dispatch_lease_until": lease_until,
                "agent_calls_used": cur_calls,
                "gpu_hours_reserved": round(new_gpu, 4),
            }
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()


    @staticmethod
    def _compute_attributable_gpu_refund(
        conn: sqlite3.Connection,
        *,
        project_id: str,
        cur_gpu: float,
        j_row: sqlite3.Row | None,
        e_row: sqlite3.Row | None,
        eff_job_key: str,
        caller_release_hint: float | None = None,
    ) -> float:
        """Compute exact attributable GPU-hour refund while preserving explicit zero, positive charges, & legacy live reservations (`R16-04`/`R17-04`)."""
        raw_e_chg = e_row["gpu_hours_charged"] if e_row is not None else None
        e_chg = float(raw_e_chg) if raw_e_chg is not None else -1.0
        eff_exp_id = e_row["exp_id"] if e_row is not None else ""
        if j_row is not None:
            if int(j_row["gpu_provenance_recorded"] or 0) != 0:
                return max(0.0, float(j_row["reserved_gpu_hours"] or 0.0))
            if float(j_row["reserved_gpu_hours"] or 0.0) > 0.0:
                return float(j_row["reserved_gpu_hours"])
        if e_chg >= 0.0:
            return max(0.0, e_chg)
        if e_row is not None and e_row["status"] == "PREREGISTERED" and j_row is None:
            return 0.0

        def _finite_nonneg(val: Any) -> float | None:
            if val is None or isinstance(val, bool) or not isinstance(val, (int, float)):
                return None
            try:
                f = float(val)
                return f if (math.isfinite(f) and f >= 0.0) else None
            except (ValueError, TypeError, OverflowError):
                return None

        def _parse_manifest_gpu(raw_m: str) -> float | None:
            if not raw_m or not raw_m.strip():
                return None
            try:
                em = json.loads(raw_m)
            except (ValueError, TypeError, json.JSONDecodeError):
                return None
            if not isinstance(em, dict):
                return None
            has_g = "gpus" in em
            has_h = "hours" in em
            if has_g and has_h:
                g_val = _finite_nonneg(em["gpus"])
                h_val = _finite_nonneg(em["hours"])
                if g_val is None or h_val is None:
                    return None
                try:
                    prod = g_val * h_val
                except OverflowError:
                    return None
                return prod if math.isfinite(prod) else None
            if has_g and not has_h:
                g_val = _finite_nonneg(em["gpus"])
                return 0.0 if (g_val is not None and g_val == 0.0) else None
            return None

        def _manifest_demand(
            exp: sqlite3.Row | None, job: sqlite3.Row | None, fallback: float | None = None,
        ) -> float | None:
            # An absent pair permits a caller hint. Invalid or inconsistent evidence never does.
            amounts = []
            for row in (exp, job):
                raw = str(row["manifest_json"] or "").strip() if row is not None else ""
                if raw:
                    amount = _parse_manifest_gpu(raw)
                    if amount is None or (amounts and abs(amount - amounts[0]) > 1e-6):
                        return None
                    amounts.append(amount)
            return amounts[0] if amounts else fallback

        parsed_hint = _finite_nonneg(caller_release_hint)
        if caller_release_hint is not None and parsed_hint is None:
            return 0.0
        demand = _manifest_demand(e_row, j_row, parsed_hint)
        if demand is None or demand <= 0.0 or cur_gpu <= 0.0:
            return 0.0
        hint_gpu = min(parsed_hint, demand) if parsed_hint is not None else demand

        # Exclude the persisted key, even for a legacy row passed by a recovery caller.
        if j_row is not None and "job_key" in j_row.keys():
            eff_job_key = j_row["job_key"]
        other_live_demand = 0.0
        seen_other_jkeys: set[str] = set()
        other_e_rows = conn.execute(
            """
            SELECT exp_id, slurm_job_key, status, manifest_json, gpu_hours_charged, harvested_by_backlog
            FROM preregistered_experiments
            WHERE project_id = ? AND execution_mode = 'slurm' AND exp_id != ?
            """,
            (project_id, eff_exp_id),
        ).fetchall()
        by_job: dict[str, list[sqlite3.Row]] = {}
        for oe in other_e_rows:
            key = oe["slurm_job_key"] or _default_job_key(project_id, oe['exp_id'])
            by_job.setdefault(key, []).append(oe)
        other_j_rows = conn.execute(
            """
            SELECT job_key, state, reserved_gpu_hours, gpu_provenance_recorded, manifest_json
            FROM slurm_jobs
            WHERE project_id = ? AND gpu_released = 0 AND job_key != ?
            """,
            (project_id, eff_job_key),
        ).fetchall()
        for oj in other_j_rows:
            oj_jk = oj["job_key"]
            oj_st = oj["state"]
            if oj_st in SLURM_ABORT_STATES:
                continue
            seen_other_jkeys.add(oj_jk)
            oj_prov = int(oj["gpu_provenance_recorded"] or 0) != 0
            oj_resv = float(oj["reserved_gpu_hours"] or 0.0)
            if oj_prov or oj_resv > 0.0:
                other_live_demand += max(0.0, oj_resv)
            else:
                linked = by_job.get(oj_jk, [])
                # Completion alone does not establish that the charge was consumed.
                if is_slurm_terminal_state(oj_st) and linked and all(e["harvested_by_backlog"] for e in linked):
                    continue
                if len(linked) > 1:
                    return 0.0
                linked_e = linked[0] if linked else None
                if linked_e is not None and linked_e["gpu_hours_charged"] is not None and float(linked_e["gpu_hours_charged"]) >= 0.0:
                    other_live_demand += max(0.0, float(linked_e["gpu_hours_charged"]))
                else:
                    m_oj = _manifest_demand(linked_e, oj)
                    if m_oj is None:
                        # Ambiguous live legacy reservation: never issue a speculative refund against it!
                        return 0.0
                    other_live_demand += m_oj

        for oe_jk, experiments in by_job.items():
            if oe_jk == eff_job_key or oe_jk in seen_other_jkeys:
                continue
            for oe in experiments:
                if oe["status"] not in (SLURM_HOLD_STATES | SLURM_ACTIVE_STATES):
                    continue
                charge = oe["gpu_hours_charged"]
                if charge is None or float(charge) < 0:
                    charge = _manifest_demand(oe, None)
                    if charge is None:
                        return 0.0
                other_live_demand += float(charge)

        safe_unattributed = max(0.0, cur_gpu - other_live_demand)
        return min(hint_gpu, safe_unattributed)

    def _slurm_id_bound(self, jid: str, job_key: str, submitted_at: float, conn: sqlite3.Connection | None = None) -> bool:
        if conn is None:
            with closing(self._connect()) as db:
                return self._slurm_id_bound(jid, job_key, submitted_at, db)
        for prior in conn.execute(
            "SELECT project_id, job_key, state, submitted_at FROM slurm_jobs WHERE slurm_job_id = ? AND job_key != ?",
            (jid, job_key),
        ):
            if prior["submitted_at"] >= submitted_at or not is_slurm_terminal_state(prior["state"]):
                return True
            # Scheduler IDs can roll over once the previous result has been consumed.
            exp, _, conflict = self._slurm_binding(conn, prior["project_id"], "", prior["job_key"])
            if conflict or (exp and not exp["harvested_by_backlog"]):
                return True
        return False

    def _record_slurm_poll_gap(
        self, project_id: str, job_key: str, jid: str, *, queue_empty: bool, accounting_available: bool,
        window_sec: float, min_polls: int,
    ) -> bool:
        """Persist consecutive queue misses during accounting outages across restarts."""
        with closing(self._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            job = conn.execute(
                """SELECT state, submitted_at, first_absent_at, queue_misses FROM slurm_jobs
                   WHERE project_id = ? AND job_key = ? AND slurm_job_id = ?""", (project_id, job_key, jid),
            ).fetchone()
            if not job or job["state"] not in SLURM_ACTIVE_STATES:
                return False
            now = time.time()
            misses = job["queue_misses"] + 1 if queue_empty and not accounting_available else 0
            first = job["first_absent_at"] if misses > 1 else now
            if accounting_available:
                expired = queue_empty and now - job["submitted_at"] >= window_sec
            else:
                expired = misses >= min_polls and now - first >= 3600
            conn.execute(
                """UPDATE slurm_jobs SET first_absent_at = ?, queue_misses = ?, state = ?, updated_at = ?
                   WHERE job_key = ?""",
                (first if misses else None, misses, "OUTCOME_UNKNOWN" if expired else job["state"], now, job_key),
            )
            conn.commit()
            return expired

    def _confirm_slurm_absence(self, project_id: str, job_key: str, grace_sec: float) -> bool:
        """Remember the first empty queue + accounting probe across controller restarts."""
        now = time.time()
        with closing(self._connect()) as conn:
            row = conn.execute(
                """SELECT submitted_at, first_absent_at FROM slurm_jobs
                   WHERE project_id = ? AND job_key = ? AND slurm_job_id = ''
                     AND state IN ('INTENT_RECORDED', 'SUBMISSION_UNCERTAIN')""",
                (project_id, job_key),
            ).fetchone()
            if not row:
                return False
            if row["first_absent_at"] is None:
                conn.execute(
                    """UPDATE slurm_jobs SET first_absent_at = ?
                       WHERE project_id = ? AND job_key = ? AND first_absent_at IS NULL
                         AND state IN ('INTENT_RECORDED', 'SUBMISSION_UNCERTAIN')""",
                    (now, project_id, job_key),
                )
                return False
            return now >= row["submitted_at"] + grace_sec and now >= row["first_absent_at"] + 1.0

    def transition_slurm_intent_and_release_gpu(
        self,
        project_id: str,
        *,
        job_key: str = "",
        exp_id: str = "",
        new_job_state: str = "SUBMISSION_ABORTED",
        new_exp_status: str = "",
        slurm_job_id: str = "",
        release_gpu_hours: float | None = None,
        claim_token: str = "",
        ensure_job_script_path: str = "",
        ensure_job_epoch_id: str = "",
        ensure_exp_record: dict[str, Any] | None = None,
        in_flight_backlog_item_id: str = "",
        autopilot_work_state: str = "",
        autopilot_summary: str = "",
    ) -> dict[str, Any]:
        """Transactionally transition Slurm intent, experiment link, backlog `IN_FLIGHT_SLURM`, and single-shot GPU release."""
        project_id = self._project_ref(project_id)
        slurm_job_id = _canon_id(slurm_job_id)
        ensure_job_epoch_id = _canon_id(ensure_job_epoch_id)
        claim_token = _canon_id(claim_token)
        autopilot_work_state = _canon_enum(autopilot_work_state)
        tgt_j = _canon_enum(new_job_state)
        tgt_e = _canon_enum(new_exp_status) or tgt_j
        exp_id = _canon_id(exp_id)
        job_key = _canon_id(job_key)
        in_flight_backlog_item_id = _canon_id(in_flight_backlog_item_id)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            now = time.time()
            meta_row = conn.execute(
                "SELECT * FROM project_autopilot_meta WHERE project_id = ?",
                (project_id,),
            ).fetchone()
            cur_gpu = float(meta_row["gpu_hours_reserved"]) if meta_row is not None else 0.0

            e_row, j_row, check_bid, bl_row, conflict = self._validate_slurm_owners(
                conn, project_id, exp_id, job_key, in_flight_backlog_item_id,
                _canon_id((ensure_exp_record or {}).get("backlog_item_id")),
            )
            eff_exp_id = e_row["exp_id"] if e_row else exp_id
            bound_key = e_row["slurm_job_key"] if e_row else ""
            eff_job_key = job_key or bound_key or _default_job_key(project_id, eff_exp_id)
            submitted_at = j_row["submitted_at"] if j_row else e_row["created_at"] if e_row else now
            if slurm_job_id and (not j_row or not j_row["slurm_job_id"]) and self._slurm_id_bound(
                slurm_job_id, eff_job_key, submitted_at, conn,
            ):
                conflict = f"Scheduler ID {slurm_job_id} is already bound to another Slurm job."
            if not eff_exp_id and ensure_exp_record is not None and job_key.startswith(f"{project_id}:"):
                # Preserve job-only repair of a missing experiment. Never insert
                # over an unrelated experiment excluded by the scoped lookup.
                candidate = _canon_id(job_key[len(project_id) + 1:])
                if conn.execute("SELECT 1 FROM preregistered_experiments WHERE exp_id = ?", (candidate,)).fetchone():
                    conflict = conflict or f"Cannot repair an unrelated experiment `{candidate}`."
                else:
                    eff_exp_id = candidate
            if conflict:
                conn.execute("ROLLBACK")
                return {
                    "released": False,
                    "stale_ignored": True,
                    "ownership_conflict": True,
                    "reason": conflict,
                    "released_gpu_hours": 0.0,
                    "gpu_hours_reserved": round(cur_gpu, 4),
                }
            bl_finalized = bl_row is not None and bl_row["status"] in FINALIZED_BACKLOG_STATES

            j_st = j_row["state"] if j_row is not None else ""
            e_st = e_row["status"] if e_row is not None else ""
            j_rel_done = bool(j_row is not None and int(j_row["gpu_released"] or 0) != 0)
            j_tok = str(j_row["dispatch_token"] or "") if j_row is not None else ""
            j_lease = float(j_row["dispatch_lease_until"] or 0.0) if j_row is not None else 0.0

            # R9-01: Fencing token & active dispatch lease protection!
            if claim_token and j_tok and claim_token != j_tok:
                conn.execute("COMMIT")
                return {
                    "released": False,
                    "stale_ignored": True,
                    "fenced_out": True,
                    "released_gpu_hours": 0.0,
                    "gpu_hours_reserved": round(cur_gpu, 4),
                }
            caller_owns_claim = bool(claim_token and j_tok and claim_token == j_tok)
            live_foreign_lease = bool(j_row is not None and j_st == "INTENT_RECORDED" and j_lease > now and not caller_owns_claim)
            if live_foreign_lease and {tgt_j, tgt_e} & (SLURM_ABORT_STATES | {"SUBMISSION_UNCERTAIN", "OUTCOME_UNKNOWN"}):
                conn.execute("COMMIT")
                return {
                    "released": False,
                    "stale_ignored": True,
                    "lease_active": True,
                    "released_gpu_hours": 0.0,
                    "gpu_hours_reserved": round(cur_gpu, 4),
                }

            # Centralized monotonic predecessor matrix (R8-02 & R15-02):
            # 1. Any terminal state on EITHER linked row (excluding pre-run `'PREREGISTERED'` on `e_row`) permanently blocks re-transition!
            if (
                j_rel_done
                or is_slurm_terminal_state(j_st)
                or is_slurm_experiment_terminal_state(e_st)
            ):
                conn.execute("COMMIT")
                return {
                    "released": False,
                    "stale_ignored": True,
                    "released_gpu_hours": 0.0,
                    "gpu_hours_reserved": round(cur_gpu, 4),
                }

            # 2. Holding / abort transitions require an existing holding/preregistered predecessor and zero active rows!
            target_is_hold_or_abort = (tgt_j in (SLURM_HOLD_STATES | SLURM_ABORT_STATES)) or (tgt_e in (SLURM_HOLD_STATES | SLURM_ABORT_STATES))
            if target_is_hold_or_abort or tgt_j == "OUTCOME_UNKNOWN":
                if (
                    (j_row is None and e_row is None)
                    or (j_row and j_row["slurm_job_id"])
                    or slurm_job_id
                    or (j_st in SLURM_ACTIVE_STATES)
                    or (e_st in SLURM_ACTIVE_STATES)
                    or not ((j_st in SLURM_HOLD_STATES) or (e_st in (SLURM_HOLD_STATES | {"PREREGISTERED"})))
                ):
                    conn.execute("COMMIT")
                    return {
                        "released": False,
                        "stale_ignored": True,
                        "released_gpu_hours": 0.0,
                        "gpu_hours_reserved": round(cur_gpu, 4),
                    }
            else:
                # 3. Acceptance / active repair must never resurrect a finalized backlog task or operate on nonexistent rows!
                if bl_finalized or (j_row is None and e_row is None and ensure_exp_record is None and not ensure_job_script_path):
                    conn.execute("COMMIT")
                    return {
                        "released": False,
                        "stale_ignored": True,
                        "released_gpu_hours": 0.0,
                        "gpu_hours_reserved": round(cur_gpu, 4),
                    }

            j_in_hold = j_st in SLURM_HOLD_STATES
            e_in_hold = e_st in (SLURM_HOLD_STATES | {"PREREGISTERED"})
            was_holding = (j_in_hold or e_in_hold) and not j_rel_done

            gpu_to_release = 0.0
            is_aborting = (tgt_j in SLURM_ABORT_STATES) or (tgt_e in SLURM_ABORT_STATES)
            if was_holding and is_aborting:
                gpu_to_release = self._compute_attributable_gpu_refund(
                    conn,
                    project_id=project_id,
                    cur_gpu=cur_gpu,
                    j_row=j_row,
                    e_row=e_row,
                    eff_job_key=eff_job_key,
                    caller_release_hint=release_gpu_hours,
                )

            new_gpu = cur_gpu
            released = False
            if gpu_to_release > 0.0 and meta_row is not None:
                new_gpu = max(0.0, round(cur_gpu - gpu_to_release, 6))
                conn.execute(
                    """
                    UPDATE project_autopilot_meta
                    SET gpu_hours_reserved = ?, last_heartbeat_at = ?
                    WHERE project_id = ?
                    """,
                    (new_gpu, now, project_id),
                )
                released = True

            if j_row is not None:
                eff_jid = slurm_job_id or str(j_row["slurm_job_id"] or "")
                next_j_gpu = 0.0 if is_aborting else float(j_row["reserved_gpu_hours"] or 0.0)
                next_j_rel = 1 if is_aborting else int(j_row["gpu_released"] or 0)
                conn.execute(
                    """
                    UPDATE slurm_jobs
                    SET state = ?, slurm_job_id = ?, reserved_gpu_hours = ?, gpu_released = ?,
                        dispatch_lease_until = 0.0,
                        backlog_item_id = CASE WHEN backlog_item_id = '' AND ? != '' THEN ? ELSE backlog_item_id END,
                        updated_at = ?
                    WHERE job_key = ? AND project_id = ?
                    """,
                    (tgt_j, eff_jid, next_j_gpu, next_j_rel, check_bid, check_bid, now, str(j_row["job_key"]), project_id),
                )
            elif eff_job_key and not is_aborting and (ensure_job_script_path or slurm_job_id or tgt_j in SLURM_ACTIVE_STATES):
                conn.execute(
                    """
                    INSERT INTO slurm_jobs
                    (job_key, project_id, slurm_job_id, epoch_id, script_path, state, exit_code, reserved_gpu_hours, gpu_released, backlog_item_id, manifest_json, submitted_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, '', 0.0, 0, ?, '', ?, ?)
                    """,
                    (eff_job_key, project_id, slurm_job_id, ensure_job_epoch_id, ensure_job_script_path, tgt_j, check_bid, now, now),
                )

            if e_row is not None:
                conn.execute(
                    """
                    UPDATE preregistered_experiments
                    SET slurm_job_key = CASE WHEN ? != '' THEN ? ELSE slurm_job_key END,
                        backlog_item_id = ?, status = ?, updated_at = ?
                    WHERE exp_id = ? AND project_id = ?
                    """,
                    (eff_job_key, eff_job_key, check_bid, tgt_e, now, str(e_row["exp_id"]), project_id),
                )
            elif ensure_exp_record is not None and eff_exp_id:
                rec_m = ensure_exp_record.get("manifest") or {}
                rec_m_json = json.dumps(rec_m, sort_keys=True, ensure_ascii=False)
                rec_m_sha = hashlib.sha256(rec_m_json.encode("utf-8")).hexdigest()
                conn.execute(
                    """
                    INSERT INTO preregistered_experiments
                    (exp_id, project_id, backlog_item_id, base_epoch_id, manifest_sha256, manifest_json,
                     execution_mode, slurm_job_key, status, result_json, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, 'slurm', ?, ?, '{}', ?, ?)
                    """,
                    (
                        eff_exp_id,
                        project_id,
                        check_bid,
                        _canon_id(ensure_exp_record.get("base_epoch_id")),
                        rec_m_sha,
                        rec_m_json,
                        eff_job_key,
                        tgt_e,
                        now,
                        now,
                    ),
                )

            if in_flight_backlog_item_id and not is_aborting and tgt_j in SLURM_ACTIVE_STATES:
                conn.execute(
                    """
                    UPDATE research_backlog
                    SET status = 'IN_FLIGHT_SLURM', updated_at = ?
                    WHERE item_id = ? AND project_id = ?
                      AND status NOT IN ('RESOLVED', 'SPLIT_INTO_SUBTASKS', 'ESCALATED_TO_PI', 'AGENT_EXHAUSTED')
                    """,
                    (now, check_bid, project_id),
                )

            if autopilot_work_state:
                if meta_row is None:
                    conn.execute(
                        """
                        INSERT INTO project_autopilot_meta (project_id, work_state, last_heartbeat_at, last_summary)
                        VALUES (?, ?, ?, ?)
                        """,
                        (project_id, autopilot_work_state, now, autopilot_summary),
                    )
                else:
                    conn.execute(
                        """
                        UPDATE project_autopilot_meta
                        SET work_state = ?, last_heartbeat_at = ?, last_summary = CASE WHEN ? != '' THEN ? ELSE last_summary END
                        WHERE project_id = ?
                        """,
                        (autopilot_work_state, now, autopilot_summary, autopilot_summary, project_id),
                    )

            conn.execute("COMMIT")
            return {
                "released": released,
                "stale_ignored": False,
                "released_gpu_hours": round(gpu_to_release if released else 0.0, 4),
                "gpu_hours_reserved": round(new_gpu, 4),
            }
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()


    def cleanup_confirmed_absent_missing_id_slurm(
        self,
        project_id: str,
        *,
        job_key: str,
        exp_id: str,
        script_path: str = "",
        epoch_id: str = "",
        hold_critique: str = "",
    ) -> dict[str, Any]:
        """Atomically revalidate missing scheduler ID & non-terminal state, release GPU reservation once, and reopen backlog."""
        project_id = self._project_ref(project_id)
        job_key = _canon_id(job_key)
        exp_id = _canon_id(exp_id)
        epoch_id = _canon_id(epoch_id)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            now = time.time()
            meta_row = conn.execute(
                "SELECT gpu_hours_reserved FROM project_autopilot_meta WHERE project_id = ?",
                (project_id,),
            ).fetchone()
            cur_gpu = float(meta_row["gpu_hours_reserved"]) if meta_row is not None else 0.0
            e_row, j_row, eff_bid, bl_row, conflict = self._validate_slurm_owners(
                conn, project_id, exp_id, job_key,
            )
            if conflict:
                conn.execute("ROLLBACK")
                return {
                    "cleaned": False, "stale_ignored": True, "ownership_conflict": True, "reason": conflict,
                    "recovered_slurm_job_id": "", "released": False, "released_gpu_hours": 0.0,
                    "gpu_hours_reserved": round(cur_gpu, 4),
                }
            if e_row:
                exp_id = e_row["exp_id"]
                job_key = job_key or e_row["slurm_job_key"] or _default_job_key(project_id, exp_id)

            cur_jid = j_row["slurm_job_id"] if j_row is not None else ""
            j_st = j_row["state"] if j_row is not None else ""
            e_st = e_row["status"] if e_row is not None else ""
            j_rel_done = bool(j_row is not None and int(j_row["gpu_released"] or 0) != 0)

            lease_active = bool(j_row and j_row["dispatch_lease_until"] > now)
            # Revalidate inside `BEGIN IMMEDIATE` (R15-02): `'PREREGISTERED'` is non-terminal and eligible for confirmed-absent cleanup!
            if (
                lease_active
                or cur_jid != ""
                or j_rel_done
                or (j_row is None and e_row is None)
                or (j_row is not None and is_slurm_terminal_state(j_st))
                or (e_row is not None and is_slurm_experiment_terminal_state(e_st))
            ):
                conn.execute("COMMIT")
                return {
                    "cleaned": False,
                    "stale_ignored": True,
                    "lease_active": lease_active,
                    "recovered_slurm_job_id": cur_jid,
                    "released": False,
                    "released_gpu_hours": 0.0,
                    "gpu_hours_reserved": round(cur_gpu, 4),
                }

            def _item_has_competing_live_slurm(cand_bid: str) -> bool:
                return self._has_competing_live_or_unharvested_slurm(
                    conn,
                    project_id=project_id,
                    item_id=cand_bid,
                    exclude_exp_id=exp_id or "",
                    exclude_job_key=job_key or "",
                )

            if not eff_bid:
                unowned_live_j = conn.execute(
                    """
                    SELECT state FROM slurm_jobs
                    WHERE project_id = ? AND backlog_item_id = '' AND job_key != ?
                    """,
                    (project_id, job_key or ""),
                ).fetchall()
                has_unowned_live = any(not is_slurm_terminal_state(str(rj["state"] or "")) for rj in unowned_live_j)
                if not has_unowned_live:
                    inflight_rows = conn.execute(
                        """
                        SELECT item_id FROM research_backlog
                        WHERE project_id = ? AND action_type = 'DESIGN_RUN_EXPERIMENT' AND status = 'IN_FLIGHT_SLURM'
                        """,
                        (project_id,),
                    ).fetchall()
                    orphan_cands = [
                        str(ir["item_id"])
                        for ir in inflight_rows
                        if not _item_has_competing_live_slurm(str(ir["item_id"]))
                    ]
                    if len(orphan_cands) == 1:
                        eff_bid = orphan_cands[0]
                        bl_row = conn.execute(
                            "SELECT status, hold_history_json FROM research_backlog WHERE item_id = ? AND project_id = ?",
                            (eff_bid, project_id),
                        ).fetchone()

            gpu_to_release = self._compute_attributable_gpu_refund(
                conn,
                project_id=project_id,
                cur_gpu=cur_gpu,
                j_row=j_row,
                e_row=e_row,
                eff_job_key=job_key or "",
            )

            new_gpu = cur_gpu
            released = False
            if gpu_to_release > 0.0 and meta_row is not None:
                new_gpu = max(0.0, round(cur_gpu - gpu_to_release, 6))
                conn.execute(
                    """
                    UPDATE project_autopilot_meta
                    SET gpu_hours_reserved = ?, last_heartbeat_at = ?
                    WHERE project_id = ?
                    """,
                    (new_gpu, now, project_id),
                )
                released = True

            eff_sp = script_path or (str(j_row["script_path"] or "") if j_row is not None else "")
            eff_ep = epoch_id or (str(j_row["epoch_id"] or "") if j_row is not None else "")
            if j_row is not None:
                conn.execute(
                    """
                    UPDATE slurm_jobs
                    SET state = 'SUBMISSION_ABORTED', exit_code = 'MISSING_SCHEDULER_JOB',
                        reserved_gpu_hours = 0.0, gpu_released = 1, dispatch_lease_until = 0.0, updated_at = ?
                    WHERE job_key = ? AND project_id = ?
                    """,
                    (now, job_key, project_id),
                )
            elif job_key:
                conn.execute(
                    """
                    INSERT INTO slurm_jobs
                    (job_key, project_id, slurm_job_id, epoch_id, script_path, state, exit_code, reserved_gpu_hours, gpu_released, backlog_item_id, manifest_json, submitted_at, updated_at)
                    VALUES (?, ?, '', ?, ?, 'SUBMISSION_ABORTED', 'MISSING_SCHEDULER_JOB', 0.0, 1, ?, '', ?, ?)
                    """,
                    (job_key, project_id, eff_ep, eff_sp, eff_bid, now, now),
                )

            if e_row is not None:
                conn.execute(
                    """
                    UPDATE preregistered_experiments
                    SET slurm_job_key = CASE WHEN ? != '' THEN ? ELSE slurm_job_key END,
                        status = 'SUBMISSION_ABORTED', updated_at = ?
                    WHERE exp_id = ? AND project_id = ?
                    """,
                    (job_key, job_key, now, exp_id, project_id),
                )

            if eff_bid and not _item_has_competing_live_slurm(eff_bid):
                if bl_row is not None and bl_row["status"] not in FINALIZED_BACKLOG_STATES:
                    try:
                        hist = json.loads(bl_row["hold_history_json"] or "[]")
                    except json.JSONDecodeError:
                        hist = []
                    if hold_critique:
                        hist.append(hold_critique[:1200])
                    conn.execute(
                        """
                        UPDATE research_backlog
                        SET status = 'OPEN_RETRY', hold_history_json = ?, updated_at = ?
                        WHERE item_id = ? AND project_id = ?
                          AND status NOT IN ('RESOLVED', 'SPLIT_INTO_SUBTASKS', 'ESCALATED_TO_PI', 'AGENT_EXHAUSTED')
                        """,
                        (json.dumps(hist, ensure_ascii=False), now, eff_bid, project_id),
                    )

            conn.execute("COMMIT")
            return {
                "cleaned": True,
                "stale_ignored": False,
                "recovered_slurm_job_id": "",
                "released": released,
                "released_gpu_hours": round(gpu_to_release if released else 0.0, 4),
                "gpu_hours_reserved": round(new_gpu, 4),
            }
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()


    def enqueue_backlog_item(
        self,
        *,
        project_id: str,
        fingerprint: str,
        tier: int,
        action_type: str,
        problem_statement: str,
        ev_score: float = 50.0,
        target_rel_path: str = "",
        anchor_locator: str = "",
        max_attempts: int = 3,
        directive_id: int | None = None,
    ) -> dict[str, Any]:
        """Insert or deduplicate an EV-ranked backlog item by structural `(project_id, fingerprint)`."""
        project_id = self._project_ref(project_id)
        fingerprint = _canon_id(fingerprint)
        action_type = _canon_enum(action_type)
        now = time.time()
        bind = hashlib.sha256(f"{project_id}|{fingerprint}".encode("utf-8")).hexdigest()[:12]
        item_id = f"bl-{bind}"
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            if directive_id is not None:
                conn.execute("""UPDATE directives SET backlog_item_id=? WHERE directive_id=? AND project_id=?
                                AND status='EFFECTIVE' AND kind='task' AND backlog_item_id=''""",
                             (item_id, directive_id, project_id))
            existing = conn.execute(
                "SELECT * FROM research_backlog WHERE project_id = ? AND fingerprint = ?",
                (project_id, fingerprint),
            ).fetchone()
            if existing is not None:
                ex_dict = dict(existing)
                conn.execute("COMMIT")
                return ex_dict
            conn.execute(
                """
                INSERT INTO research_backlog
                (item_id, project_id, fingerprint, tier, ev_score, action_type, target_rel_path, anchor_locator,
                 problem_statement, hold_history_json, attempt_count, max_attempts, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', 0, ?, 'OPEN', ?, ?)
                """,
                (
                    item_id,
                    project_id,
                    fingerprint,
                    int(tier),
                    float(ev_score),
                    action_type,
                    target_rel_path,
                    anchor_locator,
                    problem_statement,
                    int(max_attempts),
                    now,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM research_backlog WHERE item_id = ?", (item_id,)).fetchone()
            conn.execute("COMMIT")
            return dict(row)
        finally:
            conn.close()


    def next_open_backlog_item(self, project_id: str) -> dict[str, Any] | None:
        """Select highest-value actionable backlog item (`tier ASC` lexicographic priority, then `ev_score DESC`)."""
        project_id = self._project_ref(project_id)
        conn = self._connect()
        try:
            row = conn.execute(
                """
                SELECT * FROM research_backlog
                WHERE project_id = ? AND status IN ('OPEN', 'OPEN_RETRY')
                ORDER BY tier ASC, ev_score DESC, updated_at ASC
                LIMIT 1
                """,
                (project_id,),
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()


    @classmethod
    def _has_competing_live_or_unharvested_slurm(
        cls,
        conn: sqlite3.Connection,
        *,
        project_id: str,
        item_id: str,
        exclude_exp_id: str,
        exclude_job_key: str,
        superseded: set[str] | None = None,
    ) -> bool:
        """Only validated terminal outcomes may be superseded by a harvest."""
        other_e = conn.execute(
            """
            SELECT exp_id, status, slurm_job_key, harvested_by_backlog FROM preregistered_experiments
            WHERE project_id = ? AND backlog_item_id = ? AND execution_mode = 'slurm' AND exp_id != ?
            """,
            (project_id, item_id, exclude_exp_id),
        ).fetchall()
        for r_e in other_e:
            r_e_st = r_e["status"]
            r_jk = r_e["slurm_job_key"] or _default_job_key(project_id, r_e['exp_id'])
            r_jr = conn.execute(
                "SELECT state, slurm_job_id, gpu_released FROM slurm_jobs WHERE job_key = ? AND project_id = ?",
                (r_jk, project_id),
            ).fetchone()
            if r_jr and (r_jr["state"] in SLURM_ABORT_STATES or r_jr["gpu_released"]):
                continue
            if r_e_st in SLURM_ABORT_STATES or not r_e_st:
                continue
            if r_e_st == "PREREGISTERED" and not slurm_job_has_scheduler_acceptance(r_jr):
                continue
            if r_e["harvested_by_backlog"] and r_e_st not in SLURM_HOLD_STATES | SLURM_ACTIVE_STATES:
                continue
            if superseded is None:
                return True
            if r_e["exp_id"] in superseded:
                continue
            # A previous poll may already have persisted an unconsumed failure.
            if (r_e_st not in SLURM_FAILURE_RECOVERY_EXP_STATES or not r_jr
                    or not is_slurm_terminal_state(r_jr["state"])):
                return True
            _, _, _, _, conflict = cls._validate_slurm_owners(conn, project_id, r_e["exp_id"], r_jk, item_id)
            if conflict:
                return True
            superseded.add(r_e["exp_id"])
        other_j = conn.execute(
            "SELECT state, gpu_released FROM slurm_jobs WHERE project_id = ? AND backlog_item_id = ? AND job_key != ?",
            (project_id, item_id, exclude_job_key),
        ).fetchall()
        return any(
            int(r_j["gpu_released"] or 0) == 0
            and r_j["state"] in (SLURM_HOLD_STATES | SLURM_ACTIVE_STATES)
            for r_j in other_j
        )

    @classmethod
    def _validate_inflight_failure_ownership(
        cls,
        conn: sqlite3.Connection,
        *,
        project_id: str,
        item_id: str,
        source_exp_id: str,
    ) -> bool:
        """Verify legitimate Slurm failure recovery: unharvested Slurm `source_exp_id`, terminal non-conflicting linked job, & 0 competing live jobs."""
        src_eid = _canon_id(source_exp_id)
        if not src_eid:
            return False
        exp, job, _, _, conflict = cls._validate_slurm_owners(conn, project_id, src_eid, "", item_id)
        if (
            conflict or not exp or exp["backlog_item_id"] != item_id or exp["harvested_by_backlog"]
            or exp["status"] not in SLURM_FAILURE_RECOVERY_EXP_STATES
            or not job or not is_slurm_terminal_state(job["state"])
        ):
            return False
        return not cls._has_competing_live_or_unharvested_slurm(
            conn, project_id=project_id, item_id=item_id, exclude_exp_id=src_eid, exclude_job_key=job["job_key"],
        )

    def can_apply_backlog_failure(self, item_id: str, *, source_exp_id: str = "") -> tuple[bool, dict[str, Any]]:
        """Authoritatively check whether a non-resolving failure/recovery mutation is permitted on `item_id`."""
        item_id = _canon_id(item_id)
        src_eid_norm = _canon_id(source_exp_id)
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM research_backlog WHERE item_id = ?", (item_id,)).fetchone()
            if row is None:
                raise KeyError(f"Backlog item {item_id!r} not found.")
            cur = dict(row)
            cur_st_norm = cur.get("status", "")
            if cur_st_norm in FINALIZED_BACKLOG_STATES:
                return False, cur
            if cur_st_norm == "IN_FLIGHT_SLURM" or bool(src_eid_norm):
                ok = self._validate_inflight_failure_ownership(
                    conn,
                    project_id=str(cur["project_id"]),
                    item_id=item_id,
                    source_exp_id=src_eid_norm,
                )
                return ok, cur
            return True, cur
        finally:
            conn.close()


    def atomic_harvest_slurm_experiment(
        self,
        *,
        exp_id: str,
        project_id: str,
        new_exp_status: str,
        result: dict[str, Any] | None = None,
        resolved: bool = False,
        epoch_id: str = "",
        count_attempt: bool = True,
        hold_critique: str = "",
        override_status: str = "",
        failure_planner: Any = None,
        followup_item: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Apply a single outcome using the same ownership checks as a grouped harvest."""
        return self._harvest_slurm_group(
            project_id, [], exp_id=exp_id, new_exp_status=new_exp_status, result=result, resolved=resolved,
            epoch_id=epoch_id, count_attempt=count_attempt, hold_critique=hold_critique,
            override_status=override_status, failure_planner=failure_planner, followup_item=followup_item,
        )

    def _harvest_slurm_group(
        self, project_id: str, peers: list[dict[str, Any]], *, exp_id: str, new_exp_status: str,
        result: dict[str, Any] | None = None, resolved: bool = False, epoch_id: str = "",
        count_attempt: bool = True, hold_critique: str = "", override_status: str = "",
        failure_planner: Any = None, followup_item: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Persist terminal results now, but consume the item only after every competitor is done."""
        project_id = self._project_ref(project_id)
        override_status = _canon_enum(override_status)
        src_eid = _canon_id(exp_id)
        tgt_st = _canon_enum(new_exp_status)
        c_ep = _canon_id(epoch_id)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            now = time.time()
            erow, src_jrow, bid, bl_row, conflict = self._validate_slurm_owners(conn, project_id, src_eid, "")
            if (
                conflict or not erow or erow["harvested_by_backlog"] or not bl_row
                or not src_jrow or not is_slurm_terminal_state(src_jrow["state"])
            ):
                conn.execute("COMMIT")
                return {"claimed": False, "stale_ignored": True, "backlog_applied": False}
            cur_est = erow["status"]
            src_jkey = src_jrow["job_key"]
            persisted_job_ep = src_jrow["epoch_id"]
            is_legacy_accepted_prereg = cur_est == "PREREGISTERED" and slurm_job_has_scheduler_acceptance(src_jrow)
            is_unconsumed_terminal = cur_est not in (SLURM_HOLD_STATES | SLURM_ACTIVE_STATES | SLURM_ABORT_STATES | {"", "PREREGISTERED"})
            if cur_est != "RUNNING" and not is_legacy_accepted_prereg and not is_unconsumed_terminal:
                conn.execute("COMMIT")
                return {"claimed": False, "stale_ignored": True, "backlog_applied": False}

            # R17-03 & R18-03: Reject contradictory nonempty caller epochs on EVERY harvest path (`resolved=True` & `resolved=False`) BEFORE consuming `harvested_by_backlog`!
            if c_ep and c_ep != persisted_job_ep:
                conn.execute("COMMIT")
                return {"claimed": False, "stale_ignored": True, "epoch_conflict": True, "backlog_applied": False}
            cur_bl = dict(bl_row)
            cur_bl_st = cur_bl.get("status", "")
            can_restore_finalized = False
            if cur_bl_st in FINALIZED_BACKLOG_STATES:
                if resolved and followup_item is not None and cur_bl_st == "RESOLVED":
                    can_restore_finalized = self._resolution_epoch_owned_by_experiment(
                        conn,
                        project_id=project_id,
                        item_id=bid,
                        exp_id=src_eid,
                        src_jkey=src_jkey,
                        persisted_job_ep=persisted_job_ep,
                        caller_ep=c_ep,
                        cur_res_ep=str(cur_bl.get("resolution_epoch_id") or ""),
                        attempt_count=int(cur_bl.get("attempt_count") or 0),
                    )
                if not can_restore_finalized:
                    conn.execute("COMMIT")
                    return {"claimed": False, "stale_ignored": True, "backlog_applied": False}

            eff_est = tgt_st or cur_est
            r_json = (
                json.dumps(result, sort_keys=True, ensure_ascii=False)
                if result is not None
                else str(erow["result_json"] or "{}")
            )

            def _ensure_followup_inserted() -> None:
                if followup_item is None:
                    return
                fp_f = _canon_id(followup_item["fingerprint"])
                ex_f = conn.execute(
                    "SELECT item_id FROM research_backlog WHERE project_id = ? AND fingerprint = ?",
                    (project_id, fp_f),
                ).fetchone()
                if ex_f is None:
                    f_bind = hashlib.sha256(f"{project_id}|{fp_f}".encode("utf-8")).hexdigest()[:12]
                    conn.execute(
                        """
                        INSERT INTO research_backlog
                        (item_id, project_id, fingerprint, tier, ev_score, action_type, target_rel_path, anchor_locator,
                         problem_statement, hold_history_json, attempt_count, max_attempts, status, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', 0, ?, 'OPEN', ?, ?)
                        """,
                        (
                            f"bl-{f_bind}",
                            project_id,
                            fp_f,
                            int(followup_item.get("tier", 1)),
                            float(followup_item.get("ev_score", 95.0)),
                            _canon_enum(followup_item["action_type"]),
                            str(followup_item.get("target_rel_path", "paper/main.tex")),
                            str(followup_item.get("anchor_locator", "")),
                            str(followup_item["problem_statement"]),
                            int(followup_item.get("max_attempts", 3)),
                            now,
                            now,
                        ),
                    )

            superseded = set()
            for peer in peers:
                eid = peer["exp_id"]
                exp, job, _, _, conflict = self._validate_slurm_owners(conn, project_id, eid, "", bid)
                if (conflict or not exp or exp["harvested_by_backlog"] or not job
                        or not is_slurm_terminal_state(job["state"])
                        or (peer.get("epoch_id") and peer["epoch_id"] != job["epoch_id"])
                        or exp["status"] not in {"RUNNING", "PREREGISTERED", peer["new_exp_status"]}):
                    continue
                superseded.add(eid)
                if exp["status"] != peer["new_exp_status"]:
                    conn.execute(
                        """UPDATE preregistered_experiments SET status = ?, result_json = ?, updated_at = ?
                           WHERE exp_id = ? AND project_id = ?""",
                        (peer["new_exp_status"], json.dumps(peer["result"], sort_keys=True, ensure_ascii=False),
                         now, eid, project_id),
                    )
            if not can_restore_finalized and self._has_competing_live_or_unharvested_slurm(
                conn, project_id=project_id, item_id=bid, exclude_exp_id=src_eid,
                exclude_job_key=src_jkey, superseded=superseded,
            ):
                if not is_unconsumed_terminal and (result is not None or cur_bl_st == "IN_FLIGHT_SLURM"):
                    conn.execute(
                        """UPDATE preregistered_experiments SET status = ?, result_json = ?, updated_at = ?
                           WHERE exp_id = ? AND project_id = ?""",
                        (eff_est, r_json, now, src_eid, project_id),
                    )
                conn.execute("COMMIT")
                return {"claimed": False, "stale_ignored": True, "backlog_applied": False}
            if can_restore_finalized:
                _ensure_followup_inserted()
            elif resolved:
                eff_res_ep = persisted_job_ep
                hist = json.loads(cur_bl.get("hold_history_json") or "[]")
                if hold_critique:
                    hist.append(hold_critique[:1200])
                attempts = int(cur_bl["attempt_count"]) + (1 if count_attempt else 0)
                conn.execute(
                    """
                    UPDATE research_backlog
                    SET attempt_count = ?, hold_history_json = ?, status = 'RESOLVED',
                        resolution_epoch_id = ?,
                        updated_at = ?
                    WHERE item_id = ? AND project_id = ?
                    """,
                    (attempts, json.dumps(hist, ensure_ascii=False), eff_res_ep, now, bid, project_id),
                )
                _ensure_followup_inserted()
            else:
                eff_crit = hold_critique
                eff_override = override_status
                eff_cnt = count_attempt
                eff_prob = str(cur_bl["problem_statement"])
                eff_add_max = 0
                subtasks_list: list[dict[str, Any]] = []
                if failure_planner is not None:
                    plan = failure_planner(cur_bl)
                    eff_crit = str(plan.get("hold_critique", eff_crit))
                    eff_override = _canon_enum(plan.get("override_status", eff_override))
                    eff_cnt = bool(plan.get("count_attempt", eff_cnt))
                    if str(plan.get("updated_problem_statement", "")).strip():
                        eff_prob = str(plan["updated_problem_statement"]).strip()
                    eff_add_max = max(0, int(plan.get("add_max_attempts", 0)))
                    subtasks_list = list(plan.get("subtasks") or [])
                spawned_ids: list[str] = []
                for st_spec in subtasks_list:
                    st_fp = _canon_id(st_spec["fingerprint"])
                    ex_st = conn.execute(
                        "SELECT item_id FROM research_backlog WHERE project_id = ? AND fingerprint = ?",
                        (project_id, st_fp),
                    ).fetchone()
                    if ex_st is not None:
                        spawned_ids.append(str(ex_st["item_id"]))
                    else:
                        st_bind = hashlib.sha256(f"{project_id}|{st_fp}".encode("utf-8")).hexdigest()[:12]
                        st_iid = f"bl-{st_bind}"
                        conn.execute(
                            """
                            INSERT INTO research_backlog
                            (item_id, project_id, fingerprint, tier, ev_score, action_type, target_rel_path, anchor_locator,
                             problem_statement, hold_history_json, attempt_count, max_attempts, status, created_at, updated_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', 0, ?, 'OPEN', ?, ?)
                            """,
                            (
                                st_iid,
                                project_id,
                                st_fp,
                                int(st_spec["tier"]),
                                float(st_spec["ev_score"]),
                                _canon_enum(st_spec["action_type"]),
                                str(st_spec["target_rel_path"]),
                                str(st_spec["anchor_locator"]),
                                str(st_spec["problem_statement"]),
                                int(st_spec.get("max_attempts", 3)),
                                now,
                                now,
                            ),
                        )
                        spawned_ids.append(st_iid)
                if spawned_ids and "{spawned_ids}" in eff_crit:
                    eff_crit = eff_crit.replace("{spawned_ids}", str(spawned_ids))
                hist = json.loads(cur_bl.get("hold_history_json") or "[]")
                if eff_crit:
                    hist.append(eff_crit[:1200])
                max_att = int(cur_bl["max_attempts"]) + eff_add_max
                if eff_override:
                    next_bl_st = eff_override
                    attempts = int(cur_bl["attempt_count"]) + (1 if eff_cnt else 0)
                elif not eff_cnt:
                    next_bl_st = "OPEN_RETRY"
                    attempts = int(cur_bl["attempt_count"])
                else:
                    attempts = int(cur_bl["attempt_count"]) + 1
                    next_bl_st = "ESCALATED_TO_PI" if attempts >= max_att else "OPEN_RETRY"
                conn.execute(
                    """
                    UPDATE research_backlog
                    SET attempt_count = ?, max_attempts = ?, problem_statement = ?, hold_history_json = ?,
                        status = ?, updated_at = ?
                    WHERE item_id = ? AND project_id = ?
                    """,
                    (attempts, max_att, eff_prob, json.dumps(hist, ensure_ascii=False), next_bl_st, now, bid, project_id),
                )

            # Consume only after the backlog update or owned follow-up repair succeeded.
            if superseded:
                conn.executemany(
                    """UPDATE preregistered_experiments
                       SET result_json = json_set(CASE WHEN json_valid(result_json) THEN result_json ELSE '{}' END,
                                                  '$.terminal_status', status),
                           status = 'SUPERSEDED', harvested_by_backlog = 1, updated_at = ?
                       WHERE exp_id = ? AND project_id = ?""",
                    [(now, eid, project_id) for eid in superseded],
                )
            if not src_jrow["backlog_item_id"]:
                conn.execute("UPDATE slurm_jobs SET backlog_item_id = ? WHERE job_key = ?", (bid, src_jkey))
            conn.execute(
                """UPDATE preregistered_experiments
                   SET status = ?, slurm_job_key = ?, backlog_item_id = ?, result_json = ?,
                       harvested_by_backlog = 1, updated_at = ?
                   WHERE exp_id = ? AND project_id = ?""",
                (eff_est, src_jkey, bid, r_json, now, src_eid, project_id),
            )
            conn.execute("COMMIT")
            return {"claimed": True, "stale_ignored": False, "backlog_applied": True, "status": eff_est}
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()


    def record_backlog_attempt(
        self,
        item_id: str,
        *,
        resolved: bool,
        epoch_id: str = "",
        hold_critique: str = "",
        in_flight_slurm: bool = False,
        count_attempt: bool = True,
        override_status: str = "",
        updated_problem_statement: str = "",
        add_max_attempts: int = 0,
        source_exp_id: str = "",
    ) -> dict[str, Any]:
        """Mark backlog item `RESOLVED`, `IN_FLIGHT_SLURM`, `OPEN_RETRY`, `SPLIT_INTO_SUBTASKS`, or `ESCALATED_TO_PI`."""
        item_id = _canon_id(item_id)
        epoch_id = _canon_id(epoch_id)
        override_status = _canon_enum(override_status)
        src_eid_norm = _canon_id(source_exp_id)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            now = time.time()
            row = conn.execute("SELECT * FROM research_backlog WHERE item_id = ?", (item_id,)).fetchone()
            if row is None:
                conn.execute("ROLLBACK")
                raise KeyError(f"Backlog item {item_id!r} not found.")
            cur = dict(row)
            cur_st_norm = cur.get("status", "")
            # R10-02, R11-01, R12-01 & R12-05: Protect finalized backlog states unconditionally, enforce Slurm failure
            # ownership on `IN_FLIGHT_SLURM`, and enforce single-shot idempotent experiment accounting via `harvested_by_backlog`!
            if cur_st_norm in FINALIZED_BACKLOG_STATES:
                conn.execute("COMMIT")
                return {**cur, "stale_ignored": True}
            if (not resolved) and (not in_flight_slurm) and (cur_st_norm == "IN_FLIGHT_SLURM" or bool(src_eid_norm)):
                if not self._validate_inflight_failure_ownership(
                    conn,
                    project_id=str(cur["project_id"]),
                    item_id=item_id,
                    source_exp_id=src_eid_norm,
                ):
                    conn.execute("COMMIT")
                    return {**cur, "stale_ignored": True}
            elif resolved and src_eid_norm:
                src_r = conn.execute(
                    "SELECT backlog_item_id, execution_mode, status, harvested_by_backlog FROM preregistered_experiments WHERE exp_id = ? AND project_id = ?",
                    (src_eid_norm, str(cur["project_id"])),
                ).fetchone()
                if (
                    src_r is None
                    or src_r["backlog_item_id"] != item_id
                    or src_r["execution_mode"] != "slurm"
                    or int(src_r["harvested_by_backlog"] or 0) != 0
                ):
                    conn.execute("COMMIT")
                    return {**cur, "stale_ignored": True}
            hist: list[str] = json.loads(cur.get("hold_history_json") or "[]")
            if hold_critique:
                hist.append(hold_critique[:1200])
            max_att = int(cur["max_attempts"]) + max(0, int(add_max_attempts))
            prob_stmt = updated_problem_statement.strip() if updated_problem_statement.strip() else str(cur["problem_statement"])
            if resolved:
                new_status = "RESOLVED"
                attempts = int(cur["attempt_count"]) + (1 if count_attempt else 0)
            elif in_flight_slurm:
                new_status = "IN_FLIGHT_SLURM"
                attempts = int(cur["attempt_count"])
            elif override_status:
                new_status = override_status
                attempts = int(cur["attempt_count"]) + (1 if count_attempt else 0)
            elif not count_attempt:
                new_status = "OPEN_RETRY"
                attempts = int(cur["attempt_count"])
            else:
                attempts = int(cur["attempt_count"]) + 1
                new_status = "ESCALATED_TO_PI" if attempts >= max_att else "OPEN_RETRY"

            conn.execute(
                """
                UPDATE research_backlog
                SET attempt_count = ?, max_attempts = ?, problem_statement = ?, hold_history_json = ?, status = ?,
                    resolution_epoch_id = CASE WHEN ? != '' THEN ? ELSE resolution_epoch_id END,
                    updated_at = ?
                WHERE item_id = ?
                """,
                (attempts, max_att, prob_stmt, json.dumps(hist, ensure_ascii=False), new_status, epoch_id, epoch_id, now, item_id),
            )
            if src_eid_norm and not in_flight_slurm:
                conn.execute(
                    "UPDATE preregistered_experiments SET harvested_by_backlog = 1, updated_at = ? WHERE exp_id = ? AND project_id = ?",
                    (now, src_eid_norm, str(cur["project_id"])),
                )
            updated = dict(conn.execute("SELECT * FROM research_backlog WHERE item_id = ?", (item_id,)).fetchone())
            conn.execute("COMMIT")
            return updated
        finally:
            conn.close()


    def claim_local_experiment_execution(
        self,
        *,
        exp_id: str,
        project_id: str,
        backlog_item_id: str,
        base_epoch_id: str,
        manifest: dict[str, Any],
        local_lease_sec: float = 300.0,
    ) -> dict[str, Any]:
        """Transactionally acquire single-inflight execution rights for `local_cpu` with post-lock lease/PID & ownership fencing (`R17-02`/`R17-05`)."""
        project_id = self._project_ref(project_id)
        exp_id = _canon_id(exp_id)
        base_epoch_id = _canon_id(base_epoch_id)
        req_bid = _canon_id(backlog_item_id)
        if not req_bid:
            return {"allowed": False, "ownership_conflict": True, "terminal_rejected": True, "exclusive_claim": False, "backlog_status": ""}
        cur_pid = os.getpid()
        m_json = json.dumps(manifest, sort_keys=True, ensure_ascii=False)
        m_sha = hashlib.sha256(m_json.encode("utf-8")).hexdigest()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            now = time.time()
            lease_until = now + max(1.0, float(local_lease_sec))
            bl_row = conn.execute(
                "SELECT status FROM research_backlog WHERE item_id = ? AND project_id = ?",
                (req_bid, project_id),
            ).fetchone()
            bl_st = bl_row["status"] if bl_row is not None else ""
            if bl_row is None or bl_st in FINALIZED_BACKLOG_STATES:
                conn.execute("COMMIT")
                return {"allowed": False, "stale_ignored": True, "exclusive_claim": False, "backlog_status": bl_st}
            if bl_st == "IN_FLIGHT_SLURM" or self._has_competing_live_or_unharvested_slurm(
                conn,
                project_id=project_id,
                item_id=req_bid,
                exclude_exp_id=exp_id,
                exclude_job_key="",
            ):
                conn.execute("COMMIT")
                return {"allowed": False, "concurrent_inflight": True, "exclusive_claim": False, "backlog_status": bl_st}
            other_locs = conn.execute(
                """
                SELECT exp_id, local_lease_until, local_owner_pid FROM preregistered_experiments
                WHERE project_id = ? AND (backlog_item_id = ? OR backlog_item_id = '')
                  AND execution_mode = 'local_cpu'
                  AND status = 'RUNNING_LOCAL' AND exp_id != ?
                """,
                (project_id, req_bid, exp_id),
            ).fetchall()
            for o_loc in other_locs:
                if _is_local_claim_abandoned(dict(o_loc), now):
                    conn.execute(
                        """
                        UPDATE preregistered_experiments
                        SET status = 'LOCAL_ABORTED', local_lease_until = 0.0, updated_at = ?
                        WHERE exp_id = ? AND project_id = ? AND status = 'RUNNING_LOCAL'
                        """,
                        (now, str(o_loc["exp_id"]), project_id),
                    )
                else:
                    conn.execute("COMMIT")
                    return {"allowed": False, "concurrent_inflight": True, "exclusive_claim": False, "lease_active": True, "backlog_status": bl_st}
            existing = conn.execute(
                "SELECT project_id, backlog_item_id, status, manifest_sha256, execution_mode, local_lease_until, local_owner_pid FROM preregistered_experiments WHERE exp_id = ?",
                (exp_id,),
            ).fetchone()
            if existing is not None:
                if str(existing["manifest_sha256"]) != m_sha:
                    conn.execute("ROLLBACK")
                    raise RuntimeError(f"Pre-registration violation: cannot alter frozen manifest for `{exp_id}`!")
                if str(existing["project_id"] or "") != project_id:
                    conn.execute("COMMIT")
                    return {"allowed": False, "mode_conflict": True, "terminal_rejected": True, "exclusive_claim": False, "backlog_status": bl_st}
                ex_mode_loc = existing["execution_mode"]
                if ex_mode_loc != "local_cpu":
                    conn.execute("COMMIT")
                    return {"allowed": False, "mode_conflict": True, "terminal_rejected": True, "exclusive_claim": False, "backlog_status": bl_st}
                ex_bid_loc = existing["backlog_item_id"]
                ex_st = existing["status"]
                if ex_bid_loc and ex_bid_loc != req_bid:
                    conn.execute("COMMIT")
                    return {"allowed": False, "ownership_conflict": True, "terminal_rejected": True, "exclusive_claim": False, "backlog_status": bl_st}
                if not ex_bid_loc and ex_st not in ("", "PREREGISTERED", "LOCAL_ABORTED"):
                    conn.execute("COMMIT")
                    return {"allowed": False, "ownership_conflict": True, "terminal_rejected": True, "exclusive_claim": False, "backlog_status": bl_st}
                if ex_st == "RUNNING_LOCAL":
                    if not _is_local_claim_abandoned(dict(existing), now):
                        conn.execute("COMMIT")
                        return {
                            "allowed": False,
                            "idempotent_replay": True,
                            "concurrent_inflight": True,
                            "exclusive_claim": False,
                            "lease_active": True,
                            "backlog_status": bl_st,
                        }
                elif ex_st not in ("", "PREREGISTERED", "LOCAL_ABORTED"):
                    conn.execute("COMMIT")
                    return {"allowed": False, "terminal_rejected": True, "exclusive_claim": False, "backlog_status": bl_st}

            claim_token = uuid.uuid4().hex
            conn.execute(
                """
                INSERT INTO preregistered_experiments
                (exp_id, project_id, backlog_item_id, base_epoch_id, manifest_sha256, manifest_json,
                 execution_mode, slurm_job_key, status, result_json, local_claim_token, local_lease_until, local_owner_pid, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, 'local_cpu', '', 'RUNNING_LOCAL', '{}', ?, ?, ?, ?, ?)
                ON CONFLICT(exp_id) DO UPDATE SET
                    backlog_item_id = excluded.backlog_item_id,
                    status = 'RUNNING_LOCAL',
                    local_claim_token = excluded.local_claim_token,
                    local_lease_until = excluded.local_lease_until,
                    local_owner_pid = excluded.local_owner_pid,
                    updated_at = excluded.updated_at
                WHERE preregistered_experiments.execution_mode = 'local_cpu'
                """,
                (exp_id, project_id, req_bid, base_epoch_id, m_sha, m_json, claim_token, lease_until, cur_pid, now, now),
            )
            conn.execute("COMMIT")
            return {"allowed": True, "exclusive_claim": True, "claim_token": claim_token, "local_lease_until": lease_until, "backlog_status": bl_st}
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()

    def begin_local_promotion_phase(
        self,
        *,
        exp_id: str,
        project_id: str,
        claim_token: str,
        backlog_item_id: str,
        promotion_lease_sec: float = 120.0,
    ) -> bool:
        """Validate live post-lock `claim_token` & exact non-empty `backlog_item_id` ownership and extend lease (`R18-05`)."""
        project_id = self._project_ref(project_id)
        exp_id = _canon_id(exp_id)
        tok_norm = _canon_id(claim_token)
        req_bid = _canon_id(backlog_item_id)
        if not tok_norm or not req_bid:
            return False
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            now = time.time()
            erow = conn.execute(
                "SELECT backlog_item_id, execution_mode, status, local_claim_token, local_lease_until, local_owner_pid FROM preregistered_experiments WHERE exp_id = ? AND project_id = ?",
                (exp_id, project_id),
            ).fetchone()
            if (
                erow is None
                or erow["execution_mode"] != "local_cpu"
                or erow["status"] != "RUNNING_LOCAL"
                or erow["local_claim_token"] != tok_norm
            ):
                conn.execute("COMMIT")
                return False
            if _is_local_claim_abandoned(dict(erow), now):
                conn.execute(
                    "UPDATE preregistered_experiments SET status = 'LOCAL_ABORTED', local_lease_until = 0.0, updated_at = ? WHERE exp_id = ? AND project_id = ? AND status = 'RUNNING_LOCAL'",
                    (now, exp_id, project_id),
                )
                conn.execute("COMMIT")
                return False
            bid = erow["backlog_item_id"]
            if not bid or bid != req_bid:
                conn.execute("COMMIT")
                return False
            bl_row = conn.execute(
                "SELECT status FROM research_backlog WHERE item_id = ? AND project_id = ?",
                (bid, project_id),
            ).fetchone()
            bl_st = bl_row["status"] if bl_row is not None else ""
            if bl_row is None or bl_st in FINALIZED_BACKLOG_STATES or bl_st == "IN_FLIGHT_SLURM":
                conn.execute("COMMIT")
                return False
            if self._has_competing_live_or_unharvested_slurm(
                conn,
                project_id=project_id,
                item_id=bid,
                exclude_exp_id=exp_id,
                exclude_job_key="",
            ):
                conn.execute("COMMIT")
                return False
            new_lease = max(float(erow["local_lease_until"] or 0.0), now + max(10.0, float(promotion_lease_sec)))
            conn.execute(
                "UPDATE preregistered_experiments SET local_lease_until = ?, updated_at = ? WHERE exp_id = ? AND project_id = ?",
                (new_lease, now, exp_id, project_id),
            )
            conn.execute("COMMIT")
            return True
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()

    def abort_local_experiment_claim(self, *, exp_id: str, project_id: str, claim_token: str = "") -> bool:
        """Exception-safe cleanup releasing an active `RUNNING_LOCAL` claim; requires matching non-empty `claim_token` (`R16-02`)."""
        project_id = self._project_ref(project_id)
        exp_id = _canon_id(exp_id)
        tok_norm = _canon_id(claim_token)
        if not tok_norm:
            return False
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            now = time.time()
            row = conn.execute(
                "SELECT execution_mode, status, local_claim_token FROM preregistered_experiments WHERE exp_id = ? AND project_id = ?",
                (exp_id, project_id),
            ).fetchone()
            if (
                row is None
                or row["execution_mode"] != "local_cpu"
                or row["status"] != "RUNNING_LOCAL"
            ):
                conn.execute("COMMIT")
                return False
            cur_tok = row["local_claim_token"]
            if not cur_tok or tok_norm != cur_tok:
                conn.execute("COMMIT")
                return False
            conn.execute(
                """
                UPDATE preregistered_experiments
                SET status = 'LOCAL_ABORTED', local_lease_until = 0.0, updated_at = ?
                WHERE exp_id = ? AND project_id = ? AND status = 'RUNNING_LOCAL'
                """,
                (now, exp_id, project_id),
            )
            conn.execute("COMMIT")
            return True
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()

    def atomic_promote_and_finalize_local_experiment(
        self,
        *,
        exp_id: str,
        project_id: str,
        claim_token: str,
        trial_epoch_id: str,
        expected_parent_epoch_id: str,
        trial_content_sha256: str,
        worktree_dir: str,
        backlog_item_id: str,
        action_type: str,
        author_model: str,
        reason: str,
        new_exp_status: str,
        result: dict[str, Any] | None = None,
        followup_item: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Atomically fence post-lock `claim_token` & exact `backlog_item_id`, CAS-promote incumbent, finalize `RUNNING_LOCAL`, and resolve backlog (`R17-02`/`R17-05`)."""
        project_id = self._project_ref(project_id)
        exp_id = _canon_id(exp_id)
        trial_epoch_id = _canon_id(trial_epoch_id)
        if not trial_epoch_id:
            raise ValueError("trial_epoch_id must be non-empty.")
        expected_parent_epoch_id = _canon_id(expected_parent_epoch_id)
        action_type = _canon_enum(action_type)
        tok_norm = _canon_id(claim_token)
        req_bid = _canon_id(backlog_item_id)
        if not tok_norm or not req_bid:
            return {"promoted": False, "finalized": False, "stale_ignored": True, "fenced_out": True, "ownership_conflict": not bool(req_bid), "verdict": "FENCED_OUT", "incumbent_epoch_id": "", "reason": "Empty claim_token or backlog_item_id rejected."}
        tgt_st = _canon_enum(new_exp_status)
        r_json = json.dumps(result or {}, sort_keys=True, ensure_ascii=False)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            now = time.time()
            meta = conn.execute(
                "SELECT incumbent_epoch_id, promotions_count, no_improve_streak FROM project_autopilot_meta WHERE project_id = ?",
                (project_id,),
            ).fetchone()
            cur_inc = str(meta["incumbent_epoch_id"]) if meta else ""
            promos = int(meta["promotions_count"]) if meta else 0
            digest, replay = self._promotion_replay(
                conn, project_id, trial_epoch_id, meta, local=True,
                request=(expected_parent_epoch_id, trial_content_sha256, worktree_dir, req_bid,
                         action_type, author_model, reason, exp_id, tok_norm, tgt_st, r_json, followup_item),
            )
            if replay is not None:
                conn.execute("COMMIT")
                return replay
            if self._controls(conn, project_id)["paused"]:
                raise ProjectPaused(project_id)
            erow = conn.execute(
                "SELECT * FROM preregistered_experiments WHERE exp_id = ? AND project_id = ?",
                (exp_id, project_id),
            ).fetchone()
            if (
                erow is None
                or erow["execution_mode"] != "local_cpu"
                or erow["status"] != "RUNNING_LOCAL"
                or erow["local_claim_token"] != tok_norm
            ):
                conn.execute("COMMIT")
                return {
                    "promoted": False,
                    "finalized": False,
                    "stale_ignored": True,
                    "fenced_out": True,
                    "verdict": "FENCED_OUT",
                    "incumbent_epoch_id": cur_inc,
                    "reason": "Local execution claim missing or token mismatch before promotion.",
                }
            if _is_local_claim_abandoned(dict(erow), now):
                conn.execute(
                    "UPDATE preregistered_experiments SET status = 'LOCAL_ABORTED', local_lease_until = 0.0, updated_at = ? WHERE exp_id = ? AND project_id = ? AND status = 'RUNNING_LOCAL'",
                    (now, exp_id, project_id),
                )
                conn.execute("COMMIT")
                return {
                    "promoted": False,
                    "finalized": False,
                    "stale_ignored": True,
                    "fenced_out": True,
                    "lease_expired": True,
                    "verdict": "FENCED_OUT",
                    "incumbent_epoch_id": cur_inc,
                    "reason": "Local execution claim expired before promotion.",
                }
            persisted_bid = erow["backlog_item_id"]
            if not persisted_bid or persisted_bid != req_bid:
                conn.execute("COMMIT")
                return {
                    "promoted": False,
                    "finalized": False,
                    "stale_ignored": True,
                    "fenced_out": True,
                    "ownership_conflict": True,
                    "verdict": "FENCED_OUT",
                    "incumbent_epoch_id": cur_inc,
                    "reason": f"Experiment `{exp_id}` persisted owner `{persisted_bid}` does not match requested `{req_bid}`.",
                }
            bid = persisted_bid
            bl_row = conn.execute("SELECT * FROM research_backlog WHERE item_id = ? AND project_id = ?", (bid, project_id)).fetchone()
            cur_bl_st = bl_row["status"] if bl_row is not None else ""
            if (
                bl_row is None
                or cur_bl_st in FINALIZED_BACKLOG_STATES
                or cur_bl_st == "IN_FLIGHT_SLURM"
                or self._has_competing_live_or_unharvested_slurm(
                    conn,
                    project_id=project_id,
                    item_id=bid,
                    exclude_exp_id=exp_id,
                    exclude_job_key="",
                )
            ):
                conn.execute(
                    "UPDATE preregistered_experiments SET status = 'LOCAL_ABORTED', local_lease_until = 0.0, updated_at = ? WHERE exp_id = ? AND project_id = ?",
                    (now, exp_id, project_id),
                )
                conn.execute("COMMIT")
                return {
                    "promoted": False,
                    "finalized": True,
                    "stale_ignored": True,
                    "fenced_out": True,
                    "verdict": "FENCED_OUT",
                    "incumbent_epoch_id": cur_inc,
                    "reason": f"Backlog item `{bid}` concurrently finalized or claimed before local promotion.",
                }

            final_promote = True
            final_verdict = "PROMOTED"
            final_reason = reason
            meta_fenced = False
            if not cur_inc:
                final_promote = False
                final_verdict = "FENCED_OUT"
                final_reason = "Project incumbent has not been seeded; local promotion fenced out."
                meta_fenced = True
            elif erow["base_epoch_id"] != expected_parent_epoch_id or cur_inc != expected_parent_epoch_id:
                final_promote = False
                final_verdict = "STALE_BASE"
                final_reason = (f"Stale base: claimed {erow['base_epoch_id']!r}, expected "
                                f"{expected_parent_epoch_id!r}, incumbent {cur_inc!r}.")
            else:
                seen = conn.execute(
                    "SELECT first_epoch_id FROM seen_content_hashes WHERE project_id = ? AND content_sha256 = ?",
                    (project_id, trial_content_sha256),
                ).fetchone()
                if seen is not None:
                    final_promote = False
                    final_verdict = "OSCILLATION_REJECTED"
                    final_reason = f"Content hash matches prior epoch `{seen['first_epoch_id']}` (A->B->A cycle blocked)."

            conn.execute(
                """
                INSERT INTO candidate_epochs
                (project_id, epoch_id, parent_epoch_id, content_sha256, worktree_dir, backlog_item_id, action_type, author_model, verdict, verdict_reason, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project_id,
                    trial_epoch_id,
                    erow["base_epoch_id"],
                    trial_content_sha256,
                    worktree_dir,
                    bid,
                    action_type,
                    author_model,
                    final_verdict,
                    final_reason,
                    now,
                ),
            )
            if final_promote:
                conn.execute(
                    "INSERT OR IGNORE INTO seen_content_hashes (project_id, content_sha256, first_epoch_id, recorded_at) VALUES (?, ?, ?, ?)",
                    (project_id, trial_content_sha256, trial_epoch_id, now),
                )
                promos += 1
                upd_meta_local = conn.execute(
                    """
                    UPDATE project_autopilot_meta
                    SET incumbent_epoch_id = ?, incumbent_content_sha256 = ?, latest_epoch_id = ?,
                        promotions_count = ?, no_improve_streak = 0, last_heartbeat_at = ?, last_summary = ?
                    WHERE project_id = ?
                    """,
                    (trial_epoch_id, trial_content_sha256, trial_epoch_id, promos, now, final_reason[:240], project_id),
                )
                if upd_meta_local.rowcount != 1:
                    raise RuntimeError(f"R20-01: local incumbent pointer update affected {upd_meta_local.rowcount} rows for `{project_id}`.")
                conn.execute(
                    """
                    UPDATE preregistered_experiments
                    SET status = ?, result_json = ?, harvested_by_backlog = 1, local_lease_until = 0.0, updated_at = ?
                    WHERE exp_id = ? AND project_id = ?
                    """,
                    (tgt_st, r_json, now, exp_id, project_id),
                )
                attempts = int(bl_row["attempt_count"]) + 1
                conn.execute(
                    """
                    UPDATE research_backlog
                    SET attempt_count = ?, status = 'RESOLVED', resolution_epoch_id = ?, updated_at = ?
                    WHERE item_id = ? AND project_id = ?
                    """,
                    (attempts, trial_epoch_id, now, bid, project_id),
                )
                if followup_item is not None:
                    fp_f = _canon_id(followup_item["fingerprint"])
                    ex_f = conn.execute(
                        "SELECT item_id FROM research_backlog WHERE project_id = ? AND fingerprint = ?",
                        (project_id, fp_f),
                    ).fetchone()
                    if ex_f is None:
                        f_bind = hashlib.sha256(f"{project_id}|{fp_f}".encode("utf-8")).hexdigest()[:12]
                        conn.execute(
                            """
                            INSERT INTO research_backlog
                            (item_id, project_id, fingerprint, tier, ev_score, action_type, target_rel_path, anchor_locator,
                             problem_statement, hold_history_json, attempt_count, max_attempts, status, created_at, updated_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', 0, ?, 'OPEN', ?, ?)
                            """,
                            (
                                f"bl-{f_bind}",
                                project_id,
                                fp_f,
                                int(followup_item.get("tier", 1)),
                                float(followup_item.get("ev_score", 96.0)),
                                _canon_enum(followup_item["action_type"]),
                                str(followup_item.get("target_rel_path", "paper/main.tex")),
                                str(followup_item.get("anchor_locator", "")),
                                str(followup_item["problem_statement"]),
                                int(followup_item.get("max_attempts", 3)),
                                now,
                                now,
                            ),
                        )
                out_inc = trial_epoch_id
            else:
                conn.execute(
                    """
                    UPDATE project_autopilot_meta
                    SET latest_epoch_id = ?, last_heartbeat_at = ?, last_summary = ?
                    WHERE project_id = ?
                    """,
                    (trial_epoch_id, now, final_reason[:240], project_id),
                )
                conn.execute(
                    """
                    UPDATE preregistered_experiments
                    SET status = 'LOCAL_STALE_BASE', result_json = ?, harvested_by_backlog = 1, local_lease_until = 0.0, updated_at = ?
                    WHERE exp_id = ? AND project_id = ?
                    """,
                    (r_json, now, exp_id, project_id),
                )
                hist = json.loads(bl_row["hold_history_json"] or "[]")
                hist.append(final_reason[:1200])
                conn.execute(
                    "UPDATE research_backlog SET status = 'OPEN_RETRY', hold_history_json = ?, updated_at = ? WHERE item_id = ? AND project_id = ?",
                    (json.dumps(hist, ensure_ascii=False), now, bid, project_id),
                )
                out_inc = cur_inc
            self._append_event_in_tx(
                conn,
                project_id=project_id,
                event_type="candidate_promoted" if final_promote else "candidate_rolled_back",
                payload={
                    "epoch_id": trial_epoch_id,
                    "parent_epoch_id": expected_parent_epoch_id,
                    "backlog_item_id": bid,
                    "verdict": final_verdict,
                    "reason": final_reason,
                },
                ts=now,
            )
            outcome = {
                "promoted": final_promote,
                "finalized": True,
                "stale_ignored": False,
                "fenced_out": meta_fenced,
                "verdict": final_verdict,
                "incumbent_epoch_id": out_inc,
                "reason": final_reason,
            }
            self._record_promotion_receipt(conn, project_id, trial_epoch_id, digest, outcome)
            conn.execute("COMMIT")
            return outcome
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()

    def atomic_finalize_local_experiment(
        self,
        *,
        exp_id: str,
        project_id: str,
        claim_token: str,
        new_exp_status: str,
        backlog_item_id: str,
        result: dict[str, Any] | None = None,
        resolved: bool = False,
        epoch_id: str = "",
        count_attempt: bool = True,
        hold_critique: str = "",
        override_status: str = "",
        failure_planner: Any = None,
        followup_item: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Atomically fence post-lock live lease & exact non-empty `backlog_item_id`, release `RUNNING_LOCAL`, and commit backlog outcome (`R18-05`)."""
        project_id = self._project_ref(project_id)
        exp_id = _canon_id(exp_id)
        epoch_id = _canon_id(epoch_id)
        override_status = _canon_enum(override_status)
        tok_norm = _canon_id(claim_token)
        req_bid = _canon_id(backlog_item_id)
        if not tok_norm or not req_bid:
            return {"finalized": False, "stale_ignored": True, "fenced_out": True, "ownership_conflict": not bool(req_bid), "backlog_status": ""}
        tgt_st = _canon_enum(new_exp_status)
        r_json = json.dumps(result or {}, sort_keys=True, ensure_ascii=False)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            now = time.time()
            erow = conn.execute(
                "SELECT * FROM preregistered_experiments WHERE exp_id = ? AND project_id = ?",
                (exp_id, project_id),
            ).fetchone()
            if (
                erow is None
                or erow["execution_mode"] != "local_cpu"
                or erow["status"] != "RUNNING_LOCAL"
            ):
                conn.execute("COMMIT")
                return {"finalized": False, "stale_ignored": True, "backlog_status": ""}
            cur_tok = erow["local_claim_token"]
            if not cur_tok or tok_norm != cur_tok:
                conn.execute("COMMIT")
                return {"finalized": False, "stale_ignored": True, "fenced_out": True, "backlog_status": ""}
            if _is_local_claim_abandoned(dict(erow), now):
                conn.execute(
                    "UPDATE preregistered_experiments SET status = 'LOCAL_ABORTED', local_lease_until = 0.0, updated_at = ? WHERE exp_id = ? AND project_id = ? AND status = 'RUNNING_LOCAL'",
                    (now, exp_id, project_id),
                )
                conn.execute("COMMIT")
                return {"finalized": False, "stale_ignored": True, "fenced_out": True, "lease_expired": True, "backlog_status": ""}
            bid = erow["backlog_item_id"]
            if not bid or bid != req_bid:
                conn.execute("COMMIT")
                return {"finalized": False, "stale_ignored": True, "fenced_out": True, "ownership_conflict": True, "backlog_status": ""}
            conn.execute(
                """
                UPDATE preregistered_experiments
                SET status = ?, result_json = ?, harvested_by_backlog = 1, local_lease_until = 0.0, updated_at = ?
                WHERE exp_id = ? AND project_id = ? AND status = 'RUNNING_LOCAL'
                """,
                (tgt_st, r_json, now, exp_id, project_id),
            )
            out_bl_st = ""
            if bid:
                bl_row = conn.execute(
                    "SELECT * FROM research_backlog WHERE item_id = ? AND project_id = ?",
                    (bid, project_id),
                ).fetchone()
                if bl_row is not None:
                    cur_bl = dict(bl_row)
                    cur_bl_st = cur_bl.get("status", "")
                    out_bl_st = cur_bl_st
                    if cur_bl_st not in FINALIZED_BACKLOG_STATES:
                        if resolved:
                            hist = json.loads(cur_bl.get("hold_history_json") or "[]")
                            if hold_critique:
                                hist.append(hold_critique[:1200])
                            attempts = int(cur_bl["attempt_count"]) + (1 if count_attempt else 0)
                            conn.execute(
                                """
                                UPDATE research_backlog
                                SET attempt_count = ?, hold_history_json = ?, status = 'RESOLVED',
                                    resolution_epoch_id = CASE WHEN ? != '' THEN ? ELSE resolution_epoch_id END,
                                    updated_at = ?
                                WHERE item_id = ? AND project_id = ?
                                """,
                                (attempts, json.dumps(hist, ensure_ascii=False), epoch_id, epoch_id, now, bid, project_id),
                            )
                            out_bl_st = "RESOLVED"
                            if followup_item is not None:
                                fp_f = _canon_id(followup_item["fingerprint"])
                                ex_f = conn.execute(
                                    "SELECT item_id FROM research_backlog WHERE project_id = ? AND fingerprint = ?",
                                    (project_id, fp_f),
                                ).fetchone()
                                if ex_f is None:
                                    f_bind = hashlib.sha256(f"{project_id}|{fp_f}".encode("utf-8")).hexdigest()[:12]
                                    conn.execute(
                                        """
                                        INSERT INTO research_backlog
                                        (item_id, project_id, fingerprint, tier, ev_score, action_type, target_rel_path, anchor_locator,
                                         problem_statement, hold_history_json, attempt_count, max_attempts, status, created_at, updated_at)
                                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', 0, ?, 'OPEN', ?, ?)
                                        """,
                                        (
                                            f"bl-{f_bind}",
                                            project_id,
                                            fp_f,
                                            int(followup_item.get("tier", 1)),
                                            float(followup_item.get("ev_score", 96.0)),
                                            _canon_enum(followup_item["action_type"]),
                                            str(followup_item.get("target_rel_path", "paper/main.tex")),
                                            str(followup_item.get("anchor_locator", "")),
                                            str(followup_item["problem_statement"]),
                                            int(followup_item.get("max_attempts", 3)),
                                            now,
                                            now,
                                        ),
                                    )
                        elif cur_bl_st != "IN_FLIGHT_SLURM" and not self._has_competing_live_or_unharvested_slurm(
                            conn,
                            project_id=project_id,
                            item_id=bid,
                            exclude_exp_id=exp_id,
                            exclude_job_key="",
                        ):
                            eff_crit = hold_critique
                            eff_override = override_status
                            eff_cnt = count_attempt
                            eff_prob = str(cur_bl["problem_statement"])
                            eff_add_max = 0
                            subtasks_list: list[dict[str, Any]] = []
                            if failure_planner is not None:
                                plan = failure_planner(cur_bl)
                                eff_crit = str(plan.get("hold_critique", eff_crit))
                                eff_override = _canon_enum(plan.get("override_status", eff_override))
                                eff_cnt = bool(plan.get("count_attempt", eff_cnt))
                                if str(plan.get("updated_problem_statement", "")).strip():
                                    eff_prob = str(plan["updated_problem_statement"]).strip()
                                eff_add_max = max(0, int(plan.get("add_max_attempts", 0)))
                                subtasks_list = list(plan.get("subtasks") or [])
                            spawned_ids: list[str] = []
                            for st_spec in subtasks_list:
                                st_fp = _canon_id(st_spec["fingerprint"])
                                ex_st_r = conn.execute(
                                    "SELECT item_id FROM research_backlog WHERE project_id = ? AND fingerprint = ?",
                                    (project_id, st_fp),
                                ).fetchone()
                                if ex_st_r is not None:
                                    spawned_ids.append(str(ex_st_r["item_id"]))
                                else:
                                    st_bind = hashlib.sha256(f"{project_id}|{st_fp}".encode("utf-8")).hexdigest()[:12]
                                    st_iid = f"bl-{st_bind}"
                                    conn.execute(
                                        """
                                        INSERT INTO research_backlog
                                        (item_id, project_id, fingerprint, tier, ev_score, action_type, target_rel_path, anchor_locator,
                                         problem_statement, hold_history_json, attempt_count, max_attempts, status, created_at, updated_at)
                                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', 0, ?, 'OPEN', ?, ?)
                                        """,
                                        (
                                            st_iid,
                                            project_id,
                                            st_fp,
                                            int(st_spec["tier"]),
                                            float(st_spec["ev_score"]),
                                            _canon_enum(st_spec["action_type"]),
                                            str(st_spec["target_rel_path"]),
                                            str(st_spec["anchor_locator"]),
                                            str(st_spec["problem_statement"]),
                                            int(st_spec.get("max_attempts", 3)),
                                            now,
                                            now,
                                        ),
                                    )
                                    spawned_ids.append(st_iid)
                            if spawned_ids and "{spawned_ids}" in eff_crit:
                                eff_crit = eff_crit.replace("{spawned_ids}", str(spawned_ids))
                            hist = json.loads(cur_bl.get("hold_history_json") or "[]")
                            if eff_crit:
                                hist.append(eff_crit[:1200])
                            max_att = int(cur_bl["max_attempts"]) + eff_add_max
                            if eff_override:
                                next_bl_st = eff_override
                                attempts = int(cur_bl["attempt_count"]) + (1 if eff_cnt else 0)
                            elif not eff_cnt:
                                next_bl_st = "OPEN_RETRY"
                                attempts = int(cur_bl["attempt_count"])
                            else:
                                attempts = int(cur_bl["attempt_count"]) + 1
                                next_bl_st = "ESCALATED_TO_PI" if attempts >= max_att else "OPEN_RETRY"
                            conn.execute(
                                """
                                UPDATE research_backlog
                                SET attempt_count = ?, max_attempts = ?, problem_statement = ?, hold_history_json = ?,
                                    status = ?, updated_at = ?
                                WHERE item_id = ? AND project_id = ?
                                """,
                                (attempts, max_att, eff_prob, json.dumps(hist, ensure_ascii=False), next_bl_st, now, bid, project_id),
                            )
                            out_bl_st = next_bl_st
            conn.execute("COMMIT")
            return {"finalized": True, "stale_ignored": False, "backlog_status": out_bl_st}
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()

    def record_preregistered_experiment(
        self,
        *,
        exp_id: str,
        project_id: str,
        backlog_item_id: str,
        base_epoch_id: str,
        manifest: dict[str, Any],
        execution_mode: str,
        slurm_job_key: str = "",
        status: str = "PREREGISTERED",
        result: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Immutably freeze experiment estimand, denominator, seeds, and null/contradiction rule prior to run."""
        project_id = self._project_ref(project_id)
        exp_id = _canon_id(exp_id)
        backlog_item_id = _canon_id(backlog_item_id)
        base_epoch_id = _canon_id(base_epoch_id)
        slurm_job_key = _canon_id(slurm_job_key)
        execution_mode = _canon_enum(execution_mode, lower=True)
        status = _canon_enum(status)
        now = time.time()
        m_json = json.dumps(manifest, sort_keys=True, ensure_ascii=False)
        m_sha = hashlib.sha256(m_json.encode("utf-8")).hexdigest()
        r_json = json.dumps(result or {}, sort_keys=True, ensure_ascii=False)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute("SELECT project_id, manifest_sha256 FROM preregistered_experiments WHERE exp_id = ?", (exp_id,)).fetchone()
            if existing and existing["project_id"] != project_id:
                raise ValueError(f"Experiment {exp_id!r} belongs to another project.")
            if existing is not None and str(existing["manifest_sha256"]) != m_sha:
                conn.execute("ROLLBACK")
                raise RuntimeError(f"Pre-registration violation: cannot alter frozen manifest for `{exp_id}`!")
            init_gpu_charged = 0.0 if status == "PREREGISTERED" else -1.0
            conn.execute(
                """
                INSERT INTO preregistered_experiments
                (exp_id, project_id, backlog_item_id, base_epoch_id, manifest_sha256, manifest_json,
                 execution_mode, slurm_job_key, status, result_json, gpu_hours_charged, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(exp_id) DO UPDATE SET
                    slurm_job_key = CASE WHEN excluded.slurm_job_key != '' THEN excluded.slurm_job_key ELSE preregistered_experiments.slurm_job_key END,
                    status = excluded.status,
                    result_json = excluded.result_json,
                    updated_at = excluded.updated_at
                """,
                (exp_id, project_id, backlog_item_id, base_epoch_id, m_sha, m_json, execution_mode, slurm_job_key, status, r_json, init_gpu_charged, now, now),
            )
            out = dict(conn.execute("SELECT * FROM preregistered_experiments WHERE exp_id = ?", (exp_id,)).fetchone())
            conn.execute("COMMIT")
            return out
        finally:
            conn.close()

    def backup_snapshot(self, tag: str = "daily") -> str | None:
        """Write an atomic SQLite `.backup` snapshot into backed-up `$HOME/.foundry/state/snapshots/`."""
        if self.snapshot_dir is None:
            return None
        safe_tag = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in tag)
        dest = self.snapshot_dir / f"ledger_{safe_tag}.sqlite"
        src_conn = self._connect()
        try:
            with sqlite3.connect(str(dest)) as dst_conn:
                src_conn.backup(dst_conn)
        finally:
            src_conn.close()
        snaps = sorted(self.snapshot_dir.glob("ledger_*.sqlite"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in snaps[11:]:
            try:
                old.unlink()
            except OSError:
                pass
        return str(dest)
