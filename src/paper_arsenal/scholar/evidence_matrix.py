"""Persistent Literature Evidence Matrix, 6-File Protocol, Primary-Source Trace Queue & Cold Paragraph Auditor.

Combines:
1. Cardiff 6-File Reproducible Synthesis Workflow (`protocol.md`, `search_log.csv`,
   `evidence_matrix.jsonl` + Excel UTF-8-BOM `.csv`, `contradictions.md`, `[EVIDENCE NEEDED]`
   drafting lock, and `audit_log.md` -> submission AI-usage disclosure compiler).
2. Codex PhD-Long Reusable Literature Database (`litdb.sqlite`) + Epistemological Guard
   preventing LLMs from confusing `SINGLE_PAPER_UNSTUDIED_SCOPE` with `VERIFIED_FIELD_RESEARCH_GAP`.
3. `google-gemini/demolab` (`deep-research`) bounded parallel search-track query budgets.
4. Independent Zero-Chat-Context Cold-Session Paragraph Auditor (checking citation-claim support,
   secondary-citation trace completion, causal inflation on observational designs, and omitted
   counterexamples from `contradictions.md`).
"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time
from typing import Any

from paper_arsenal.gates import GateResult
from paper_arsenal.scholar.citations import verify_claim_against_source

VALID_EVIDENCE_CLAIM_TYPES = (
    "AUTHOR_ORIGINAL_FINDING",
    "CITED_PRIOR_CLAIM",
    "AGENT_INFERENCE",
)
CAUSAL_IDENTIFICATION_DESIGNS = {"rct", "randomized", "did", "difference-in-differences", "iv", "instrumental", "rdd", "regression_discontinuity", "structural_causal", "theorem_proof"}
_CAUSAL_INFLATION_RE = re.compile(
    r"\b(?:causally\s+(?:drives?|improves?|reduces?|determines?)|causes?\b|drives?\s+the\s+effect|induces?\s+a\s+causal|causal\s+effect\s+of)\b",
    re.I,
)
_CAUSAL_NEGATION_RE = re.compile(
    r"\b(?:not|no|cannot|can\s+not|never|neither|without|unable\s+to|fail(?:s|ed)?\s+to|do(?:es|id)?\s+not|rather\s+than\s+causal|non[- ]?causal)\b",
    re.I,
)
_FIELD_GAP_OVERCLAIM_RE = re.compile(
    r"\b(?:no\s+prior\s+(?:work|studies|literature|papers?)|to\s+(?:the\s+best\s+of\s+)?our\s+knowledge,?\s+(?:this\s+is\s+|we\s+are\s+)?the\s+first|"
    r"we\s+are\s+the\s+first\s+to\b|has\s+not\s+been\s+(?:studied|explored|investigated)|"
    r"remains\s+completely\s+unexplored|has\s+never\s+been\s+(?:studied|explored))\b",
    re.I,
)
_PRIMARY_TRACE_EXTRACT_RE = re.compile(
    r"\b(?:as\s+shown\s+(?:by|in)|proved\s+(?:by|in)|established\s+(?:by|in)|adapted\s+from)\s+([A-Z][A-Za-z\-]+(?:\s+et\s+al\.?)?(?:\s*\(\d{4}\)|\s+\d{4})?)",
    re.I,
)


class EvidenceMatrixManager:
    """Manage project-level 6-file evidence protocol + cross-project PhD-long `litdb.sqlite`."""

    def __init__(self, project_dir: Path, global_litdb_path: Path | None = None) -> None:
        raw_p = project_dir.resolve()
        git_cfg = raw_p / ".git" / "config"
        is_actual_overleaf_git = (
            git_cfg.is_file()
            and "overleaf.com" in git_cfg.read_text(encoding="utf-8", errors="ignore").lower()
        )
        if raw_p.name.lower() == "paper":
            self.project_dir = raw_p.parent.resolve()
            self.paper_dir = raw_p
            self.evidence_dir = (self.project_dir / ".foundry" / "evidence").resolve()
        elif is_actual_overleaf_git and not (raw_p / "paper").is_dir():
            import hashlib as _hashlib

            p_hash = _hashlib.sha256(str(raw_p).encode("utf-8")).hexdigest()[:8]
            self.project_dir = raw_p
            self.paper_dir = raw_p
            self.evidence_dir = (Path.home() / ".foundry" / "overleaf_evidence" / f"{raw_p.name}_{p_hash}").resolve()
        elif not (raw_p / "paper").is_dir():
            self.project_dir = raw_p
            self.paper_dir = raw_p
            self.evidence_dir = (self.project_dir / ".foundry" / "evidence").resolve()
        else:
            self.project_dir = raw_p
            self.paper_dir = (self.project_dir / "paper").resolve()
            self.evidence_dir = (self.project_dir / ".foundry" / "evidence").resolve()
        if (self.paper_dir.name.lower() == "paper" or is_actual_overleaf_git) and self.paper_dir.exists() and (
            self.evidence_dir == self.paper_dir or self.evidence_dir.is_relative_to(self.paper_dir)
        ):
            raise ValueError("Evidence directory must reside outside Overleaf `paper/`!")
        self.evidence_dir.mkdir(parents=True, exist_ok=True)

        self.protocol_md = self.evidence_dir / "protocol.md"
        self.search_log_csv = self.evidence_dir / "search_log.csv"
        self.matrix_jsonl = self.evidence_dir / "evidence_matrix.jsonl"
        self.matrix_csv = self.evidence_dir / "evidence_matrix.csv"
        self.contradictions_md = self.evidence_dir / "contradictions.md"
        self.contradictions_json = self.evidence_dir / "contradictions.json"
        self.audit_log_md = self.evidence_dir / "audit_log.md"
        self.audit_log_jsonl = self.evidence_dir / "audit_log.jsonl"
        self.trace_queue_jsonl = self.evidence_dir / "trace_queue.jsonl"

        self.global_litdb = (global_litdb_path or (self.evidence_dir.parent / "litdb.sqlite")).resolve()
        self.global_litdb.parent.mkdir(parents=True, exist_ok=True)
        self._init_sqlite()

    def _init_sqlite(self) -> None:
        conn = sqlite3.connect(str(self.global_litdb), timeout=10.0)
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS works_evidence (
                    row_id TEXT PRIMARY KEY,
                    cite_key TEXT NOT NULL,
                    doi TEXT,
                    title TEXT,
                    year INTEGER,
                    research_question TEXT,
                    methodology_family TEXT,
                    key_assumptions TEXT,
                    sample_or_regime TEXT,
                    main_findings TEXT,
                    author_stated_limitations TEXT,
                    claim_type TEXT NOT NULL,
                    verbatim_quote TEXT,
                    locator TEXT,
                    study_design TEXT,
                    verified INTEGER NOT NULL,
                    updated_at REAL NOT NULL
                )
                """
            )
            conn.commit()
        finally:
            conn.close()

    def init_protocol(
        self,
        research_question: str,
        inclusion_criteria: list[str],
        exclusion_criteria: list[str],
        study_design: str = "theorem_proof",
    ) -> dict[str, str]:
        """Create the 6-file Cardiff evidence protocol locking scope before search/drafting begins."""
        inc_lines = "\n".join(f"- {x}" for x in inclusion_criteria) or "- Peer-reviewed or verified arXiv full text available."
        exc_lines = "\n".join(f"- {x}" for x in exclusion_criteria) or "- Abstract-only unverifiable claims."
        proto_txt = "\n".join(
            [
                "# Research & Synthesis Protocol (Scope-Locked)",
                "",
                f"- **Research Question**: {research_question.strip()}",
                f"- **Study / Identification Design**: `{study_design.strip().lower()}`",
                "- **Drafting Rule**: Draft ONLY from verified `AUTHOR_ORIGINAL_FINDING` rows in `evidence_matrix.jsonl`. "
                "Emit `[EVIDENCE NEEDED]` where direct full-text evidence is absent. Never cite `AGENT_INFERENCE` as a source claim.",
                "",
                "## Inclusion Criteria",
                inc_lines,
                "",
                "## Exclusion Criteria",
                exc_lines,
                "",
            ]
        )
        self.protocol_md.write_text(proto_txt, encoding="utf-8")

        if not self.search_log_csv.is_file():
            with self.search_log_csv.open("w", encoding="utf-8-sig", newline="") as fh:
                writer = csv.writer(fh)
                writer.writerow(["track_id", "database", "query", "date_utc", "hit_count", "included_count", "screening_rationale"])

        if not self.matrix_csv.is_file():
            self._export_csv_snapshot([])

        if not self.contradictions_md.is_file():
            self.contradictions_md.write_text(
                "# Cross-Literature Contradictions & Unresolved Debates\n\n"
                "Record conflicting empirical or theoretical conclusions here so synthesis never flattens scientific disputes into fake consensus.\n",
                encoding="utf-8",
            )
        if not self.contradictions_json.is_file():
            self.contradictions_json.write_text("[]\n", encoding="utf-8")

        if not self.audit_log_md.is_file():
            self.audit_log_md.write_text(
                "# AI Assistance, Verification & Human Oversight Audit Log\n\n"
                "| Timestamp (UTC) | Stage | Model / Tool | Action Summary | Human Verification |\n"
                "| :--- | :--- | :--- | :--- | :--- |\n",
                encoding="utf-8",
            )
        return {
            "protocol_md": str(self.protocol_md),
            "search_log_csv": str(self.search_log_csv),
            "evidence_matrix_csv": str(self.matrix_csv),
            "contradictions_md": str(self.contradictions_md),
            "audit_log_md": str(self.audit_log_md),
        }

    def log_search_track(
        self,
        track_id: str,
        database: str,
        query: str,
        hit_count: int,
        included_count: int,
        screening_rationale: str,
        max_queries_per_track: int = 12,
    ) -> dict[str, Any]:
        """Log a literature search query while enforcing `demolab/deep-research` per-track search caps."""
        existing_rows = self.read_search_log()
        track_queries = sum(1 for r in existing_rows if r.get("track_id") == track_id)
        if track_queries >= max_queries_per_track:
            raise ValueError(
                f"Search track `{track_id}` reached budget cap ({max_queries_per_track} queries); synthesize findings instead of unbounded looping."
            )
        ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        if not self.search_log_csv.is_file():
            self.init_protocol("Default research scope", [], [])
        with self.search_log_csv.open("a", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow([track_id, database.strip().lower(), query.strip(), ts, int(hit_count), int(included_count), screening_rationale.strip()])
        return {"track_id": track_id, "track_query_index": track_queries + 1, "database": database.strip().lower(), "date_utc": ts}

    def read_search_log(self) -> list[dict[str, str]]:
        if not self.search_log_csv.is_file():
            return []
        with self.search_log_csv.open("r", encoding="utf-8-sig", newline="") as fh:
            return list(csv.DictReader(fh))

    def _read_matrix_rows(self) -> list[dict[str, Any]]:
        if not self.matrix_jsonl.is_file():
            return []
        return [json.loads(ln) for ln in self.matrix_jsonl.read_text(encoding="utf-8").splitlines() if ln.strip()]

    def _export_csv_snapshot(self, rows: list[dict[str, Any]]) -> None:
        cols = [
            "row_id", "cite_key", "doi", "title", "year", "claim_type", "methodology_family",
            "research_question", "key_assumptions", "sample_or_regime", "main_findings",
            "author_stated_limitations", "locator", "verbatim_quote", "study_design", "verified",
        ]
        with self.matrix_csv.open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=cols)
            writer.writeheader()
            for r in rows:
                writer.writerow({c: r.get(c, "") for c in cols})

    def _read_trace_queue(self) -> list[dict[str, Any]]:
        if not self.trace_queue_jsonl.is_file():
            return []
        return [json.loads(ln) for ln in self.trace_queue_jsonl.read_text(encoding="utf-8").splitlines() if ln.strip()]

    def _write_trace_queue(self, items: list[dict[str, Any]]) -> None:
        lines = [json.dumps(it, ensure_ascii=False) for it in items]
        self.trace_queue_jsonl.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")

    def add_evidence_row(
        self,
        *,
        cite_key: str,
        claim_type: str,
        main_findings: str,
        methodology_family: str,
        key_assumptions: str = "",
        research_question: str = "",
        sample_or_regime: str = "",
        author_stated_limitations: str = "",
        doi: str = "",
        title: str = "",
        year: int = 2025,
        verbatim_quote: str = "",
        locator: str = "",
        source_full_text: str = "",
        study_design: str = "theorem_proof",
    ) -> dict[str, Any]:
        """Record a structured literature claim, persist to PhD-long `litdb.sqlite`, and enqueue primary traces for secondary claims."""
        ctype = claim_type.strip().upper()
        if ctype not in VALID_EVIDENCE_CLAIM_TYPES:
            raise ValueError(f"Invalid `claim_type` {claim_type!r}; expected one of {VALID_EVIDENCE_CLAIM_TYPES}")

        verified = False
        is_secondary = ctype == "CITED_PRIOR_CLAIM"
        if ctype == "AUTHOR_ORIGINAL_FINDING":
            if source_full_text and verbatim_quote:
                card = verify_claim_against_source(cite_key, source_full_text, verbatim_quote, locator or "p. 1")
                verified = card.verified and not card.is_secondary_citation
                if card.is_secondary_citation:
                    # Demote silently mislabeled secondary quote to CITED_PRIOR_CLAIM + primary trace ticket!
                    ctype = "CITED_PRIOR_CLAIM"
                    is_secondary = True
                    verified = False
        elif ctype == "AGENT_INFERENCE":
            verified = True  # Valid as agent synthesis ONLY when NOT attached directly to `\cite{cite_key}`!

        row_id = hashlib.sha256(f"{cite_key}:{ctype}:{main_findings}:{locator}".encode("utf-8")).hexdigest()[:14]
        rec = {
            "row_id": row_id,
            "cite_key": cite_key.strip(),
            "doi": doi.strip(),
            "title": title.strip(),
            "year": int(year),
            "claim_type": ctype,
            "methodology_family": methodology_family.strip(),
            "research_question": research_question.strip(),
            "key_assumptions": key_assumptions.strip(),
            "sample_or_regime": sample_or_regime.strip(),
            "main_findings": main_findings.strip(),
            "author_stated_limitations": author_stated_limitations.strip(),
            "locator": locator.strip(),
            "verbatim_quote": verbatim_quote.strip(),
            "study_design": study_design.strip().lower(),
            "verified": verified,
        }

        rows = [r for r in self._read_matrix_rows() if r["row_id"] != row_id]
        rows.append(rec)
        self.matrix_jsonl.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
        self._export_csv_snapshot(rows)

        conn = sqlite3.connect(str(self.global_litdb), timeout=10.0)
        try:
            conn.execute(
                """
                INSERT OR REPLACE INTO works_evidence VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row_id, rec["cite_key"], rec["doi"], rec["title"], rec["year"],
                    rec["research_question"], rec["methodology_family"], rec["key_assumptions"],
                    rec["sample_or_regime"], rec["main_findings"], rec["author_stated_limitations"],
                    rec["claim_type"], rec["verbatim_quote"], rec["locator"], rec["study_design"],
                    1 if verified else 0, time.time(),
                ),
            )
            conn.commit()
        finally:
            conn.close()

        # Automatically enqueue blocking Primary-Source Trace Ticket if secondary citation!
        trace_ticket = None
        if is_secondary:
            m_prim = _PRIMARY_TRACE_EXTRACT_RE.search(verbatim_quote or main_findings)
            primary_hint = m_prim.group(1) if m_prim else "original_primary_author_needed"
            tq = self._read_trace_queue()
            ticket_id = f"TR-{row_id[:8]}"
            if not any(t["ticket_id"] == ticket_id for t in tq):
                trace_ticket = {
                    "ticket_id": ticket_id,
                    "secondary_cite_key": cite_key.strip(),
                    "primary_target_hint": primary_hint,
                    "quote": verbatim_quote.strip() or main_findings.strip(),
                    "status": "PRIMARY_SOURCE_REQUIRED",
                }
                tq.append(trace_ticket)
                self._write_trace_queue(tq)

        return {"row": rec, "primary_trace_ticket": trace_ticket}

    def resolve_primary_trace(
        self,
        ticket_id: str,
        primary_cite_key: str,
        primary_full_text: str,
        primary_quote: str,
        primary_locator: str,
    ) -> dict[str, Any]:
        """Resolve a secondary-citation trace ticket ONLY after verifying the primary paper's full text."""
        card = verify_claim_against_source(primary_cite_key, primary_full_text, primary_quote, primary_locator)
        if not card.verified or card.is_secondary_citation:
            return {"resolved": False, "reason": card.message}
        tq = self._read_trace_queue()
        updated = False
        for t in tq:
            if t["ticket_id"] == ticket_id:
                hint = str(t.get("primary_target_hint") or "").strip()
                if hint and hint != "original_primary_author_needed":
                    hint_surname = re.split(r"[\s(]", hint)[0].strip().lower()
                    if len(hint_surname) >= 3 and hint_surname not in primary_cite_key.lower() and hint_surname not in primary_full_text.lower():
                        return {
                            "resolved": False,
                            "reason": f"Primary target mismatch: trace ticket expects `{hint}`, which does not match `{primary_cite_key}`.",
                        }
                t["status"] = "RESOLVED_PRIMARY_VERIFIED"
                t["resolved_primary_cite_key"] = primary_cite_key
                t["resolved_locator"] = primary_locator
                updated = True
        self._write_trace_queue(tq)
        return {"resolved": updated, "primary_card": card.to_dict()}

    def query_global_literature(self, keyword: str = "") -> list[dict[str, Any]]:
        """Query the persistent PhD-long `litdb.sqlite` across projects so literature work compounds over years."""
        conn = sqlite3.connect(str(self.global_litdb), timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            if keyword.strip():
                pat = f"%{keyword.strip()}%"
                cur = conn.execute(
                    """
                    SELECT * FROM works_evidence
                    WHERE title LIKE ? OR methodology_family LIKE ? OR main_findings LIKE ? OR key_assumptions LIKE ?
                    ORDER BY year DESC
                    """,
                    (pat, pat, pat, pat),
                )
            else:
                cur = conn.execute("SELECT * FROM works_evidence ORDER BY year DESC")
            return [dict(r) for r in cur.fetchall()]
        finally:
            conn.close()

    def register_contradiction(
        self,
        contradiction_id: str,
        topic: str,
        side_a_keys: list[str],
        side_b_keys: list[str],
        mechanism_of_disagreement: str,
    ) -> dict[str, Any]:
        items: list[dict[str, Any]] = json.loads(self.contradictions_json.read_text(encoding="utf-8")) if self.contradictions_json.is_file() else []
        items = [x for x in items if x["contradiction_id"] != contradiction_id]
        entry = {
            "contradiction_id": contradiction_id,
            "topic": topic,
            "side_a_keys": side_a_keys,
            "side_b_keys": side_b_keys,
            "mechanism_of_disagreement": mechanism_of_disagreement,
            "status": "OPEN",
            "addressed_in_section": "",
        }
        items.append(entry)
        self.contradictions_json.write_text(json.dumps(items, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self._sync_contradictions_md(items)
        return entry

    def resolve_contradiction(self, contradiction_id: str, addressed_in_section: str) -> bool:
        if not self.contradictions_json.is_file():
            return False
        items: list[dict[str, Any]] = json.loads(self.contradictions_json.read_text(encoding="utf-8"))
        hit = False
        for it in items:
            if it["contradiction_id"] == contradiction_id:
                it["status"] = "RESOLVED_IN_PROSE"
                it["addressed_in_section"] = addressed_in_section
                hit = True
        self.contradictions_json.write_text(json.dumps(items, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self._sync_contradictions_md(items)
        return hit

    def _sync_contradictions_md(self, items: list[dict[str, Any]]) -> None:
        lines = ["# Cross-Literature Contradictions & Unresolved Debates", ""]
        for it in items:
            a_str = ", ".join(it["side_a_keys"])
            b_str = ", ".join(it["side_b_keys"])
            lines.append(f"- **[{it['contradiction_id']}] ({it['status']})** {it['topic']}: `{a_str}` vs `{b_str}` — {it['mechanism_of_disagreement']}")
        self.contradictions_md.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def evaluate_field_gap_claim(self, gap_statement: str, methodology_family: str = "") -> dict[str, Any]:
        """Enforce the Codex Scope-vs-Field-Gap Epistemological Rule (`SINGLE_PAPER_UNSTUDIED_SCOPE` vs `VERIFIED_FIELD_RESEARCH_GAP`)."""
        searches = self.read_search_log()
        distinct_queries = {
            (s.get("database", "").strip().lower(), " ".join((s.get("query") or "").lower().split()))
            for s in searches
            if s.get("database") and (s.get("query") or "").strip()
        }
        distinct_dbs = sorted({db for db, _ in distinct_queries})
        rows = self._read_matrix_rows()
        fam_rows = [
            r for r in rows
            if (not methodology_family or r.get("methodology_family", "").lower() == methodology_family.lower())
            and r.get("claim_type") == "AUTHOR_ORIGINAL_FINDING"
            and r.get("verified")
        ]
        distinct_work_ids = {
            (r.get("doi") or "").strip().lower() or r.get("cite_key", "").strip().lower()
            for r in fam_rows
            if (r.get("doi") or r.get("cite_key"))
        }
        distinct_families = {
            (r.get("methodology_family") or r.get("assumption_school") or "").strip().lower()
            for r in fam_rows
            if (r.get("methodology_family") or r.get("assumption_school") or "").strip()
        }
        gap_tokens = {tok for tok in re.findall(r"[a-zA-Z0-9_]{4,}", gap_statement.lower()) if tok not in {"study", "studied", "paper", "work", "prior", "field", "method", "methods"}}
        relevant_queries = [
            q for _, q in distinct_queries
            if not gap_tokens or any(tok in q for tok in gap_tokens)
        ]
        family_diversity_ok = bool(methodology_family) or len(distinct_families) >= 2
        if len(distinct_queries) >= 3 and len(distinct_dbs) >= 2 and len(distinct_work_ids) >= 2 and family_diversity_ok and len(relevant_queries) >= 1:
            state = "VERIFIED_FIELD_RESEARCH_GAP"
            ok = True
            advice = "Backed by >=3 distinct logged queries across >=2 databases and >=2 distinct verified papers across methodology families; state gap qualified by searched scope."
        elif len(distinct_work_ids) == 1:
            state = "SINGLE_PAPER_UNSTUDIED_SCOPE"
            ok = False
            advice = (
                "Only 1 distinct verified paper recorded! Do NOT write 'the field has not studied X' — "
                "state accurately that `Paper A` scoped its analysis to regime Z."
            )
        else:
            state = "SEARCH_PENDING"
            ok = False
            advice = "Log >=3 distinct systematic searches across >=2 indexes (e.g. OpenAlex + arXiv/Crossref) and verify >=2 distinct family papers before claiming a field-wide gap."

        return {
            "gap_statement": gap_statement,
            "gap_state": state,
            "verified_field_gap": ok,
            "logged_search_count": len(distinct_queries),
            "distinct_databases": distinct_dbs,
            "verified_family_papers": len(distinct_work_ids),
            "editorial_rule": advice,
        }

    def build_assumption_school_taxonomy(self) -> dict[str, list[dict[str, str]]]:
        """Group verified evidence rows into Assumption Schools so Related Work synthesizes streams instead of paragraph-per-paper laundry lists."""
        schools: dict[str, list[dict[str, str]]] = {}
        for r in self._read_matrix_rows():
            fam = r.get("methodology_family") or "Uncategorized Stream"
            schools.setdefault(fam, []).append(
                {
                    "cite_key": r["cite_key"],
                    "key_assumptions": r.get("key_assumptions", ""),
                    "author_stated_limitations": r.get("author_stated_limitations", ""),
                }
            )
        return schools

    def log_ai_audit_entry(self, stage: str, model_or_tool: str, action_summary: str, human_verified_by: str = "PI") -> dict[str, str]:
        ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        rec = {
            "timestamp_utc": ts,
            "stage": stage,
            "model_or_tool": model_or_tool,
            "action_summary": action_summary,
            "human_verified_by": human_verified_by,
        }
        if not self.audit_log_md.is_file():
            self.init_protocol("Default research scope", [], [])
        with self.audit_log_jsonl.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        with self.audit_log_md.open("a", encoding="utf-8") as fh:
            fh.write(f"| {ts} | {stage} | {model_or_tool} | {action_summary} | {human_verified_by} |\n")
        return rec

    def compile_ai_disclosure_statement(self, venue: str = "ICML") -> str:
        """Compile a truthful, submission-ready AI-assistance disclosure statement ONLY when `audit_log.jsonl` contains verified records."""
        entries: list[dict[str, str]] = []
        if self.audit_log_jsonl.is_file():
            entries = [json.loads(ln) for ln in self.audit_log_jsonl.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if not entries:
            return ""
        open_traces = [t for t in self._read_trace_queue() if t.get("status") == "PRIMARY_SOURCE_REQUIRED"]
        if open_traces:
            return ""
        models = sorted({e["model_or_tool"] for e in entries if e.get("model_or_tool")}) or ["LLM coding/editorial assistants"]
        stages = sorted({e["stage"] for e in entries if e.get("stage")}) or ["code auditing and prose editing"]
        models_str = ", ".join(models)
        stages_str = ", ".join(stages)
        v_rows = sum(1 for r in self._read_matrix_rows() if r.get("verified"))
        return (
            f"AI Assistance Disclosure ({venue.upper()}): Automated tools ({models_str}) were used under author supervision "
            f"for {stages_str} ({len(entries)} logged audit event(s); {v_rows} verified full-text evidence record(s)). "
            "The authors verified cited claims and numerical outputs and take full responsibility for all scientific content."
        )

    def run_cold_session_paragraph_audit(self, manuscript_tex: str, require_matrix_coverage: bool = True) -> GateResult:
        """Zero-chat-history paragraph auditor checking evidence entailment, trace completion, causal inflation, and contradictions."""
        clean = re.sub(r"(?<!\\)%.*", "", manuscript_tex)
        rows = self._read_matrix_rows()
        by_key: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            by_key.setdefault(r["cite_key"], []).append(r)

        proto_raw = self.protocol_md.read_text(encoding="utf-8") if self.protocol_md.is_file() else ""
        m_design = re.search(r"Study\s*/\s*Identification\s+Design\*\*:\s*`([^`]+)`", proto_raw, re.I)
        proto_design = m_design.group(1).strip().lower() if m_design else ""
        is_observational_protocol = proto_design in {"observational", "correlational"}

        violations: list[str] = []

        # 1. Blocking `[EVIDENCE NEEDED]` or `[EVIDENCE NEEDED: ...]` markers remaining in manuscript
        ev_needed = len(re.findall(r"\[\s*EVIDENCE\s+NEEDED(?:\s*:[^\]]*)?\]", clean, re.I))
        if ev_needed > 0:
            violations.append(f"{ev_needed} unresolved `[EVIDENCE NEEDED]` placeholder(s) remain in manuscript.")

        # 2. Unresolved Primary-Source Trace Queue tickets
        open_traces = [t for t in self._read_trace_queue() if t.get("status") == "PRIMARY_SOURCE_REQUIRED"]
        if open_traces:
            keys_str = ", ".join(t["secondary_cite_key"] for t in open_traces[:5])
            violations.append(f"{len(open_traces)} secondary citation(s) (`{keys_str}`) have unverified primary sources in `trace_queue.jsonl`.")

        # 3. `AGENT_INFERENCE`-only keys attached directly to `\cite{...}` OR observational causal inflation
        cite_re = re.compile(r"\\(?:cite[A-Za-z*]*|parencite|textcite)\s*(?:\[[^\]]*\]\s*)*\{([^{}]+)\}")
        cited_in_paper: set[str] = set()
        for para_idx, para in enumerate(re.split(r"\n\s*\n", clean), start=1):
            p_one = " ".join(para.split())
            if not p_one:
                continue
            para_keys: list[str] = []
            for cm in cite_re.finditer(p_one):
                for k in cm.group(1).split(","):
                    ks = k.strip()
                    if ks:
                        para_keys.append(ks)
                        cited_in_paper.add(ks)

            for pk in para_keys:
                k_rows = by_key.get(pk, [])
                if require_matrix_coverage and not k_rows:
                    violations.append(f"Paragraph {para_idx}: Citation `{pk}` has zero verified evidence rows in `evidence_matrix.jsonl`!")
                elif k_rows and all(kr["claim_type"] == "AGENT_INFERENCE" for kr in k_rows):
                    violations.append(f"Paragraph {para_idx}: `AGENT_INFERENCE` entry `{pk}` cited as if it were an external author finding!")
                elif require_matrix_coverage and k_rows and not any(kr.get("verified") and kr["claim_type"] == "AUTHOR_ORIGINAL_FINDING" for kr in k_rows):
                    violations.append(f"Paragraph {para_idx}: Citation `{pk}` lacks a verified `AUTHOR_ORIGINAL_FINDING` quote in `evidence_matrix.jsonl`!")
                if k_rows and any(kr.get("study_design") in {"observational", "correlational"} for kr in k_rows):
                    for cm_c in _CAUSAL_INFLATION_RE.finditer(p_one):
                        c_pre = re.split(r"[,;:]", p_one[: cm_c.start()])[-1][-40:]
                        if not _CAUSAL_NEGATION_RE.search(c_pre):
                            violations.append(f"Paragraph {para_idx}: Causal verb inflation on observational citation `{pk}` without identification design.")
                            break

            if is_observational_protocol:
                for cm_p in _CAUSAL_INFLATION_RE.finditer(p_one):
                    c_pre = re.split(r"[,;:]", p_one[: cm_p.start()])[-1][-40:]
                    if not _CAUSAL_NEGATION_RE.search(c_pre):
                        violations.append(f"Paragraph {para_idx}: Causal claim in observational protocol (`protocol.md`).")
                        break

            if _FIELD_GAP_OVERCLAIM_RE.search(p_one):
                gap_check = self.evaluate_field_gap_claim(p_one[:120])
                if not gap_check["verified_field_gap"]:
                    violations.append(
                        f"Paragraph {para_idx}: Field-wide novelty/gap claim (`no prior work / first`) lacks verified multi-database search log (`{gap_check['gap_state']}`)."
                    )

        # 4. Open or omitted contradictions from `contradictions.json`
        if self.contradictions_json.is_file():
            contras: list[dict[str, Any]] = json.loads(self.contradictions_json.read_text(encoding="utf-8"))
            for c in contras:
                if c.get("status") == "OPEN":
                    violations.append(f"Contradiction `{c['contradiction_id']}` ({c['topic']}) is still `OPEN` and unaddressed.")
                else:
                    side_b = set(c.get("side_b_keys") or [])
                    if side_b and side_b.isdisjoint(cited_in_paper):
                        violations.append(f"Contradiction `{c['contradiction_id']}` marked resolved, but opposing counterexample citations {sorted(side_b)} are omitted from manuscript!")

        if violations:
            return GateResult(
                gate_name="cold_evidence_paragraph_audit",
                status="FAIL",
                summary=f"Cold-session evidence audit found {len(violations)} issue(s).",
                evidence={"violations": violations},
                remediation="Verify primary sources, replace unbacked inferences with `[EVIDENCE NEEDED]`, qualify observational verbs, and address contradictions.",
            )
        return GateResult(
            gate_name="cold_evidence_paragraph_audit",
            status="PASS",
            summary="All paragraphs pass cold-session evidence entailment, primary-trace, causal-verb, and contradiction checks.",
            evidence={"cited_keys_checked": len(cited_in_paper)},
        )
