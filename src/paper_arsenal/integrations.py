"""Auto-discovery bridge to sibling skill suites (`academic-writing` and `peer-anchor`)."""

from __future__ import annotations

from pathlib import Path
import json
import os
import subprocess
import sys
import time
import uuid
from typing import Any


BUNDLE_SKILL_NAMES: tuple[str, ...] = (
    "paper-arsenal",
    "academic-writing",
    "paper-workbench",
    "paper-rigor",
    "code-release",
    "peer-anchor",
)

SKILL_SCRIPT_TARGETS: dict[str, tuple[str, ...]] = {
    "academic_writing_audit": ("academic-writing", "scripts", "audit_manuscript.py"),
    "paper_rigor_trace": ("paper-rigor", "scripts", "number_trace.py"),
    "paper_workbench_html": ("paper-workbench", "scripts", "build_review_html.py"),
    "paper_workbench_apply": ("paper-workbench", "scripts", "apply_decisions.py"),
    "paper_workbench_latexdiff": ("paper-workbench", "scripts", "latexdiff_runner.py"),
    "code_release_audit": ("code-release", "scripts", "release_audit.py"),
    "peer_anchor_cli": ("peer-anchor", "scripts", "peer_anchor_cli.py"),
}


def _locate_repo_skills_dir() -> Path:
    here = Path(__file__).resolve()
    for anc in here.parents[:3]:
        cand = anc / "skills"
        if all((cand / s / "SKILL.md").is_file() for s in BUNDLE_SKILL_NAMES):
            return cand
    return here.parents[2] / "skills"


def resolve_bundled_skills_dir() -> Path:
    """Return the authoritative physical directory holding all 6 bundled skills."""
    override = os.environ.get("ARSENAL_SKILL_ROOT", "").strip() or os.environ.get("FOUNDRY_SKILL_ROOT", "").strip()
    if override and Path(override).is_dir():
        return Path(override).resolve()
    repo_skills = _locate_repo_skills_dir()
    if all((repo_skills / s / "SKILL.md").is_file() for s in BUNDLE_SKILL_NAMES):
        return repo_skills
    return Path(__file__).resolve().parent / "_bundled_skills"


def _candidate_skill_roots() -> list[Path]:
    home = Path.home()
    pkg_bundled = Path(__file__).resolve().parent / "_bundled_skills"
    repo_skills = _locate_repo_skills_dir()
    repo_parent = repo_skills.parent.parent
    roots: list[Path] = []
    override = os.environ.get("ARSENAL_SKILL_ROOT", "").strip() or os.environ.get("FOUNDRY_SKILL_ROOT", "").strip()
    if override:
        roots.append(Path(override).expanduser().resolve())
    roots.extend(
        [
            repo_skills,
            pkg_bundled,
            repo_parent / "academic-writing" / "skills",
            repo_parent / "peer-anchor" / "skills",
            home / ".agents" / "skills",
            home / ".claude" / "skills",
            home / ".codex" / "skills",
        ]
    )
    return roots


def discover_sibling_scripts() -> dict[str, str]:
    """Locate bundled or installed scripts from `academic-writing` and `peer-anchor` atomically when possible."""
    for root in _candidate_skill_roots():
        if all(root.joinpath(*rel_parts).is_file() for rel_parts in SKILL_SCRIPT_TARGETS.values()):
            return {key: str(root.joinpath(*rel_parts)) for key, rel_parts in SKILL_SCRIPT_TARGETS.items()}
    found: dict[str, str] = {}
    for key, rel_parts in SKILL_SCRIPT_TARGETS.items():
        for root in _candidate_skill_roots():
            candidate = root.joinpath(*rel_parts)
            if candidate.is_file():
                found[key] = str(candidate)
                break
    return found


def _render_standalone_workbench_fallback_html(review_bundle: dict[str, Any]) -> str:
    """Render a clean, XSS-safe standalone HTML review workbench when sibling `paper-workbench` is not installed."""
    import html as html_mod

    title = html_mod.escape(str(review_bundle.get("title", "Harmonized Research Workbench")))
    cards: list[str] = []
    for p in review_bundle.get("proposals") or []:
        pid = html_mod.escape(str(p.get("proposal_id", "")))
        sev = html_mod.escape(str(p.get("severity", "info")))
        cat = html_mod.escape(str(p.get("category", "")))
        why = html_mod.escape(str(p.get("why", "")))
        act = html_mod.escape(str(p.get("triage_action", "")))
        cards.append(
            f"<div class='card sev-{sev}'><strong>[{pid}] ({sev} · {cat})</strong><p>{why}</p><small>{act}</small></div>"
        )
    body_html = "\n".join(cards) if cards else "<p class='ok'>0 blocking issues — all executed checks passed.</p>"
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        f"<title>{title}</title>"
        "<style>body{font-family:system-ui,sans-serif;max-width:920px;margin:2rem auto;padding:0 1rem;color:#181816;background:#f7f6f2}"
        ".card{background:#fff;border:1px solid #dedbd2;border-radius:8px;padding:12px 16px;margin:10px 0}"
        ".sev-must_fix{border-left:4px solid #b91c1c}.sev-should_fix{border-left:4px solid #d97706}.ok{color:#15803d;font-weight:600}</style>"
        f"</head><body><h1>{title}</h1>{body_html}</body></html>\n"
    )


