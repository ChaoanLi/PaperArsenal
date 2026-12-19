"""Zero-leakage cryptographic shuffling, modality normalization, identifier stripping, and length equalization.

Assigns candidate + K peers to opaque shuffled slot IDs (Doc_01 .. Doc_{K+1}).
The true candidate slot lives ONLY inside .sealed_manifest.json, which is never
included in any subagent or evaluator task prompt.
"""
from __future__ import annotations

import hashlib
import random
import re
import secrets

YAML_FRONTMATTER_RE = re.compile(r"\A---[ \t]*\r?\n.*?\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)
AUTHOR_BLOCK_RE = re.compile(
    r"\\(?:author|affil|affiliation|address|email|thanks|institute|orcid)\s*(?:\[[^\]]*\])?\s*\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}",
    re.I | re.S,
)
ACK_ENV_RE = re.compile(
    r"\\begin\s*\{\s*(?:acknowledgments?|acknowledgements?|funding)\s*\}.*?\\end\s*\{\s*(?:acknowledgments?|acknowledgements?|funding)\s*\}",
    re.I | re.S,
)
ACK_SEC_RE = re.compile(
    r"(?:\\section\*?\s*\{\s*Acknowledg(?:e)?ments?\s*\}|^#+\s+Acknowledg(?:e)?ments?\b).*?(?=\\section|\\appendix|\\bibliography|^#+\s+|\Z)",
    re.I | re.M | re.S,
)
VENUE_STAMP_RE = re.compile(
    r"\b(?:Published\s+as\s+a\s+conference\s+paper\s+at\s+\w+|Accepted\s+(?:at|to|for\s+publication\s+in)\s+[A-Za-z0-9 &/-]+|"
    r"Under\s+review\s+as\s+a\s+conference\s+paper\s+at\s+\w+|arXiv:\d{4}\.\d{4,5}(?:v\d+)?)\b",
    re.I,
)
EMAIL_URL_RE = re.compile(
    r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+|https?://(?:www\.)?(?:github\.com|gitlab\.com|bitbucket\.org|osf\.io)/[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)?",
    re.I,
)
GRANT_ID_RE = re.compile(
    r"\b(?:DMS|IIS|CCF|CNS|ACI|MCB|IOS|DEB|EAR|AST|PHY|CHE|DMR|CBET|CMMI|ECCS|EEC|OAC|BCS|SES|R01|R21|R03|U01|K99|R00|P01|T32|F31|F32)[-\s]?\d{5,8}\b"
    r"|\b(?:Grant|Award|Contract)\s+(?:No\.?|Number|#)\s*[A-Za-z0-9-]+\b",
    re.I,
)


def _strip_tex_comments_and_preamble(text: str) -> str:
    s = YAML_FRONTMATTER_RE.sub("", text)
    lines: list[str] = []
    for line in s.splitlines():
        i = 0
        cut = len(line)
        while i < len(line):
            if line[i] == "%":
                bs = 0
                j = i - 1
                while j >= 0 and line[j] == "\\":
                    bs += 1
                    j -= 1
                if bs % 2 == 0:
                    cut = i
                    break
            i += 1
        lines.append(line[:cut])
    s = "\n".join(lines)

    # Strip LaTeX preamble before \begin{abstract} or \begin{document} so raw .tex headers never unblind candidate!
    m_abs = re.search(r"\\begin\s*\{\s*abstract\s*\}", s, re.I)
    m_doc = re.search(r"\\begin\s*\{\s*document\s*\}", s, re.I)
    if m_abs and (not m_doc or m_abs.start() < m_doc.start()):
        s = s[m_abs.start() :]
    elif m_doc:
        s = s[m_doc.end() :]
    m_end_doc = re.search(r"\\end\s*\{\s*document\s*\}", s, re.I)
    if m_end_doc:
        s = s[: m_end_doc.start()]
    return s


def _normalize_structural_markup(text: str) -> str:
    """Convert structural LaTeX/Markdown wrappers into neutral plain text while keeping math expressions intact."""
    s = text
    s = re.sub(r"\\title\s*(?:\[[^\]]*\])?\s*\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}", "", s, flags=re.S)
    s = re.sub(r"\\(?:maketitle|tableofcontents|newpage|clearpage)\b", " ", s)
    s = re.sub(r"\\bibliography(?:style)?\s*\{[^}]*\}", " ", s)
    s = re.sub(
        r"\\begin\s*\{\s*abstract\s*\}(.*?)\\end\s*\{\s*abstract\s*\}",
        lambda m: f"\nAbstract: {m.group(1).strip()}\n",
        s,
        flags=re.I | re.S,
    )
    s = re.sub(r"\\(?:sub)*section\*?\s*(?:\[[^\]]*\])?\s*\{([^{}]*)\}", r"\n\n\1\n", s)
    s = re.sub(r"\\paragraph\*?\s*\{([^{}]*)\}", r"\n\1. ", s)
    s = re.sub(
        r"\\begin\s*\{\s*(theorem|lemma|proposition|corollary|assumption|definition|remark)\*?\s*\}(?:\s*\[([^\]]*)\])?",
        lambda m: f"\n{m.group(1).capitalize()}" + (f" ({m.group(2)})" if m.group(2) else "") + ": ",
        s,
        flags=re.I,
    )
    s = re.sub(
        r"\\end\s*\{\s*(?:theorem|lemma|proposition|corollary|assumption|definition|remark)\*?\s*\}",
        "\n",
        s,
        flags=re.I,
    )
    s = re.sub(r"\\(?:emph|textbf|textit|textrm|texttt)\s*\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\(?:cite|citep|citet|citealp|citeauthor|citeyear)\*?\s*(?:\[[^\]]*\])*\s*\{[^}]*\}", "[citation]", s)
    s = re.sub(r"\\label\s*\{[^}]*\}", "", s)
    s = re.sub(r"\\(?:ref|eqref|cref|Cref|autoref)\s*\{[^}]*\}", "[ref]", s)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def scrub_identifying_markers(text: str, extra_redact_terms: list[str] | None = None) -> tuple[str, int]:
    """Strip preambles, comments, author blocks, acknowledgments, grant IDs, venue stamps, emails, and repo URLs."""
    redactions = 0
    s = text
    for pat in (AUTHOR_BLOCK_RE, ACK_ENV_RE, ACK_SEC_RE, VENUE_STAMP_RE, EMAIL_URL_RE, GRANT_ID_RE):
        s, n_sub = pat.subn("[REDACTED_BLIND]", s)
        redactions += n_sub

    s = _strip_tex_comments_and_preamble(s)
    for pat in (AUTHOR_BLOCK_RE, ACK_ENV_RE, ACK_SEC_RE, VENUE_STAMP_RE, EMAIL_URL_RE, GRANT_ID_RE):
        s, n_sub2 = pat.subn("[REDACTED_BLIND]", s)
        redactions += n_sub2

    for term in extra_redact_terms or []:
        t_clean = term.strip()
        if len(t_clean) >= 3:
            s, n_t = re.subn(rf"\b{re.escape(t_clean)}\b", "[REDACTED_AUTHOR]", s, flags=re.I)
            redactions += n_t

    s = _normalize_structural_markup(s)
    return s, redactions


def equalize_cohort_texts(raw_docs: list[tuple[str, str, str, list[str]]], max_chars_cap: int = 45000) -> list[dict]:
    """Scrub, normalize modality, and length-equalize candidate + peers so format/length never leaks identity."""
    scrubbed: list[tuple[str, str, int]] = []
    for internal_key, doc_title, raw_body, redact_terms in raw_docs:
        clean_title, n_rt = scrub_identifying_markers(doc_title, extra_redact_terms=redact_terms)
        clean_body, n_rb = scrub_identifying_markers(raw_body, extra_redact_terms=redact_terms)
        combined = f"Title: {clean_title}\n\n{clean_body}".strip()
        scrubbed.append((internal_key, combined, n_rt + n_rb))

    peer_lengths = sorted(len(txt) for key, txt, _ in scrubbed if key != "CANDIDATE" and len(txt) > 0)
    if peer_lengths:
        med_peer = peer_lengths[len(peer_lengths) // 2]
        if med_peer < 3200:
            # Abstract-modality cohort: cap candidate to 1.25x median peer abstract length so length never identifies candidate!
            budget = min(max_chars_cap, max(1600, int(med_peer * 1.25)))
        else:
            budget = min(max_chars_cap, max(4000, int(med_peer * 1.35)))
    else:
        budget = max_chars_cap

    out: list[dict] = []
    for internal_key, clean, n_red in scrubbed:
        clipped = clean[:budget].rsplit(" ", 1)[0] if len(clean) > budget and " " in clean[:budget] else clean[:budget]
        out.append(
            {
                "internal_key": internal_key,
                "blinded_text": clipped,
                "char_length": len(clipped),
                "redactions_applied": n_red,
                "content_sha256": hashlib.sha256(clipped.encode("utf-8")).hexdigest(),
            }
        )
    return out


def create_blinded_cohort(
    candidate_title: str,
    candidate_text: str,
    peers: list[dict],
    seed: int | None = None,
    candidate_sha256: str = "",
    cohort_sha256: str = "",
) -> tuple[list[dict], dict]:
    """Return (public_blinded_packets, sealed_manifest)."""
    actual_seed = secrets.randbits(32) if seed is None else int(seed)
    raw_docs: list[tuple[str, str, str, list[str]]] = [
        ("CANDIDATE", candidate_title, candidate_text, [])
    ]
    peer_meta_by_key: dict[str, dict] = {}
    for idx, p in enumerate(peers, start=1):
        pkey = f"PEER_{idx:02d}"
        p_body = p.get("comparison_text") or p.get("full_text") or p.get("abstract") or p.get("title") or ""
        p_authors = [str(a) for a in (p.get("authors") or []) if len(str(a)) >= 3]
        surnames = [a.split()[-1] for a in p_authors if a.split() and len(a.split()[-1]) >= 4]
        raw_docs.append((pkey, str(p.get("title") or ""), str(p_body), p_authors + surnames))
        peer_meta_by_key[pkey] = {
            "id": p.get("id"),
            "title": p.get("title"),
            "year": p.get("year"),
            "similarity_score": p.get("similarity_score"),
            "verified_status": p.get("verified_status"),
            "arxiv_v1_pdf_url": p.get("arxiv_v1_pdf_url"),
        }

    equalized = equalize_cohort_texts(raw_docs)
    rng = random.Random(actual_seed)
    shuffled = list(equalized)
    rng.shuffle(shuffled)

    blinded_packets: list[dict] = []
    slot_to_internal: dict[str, str] = {}
    candidate_slot = ""
    for s_idx, item in enumerate(shuffled, start=1):
        slot_id = f"Doc_{s_idx:02d}"
        slot_to_internal[slot_id] = item["internal_key"]
        if item["internal_key"] == "CANDIDATE":
            candidate_slot = slot_id
        blinded_packets.append(
            {
                "doc_id": slot_id,
                "char_length": item["char_length"],
                "content_sha256": item["content_sha256"],
                "blinded_text": item["blinded_text"],
            }
        )

    sealed = {
        "schema_version": "pa.sealed/1",
        "seed": actual_seed,
        "candidate_sha256": candidate_sha256,
        "cohort_sha256": cohort_sha256,
        "candidate_slot": candidate_slot,
        "slot_to_internal": slot_to_internal,
        "peer_metadata": peer_meta_by_key,
    }
    return blinded_packets, sealed
