"""Department capabilities and independently verifiable, cold-start work orders."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
from typing import Any

from paper_arsenal.beads.engine import WorkBead
from .artifacts import artifact, digest, matches, relative
from .rules import RuleReceipt, evaluate_scoped_rules, resolve_applicable_rules


@dataclass(frozen=True)
class Department:
    responsibility: str
    allowed_tool_classes: tuple[str, ...]
    allowed_write_globs: tuple[str, ...]
    deliverable_types: tuple[str, ...]
    forbidden_write_globs: tuple[str, ...] = ("paper/**", ".foundry/rd/promoted_rules.json")
    forbidden_read_globs: tuple[str, ...] = ()


DEPARTMENTS = {
    "pi_board": Department(
        "Set objectives, steer work and review decisions.",
        ("align", "steer", "brief"),
        (".arsenal/**", ".foundry/briefing/**", ".foundry/board/**"),
        ("alignment", "briefing", "directive"),
    ),
    "recon_literature": Department(
        "Trace claims and archive primary sources.",
        ("scholar/vault", "citations", "evidence_matrix"),
        (".foundry/evidence/**", ".foundry/vault/**", ".foundry/litdb.sqlite"),
        ("evidence_matrix", "source_record"),
    ),
    "experiment_hpc_lab": Department(
        "Run preregistered experiments in isolated worktrees.",
        ("hpc/slurm", "experiments", "worktrees"),
        (".foundry/experiments/**", ".foundry/worktrees/**", ".foundry/results.tsv", "experiments/**"),
        ("preregistration", "script", "result_table"),
    ),
    "editorial_math_craft": Department(
        "Revise candidate text, math and figures.",
        ("academic-writing", "craft", "visuals", "paper-workbench"),
        (".foundry/candidates/**", ".foundry/worktrees/**", ".foundry/visuals/**", ".foundry/workbench/**"),
        ("candidate_tex", "figure", "revision_diff"),
    ),
    "independent_audit": Department(
        "Audit evidence and compare drafts independently.",
        ("paper-rigor", "peer-anchor", "blind_court", "formal/lean_bridge"),
        (".foundry/audit/**", ".foundry/reviews/**", ".foundry/formal/**"),
        ("audit_receipt", "peer_report", "lean_declaration"),
    ),
    "release_compliance": Department(
        "Check submission requirements and release bundles.",
        ("code-release", "submission"),
        (".foundry/release/**", "release/**", "bundle/**"),
        ("release_bundle", "compliance_report"),
    ),
    "rd_intelligence": Department(
        "Quarantine public signals and propose tested improvements.",
        ("public_search", "propose_rfc"),
        (".foundry/rd/quarantine_inbox.jsonl", ".foundry/rd/proposals/*.json"),
        ("scout_signal", "improvement_rfc"),
        forbidden_read_globs=("paper/**",),
    ),
}


def get_company_org():
    return {key: asdict(value) for key, value in DEPARTMENTS.items()}


@dataclass
class HandoffPlayback:
    goal: str
    problem: str
    success_check: str
    assumptions: list[str] = field(default_factory=list)


IntentPlayback = HandoffPlayback


def validate_playback(playback: HandoffPlayback, source_objective: str = "") -> dict[str, Any]:
    def tokens(text):
        return re.findall(r"\w+", text.casefold()) if isinstance(text, str) else []

    errors = []
    source = tokens(source_objective)
    fields = []
    for field_name in ("goal", "problem", "success_check"):
        words = tokens(getattr(playback, field_name, ""))
        if len(set(words)) < 2 or " ".join(words) in {"to do", "n a", "do it", "as above", "same as above"}:
            errors.append(f"Provide a concrete {field_name}")
        fields.append(words)
    if source and any(words == source for words in [*fields, sum(fields, [])]):
        errors.append("Restate the objective in your own words")
    elif len(source_objective.strip()) >= 30:
        for words in [*fields, sum(fields, [])]:
            if source and (
                " ".join(source) in " ".join(words)
                or (len(" ".join(words)) >= 30 and " ".join(words) in " ".join(source))
                or SequenceMatcher(None, source, words).ratio() >= 0.85
            ):
                errors.append("Restate the objective in your own words")
                break
    if len({tuple(words) for words in fields}) != 3:
        errors.append("Explain the goal, problem and success check separately")
    return {"passed": not errors, "errors": errors}


class _InputHashes(dict):
    """Keep an immutable snapshot while supporting dataclasses.asdict and JSON."""

    def _locked(self, *args, **kwargs):
        raise TypeError("Input hashes are immutable. Issue a new work order.")

    __setitem__ = __delitem__ = clear = pop = popitem = setdefault = update = __ior__ = _locked


@dataclass(frozen=True)
class DepartmentWorkOrder:
    order_id: str
    department: str
    stage: str
    objective: str
    venue: str
    input_artifacts: dict[str, str]
    touched_files: list[str]
    deliverable_paths: list[str]
    applicable_rule_ids: list[str]
    allowed_write_globs: list[str]
    forbidden_write_globs: list[str]
    upstream_facts: list[str]

    def __post_init__(self):
        object.__setattr__(self, "input_artifacts", _InputHashes(self.input_artifacts))

    def to_work_bead(self) -> WorkBead:
        # BeadEngine reserves evidence_json for independent closure.
        return WorkBead(
            self.order_id,
            list(self.applicable_rule_ids),
            self.department,
            self.stage,
            self.objective,
            context_files=list(self.input_artifacts),
            deliverable_paths=list(self.deliverable_paths),
            acceptance_checks=["department_order=" + json.dumps(asdict(self), sort_keys=True)],
            non_goals=list(self.forbidden_write_globs),
        )

    @classmethod
    def from_work_bead(cls, bead: WorkBead):
        for check in bead.acceptance_checks:
            if check.startswith("department_order="):
                order = cls(**json.loads(check.partition("=")[2]))
                if order.order_id != bead.bead_id:
                    raise ValueError("Bead and work order disagree")
                return order
        raise ValueError("Missing department order in WorkBead")


@dataclass
class DepartmentHandoffPacket:
    order_id: str
    playback: HandoffPlayback
    output_artifacts: dict[str, str]
    rule_receipts: list[RuleReceipt] = field(default_factory=list)
    writes: list[str] = field(default_factory=list)

    def __post_init__(self):
        if isinstance(self.playback, dict):
            self.playback = HandoffPlayback(**self.playback)
        self.rule_receipts = [RuleReceipt(**r) if isinstance(r, dict) else r for r in self.rule_receipts]


def _facts(items):
    facts = []
    for item in items or []:
        if not isinstance(item, str) or re.search(
            r"(?i)\b(?:chat(?:_log)?|transcript|user|assistant|system|developer)\s*[:=]", item
        ):
            continue
        if item.strip() and "\n" not in item:
            facts.append(" ".join(item.split())[:240])
    return facts[:8]


def _readable(dept, name):
    if matches(name, dept.forbidden_read_globs) or (
        dept.forbidden_read_globs and not name.startswith(".foundry/rd/")
    ):
        raise ValueError("R&D inputs must stay in quarantine")


def create_department_work_order(
    *,
    project_dir: Path,
    department: str,
    stage: str,
    objective: str,
    venue="ICML",
    input_artifacts=None,
    touched_files=None,
    deliverable_paths=None,
    upstream_facts=None,
) -> DepartmentWorkOrder:
    dept = DEPARTMENTS[department]
    if not objective.strip() or not stage.strip():
        raise ValueError("A work order requires an objective and stage")
    inputs = {}
    for name in input_artifacts or ():
        path = relative(name)
        _readable(dept, path)
        inputs[path] = digest(artifact(project_dir, path).read_bytes())
        if isinstance(input_artifacts, dict) and inputs[path] != input_artifacts[name]:
            raise ValueError(f"Stale input: {path}")
    outputs = [relative(p) for p in deliverable_paths or []]
    for out_p in outputs:
        if not matches(out_p, dept.allowed_write_globs) or matches(out_p, dept.forbidden_write_globs):
            raise ValueError(f"Forbidden deliverable path for {department}: {out_p}")
    files = sorted({relative(p) for p in touched_files or outputs or inputs} | set(outputs))
    if department == "independent_audit":
        # Reviewers write reports. The artifacts under review determine which contracts apply.
        files = sorted(set(files) | set(inputs))
    cards = resolve_applicable_rules(
        project_dir=project_dir, department=department, stage=stage, venue=venue, touched_files=files or None
    )
    data = dict(
        department=department,
        stage=stage,
        objective=objective,
        venue=venue,
        input_artifacts=inputs,
        touched_files=files,
        deliverable_paths=outputs,
        applicable_rule_ids=[c.rule_id for c in cards],
        allowed_write_globs=list(dept.allowed_write_globs),
        forbidden_write_globs=list(dept.forbidden_write_globs),
        upstream_facts=_facts(upstream_facts),
    )
    return DepartmentWorkOrder(order_id=digest(data), **data)


def verify_department_handoff(work_order: DepartmentWorkOrder, packet: DepartmentHandoffPacket, project_dir: Path):
    order = work_order
    dept = DEPARTMENTS[order.department]
    errors = validate_playback(packet.playback, order.objective)["errors"]
    data = asdict(order)
    order_id = data.pop("order_id")
    if order_id != digest(data) or packet.order_id != order.order_id:
        errors.append("Mismatched or modified work order")
    if not packet.output_artifacts or not set(order.deliverable_paths).issubset(packet.output_artifacts):
        errors.append("Missing deliverables")
    try:
        for path in set(packet.writes) | set(packet.output_artifacts):
            if (
                not matches(path, dept.allowed_write_globs)
                or matches(path, dept.forbidden_write_globs)
                or not matches(path, tuple(order.allowed_write_globs))
                or matches(path, tuple(order.forbidden_write_globs))
            ):
                errors.append(f"Forbidden write: {path}")
                continue
            if (
                path not in packet.output_artifacts
                or digest(artifact(project_dir, path).read_bytes()) != packet.output_artifacts[path]
            ):
                errors.append(f"Unverified output: {path}")
        for path, sha in order.input_artifacts.items():
            _readable(dept, path)
            if digest(artifact(project_dir, path).read_bytes()) != sha:
                errors.append(f"Stale input: {path}")
        if not errors:
            _verify_receipts(order, packet, project_dir, errors)
    except (ValueError, OSError) as exc:
        errors.append(str(exc))
    return {"passed": not errors, "errors": errors}


def _verify_receipts(order, packet, root, errors):
    scope = dict(project_dir=root, department=order.department, stage=order.stage, venue=order.venue)
    files = order.touched_files or None
    cards = resolve_applicable_rules(**scope, touched_files=files)
    actual = resolve_applicable_rules(**scope, touched_files=list(packet.output_artifacts))
    if [c.rule_id for c in cards] != order.applicable_rule_ids or any(
        c.mandatory and c.rule_id not in order.applicable_rule_ids for c in actual
    ):
        errors.append("Rule scope changed. Issue a new order.")
        return
    if not cards:
        return
    if order.department == "rd_intelligence":
        errors.append("R&D cannot execute production verification")
        return
    if files:
        for path in packet.output_artifacts:
            if path not in files and any(matches(path, c.file_globs) and c.mandatory for c in actual):
                errors.append(f"Unchecked extra output: {path}")
                return

    def tex(paths):
        return "\n".join(
            artifact(root, p).read_text(encoding="utf-8") for p in sorted(paths) if p.lower().endswith(".tex")
        )

    baseline = tex(order.input_artifacts) if order.department == "editorial_math_craft" else ""
    candidate = tex(packet.output_artifacts) if order.department == "editorial_math_craft" else ""
    report = evaluate_scoped_rules(
        **scope,
        touched_files=files,
        baseline_tex=baseline,
        candidate_tex=candidate,
        audit_receipts=packet.rule_receipts,
    )
    for card, raw in zip(cards, report["receipts"]):
        if card.mandatory and (raw["status"] != "PASS" or RuleReceipt(**raw) not in packet.rule_receipts):
            errors.append(f"Missing or invalid passing receipt: {card.rule_id}")
