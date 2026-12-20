"""Capability-aware representative paper and funded-award retrieval pipeline.

Zero paid API keys required and strict zero-outbound-candidate-leak guarantee:
- Outbound HTTP queries use ONLY static venue/program metadata (ISSN, acronym, NSF program element,
  NIH activity code + static venue topic) or an explicit user-supplied --topic flag.
  Candidate draft words are NEVER extracted into external search queries.
- Journals: Crossref REST API (/journals/{ISSN}/works) + optional OpenAlex + arXiv v1 resolution.
- Conferences: DBLP Publication API + arXiv abstract/v1 enrichment.
- Grants: NSF Award Search REST API v1 + NIH RePORTER API v2 (filtering workshops/continuations).
- Local directory: user-supplied .tex, .md, .txt, or .pdf reference peers (without leaking host paths).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import html
import json
import os
import pathlib
import re
import subprocess
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from .similarity import normalize_collab_title, rank_and_select_mmr, title_jaccard

USER_AGENT = "peer-anchor/0.2 (https://github.com/ChaoanLi/peer-anchor)"
MIN_USABLE_PEER_TEXT_CHARS = 200
NSF_NOISE_TITLE_RE = re.compile(
    r"^\s*(?:conference|workshop|symposium|summer\s+school|reu\s+site|doctoral\s+dissertation|travel|equipment)\b",
    re.I,
)


def _http_get_json(url: str, timeout: int = 20) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _http_post_json(url: str, payload: dict, timeout: int = 20) -> dict:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"User-Agent": USER_AGENT, "Content-Type": "application/json", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _strip_jats_xml(raw_abs: str) -> str:
    no_tags = re.sub(r"<[^>]+>", " ", raw_abs)
    return " ".join(html.unescape(no_tags).split())


def _reconstruct_openalex_abstract(inv_idx: dict | None) -> str:
    if not inv_idx or not isinstance(inv_idx, dict):
        return ""
    pos_map: dict[int, str] = {}
    for word, positions in inv_idx.items():
        if isinstance(positions, list):
            for p in positions:
                if isinstance(p, int):
                    pos_map[p] = word
    if not pos_map:
        return ""
    return " ".join(pos_map[k] for k in sorted(pos_map))


def _usable_peer_text_len(peer: dict) -> int:
    body = str(peer.get("comparison_text") or peer.get("full_text") or peer.get("abstract") or "").strip()
    return len(body)


def compute_cohort_sha256(peers: list[dict]) -> str:
    """Hash peer IDs, metadata, AND full evaluated comparison/full/abstract body text so frozen cohorts cannot drift."""
    canonical = []
    for p in peers:
        eval_body = str(p.get("comparison_text") or p.get("full_text") or p.get("abstract") or "").strip()
        body_sha = hashlib.sha256(eval_body.encode("utf-8", errors="replace")).hexdigest()
        canonical.append(
            {
                "id": str(p.get("id") or ""),
                "title": str(p.get("title") or ""),
                "year": p.get("year"),
                "evaluated_body_sha256": body_sha,
            }
        )
    blob = json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def fetch_journal_pool(
    venue_meta: dict,
    year_from: int,
    year_to: int,
    topic_terms: list[str] | None = None,
    max_pool: int = 180,
) -> tuple[list[dict], list[str]]:
    issn = venue_meta.get("issn")
    notes: list[str] = []
    pool: list[dict] = []
    if not issn:
        return pool, ["No ISSN configured for journal venue."]

    query_str = " ".join((topic_terms or [])[:4]).strip()
    oa_key = os.environ.get("OPENALEX_API_KEY", "").strip()
    try:
        oa_params = {
            "filter": f"primary_location.source.issn:{issn},publication_year:{year_from}-{year_to},type:article",
            "per-page": str(min(100, max_pool)),
            "select": "id,doi,title,publication_year,authorships,abstract_inverted_index,open_access,locations",
        }
        if query_str:
            oa_params["search"] = query_str
        if oa_key:
            oa_params["api_key"] = oa_key
        oa_url = "https://api.openalex.org/works?" + urllib.parse.urlencode(oa_params)
        oa_data = _http_get_json(oa_url)
        for w in oa_data.get("results", []):
            title = (w.get("title") or "").strip()
            if not title:
                continue
            authors = [
                a.get("author", {}).get("display_name", "")
                for a in (w.get("authorships") or [])
                if a.get("author", {}).get("display_name")
            ]
            arxiv_url = ""
            for loc in w.get("locations") or []:
                l_url = str(loc.get("landing_page_url") or loc.get("pdf_url") or "")
                if "arxiv.org" in l_url:
                    arxiv_url = l_url
                    break
            pool.append(
                {
                    "id": w.get("doi") or w.get("id") or title[:40],
                    "title": title,
                    "year": w.get("publication_year"),
                    "authors": authors,
                    "abstract": _reconstruct_openalex_abstract(w.get("abstract_inverted_index")),
                    "doi": w.get("doi") or "",
                    "oa_url": arxiv_url or (w.get("open_access") or {}).get("oa_url") or "",
                    "source_api": "openalex",
                    "verified_status": "published_journal_article",
                }
            )
    except Exception as exc:
        notes.append(f"OpenAlex query skipped/fell back to Crossref ({exc}).")

    if len(pool) < max_pool // 2:
        try:
            cr_params = {
                "filter": f"from-pub-date:{year_from}-01-01,until-pub-date:{year_to}-12-31,type:journal-article",
                "rows": str(min(140, max_pool)),
                "select": "DOI,title,author,abstract,published-print,published-online,URL",
            }
            if query_str:
                cr_params["query.bibliographic"] = query_str
            cr_url = (
                f"https://api.crossref.org/journals/{urllib.parse.quote(issn)}/works?"
                + urllib.parse.urlencode(cr_params)
            )
            cr_data = _http_get_json(cr_url)
            for item in (cr_data.get("message") or {}).get("items", []):
                titles = item.get("title") or []
                title = titles[0].strip() if titles else ""
                if not title or re.match(r"^(?:issue\s+information|editorial|front\s+matter|erratum|corrigendum)\b", title, re.I):
                    continue
                authors = [
                    f"{a.get('given', '')} {a.get('family', '')}".strip()
                    for a in (item.get("author") or [])
                    if a.get("family")
                ]
                pub_parts = (
                    (item.get("published-online") or item.get("published-print") or {}).get("date-parts") or [[year_to]]
                )
                yr = pub_parts[0][0] if pub_parts and pub_parts[0] else year_to
                raw_abs = _strip_jats_xml(item.get("abstract") or "")
                doi = item.get("DOI") or ""
                pool.append(
                    {
                        "id": f"https://doi.org/{doi}" if doi else title[:40],
                        "title": title,
                        "year": yr,
                        "authors": authors,
                        "abstract": raw_abs,
                        "doi": f"https://doi.org/{doi}" if doi else "",
                        "oa_url": item.get("URL") or "",
                        "source_api": "crossref",
                        "verified_status": "published_journal_article",
                    }
                )
        except Exception as exc:
            notes.append(f"Crossref query error: {exc}")

    return pool, notes


def fetch_conference_pool(venue_code: str, venue_meta: dict, year_from: int, year_to: int, topic_terms: list[str]) -> tuple[list[dict], list[str]]:
    """Fetch verified conference papers via DBLP JSON API (keyless) scoped to venue acronym and year."""
    notes: list[str] = []
    pool: list[dict] = []
    v_acr = venue_code.upper()
    query_terms = " ".join(topic_terms[:3]) if topic_terms else ""
    for yr in range(year_to, year_from - 1, -1):
        q = f"{query_terms} venue:{v_acr}: year:{yr}:".strip()
        url = "https://dblp.org/search/publ/api?" + urllib.parse.urlencode({"q": q, "h": "80", "format": "json"})
        try:
            data = _http_get_json(url)
            hits = (((data.get("result") or {}).get("hits") or {}).get("hit")) or []
            for h in hits:
                info = h.get("info") or {}
                if str(info.get("venue") or "").upper() != v_acr and v_acr not in str(info.get("venue") or "").upper():
                    continue
                title = str(info.get("title") or "").rstrip(".").strip()
                if not title:
                    continue
                raw_auth = (info.get("authors") or {}).get("author") or []
                if isinstance(raw_auth, dict):
                    raw_auth = [raw_auth]
                authors = [a.get("text", "") if isinstance(a, dict) else str(a) for a in raw_auth]
                pool.append(
                    {
                        "id": info.get("ee") or info.get("url") or title[:40],
                        "title": title,
                        "year": int(info.get("year") or yr),
                        "authors": authors,
                        "abstract": "",
                        "doi": info.get("doi") or "",
                        "oa_url": info.get("ee") or "",
                        "source_api": "dblp",
                        "verified_status": f"accepted_{v_acr}_{yr}",
                    }
                )
        except Exception as exc:
            notes.append(f"DBLP query note ({v_acr} {yr}): {exc}")
    return pool, notes


def fetch_nsf_awards_pool(venue_meta: dict, year_from: int, year_to: int, topic_terms: list[str]) -> tuple[list[dict], list[str]]:
    """Fetch recent funded NSF awards via public NSF Award Search API v1."""
    notes: list[str] = []
    pool: list[dict] = []
    params: dict[str, str] = {
        "dateStart": f"01/01/{year_from}",
        "dateEnd": f"12/31/{year_to}",
        "rpp": "25",
        "printFields": "id,title,abstractText,date,startDate,divAbbr,progEleCode,fundProgramName,pdPIName,awardeeName,fundsObligatedAmt",
    }
    if venue_meta.get("nsf_prog_ele_code"):
        params["ProgEleCode"] = str(venue_meta["nsf_prog_ele_code"])
    if topic_terms:
        params["keyword"] = " ".join(topic_terms[:3])

    seen_collab: set[str] = set()
    for offset in (1, 26, 51):
        p_page = dict(params, offset=str(offset))
        url = "https://api.nsf.gov/services/v1/awards.json?" + urllib.parse.urlencode(p_page)
        try:
            data = _http_get_json(url)
            awards = (data.get("response") or {}).get("award") or []
            if not awards:
                break
            for aw in awards:
                title = str(aw.get("title") or "").strip()
                if not title or NSF_NOISE_TITLE_RE.search(title):
                    continue
                norm_c = normalize_collab_title(title)
                if norm_c in seen_collab:
                    continue
                seen_collab.add(norm_c)
                dt_str = str(aw.get("date") or aw.get("startDate") or "")
                yr_m = re.search(r"(20\d{2})", dt_str)
                yr = int(yr_m.group(1)) if yr_m else year_to
                pi = str(aw.get("pdPIName") or "").strip()
                pool.append(
                    {
                        "id": f"NSF-{aw.get('id')}",
                        "title": title,
                        "year": yr,
                        "authors": [pi] if pi else [],
                        "institution": aw.get("awardeeName") or "",
                        "amount_usd": aw.get("fundsObligatedAmt") or "",
                        "program_name": aw.get("fundProgramName") or "",
                        "abstract": " ".join(str(aw.get("abstractText") or "").split()),
                        "oa_url": f"https://www.nsf.gov/awardsearch/showAward?AWD_ID={aw.get('id')}",
                        "source_api": "nsf_awards_v1",
                        "verified_status": "funded_nsf_award",
                    }
                )
            if len(awards) < 25:
                break
        except Exception as exc:
            notes.append(f"NSF API query note (offset={offset}): {exc}")
            break
    return pool, notes


def fetch_nih_awards_pool(venue_meta: dict, year_from: int, year_to: int, topic_terms: list[str]) -> tuple[list[dict], list[str]]:
    """Fetch recent funded NIH R01/R21 grants via NIH RePORTER API v2, deduplicated by core_project_num."""
    notes: list[str] = []
    pool: list[dict] = []
    fys = list(range(year_from, min(year_to, dt.datetime.now().year) + 1))
    criteria: dict = {
        "fiscal_years": fys,
        "activity_codes": venue_meta.get("nih_activity_codes", ["R01"]),
    }
    if venue_meta.get("nih_agencies"):
        criteria["agencies"] = venue_meta["nih_agencies"]
    if topic_terms:
        criteria["advanced_text_search"] = {
            "operator": "and",
            "search_field": "projecttitle,terms,abstracttext",
            "search_text": " ".join(topic_terms[:4]),
        }
    payload = {
        "criteria": criteria,
        "offset": 0,
        "limit": 80,
        "include_fields": [
            "ProjectNum",
            "CoreProjectNum",
            "FiscalYear",
            "ProjectTitle",
            "AbstractText",
            "AwardAmount",
            "PrincipalInvestigators",
            "Organization",
        ],
    }
    seen_core: set[str] = set()
    try:
        data = _http_post_json("https://api.reporter.nih.gov/v2/projects/search", payload)
        for pr in data.get("results") or []:
            core_num = str(pr.get("core_project_num") or pr.get("CoreProjectNum") or pr.get("project_num") or pr.get("ProjectNum") or "").strip()
            title = str(pr.get("project_title") or pr.get("ProjectTitle") or "").strip()
            if not title or (core_num and core_num in seen_core):
                continue
            if core_num:
                seen_core.add(core_num)
            pis_raw = pr.get("principal_investigators") or pr.get("PrincipalInvestigators") or []
            pis = [p.get("full_name") or p.get("FullName") or "" for p in pis_raw if isinstance(p, dict)]
            abs_txt = " ".join(str(pr.get("abstract_text") or pr.get("AbstractText") or "").split())
            pool.append(
                {
                    "id": f"NIH-{core_num or title[:24]}",
                    "title": title,
                    "year": pr.get("fiscal_year") or pr.get("FiscalYear") or year_to,
                    "authors": [x for x in pis if x],
                    "amount_usd": pr.get("award_amount") or pr.get("AwardAmount") or "",
                    "abstract": abs_txt,
                    "oa_url": "",
                    "source_api": "nih_reporter_v2",
                    "verified_status": "funded_nih_project",
                }
            )
    except Exception as exc:
        notes.append(f"NIH RePORTER query note: {exc}")
    return pool, notes


def enrich_selected_peers_with_arxiv_v1(peers: list[dict], polite_sleep_sec: float = 1.0, max_queries: int = 18) -> None:
    """Resolve journal/conference peers to arXiv preprints (populating missing abstracts and v1 URLs)."""
    ns = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
    queried = 0
    for peer in peers:
        if peer.get("source_api") in {"nsf_awards_v1", "nih_reporter_v2", "local_file"}:
            continue
        existing_oa = str(peer.get("oa_url") or "")
        m_existing = re.search(r"arxiv\.org/(?:abs|pdf)/([0-9]{4}\.[0-9]{4,5})", existing_oa)
        if m_existing and _usable_peer_text_len(peer) >= MIN_USABLE_PEER_TEXT_CHARS:
            aid = m_existing.group(1)
            peer["arxiv_id"] = aid
            peer["arxiv_v1_pdf_url"] = f"https://arxiv.org/pdf/{aid}v1.pdf"
            peer["arxiv_v1_eprint_url"] = f"https://arxiv.org/e-print/{aid}v1"
            continue

        if queried >= max_queries:
            break
        clean_t = re.sub(r"[^A-Za-z0-9 ]+", " ", peer.get("title", "")).strip()
        if not clean_t:
            continue
        if queried > 0 and polite_sleep_sec > 0:
            time.sleep(polite_sleep_sec)
        queried += 1
        q_url = "https://export.arxiv.org/api/query?" + urllib.parse.urlencode(
            {"search_query": f'ti:"{clean_t[:90]}"', "start": "0", "max_results": "3"}
        )
        try:
            req = urllib.request.Request(q_url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=15) as resp:
                xml_bytes = resp.read()
            root = ET.fromstring(xml_bytes)
            for entry in root.findall("atom:entry", ns):
                e_title = " ".join((entry.findtext("atom:title", "", ns) or "").split())
                if title_jaccard(peer["title"], e_title) < 0.82:
                    continue
                e_id_url = entry.findtext("atom:id", "", ns) or ""
                m_aid = re.search(r"arxiv\.org/abs/([0-9]{4}\.[0-9]{4,5})", e_id_url)
                if m_aid:
                    aid = m_aid.group(1)
                    peer["arxiv_id"] = aid
                    peer["arxiv_v1_pdf_url"] = f"https://arxiv.org/pdf/{aid}v1.pdf"
                    peer["arxiv_v1_eprint_url"] = f"https://arxiv.org/e-print/{aid}v1"
                    if _usable_peer_text_len(peer) < MIN_USABLE_PEER_TEXT_CHARS:
                        peer["abstract"] = " ".join((entry.findtext("atom:summary", "", ns) or "").split())
                    break
        except Exception:
            continue


def download_peer_arxiv_tex_sources(
    peers: list[dict],
    tex_out_dir: pathlib.Path,
    prefer_v1: bool = False,
    polite_sleep_sec: float = 3.0,
    max_downloads: int = 12,
    opener=None,
) -> list[pathlib.Path]:
    """Download & cache arXiv `.tex` e-print bundles for matched peers (reusing cached files on frozen revisions)."""
    tex_out_dir.mkdir(parents=True, exist_ok=True)
    saved: list[pathlib.Path] = []
    downloaded = 0
    fetch_fn = opener or urllib.request.urlopen

    for peer in peers:
        aid = str(peer.get("arxiv_id") or "").strip()
        if not aid:
            m_oa = re.search(r"arxiv\.org/(?:abs|pdf|e-print)/([0-9]{4}\.[0-9]{4,5})", str(peer.get("oa_url") or ""))
            if m_oa:
                aid = m_oa.group(1)
                peer["arxiv_id"] = aid
        if not aid:
            continue

        tag = f"{aid}v1" if prefer_v1 else aid
        safe_tag = re.sub(r"[^A-Za-z0-9._-]+", "_", tag)
        dest = tex_out_dir / f"{safe_tag}.gz"
        if dest.is_file() and dest.stat().st_size > 128:
            peer["local_tex_bundle"] = dest.name
            saved.append(dest)
            continue

        if downloaded >= max_downloads:
            continue
        if downloaded > 0 and polite_sleep_sec > 0:
            time.sleep(polite_sleep_sec)

        eprint_url = f"https://arxiv.org/e-print/{tag}"
        try:
            req = urllib.request.Request(eprint_url, headers={"User-Agent": USER_AGENT})
            with fetch_fn(req, timeout=25) as resp:
                raw = resp.read(60 * 1024 * 1024 + 1)
            if len(raw) > 60 * 1024 * 1024 or raw[:5] == b"%PDF-" or raw[:256].lstrip().lower().startswith((b"<!doctype html", b"<html")):
                continue
            dest.write_bytes(raw)
            peer["local_tex_bundle"] = dest.name
            saved.append(dest)
            downloaded += 1
        except Exception:
            continue
    return saved


def read_local_manuscript_text(path: pathlib.Path) -> str:
    ext = path.suffix.lower()
    if ext in {".tex", ".ltx", ".md", ".qmd", ".rmd", ".txt"}:
        return path.read_text(encoding="utf-8", errors="replace")
    if ext == ".pdf":
        try:
            proc = subprocess.run(
                ["pdftotext", str(path), "-"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20,
            )
            if proc.returncode == 0 and len(proc.stdout.strip()) >= 100:
                return proc.stdout
        except Exception:
            pass
        raw_b = path.read_bytes()
        chunks = re.findall(rb"[\x20-\x7e]{5,}", raw_b)
        return " ".join(c.decode("latin1") for c in chunks[:5000])
    raise ValueError(f"Unsupported file format {ext!r} for {path}.")


def load_local_peer_directory(local_dir: pathlib.Path, venue_code: str) -> list[dict]:
    pool: list[dict] = []
    for fp in sorted(local_dir.iterdir()):
        if not fp.is_file() or fp.suffix.lower() not in {".tex", ".ltx", ".md", ".txt", ".pdf"}:
            continue
        txt = read_local_manuscript_text(fp)
        first_nonempty = next((ln.strip() for ln in txt.splitlines() if len(ln.strip()) > 6), fp.stem)
        m_t = re.search(r"\\title\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}", txt)
        title = m_t.group(1).strip() if m_t else first_nonempty[:140]
        pool.append(
            {
                "id": f"local:{fp.name}",
                "title": title,
                "year": None,
                "authors": [],
                "abstract": txt[:3500],
                "comparison_text": txt[:45000],
                "source_filename": fp.name,
                "source_api": "local_file",
                "verified_status": f"user_supplied_{venue_code}",
            }
        )
    return pool


def build_matched_cohort(
    candidate_path: pathlib.Path,
    venue_code: str,
    venue_meta: dict,
    k: int = 10,
    year_from: int = 2024,
    year_to: int = 2026,
    topic_override: str | None = None,
    local_dir: pathlib.Path | None = None,
    resolve_arxiv: bool = True,
    freeze_from: pathlib.Path | None = None,
) -> dict:
    cand_bytes = candidate_path.read_bytes()
    cand_sha256 = hashlib.sha256(cand_bytes).hexdigest()
    cand_text = read_local_manuscript_text(candidate_path)
    m_title = re.search(r"\\title\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}", cand_text) or re.search(r"^#\s+(.+)$", cand_text, re.M)
    cand_title = m_title.group(1).strip() if m_title else candidate_path.stem

    if freeze_from is not None:
        frozen = json.loads(freeze_from.read_text(encoding="utf-8"))
        if frozen.get("venue_code") != venue_code:
            raise ValueError("A frozen cohort must match the target venue or program.")
        frozen_peers = list(frozen.get("peers") or [])
        c_sha = frozen.get("cohort_sha256") or compute_cohort_sha256(frozen_peers)
        return {
            "schema_version": "pa.cohort/1",
            "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "venue_code": frozen.get("venue_code", venue_code),
            "venue_name": frozen.get("venue_name", venue_meta.get("name", venue_code)),
            "venue_kind": frozen.get("venue_kind", venue_meta.get("kind", "journal")),
            "tier_mode": frozen.get("tier_mode", "D" if len(frozen_peers) < 6 else venue_meta.get("tier_mode", "A")),
            "candidate_path": candidate_path.name,
            "candidate_sha256": cand_sha256,
            "candidate_title": cand_title,
            "cohort_sha256": c_sha,
            "frozen_from": freeze_from.name,
            "year_window": frozen.get("year_window", [year_from, year_to]),
            "requested_k": frozen.get("requested_k", k),
            "eligible_pool_size": frozen.get("eligible_pool_size", len(frozen_peers)),
            "selected_k": len(frozen_peers),
            "arxiv_v1_resolved_count": sum(1 for p in frozen_peers if p.get("arxiv_v1_pdf_url")),
            "accessible_full_text_or_v1_count": sum(
                1 for p in frozen_peers if p.get("comparison_text") or p.get("full_text") or p.get("arxiv_v1_pdf_url")
            ),
            "privacy_guarantee": "Frozen peer cohort reused locally with zero external network calls.",
            "notes": [f"Reused frozen peer cohort ({len(frozen_peers)} peers, sha256={c_sha[:12]}...)."],
            "peers": frozen_peers,
        }

    # ZERO OUTBOUND CANDIDATE LEAK: Never derive external search keywords from cand_text!
    static_topic = str(venue_meta.get("default_topic_query") or "").strip()
    raw_topic_source = topic_override.strip() if (topic_override and topic_override.strip()) else static_topic
    topic_terms = [t.strip() for t in raw_topic_source.split() if t.strip()]

    notes: list[str] = []
    pool: list[dict] = []
    if local_dir is not None:
        pool.extend(load_local_peer_directory(local_dir, venue_code))

    kind = venue_meta.get("kind", "journal")
    if len(pool) < k:
        if kind == "journal":
            api_pool, api_notes = fetch_journal_pool(venue_meta, year_from, year_to, topic_terms=topic_terms)
        elif kind == "conference":
            api_pool, api_notes = fetch_conference_pool(venue_code, venue_meta, year_from, year_to, topic_terms)
        elif kind == "grant":
            if venue_meta.get("funder") == "NIH":
                api_pool, api_notes = fetch_nih_awards_pool(venue_meta, year_from, year_to, topic_terms)
            else:
                api_pool, api_notes = fetch_nsf_awards_pool(venue_meta, year_from, year_to, topic_terms)
        else:
            api_pool, api_notes = [], [f"Unknown venue kind {kind!r}"]
        pool.extend(api_pool)
        notes.extend(api_notes)

    # Local query text can gently incorporate venue section focus (e.g. JASA-TM vs. JASA-ACS) strictly offline
    section_boost = " ".join(venue_meta.get("section_boost_terms") or [])
    local_query_text = f"{cand_text}\n{section_boost}" if section_boost else cand_text

    # Pre-enrich top title-ranked journal/conference candidates that lack abstracts via arXiv before filtering
    if resolve_arxiv and kind in {"journal", "conference"} and pool:
        usable_now = sum(1 for p in pool if _usable_peer_text_len(p) >= MIN_USABLE_PEER_TEXT_CHARS)
        if usable_now < max(k, 8):
            pre_candidates = rank_and_select_mmr(cand_title, local_query_text, pool, k=min(len(pool), max(k * 2, 16)))
            missing_abs = [p for p in pre_candidates if _usable_peer_text_len(p) < MIN_USABLE_PEER_TEXT_CHARS]
            if missing_abs:
                enrich_selected_peers_with_arxiv_v1(missing_abs, max_queries=min(16, len(missing_abs)))

    usable_pool = [p for p in pool if _usable_peer_text_len(p) >= MIN_USABLE_PEER_TEXT_CHARS]
    excluded_title_only = len(pool) - len(usable_pool)
    if excluded_title_only > 0:
        notes.append(
            f"Excluded {excluded_title_only} title-only metadata entries (< {MIN_USABLE_PEER_TEXT_CHARS} chars of abstract/text) to preserve blind comparison integrity."
        )

    selected = rank_and_select_mmr(cand_title, local_query_text, usable_pool, k=k)
    if resolve_arxiv and kind in {"journal", "conference"} and selected:
        need_v1 = [p for p in selected if not p.get("arxiv_v1_pdf_url")]
        if need_v1:
            enrich_selected_peers_with_arxiv_v1(need_v1, max_queries=len(need_v1))

    arxiv_v1_count = sum(1 for p in selected if p.get("arxiv_v1_pdf_url"))
    full_text_count = sum(
        1 for p in selected if p.get("comparison_text") or p.get("full_text") or p.get("arxiv_v1_pdf_url")
    )
    if len(selected) < k:
        notes.append(
            f"Only {len(selected)} verified peers with usable abstracts/full-text matched (requested {k}); cohort was NOT padded with unverified preprints."
        )

    cohort_sha = compute_cohort_sha256(selected)
    return {
        "schema_version": "pa.cohort/1",
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "venue_code": venue_code,
        "venue_name": venue_meta.get("name", venue_code),
        "venue_kind": kind,
        "tier_mode": "D" if len(selected) < 6 else venue_meta.get("tier_mode", "A"),
        "candidate_path": candidate_path.name,
        "candidate_sha256": cand_sha256,
        "candidate_title": cand_title,
        "cohort_sha256": cohort_sha,
        "year_window": [year_from, year_to],
        "requested_k": k,
        "eligible_pool_size": len(usable_pool),
        "raw_fetched_pool_size": len(pool),
        "selected_k": len(selected),
        "arxiv_v1_resolved_count": arxiv_v1_count,
        "accessible_full_text_or_v1_count": full_text_count,
        "privacy_guarantee": (
            "Zero candidate draft words were sent externally (outbound queries used static venue/program metadata only "
            "unless explicit --topic was supplied); similarity ranking ran 100% locally."
        ),
        "notes": notes,
        "peers": selected,
    }
