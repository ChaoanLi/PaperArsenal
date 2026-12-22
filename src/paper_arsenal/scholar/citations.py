"""Scholar Engine: verbatim Claim Cards, secondary-citation trap detector, Tribe-Fit JSD, and `.bib` hygiene."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
import math
import re
from typing import Any
import urllib.parse
import urllib.request
from paper_arsenal.gates import GateResult
from paper_arsenal.scholar.vault import normalize_scholarly_text


_TEXTBOOK_COMMONSENSE_TERMS = (
    "ordinary least squares",
    "gradient descent",
    "central limit theorem",
    "triangle inequality",
    "cauchy-schwarz",
    "backpropagation",
    "chain rule",
)

_SECONDARY_CITATION_CUES = re.compile(
    r"\b(?:as shown (?:by|in)|proved (?:by|in)|established (?:by|in)|see,?\s*e\.g\.,?|adapted from)\b"
    r"|(?:\bfollowing\s+[A-Z][A-Za-z\-]+\s*(?:\(\d{4}\)|et\s+al\.))",
    flags=re.IGNORECASE,
)

_PROTECTED_ACRONYMS = (
    "Bayesian",
    "Gaussian",
    "Markov",
    "Monte Carlo",
    "Laplace",
    "Poisson",
    "Hilbert",
    "Banach",
    "Wasserstein",
    "Fourier",
    "Boolean",
    "LLM",
    "LLMs",
    "GPU",
    "RKHS",
    "MCMC",
    "PAC",
    "Neyman",
    "Pearson",
)

_PACKAGE_TO_CITATION_HINT = {
    "torch": "Paszke et al. (PyTorch)",
    "scikit-learn": "Pedregosa et al. (scikit-learn)",
    "sklearn": "Pedregosa et al. (scikit-learn)",
    "jax": "Bradbury et al. (JAX)",
    "scipy": "Virtanen et al. (SciPy)",
    "numpy": "Harris et al. (NumPy)",
    "optuna": "Akiba et al. (Optuna)",
    "highspy": "Huangfu & Hall (HiGHS)",
    "cvxpy": "Diamond & Boyd (CVXPY)",
    "statsmodels": "Seabold & Perktold (statsmodels)",
    "lightgbm": "Ke et al. (LightGBM)",
    "xgboost": "Chen & Guestrin (XGBoost)",
    "transformers": "Wolf et al. (HuggingFace Transformers)",
    "vllm": "Kwon et al. (vLLM)",
    "glmnet": "Friedman, Hastie & Tibshirani (glmnet)",
    "grf": "Athey, Tibshirani & Wager (Generalized Random Forests)",
}

_DATASET_AND_METHOD_ATTRIBUTIONS = {
    "imagenet": "Deng et al. (2009, ImageNet)",
    "cifar-10": "Krizhevsky (2009, CIFAR)",
    "cifar-100": "Krizhevsky (2009, CIFAR)",
    "mimic-iv": "Johnson et al. (MIMIC-IV)",
    "librispeech": "Panayotov et al. (2015, LibriSpeech)",
    "wikitext": "Merity et al. (WikiText)",
    "lasso": "Tibshirani (1996, Lasso)",
    "adamw": "Loshchilov & Hutter (2019, AdamW)",
    "lora": "Hu et al. (2022, LoRA)",
}

_JOURNAL_FULL_TO_ISO4: dict[str, str] = {
    "Annals of Statistics": "Ann. Statist.",
    "The Annals of Statistics": "Ann. Statist.",
    "Annals of Applied Statistics": "Ann. Appl. Stat.",
    "Journal of the American Statistical Association": "J. Amer. Statist. Assoc.",
    "Journal of the Royal Statistical Society: Series B (Statistical Methodology)": "J. R. Stat. Soc. Ser. B. Stat. Methodol.",
    "Journal of the Royal Statistical Society Series B": "J. R. Stat. Soc. Ser. B. Stat. Methodol.",
    "Biometrika": "Biometrika",
    "Bernoulli": "Bernoulli",
    "Technometrics": "Technometrics",
    "Journal of Machine Learning Research": "J. Mach. Learn. Res.",
    "Management Science": "Manage. Sci.",
    "Operations Research": "Oper. Res.",
    "Manufacturing & Service Operations Management": "Manuf. Serv. Oper. Manag.",
    "SIAM/ASA Journal on Uncertainty Quantification": "SIAM/ASA J. Uncertain. Quantif.",
    "SIAM Journal on Optimization": "SIAM J. Optim.",
    "Econometrica": "Econometrica",
}
_ISO4_TO_JOURNAL_FULL: dict[str, str] = {
    v.lower(): k for k, v in _JOURNAL_FULL_TO_ISO4.items() if not k.startswith("The ")
}

_VENUE_TRIBE_PROFILES: dict[str, dict[str, float]] = {
    "jasa": {"stats": 0.62, "ml": 0.18, "domain_or_econ": 0.20},
    "aos": {"stats": 0.78, "ml": 0.15, "domain_or_econ": 0.07},
    "icml": {"stats": 0.15, "ml": 0.78, "domain_or_econ": 0.07},
    "neurips": {"stats": 0.15, "ml": 0.78, "domain_or_econ": 0.07},
    "cvpr": {"stats": 0.04, "ml": 0.90, "domain_or_econ": 0.06},
    "management-science": {"stats": 0.18, "ml": 0.17, "domain_or_econ": 0.65},
    "operations-research": {"stats": 0.20, "ml": 0.15, "domain_or_econ": 0.65},
}


@dataclass
class ClaimCard:
    cite_key: str
    source_sha256: str
    locator: str  # e.g. "Theorem 3.2, p. 7"
    verbatim_quote: str
    verified: bool
    is_secondary_citation: bool
    message: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _normalize_ws(text: str) -> str:
    return normalize_scholarly_text(text).lower()


def verify_claim_against_source(
    cite_key: str,
    source_full_text: str,
    verbatim_quote: str,
    locator: str,
    max_quote_words: int = 40,
) -> ClaimCard:
    """Verify that `verbatim_quote` (<=40 words) exists verbatim inside the cited paper's full text."""
    source_sha = hashlib.sha256(source_full_text.encode("utf-8")).hexdigest()
    words = verbatim_quote.strip().split()
    if not words:
        return ClaimCard(cite_key, source_sha, locator, verbatim_quote, False, False, "Empty verbatim quote.")
    if len(words) > max_quote_words:
        return ClaimCard(
            cite_key,
            source_sha,
            locator,
            verbatim_quote,
            False,
            False,
            f"Quote exceeds {max_quote_words}-word fair-use/precision cap ({len(words)} words).",
        )

    norm_src = _normalize_ws(source_full_text)
    norm_quote = _normalize_ws(verbatim_quote)
    match_pos = norm_src.find(norm_quote)
    if match_pos == -1:
        return ClaimCard(
            cite_key,
            source_sha,
            locator,
            verbatim_quote,
            False,
            False,
            "BLOCKED: Verbatim quote NOT found in source full text ('real paper, fake claim' guard triggered)!",
        )

    # Verify explicit theorem/lemma/section or page-marker locators against source context when source carries markers!
    loc_norm = _normalize_ws(locator)
    thm_loc_m = re.match(r"^(?:theorem|lemma|proposition|corollary|definition|assumption|section)\s+[0-9a-z.]+", loc_norm)
    page_loc_m = re.match(r"^p(?:age|\.)?\s*([0-9]+)\b", loc_norm)
    win = norm_src[max(0, match_pos - 2500) : min(len(norm_src), match_pos + len(norm_quote) + 2500)]
    if thm_loc_m:
        expected_tok = thm_loc_m.group(0)
        has_any_thm_markers = bool(re.search(r"\b(?:theorem|lemma|proposition|corollary|section)\s+[0-9]", norm_src))
        if has_any_thm_markers and expected_tok not in win:
            return ClaimCard(
                cite_key,
                source_sha,
                locator,
                verbatim_quote,
                False,
                False,
                f"BLOCKED: Quote exists, but locator `{locator}` was not found near matched passage!",
            )
    elif page_loc_m:
        pg_num = page_loc_m.group(1)
        source_has_page_markers = bool(re.search(r"(?:^|\s)(?:page\s+\d+|p\.?\s*\d+\b|\[\s*page\s*\d+\s*\])", norm_src))
        if source_has_page_markers and not re.search(rf"(?:page\s+{re.escape(pg_num)}\b|p\.?\s*{re.escape(pg_num)}\b)", win):
            return ClaimCard(
                cite_key,
                source_sha,
                locator,
                verbatim_quote,
                False,
                False,
                f"BLOCKED: Quote exists, but page locator `{locator}` contradicts paged source markers!",
            )

    is_secondary = bool(_SECONDARY_CITATION_CUES.search(verbatim_quote))
    msg = (
        "WARNING: Matched quote appears to be a secondary citation ('as shown by / proved in...'); trace primary paper!"
        if is_secondary
        else "Verified verbatim against full text."
    )
    return ClaimCard(cite_key, source_sha, locator, verbatim_quote, True, is_secondary, msg)


