"""Offline 3-channel topical routing diagnostics (TPMS/SPECTER-inspired) & private coauthor `.tex` style profiling.

1. `analyze_topical_routing_channels`: Compares three independent submission signals (`title_abstract`,
   `keywords`, and `bibliography` cited titles) against >=2 candidate subject areas/tracks using 100%
   local log-TF-IDF cosine similarity (zero outbound draft leak) and Leave-One-Out bibliography stability.
   Detects 'routing split' traps—e.g. a statistical theory paper citing 70% empirical adversarial-attack
   papers and getting routed to empirical attack reviewers instead of statistical theory reviewers.
2. `build_private_coauthor_style_profile`: Extracts SHA-256-deduplicated, Leave-One-Out-stable `.tex`
   structural habit descriptors across a named collaborator's prior `.tex` manuscripts without exporting
   any author names, titles, or verbatim text snippets.
"""
from __future__ import annotations

from collections import Counter
import math
from pathlib import Path
import re
import statistics
from typing import Any

from .tex_fingerprint import build_peer_tex_fingerprint, extract_features_from_path_or_bytes

_ROUTING_TOKEN_RE = re.compile(r"[a-z][a-z0-9-]{2,}")

# Personal-voice / discretionary style features (never overrides hard venue rules!)
_COAUTHOR_VOICE_FEATURES = {
    "f04_abs_words",
    "f05_intro_paragraph_headings",
    "f09_intro_question_marks",
    "f12_intro_contrib_items",
    "f16_body_narrative_lists_excl_contrib",
    "f17_body_inline_enum_para_frac",
    "f22_headings_colon_or_question_non_exp",
    "f23_body_paragraph_len_cv",
}


def _tokenize_routing(text: str) -> Counter:
    return Counter(_ROUTING_TOKEN_RE.findall(text.lower()))


