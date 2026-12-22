"""Executable research policy. Retrieval scores never affect rule coverage."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from importlib import import_module
import json
from pathlib import Path
import re
from typing import Any

from paper_arsenal.gates import VALID_GATE_STATUSES
from .artifacts import artifact, digest, matches, relative
from .checks import check_inputs, execute_check


@dataclass(frozen=True)
class RuleCard:
    rule_id: str
    version: str
    authority_tier: str
    constraint_kind: str
    departments: tuple[str, ...]
    stages: tuple[str, ...]
    venues: tuple[str, ...]
    file_globs: tuple[str, ...]
    summary: str
    verifier_kind: str
    verifier_ref: str
    mandatory: bool = True

    def __post_init__(self):
        for name in ("departments", "stages", "venues", "file_globs"):
            values = getattr(self, name)
            if not isinstance(values, (list, tuple)):
                raise ValueError(f"Invalid {name} scope")
            object.__setattr__(self, name, tuple(values))


@dataclass(frozen=True)
class RuleReceipt:
    rule_id: str
    rule_version: str
    status: str
    verifier_ref: str
    input_sha256: str
    evidence_sha256: str
    summary: str
    reviewer_id: str = "deterministic"

    def __post_init__(self):
        if self.status not in VALID_GATE_STATUSES:
            raise ValueError("Invalid receipt status")


_EDITOR = "editorial_math_craft"
_AUDIT = "independent_audit"
_RECON = "recon_literature"
_RELEASE = "release_compliance"
_TEX = ("**/*.tex",)
_EDIT = (
    "draft",
    "write",
    "writing",
    "edit",
    "revision",
    "revise",
    "prose",
    "math",
    "audit",
    "math_diet",
    "revise_prose_claim",
    "integrate_experiment_results",
)


def _card(key, constraint, departments, stages, files, summary, kind, ref, venues=("*",)):
    return RuleCard(key, "1", key[:2], constraint, departments, stages, venues, files, summary, kind, ref)


BUILTIN_RULE_CARDS = (
    _card(
        "T0-THEOREM-FIDELITY",
        "scientific_integrity",
        (_EDITOR, _AUDIT),
        _EDIT + ("theorem", "proof", "formal"),
        _TEX,
        "Preserve theorem math and quantifiers.",
        "deterministic",
        "paper_arsenal.craft.structure_and_math:verify_theorem_math_preservation",
    ),
    _card(
        "T0-PI-ANTI-AI-TASTE",
        "pi_style_preference",
        (_EDITOR, _AUDIT),
        _EDIT + ("style", "abstract", "introduction"),
        _TEX,
        "Prevent regressions in PI prose conventions.",
        "deterministic",
        "paper_arsenal.canon.authority_hierarchy:verify_monotonic_style_and_taste_ratchet",
    ),
    _card(
        "T0-LEAN-ALIGNMENT",
        "scientific_integrity",
        (_AUDIT,),
        ("formal", "lean", "proof", "audit"),
        ("**/*.lean",),
        "Compare formal declarations with the manuscript.",
        "structural",
        "paper_arsenal.formal.lean_bridge:verify_latex_to_lean_statement_alignment",
    ),
    _card(
        "T0-BUNDLE-PRIVACY",
        "scientific_integrity",
        (_RELEASE,),
        ("release", "bundle", "submission"),
        ("bundle/**", ".foundry/release/**", "release/**"),
        "Scan exported files for identity and secret leaks.",
        "deterministic",
        "paper_arsenal.submission.release:scan_bundle_for_anonymity_and_secret_leaks",
    ),
    _card(
        "T1-MACRO-BUDGET",
        "empirical_convention",
        (_EDITOR, _AUDIT),
        _EDIT + ("structure", "supplement"),
        _TEX,
        "Check section budgets and supplement navigation.",
        "empirical",
        "paper_arsenal.craft.structure_and_math:audit_macro_structure_and_supplement",
    ),
    _card(
        "T1-BLIND-COMPARISON",
        "empirical_convention",
        (_AUDIT,),
        ("audit", "review", "peer_review", "blind_review"),
        _TEX + ("**/*.pdf",),
        "Compare the draft blindly with venue peers.",
        "judgment_audit",
        "audit_contract:blind_peer_comparison",
    ),
    _card(
        "T2-VISUALS",
        "empirical_convention",
        (_EDITOR, _AUDIT),
        ("figures", "visuals", "tables", "audit", "revision", "revise", "redraw_figure_table"),
        _TEX,
        "Check figure, table and uncertainty reporting.",
        "structural",
        "paper_arsenal.visuals.fig_lint:audit_manuscript_visuals_and_tells",
    ),
    _card(
        "T2-FIGURE-COMPREHENSION",
        "empirical_convention",
        (_AUDIT, _EDITOR),
        ("figures", "visuals", "review", "audit", "redraw_figure_table"),
        ("**/*.pdf", "**/*.png", "**/*.svg", "**/*.jpg", "**/figures/**", "**/*fig*.tex"),
        "Ask a reader to interpret the figure and caption.",
        "judgment_audit",
        "audit_contract:figure_comprehension",
    ),
    _card(
        "T2-BIBLIOGRAPHY",
        "scientific_integrity",
        (_RECON, _EDITOR, _AUDIT),
        ("literature", "citations", "bibliography", "audit", "revision", "revise"),
        ("**/*.bib",),
        "Detect duplicate DOIs and incomplete authors.",
        "deterministic",
        "paper_arsenal.scholar.citations:audit_bibliography_hygiene",
    ),
    _card(
        "T2-RELATED-WORK",
        "empirical_convention",
        (_RECON, _EDITOR),
        ("literature", "related_work", "citations", "revision", "revise"),
        _TEX,
        "Flag author-by-author summaries.",
        "structural",
        "paper_arsenal.scholar.citations:audit_related_work_laundry_list",
    ),
    _card(
        "T3-SCRIPT-SANDBOX",
        "pi_authorization",
        ("experiment_hpc_lab",),
        ("experiment", "experiments", "hpc", "run", "preflight", "design_run_experiment"),
        ("**/*.py",),
        "Check script operations against the authorized workspace.",
        "deterministic",
        "paper_arsenal.autopilot.engine:verify_script_ast_sandbox",
    ),
    _card(
        "T4-SUBMISSION",
        "venue_policy",
        (_RELEASE,),
        ("submission", "release", "preflight"),
        _TEX,
        "Check venue layout and submission restrictions.",
        "structural",
        "paper_arsenal.submission.compliance:audit_submission_compliance",
    ),
)
# A workspace JSON file must never serve as an arbitrary Python import or dispatch surface.
APPROVED_VERIFIERS = frozenset(
    {c.verifier_ref for c in BUILTIN_RULE_CARDS}
    | {c.verifier_ref.replace("paper_arsenal.", "foundry.", 1) for c in BUILTIN_RULE_CARDS if c.verifier_ref.startswith("paper_arsenal.")}
)


def _verifier(ref):
    if ref not in APPROVED_VERIFIERS:
        raise ValueError(f"Unapproved verifier {ref}")
    module, _, name = ref.partition(":")
    try:
        fn = getattr(import_module(module), name)
    except (ImportError, AttributeError, ValueError) as exc:
        raise ValueError(f"Missing verifier {ref}") from exc
    if not callable(fn):
        raise ValueError(f"Non-callable verifier {ref}")
    return fn


def validate_rule_registry_integrity(cards=None) -> dict[str, Any]:
    seen = set()
    for c in BUILTIN_RULE_CARDS if cards is None else cards:
        if not c.rule_id.strip() or c.rule_id in seen or not str(c.version).strip() or not c.summary.strip():
            raise ValueError(f"Duplicate or incomplete rule {c.rule_id}")
        seen.add(c.rule_id)
        if (
            c.authority_tier not in {"T0", "T1", "T2", "T3", "T4"}
            or c.constraint_kind
            not in {
                "scientific_integrity",
                "pi_authorization",
                "venue_policy",
                "pi_style_preference",
                "empirical_convention",
            }
            or type(c.mandatory) is not bool
        ):
            raise ValueError(f"Invalid rule metadata {c.rule_id}")
        for scope in (c.departments, c.stages, c.venues, c.file_globs):
            if not scope or not all(isinstance(x, str) and x.strip() for x in scope):
                raise ValueError(f"Empty scope for {c.rule_id}")
        if c.verifier_kind == "judgment_audit":
            if not re.fullmatch(r"audit_contract:[\w.-]+", c.verifier_ref):
                raise ValueError("Missing audit contract")
        elif c.verifier_kind in {"deterministic", "structural", "empirical"}:
            _verifier(c.verifier_ref)
        else:
            raise ValueError(f"Unknown verifier kind for {c.rule_id}")
    return {"passed": True, "rule_count": len(seen)}


def promoted_cards(project_dir):
    path = artifact(project_dir, ".foundry/rd/promoted_rules.json")
    cards = [RuleCard(**d) for d in json.loads(path.read_text(encoding="utf-8"))] if path.is_file() else []
    if any(c.verifier_ref not in APPROVED_VERIFIERS for c in cards):
        raise ValueError("Unapproved verifier in project registry")
    return cards


def _scope(query, choices):
    def key(s):
        return re.sub(r"[\s_-]+", "", s.casefold())

    return query == "*" or "*" in choices or key(query) in {key(x) for x in choices}


def resolve_applicable_rules(
    *,
    department: str = "*",
    stage: str = "*",
    venue: str = "*",
    touched_files: list[str] | None = None,
    extra_cards: list[RuleCard] | None = None,
    project_dir: Path | None = None,
) -> list[RuleCard]:
    cards = [*BUILTIN_RULE_CARDS, *promoted_cards(project_dir or Path.cwd()), *(extra_cards or [])]
    validate_rule_registry_integrity(cards)
    return [
        c
        for c in cards
        if _scope(department, c.departments)
        and _scope(stage, c.stages)
        and _scope(venue, c.venues)
        and (touched_files is None or any(matches(p, c.file_globs) for p in touched_files))
    ]


def evaluate_card(card, project_dir, venue, files, baseline_tex, candidate_tex, audits=(), stage="revision"):
    inputs = {
        "venue": venue,
        "stage": stage,
        "files": files,
        "baseline_tex": baseline_tex,
        "candidate_tex": candidate_tex,
    }
    try:
        inputs.update(check_inputs(card, project_dir, files, candidate_tex))
        fingerprint = digest(inputs)
        if card.verifier_kind == "judgment_audit":
            status, evidence = "BLOCKED", {"summary": "Attributed audit required for this input."}
            valid = []
            for raw in audits:
                r = raw if isinstance(raw, RuleReceipt) else RuleReceipt(**raw)
                if (
                    r.rule_id == card.rule_id
                    and r.rule_version == card.version
                    and r.verifier_ref == card.verifier_ref
                    and r.input_sha256 == fingerprint
                    and re.fullmatch("[a-f0-9]{64}", r.evidence_sha256)
                    and r.evidence_sha256 != digest(evidence)
                    and r.reviewer_id.strip().casefold() not in {"", "deterministic", "anonymous", "unknown"}
                    and r.summary.strip()
                    and r.status in {"PASS", "FAIL"}
                ):
                    valid.append(r)
            if valid:
                return min(valid, key=lambda r: (r.status != "FAIL", r.reviewer_id))
        else:
            status, evidence = execute_check(_verifier(card.verifier_ref), inputs, project_dir)
    except Exception as exc:
        status, evidence = "BLOCKED", {"summary": str(exc)}
    return RuleReceipt(
        card.rule_id,
        card.version,
        status,
        card.verifier_ref,
        digest(inputs),
        digest(evidence),
        evidence.get("summary") or card.summary,
    )


KNOWN_DEPARTMENTS = (
    "pi_board",
    "recon_literature",
    "experiment_hpc_lab",
    "editorial_math_craft",
    "independent_audit",
    "release_compliance",
    "rd_intelligence",
)


def evaluate_scoped_rules(
    *,
    project_dir: Path,
    department: str = "*",
    stage: str = "*",
    venue: str = "ICML",
    touched_files: list[str] | None = None,
    baseline_tex: str = "",
    candidate_tex: str = "",
    audit_receipts: list[RuleReceipt | dict] | None = None,
) -> dict[str, Any]:
    all_cards = [*BUILTIN_RULE_CARDS, *promoted_cards(project_dir)]
    known_depts = tuple({*KNOWN_DEPARTMENTS, *(d for c in all_cards for d in c.departments if d != "*")})
    known_stages = tuple({s for c in all_cards for s in c.stages if s != "*"} | {"experiment", "discovery", "ideation", "submission_preflight"})
    if department != "*" and not _scope(department, known_depts):
        raise ValueError(f"Unknown department: {department!r}")
    if stage != "*" and not _scope(stage, known_stages):
        raise ValueError(f"Unknown stage: {stage!r}")
    if department != "*" and _scope(department, ("rd_intelligence",)):
        raise ValueError("R&D cannot run production checks")
    files = sorted({relative(p) for p in touched_files}) if touched_files is not None else None
    cards = resolve_applicable_rules(
        project_dir=project_dir, department=department, stage=stage, venue=venue, touched_files=files
    )
    receipts, blockers = [], []
    for card in cards:
        receipt = evaluate_card(
            card, project_dir, venue, files, baseline_tex, candidate_tex, audit_receipts or (), stage=stage
        )
        receipts.append(asdict(receipt))
        if card.mandatory and receipt.status != "PASS":
            blockers.append(card.rule_id)
    return {
        "passed": not blockers,
        "not_applicable": len(cards) == 0,
        "blockers": blockers,
        "receipts": receipts,
    }