def classify_bib_venue_bucket(venue_str: str) -> str | None:
    low = venue_str.strip().lower()
    if not low:
        return None
    if any(
        k in low
        for k in (
            "statistical",
            "statistics",
            "biometrika",
            "annals of",
            "bernoulli",
            "econometrica",
            "jasa",
            "jrss",
            "technometrics",
        )
    ):
        return "stats"
    if any(
        k in low
        for k in (
            "management science",
            "operations research",
            "manufacturing",
            "marketing",
            "finance",
            "informs",
            "supply chain",
            "economics",
        )
    ):
        return "domain_or_econ"
    return "ml"


def _parse_bibtex_entries(bib_text: str) -> list[dict[str, str]]:
    """Brace-balanced BibTeX parser supporting nested braces, `@` inside URLs/emails, and bare integer years."""
    entries: list[dict[str, str]] = []
    idx = 0
    n = len(bib_text)
    while idx < n:
        at_pos = bib_text.find("@", idx)
        if at_pos == -1:
            break
        m = re.match(r"@(\w+)\s*\{", bib_text[at_pos:])
        if not m:
            idx = at_pos + 1
            continue
        etype = m.group(1).lower()
        brace_start = at_pos + m.end() - 1
        depth = 0
        pos = brace_start
        while pos < n:
            if bib_text[pos] == "{":
                depth += 1
            elif bib_text[pos] == "}":
                depth -= 1
                if depth == 0:
                    break
            pos += 1
        inner = bib_text[brace_start + 1 : pos]
        idx = pos + 1
        if etype in ("comment", "preamble", "string") or "," not in inner:
            continue
        key, body = inner.split(",", 1)
        fields: dict[str, str] = {"type": etype, "key": key.strip()}
        for fm in re.finditer(r"(\w+)\s*=\s*(?:\{((?:[^{}]|\{[^{}]*\})*)\}|\"([^\"]*)\"|([0-9]{4}))", body):
            f_name = fm.group(1).lower()
            f_val = fm.group(2) if fm.group(2) is not None else (fm.group(3) if fm.group(3) is not None else fm.group(4))
            fields[f_name] = " ".join((f_val or "").split())
        entries.append(fields)
    return entries


