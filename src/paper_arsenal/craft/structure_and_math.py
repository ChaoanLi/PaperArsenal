"""Macro-structure diagnostics, Supplement Proof-Path Navigator, PDF orphan-float check, and Math-Diet engine.

Addresses recurring manuscript bottlenecks observed across statistics, UQ, management science, NLP, and ML:
1. Main-body section fragmentation (e.g. excessive top-level technical sections) & missing closing synthesis;
2. Opaque 15-section `Part 1 / Part 2 / Part 3` supplements -> auto-generates a verified, label-checked
   candidate `\\section*{Supplement Roadmap and Proof Locator}` grouping proofs into <=5 reader entry points;
3. Stranded orphan float-only trailing pages in compiled two-column or journal PDFs;
4. Mathematical cognitive-load overload ("Math Diet": symbol introduction bursts, deep multi-index subscripts,
   unbridged main-body display chains, overloaded theorem statements) paired with cryptographic theorem-math
   preservation checks so prose/notation cleanup never silently alters mathematical claims.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
import re
import statistics
from typing import Any


_COMMENT_RE = re.compile(r"(?<!\\)%.*")
_TOP_SECTION_RE = re.compile(r"\\section(?P<star>\*)?\s*(?:\[[^\]]*\])?\s*\{(?P<title>[^{}]{1,180})\}")
_LABEL_RE = re.compile(r"\\label\s*\{\s*(?P<label>[A-Za-z0-9_:.-]{1,120})\s*\}")
_WORD_RE = re.compile(r"\b[A-Za-z]{2,}\b")

_CLOSING_TITLE_RE = re.compile(
    r"\b(?:conclusions?|concluding\s+remarks?|discussions?|summary(?:\s+and\s+discussion)?|closing\s+remarks?)\b",
    re.I,
)
_LIMITATIONS_TITLE_RE = re.compile(r"^\s*(?:limitations?|limitations?\s+and\s+(?:broader\s+impact|future\s+work|discussion))\s*$", re.I)
_EMPIRICAL_TITLE_RE = re.compile(
    r"\b(?:simulations?|experiments?|empirical|numerical|real[- ]data|data\s+application|case\s+stud(?:y|ies)|application|benchmark)\b",
    re.I,
)
_SIMULATION_TITLE_RE = re.compile(r"\b(?:simulations?|synthetic|monte\s+carlo)\b", re.I)
_REAL_DATA_TITLE_RE = re.compile(r"\b(?:real[- ]data|application|case\s+stud(?:y|ies)|empirical\s+study|clinical|field\s+data)\b", re.I)
_INTRO_OR_RELATED_RE = re.compile(r"\b(?:introduction|related\s+work|literature|background|preliminaries)\b", re.I)
_OPAQUE_SUPP_TITLE_RE = re.compile(
    r"^\s*(?:part\s+(?:[0-9]+|[ivx]+)|section\s+[A-Z0-9]+|appendix\s+[A-Z0-9]+|misc(?:ellaneous)?|additional\s+details?|extra\s+results?|more\s+proofs?)\s*$",
    re.I,
)

_FORMAL_ENV_RE = re.compile(
    r"\\begin\s*\{\s*(?P<env>(?:theorem|thm|lemma|lem|proposition|prop|corollary|cor|assumption|ass)\*?)\s*\}"
    r"(?:\s*\[(?P<opt>[^\]]{1,120})\])?(?P<body>.*?)\\end\s*\{\s*(?P=env)\s*\}",
    re.I | re.S,
)
_PROOF_ENV_RE = re.compile(
    r"\\begin\s*\{\s*proof\s*\}(?:\s*\[(?P<opt>[^\]]{1,160})\])?(?P<body>.*?)\\end\s*\{\s*proof\s*\}",
    re.I | re.S,
)
_ZERO_ARG_MACRO_RE = re.compile(
    r"\\(?:newcommand|providecommand|renewcommand)\*?\s*\{\s*\\(?P<name>[A-Za-z]{2,32})\s*\}\s*(?:\[\s*0\s*\])?\s*\{(?P<body>[^{}]*(?:\{[^{}]*\}[^{}]*)*)\}"
)
_DECL_MATH_OP_RE = re.compile(
    r"\\DeclareMathOperator\*?\s*\{\s*\\(?P<name>[A-Za-z]{2,32})\s*\}\s*\{(?P<body>[^{}]{1,60})\}"
)
_DISPLAY_BLOCK_RE = re.compile(
    r"(?:\\\[.*?\\\]|\$\$.*?\$\$|\\begin\s*\{\s*(?:equation|align|gather|multline|flalign|eqnarray)\*?\s*\}.*?\\end\s*\{\s*(?:equation|align|gather|multline|flalign|eqnarray)\*?\s*\})",
    re.S,
)
_INLINE_MATH_RE = re.compile(r"(?<!\\)\$(?!\$)(.+?)(?<!\\)\$|\\\((.+?)\\\)", re.S)
_GREEK_OR_SPECIAL_SYM_RE = re.compile(
    r"\\(?:alpha|beta|gamma|delta|epsilon|varepsilon|zeta|eta|theta|vartheta|iota|kappa|lambda|mu|nu|xi|"
    r"pi|varpi|rho|varrho|sigma|varsigma|tau|upsilon|phi|varphi|chi|psi|omega|"
    r"Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|Upsilon|Phi|Psi|Omega)\b"
    r"|\\(?:mathcal|mathbb|mathfrak|mathscr|mathsf|mathbf|boldsymbol)\s*\{\s*[A-Za-z0-9]+\s*\}"
    r"|\b[A-Za-z]_(?:\{[^{}]{1,24}\}|[A-Za-z0-9])"
)
_DEEP_SCRIPT_RE = re.compile(
    r"(?:_[A-Za-z0-9]|_\{[^{}]*(?:_[A-Za-z0-9{]|\^[A-Za-z0-9{]|,[^{}]*,[^{}]*)[^{}]*\})"
    r"|(?:\^[A-Za-z0-9]|\^\{[^{}]*\})\s*_(?:\{[^{}]*,[^{}]*,[^{}]*\})"
    r"|_(?:\{[^{}]*,[^{}]*,[^{}]*\})\s*(?:\^[A-Za-z0-9]|\^\{[^{}]*\})"
)
_QUANTIFIER_CUE_RE = re.compile(
    r"\b(?:for\s+all|for\s+every|for\s+any|there\s+exists?|uniformly|pointwise|almost\s+surely|in\s+probability|necessary|sufficient)\b",
    re.I,
)


def _strip_comments(tex: str) -> str:
    return "\n".join(_COMMENT_RE.sub("", ln) for ln in tex.splitlines())


def _split_main_and_appendix(clean_tex: str) -> tuple[str, str]:
    doc_m = re.search(r"\\begin\s*\{\s*document\s*\}", clean_tex, re.I)
    body = clean_tex[doc_m.end() :] if doc_m else clean_tex
    end_m = re.search(r"\\end\s*\{\s*document\s*\}", body, re.I)
    if end_m:
        body = body[: end_m.start()]

    app_m = re.search(r"\\appendix\b|\\begin\s*\{\s*appendices\s*\}", body, re.I)
    if app_m:
        main_part = body[: app_m.start()]
        app_part = body[app_m.end() :]
    else:
        main_part = body
        app_part = ""

    bib_m = re.search(r"\\bibliography\s*\{|\\begin\s*\{\s*thebibliography\s*\}|\\printbibliography\b", main_part, re.I)
    if bib_m:
        main_part = main_part[: bib_m.start()]
    return main_part, app_part


def _extract_sections(segment_tex: str) -> list[dict[str, Any]]:
    matches = list(_TOP_SECTION_RE.finditer(segment_tex))
    sections: list[dict[str, Any]] = []
    for idx, m in enumerate(matches):
        start = m.end()
        end = matches[idx + 1].start() if (idx + 1) < len(matches) else len(segment_tex)
        chunk = segment_tex[start:end]
        title = re.sub(r"\s+", " ", m.group("title")).strip()
        sections.append(
            {
                "index": idx + 1,
                "title": title,
                "starred": bool(m.group("star")),
                "word_count": len(_WORD_RE.findall(chunk)),
                "has_theorems": bool(_FORMAL_ENV_RE.search(chunk)),
                "is_empirical": bool(_EMPIRICAL_TITLE_RE.search(title)),
                "is_simulation": bool(_SIMULATION_TITLE_RE.search(title)),
                "is_real_data": bool(_REAL_DATA_TITLE_RE.search(title)),
                "labels": [lm.group("label") for lm in _LABEL_RE.finditer(chunk[:300])],
                "body": chunk,
            }
        )
    return sections


def _collect_peer_main_section_counts(peer_tex_dir: Path | None) -> list[int]:
    if peer_tex_dir is None or not peer_tex_dir.is_dir():
        return []
    from paper_arsenal.canon.tex_fingerprint import _select_main_virtual_tex, flatten_virtual_tex, load_virtual_tex_tree_from_path

    counts: list[int] = []
    seen_hashes: set[str] = set()
    entries = sorted(peer_tex_dir.iterdir())
    for item in entries:
        if item.name.startswith("."):
            continue
        if item.is_dir() or item.name.lower().endswith((".tex", ".tgz", ".tar.gz", ".gz", ".tar")):
            try:
                vtree = load_virtual_tex_tree_from_path(item)
                vfiles = vtree.get("files") or {}
                m_key = _select_main_virtual_tex(vfiles, vtree.get("preferred_main"))
                if not m_key:
                    continue
                flat = flatten_virtual_tex(vfiles, m_key)
                digest = hashlib.sha256(flat.encode("utf-8", errors="ignore")).hexdigest()
                if digest in seen_hashes:
                    continue
                seen_hashes.add(digest)
                main_seg, _ = _split_main_and_appendix(_strip_comments(flat))
                secs = [s for s in _extract_sections(main_seg) if not _LIMITATIONS_TITLE_RE.match(s["title"])]
                if secs:
                    counts.append(len(secs))
            except Exception:
                continue
    return counts


def _detect_pdf_orphan_float_pages(compiled_pdf: Path | None) -> dict[str, Any]:
    """Inspect compiled PDF pages before References/Appendix for stranded orphan float-only pages."""
    if compiled_pdf is None or not compiled_pdf.is_file():
        return {"status": "SKIPPED", "orphan_float_pages": [], "summary": "No compiled PDF provided."}
    try:
        import fitz  # type: ignore[import-not-found]
    except ImportError:
        return {"status": "UNCERTAIN", "orphan_float_pages": [], "summary": "PyMuPDF (`fitz`) unavailable for PDF geometry scan."}

    try:
        doc = fitz.open(str(compiled_pdf))
    except Exception as exc:
        return {"status": "UNCERTAIN", "orphan_float_pages": [], "summary": f"Could not parse PDF: {exc}"}

    try:
        page_Records: list[dict[str, Any]] = []
        ref_cutoff = len(doc)
        for pno, page in enumerate(doc, start=1):
            d = page.get_text("dict")
            lines_text: list[str] = []
            for blk in d.get("blocks", []):
                for ln in blk.get("lines", []):
                    s_txt = "".join(str(sp.get("text", "")) for sp in ln.get("spans", [])).strip()
                    if s_txt:
                        lines_text.append(s_txt)
            full_txt = "\n".join(lines_text)
            if pno > 1 and ref_cutoff == len(doc):
                if re.search(r"^\s*(?:\d+\.?\s*)?(?:References|Bibliography|NeurIPS\s+Paper\s+Checklist)\s*$", full_txt, re.I | re.M):
                    ref_cutoff = pno - 1
            non_caption_lines = [
                ln for ln in lines_text
                if not re.match(r"^\s*(?:Figure|Fig\.|Table|Algorithm)\s*\d+\s*[:.]", ln, re.I)
                and len(ln.split()) >= 3
            ]
            has_float_cue = bool(page.get_images()) or any(
                re.match(r"^\s*(?:Figure|Fig\.|Table|Algorithm)\s*\d+\s*[:.]", ln, re.I) for ln in lines_text
            )
            body_words = sum(len(_WORD_RE.findall(ln)) for ln in non_caption_lines)
            page_Records.append({"page": pno, "body_words": body_words, "has_float_cue": has_float_cue})

        active_pages = [r for r in page_Records if r["page"] <= max(1, ref_cutoff)]
        if len(active_pages) < 3:
            return {"status": "PASS", "orphan_float_pages": [], "summary": "Short PDF (<3 main pages); no trailing orphan float detected."}

        med_words = max(120.0, float(statistics.median(r["body_words"] for r in active_pages[:-1])))
        orphans: list[int] = []
        # Focus on final main-body page(s) before References where LaTeX flushes stranded tables/figures
        for rec in active_pages[-2:]:
            if rec["has_float_cue"] and rec["body_words"] < 0.15 * med_words:
                orphans.append(int(rec["page"]))
        return {
            "status": "WARN" if orphans else "PASS",
            "orphan_float_pages": orphans,
            "median_page_body_words": round(med_words, 1),
            "summary": (
                f"Detected {len(orphans)} stranded float-dominated trailing main-body page(s): {orphans}. "
                "Tighten float placement (`[t]`, `\\small` tabular padding, or caption length — avoid raw `[H]` hacks)."
                if orphans
                else "No stranded orphan float-only trailing main-body pages detected."
            ),
        }
    finally:
        doc.close()


def _build_supplement_navigator(
    full_clean_tex: str,
    main_sections: list[dict[str, Any]],
    supp_sections: list[dict[str, Any]],
    supp_clean_tex: str,
) -> dict[str, Any]:
    """Generate an anonymous, label-verified candidate `\\section*{Supplement Roadmap and Proof Locator}`."""
    all_labels: list[str] = [
        lm.group("label")
        for lm in _LABEL_RE.finditer(full_clean_tex + "\n" + supp_clean_tex)
    ]
    seen_lbl: set[str] = set()
    duplicate_labels: set[str] = set()
    for lb in all_labels:
        if lb in seen_lbl:
            duplicate_labels.add(lb)
        seen_lbl.add(lb)

    hyperref_loaded = bool(re.search(r"\\usepackage(?:\[[^\]]*\])?\{[^}]*\bhyperref\b[^}]*\}", full_clean_tex + "\n" + supp_clean_tex))

    # Map formal statements in main body -> proof sections in appendix/supplement
    theorems: list[dict[str, str]] = []
    for sec in main_sections:
        for fm in _FORMAL_ENV_RE.finditer(sec["body"]):
            env = fm.group("env").lower().rstrip("*")
            if env in {"assumption", "ass"}:
                continue
            lbl_m = _LABEL_RE.search(fm.group("body"))
            t_lbl = lbl_m.group("label") if lbl_m else ""
            t_name = (fm.group("opt") or "").strip()
            theorems.append(
                {
                    "env": env.capitalize(),
                    "title": t_name,
                    "label": t_lbl,
                    "host_section": sec["title"],
                }
            )

    # Group supplement sections into <= 5 high-level reader entry buckets
    buckets: dict[str, list[dict[str, str]]] = {
        "Main Proofs & Asymptotic Theory": [],
        "Technical Lemmas & Auxiliary Bounds": [],
        "Algorithms & Implementation Protocols": [],
        "Additional Simulations & Sensitivity Analyses": [],
        "Data Details & Extended Tables": [],
    }
    for s_sec in supp_sections:
        stitle = s_sec["title"]
        s_lbl = s_sec["labels"][0] if s_sec["labels"] else ""
        low = stitle.lower()
        if any(k in low for k in ("lemma", "auxiliary", "technical", "inequalit")):
            b_key = "Technical Lemmas & Auxiliary Bounds"
        elif any(k in low for k in ("algorithm", "implementation", "compute", "hyperparameter", "protocol")):
            b_key = "Algorithms & Implementation Protocols"
        elif any(k in low for k in ("simulation", "ablation", "sensitivity", "synthetic", "experiment")):
            b_key = "Additional Simulations & Sensitivity Analyses"
        elif any(k in low for k in ("data", "table", "cohort", "case", "application")):
            b_key = "Data Details & Extended Tables"
        else:
            b_key = "Main Proofs & Asymptotic Theory"
        buckets[b_key].append({"title": stitle, "label": s_lbl})

    active_buckets = [(k, v) for k, v in buckets.items() if v]
    lines: list[str] = [
        "% Candidate Supplement Entry Navigator (generated by PaperArsenal; review before pasting)",
        r"\section*{Supplement Roadmap and Proof Locator}",
        "To help readers locate proofs and empirical extensions directly by research question rather than scanning sequential sections, the supplement is organized into the following entry points:",
        r"\begin{itemize}",
    ]
    for b_name, items in active_buckets[:5]:
        entries_tex: list[str] = []
        for it in items[:6]:
            if it["label"] and it["label"] in seen_lbl and hyperref_loaded:
                entries_tex.append(rf"\hyperref[{it['label']}]{{{it['title']}}} (\S\ref{{{it['label']}}})")
            elif it["label"] and it["label"] in seen_lbl:
                entries_tex.append(rf"{it['title']} (\S\ref{{{it['label']}}})")
            else:
                entries_tex.append(it["title"])
        lines.append(rf"  \item \textbf{{{b_name}}}: " + "; ".join(entries_tex) + ".")
    lines.append(r"\end{itemize}")

    unlabeled_theorems: list[str] = []
    if theorems:
        lines.append("")
        lines.append(r"\paragraph*{Theorem-to-Proof Quick Index.}")
        lines.append(r"\begin{itemize}")
        for idx, th in enumerate(theorems[:12], start=1):
            desc = f"{th['env']} ({th['title']})" if th["title"] else f"{th['env']} #{idx}"
            if th["label"] and th["label"] in seen_lbl:
                lines.append(rf"  \item \textbf{{{desc}}} (\emph{{{th['host_section']}}}, Ref.~\ref{{{th['label']}}}).")
            else:
                unlabeled_theorems.append(f"{desc} in `{th['host_section']}`")
                lines.append(rf"  \item \textbf{{{desc}}} (\emph{{{th['host_section']}}}).")
        lines.append(r"\end{itemize}")

    return {
        "entry_point_count": len(active_buckets[:5]),
        "hyperref_loaded": hyperref_loaded,
        "duplicate_labels": sorted(duplicate_labels),
        "unlabeled_main_theorems": unlabeled_theorems,
        "navigator_latex": "\n".join(lines) + "\n",
    }


def audit_macro_structure_and_supplement(
    tex_source: str,
    supplement_tex: str = "",
    venue: str = "jasa",
    peer_tex_dir: Path | None = None,
    compiled_pdf: Path | None = None,
) -> dict[str, Any]:
    """Audit macro section architecture, supplement headings, closing sections, and PDF orphan floats."""
    clean_main_doc = _strip_comments(tex_source)
    main_seg, inline_app_seg = _split_main_and_appendix(clean_main_doc)
    supp_clean = _strip_comments(supplement_tex) if supplement_tex.strip() else ""
    if supp_clean:
        _, supp_after_doc = _split_main_and_appendix(supp_clean)
        combined_supp = (inline_app_seg + "\n" + (supp_after_doc or supp_clean)).strip()
    else:
        combined_supp = inline_app_seg.strip()

    all_main_secs = _extract_sections(main_seg)
    numbered_main_secs = [s for s in all_main_secs if not s["starred"] and not _LIMITATIONS_TITLE_RE.match(s["title"])]
    supp_secs = _extract_sections(combined_supp) if combined_supp else []

    peer_counts = _collect_peer_main_section_counts(peer_tex_dir)
    peer_k = len(peer_counts)
    peer_stats: dict[str, Any] = {"peer_k": peer_k}
    if peer_k >= 5:
        s_sorted = sorted(peer_counts)
        q1 = s_sorted[max(0, (peer_k - 1) // 4)]
        q3 = s_sorted[min(peer_k - 1, (3 * (peer_k - 1)) // 4)]
        med = float(statistics.median(s_sorted))
        peer_stats.update({"median": med, "q1": q1, "q3": q3, "min": s_sorted[0], "max": s_sorted[-1]})

    findings: list[dict[str, str]] = []
    merge_candidates: list[str] = []

    # 1. Section count fragmentation & cohesive technical merge candidates (preserving Simulation vs Real Data!)
    n_main = len(numbered_main_secs)
    upper_guide = int(peer_stats["q3"]) + 1 if peer_k >= 8 else (int(peer_stats["max"]) if peer_k >= 5 else 8)
    for i in range(len(numbered_main_secs) - 1):
        cur_s, nxt_s = numbered_main_secs[i], numbered_main_secs[i + 1]
        if _INTRO_OR_RELATED_RE.search(cur_s["title"]) or _CLOSING_TITLE_RE.search(nxt_s["title"]):
            continue
        # Never propose merging Simulation and Real-Data Application sections!
        if (cur_s["is_simulation"] and nxt_s["is_real_data"]) or (cur_s["is_real_data"] and nxt_s["is_simulation"]):
            continue
        if not cur_s["is_empirical"] and not nxt_s["is_empirical"] and (cur_s["word_count"] < 650 or nxt_s["word_count"] < 650 or n_main > upper_guide):
            merge_candidates.append(f"Consider consolidating consecutive technical sections `{cur_s['title']}` and `{nxt_s['title']}`.")

    if n_main > upper_guide:
        peer_note = (
            f"matched peer cohort (n={peer_k}, median={peer_stats['median']}, range={peer_stats['min']}..{peer_stats['max']})"
            if peer_k >= 5
            else f"typical {venue.upper()} norm (<=8 top-level sections)"
        )
        findings.append(
            {
                "code": "MACRO_SECTION_FRAGMENTATION",
                "severity": "advisory",
                "message": (
                    f"Main body has {n_main} top-level `\\section` headings vs {peer_note}. "
                    "Keep Simulation and Real-Data Application distinct, and consolidate consecutive technical derivation sections."
                ),
            }
        )

    # 2. Closing synthesis & venue-specific Limitations check (ignore trailing mandatory Impact/Limitations/Acknowledgments sections)
    core_narrative_secs = [
        s
        for s in all_main_secs
        if not _LIMITATIONS_TITLE_RE.match(s["title"])
        and "impact statement" not in s["title"].lower()
        and "broader impact" not in s["title"].lower()
        and "acknowledg" not in s["title"].lower()
        and "ethics statement" not in s["title"].lower()
    ]
    has_closing = any(_CLOSING_TITLE_RE.search(s["title"]) for s in core_narrative_secs[-2:]) if core_narrative_secs else False
    if all_main_secs and not has_closing:
        findings.append(
            {
                "code": "MISSING_CLOSING_SYNTHESIS",
                "severity": "should_fix",
                "message": "Manuscript lacks an explicit closing section (`Conclusion`, `Discussion`, or `Concluding Remarks`) synthesizing what the evidence establishes and what remains open.",
            }
        )

    v_low = venue.strip().lower()
    has_limitations = any(_LIMITATIONS_TITLE_RE.match(s["title"]) for s in all_main_secs) or bool(
        re.search(r"\\(?:paragraph|subsection)\*?\s*\{\s*Limitations?\.?\s*\}", main_seg, re.I)
    )
    if v_low in {"acl", "emnlp", "naacl", "eacl"}:
        has_arr_lim = any(s["starred"] and _LIMITATIONS_TITLE_RE.match(s["title"]) for s in all_main_secs) or bool(
            re.search(r"\\section\*\s*\{\s*Limitations?\s*\}", clean_main_doc)
        )
        if not has_arr_lim:
            findings.append(
                {
                    "code": "ARR_MISSING_STARRED_LIMITATIONS",
                    "severity": "must_fix",
                    "message": f"{venue.upper()} (ARR) requires a dedicated `\\section*{{Limitations}}` section.",
                }
            )
    elif v_low in {"icml", "neurips", "iclr"} and not has_limitations and all_main_secs:
        findings.append(
            {
                "code": "MISSING_EXPLICIT_LIMITATIONS",
                "severity": "should_fix",
                "message": f"{venue.upper()} reviewers expect an explicit `Limitations` discussion stating empirically measured boundary conditions.",
            }
        )

    # 3. Supplement / Appendix opaque `Part 1/2/3` headings & 5-entry Proof Navigator
    opaque_supp = [s["title"] for s in supp_secs if _OPAQUE_SUPP_TITLE_RE.match(s["title"])]
    if opaque_supp:
        findings.append(
            {
                "code": "OPAQUE_SUPPLEMENT_HEADINGS",
                "severity": "should_fix",
                "message": (
                    f"Supplement contains {len(opaque_supp)} generic non-descriptive heading(s) ({opaque_supp[:5]}). "
                    "Rename headings after the theorem or scientific question they resolve."
                ),
            }
        )
    if len(supp_secs) >= 8:
        findings.append(
            {
                "code": "LARGE_UNINDEXED_SUPPLEMENT",
                "severity": "advisory",
                "message": (
                    f"Supplement spans {len(supp_secs)} top-level sections; place a <=5-entry question-indexed "
                    "`Supplement Roadmap and Proof Locator` on page 1 of the supplement."
                ),
            }
        )

    navigator = _build_supplement_navigator(clean_main_doc, all_main_secs, supp_secs, supp_clean)
    if navigator["duplicate_labels"]:
        findings.append(
            {
                "code": "DUPLICATE_LATEX_LABELS",
                "severity": "must_fix",
                "message": f"Duplicate `\\label` identifiers break `\\ref`/`\\hyperref` proof navigation: {navigator['duplicate_labels']}.",
            }
        )

    pdf_orphan = _detect_pdf_orphan_float_pages(compiled_pdf)
    if pdf_orphan["orphan_float_pages"]:
        findings.append(
            {
                "code": "PDF_ORPHAN_FLOAT_PAGE",
                "severity": "should_fix",
                "message": pdf_orphan["summary"],
            }
        )

    return {
        "venue": venue,
        "main_section_count": n_main,
        "main_sections": [{"index": s["index"], "title": s["title"], "word_count": s["word_count"]} for s in all_main_secs],
        "supplement_section_count": len(supp_secs),
        "opaque_supplement_headings": opaque_supp,
        "peer_section_benchmark": peer_stats,
        "merge_candidates": merge_candidates[:5],
        "supplement_navigator": navigator,
        "pdf_orphan_float_check": pdf_orphan,
        "findings": findings,
        "passed": not any(f["severity"] == "must_fix" for f in findings),
    }


def _parse_zero_arg_macros(clean_tex: str) -> dict[str, str]:
    macros: dict[str, str] = {}
    for m in _ZERO_ARG_MACRO_RE.finditer(clean_tex):
        macros["\\" + m.group("name")] = m.group("body")
    for m in _DECL_MATH_OP_RE.finditer(clean_tex):
        macros["\\" + m.group("name")] = m.group("body")
    return macros


def _expand_macros(math_str: str, macros: dict[str, str]) -> str:
    if not macros:
        return math_str
    cur = math_str
    for _ in range(2):
        changed = False
        for k, v in macros.items():
            pat = re.compile(re.escape(k) + r"(?![A-Za-z])")
            nxt = pat.sub(lambda _: v, cur)
            if nxt != cur:
                cur = nxt
                changed = True
        if not changed:
            break
    return cur


def _extract_math_diet_metrics(clean_tex: str) -> dict[str, Any]:
    macros = _parse_zero_arg_macros(clean_tex)
    main_seg, _ = _split_main_and_appendix(clean_tex)
    # Exempt proof bodies from unbridged display-chain & prose symbol-burst diagnostics
    main_no_proofs = _PROOF_ENV_RE.sub(" [PROOF_BLOCK] ", main_seg)

    # 1. Sliding 300-word new-symbol introduction burst rate
    tokens = re.findall(r"(?<!\\)\$(?!\$).+?(?<!\\)\$|\\\(.+?\\\)|\b[A-Za-z]{2,}\b", main_no_proofs, re.S)
    seen_symbols: set[str] = set()
    word_events: list[int] = []  # number of brand-new distinct symbols introduced at each word position
    pending_new = 0
    for tok in tokens:
        if tok.startswith(("$", r"\(")):
            expanded = _expand_macros(tok, macros)
            syms = set(_GREEK_OR_SPECIAL_SYM_RE.findall(expanded))
            brand_new = syms - seen_symbols
            seen_symbols.update(brand_new)
            pending_new += len(brand_new)
        else:
            word_events.append(pending_new)
            pending_new = 0

    window = 300
    max_burst = 0
    if word_events:
        running = sum(word_events[:window])
        max_burst = running
        for idx in range(window, len(word_events)):
            running += word_events[idx] - word_events[idx - window]
            if running > max_burst:
                max_burst = running

    # 2. Deep nested / high-arity multi-index script expressions OUTSIDE locked formal theorem/assumption environments
    prose_outside_theorems = _FORMAL_ENV_RE.sub(" ", main_no_proofs)
    deep_spans: list[str] = []
    for mm in list(_INLINE_MATH_RE.finditer(prose_outside_theorems)) + list(_DISPLAY_BLOCK_RE.finditer(prose_outside_theorems)):
        raw_m = mm.group(0)
        exp_m = _expand_macros(raw_m, macros)
        if _DEEP_SCRIPT_RE.search(exp_m):
            snippet = re.sub(r"\s+", " ", raw_m).strip()[:72]
            if snippet not in deep_spans:
                deep_spans.append(snippet)

    # 3. Unbridged consecutive display-equation chains OUTSIDE locked formal theorem/assumption environments
    # NOTE: Use space-separated alphabetic words (no underscores!) so `_WORD_RE` (`\b[A-Za-z]{2,}\b`) counts 20 words >= 15!
    theorem_barrier = " " + ("locked " * 20) + " "
    prose_for_displays = _FORMAL_ENV_RE.sub(theorem_barrier, main_no_proofs)
    disp_matches = list(_DISPLAY_BLOCK_RE.finditer(prose_for_displays))
    unbridged_chains = 0
    cur_chain = 1 if disp_matches else 0
    for i in range(len(disp_matches) - 1):
        gap_txt = prose_for_displays[disp_matches[i].end() : disp_matches[i + 1].start()]
        gap_words = len(_WORD_RE.findall(gap_txt))
        if gap_words < 15:
            cur_chain += 1
        else:
            if cur_chain >= 3:
                unbridged_chains += 1
            cur_chain = 1
    if cur_chain >= 3:
        unbridged_chains += 1

    # 4. Theorem statement token load
    thm_loads: list[dict[str, Any]] = []
    for idx, fm in enumerate(_FORMAL_ENV_RE.finditer(main_seg), start=1):
        env = fm.group("env").lower().rstrip("*")
        if env in {"assumption", "ass"}:
            continue
        body_exp = _expand_macros(fm.group("body"), macros)
        w_cnt = len(_WORD_RE.findall(body_exp))
        sym_cnt = len(_GREEK_OR_SPECIAL_SYM_RE.findall(body_exp))
        clauses = len(re.findall(r"\(\s*(?:i{1,3}|iv|[a-d1-4])\s*\)", body_exp, re.I))
        lbl_m = _LABEL_RE.search(fm.group("body"))
        thm_loads.append(
            {
                "ordinal": idx,
                "env": env,
                "label": lbl_m.group("label") if lbl_m else "",
                "word_plus_symbol_load": w_cnt + sym_cnt,
                "clauses": clauses,
            }
        )

    max_thm_load = max((t["word_plus_symbol_load"] for t in thm_loads), default=0)
    return {
        "total_distinct_symbols": len(seen_symbols),
        "max_new_symbols_per_300_words": max_burst,
        "deep_nested_script_count": len(deep_spans),
        "deep_nested_script_examples": deep_spans[:5],
        "unbridged_display_chains": unbridged_chains,
        "theorem_loads": thm_loads,
        "max_theorem_load": max_thm_load,
    }


def audit_math_cognitive_load(tex_source: str, peer_tex_dir: Path | None = None) -> dict[str, Any]:
    """Diagnose mathematical notation overload ("Math Diet") with peer `.tex` calibration and <=3 prescriptions."""
    clean = _strip_comments(tex_source)
    metrics = _extract_math_diet_metrics(clean)

    peer_bursts: list[int] = []
    peer_thm_loads: list[int] = []
    if peer_tex_dir is not None and peer_tex_dir.is_dir():
        from paper_arsenal.canon.tex_fingerprint import _select_main_virtual_tex, flatten_virtual_tex, load_virtual_tex_tree_from_path

        seen_h: set[str] = set()
        for item in sorted(peer_tex_dir.iterdir()):
            if item.name.startswith("."):
                continue
            if item.is_dir() or item.name.lower().endswith((".tex", ".tgz", ".tar.gz", ".gz", ".tar")):
                try:
                    vt = load_virtual_tex_tree_from_path(item)
                    vf = vt.get("files") or {}
                    mk = _select_main_virtual_tex(vf, vt.get("preferred_main"))
                    if not mk:
                        continue
                    flat = flatten_virtual_tex(vf, mk)
                    dh = hashlib.sha256(flat.encode("utf-8", errors="ignore")).hexdigest()
                    if dh in seen_h:
                        continue
                    seen_h.add(dh)
                    pm = _extract_math_diet_metrics(_strip_comments(flat))
                    peer_bursts.append(int(pm["max_new_symbols_per_300_words"]))
                    if pm["max_theorem_load"] > 0:
                        peer_thm_loads.append(int(pm["max_theorem_load"]))
                except Exception:
                    continue

    peer_k = len(peer_bursts)
    burst_ceiling = (
        int(sorted(peer_bursts)[min(peer_k - 1, (3 * (peer_k - 1)) // 4)]) + 4
        if peer_k >= 5
        else 18
    )
    thm_ceiling = (
        int(sorted(peer_thm_loads)[min(len(peer_thm_loads) - 1, (3 * (len(peer_thm_loads) - 1)) // 4)]) + 25
        if len(peer_thm_loads) >= 5
        else 145
    )

    prescriptions: list[dict[str, str]] = []
    thm_lock_notice = (
        "THEOREM LOCK: Keep every `\\begin{theorem|lemma|proposition|corollary|assumption}` block 100% byte-identical; "
        "apply changes strictly in surrounding prose."
    )
    if metrics["max_new_symbols_per_300_words"] > burst_ceiling:
        prescriptions.append(
            {
                "code": "MATH_SYMBOL_BURST",
                "severity": "advisory",
                "action": (
                    f"Peak 300-word window introduces {metrics['max_new_symbols_per_300_words']} new symbols "
                    f"(benchmark ceiling: {burst_ceiling}). Add a concise prose notation roadmap before first use and "
                    f"defer proof-only scratch explanations to surrounding Appendix prose. ({thm_lock_notice})"
                ),
            }
        )
    if metrics["deep_nested_script_count"] >= 3:
        prescriptions.append(
            {
                "code": "MATH_DEEP_MULTI_INDEX",
                "severity": "advisory",
                "action": (
                    f"Found {metrics['deep_nested_script_count']} deeply nested multi-index prose expressions outside theorems "
                    f"(e.g. {metrics['deep_nested_script_examples'][:2]}). Explain or alias multi-index intuition in surrounding "
                    f"narrative prose (Terence Tao readability rule). ({thm_lock_notice})"
                ),
            }
        )
    if metrics["unbridged_display_chains"] >= 1:
        prescriptions.append(
            {
                "code": "MATH_UNBRIDGED_DISPLAY_CHAIN",
                "severity": "advisory",
                "action": (
                    f"Found {metrics['unbridged_display_chains']} main-body chain(s) of >=3 consecutive display blocks "
                    "with <15 prose words between them. Insert a one-sentence plain-English intuition bridge between displays "
                    f"explaining what each step accomplishes. ({thm_lock_notice})"
                ),
            }
        )
    if metrics["max_theorem_load"] > thm_ceiling:
        prescriptions.append(
            {
                "code": "MATH_OVERLOADED_THEOREM",
                "severity": "advisory",
                "action": (
                    f"Heaviest main-body theorem reaches load {metrics['max_theorem_load']} (benchmark ceiling: {thm_ceiling}). "
                    "Add a short plain-English setup paragraph immediately BEFORE the theorem and a one-sentence term-by-term "
                    f"Remark immediately AFTER the theorem so readers grasp every quantity effortlessly. ({thm_lock_notice})"
                ),
            }
        )

    # Cap at top 3 high-impact interventions (anti-Goodhart safeguard)
    top_prescriptions = prescriptions[:3]
    return {
        "metrics": metrics,
        "peer_benchmark": {
            "peer_k": peer_k,
            "symbol_burst_ceiling": burst_ceiling,
            "theorem_load_ceiling": thm_ceiling,
        },
        "prescriptions": top_prescriptions,
        "cognitive_load_status": "NEEDS_MATH_DIET" if top_prescriptions else "BALANCED",
    }


def _extract_formal_math_signatures(tex_source: str) -> dict[str, dict[str, str]]:
    clean = _strip_comments(tex_source)
    macros = _parse_zero_arg_macros(clean)
    sigs: dict[str, dict[str, str]] = {}
    for idx, fm in enumerate(_FORMAL_ENV_RE.finditer(clean), start=1):
        env = fm.group("env").lower().rstrip("*")
        canonical_env = {
            "thm": "theorem",
            "lem": "lemma",
            "prop": "proposition",
            "cor": "corollary",
            "ass": "assumption",
        }.get(env, env)
        body = fm.group("body")
        lbl_m = _LABEL_RE.search(body)
        key = lbl_m.group("label") if lbl_m else f"{canonical_env}#{idx}"

        math_atoms: list[str] = []
        for dm in _DISPLAY_BLOCK_RE.finditer(body):
            norm = re.sub(r"\s+", "", _expand_macros(dm.group(0), macros))
            math_atoms.append(norm)
        body_wo_disp = _DISPLAY_BLOCK_RE.sub(" ", body)
        for im in _INLINE_MATH_RE.finditer(body_wo_disp):
            inner = im.group(1) if im.group(1) is not None else (im.group(2) or "")
            norm = re.sub(r"\s+", "", _expand_macros(inner, macros))
            math_atoms.append(norm)
        quants = [q.lower() for q in _QUANTIFIER_CUE_RE.findall(re.sub(r"\s+", " ", body))]
        payload = f"{canonical_env}|MATH:{'||'.join(math_atoms)}|QUANTS:{','.join(quants)}"
        sigs[key] = {
            "env": canonical_env,
            "math_hash": hashlib.sha256(payload.encode("utf-8")).hexdigest(),
            "quantifiers": ",".join(quants),
            "math_count": str(len(math_atoms)),
        }
    return sigs


def verify_theorem_math_preservation(before_tex: str, after_tex: str) -> dict[str, Any]:
    """Cryptographically verify that a 'Math Diet' or prose edit did not alter or drop theorem/assumption math."""
    before_sigs = _extract_formal_math_signatures(before_tex)
    after_sigs = _extract_formal_math_signatures(after_tex)

    dropped = sorted(set(before_sigs) - set(after_sigs))
    altered: list[str] = []
    for key in sorted(set(before_sigs) & set(after_sigs)):
        if before_sigs[key]["math_hash"] != after_sigs[key]["math_hash"]:
            altered.append(key)

    passed = not dropped and not altered
    return {
        "passed": passed,
        "formal_statements_checked": len(before_sigs),
        "dropped_statements": dropped,
        "altered_math_or_quantifiers": altered,
        "summary": (
            f"All {len(before_sigs)} formal theorem/lemma/assumption statements preserved exact math and quantifiers."
            if passed
            else f"Theorem preservation lock FAILED: dropped={dropped}, altered={altered}."
        ),
    }


_ABSTRACT_ENV_RE = re.compile(
    r"\\begin\s*\{\s*abstract\s*\}(?P<body>.*?)\\end\s*\{\s*abstract\s*\}"
    r"|\\abstract\s*\{(?P<macro_body>[^{}]*(?:\{[^{}]*\}[^{}]*)*)\}",
    re.I | re.S,
)
_CAVEAT_PHRASE_RE = re.compile(
    r"\b(?:note\s+that|we\s+caution\s+that|it\s+bears\s+emphasizing|subject\s+to\s+the\s+caveat|"
    r"conditional\s+on|excluding\s+exploratory|does\s+not\s+uniquely\s+identify|"
    r"under\s+checkpoint\s+top[- ]?k|in\s+exploratory\s+\d+[- ]seed|attenuated\s+on\s+model[- ]adjudicated)\b",
    re.I,
)


def _extract_abstract_text(clean_tex: str) -> str:
    m = _ABSTRACT_ENV_RE.search(clean_tex)
    if not m:
        return ""
    return (m.group("body") or m.group("macro_body") or "").strip()


def _abstract_stats(abstract_tex: str) -> dict[str, Any]:
    words = _WORD_RE.findall(abstract_tex)
    prose_no_math = _INLINE_MATH_RE.sub(" ", _DISPLAY_BLOCK_RE.sub(" ", abstract_tex))
    parentheticals = re.findall(r"\([^()]{12,}\)", prose_no_math)
    semicolons = prose_no_math.count(";")
    caveat_hits = [m.group(0) for m in _CAVEAT_PHRASE_RE.finditer(abstract_tex)]
    markup_tells = re.findall(r"\\(?:texttt|emph|textbf)\s*\{", abstract_tex)
    return {
        "word_count": len(words),
        "long_parenthetical_count": len(parentheticals),
        "semicolon_count": semicolons,
        "caveat_phrase_count": len(caveat_hits),
        "caveat_examples": caveat_hits[:5],
        "markup_command_count": len(markup_tells),
    }


def audit_abstract_and_cumulative_bloat(
    current_tex: str,
    *,
    before_tex: str = "",
    baseline_v0_tex: str = "",
    venue: str = "icml",
    max_cumulative_word_ratio: float = 1.18,
) -> dict[str, Any]:
    """Guard against iterative Abstract caveat-accretion and cumulative multi-epoch word inflation over `v0`."""
    clean_cur = _strip_comments(current_tex)
    abs_cur = _extract_abstract_text(clean_cur)
    cur_stats = _abstract_stats(abs_cur)
    cur_total_words = len(_WORD_RE.findall(clean_cur))

    v_low = venue.strip().lower()
    abs_word_cap = 210 if v_low in {"acl", "emnlp", "naacl", "eacl", "arr"} else 260
    findings: list[dict[str, str]] = []

    if cur_stats["word_count"] > abs_word_cap:
        findings.append(
            {
                "code": "ABSTRACT_WORD_OVERFLOW",
                "severity": "must_fix",
                "message": (
                    f"Abstract has {cur_stats['word_count']} words (venue ceiling: {abs_word_cap}). "
                    "Move secondary caveats and boundary details to Introduction or Limitations."
                ),
            }
        )

    if cur_stats["long_parenthetical_count"] >= 4 or (
        cur_stats["long_parenthetical_count"] >= 3 and cur_stats["caveat_phrase_count"] >= 2
    ):
        findings.append(
            {
                "code": "ABSTRACT_CAVEAT_ACCRETION",
                "severity": "must_fix",
                "message": (
                    f"Abstract exhibits defensive caveat accretion ({cur_stats['long_parenthetical_count']} long parentheticals, "
                    f"{cur_stats['caveat_phrase_count']} caveat phrases: {cur_stats['caveat_examples'][:3]}). "
                    "Keep the Abstract to 4 crisp declarative beats and move defensive qualifiers to Section body / Limitations."
                ),
            }
        )

    ref_tex = baseline_v0_tex.strip() or before_tex.strip()
    ref_abs_stats: dict[str, Any] = {}
    if ref_tex:
        clean_ref = _strip_comments(ref_tex)
        ref_abs_stats = _abstract_stats(_extract_abstract_text(clean_ref))
        ref_abs_words = int(ref_abs_stats.get("word_count") or 0)
        if (
            ref_abs_words >= 80
            and cur_stats["word_count"] > int(ref_abs_words * 1.20)
            and (
                cur_stats["long_parenthetical_count"] >= int(ref_abs_stats.get("long_parenthetical_count", 0)) + 2
                or cur_stats["caveat_phrase_count"] >= int(ref_abs_stats.get("caveat_phrase_count", 0)) + 2
            )
        ):
            findings.append(
                {
                    "code": "ABSTRACT_ITERATIVE_DRIFT",
                    "severity": "must_fix",
                    "message": (
                        f"Abstract inflated from {ref_abs_words} to {cur_stats['word_count']} words while adding "
                        "defensive parentheticals/caveats. State scope cleanly without stuffing review patches into the Abstract."
                    ),
                }
            )

    cumulative_ratio = 1.0
    v0_total_words = 0
    if baseline_v0_tex.strip():
        v0_total_words = len(_WORD_RE.findall(_strip_comments(baseline_v0_tex)))
        if v0_total_words >= 400:
            cumulative_ratio = round(cur_total_words / max(1, v0_total_words), 4)
            if cur_total_words > max_cumulative_word_ratio * v0_total_words:
                findings.append(
                    {
                        "code": "CUMULATIVE_V0_WORD_BLOAT",
                        "severity": "must_fix",
                        "message": (
                            f"Cumulative word count grew from {v0_total_words} (v0) to {cur_total_words} "
                            f"({cumulative_ratio:.2f}x > {max_cumulative_word_ratio:.2f}x ceiling). "
                            "Apply subtraction when adding clarifications so multi-round edits never compound bloat."
                        ),
                    }
                )

    passed = not any(f["severity"] == "must_fix" for f in findings)
    return {
        "passed": passed,
        "venue": venue,
        "abstract_metrics": cur_stats,
        "reference_abstract_metrics": ref_abs_stats,
        "current_total_words": cur_total_words,
        "baseline_v0_words": v0_total_words,
        "cumulative_word_ratio": cumulative_ratio,
        "findings": findings,
        "summary": (
            "Abstract conciseness and cumulative v0 word budget passed."
            if passed
            else "; ".join(f["message"] for f in findings if f["severity"] == "must_fix")
        ),
    }
