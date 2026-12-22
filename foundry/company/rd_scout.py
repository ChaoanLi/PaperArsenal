"""Quarantine by default. Only a tested and explicitly approved RFC changes policy."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from uuid import uuid4

from .artifacts import artifact, digest
from .departments import DEPARTMENTS
from .public_sources import collect_signals, validate_public_rd_query
from .rules import (
    APPROVED_VERIFIERS,
    BUILTIN_RULE_CARDS,
    RuleCard,
    evaluate_card,
    promoted_cards,
    validate_rule_registry_integrity,
)


def _path(root, name):
    if "paper" in {part.casefold() for part in root.resolve().parts}:
        raise ValueError("Select the project root outside paper/")
    return artifact(root, ".foundry/rd/" + name)


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(uuid4().hex + ".tmp")
    try:
        temp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def _proposal(root, rfc_id):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", rfc_id):
        raise ValueError("Invalid RFC identifier")
    return _path(root, f"proposals/{rfc_id}.json")


def _evaluation_record(root, rfc_id):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", rfc_id):
        raise ValueError("Invalid RFC identifier")
    return _path(root, f"evaluations/{rfc_id}.json")


def _proposal_core_digest(data):
    core = {
        k: data[k]
        for k in (
            "rfc_id",
            "observed_problem",
            "primary_sources",
            "target_department",
            "proposed_rule_card",
            "regression_pass_fixture",
            "regression_fail_fixture",
            "version",
        )
        if k in data
    }
    return digest(core)


def list_rd_proposals(project_dir):
    return [
        json.loads(_proposal(project_dir, p.stem).read_text(encoding="utf-8"))
        for p in sorted(_path(project_dir, "proposals").glob("*.json"))
    ]


def rd_status(project_dir):
    inbox = _path(project_dir, "quarantine_inbox.jsonl")
    count = 0
    if inbox.is_file():
        with inbox.open(encoding="utf-8") as stream:
            count = sum(bool(line.strip()) for line in stream)
    return {
        "agent_reach_available": bool(shutil.which("agent-reach")),
        "inbox_count": count,
        "proposal_count": len(list_rd_proposals(project_dir)),
    }


def scout_external_signals(project_dir, query, channels=None, allow_network=False, runner_fn=None):
    query = validate_public_rd_query(query)
    if project_dir.resolve().name.casefold() in query.casefold().split():
        raise ValueError("Project identifier in public query")
    inbox = _path(project_dir, "quarantine_inbox.jsonl")
    if not allow_network:
        return {"status": "OFFLINE", "count": 0}
    if channels is None:
        channels = ("github",) if runner_fn else ("github", "openalex")
    signals, unavailable = collect_signals(query, channels, runner_fn)
    if signals:
        inbox.parent.mkdir(parents=True, exist_ok=True)
        with inbox.open("a", encoding="utf-8") as stream:
            for item in signals:
                stream.write(json.dumps(item) + "\n")
    return {"status": "PARTIAL" if unavailable else "OK", "count": len(signals), "unavailable": unavailable}


@dataclass(frozen=True)
class ImprovementRFC:
    rfc_id: str
    observed_problem: str
    primary_sources: list[str]
    target_department: str
    proposed_rule_card: RuleCard
    regression_pass_fixture: dict | str
    regression_fail_fixture: dict | str
    version: int = 1
    status: str = "PENDING_EVALUATION"


def propose_improvement_rfc(
    project_dir,
    *,
    observed_problem,
    primary_sources,
    target_department,
    proposed_rule_card,
    regression_pass_fixture,
    regression_fail_fixture,
    rfc_id=None,
):
    if (
        target_department not in DEPARTMENTS
        or not observed_problem.strip()
        or not isinstance(primary_sources, list)
        or not primary_sources
        or not all(isinstance(s, str) and s.strip() for s in primary_sources)
    ):
        raise ValueError("Supply a department, problem and primary sources")
    if isinstance(proposed_rule_card, dict):
        proposed_rule_card = RuleCard(**proposed_rule_card)
    rfc = ImprovementRFC(
        rfc_id or uuid4().hex,
        observed_problem,
        primary_sources,
        target_department,
        proposed_rule_card,
        regression_pass_fixture,
        regression_fail_fixture,
    )
    path = _proposal(project_dir, rfc.rfc_id)
    if path.exists():
        raise ValueError("RFC already exists")
    _write(path, asdict(rfc))
    return asdict(rfc)


def _fixture(card, fixture):
    # Fixtures contain inline data only. Never consult manuscript files or execute scripts.
    spec = {"candidate_tex": fixture} if isinstance(fixture, str) else fixture
    if not isinstance(spec, dict) or not isinstance(spec.get("files", {}), dict):
        raise ValueError("Fixtures require inline text or a file map")
    with TemporaryDirectory() as directory:
        root = Path(directory)
        files = spec.get("files", {})
        for name, content in files.items():
            path = artifact(root, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        return evaluate_card(
            card,
            root,
            spec.get("venue", "ICML"),
            sorted(files),
            spec.get("baseline_tex", ""),
            spec.get("candidate_tex", ""),
            stage=card.stages[0],
        )


def _evaluate(root, data):
    card = RuleCard(**data["proposed_rule_card"])
    if card.verifier_ref not in APPROVED_VERIFIERS or card.verifier_kind == "judgment_audit":
        raise ValueError("Only registered executable verifiers may be promoted")
    if data["target_department"] not in card.departments and "*" not in card.departments:
        raise ValueError("Rule does not cover the target department")
    validate_rule_registry_integrity([*BUILTIN_RULE_CARDS, *promoted_cards(root), card])
    fail = _fixture(card, data["regression_fail_fixture"])
    passed = _fixture(card, data["regression_pass_fixture"])
    return {
        "passed": fail.status == "FAIL" and passed.status == "PASS",
        "regression_fail": asdict(fail),
        "regression_pass": asdict(passed),
    }


def evaluate_improvement_rfc(project_dir, rfc_id):
    path = _proposal(project_dir, rfc_id)
    data = json.loads(path.read_text(encoding="utf-8"))
    if data["status"] not in {"PENDING_EVALUATION", "EVALUATION_FAILED"}:
        raise ValueError("RFC is not awaiting evaluation")
    try:
        report = _evaluate(project_dir, data)
    except (ValueError, TypeError, KeyError, AttributeError, OSError) as exc:
        report = {"passed": False, "error": str(exc)}
    core_sha = _proposal_core_digest(data)
    data.update(evaluation=report, status="PENDING_PI_APPROVAL" if report["passed"] else "EVALUATION_FAILED")
    data["evaluation_sha256"] = digest({k: v for k, v in data.items() if k != "evaluation_sha256"})
    _write(_evaluation_record(project_dir, rfc_id), {"rfc_id": rfc_id, "passed": bool(report["passed"]), "proposal_sha256": core_sha, "evaluation_sha256": data["evaluation_sha256"]})
    _write(path, data)
    return data


def approve_improvement_rfc(project_dir, rfc_id, approver="PI"):
    path = _proposal(project_dir, rfc_id)
    eval_path = _evaluation_record(project_dir, rfc_id)
    data = json.loads(path.read_text(encoding="utf-8"))
    if (
        not approver.strip()
        or data["status"] != "PENDING_PI_APPROVAL"
        or data["rfc_id"] != rfc_id
        or not eval_path.is_file()
    ):
        raise ValueError("An evaluated proposal and named PI approval are required")
    eval_rec = json.loads(eval_path.read_text(encoding="utf-8"))
    evaluated_hash = data.pop("evaluation_sha256", None)
    if (
        not eval_rec.get("passed")
        or eval_rec.get("proposal_sha256") != _proposal_core_digest(data)
        or eval_rec.get("evaluation_sha256") != evaluated_hash
        or evaluated_hash != digest(data)
        or not _evaluate(project_dir, data)["passed"]
    ):
        raise ValueError("Proposal changed or regression no longer passes")
    data["approval_receipt"] = {
        "approver": approver,
        "approved_at": datetime.now(timezone.utc).isoformat(),
        "evaluation_sha256": digest(data),
    }
    data["status"] = "APPROVED"
    cards = [asdict(c) for c in promoted_cards(project_dir)]
    _write(_path(project_dir, "promoted_rules.json"), [*cards, data["proposed_rule_card"]])
    _write(path, data)
    return data


def rollback_promoted_rule(project_dir, rule_id):
    cards = promoted_cards(project_dir)
    remaining = [asdict(c) for c in cards if c.rule_id != rule_id]
    if len(remaining) == len(cards):
        raise ValueError("No such promoted rule")
    _write(_path(project_dir, "promoted_rules.json"), remaining)
    for data in list_rd_proposals(project_dir):
        if data["status"] == "APPROVED" and data["proposed_rule_card"]["rule_id"] == rule_id:
            data["status"] = "ROLLED_BACK"
            _write(_proposal(project_dir, data["rfc_id"]), data)
    return {"rolled_back": rule_id}