parse_bibtex_entries = _parse_bibtex_entries


def _js_divergence(p: dict[str, float], q: dict[str, float]) -> float:
    keys = sorted(set(p) | set(q))
    m = {k: 0.5 * (p.get(k, 0.0) + q.get(k, 0.0)) for k in keys}

    def _kl(a: dict[str, float]) -> float:
        s = 0.0
        for k in keys:
            ak = a.get(k, 0.0)
            if ak > 1e-12:
                s += ak * math.log2(ak / max(m[k], 1e-12))
        return s

    return 0.5 * (_kl(p) + _kl(q))


def audit_bibliography_hygiene(
    tex_text: str,
    bib_text: str,
    target_venue: str = "jasa",
    dependency_files_text: str = "",
) -> dict[str, Any]:
    """Audit antique commonsense citations, missing software attribution, `.bib` defects, and Tribe-Fit JSD."""
    entries = _parse_bibtex_entries(bib_text)

    truncated_authors: list[str] = []
    duplicate_dois: list[str] = []
    seen_dois: dict[str, str] = {}
    old_keys: set[str] = set()
    bucket_counts = {"stats": 0, "ml": 0, "domain_or_econ": 0}

    for e in entries:
        k = e["key"]
        auth = e.get("author", "")
        if "and others" in auth.lower() or "et al" in auth.lower():
            truncated_authors.append(k)
        doi = e.get("doi", "").lower().strip()
        if doi:
            if doi in seen_dois:
                duplicate_dois.append(f"{k} == {seen_dois[doi]} ({doi})")
            else:
                seen_dois[doi] = k
        yr_str = e.get("year", "")
        if len(yr_str) >= 4 and yr_str[:4].isdigit() and int(yr_str[:4]) < 1965:
            old_keys.add(k)
        v_name = e.get("journal", "") or e.get("booktitle", "")
        bkt = classify_bib_venue_bucket(v_name)
        if bkt is not None:
            bucket_counts[bkt] += 1

    antique_padding_warnings: list[str] = []
    for sent in re.split(r"[.\n]", tex_text):
        s_low = sent.lower()
        if any(term in s_low for term in _TEXTBOOK_COMMONSENSE_TERMS):
            cited = re.findall(r"\\cite[a-zA-Z]*\{([^}]+)\}", sent)
            for group in cited:
                for ck in (c.strip() for c in group.split(",")):
                    if ck in old_keys:
                        antique_padding_warnings.append(
                            f"Antique citation `{ck}` attached to textbook commonsense in: {' '.join(sent.split())[:100]}"
                        )

    missing_dep_citations: list[str] = []
    bib_low = bib_text.lower()
    dep_low = dependency_files_text.lower()
    for pkg, hint in _PACKAGE_TO_CITATION_HINT.items():
        if re.search(rf"\b{re.escape(pkg)}\b", dep_low):
            token = pkg.split("-")[0]
            if token not in bib_low and hint.split()[0].lower() not in bib_low:
                missing_dep_citations.append(f"{pkg} -> recommend citing {hint}")
    combined_scan = (tex_text + "\n" + dependency_files_text).lower()
    for ds_or_alg, hint in _DATASET_AND_METHOD_ATTRIBUTIONS.items():
        if re.search(rf"\b{re.escape(ds_or_alg)}\b", combined_scan):
            author_lead = hint.split()[0].lower().rstrip(",")
            if ds_or_alg.split("-")[0] not in bib_low and author_lead not in bib_low:
                missing_dep_citations.append(f"{ds_or_alg} -> recommend citing {hint}")

    venue_slug = re.sub(r"[^a-z0-9]+", "-", target_venue.strip().lower()).strip("-")
    classified_total = sum(bucket_counts.values())
    obs_dist = {k: (v / classified_total if classified_total > 0 else 0.0) for k, v in bucket_counts.items()}
    target_dist = _VENUE_TRIBE_PROFILES.get(venue_slug, _VENUE_TRIBE_PROFILES["jasa"])
    jsd = _js_divergence(obs_dist, target_dist) if classified_total > 0 else 0.0

    # 4. Detect syntactic `\citep` / bracket-as-noun amateur tells and antagonistic Reviewer-2 citation insults
    cite_grammar_errors: list[str] = []
    for bad_m in re.finditer(r"\b(?:by|in|from|following)\s+\\citep(?:\[[^\]]*\])*\{([^}]+)\}", tex_text, flags=re.IGNORECASE):
        cite_grammar_errors.append(f"Syntactic citation tell `{bad_m.group(0)}` -> use `\\citet{{...}}` when author is grammatical object.")

    antagonistic_warnings: list[str] = []
    hostile_re = re.compile(
        r"\b(?:fails?\s+to|suffers?\s+from|completely\s+ignores?|incapable\s+of|fundamentally\s+flawed|flawed|"
        r"naively|(?<!\baye)naive(?!\s+bayes|\s+baseline|\s+plug[- ]in))\b",
        re.I,
    )
    cite_any_re = re.compile(r"\\(?:cite[A-Za-z*]*|parencite|textcite)\s*(?:\[[^\]]*\]\s*)*\{([^{}]+)\}")
    for sent_m in re.finditer(r"[^.!?\n]{15,450}[.!?]", tex_text):
        s_txt = sent_m.group(0)
        if cite_any_re.search(s_txt) and hostile_re.search(s_txt):
            antagonistic_warnings.append(" ".join(s_txt.split())[:140])

    return {
        "entry_count": len(entries),
        "classified_venue_entries": classified_total,
        "truncated_authors": truncated_authors,
        "duplicate_dois": duplicate_dois,
        "antique_padding_warnings": antique_padding_warnings,
        "missing_software_citations": missing_dep_citations,
        "citation_grammar_errors": cite_grammar_errors,
        "antagonistic_citation_warnings": antagonistic_warnings,
        "observed_tribe_distribution": {k: round(v, 3) for k, v in obs_dist.items()},
        "target_tribe_distribution": target_dist,
        "tribe_js_divergence": round(jsd, 4),
        "tribe_fit_ok": jsd <= 0.22,
        "tribe_metric_advisory_only": True,  # Anti-Goodhart: diagnostic for critics/PI, NEVER a binary writer quota!
    }


