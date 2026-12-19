"""Append-only SHA-256 hash-chained event spool + NFS-safe single-writer SQLite state machine."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sqlite3
import time
from typing import Any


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

    def _init_schema(self) -> None:
        conn = self._connect()
        try:
            conn.executescript(
                """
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
                    applied_at REAL DEFAULT 0.0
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
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    FOREIGN KEY(project_id) REFERENCES projects(project_id)
                );
                """
            )
            # Non-destructive v1 -> v4 schema migration
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(directives)").fetchall()}
            if "receipt" not in cols:
                conn.execute("ALTER TABLE directives ADD COLUMN receipt TEXT DEFAULT '';")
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
            conn.execute("INSERT OR REPLACE INTO schema_meta (key, value) VALUES ('schema_version', '4');")
        finally:
            conn.close()

    def append_event(self, project_id: str, event_type: str, payload: dict[str, Any]) -> str:
        """Append a cryptographically hash-chained event inside an atomic `BEGIN IMMEDIATE` write lock."""
        payload_json = json.dumps(payload, sort_keys=True, ensure_ascii=False)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            ts = time.time()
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
            conn.execute("COMMIT")
            return ev_hash
        except Exception:
            conn.execute("ROLLBACK")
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
        now = time.time()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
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
        now = time.time()
        m_json = json.dumps(metrics or {}, sort_keys=True, ensure_ascii=False)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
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
                """,
                (hypothesis_id, project_id, playbook, summary, status, failure_reason, m_json, now),
            )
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
                    verdict.upper(),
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
                "verdict": verdict.upper(),
            },
        )
        return seal_id

    def queue_directive(self, project_id: str, message: str) -> int:
        """Queue a non-disruptive PI steering note/idea for the next safe stage checkpoint."""
        now = time.time()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            cur = conn.execute(
                "INSERT INTO directives (project_id, message, status, created_at) VALUES (?, ?, 'queued', ?)",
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
        now = time.time()
        consumed: list[dict[str, Any]] = []
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute(
                "SELECT directive_id, message FROM directives WHERE project_id = ? AND status = 'queued' ORDER BY directive_id ASC",
                (project_id,),
            ).fetchall()
            for r in rows:
                did = int(r["directive_id"])
                receipt = f"applied_at_{stage_name}_{int(now)}"
                conn.execute(
                    "UPDATE directives SET status = 'applied', receipt = ?, applied_at = ? WHERE directive_id = ?",
                    (receipt, now, did),
                )
                consumed.append({"directive_id": did, "message": str(r["message"]), "receipt": receipt})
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
            self.append_event(project_id, "pi_directive_applied", item)
        return consumed

    def update_project_stage(self, project_id: str, new_stage: str, status: str = "active") -> None:
        now = time.time()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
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
                    "SELECT directive_id, message, status FROM directives WHERE project_id = ? ORDER BY directive_id DESC",
                    (r["project_id"],),
                ).fetchall()
                d["directives"] = [dict(x) for x in dirs]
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
                    "SELECT job_key, slurm_job_id, epoch_id, script_path, state, exit_code, submitted_at, updated_at FROM slurm_jobs WHERE project_id = ? ORDER BY submitted_at DESC",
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
        now = time.time()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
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
                    scope if scope is not None else prev.get("scope", "full"),
                    empirical_design if empirical_design is not None else prev.get("empirical_design", "auto"),
                    work_state if work_state is not None else prev.get("work_state", "IDLE"),
                    baseline_tree_sha256 if baseline_tree_sha256 is not None else prev.get("baseline_tree_sha256", ""),
                    latest_epoch_id if latest_epoch_id is not None else prev.get("latest_epoch_id", ""),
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
        now = time.time()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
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
    ) -> None:
        now = time.time()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute("SELECT submitted_at, slurm_job_id FROM slurm_jobs WHERE job_key = ?", (job_key,)).fetchone()
            sub_at = float(existing["submitted_at"]) if existing else now
            jid = slurm_job_id or (str(existing["slurm_job_id"]) if existing else "")
            conn.execute(
                """
                INSERT INTO slurm_jobs
                (job_key, project_id, slurm_job_id, epoch_id, script_path, state, exit_code, submitted_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_key) DO UPDATE SET
                    slurm_job_id = excluded.slurm_job_id,
                    state = excluded.state,
                    exit_code = excluded.exit_code,
                    updated_at = excluded.updated_at
                """,
                (job_key, project_id, jid, epoch_id, script_path, state, exit_code, sub_at, now),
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
        now = time.time()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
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
            conn.execute(
                """
                INSERT OR IGNORE INTO candidate_epochs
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
            conn.execute(
                """
                UPDATE project_autopilot_meta
                SET incumbent_epoch_id = ?, incumbent_content_sha256 = ?, latest_epoch_id = ?, last_heartbeat_at = ?
                WHERE project_id = ?
                """,
                (seed_epoch_id, seed_content_sha256, seed_epoch_id, now, project_id),
            )
            conn.execute("COMMIT")
            return {
                "incumbent_epoch_id": seed_epoch_id,
                "incumbent_content_sha256": seed_content_sha256,
                "worktree_dir": worktree_dir,
            }
        finally:
            conn.close()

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
    ) -> dict[str, Any]:
        """Atomically promote `trial_epoch_id` via CAS against `expected_parent_epoch_id` + tabu oscillation check, or record rollback."""
        now = time.time()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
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

            if final_promote:
                if cur_inc and cur_inc != expected_parent_epoch_id:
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
                INSERT OR REPLACE INTO candidate_epochs
                (project_id, epoch_id, parent_epoch_id, content_sha256, worktree_dir, backlog_item_id, action_type, author_model, verdict, verdict_reason, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project_id,
                    trial_epoch_id,
                    expected_parent_epoch_id,
                    trial_content_sha256,
                    worktree_dir,
                    backlog_item_id,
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
                conn.execute(
                    """
                    UPDATE project_autopilot_meta
                    SET incumbent_epoch_id = ?, incumbent_content_sha256 = ?, latest_epoch_id = ?,
                        promotions_count = ?, no_improve_streak = 0, last_heartbeat_at = ?, last_summary = ?
                    WHERE project_id = ?
                    """,
                    (trial_epoch_id, trial_content_sha256, trial_epoch_id, promos, now, final_reason[:240], project_id),
                )
            else:
                streak += 1
                conn.execute(
                    """
                    UPDATE project_autopilot_meta
                    SET latest_epoch_id = ?, no_improve_streak = ?, last_heartbeat_at = ?, last_summary = ?
                    WHERE project_id = ?
                    """,
                    (trial_epoch_id, streak, now, final_reason[:240], project_id),
                )
            conn.execute("COMMIT")
        finally:
            conn.close()

        self.append_event(
            project_id,
            "candidate_promoted" if final_promote else "candidate_rolled_back",
            {
                "epoch_id": trial_epoch_id,
                "parent_epoch_id": expected_parent_epoch_id,
                "backlog_item_id": backlog_item_id,
                "verdict": "PROMOTED" if final_promote else final_verdict,
                "reason": final_reason,
            },
        )
        return {
            "promoted": final_promote,
            "verdict": "PROMOTED" if final_promote else final_verdict,
            "reason": final_reason,
            "incumbent_epoch_id": trial_epoch_id if final_promote else cur_inc,
            "promotions_count": promos,
            "no_improve_streak": streak,
        }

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
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT agent_calls_used, gpu_hours_reserved FROM project_autopilot_meta WHERE project_id = ?",
                (project_id,),
            ).fetchone()
            cur_calls = int(row["agent_calls_used"]) if row else 0
            cur_gpu = float(row["gpu_hours_reserved"]) if row else 0.0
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
            conn.execute(
                """
                UPDATE project_autopilot_meta
                SET agent_calls_used = ?, gpu_hours_reserved = ?, last_heartbeat_at = ?
                WHERE project_id = ?
                """,
                (cur_calls + add_agent_calls, cur_gpu + add_gpu_hours, time.time(), project_id),
            )
            conn.execute("COMMIT")
            return {
                "allowed": True,
                "agent_calls_used": cur_calls + add_agent_calls,
                "gpu_hours_reserved": round(cur_gpu + add_gpu_hours, 4),
            }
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
    ) -> dict[str, Any]:
        """Insert or deduplicate an EV-ranked backlog item by structural `(project_id, fingerprint)`."""
        now = time.time()
        bind = hashlib.sha256(f"{project_id}|{fingerprint}".encode("utf-8")).hexdigest()[:12]
        item_id = f"bl-{bind}"
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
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

    def record_backlog_attempt(
        self,
        item_id: str,
        *,
        resolved: bool,
        epoch_id: str = "",
        hold_critique: str = "",
        in_flight_slurm: bool = False,
    ) -> dict[str, Any]:
        """Mark backlog item `RESOLVED`, `IN_FLIGHT_SLURM`, `OPEN_RETRY` (attaching HOLD critique), or `ESCALATED_TO_PI`."""
        now = time.time()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM research_backlog WHERE item_id = ?", (item_id,)).fetchone()
            if row is None:
                conn.execute("ROLLBACK")
                raise KeyError(f"Backlog item {item_id!r} not found.")
            cur = dict(row)
            hist: list[str] = json.loads(cur.get("hold_history_json") or "[]")
            if hold_critique:
                hist.append(hold_critique[:1200])
            if resolved:
                new_status = "RESOLVED"
                attempts = int(cur["attempt_count"]) + 1
            elif in_flight_slurm:
                new_status = "IN_FLIGHT_SLURM"
                attempts = int(cur["attempt_count"])
            else:
                attempts = int(cur["attempt_count"]) + 1
                new_status = "ESCALATED_TO_PI" if attempts >= int(cur["max_attempts"]) else "OPEN_RETRY"

            conn.execute(
                """
                UPDATE research_backlog
                SET attempt_count = ?, hold_history_json = ?, status = ?,
                    resolution_epoch_id = CASE WHEN ? != '' THEN ? ELSE resolution_epoch_id END,
                    updated_at = ?
                WHERE item_id = ?
                """,
                (attempts, json.dumps(hist, ensure_ascii=False), new_status, epoch_id, epoch_id, now, item_id),
            )
            updated = dict(conn.execute("SELECT * FROM research_backlog WHERE item_id = ?", (item_id,)).fetchone())
            conn.execute("COMMIT")
            return updated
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
        now = time.time()
        m_json = json.dumps(manifest, sort_keys=True, ensure_ascii=False)
        m_sha = hashlib.sha256(m_json.encode("utf-8")).hexdigest()
        r_json = json.dumps(result or {}, sort_keys=True, ensure_ascii=False)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute("SELECT manifest_sha256 FROM preregistered_experiments WHERE exp_id = ?", (exp_id,)).fetchone()
            if existing is not None and str(existing["manifest_sha256"]) != m_sha:
                conn.execute("ROLLBACK")
                raise RuntimeError(f"Pre-registration violation: cannot alter frozen manifest for `{exp_id}`!")
            conn.execute(
                """
                INSERT INTO preregistered_experiments
                (exp_id, project_id, backlog_item_id, base_epoch_id, manifest_sha256, manifest_json,
                 execution_mode, slurm_job_key, status, result_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(exp_id) DO UPDATE SET
                    slurm_job_key = CASE WHEN excluded.slurm_job_key != '' THEN excluded.slurm_job_key ELSE preregistered_experiments.slurm_job_key END,
                    status = excluded.status,
                    result_json = excluded.result_json,
                    updated_at = excluded.updated_at
                """,
                (exp_id, project_id, backlog_item_id, base_epoch_id, m_sha, m_json, execution_mode, slurm_job_key, status, r_json, now, now),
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
