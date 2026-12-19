"""Zero-Sunk-Cost Pre-Submission & Post-Review Overhaul Diagnostician, Reverse Outline, and Crosswalk.

Separates Phase-I Structural Overhaul (`--overhaul-diagnose`, `--crosswalk`) from Phase-II `L0..L5`
minimal-diff polishing so already-formed drafts do not stay trapped in mediocre titles, chronologically
buried main theorems, bloated preliminaries, or timid prose-hedged experiment gaps.
"""
from __future__ import annotations

import re
from typing import Any

_SEC_RE = re.compile(r"\\(?P<lvl>section|subsection)\*?\s*(?:\[[^\]]*\])?\s*\{(?P<title>[^{}]+)\}")
_UNIT_RE = re.compile(
    r"\\begin\s*\{\s*(?P<env>theorem|thm|lemma|lem|proposition|prop|corollary|cor|assumption|figure\*?|table\*?)\s*\}"
    r"(?:\s*\[(?P<opt>[^\]]*)\])?(?P<body>.*?)\\end\s*\{\s*(?P=env)\s*\}",
    re.I | re.S,
)
_REF_RE = re.compile(r"\\(?:Cref|cref|ref|eqref|autoref)\s*\{\s*([^{}]+)\s*\}")
_AI_SLOP_WORDS = {
    "delving", "unleashing", "harnessing", "unlocking", "demystifying",
    "revolutionizing", "synergistic", "holistic", "paradigm-shifting", "seamless", "tapestry",
}


def _strip_comments(tex: str) -> str:
    return re.sub(r"(?<!\\)%.*", "", tex)


def _words(text: str) -> list[str]:
    clean = re.sub(r"\\[A-Za-z@]+\*?", " ", text)
    clean = re.sub(r"[^A-Za-z0-9]+", " ", clean.lower())
    return [w for w in clean.split() if len(w) >= 2]


def _shingles(words: list[str], k: int = 4) -> set[tuple[str, ...]]:
    if len(words) < k:
        return {tuple(words)} if words else set()
    return {tuple(words[i : i + k]) for i in range(len(words) - k + 1)}