def _sibling_verdict(key: str, run: dict[str, Any]) -> tuple[str, str]:
    """Interpret process health separately from the verdict inside a report."""
    if not run.get("available"):
        return "BLOCKED", f"Verifier {key} is unavailable."
    if run.get("returncode") != 0:
        return "FAIL", f"Verifier {key} exited with code {run.get('returncode')}."
    try:
        data = json.loads(run["stdout"])
        if key == "peer_anchor_tex_fingerprint":
            count = data["peer_fingerprint"]["k_effective"]
            if type(count) is not int or count < 0 or not isinstance(data["candidate_calibration"], dict):
                raise ValueError
            return ("EXECUTED" if count >= 5 else "INSUFFICIENT_SOURCES"), ""
        if key == "paper_rigor_design":
            design = data["empirical_design_audit"]
            if not isinstance(design["passed"], bool):
                raise ValueError
            bad_manifest_states = {"CONTRADICTED", "SOURCE_MISSING", "UNBOUND", "AMBIGUOUS"}
            verdicts_raw = data.get("verdicts") if isinstance(data.get("verdicts"), list) else []
            if run.get("manifest_mode") and len(verdicts_raw) == 0:
                return "FAIL", "Numerical provenance manifest produced 0 verified items (empty or invalid trace.json)."
            bad_v = next((v for v in verdicts_raw if isinstance(v, dict) and v.get("status") in bad_manifest_states), None)
            if bad_v is not None and run.get("manifest_mode"):
                if not design["passed"]:
                    return "FAIL", (
                        f"Numerical provenance [{bad_v.get('status')}] {bad_v.get('item_id')}; and empirical design "
                        f"{design.get('detected_or_requested_design', 'unknown')} missing {design.get('missing_identification_obligations', [])}."
                    )
                return "FAIL", f"Numerical provenance [{bad_v.get('status')}] {bad_v.get('item_id')}: {bad_v.get('detail')}"
            if not design["passed"]:
                return "FAIL", (f"Review inferred design {design.get('detected_or_requested_design', 'unknown')} "
                                f"and missing obligations {design.get('missing_identification_obligations', [])}.")
        else:
            items = data["findings" if key == "academic_writing_audit" else "issues"]
            if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
                raise ValueError
            if any(str(item.get("severity")).lower() in {"error", "critical"} for item in items):
                return "FAIL", f"Verifier {key} reported errors."
            if key == "academic_writing_audit":
                ref_err = next((it for it in items if str(it.get("rule_id")) in {"AW902", "AW903"}), None)
                if ref_err is not None:
                    return "FAIL", f"[{ref_err.get('rule_id')}] {ref_err.get('message')}"
        if data.get("passed") is False:
            return "FAIL", f"Verifier {key} reported failure."
    except (TypeError, ValueError, KeyError):
        return "BLOCKED", f"Missing or malformed verdict from {key}."
    return "PASS", ""


_STANDARD_MANUSCRIPT_SUBDIRS: tuple[str, ...] = ("paper", "manuscript", "paper_draft", "tex", "latex")
_SKIP_MANUSCRIPT_SUBDIRS: set[str] = {
    ".git",
    ".foundry",
    ".venv",
    "venv",
    "env",
    ".lake",
    "__pycache__",
    ".pytest_cache",
    "node_modules",
    "archive",
    "archives",
    "legacy",
    "deprecated",
    "history",
    "reviews",
    "candidates",
    "peers",
    "tex_src",
    "deliveries",
    "experiments",
    "foundry_experiments",
    "code",
    "src",
    "scripts",
    "tests",
    "data",
    "results",
}
_AUX_MAIN_STEMS: tuple[str, ...] = ("supplement", "appendix", "response", "rebuttal", "cover_letter")


def _pick_main_tex_in_dir(tex_dir: Path) -> Path | None:
    """Select the primary `\\documentclass` manuscript `.tex` file inside `tex_dir` without venue-specific hardcoding."""
    try:
        if not tex_dir.is_dir():
            return None
        candidates = sorted(tex_dir.glob("*.tex"))
    except OSError:
        return None
    if not candidates:
        return None
    exact_main = next((f for f in candidates if f.name.lower() in {"main.tex", "paper.tex", "manuscript.tex"}), None)
    if exact_main is not None:
        return exact_main
    suffixed = [f for f in candidates if f.stem.lower().endswith("_main")]
    if len(suffixed) == 1:
        return suffixed[0]
    doc_files = [
        f for f in candidates if r"\documentclass" in f.read_text(encoding="utf-8", errors="ignore")
    ]
    if len(doc_files) == 1:
        return doc_files[0]
    if len(doc_files) > 1:
        non_aux = [
            f for f in doc_files if not any(f.stem.lower().startswith(p) for p in _AUX_MAIN_STEMS)
        ]
        if len(non_aux) == 1:
            return non_aux[0]
    return None