def upgrade_arxiv_claim_to_published(
    prior_card: ClaimCard,
    published_full_text: str | None,
    new_locator: str = "",
) -> dict[str, Any]:
    """`rebiber`-style arXiv -> published upgrade rule: invalidate both quote & locator until re-verified in published text!"""
    if not published_full_text:
        return {
            "cite_key": prior_card.cite_key,
            "status": "STALE_NEEDS_REVERIFY",
            "verified": False,
            "locator_invalidated": True,
            "reason": "Upgraded from arXiv to published venue, but published full text has not been re-verified yet.",
        }
    rechecked = verify_claim_against_source(
        cite_key=prior_card.cite_key,
        source_full_text=published_full_text,
        verbatim_quote=prior_card.verbatim_quote,
        locator=new_locator or f"{prior_card.locator} [VERIFY_PUBLISHED_LOCATOR]",
    )
    if not rechecked.verified:
        return {
            "cite_key": prior_card.cite_key,
            "status": "INVALIDATED_BY_PUBLISHED_DIFF",
            "verified": False,
            "locator_invalidated": True,
            "reason": "Verbatim passage from arXiv draft no longer matches the published version (theorem/conditions changed!).",
        }
    return {
        "cite_key": prior_card.cite_key,
        "status": "UPGRADED_AND_REVERIFIED" if new_locator else "QUOTE_OK_LOCATOR_NEEDS_CHECK",
        "verified": bool(new_locator),
        "card": rechecked.to_dict(),
    }