def analyze_topical_routing_channels(
    title: str,
    abstract: str,
    keywords: list[str],
    cited_titles: list[str],
    area_exemplars: dict[str, list[str]],
) -> dict[str, Any]:
    """Compare Title+Abstract, Keywords, and Bibliography topical channels against >=2 candidate areas."""
    if len(area_exemplars) < 2 or any(len(docs) < 2 for docs in area_exemplars.values()):
        raise ValueError("Provide at least 2 candidate areas, each with >=2 exemplar abstracts/titles.")

    all_docs = [_tokenize_routing(doc) for group in area_exemplars.values() for doc in group]
    df: Counter = Counter(tok for doc in all_docs for tok in doc)
    n_docs = len(all_docs)

    def _tfidf_vec(text: str) -> dict[str, float]:
        vec = {
            tok: (1.0 + math.log(cnt)) * (1.0 + math.log((1.0 + n_docs) / (1.0 + df[tok])))
            for tok, cnt in _tokenize_routing(text).items()
            if tok in df
        }
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        return {t: v / norm for t, v in vec.items()}

    area_doc_vecs: dict[str, list[dict[str, float]]] = {
        area: [_tfidf_vec(doc) for doc in docs] for area, docs in area_exemplars.items()
    }

    def _score_text(text: str) -> dict[str, float]:
        qv = _tfidf_vec(text)
        if not qv:
            return {area: 0.0 for area in area_exemplars}
        return {
            area: round(
                statistics.mean(sum(val * dv.get(tok, 0.0) for tok, val in qv.items()) for dv in dvecs),
                4,
            )
            for area, dvecs in area_doc_vecs.items()
        }

    def _top_leader(scores: dict[str, float]) -> str | None:
        ordered = sorted(scores, key=lambda k: scores[k], reverse=True)
        if len(ordered) < 2 or scores[ordered[0]] <= scores[ordered[1]] + 1e-9:
            return None
        return ordered[0]

    abs_scores = _score_text(f"{title} {abstract}")
    kw_scores = _score_text(" ".join(keywords))

    dedup_cited = list(dict.fromkeys(t.strip() for t in cited_titles if len(t.strip()) >= 8))
    bib_votes = [v for v in (_top_leader(_score_text(ct)) for ct in dedup_cited) if v is not None]
    bib_mix = (
        {area: round(bib_votes.count(area) / len(bib_votes), 3) for area in area_exemplars}
        if bib_votes
        else {area: 0.0 for area in area_exemplars}
    )

    leaders = {
        "title_abstract": _top_leader(abs_scores),
        "keywords": _top_leader(kw_scores),
        "bibliography": _top_leader(bib_mix) if bib_votes else None,
    }
    bib_loo_stable = bool(
        len(bib_votes) >= 3
        and leaders["bibliography"] is not None
        and all(
            _top_leader({a: bib_votes.count(a) - (1 if a == dropped else 0) for a in area_exemplars})
            == leaders["bibliography"]
            for dropped in set(bib_votes)
        )
    )

    non_null_leaders = [v for v in leaders.values() if v is not None]
    if None in (leaders["title_abstract"], leaders["bibliography"]) or not bib_loo_stable:
        status = "INSUFFICIENT_SIGNAL"
    elif len(set(non_null_leaders)) > 1:
        status = "CHANNEL_DISAGREEMENT_WARNING"
    else:
        status = "ALIGNED"

    advisory = (
        f"Routing split detected: Title/Abstract pulls toward `{leaders['title_abstract']}`, whereas Bibliography pulls toward "
        f"`{leaders['bibliography']}` ({bib_mix}). Under TPMS/SPECTER bibliography-weighted matching, consider balancing "
        f"foundational `{leaders['title_abstract']}` references so the paper is not routed to the wrong reviewer pool."
        if status == "CHANNEL_DISAGREEMENT_WARNING"
        else "Topical routing channels are aligned across Title/Abstract, Keywords, and Bibliography."
    )

    return {
        "schema": "pa.routing-channels/1.0",
        "status": status,
        "channel_scores": {"title_abstract": abs_scores, "keywords": kw_scores},
        "bibliography_area_mix": bib_mix,
        "channel_leaders": leaders,
        "matched_citations": len(bib_votes),
        "unique_citations_checked": len(dedup_cited),
        "bibliography_loo_stable": bib_loo_stable,
        "advisory": advisory,
    }


def build_private_coauthor_style_profile(tex_paths: list[Path]) -> dict[str, Any]:
    """Build an anonymized, SHA-256-deduplicated personal `.tex` habit prior for a collaborator's papers."""
    unique_by_sha: dict[str, Path] = {}
    for p in tex_paths:
        rec = extract_features_from_path_or_bytes(p)
        if rec.get("status") == "ok" and rec.get("flattened_sha256"):
            unique_by_sha.setdefault(str(rec["flattened_sha256"]), p)

    fp = build_peer_tex_fingerprint(list(unique_by_sha.values()), venue="COLLABORATOR_PRIOR")
    stable_voice: dict[str, Any] = {}
    for fid, info in (fp.get("features") or {}).items():
        if fid not in _COAUTHOR_VOICE_FEATURES:
            continue
        if int(info.get("k_observed", 0)) < 4 or not info.get("loo_calibrated"):
            continue
        stable_voice[fid] = {
            "role": info["role"],
            "n": info["k_observed"],
            "median": info["median"],
            "envelope": info.get("envelope"),
        }

    return {
        "schema": "pa.coauthor-voice/1.0",
        "privacy": "Aggregate structural habits only; zero author names, titles, or verbatim source fragments exported.",
        "inputs_supplied": len(tex_paths),
        "distinct_manuscripts": fp.get("k_effective", 0),
        "status": "CALIBRATED_WEAK_PRIOR" if stable_voice else "ABSTAIN_INSUFFICIENT_DISTINCT_WORKS",
        "stable_voice_descriptors": stable_voice,
    }
