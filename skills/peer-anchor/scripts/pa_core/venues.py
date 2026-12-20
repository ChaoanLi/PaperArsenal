"""Venue and funding program registry loader with live Crossref ISSN fallback."""
from __future__ import annotations

import json
import pathlib
import re
import urllib.parse
import urllib.request

ASSETS_DIR = pathlib.Path(__file__).resolve().parents[2] / "assets"
USER_AGENT = "peer-anchor/0.1 (https://github.com/ChaoanLi/peer-anchor)"


def load_venues() -> dict[str, dict]:
    data = json.loads((ASSETS_DIR / "venues.json").read_text(encoding="utf-8"))
    return data.get("venues", {})


def _resolve_journal_issn_via_crossref(query_name: str) -> tuple[str, str] | None:
    """Resolve an arbitrary journal title (e.g. 'Econometrica', 'Marketing Science') via Crossref."""
    q = query_name.strip()
    if len(q) < 4:
        return None
    url = "https://api.crossref.org/journals?" + urllib.parse.urlencode({"query": q, "rows": "3"})
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        for it in (data.get("message") or {}).get("items") or []:
            title = str(it.get("title") or "").strip()
            issns = [str(x).strip() for x in (it.get("ISSN") or []) if str(x).strip()]
            if title and issns:
                return title, issns[0]
    except Exception:
        return None
    return None


def get_venue(
    code: str,
    custom_name: str | None = None,
    custom_kind: str | None = None,
    base_rate: float | None = None,
    allow_remote_lookup: bool = True,
) -> tuple[str, dict]:
    venues = load_venues()
    norm = re.sub(r"\s+", "-", code.strip().upper())
    aliases = {
        "JASA": "JASA-TM",
        "JUQ": "SIAM-JUQ",
        "SIAM/ASA-JUQ": "SIAM-JUQ",
        "SIAMJUQ": "SIAM-JUQ",
        "JRSS-B": "JRSSB",
        "MS": "MANAGEMENT-SCIENCE",
        "MANSCI": "MANAGEMENT-SCIENCE",
        "MANAGEMENT-SCIENCE": "MANAGEMENT-SCIENCE",
        "OR": "OPERATIONS-RESEARCH",
        "OPERATIONS-RESEARCH": "OPERATIONS-RESEARCH",
        "M&SOM": "MSOM",
        "ANNALS-OF-STATISTICS": "AOS",
        "ANNALS-OF-APPLIED-STATISTICS": "AOAS",
        "NSF-DMS": "NSF-DMS-STAT",
        "NIH-R01": "NIH-R01-BIOSTAT",
    }
    resolved_key = norm if norm in venues else aliases.get(norm)
    if resolved_key and resolved_key in venues:
        meta = dict(venues[resolved_key])
        if base_rate is not None:
            meta["base_rate"] = float(base_rate)
            meta["base_rate_source"] = "User-specified base rate override"
        if custom_name:
            meta["name"] = custom_name
        return resolved_key, meta

    if custom_kind or custom_name:
        kind = custom_kind if custom_kind in {"journal", "conference", "grant"} else "journal"
        return norm, {
            "name": custom_name or code.strip(),
            "kind": kind,
            "domain": "custom",
            "tier_mode": "A",
            "base_rate": float(base_rate) if base_rate is not None else None,
            "base_rate_source": "User-supplied custom venue",
            "typical_pages_iqr": [10, 40],
            "expects_real_data": False,
            "expects_formal_proofs": False,
            "requires_repro_statement": False,
        }

    # Automatic Crossref ISSN resolution for any unlisted journal title!
    if allow_remote_lookup and len(code.strip()) >= 4:
        cr_hit = _resolve_journal_issn_via_crossref(code.strip())
        if cr_hit is not None:
            j_title, j_issn = cr_hit
            return norm, {
                "name": j_title,
                "kind": "journal",
                "domain": "auto_resolved_journal",
                "tier_mode": "A",
                "issn": j_issn,
                "base_rate": float(base_rate) if base_rate is not None else None,
                "base_rate_source": f"Auto-resolved via Crossref (ISSN {j_issn})",
                "typical_pages_iqr": [18, 38],
                "expects_real_data": False,
                "expects_formal_proofs": False,
                "requires_repro_statement": False,
            }

    valid = ", ".join(sorted(venues.keys()))
    raise ValueError(
        f"Unknown venue/program {code!r}. Built-in codes: {valid} "
        "(or pass any valid journal name / --custom-kind with --local-dir)."
    )


def load_tier_c_calibrator() -> dict:
    return json.loads((ASSETS_DIR / "iclr_borda_calibrator.json").read_text(encoding="utf-8"))