def sync_claim_card_to_zotero(
    card: ClaimCard,
    zotero_item_key: str,
    library_id: str = "",
    library_type: str = "user",
    api_key: str = "",
) -> GateResult:
    """Write verified ClaimCard quote + locator into Zotero item note via `pyzotero` (handles 412 version conflicts)."""
    if not card.verified:
        return GateResult("zotero_sync", "BLOCKED", mandatory=False, summary="Refusing to write unverified ClaimCard to Zotero.")
    if not library_id or not api_key:
        return GateResult(
            "zotero_sync",
            "UNAVAILABLE",
            mandatory=False,
            summary="Zotero credentials (`library_id` / `api_key`) not configured.",
            remediation="Configure Zotero credentials locally to enable automatic note write-back.",
        )
    try:
        from pyzotero import zotero  # type: ignore[import-not-found]
    except ImportError:
        return GateResult(
            "zotero_sync",
            "UNAVAILABLE",
            mandatory=False,
            summary="`pyzotero` package is not installed.",
            remediation="Run `pip install pyzotero`.",
        )

    try:
        zot = zotero.Zotero(library_id, library_type, api_key)
        note_html = (
            f"<p><strong>[PaperArsenal Verified Claim]</strong> ({card.locator})</p>"
            f"<blockquote>{card.verbatim_quote}</blockquote>"
            f"<p><small>SHA-256: {card.source_sha256[:16]}</small></p>"
        )
        zot.create_items([{"itemType": "note", "parentItem": zotero_item_key, "note": note_html}])
        return GateResult("zotero_sync", "PASS", mandatory=False, summary=f"Synced ClaimCard `{card.cite_key}` to Zotero `{zotero_item_key}`.")
    except Exception as exc:
        status = "BLOCKED" if "412" in str(exc) else "FAIL"
        return GateResult(
            "zotero_sync",
            status,
            mandatory=False,
            summary=f"Zotero sync error: {exc}",
            remediation="Refresh Zotero library version (`412` conflict) and retry.",
        )


