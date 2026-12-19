"""Local privacy-preserving BM25 + bigram TF-IDF similarity and MMR cohort selector.

Candidate draft text never leaves the local machine: venue candidate pools are retrieved
by venue/program metadata and ranked locally with Maximal Marginal Relevance (MMR),
self-match filtering, and author-group / collaborative-project deduplication.
"""
from __future__ import annotations

import math
import re
from collections import Counter

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were", "have", "has",
    "had", "not", "but", "can", "our", "we", "use", "using", "used", "via", "into", "over",
    "under", "between", "such", "also", "more", "most", "some", "any", "all", "both", "each",
    "new", "based", "paper", "study", "method", "methods", "results", "show", "propose",
    "proposed", "approach", "analysis", "problem", "model", "models", "data",
}
TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9\-]{1,}")


def tokenize_scientific(text: str) -> list[str]:
    raw_toks = [m.group(0).lower().strip("-") for m in TOKEN_RE.finditer(text)]
    unigrams = [t for t in raw_toks if len(t) >= 2 and t not in STOPWORDS]
    bigrams = [f"{unigrams[i]}_{unigrams[i + 1]}" for i in range(len(unigrams) - 1)]
    return unigrams + bigrams


def title_jaccard(t1: str, t2: str) -> float:
    s1 = {m.group(0).lower() for m in TOKEN_RE.finditer(t1) if len(m.group(0)) >= 3}
    s2 = {m.group(0).lower() for m in TOKEN_RE.finditer(t2) if len(m.group(0)) >= 3}
    if not s1 or not s2:
        return 0.0
    return len(s1 & s2) / len(s1 | s2)


def normalize_collab_title(title: str) -> str:
    cleaned = re.sub(r"^\s*collaborative\s+research\s*:\s*", "", title, flags=re.I)
    cleaned = re.sub(r"\s+", " ", cleaned).strip().lower()
    return cleaned


def extract_domain_keywords(candidate_text: str, top_n: int = 5) -> list[str]:
    """Extract short, non-identifying domain terms when an API (e.g. NSF/NIH) requires a topic filter."""
    raw_toks = [m.group(0).lower().strip("-") for m in TOKEN_RE.finditer(candidate_text[:6000])]
    uni = [t for t in raw_toks if len(t) >= 4 and t not in STOPWORDS]
    counts = Counter(uni)
    return [w for w, _ in counts.most_common(top_n)]


def rank_and_select_mmr(
    candidate_title: str,
    candidate_text: str,
    pool: list[dict],
    k: int = 10,
    mmr_lambda: float = 0.78,
    max_per_first_author: int = 2,
) -> list[dict]:
    """Rank candidate pool locally by BM25 + TF-IDF cosine and select K diverse peers via MMR."""
    if not pool:
        return []

    # 1. Deduplicate exact/near-duplicate titles, collaborative NSF twins, and candidate self-matches
    deduped: list[dict] = []
    seen_norm_titles: list[str] = []
    for item in pool:
        it_title = str(item.get("title") or "").strip()
        if not it_title:
            continue
        if candidate_title and title_jaccard(candidate_title, it_title) >= 0.78:
            continue
        norm_t = normalize_collab_title(it_title)
        if any(title_jaccard(norm_t, prev) >= 0.85 for prev in seen_norm_titles):
            continue
        seen_norm_titles.append(norm_t)
        deduped.append(item)

    if not deduped:
        return []

    q_toks = tokenize_scientific(f"{candidate_title} {candidate_text[:12000]}")
    if not q_toks:
        return deduped[:k]

    doc_tokens: list[list[str]] = [
        tokenize_scientific(f"{d.get('title', '')} {d.get('title', '')} {d.get('abstract', '')}")
        for d in deduped
    ]
    n_docs = len(doc_tokens)
    df: Counter = Counter()
    for toks in doc_tokens:
        for ut in set(toks):
            df[ut] += 1

    idf = {term: math.log(1.0 + (n_docs - freq + 0.5) / (freq + 0.5)) for term, freq in df.items()}
    avg_dl = sum(len(t) for t in doc_tokens) / max(1, n_docs)

    def _tfidf_vec(toks: list[str]) -> dict[str, float]:
        tf = Counter(toks)
        vec = {t: (1.0 + math.log(c)) * idf.get(t, 1.0) for t, c in tf.items() if t in idf}
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        return {t: v / norm for t, v in vec.items()}

    def _cosine(v1: dict[str, float], v2: dict[str, float]) -> float:
        if len(v1) > len(v2):
            v1, v2 = v2, v1
        return sum(val * v2.get(t, 0.0) for t, val in v1.items())

    q_vec = _tfidf_vec(q_toks)
    d_vecs = [_tfidf_vec(toks) for toks in doc_tokens]

    # BM25 + cosine hybrid relevance score
    q_tf = Counter(q_toks)
    rel_scores: list[float] = []
    k1, b = 1.5, 0.75
    bm25_raw: list[float] = []
    for toks in doc_tokens:
        tf = Counter(toks)
        dl = max(1, len(toks))
        score = 0.0
        for qt, q_mult in q_tf.items():
            if qt not in tf:
                continue
            f = tf[qt]
            denom = f + k1 * (1.0 - b + b * (dl / max(1.0, avg_dl)))
            score += idf.get(qt, 0.5) * ((f * (k1 + 1.0)) / denom) * min(3, q_mult)
        bm25_raw.append(score)

    max_bm = max(bm25_raw) if bm25_raw and max(bm25_raw) > 0 else 1.0
    for idx in range(n_docs):
        cos_s = _cosine(q_vec, d_vecs[idx])
        bm_s = bm25_raw[idx] / max_bm
        rel_scores.append(0.55 * cos_s + 0.45 * bm_s)

    # Greedy MMR selection with author-group cap
    selected_indices: list[int] = []
    author_counts: Counter = Counter()
    remaining = set(range(n_docs))

    while remaining and len(selected_indices) < k:
        best_idx = -1
        best_mmr = -1e9
        for idx in remaining:
            authors = deduped[idx].get("authors") or []
            lead_author = str(authors[0]).strip().lower() if authors else ""
            if lead_author and author_counts[lead_author] >= max_per_first_author:
                continue
            max_sim_to_sel = (
                max(_cosine(d_vecs[idx], d_vecs[s_idx]) for s_idx in selected_indices)
                if selected_indices
                else 0.0
            )
            mmr_val = mmr_lambda * rel_scores[idx] - (1.0 - mmr_lambda) * max_sim_to_sel
            if mmr_val > best_mmr:
                best_mmr = mmr_val
                best_idx = idx
        if best_idx < 0:
            break
        remaining.remove(best_idx)
        selected_indices.append(best_idx)
        authors = deduped[best_idx].get("authors") or []
        if authors:
            author_counts[str(authors[0]).strip().lower()] += 1

    out: list[dict] = []
    for rank_pos, idx in enumerate(selected_indices, start=1):
        rec = dict(deduped[idx])
        rec["similarity_score"] = round(rel_scores[idx], 4)
        rec["matched_rank"] = rank_pos
        out.append(rec)
    return out