def locate_active_manuscript_tex(project_dir: Path) -> tuple[Path, Path, Path | None]:
    """Return `(project_root, paper_dir, main_tex)` generically for any project layout."""
    raw_dir = project_dir.resolve()
    if raw_dir.name.lower() in set(_STANDARD_MANUSCRIPT_SUBDIRS) and any(raw_dir.glob("*.tex")):
        return raw_dir.parent, raw_dir, _pick_main_tex_in_dir(raw_dir)

    p_dir = raw_dir
    for sub_name in _STANDARD_MANUSCRIPT_SUBDIRS:
        sub = p_dir / sub_name
        if sub.is_dir():
            m = _pick_main_tex_in_dir(sub)
            if m is not None:
                return p_dir, sub, m

    root_main = _pick_main_tex_in_dir(p_dir)
    if root_main is not None:
        return p_dir, p_dir, root_main

    if p_dir.is_dir():
        child_hits: list[tuple[Path, Path]] = []
        try:
            p_children = sorted(p_dir.iterdir())
        except OSError:
            p_children = []
        for child in p_children:
            try:
                if child.is_symlink() or not child.is_dir():
                    continue
            except OSError:
                continue
            c_low = child.name.lower()
            if c_low.startswith(".") or c_low in _SKIP_MANUSCRIPT_SUBDIRS:
                continue
            m = _pick_main_tex_in_dir(child)
            if m is not None:
                child_hits.append((child, m))
        if len(child_hits) == 1:
            return p_dir, child_hits[0][0], child_hits[0][1]

    fallback_paper = next((p_dir / n for n in _STANDARD_MANUSCRIPT_SUBDIRS if (p_dir / n).is_dir()), p_dir)
    return p_dir, fallback_paper, None


