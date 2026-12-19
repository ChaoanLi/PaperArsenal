"""Anti-amnesia Work-Beads scheduler + immutable requirement contract (Anthropic harness + Beads + ExecPlans).

Core rules:
1. Requirements live in an append-only/immutable contract (`requirements.jsonl`); workers cannot delete or edit them.
2. Work is decomposed into cold-start-ready atomic `WorkBead` nodes in SQLite (`journal_mode=DELETE`).
3. Workers NEVER close their own Bead; `verify_and_close_bead` runs a deterministic check and hashes output artifacts.
4. `audit_contract_coverage` blocks release if ANY requirement ID lacks at least one verified Bead with evidence,
   or if upstream artifact hashes changed after verification (stale evidence invalidation).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
from typing import Any, Callable


@dataclass
class RequirementClause:
    req_id: str
    category: str
    title: str
    must_deliver: str


@dataclass
class WorkBead:
    bead_id: str
    req_ids: list[str]
    wave: str
    stage: str
    goal: str
    context_files: list[str] = field(default_factory=list)
    deliverable_paths: list[str] = field(default_factory=list)
    acceptance_checks: list[str] = field(default_factory=list)
    verify_cmd: list[str] = field(default_factory=list)
    non_goals: list[str] = field(default_factory=list)
    depends_on: list[str] = field(default_factory=list)
    status: str = "open"  # "open" | "in_progress" | "verified" | "blocked" | "failed"
    evidence_json: str = ""


def load_requirements_jsonl(contract_path: Path) -> list[RequirementClause]:
    clauses: list[RequirementClause] = []
    seen: set[str] = set()
    for raw in contract_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        obj = json.loads(line)
        rid = str(obj["req_id"])
        if rid in seen:
            raise ValueError(f"Duplicate requirement ID in contract: {rid}")
        seen.add(rid)
        clauses.append(
            RequirementClause(
                req_id=rid,
                category=str(obj["category"]),
                title=str(obj["title"]),
                must_deliver=str(obj["must_deliver"]),
            )
        )
    return clauses


def builtin_v02_contract_path() -> Path:
    return Path(__file__).resolve().parents[1] / "contracts" / "v02_requirements.jsonl"


class BeadEngine:
    """SQLite-backed dependency DAG of cold-start Work Beads with independent artifact-hash verification."""

    def __init__(self, db_path: Path, contract_path: Path | None = None) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        if contract_path is not None and contract_path.is_file():
            self.seed_contract(load_requirements_jsonl(contract_path))

    def _connect(self) -> sqlite3.Connection:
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
                CREATE TABLE IF NOT EXISTS contract_requirements (
                    req_id TEXT PRIMARY KEY,
                    category TEXT NOT NULL,
                    title TEXT NOT NULL,
                    must_deliver TEXT NOT NULL,
                    contract_sha256 TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS beads (
                    bead_id TEXT PRIMARY KEY,
                    req_ids_json TEXT NOT NULL,
                    wave TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    goal TEXT NOT NULL,
                    context_files_json TEXT NOT NULL,
                    deliverable_paths_json TEXT NOT NULL,
                    acceptance_checks_json TEXT NOT NULL,
                    verify_cmd_json TEXT NOT NULL,
                    non_goals_json TEXT NOT NULL,
                    depends_on_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'open',
                    evidence_json TEXT NOT NULL DEFAULT '',
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS wave_execplans (
                    wave TEXT PRIMARY KEY,
                    progress_md TEXT NOT NULL DEFAULT '',
                    surprises_md TEXT NOT NULL DEFAULT '',
                    decisions_md TEXT NOT NULL DEFAULT '',
                    updated_at REAL NOT NULL
                );
                """
            )
        finally:
            conn.close()

    def seed_contract(self, clauses: list[RequirementClause]) -> None:
        """Register contract clauses immutably (refuses silent edits or deletions of existing `req_id`s)."""
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            for c in clauses:
                c_sha = hashlib.sha256(f"{c.req_id}|{c.category}|{c.title}|{c.must_deliver}".encode("utf-8")).hexdigest()
                row = conn.execute(
                    "SELECT contract_sha256 FROM contract_requirements WHERE req_id = ?",
                    (c.req_id,),
                ).fetchone()
                if row is not None and row["contract_sha256"] != c_sha:
                    conn.execute("ROLLBACK")
                    raise RuntimeError(
                        f"Immutable contract violation: attempted to rewrite existing requirement {c.req_id}!"
                    )
                if row is None:
                    conn.execute(
                        """
                        INSERT INTO contract_requirements (req_id, category, title, must_deliver, contract_sha256)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (c.req_id, c.category, c.title, c.must_deliver, c_sha),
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

    def add_bead(self, bead: WorkBead) -> None:
        """Register a cold-start-validated atomic Work Bead (forces initial `open` status; cannot self-verify!)."""
        if not bead.goal.strip() or not bead.deliverable_paths:
            raise ValueError(f"Bead {bead.bead_id} fails cold-start validation: goal and deliverable_paths required.")
        if len(bead.context_files) > 8:
            raise ValueError(f"Bead {bead.bead_id} exceeds 8-file context budget ({len(bead.context_files)}); split it!")
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute("SELECT status FROM beads WHERE bead_id = ?", (bead.bead_id,)).fetchone()
            if existing is not None and existing["status"] == "verified":
                conn.execute("ROLLBACK")
                raise RuntimeError(f"Refusing to overwrite already-verified Bead `{bead.bead_id}`.")
            conn.execute(
                """
                INSERT OR REPLACE INTO beads
                (bead_id, req_ids_json, wave, stage, goal, context_files_json, deliverable_paths_json,
                 acceptance_checks_json, verify_cmd_json, non_goals_json, depends_on_json, status, evidence_json, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', '', ?)
                """,
                (
                    bead.bead_id,
                    json.dumps(bead.req_ids),
                    bead.wave,
                    bead.stage,
                    bead.goal,
                    json.dumps(bead.context_files),
                    json.dumps(bead.deliverable_paths),
                    json.dumps(bead.acceptance_checks),
                    json.dumps(bead.verify_cmd),
                    json.dumps(bead.non_goals),
                    json.dumps(bead.depends_on),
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

    def _row_to_bead(self, r: sqlite3.Row) -> WorkBead:
        return WorkBead(
            bead_id=str(r["bead_id"]),
            req_ids=json.loads(r["req_ids_json"]),
            wave=str(r["wave"]),
            stage=str(r["stage"]),
            goal=str(r["goal"]),
            context_files=json.loads(r["context_files_json"]),
            deliverable_paths=json.loads(r["deliverable_paths_json"]),
            acceptance_checks=json.loads(r["acceptance_checks_json"]),
            verify_cmd=json.loads(r["verify_cmd_json"]),
            non_goals=json.loads(r["non_goals_json"]),
            depends_on=json.loads(r["depends_on_json"]),
            status=str(r["status"]),
            evidence_json=str(r["evidence_json"]),
        )

    def list_beads(self) -> list[WorkBead]:
        conn = self._connect()
        try:
            rows = conn.execute("SELECT * FROM beads ORDER BY wave ASC, bead_id ASC").fetchall()
        finally:
            conn.close()
        return [self._row_to_bead(r) for r in rows]

    def ready_beads(self) -> list[WorkBead]:
        """Return unblocked `open` Beads whose `depends_on` predecessors are all `verified` (Beads `bd ready`)."""
        all_beads = self.list_beads()
        by_id = {b.bead_id: b for b in all_beads}
        ready: list[WorkBead] = []
        for b in all_beads:
            if b.status != "open":
                continue
            if all(dep in by_id and by_id[dep].status == "verified" for dep in b.depends_on):
                ready.append(b)
        return ready

    def render_cold_start_brief(self, bead_id: str) -> str:
        """Render a self-contained ~1k-token prompt so a fresh-context worker needs ZERO prior chat history."""
        beads = {b.bead_id: b for b in self.list_beads()}
        if bead_id not in beads:
            raise KeyError(f"Unknown bead_id: {bead_id}")
        b = beads[bead_id]
        conn = self._connect()
        try:
            w_row = conn.execute("SELECT * FROM wave_execplans WHERE wave = ?", (b.wave,)).fetchone()
            reqs = [
                dict(conn.execute("SELECT * FROM contract_requirements WHERE req_id = ?", (rid,)).fetchone() or {})
                for rid in b.req_ids
            ]
        finally:
            conn.close()

        lines = [
            f"# Fresh-Context Work Bead `{b.bead_id}` (Wave `{b.wave}` · Stage `{b.stage}`)",
            f"**Objective:** {b.goal}",
            "",
            "## Bound Contract Clauses (Immutable — Do Not Drop or Redefine)",
        ]
        for rq in reqs:
            if rq:
                lines.append(f"- **{rq['req_id']} ({rq['title']})**: {rq['must_deliver']}")
        lines.extend(
            [
                "",
                "## Read Only These Context Inputs",
                *[f"- `{c}`" for c in (b.context_files or ["(self-contained)"])],
                "",
                "## Required Deliverables",
                *[f"- `{d}`" for d in b.deliverable_paths],
                "",
                "## Observable Acceptance Checks",
                *[f"- {a}" for a in b.acceptance_checks],
                "",
                "## Explicit Non-Goals (Out of Scope for This Session)",
                *[f"- {ng}" for ng in (b.non_goals or ["Do not modify unrelated modules or mark your own bead verified."])],
            ]
        )
        if w_row:
            lines.extend(
                [
                    "",
                    f"## Wave `{b.wave}` Living ExecPlan Context",
                    f"- **Decisions**: {w_row['decisions_md'] or 'None recorded'}",
                    f"- **Surprises**: {w_row['surprises_md'] or 'None recorded'}",
                ]
            )
        return "\n".join(lines) + "\n"

    def update_wave_execplan(self, wave: str, progress: str = "", surprises: str = "", decisions: str = "") -> None:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                INSERT OR REPLACE INTO wave_execplans (wave, progress_md, surprises_md, decisions_md, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (wave, progress, surprises, decisions, time.time()),
            )
            conn.execute("COMMIT")
        finally:
            conn.close()

    def verify_and_close_bead(
        self,
        bead_id: str,
        root_dir: Path,
        custom_verifier: Callable[[WorkBead, Path], tuple[bool, str]] | None = None,
    ) -> dict[str, Any]:
        """Independent verifier: enforces root containment, runs `verify_cmd`/verifier FIRST, then hashes deliverables."""
        beads = {b.bead_id: b for b in self.list_beads()}
        if bead_id not in beads:
            raise KeyError(f"Unknown bead_id: {bead_id}")
        b = beads[bead_id]
        root_resolved = root_dir.resolve()

        if not b.verify_cmd and custom_verifier is None:
            self._set_status(bead_id, "failed", {"error": "Bead lacks both `verify_cmd` and `custom_verifier`."})
            return {"bead_id": bead_id, "verified": False, "error": "Mechanical verification command or callable required."}

        cmd_stdout = ""
        if b.verify_cmd:
            cmd = [sys.executable if tok == "python" else tok for tok in b.verify_cmd]
            try:
                proc = subprocess.run(
                    cmd,
                    cwd=str(root_resolved),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=180,
                    check=False,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                self._set_status(bead_id, "failed", {"error": str(exc)})
                return {"bead_id": bead_id, "verified": False, "error": str(exc)}
            cmd_stdout = (proc.stdout or "")[-1200:]
            if proc.returncode != 0:
                err_msg = ((proc.stderr or "") + "\n" + cmd_stdout).strip()[-1000:]
                self._set_status(bead_id, "failed", {"error": f"verify_cmd failed ({proc.returncode})", "log": err_msg})
                return {"bead_id": bead_id, "verified": False, "error": err_msg}

        if custom_verifier is not None:
            ok, msg = custom_verifier(b, root_resolved)
            if not ok:
                self._set_status(bead_id, "failed", {"error": msg})
                return {"bead_id": bead_id, "verified": False, "error": msg}

        artifact_hashes: dict[str, str] = {}
        missing: list[str] = []
        for rel in b.deliverable_paths:
            if Path(rel).is_absolute():
                self._set_status(bead_id, "failed", {"error": f"Absolute deliverable path forbidden: {rel}"})
                return {"bead_id": bead_id, "verified": False, "error": f"Absolute deliverable path forbidden: {rel}"}
            p = (root_resolved / rel).resolve()
            if p != root_resolved and root_resolved not in p.parents:
                self._set_status(bead_id, "failed", {"error": f"Deliverable escapes root_dir: {rel}"})
                return {"bead_id": bead_id, "verified": False, "error": f"Deliverable escapes root_dir: {rel}"}
            if not p.is_file() or p.stat().st_size == 0:
                missing.append(rel)
            else:
                artifact_hashes[rel] = hashlib.sha256(p.read_bytes()).hexdigest()

        if missing or not artifact_hashes:
            self._set_status(bead_id, "failed", {"error": f"Missing or empty deliverables: {missing}"})
            return {"bead_id": bead_id, "verified": False, "error": f"Missing deliverables: {missing}"}

        evidence = {
            "verified_at": time.time(),
            "artifact_sha256": artifact_hashes,
            "verify_log_tail": cmd_stdout,
        }
        self._set_status(bead_id, "verified", evidence)
        return {"bead_id": bead_id, "verified": True, "evidence": evidence}

    def _set_status(self, bead_id: str, status: str, evidence: dict[str, Any]) -> None:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "UPDATE beads SET status = ?, evidence_json = ?, updated_at = ? WHERE bead_id = ?",
                (status, json.dumps(evidence, ensure_ascii=False), time.time(), bead_id),
            )
            conn.execute("COMMIT")
        finally:
            conn.close()

    def audit_contract_coverage(self, root_dir: Path) -> dict[str, Any]:
        """Distinguish true 100% completion from skipped requirements, deadlocks, or stale modified artifacts!"""
        root_resolved = root_dir.resolve()
        conn = self._connect()
        try:
            reqs = [dict(r) for r in conn.execute("SELECT * FROM contract_requirements ORDER BY req_id ASC").fetchall()]
        finally:
            conn.close()

        beads = self.list_beads()
        covered_by: dict[str, list[str]] = {r["req_id"]: [] for r in reqs}
        stale_beads: list[str] = []

        for b in beads:
            if b.status != "verified" or not b.evidence_json:
                continue
            ev = json.loads(b.evidence_json)
            art_hashes: dict[str, str] = ev.get("artifact_sha256", {})
            if not art_hashes:
                stale_beads.append(b.bead_id)
                continue
            is_stale = False
            for rel, recorded_sha in art_hashes.items():
                p = (root_resolved / rel).resolve()
                if (p != root_resolved and root_resolved not in p.parents) or not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != recorded_sha:
                    is_stale = True
                    break
            if is_stale:
                stale_beads.append(b.bead_id)
                continue
            for rid in b.req_ids:
                if rid in covered_by:
                    covered_by[rid].append(b.bead_id)

        uncovered = [rid for rid, bids in covered_by.items() if not bids]
        open_beads = [b.bead_id for b in beads if b.status in ("open", "in_progress")]
        ready_now = [b.bead_id for b in self.ready_beads()]
        deadlocked = bool(open_beads and not ready_now)

        return {
            "all_requirements_verified": len(reqs) > 0 and not uncovered and not stale_beads and not deadlocked,
            "total_requirements": len(reqs),
            "verified_requirements": len(reqs) - len(uncovered),
            "uncovered_requirements": uncovered,
            "stale_beads": stale_beads,
            "deadlocked": deadlocked,
            "coverage_map": covered_by,
        }