def protect_bib_title_case(title: str) -> str:
    """Wrap proper nouns and statistical/ML acronyms in `{...}` so BibTeX styles never lowercase them."""
    out = title
    for word in _PROTECTED_ACRONYMS:
        w = word.strip()
        pattern = re.compile(rf"(?<!\{{)\b({re.escape(w)})\b(?!\}})", re.I)
        out = pattern.sub(f"{{{w}}}", out)
    return out


def _title_token_jaccard(a: str, b: str) -> float:
    ta = {w for w in re.findall(r"[a-z0-9]{3,}", a.lower()) if w not in {"the", "and", "for", "with", "under", "from"}}
    tb = {w for w in re.findall(r"[a-z0-9]{3,}", b.lower()) if w not in {"the", "and", "for", "with", "under", "from"}}
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / float(len(ta | tb))


def verify_bib_entries_doi_and_title(
    bib_text: str,
    metadata_registry: dict[str, dict[str, Any]] | None = None,
    online_lookup: bool = False,
    timeout: float = 8.0,
) -> GateResult:
    """Verify `.bib` DOIs and titles against Crossref/OpenAlex (or supplied registry) to block hallucinated/hijacked references."""
    entries = _parse_bibtex_entries(bib_text)
    if not entries:
        return GateResult("bib_doi_title_verify", "BLOCKED", summary="No BibTeX entries found to verify.")

    mismatches: list[str] = []
    unverified_keys: list[str] = []
    checked = 0

    for e in entries:
        key = e["key"]
        doi = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", e.get("doi", "").strip(), flags=re.I).lower()
        bib_title = re.sub(r"[{}]", "", e.get("title", "")).strip()
        bib_year_s = e.get("year", "")[:4]
        bib_year = int(bib_year_s) if bib_year_s.isdigit() else None

        ref_meta: dict[str, Any] | None = None
        if metadata_registry is not None:
            if doi:
                ref_meta = metadata_registry.get(doi)
                if ref_meta is None:
                    mismatches.append(f"`{key}`: DOI `{doi}` not found in reference registry (fabricated or invalid DOI)!")
                    continue
            else:
                ref_meta = metadata_registry.get(key)
                if ref_meta is None:
                    mismatches.append(f"`{key}`: Entry lacks DOI and is absent from reference registry (unverifiable reference)!")
                    continue
        elif online_lookup and doi:
            url = "https://api.crossref.org/works/" + urllib.parse.quote(doi)
            req = urllib.request.Request(url, headers={"User-Agent": "research-foundry/0.6 (bib verifier)"})
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    msg = json.loads(resp.read().decode("utf-8")).get("message", {})
                cr_titles = msg.get("title") or []
                issued = ((msg.get("issued") or {}).get("date-parts") or [[None]])[0][0]
                ref_meta = {"title": cr_titles[0] if cr_titles else "", "year": issued}
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    mismatches.append(f"`{key}`: Crossref returned 404 for DOI `{doi}` (nonexistent DOI)!")
                    continue
                unverified_keys.append(key)
                continue
            except Exception:
                unverified_keys.append(key)
                continue
        else:
            unverified_keys.append(key)
            continue

        if ref_meta is not None:
            checked += 1
            real_title = str(ref_meta.get("title", "")).strip()
            real_year = ref_meta.get("year")
            sim = _title_token_jaccard(bib_title, real_title)
            if sim < 0.65:
                mismatches.append(
                    f"`{key}`: DOI/title mismatch! `.bib` has {bib_title!r} vs registry {real_title!r} (Jaccard={sim:.2f})."
                )
            if bib_year is not None and isinstance(real_year, int) and abs(bib_year - real_year) > 2:
                mismatches.append(f"`{key}`: Publication year mismatch (`.bib` {bib_year} vs registry {real_year}).")

    if mismatches:
        return GateResult(
            "bib_doi_title_verify",
            "FAIL",
            summary=f"Detected {len(mismatches)} fabricated/mismatched `.bib` entry(ies)!",
            evidence={"mismatches": mismatches, "checked_count": checked},
            remediation="Replace hallucinated or hijacked DOIs with verified primary bibliographic records.",
        )
    if checked == 0 and not unverified_keys:
        return GateResult(
            "bib_doi_title_verify",
            "UNAVAILABLE",
            mandatory=True,
            summary="Online lookup disabled and no offline metadata registry supplied.",
            evidence={"checked_count": 0, "unverified_keys": []},
        )
    if checked == 0 and not online_lookup and metadata_registry is None:
        return GateResult(
            "bib_doi_title_verify",
            "UNAVAILABLE",
            mandatory=False,
            summary="Online lookup disabled and no offline metadata registry supplied.",
            evidence={"checked_count": 0, "unverified_keys": unverified_keys},
        )
    if unverified_keys:
        return GateResult(
            "bib_doi_title_verify",
            "BLOCKED",
            mandatory=True,
            summary=f"Incomplete `.bib` verification: {checked} verified, {len(unverified_keys)} unverified ({unverified_keys[:5]}).",
            evidence={"checked_count": checked, "unverified_keys": unverified_keys},
            remediation="Supply valid DOIs or verify all remaining `.bib` entries before final sign-off.",
        )
    return GateResult(
        "bib_doi_title_verify",
        "PASS",
        summary=f"Verified {checked} `.bib` entry(ies) for exact DOI and title parity.",
        evidence={"checked_count": checked, "unverified_keys": unverified_keys},
    )