def run_harmonized_cross_repo_check(
    project_dir: Path,
    venue: str = "icml",
    before_tex_path: Path | None = None,
    old_git_rev: str = "",
    ai_assisted: bool = True,
    global_litdb_path: Path | None = None,
    draft: bool = False,
    peers_dir: Path | None = None,
    design: str = "auto",
    manifest_path: Path | None = None,
    results_paths: list[Path] | None = None,
) -> dict[str, Any]:
    """Run one-command end-to-end deterministic audit across `PaperArsenal` (`arsenal check`).

    Writes all machine reports and `workbench.html` strictly outside `paper/` (under `.foundry/reports/`)
    without polluting parent folders, plus a Markdown checkpoint summary.
    """
    from paper_arsenal.canon.tex_fingerprint import _select_main_virtual_tex, flatten_virtual_tex, load_virtual_tex_tree_from_path
    from paper_arsenal.craft.structure_and_math import audit_macro_structure_and_supplement, audit_math_cognitive_load
    from paper_arsenal.formal.lean_bridge import (
        _strip_lean_comments,
        audit_anti_mathiness_suite,
        extract_lean_megatheorems,
        extract_lean_theorem_names,
        verify_latex_to_lean_statement_alignment,
        verify_lean4_file,
    )
    from paper_arsenal.lifecycle.engine import build_structural_crosswalk
    from paper_arsenal.scholar.citations import (
        audit_bibliography_hygiene,
        audit_related_work_laundry_list,
        verify_bib_entries_doi_and_title,
    )
    from paper_arsenal.scholar.evidence_matrix import EvidenceMatrixManager
    from paper_arsenal.submission.compliance import audit_submission_compliance
    from paper_arsenal.submission.levers import diagnose_abstract_and_champion_kit
    from paper_arsenal.visuals.fig_lint import audit_manuscript_visuals_and_tells

    p_dir, paper_dir, main_tex = locate_active_manuscript_tex(project_dir)
    reports_dir = p_dir / ".foundry" / "reports"
    git_cfg = p_dir / ".git" / "config"
    is_overleaf_root = (
        paper_dir == p_dir
        and git_cfg.is_file()
        and "overleaf.com" in git_cfg.read_text(encoding="utf-8", errors="ignore").lower()
    )
    if is_overleaf_root:
        import hashlib as _hashlib

        p_hash = _hashlib.sha256(str(p_dir).encode("utf-8")).hexdigest()[:8]
        reports_dir = Path.home() / ".foundry" / "reports" / f"{p_dir.name}_{p_hash}"
    reports_dir.mkdir(parents=True, exist_ok=True)
    if main_tex is not None:
        vtree = load_virtual_tex_tree_from_path(main_tex)
        vfiles = vtree.get("files") or {}
        m_key = _select_main_virtual_tex(vfiles, vtree.get("preferred_main"))
        tex_source = flatten_virtual_tex(vfiles, m_key) if m_key else main_tex.read_text(encoding="utf-8", errors="ignore")
    else:
        tex_source = ""

    bib_candidates = sorted(paper_dir.rglob("*.bib")) if main_tex else []
    bib_source = "\n".join(b.read_text(encoding="utf-8", errors="ignore") for b in bib_candidates)

    skip_scan_dirs = {".git", ".lake", ".venv", "venv", "node_modules", "__pycache__", ".foundry", ".arsenal", "pdf_inbox", ".pytest_cache"}
    pdf_inbox_ingest: dict[str, Any] = {"ingested_count": 0, "ingested": [], "unmatched_files": []}
    if (p_dir / "pdf_inbox").is_dir():
        from paper_arsenal.scholar.vault import ScholarVault

        local_vault = ScholarVault(p_dir / ".foundry" / "vault")
        pdf_inbox_ingest = local_vault.ingest_pdf_inbox(p_dir, bib_text=bib_source)
    py_blobs: list[str] = []
    for py_f in sorted(p_dir.rglob("*.py"))[:30]:
        if py_f.is_file() and not any(pt in skip_scan_dirs for pt in py_f.relative_to(p_dir).parts) and py_f.stat().st_size <= 200_000:
            py_blobs.append(py_f.read_text(encoding="utf-8", errors="ignore"))
    code_blob = "\n".join(py_blobs)
    readme_fp = next((p_dir / nm for nm in ("README.md", "readme.md") if (p_dir / nm).is_file()), None)
    readme_txt = readme_fp.read_text(encoding="utf-8", errors="ignore") if readme_fp else ""

    ev_mgr = EvidenceMatrixManager(p_dir, global_litdb_path=global_litdb_path)
    has_active_matrix = ev_mgr.matrix_jsonl.is_file()
    cold_gate = ev_mgr.run_cold_session_paragraph_audit(tex_source, require_matrix_coverage=has_active_matrix)
    cold_audit = cold_gate.to_dict()

    lean_files = [
        lf
        for lf in sorted(p_dir.rglob("*.lean"))
        if lf.is_file()
        and lf.name.lower() != "lakefile.lean"
        and not lf.name.startswith(".foundry_probe_")
        and not any(pt in skip_scan_dirs for pt in lf.relative_to(p_dir).parts)
    ]
    lean_source = "\n".join(lf.read_text(encoding="utf-8", errors="ignore") for lf in lean_files)
    mathiness = audit_anti_mathiness_suite(tex_source)
    lean_align = (
        verify_latex_to_lean_statement_alignment(tex_source, lean_source).to_dict()
        if lean_source.strip()
        else {"status": "SKIPPED", "summary": "No `.lean` files present in workspace (run `arsenal formal scaffold` to generate)."}
    )
    approved_mega_set: set[str] = set()
    # Security: NEVER trust candidate-writable files inside `formal/` or `.foundry/candidates/*/worktree/`.
    # Read PI-approved megatheorems strictly from the immutable outer project root's `.arsenal/approved_megatheorems.json`.
    auth_root = p_dir
    p_parts = p_dir.parts
    if len(p_parts) >= 4 and p_parts[-1] == "worktree" and p_parts[-3] == "candidates" and p_parts[-4] == ".foundry":
        auth_root = p_dir.parents[3]
    mega_cfg = auth_root / ".arsenal" / "approved_megatheorems.json"
    if mega_cfg.is_file() and not mega_cfg.is_symlink():
        try:
            m_data = json.loads(mega_cfg.read_text(encoding="utf-8", errors="replace"))
            if isinstance(m_data, dict) and isinstance(m_data.get("approved_megatheorems"), list):
                approved_mega_set.update(str(x) for x in m_data["approved_megatheorems"] if str(x).strip())
        except (OSError, ValueError):
            pass

    lean_compiler_checks: list[dict[str, Any]] = []
    if lean_files:
        import re as _re

        for lf in lean_files:
            lf_txt = lf.read_text(encoding="utf-8", errors="ignore")
            lf_clean = _strip_lean_comments(lf_txt)
            thm_names = extract_lean_theorem_names(lf_txt)
            if _re.search(r"\b(?:sorry|admit)\b", lf_clean):
                lean_compiler_checks.append(
                    {
                        "file": lf.relative_to(p_dir).as_posix(),
                        "status": "FAIL",
                        "summary": f"Lean 4 proof `{lf.name}` contains unproved `sorry` / `admit` placeholders.",
                    }
                )
            elif not thm_names:
                lean_compiler_checks.append(
                    {
                        "file": lf.relative_to(p_dir).as_posix(),
                        "status": "FAIL",
                        "summary": f"Lean 4 file `{lf.name}` declares zero `theorem` or `lemma` statements.",
                    }
                )
            else:
                c_res = verify_lean4_file(lf, theorem_names=thm_names, approved_megatheorems=approved_mega_set).to_dict()
                c_res["file"] = lf.relative_to(p_dir).as_posix()
                lean_compiler_checks.append(c_res)

    bib_hygiene = audit_bibliography_hygiene(tex_source, bib_source, target_venue=venue) if bib_source else {}
    bib_doi_gate = verify_bib_entries_doi_and_title(bib_source, online_lookup=False).to_dict() if bib_source else {}
    rw_laundry = audit_related_work_laundry_list(tex_source)
    visuals = audit_manuscript_visuals_and_tells(tex_source, venue=venue, readme_text=readme_txt, code_text=code_blob)
    champion = diagnose_abstract_and_champion_kit(tex_source)
    # Check manuscript's OWN AI disclosure (never auto-inject generated text to bypass compliance!)
    compliance = audit_submission_compliance(
        tex_source,
        venue=venue,
        ai_assisted=ai_assisted and not draft,
    ).to_dict()
    disclosure = "DEFERRED_TO_AUTHOR" if draft else ("CHECKED" if ai_assisted else "NOT_REQUESTED")
    if not tex_source.strip():
        compliance = {"status": "BLOCKED", "summary": "No unambiguous, nonempty manuscript found."}
    if compliance["status"] == "BLOCKED" and disclosure == "CHECKED":
        disclosure = "NOT_RUN"
    if peers_dir is None:
        legacy_peers = p_dir / "reviews" / "peers" / "tex_src"
        sandbox_peers = p_dir / ".foundry" / "peers" / "tex_src"
        peers_dir = legacy_peers if legacy_peers.is_dir() else sandbox_peers
    has_peers = peers_dir.is_dir() and any(
        f.is_file() and f.name.lower().endswith((".tex", ".tgz", ".gz", ".tar"))
        for f in peers_dir.rglob("*")
    )
    peer_args = ["--peer-tex-dir", str(peers_dir)] if has_peers else []

    supp_tex_file = next(
        (
            f
            for f in sorted(paper_dir.glob("*.tex"))
            if main_tex is not None
            and f != main_tex
            and any(tok in f.stem.lower() for tok in ("supplement", "supp", "appendix"))
        ),
        None,
    )
    supp_tex_source = supp_tex_file.read_text(encoding="utf-8", errors="ignore") if supp_tex_file else ""
    compiled_pdf_file = (
        main_tex.with_suffix(".pdf")
        if (main_tex is not None and main_tex.with_suffix(".pdf").is_file())
        else None
    )
    macro_structure = (
        audit_macro_structure_and_supplement(
            tex_source,
            supplement_tex=supp_tex_source,
            venue=venue,
            peer_tex_dir=peers_dir if has_peers else None,
            compiled_pdf=compiled_pdf_file,
        )
        if tex_source.strip()
        else {}
    )
    math_diet = (
        audit_math_cognitive_load(tex_source, peer_tex_dir=peers_dir if has_peers else None)
        if tex_source.strip()
        else {}
    )

    sibling_results: dict[str, Any] = {}
    resolved_manifest: Path | None = None
    discovered_res_files: list[Path] = []
    if manifest_path is not None:
        resolved_manifest = manifest_path.expanduser().resolve()
    elif results_paths:
        discovered_res_files = [Path(rp).expanduser().resolve() for rp in results_paths]
    else:
        for cand_m in (p_dir / "trace.json", p_dir / ".foundry" / "trace.json"):
            if cand_m.is_file():
                resolved_manifest = cand_m
                break
        if resolved_manifest is None:
            for res_sub in ("results", "outputs"):
                sub_fp = p_dir / res_sub
                if sub_fp.is_dir():
                    discovered_res_files.extend(sorted(sub_fp.rglob("*.csv")))
                    discovered_res_files.extend(sorted(sub_fp.rglob("*.json")))

    scanned_res_files = discovered_res_files[:24]
    if main_tex is not None:
        sibling_results["academic_writing_audit"] = run_sibling_script(
            "academic_writing_audit",
            [str(main_tex), "--follow-inputs", "--json", "--venue", venue, *peer_args],
        )
        rigor_args = [str(main_tex), "--follow-inputs", "--design", design, "--project-root", str(p_dir), "--json"]
        if resolved_manifest is not None:
            rigor_args.extend(["--manifest", str(resolved_manifest)])
        elif scanned_res_files:
            rigor_args.extend(["--results", *[str(rf) for rf in scanned_res_files]])
        rigor_run = run_sibling_script("paper_rigor_trace", rigor_args)
        rigor_run["manifest_mode"] = resolved_manifest is not None
        sibling_results["paper_rigor_design"] = rigor_run
    code_args = [str(p_dir), "--json"] + (["--paper", str(main_tex)] if main_tex is not None else [])
    sibling_results["code_release_audit"] = run_sibling_script("code_release_audit", code_args)
    if has_peers and main_tex is not None:
        sibling_results["peer_anchor_tex_fingerprint"] = run_sibling_script(
            "peer_anchor_cli",
            ["tex-fingerprint", "--tex-dir", str(peers_dir), "--venue", venue, "--candidate", str(main_tex)],
        )

    crosswalk_obj: dict[str, Any] = {}
    if before_tex_path is not None and before_tex_path.is_file() and tex_source:
        crosswalk_obj = build_structural_crosswalk(
            before_tex_path.read_text(encoding="utf-8", errors="ignore"),
            tex_source,
        )

    # Synthesize triage proposals into `aw.review/1` (+ v2 fields) and build `workbench.html`
    triage_items: list[dict[str, Any]] = []
    for v_msg in cold_gate.evidence.get("violations", []):
        triage_items.append({"category": "evidence_matrix", "severity": "must_fix", "why": v_msg})
    for msg in mathiness.get("issues", []):
        triage_items.append({"category": "anti_mathiness", "severity": "must_fix", "why": msg})
    if lean_align.get("status") == "FAIL":
        for l_msg in lean_align.get("evidence", {}).get("issues", ["LaTeX-to-Lean alignment failed."]):
            triage_items.append({"category": "lean_alignment", "severity": "must_fix", "why": l_msg})
    for lc_item in lean_compiler_checks:
        if lc_item.get("status") != "PASS":
            triage_items.append(
                {
                    "category": "lean4_compiler",
                    "severity": "must_fix",
                    "why": str(lc_item.get("summary") or f"Lean 4 compiler verification status={lc_item.get('status')} (must be PASS)."),
                }
            )
    if bib_doi_gate.get("status") == "FAIL":
        for d_msg in bib_doi_gate.get("evidence", {}).get("mismatches", ["BibTeX DOI/title mismatch."]):
            triage_items.append({"category": "bib_doi_verify", "severity": "must_fix", "why": d_msg})
    if rw_laundry.get("laundry_list_detected", False):
        triage_items.append({"category": "related_work", "severity": "should_fix", "why": rw_laundry.get("recommendation", "")})
    for t_msg in visuals.get("table_issues", []) + visuals.get("figure_issues", []) + visuals.get("five_surface_ai_tells", []):
        triage_items.append({"category": "visual_or_table", "severity": "should_fix", "why": t_msg})
    for s_find in macro_structure.get("findings", []):
        sev_map = "must_fix" if s_find.get("severity") == "must_fix" else "should_fix"
        triage_items.append({"category": "macro_structure", "severity": sev_map, "why": s_find.get("message", "")})
    for m_pres in math_diet.get("prescriptions", []):
        triage_items.append({"category": "math_diet", "severity": "should_fix", "why": m_pres.get("action", "")})
    for c_msg in compliance.get("evidence", {}).get("violations", []):
        triage_items.append({"category": "submission_compliance", "severity": "must_fix", "why": c_msg})
    blocked = compliance["status"] == "BLOCKED"
    if blocked:
        triage_items.append({"category": "prerequisite", "severity": "must_fix", "why": compliance["summary"]})
    numerical_provenance: dict[str, Any] = {
        "mode": "manifest_failed" if resolved_manifest is not None else ("discovery_scan" if scanned_res_files else "design_only"),
        "manifest_path": str(resolved_manifest) if resolved_manifest is not None else "",
        "results_scanned": [str(rf) for rf in scanned_res_files],
        "results_skipped_count": max(0, len(discovered_res_files) - len(scanned_res_files)),
        "verdicts": [],
    }
    rigor_stdout = (sibling_results.get("paper_rigor_design") or {}).get("stdout") or ""
    if rigor_stdout.strip().startswith("{"):
        try:
            rigor_json = json.loads(rigor_stdout)
            v_list = rigor_json.get("verdicts") if isinstance(rigor_json.get("verdicts"), list) else []
            numerical_provenance["verdicts"] = v_list
            if resolved_manifest is not None:
                bad_cnt = 0
                for v_it in v_list:
                    if isinstance(v_it, dict) and v_it.get("status") in {"CONTRADICTED", "SOURCE_MISSING", "UNBOUND", "AMBIGUOUS"}:
                        bad_cnt += 1
                        triage_items.append(
                            {
                                "category": "number_provenance",
                                "severity": "must_fix",
                                "why": f"[{v_it.get('status')}] {v_it.get('item_id')} ({v_it.get('displayed')}): {v_it.get('detail')}",
                            }
                        )
                if len(v_list) > 0 and bad_cnt == 0:
                    numerical_provenance["mode"] = "manifest_certified"
            elif scanned_res_files:
                for v_it in v_list:
                    if isinstance(v_it, dict) and v_it.get("status") in {"UNMATCHED", "AMBIGUOUS"}:
                        triage_items.append(
                            {
                                "category": "number_provenance",
                                "severity": "should_fix",
                                "why": f"[{v_it.get('status')}] {v_it.get('displayed')} in {v_it.get('path')}: {v_it.get('detail')}",
                            }
                        )
            ed_audit = rigor_json.get("empirical_design_audit")
            if isinstance(ed_audit, dict) and ed_audit.get("passed") is False:
                triage_items.append(
                    {
                        "category": "empirical_design",
                        "severity": "must_fix",
                        "why": (
                            f"Review inferred design {ed_audit.get('detected_or_requested_design', 'unknown')} "
                            f"and missing obligations {ed_audit.get('missing_identification_obligations', [])}."
                        ),
                    }
                )
        except json.JSONDecodeError:
            pass

    aw_stdout = (sibling_results.get("academic_writing_audit") or {}).get("stdout") or ""
    if aw_stdout.strip().startswith("{"):
        try:
            aw_json = json.loads(aw_stdout)
            for aw_f in aw_json.get("findings") or []:
                if isinstance(aw_f, dict) and str(aw_f.get("rule_id")) in {"AW902", "AW903"}:
                    triage_items.append(
                        {
                            "category": "broken_reference",
                            "severity": "must_fix",
                            "why": f"[{aw_f.get('rule_id')}] Line {aw_f.get('line')}: {aw_f.get('message')}",
                        }
                    )
        except json.JSONDecodeError:
            pass

    coverage = {}
    for key, run in sibling_results.items():
        status, reason = _sibling_verdict(key, run)
        coverage[key] = status
        if status == "BLOCKED":
            blocked = True
        already_surfaced = (
            (key == "paper_rigor_design" and any(it["category"] in {"number_provenance", "empirical_design"} and it["severity"] == "must_fix" for it in triage_items))
            or (key == "academic_writing_audit" and any(it["category"] == "broken_reference" and it["severity"] == "must_fix" for it in triage_items))
        )
        if reason and not already_surfaced:
            triage_items.append({"category": key, "severity": "must_fix", "why": reason})
    peer_status = coverage.get("peer_anchor_tex_fingerprint", "NOT_RUN" if has_peers else "NO_SOURCES")
    triage_items.sort(key=lambda x: x["severity"] != "must_fix")
    rel_tex = main_tex.relative_to(p_dir).as_posix() if main_tex else ""
    proposals: list[dict[str, Any]] = []
    for idx, item in enumerate(triage_items[:40], start=1):
        proposals.append(
            {
                "proposal_id": f"H-{idx:03d}",
                "kind": "triage",
                "category": item["category"],
                "severity": item["severity"],
                "section": rel_tex,
                "title": f"[{item['category']}] {item['why'][:78]}",
                "why": item["why"],
                "evidence": f"Detected by `arsenal check` ({venue}) deterministic gate.",
                "consequences": ["Resolve before final submission release sign-off."],
                "triage_action": "Fix upstream source / math / figure / evidence row and re-run `arsenal check`.",
                "edits": [],
            }
        )

    review_id = f"harmonize-{p_dir.name}-{int(time.time())}"
    review_bundle = {
        "schema_version": "aw.review/1",
        "review_id": review_id,
        "project_id": p_dir.name,
        "title": f"Harmonized Cross-Repo Audit — {p_dir.name} ({venue.upper()})",
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "mode": "draft_review",
        "audit_scope": {"venue": venue, "disclosure": disclosure, "peer_fingerprint": peer_status,
                        "doi_online_verified": False, "verifiers": coverage},
        "crosswalk": crosswalk_obj,
        "sources": [{"path": rel_tex}] if main_tex else [],
        "comments": [],
        "proposals": proposals,
    }
    review_json_path = reports_dir / "harmonized_review.json"
    review_json_path.write_text(json.dumps(review_bundle, indent=2, ensure_ascii=False), encoding="utf-8")

    workbench_html_path = reports_dir / "workbench.html"
    wb_run = run_sibling_script(
        "paper_workbench_html",
        [str(review_json_path), "--project-root", str(p_dir), "--out", str(workbench_html_path)],
    )
    if not wb_run.get("available"):
        workbench_html_path.write_text(_render_standalone_workbench_fallback_html(review_bundle), encoding="utf-8")
        wb_ok = workbench_html_path.is_file()
    else:
        wb_ok = wb_run.get("returncode") == 0 and workbench_html_path.is_file()

    latexdiff_res: dict[str, Any] = {"available": False, "skipped": True}
    if old_git_rev and main_tex is not None:
        diff_out = reports_dir / "latexdiff.tex"
        latexdiff_res = run_sibling_script(
            "paper_workbench_latexdiff",
            [str(main_tex), "--old-rev", old_git_rev, "--out", str(diff_out)],
        )

    must_fix_count = sum(1 for it in triage_items if it["severity"] == "must_fix") + (0 if wb_ok else 1)
    status = "BLOCKED" if blocked else ("FAIL" if must_fix_count else ("DRAFT_PASS" if draft else "PASS"))
    checkpoint_lines = [
        f"# Harmonized Research Checkpoint — `{p_dir.name}` (`{venue.upper()}`)",
        "",
        f"- **Main TeX**: `{rel_tex or '(none)'}`",
        f"- **Local gates**: `{status}`",
        f"- **AI disclosure**: `{disclosure}`",
        f"- **Peer fingerprint**: `{peer_status}`",
        "- **Online DOI verification**: UNVERIFIED",
        *[f"- **{key}**: `{value}`" for key, value in coverage.items()],
        f"- **Must-Fix Blockers**: `{must_fix_count}` | **Total Triage Items**: `{len(triage_items)}`",
        f"- **Cold Evidence Audit**: `{cold_gate.status}`",
        f"- **Anti-Mathiness Suite**: `{'PASS' if mathiness.get('passed') else 'FAIL'}`",
        f"- **Visual/Table/Figure-1 Audit**: `{'PASS' if visuals.get('passed') else 'FAIL'}`",
        f"- **Submission Compliance**: `{compliance.get('status', 'UNKNOWN')}`",
        f"- **Interactive Workbench HTML**: `{workbench_html_path.as_posix()}` (`rc={wb_run.get('returncode', 'N/A')}`)",
        "",
    ]
    checkpoint_md_path = reports_dir / "harmonized_checkpoint.md"
    checkpoint_md_path.write_text("\n".join(checkpoint_lines), encoding="utf-8")

    return {
        "project_dir": str(p_dir),
        "venue": venue,
        "must_fix_count": must_fix_count,
        "total_triage_items": len(triage_items),
        "passed": must_fix_count == 0 and not blocked,
        "status": status,
        "draft": draft,
        "requested_design": design,
        "main_tex": rel_tex,
        "disclosure_status": disclosure,
        "peer_calibration": peer_status,
        "doi_online_verified": False,
        "verifier_statuses": coverage,
        "numerical_provenance": numerical_provenance,
        "reports": {
            "review_json": str(review_json_path),
            "workbench_html": str(workbench_html_path) if workbench_html_path.is_file() else "",
            "checkpoint_md": str(checkpoint_md_path),
        },
        "cold_evidence_audit": cold_audit,
        "pdf_inbox_ingest": pdf_inbox_ingest,
        "anti_mathiness": mathiness,
        "lean_statement_alignment": lean_align,
        "lean_compiler_checks": lean_compiler_checks,
        "bib_hygiene": bib_hygiene,
        "bib_doi_gate": bib_doi_gate,
        "related_work_audit": rw_laundry,
        "visuals_audit": visuals,
        "macro_structure": macro_structure,
        "math_cognitive_load": math_diet,
        "champion_kit": champion,
        "submission_compliance": compliance,
        "sibling_runs": sibling_results,
        "workbench_build": wb_run,
        "latexdiff": latexdiff_res,
    }