def _jaccard(a: set[Any], b: set[Any]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / float(len(a | b))


def _section_role(title: str) -> str:
    low = title.lower()
    if "intro" in low:
        return "introduction"
    if any(k in low for k in ("prelim", "background", "notation", "problem setup", "setup", "related work", "prior work")):
        return "preliminaries_or_related"
    if any(k in low for k in ("exper", "empir", "simul", "evaluat", "numeric", "application", "case stud", "real data")):
        return "experiments"
    if any(k in low for k in ("conclu", "discuss", "limit", "future")):
        return "discussion"
    return "core_method_or_theory"


def diagnose_manuscript_overhaul(tex_source: str, doc_id: str = "manuscript") -> dict[str, Any]:
    """Run Phase-I Zero-Sunk-Cost tear-down diagnosis (Packaging, Reverse Outline, and Experiment-Redo triggers)."""
    clean = _strip_comments(tex_source)
    app_m = re.search(r"\\appendix\b|\\begin\s*\{\s*appendix\s*\}", clean, re.I)
    main_body = clean[: app_m.start()] if app_m else clean
    appendix_body = clean[app_m.end() :] if app_m else ""

    title_m = re.search(r"\\title\s*(?:\[[^\]]*\])?\s*\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}", main_body, re.S)
    title = " ".join(title_m.group(1).split()) if title_m else ""
    abs_m = re.search(r"\\begin\s*\{\s*abstract\s*\}(.*?)\\end\s*\{\s*abstract\s*\}", main_body, re.S | re.I)
    abstract = " ".join(abs_m.group(1).split()) if abs_m else ""

    sec_matches = [m for m in _SEC_RE.finditer(main_body) if m.group("lvl") == "section"]
    sections: list[dict[str, Any]] = []
    paragraphs: list[dict[str, Any]] = []
    all_refs: set[str] = set()
    for rm in _REF_RE.finditer(main_body):
        for t in rm.group(1).split(","):
            if t.strip():
                all_refs.add(t.strip())

    intro_refs: set[str] = set()
    cum_words = 0

    for idx, sm in enumerate(sec_matches):
        sec_title = " ".join(sm.group("title").split())
        st = sm.end()
        en = sec_matches[idx + 1].start() if (idx + 1) < len(sec_matches) else len(main_body)
        chunk = main_body[st:en]
        role = _section_role(sec_title)
        sec_labels = [m.group(1).strip() for m in re.finditer(r"\\label\s*\{\s*([^{}\s]+)\s*\}", chunk)]
        has_thm = bool(re.search(r"\\begin\s*\{\s*(?:theorem|thm|proposition|prop)\*?\s*\}", chunk, re.I))
        sec_words = len(_words(chunk))

        if role == "introduction":
            for rm in _REF_RE.finditer(chunk):
                for t in rm.group(1).split(","):
                    if t.strip():
                        intro_refs.add(t.strip())

        p_seq = 0
        for raw_p in re.split(r"\n\s*\n", chunk.strip()):
            p_txt = " ".join(raw_p.split())
            pw = _words(p_txt)
            if len(pw) < 12:
                continue
            p_seq += 1
            sent_m = re.match(r"(.{20,240}?[.!?])(?:\s|$)", p_txt)
            paragraphs.append(
                {
                    "para_id": f"S{idx + 1}.P{p_seq}",
                    "section_index": idx + 1,
                    "section_title": sec_title,
                    "role": role,
                    "word_count": len(pw),
                    "topic_sentence": sent_m.group(1) if sent_m else p_txt[:180],
                    "_shingles": _shingles(pw, 4),
                }
            )

        sections.append(
            {
                "section_index": idx + 1,
                "title": sec_title,
                "role": role,
                "word_count": sec_words,
                "start_word_offset": cum_words,
                "labels": sec_labels,
                "has_main_theorem_or_prop": has_thm,
            }
        )
        cum_words += sec_words

    total_words = max(1, cum_words)
    for s in sections:
        s["word_share"] = round(s["word_count"] / float(total_words), 3)
        s["start_share"] = round(s["start_word_offset"] / float(total_words), 3)

    findings: list[dict[str, Any]] = []

    # A. Packaging / Title / Abstract checks
    if title:
        if re.match(r"^\s*(?:a\s+study\s+of|a\s+novel\s+approach\s+to|on\s+the\s+analysis\s+of|towards\s+a\s+unified\s+framework)\b", title, re.I):
            findings.append(
                {
                    "code": "PACKAGING_WEAK_TITLE",
                    "category": "packaging",
                    "severity": "HIGH",
                    "location": "\\title",
                    "detail": f"Generic descriptive/cliche title `{title}` hides the core mechanism or tension.",
                    "recommended_surgery": "Propose 3 distinct title/framing options stating the concrete mechanism + sharpest theoretical/empirical payoff.",
                }
            )
        slop = sorted({w for w in _words(title + " " + abstract) if w in _AI_SLOP_WORDS})
        if slop:
            findings.append(
                {
                    "code": "PACKAGING_SLOP_LEXICON",
                    "category": "packaging",
                    "severity": "HIGH",
                    "location": "\\title / abstract",
                    "detail": f"Promotional AI buzzwords in Title/Abstract: {', '.join(slop)}.",
                    "recommended_surgery": "Replace promotional adjectives with named domain objects and measured quantitative anchors.",
                }
            )

    if abstract and not re.search(r"(?:\b\d+(?:\.\d+)?%|\b\d+(?:\.\d+)?\s*(?:x|times|fold)\b|\b(?:minimax|linear|logarithmic|sublinear|sqrt)\b|\b\d{2,}\b)", abstract, re.I):
        findings.append(
            {
                "code": "PACKAGING_NO_QUANT_ANCHOR",
                "category": "packaging",
                "severity": "MEDIUM",
                "location": "abstract",
                "detail": "Abstract lacks any concrete quantitative payoff or scaling rate.",
                "recommended_surgery": "State at least one verified headline gain, coverage accuracy, or scaling relationship in plain English.",
            }
        )

    # B. Macro-structure / Reverse-outline checks
    core_secs = [s for s in sections if s["role"] == "core_method_or_theory" or s["has_main_theorem_or_prop"]]
    if core_secs:
        fc = core_secs[0]
        prelim_cnt = sum(1 for s in sections if s["section_index"] < fc["section_index"] and s["role"] == "preliminaries_or_related")
        if fc["start_share"] > 0.50 or prelim_cnt >= 2:
            findings.append(
                {
                    "code": "BURIED_PUNCHLINE",
                    "category": "structure",
                    "severity": "HIGH",
                    "location": f"Section {fc['section_index']} ({fc['title']})",
                    "detail": f"Core contribution first appears at {fc['start_share']:.0%} of main body after {prelim_cnt} preliminary/background sections.",
                    "recommended_surgery": "Reorder sections to front-load the core mechanism/Theorem 1 and introduce technical definitions just-in-time.",
                }
            )

    prelim_share = sum(s["word_count"] for s in sections if s["role"] == "preliminaries_or_related") / float(total_words)
    if prelim_share > 0.35:
        findings.append(
            {
                "code": "BLOATED_PRELIMINARIES",
                "category": "structure",
                "severity": "HIGH",
                "location": "Preliminaries / Related Work",
                "detail": f"Preliminaries/background consume {prelim_share:.0%} (>35%) of main-body words.",
                "recommended_surgery": "Cut textbook setup or relocate extended taxonomy so main contribution and stress experiments dominate page budget.",
            }
        )

    for s in sections:
        if s["role"] in {"introduction", "discussion", "experiments"}:
            continue
        lbls = set(s["labels"])
        if lbls and lbls.isdisjoint(intro_refs) and not (all_refs & lbls):
            findings.append(
                {
                    "code": "ORPHAN_SECTION",
                    "category": "structure",
                    "severity": "MEDIUM",
                    "location": f"Section {s['section_index']} ({s['title']})",
                    "detail": f"Labels {sorted(lbls)} have zero incoming references from Introduction or later sections.",
                    "recommended_surgery": "Connect explicitly to the paper's central thesis or move tangential material to Appendix.",
                }
            )

    for i in range(len(paragraphs)):
        for j in range(i + 1, len(paragraphs)):
            sim = _jaccard(paragraphs[i]["_shingles"], paragraphs[j]["_shingles"])
            if sim >= 0.60:
                findings.append(
                    {
                        "code": "DUPLICATE_EXPOSITION",
                        "category": "structure",
                        "severity": "MEDIUM",
                        "location": f"{paragraphs[i]['para_id']} <-> {paragraphs[j]['para_id']}",
                        "detail": f"{sim:.0%} 4-gram overlap across `{paragraphs[i]['section_title']}` and `{paragraphs[j]['section_title']}`.",
                        "recommended_surgery": "Merge duplicate paragraphs into one crisp exposition site.",
                    }
                )

    if appendix_body and re.search(r"\bablation\s+study\b", appendix_body, re.I) and not re.search(r"\bablation\b", main_body, re.I):
        findings.append(
            {
                "code": "APPENDIX_BURIAL",
                "category": "structure",
                "severity": "MEDIUM",
                "location": "Appendix",
                "detail": "Ablation study is buried entirely in the Appendix with zero main-text summary.",
                "recommended_surgery": "Promote a compact ablation table or summary paragraph into the main Experiments section.",
            }
        )

    # C. Experiment-Redo triggers (blocking timid prose-hedging dodges!)
    if re.search(r"\b(?:leave\s+(?:empirical\s+|experimental\s+)?(?:comparison|evaluation|validation|ablation)s?\s+to\s+future\s+work|single\s+random\s+seed|1\s+random\s+seed)\b", main_body, re.I):
        findings.append(
            {
                "code": "EXPERIMENT_REDO_NEEDED",
                "category": "experiments",
                "severity": "HIGH",
                "location": "Experiments / Discussion",
                "detail": "Draft defers core empirical validation/comparison to future work or relies on a single random seed.",
                "recommended_surgery": "Archive v0 and run the decisive multi-seed baseline/ablation experiment rather than hedging in prose.",
            }
        )

    clean_paras = [{k: v for k, v in p.items() if not k.startswith("_")} for p in paragraphs]
    return {
        "schema": "aw.overhaul-diagnosis/1.0",
        "doc_id": doc_id,
        "title": title,
        "main_body_words": total_words,
        "preliminary_word_share": round(prelim_share, 3),
        "sections": sections,
        "paragraphs": clean_paras,
        "findings": findings,
        "recommend_phase1_overhaul": any(f["severity"] == "HIGH" for f in findings),
    }


def _extract_units(tex_source: str) -> list[dict[str, Any]]:
    clean = _strip_comments(tex_source)
    app_m = re.search(r"\\appendix\b|\\begin\s*\{\s*appendix\s*\}", clean, re.I)
    app_pos = app_m.start() if app_m else len(clean) + 1

    events: list[tuple[int, str, dict[str, Any]]] = []
    for sm in _SEC_RE.finditer(clean):
        lvl = sm.group("lvl").lower()
        title = " ".join(sm.group("title").split())
        post = clean[sm.end() : sm.end() + 160]
        lbl_m = re.match(r"\s*\\label\s*\{\s*([^{}\s]+)\s*\}", post)
        lbl = lbl_m.group(1) if lbl_m else ""
        next_h = _SEC_RE.search(clean, sm.end())
        seg = clean[sm.end() : (next_h.start() if next_h else min(len(clean), sm.end() + 2500))]
        events.append((sm.start(), lvl, {"kind": lvl, "title": title, "label": lbl, "in_appendix": sm.start() >= app_pos, "text": f"{title} {seg}"}))

    env_map = {
        "theorem": "theorem", "thm": "theorem", "lemma": "lemma", "lem": "lemma",
        "proposition": "proposition", "prop": "proposition", "corollary": "corollary", "cor": "corollary",
        "assumption": "assumption", "figure": "figure", "figure*": "figure", "table": "table", "table*": "table",
    }
    for um in _UNIT_RE.finditer(clean):
        kind = env_map.get(um.group("env").lower(), um.group("env").lower())
        body = um.group("body")
        lbl_m = re.search(r"\\label\s*\{\s*([^{}\s]+)\s*\}", body)
        lbl = lbl_m.group(1) if lbl_m else ""
        events.append((um.start(), kind, {"kind": kind, "title": (um.group("opt") or "").strip(), "label": lbl, "in_appendix": um.start() >= app_pos, "text": re.sub(r"\\label\s*\{[^{}]*\}", " ", body)}))

    events.sort(key=lambda x: x[0])
    counters: dict[str, int] = {}
    main_sec = 0
    app_sec = 0
    subsec = 0
    cur_sec = "§0"
    units: list[dict[str, Any]] = []
    prefix_map = {"theorem": "Theorem", "lemma": "Lemma", "proposition": "Proposition", "corollary": "Corollary", "assumption": "Assumption", "figure": "Figure", "table": "Table"}

    for idx, (_pos, kind, info) in enumerate(events, start=1):
        in_app = bool(info["in_appendix"])
        if kind == "section":
            subsec = 0
            if in_app:
                app_sec += 1
                disp = f"Appendix {chr(ord('A') + min(25, app_sec - 1))}"
                cur_sec = disp
            else:
                main_sec += 1
                disp = f"Section {main_sec}"
                cur_sec = f"§{main_sec}"
        elif kind == "subsection":
            subsec += 1
            disp = f"{cur_sec.replace('Section ', '§')}.{subsec}"
        else:
            counters[kind] = counters.get(kind, 0) + 1
            disp = f"{prefix_map.get(kind, kind.title())} {counters[kind]}"
        w = _words(info["text"])
        units.append({"order": idx, "kind": kind, "display": disp, "host_section": cur_sec, "in_appendix": in_app, "label": info["label"], "title": info["title"], "_shingles": _shingles(w, 3)})
    return units


def compute_structural_crosswalk(before_tex: str, after_tex: str) -> dict[str, Any]:
    """Compute deterministic `Old -> New` section/theorem/figure crosswalk & verify zero dangling refs."""
    u_old = _extract_units(before_tex)
    u_new = _extract_units(after_tex)
    matched_old: set[int] = set()
    matched_new: set[int] = set()
    pairs: list[tuple[int, int, str]] = []

    new_by_lbl: dict[str, list[int]] = {}
    for j, un in enumerate(u_new):
        if un["label"]:
            new_by_lbl.setdefault(un["label"], []).append(j)
    for i, uo in enumerate(u_old):
        if uo["label"] and len(new_by_lbl.get(uo["label"], [])) == 1:
            j = new_by_lbl[uo["label"]][0]
            if j not in matched_new and u_new[j]["kind"] == uo["kind"]:
                matched_old.add(i)
                matched_new.add(j)
                pairs.append((i, j, "label"))

    cands: list[tuple[float, int, int]] = []
    for i, uo in enumerate(u_old):
        if i in matched_old:
            continue
        for j, un in enumerate(u_new):
            if j in matched_new or uo["kind"] != un["kind"]:
                continue
            sim = _jaccard(uo["_shingles"], un["_shingles"])
            if sim >= 0.45:
                cands.append((sim, i, j))
    cands.sort(reverse=True)
    for _sim, i, j in cands:
        if i not in matched_old and j not in matched_new:
            matched_old.add(i)
            matched_new.add(j)
            pairs.append((i, j, "content_similarity"))

    rows: list[dict[str, Any]] = []
    by_label: dict[str, dict[str, Any]] = {}
    for i, j, via in sorted(pairs, key=lambda x: x[0]):
        uo, un = u_old[i], u_new[j]
        sim = _jaccard(uo["_shingles"], un["_shingles"])
        if uo["in_appendix"] and not un["in_appendix"]:
            op = "PROMOTED_TO_MAIN"
        elif not uo["in_appendix"] and un["in_appendix"]:
            op = "MOVED_TO_APPENDIX"
        elif uo["display"] != un["display"] or uo["host_section"] != un["host_section"]:
            op = "MOVED_OR_RENUMBERED"
        elif sim < 0.92:
            op = "MODIFIED_IN_PLACE"
        else:
            op = "UNCHANGED"
        loc = (
            f"{un['display']} ({un['host_section']})"
            if uo["display"] == un["display"] and uo["host_section"] == un["host_section"]
            else f"{un['display']} in {un['host_section']} (formerly {uo['display']} in {uo['host_section']})"
        )
        row = {
            "kind": uo["kind"],
            "old_display": uo["display"],
            "old_section": uo["host_section"],
            "old_label": uo["label"],
            "new_display": un["display"],
            "new_section": un["host_section"],
            "new_label": un["label"],
            "matched_via": via,
            "operation": op,
            "response_letter_locator": loc,
        }
        rows.append(row)
        if uo["label"]:
            by_label[uo["label"]] = row

    after_clean = _strip_comments(after_tex)
    defined = {m.group(1).strip() for m in re.finditer(r"\\label\s*\{\s*([^{}\s]+)\s*\}", after_clean)}
    refs: set[str] = set()
    for rm in _REF_RE.finditer(after_clean):
        for t in rm.group(1).split(","):
            if t.strip():
                refs.add(t.strip())
    dangling = sorted(refs - defined)

    return {
        "schema": "aw.crosswalk/1.0",
        "matched_units": rows,
        "deleted_units": [{"kind": u_old[i]["kind"], "old_display": u_old[i]["display"], "old_label": u_old[i]["label"]} for i in range(len(u_old)) if i not in matched_old],
        "added_units": [{"kind": u_new[j]["kind"], "new_display": u_new[j]["display"], "new_label": u_new[j]["label"]} for j in range(len(u_new)) if j not in matched_new],
        "label_crosswalk": by_label,
        "dangling_references": dangling,
        "valid": len(dangling) == 0,
    }
