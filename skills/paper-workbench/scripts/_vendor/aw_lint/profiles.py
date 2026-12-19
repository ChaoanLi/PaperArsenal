"""Profile and standard-terminology loader (single source of truth for thresholds)."""
from __future__ import annotations

import json
import pathlib


def _resolve_assets_dir() -> pathlib.Path:
    here = pathlib.Path(__file__).resolve().parent
    for cand in (here / "_assets", here.parents[1] / "assets", here.parents[2] / "assets"):
        if (cand / "profiles.json").is_file():
            return cand
    return here.parents[1] / "assets"


ASSETS_DIR = _resolve_assets_dir()


def load_profiles() -> dict:
    p = ASSETS_DIR / "profiles.json"
    return json.loads(p.read_text(encoding="utf-8"))


def get_profile(name: str | None = None) -> tuple[str, dict]:
    data = load_profiles()
    raw = (name or data.get("default_profile", "stats-journal")).strip().lower()
    aliases = {
        "jasa": "stats-journal",
        "aos": "stats-journal",
        "biometrika": "stats-journal",
        "management-science": "or-management",
        "ms": "or-management",
        "informs": "or-management",
        "operations-research": "or-management",
        "or": "or-management",
        "icml": "ml-conference",
        "neurips": "ml-conference",
        "iclr": "ml-conference",
    }
    chosen = aliases.get(raw, raw)
    profiles = data.get("profiles", {})
    if chosen not in profiles:
        valid = ", ".join(sorted(profiles))
        raise ValueError(f"Unknown profile {name!r}. Valid profiles: {valid}")
    return chosen, profiles[chosen]


def load_standard_terms() -> set[str]:
    p = ASSETS_DIR / "standard-terms.txt"
    if not p.exists():
        return set()
    return {
        " ".join(line.strip().lower().split())
        for line in p.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