def compile_venue_styled_bib(bib_text: str, journal_style: str = "full") -> dict[str, Any]:
    """Compile normalized `.bib` switching journal names (`full` vs `iso4`), protecting `{Bayesian}` case, and flagging `et al.`."""
    if journal_style not in {"full", "iso4"}:
        raise ValueError("`journal_style` must be `'full'` or `'iso4'`.")
    entries = _parse_bibtex_entries(bib_text)
    truncated: list[str] = []
    out_blocks: list[str] = []

    full_lookup = {k.lower(): (k.replace("The ", ""), v) for k, v in _JOURNAL_FULL_TO_ISO4.items()}

    for e in entries:
        etype = e["type"]
        key = e["key"]
        auth = e.get("author", "")
        if "and others" in auth.lower() or "et al" in auth.lower():
            truncated.append(key)

        fields = dict(e)
        fields.pop("type", None)
        fields.pop("key", None)
        if "title" in fields:
            fields["title"] = protect_bib_title_case(fields["title"])
        if "journal" in fields:
            j_raw = fields["journal"].strip()
            j_low = j_raw.lower()
            if journal_style == "iso4":
                if j_low in full_lookup:
                    fields["journal"] = full_lookup[j_low][1]
            else:
                if j_low in _ISO4_TO_JOURNAL_FULL:
                    fields["journal"] = _ISO4_TO_JOURNAL_FULL[j_low]
                elif j_low in full_lookup:
                    fields["journal"] = full_lookup[j_low][0]

        field_lines = [f"  {fk} = {{{fv}}}" for fk, fv in fields.items()]
        joined_fields = ",\n".join(field_lines)
        out_blocks.append(f"@{etype}{{{key},\n{joined_fields}\n}}")

    return {
        "compiled_bib": "\n\n".join(out_blocks) + ("\n" if out_blocks else ""),
        "journal_style": journal_style,
        "entry_count": len(entries),
        "truncated_author_errors": truncated,
        "clean": len(truncated) == 0,
    }


