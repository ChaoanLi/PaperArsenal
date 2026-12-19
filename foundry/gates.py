"""Universal anti-hollow gate outcome types across all `research-foundry` subsystems."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


VALID_GATE_STATUSES = ("PASS", "FAIL", "BLOCKED", "UNAVAILABLE", "NOT_APPLICABLE", "WAIVED")

MANDATORY_RELEASE_GATE_PROFILE: frozenset[str] = frozenset(
    {
        "number_provenance",
        "sealed_holdout",
        "citation_fulltext_and_doi",
        "non_vacuous_and_formal_math",
        "visual_and_pdf_preflight",
        "anonymity_and_secrets",
    }
)


@dataclass(frozen=True)
class GateResult:
    gate_name: str
    status: str  # One of VALID_GATE_STATUSES
    mandatory: bool = True
    summary: str = ""
    evidence: dict[str, Any] = field(default_factory=dict)
    remediation: str = ""
    waiver_receipt: str = ""

    def __post_init__(self) -> None:
        norm = self.status.upper()
        object.__setattr__(self, "status", norm)
        if norm not in VALID_GATE_STATUSES:
            raise ValueError(f"Invalid gate status {norm!r}; expected one of {VALID_GATE_STATUSES}")
        if norm == "WAIVED":
            # Require structured waiver receipt (`PI-WAIVER:<gate_name>:<reason>`)
            prefix = f"PI-WAIVER:{self.gate_name}:"
            if not self.waiver_receipt.startswith(prefix) or len(self.waiver_receipt) < len(prefix) + 5:
                raise ValueError(
                    f"A `WAIVED` gate requires an explicit gate-bound receipt `{prefix}<reason>`."
                )

    @property
    def release_ready(self) -> bool:
        if self.status in ("PASS", "NOT_APPLICABLE", "WAIVED"):
            return True
        if not self.mandatory and self.status == "UNAVAILABLE":
            return True
        return False

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["release_ready"] = self.release_ready
        return d


def summarize_release_readiness(
    results: list[GateResult],
    required_gates: set[str] | frozenset[str] | None = None,
    enforce_mandatory_profile: bool = False,
) -> dict[str, Any]:
    """Aggregate subsystem gates; reject empty lists, duplicate gate names, and missing required gates."""
    eff_required = set(required_gates or set())
    if enforce_mandatory_profile:
        eff_required |= set(MANDATORY_RELEASE_GATE_PROFILE)
    if not results:
        return {
            "release_ready": False,
            "total_gates": 0,
            "blocking_count": 1,
            "blockers": [{"gate_name": "_empty_gate_set", "status": "BLOCKED", "summary": "No verification gates were executed."}],
            "gates": [],
        }

    seen: set[str] = set()
    duplicates: list[str] = []
    for r in results:
        if r.gate_name in seen:
            duplicates.append(r.gate_name)
        seen.add(r.gate_name)

    missing_req = sorted(eff_required - seen)
    blockers: list[dict[str, Any]] = []
    gate_dicts: list[dict[str, Any]] = []
    for r in results:
        gd = r.to_dict()
        # Any gate in `eff_required` is strictly mandatory even if caller submitted `mandatory=False`!
        eff_mandatory = r.mandatory or (r.gate_name in eff_required)
        eff_ready = r.status in ("PASS", "NOT_APPLICABLE", "WAIVED") or ((not eff_mandatory) and r.status == "UNAVAILABLE")
        gd["mandatory"] = eff_mandatory
        gd["release_ready"] = eff_ready
        gate_dicts.append(gd)
        if not eff_ready:
            blockers.append(gd)
    for dup in duplicates:
        blockers.append({"gate_name": dup, "status": "FAIL", "summary": f"Duplicate gate result `{dup}` submitted."})
    for mr in missing_req:
        blockers.append({"gate_name": mr, "status": "BLOCKED", "summary": f"Required mandatory gate `{mr}` was not executed."})

    return {
        "release_ready": len(blockers) == 0,
        "total_gates": len(results),
        "blocking_count": len(blockers),
        "missing_required_gates": missing_req,
        "blockers": blockers,
        "gates": gate_dicts,
    }