def run_sibling_script(script_key: str, args: list[str], timeout: int = 60) -> dict[str, Any]:
    """Invoke a discovered `academic-writing` or `peer-anchor` CLI script seamlessly (UTF-8 safe on Windows/Linux)."""
    discovered = discover_sibling_scripts()
    if script_key not in discovered:
        return {"available": False, "script_key": script_key, "reason": "Sibling skill script not installed."}
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    try:
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", "-s", discovered[script_key]] + args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=timeout,
            check=False,
        )
        return {
            "available": True,
            "script_path": discovered[script_key],
            "returncode": proc.returncode,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "available": True,
            "script_path": discovered[script_key],
            "returncode": 124,
            "stdout": "",
            "stderr": f"Sibling script `{script_key}` timed out after {timeout}s: {exc}",
        }


def log_run_to_mlflow_filestore(
    mlflow_dir: Path,
    experiment_name: str,
    run_name: str,
    params: dict[str, Any],
    metrics: dict[str, float],
    tags: dict[str, str] | None = None,
) -> dict[str, str]:
    """Log experiment params/metrics to file-store MLflow (zero login-node daemon; stdlib fallback if `mlflow` absent)."""
    mlflow_dir.mkdir(parents=True, exist_ok=True)
    try:
        import mlflow  # type: ignore[import-not-found]

        mlflow.set_tracking_uri(mlflow_dir.resolve().as_uri())
        mlflow.set_experiment(experiment_name)
        with mlflow.start_run(run_name=run_name) as run:
            mlflow.log_params(params)
            mlflow.log_metrics(metrics)
            if tags:
                mlflow.set_tags(tags)
            return {"engine": "mlflow_sdk", "run_id": run.info.run_id, "store": str(mlflow_dir)}
    except ImportError:
        pass

    # MLflow-compatible local file-store directory layout (`0/<run_id>/{meta.yaml,params/,metrics/,tags/}`)
    exp_dir = mlflow_dir / "0"
    run_id = uuid.uuid4().hex
    run_dir = exp_dir / run_id
    for sub in ("params", "metrics", "tags", "artifacts"):
        (run_dir / sub).mkdir(parents=True, exist_ok=True)

    ts_ms = int(time.time() * 1000)
    (run_dir / "meta.yaml").write_text(
        "\n".join(
            [
                f"artifact_uri: {(run_dir / 'artifacts').as_posix()}",
                f"end_time: {ts_ms}",
                "experiment_id: '0'",
                "lifecycle_stage: active",
                f"run_id: {run_id}",
                f"run_name: {run_name}",
                f"start_time: {ts_ms}",
                "status: 3",
                "",
            ]
        ),
        encoding="utf-8",
    )
    for k, v in params.items():
        (run_dir / "params" / str(k)).write_text(str(v), encoding="utf-8")
    for k, val in metrics.items():
        (run_dir / "metrics" / str(k)).write_text(f"{ts_ms} {float(val)} 0\n", encoding="utf-8")
    for k, v in {"experiment_name": experiment_name, **(tags or {})}.items():
        (run_dir / "tags" / str(k)).write_text(str(v), encoding="utf-8")
    return {"engine": "filestore_compat", "run_id": run_id, "store": str(mlflow_dir)}