def discover_active_subtopic_reviewer_groups(
    topic: str,
    bib_text: str,
    recent_works: list[dict[str, Any]] | None = None,
    online_lookup: bool = False,
    top_k_groups: int = 12,
    timeout: float = 8.0,
) -> dict[str, Any]:
    """Discover the top 10-15 active recent (2024+) sub-topic research groups and flag likely-referee omissions in `.bib`."""
    works = list(recent_works or [])
    if not works and online_lookup and topic.strip():
        q = urllib.parse.quote(topic.strip())
        url = f"https://api.openalex.org/works?search={q}&filter=from_publication_date:2024-01-01&sort=cited_by_count:desc&per-page=35"
        req = urllib.request.Request(url, headers={"User-Agent": "research-foundry/0.6 (active group radar)"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw_res = json.loads(resp.read().decode("utf-8")).get("results", [])
            for w in raw_res:
                auths = [
                    ((a.get("author") or {}).get("display_name") or "").strip()
                    for a in (w.get("authorships") or [])
                    if ((a.get("author") or {}).get("display_name") or "").strip()
                ]
                works.append(
                    {
                        "title": w.get("title", ""),
                        "year": w.get("publication_year"),
                        "authors": auths,
                        "cited_by_count": w.get("cited_by_count", 0),
                    }
                )
        except Exception:
            works = []

    # Group by senior/last author (or lead author on single-author papers)
    group_papers: dict[str, list[dict[str, Any]]] = {}
    for w in works:
        auths = list(w.get("authors") or [])
        if not auths:
            continue
        pi_name = auths[-1]
        group_papers.setdefault(pi_name, []).append(w)

    ranked_groups = sorted(
        group_papers.items(),
        key=lambda kv: (len(kv[1]), sum(int(p.get("cited_by_count", 0)) for p in kv[1])),
        reverse=True,
    )[:top_k_groups]

    bib_low = bib_text.lower()
    represented: list[str] = []
    missing_groups: list[dict[str, Any]] = []
    for pi_name, p_list in ranked_groups:
        surname = pi_name.split(",")[0].strip().lower() if "," in pi_name else pi_name.split()[-1].strip().lower()
        rep_title = str(p_list[0].get("title", ""))
        if surname and re.search(rf"\b{re.escape(surname)}\b", bib_low):
            represented.append(pi_name)
        else:
            missing_groups.append(
                {
                    "senior_researcher": pi_name,
                    "recent_paper_count": len(p_list),
                    "representative_work": rep_title,
                    "action_rule": "Fetch full text into vault; cite respectfully if methodologically adjacent (never name-drop unread!).",
                }
            )

    return {
        "topic": topic,
        "active_groups_analyzed": len(ranked_groups),
        "represented_groups": represented,
        "missing_likely_referee_groups": missing_groups,
    }


def audit_related_work_laundry_list(tex_text: str) -> dict[str, Any]:
    """Detect paragraph-per-paper / sentence-per-paper `A did X. B did Y. Unlike them...` Related Work laundry lists."""
    clean = re.sub(r"(?<!\\)%.*", "", tex_text)
    rw_m = re.search(
        r"\\(?:section|subsection)\*?\s*\{[^{}]*(?:related\s+work|prior\s+work|literature\s+review)[^{}]*\}(.*?)(?=\\section\*?\s*\{|\\appendix\b|\Z)",
        clean,
        re.I | re.S,
    )
    scope = rw_m.group(1) if rw_m else ""
    if not scope.strip():
        return {"has_related_work_section": False, "laundry_list_detected": False, "consecutive_author_lead_count": 0}

    lead_cite_re = re.compile(r"^\s*(?:\\citet|\\textcite|[A-Z][A-Za-z\-]+\s+et\s+al\.)")
    paras = [p.strip() for p in re.split(r"\n\s*\n", scope) if len(p.split()) >= 12]
    max_para_run = 0
    cur_run = 0
    for p in paras:
        if lead_cite_re.search(p):
            cur_run += 1
            max_para_run = max(max_para_run, cur_run)
        else:
            cur_run = 0

    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", " ".join(scope.split())) if len(s.split()) >= 6]
    max_sent_run = 0
    s_run = 0
    for s in sents:
        if lead_cite_re.search(s):
            s_run += 1
            max_sent_run = max(max_sent_run, s_run)
        else:
            s_run = 0

    cliche_pivot = bool(re.search(r"\b(?:however,?\s+none\s+of\s+(?:them|these|the\s+above)|unlike\s+all\s+existing)\b", scope, re.I))
    laundry = max_para_run >= 3 or max_sent_run >= 4 or (max_sent_run >= 3 and cliche_pivot)
    return {
        "has_related_work_section": True,
        "laundry_list_detected": laundry,
        "consecutive_author_lead_paragraphs": max_para_run,
        "consecutive_author_lead_sentences": max_sent_run,
        "cliche_none_of_them_pivot": cliche_pivot,
        "recommendation": (
            "Group Related Work into 2-4 Assumption/Mechanism Schools (stating the structural boundary of each school) instead of listing `Author A did X; Author B did Y`."
            if laundry
            else "Related Work avoids author-by-author laundry listing."
        ),
    }
