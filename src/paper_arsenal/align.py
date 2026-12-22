"""Universal OS/HPC auto-discovery and 5-question Socratic project alignment (`arsenal align`).

Implements PaperArsenal's zero-rigidity "Drop-One-Link-to-Your-Agent" onboarding protocol:
1. Read-only environment & workspace discovery across Windows, macOS, Linux, and Slurm HPC
   (never hardcoding `$SCRATCH`, specific partitions, CUDA, Conda, or `paper/main.tex`).
2. Five adaptive, pre-filled Socratic interview questions so any researcher or co-author can
   align 1 or N projects in ~60 seconds (or pass `--defaults` for instant safe `advise` mode).
3. Human-readable `ALIGNMENT.md` + `.arsenal/alignment.json` contract separating user-chosen
   autonomy/taste from non-negotiable deterministic scientific integrity gates.
"""

from __future__ import annotations

import json
import math
import tempfile
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import time
from typing import Any, Callable

from paper_arsenal.autopilot.engine import onboard_project_to_foundry
from paper_arsenal.integrations import locate_active_manuscript_tex
from paper_arsenal.ledger.store import FoundryLedger


_VENUE_SIGNAL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ICML", re.compile(r"\bicml20\d\d\b|\\icmltitlerunning", re.I)),
    ("NeurIPS", re.compile(r"\bneurips_20\d\d\b|NeurIPS Paper Checklist", re.I)),
    ("ICLR", re.compile(r"\biclr20\d\d_conference\b|\\iclrfinalcopy", re.I)),
    ("CVPR", re.compile(r"\\usepackage(?:\[[^\]]*\])?\{cvpr\}|\\cvprPaperID", re.I)),
    ("ACL", re.compile(r"\\usepackage(?:\[[^\]]*\])?\{(?:acl|emnlp|naacl)\}|acl_natbib", re.I)),
    ("JASA", re.compile(r"JASA_template|\\spacingset\{|Journal of the American Statistical Association", re.I)),
    ("AoS", re.compile(r"\\documentclass(?:\[[^\]]*\])?\{imsart\}|Annals of Statistics", re.I)),
    ("Biometrika", re.compile(r"\\documentclass(?:\[[^\]]*\])?\{biometrika\}", re.I)),
    ("Management Science", re.compile(r"\\documentclass(?:\[[^\]]*\])?\{informs\d?\}|\\AREA\{", re.I)),
    ("Operations Research", re.compile(r"\\OR\{|Operations Research", re.I)),
    ("SIAM/ASA JUQ", re.compile(r"\\documentclass(?:\[[^\]]*\])?\{siamart\}|Uncertainty Quantification", re.I)),
)

_IGNORE_WORKSPACE_DIRS = {
    ".git",
    ".foundry",
    ".arsenal",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".pytest_cache",
    "node_modules",
    "cache",
    "tools",
    "quarantine",
    "archives",
    "archive",
    "legacy",
    "paperarsenal",
    "research-foundry",
    "academic-writing",
    "peer-anchor",
}

NON_NEGOTIABLE_INTEGRITY_GATES: tuple[dict[str, str], ...] = (
    {
        "gate_id": "G1_ORIGINAL_TREE_IMMUTABILITY",
        "rule": "Original user files outside `.foundry/` / `.arsenal/` are SHA-256 hashed before and after every step; zero in-place destructive edits.",
    },
    {
        "gate_id": "G2_NUMERICAL_AND_DENOMINATOR_PROVENANCE",
        "rule": "Every empirical number, rounding digit, and statistical denominator must reconcile with verified JSON/CSV/code outputs and order-shuffled recomputation.",
    },
    {
        "gate_id": "G3_FULLTEXT_CITATION_VERIFICATION",
        "rule": "Zero fabricated references or unread secondary citations; DOI/arXiv metadata and primary verbatim locators are verified mechanically.",
    },
    {
        "gate_id": "G4_THEOREM_AND_ASSUMPTION_FIDELITY",
        "rule": "Prose edits and Math-Diet simplifications preserve 100% of formal theorem/assumption quantifiers and inequalities without unscoped overclaims.",
    },
    {
        "gate_id": "G5_INDEPENDENT_ADVERSARIAL_REVIEW",
        "rule": "Reviewers and order-swapped blind judges run read-only (`--tools \"\"` / `-s read-only`), separated from the workspace Executor.",
    },
    {
        "gate_id": "G6_ZERO_UNAPPROVED_EXTERNAL_ACTIONS",
        "rule": "PaperArsenal never pushes to remote Git, submits manuscripts, or emails third parties autonomously at any autonomy tier.",
    },
)


def _probe_cmd_output(cmd: list[str], timeout: float = 4.0) -> str:
    exe = shutil.which(cmd[0])
    if not exe:
        return ""
    try:
        pr = subprocess.run(
            [exe, *cmd[1:]],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        return pr.stdout.strip() if pr.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _infer_project_profile(proj_dir: Path) -> dict[str, Any] | None:
    """Inspect a candidate project folder strictly read-only without executing any user code."""
    p_root, paper_dir, main_tex = locate_active_manuscript_tex(proj_dir)
    py_scripts = [
        p for p in proj_dir.glob("*.py") if p.is_file()
    ] + [
        p for d_name in ("src", "scripts", "code", "experiments") if (proj_dir / d_name).is_dir() for p in (proj_dir / d_name).glob("*.py")
    ]
    r_scripts = list(proj_dir.glob("*.R")) + list(proj_dir.glob("*.r"))
    bib_files = [p.relative_to(proj_dir).as_posix() for p in paper_dir.glob("*.bib")] if paper_dir.is_dir() else []
    result_files = [
        p.relative_to(proj_dir).as_posix()
        for p in proj_dir.glob("*.json")
        if p.name not in {"package.json", "plugin.json", "tsconfig.json"}
    ]
    for res_sub in ("results", "outputs", "runs", "tables"):
        if (proj_dir / res_sub).is_dir():
            for rf in list((proj_dir / res_sub).glob("*.json"))[:6] + list((proj_dir / res_sub).glob("*.csv"))[:6]:
                result_files.append(rf.relative_to(proj_dir).as_posix())

    if main_tex is None and not py_scripts and not r_scripts and not result_files:
        return None

    inferred_venue = "UNDETERMINED"
    section_count = 0
    has_placeholder = False
    title_guess = proj_dir.name

    if main_tex is not None and main_tex.is_file():
        tex_head = main_tex.read_text(encoding="utf-8", errors="ignore")[:35000]
        t_m = re.search(r"\\title(?:\[[^\]]*\])?\{([^{}\n]{3,180})\}", tex_head)
        if t_m:
            title_guess = re.sub(r"\s+", " ", t_m.group(1)).strip()
        for v_name, v_pat in _VENUE_SIGNAL_PATTERNS:
            if v_pat.search(tex_head):
                inferred_venue = v_name
                break
        if inferred_venue == "UNDETERMINED" and paper_dir.is_dir():
            sty_names = " ".join(p.name for p in list(paper_dir.glob("*.sty")) + list(paper_dir.glob("*.cls")))
            for v_name, v_pat in _VENUE_SIGNAL_PATTERNS:
                if v_pat.search(sty_names):
                    inferred_venue = v_name
                    break
        section_count = len(re.findall(r"\\section\*?\s*\{", tex_head))
        has_placeholder = bool(re.search(r"\b(?:TODO|TBD|FIXME)\b|\[EVIDENCE NEEDED\]", tex_head))

    has_rebuttal_letter = any(
        (proj_dir / n).exists() or (paper_dir / n).exists()
        for n in ("response_letter.tex", "rebuttal.md", "rebuttal.tex", "reviews.txt", "decision_letter.md")
    )
    if main_tex is None:
        stage = "explore_or_experiments"
    elif has_rebuttal_letter:
        stage = "post_review_revision"
    elif section_count >= 4 and not has_placeholder:
        stage = "pre_submit_overhaul"
    else:
        stage = "drafting_in_progress"

    protected_candidates: list[str] = []
    for cand in ("data/raw", "raw_data", "data", "archive", "legacy"):
        if (proj_dir / cand).exists():
            protected_candidates.append(cand)
    if main_tex is not None:
        protected_candidates.append("formal theorem/lemma mathematical statements")

    return {
        "project_id": re.sub(r"[^A-Za-z0-9._-]+", "-", proj_dir.name).strip("-").lower() or "project",
        "project_dir": str(p_root),
        "title_inferred": title_guess,
        "main_tex": main_tex.relative_to(p_root).as_posix() if main_tex else "",
        "inferred_venue": inferred_venue,
        "inferred_stage": stage,
        "section_count": section_count,
        "bib_files": bib_files[:5],
        "code_files_count": len(py_scripts) + len(r_scripts),
        "result_artifacts_sample": result_files[:8],
        "candidate_protected_paths": protected_candidates,
        "has_existing_state": (p_root / ".arsenal").is_dir() or (p_root / ".foundry").is_dir(),
    }


def infer_venue_for_dir(project_dir: Path, fallback: str = "ICML") -> str:
    """Infer target venue from `.tex`/`.sty`/`.cls` markers in `project_dir`, returning `fallback` if undetermined."""
    prof = _infer_project_profile(project_dir.expanduser().resolve())
    if prof and prof.get("inferred_venue") and prof["inferred_venue"] != "UNDETERMINED":
        return str(prof["inferred_venue"])
    return fallback


def discover_environment_and_workspace(target_dir: Path) -> dict[str, Any]:
    """Perform a fast, 100% read-only probe of OS, compute/Slurm, toolchains, agent CLIs, and research projects."""
    root = target_dir.expanduser().resolve()
    sys_name = platform.system().lower()
    os_kind = "windows" if sys_name.startswith("win") else ("macos" if sys_name == "darwin" else "linux")

    slurm_sbatch = shutil.which("sbatch") or ""
    slurm_partitions: list[str] = []
    if slurm_sbatch:
        sinfo_raw = _probe_cmd_output(["sinfo", "-h", "-o", "%P (%l)"])
        if sinfo_raw:
            slurm_partitions = [ln.strip() for ln in sinfo_raw.splitlines() if ln.strip()][:8]

    gpu_lines = _probe_cmd_output(["nvidia-smi", "-L"])
    local_gpu_count = len([ln for ln in gpu_lines.splitlines() if ln.strip().startswith("GPU ")]) if gpu_lines else 0

    toolchains = {
        "python": sys.version.split()[0],
        "uv": bool(shutil.which("uv")),
        "git": bool(shutil.which("git")),
        "gh": bool(shutil.which("gh")),
        "latexmk": bool(shutil.which("latexmk")),
        "pdflatex": bool(shutil.which("pdflatex")),
        "tectonic": bool(shutil.which("tectonic")),
        "Rscript": bool(shutil.which("Rscript")),
        "julia": bool(shutil.which("julia")),
        "lean4": bool(shutil.which("lean") or shutil.which("lake")),
    }
    agents = {
        "opus_claude": bool(shutil.which("claude")),
        "astra_codex": bool(shutil.which("codex")),
        "carbon_agy": bool(shutil.which("agy")),
    }
    installed_agent_names = [k for k, v in agents.items() if v]

    scratch_env = os.environ.get("SCRATCH", "").strip()
    recommended_data_root = scratch_env if (scratch_env and Path(scratch_env).is_dir()) else str(Path.home() / ".arsenal" / "workspace")

    discovered_projects: list[dict[str, Any]] = []
    if root.is_dir():
        direct = _infer_project_profile(root)
        if direct is not None and (direct["main_tex"] or (root / "paper").is_dir() or (root / "experiments").is_dir()):
            discovered_projects.append(direct)
        else:
            try:
                root_children = sorted(root.iterdir())
            except OSError:
                root_children = []
            for child in root_children:
                try:
                    if child.is_symlink() or not child.is_dir():
                        continue
                except OSError:
                    continue
                if child.name.startswith(".") or child.name.lower() in _IGNORE_WORKSPACE_DIRS:
                    continue
                try:
                    prof = _infer_project_profile(child)
                except OSError:
                    continue
                if prof is not None:
                    discovered_projects.append(prof)
                if len(discovered_projects) >= 15:
                    break

    compute_mode = "slurm_cluster" if slurm_sbatch else ("local_gpu_workstation" if local_gpu_count > 0 else "local_cpu_machine")
    return {
        "schema_version": "arsenal.discovery/2.1",
        "scanned_root": str(root),
        "host": {
            "os": os_kind,
            "platform": platform.platform(),
            "is_ssh_session": bool(os.environ.get("SSH_CONNECTION") or os.environ.get("SSH_TTY")),
            "tty_interactive": bool(sys.stdin.isatty() and sys.stdout.isatty()),
            "cpu_cores": os.cpu_count() or 1,
            "recommended_high_io_root": recommended_data_root,
        },
        "compute": {
            "mode": compute_mode,
            "slurm_available": bool(slurm_sbatch),
            "slurm_partitions_detected": slurm_partitions,
            "local_gpu_count": local_gpu_count,
        },
        "toolchains": toolchains,
        "agents": {
            "installed": agents,
            "cross_model_adversarial_ready": len(installed_agent_names) >= 2,
            "review_independence": "cross-vendor" if len(installed_agent_names) >= 2 else ("single-family-provisional" if installed_agent_names else "deterministic-only"),
        },
        "discovered_projects": discovered_projects,
        "non_negotiable_integrity_gates": list(NON_NEGOTIABLE_INTEGRITY_GATES),
    }


def build_socratic_interview_questions(discovery: dict[str, Any]) -> list[dict[str, Any]]:
    """Build the 5 adaptive, pre-filled Socratic alignment questions tailored to `discovery`."""
    projs = discovery.get("discovered_projects") or []
    proj_summary = (
        ", ".join(f"{p['project_id']} ({p['inferred_stage']}, venue={p['inferred_venue']})" for p in projs[:6])
        if projs
        else "(no existing manuscript detected yet — greenfield project mode)"
    )
    default_venues = {p["project_id"]: (p["inferred_venue"] if p["inferred_venue"] != "UNDETERMINED" else "ICML") for p in projs}
    compute_mode = (discovery.get("compute") or {}).get("mode", "local_cpu_machine")

    return [
        {
            "id": "Q1_projects_and_goal",
            "title_en": "Active Project(s), Lifecycle Stage & Immediate Goal",
            "title_zh": "确认纳管课题、当前阶段与近期首要目标",
            "prefilled_observation": f"Detected {len(projs)} candidate project(s): {proj_summary}.",
            "question_en": "Which project folder(s) should PaperArsenal manage right now, what stage is each in (explore / experiments / pre-submit overhaul / R&R rebuttal / camera-ready), and what is your #1 goal for this week?",
            "question_zh": "这次希望纳管哪几个课题目录？各自处于什么阶段（探索选题 / 补实验 / 投稿前大改打磨 / 审稿意见 R&R / 定稿排版），近期最想优先解决哪件事？",
            "default_value": [p["project_id"] for p in projs],
        },
        {
            "id": "Q2_target_venues",
            "title_en": "Target Journal or Conference",
            "title_zh": "目标投稿期刊或顶会",
            "prefilled_observation": f"Inferred venue hints from LaTeX styles/macros: {default_venues or 'none yet'}.",
            "question_en": "Please confirm or adjust the target venue for each active project (e.g., JASA, AoS, Management Science, SIAM/ASA JUQ, ICML, NeurIPS, ICLR, ACL).",
            "question_zh": "请确认各课题的目标期刊或会议（如 JASA、AoS、Management Science、SIAM/ASA JUQ、ICML、NeurIPS、ACL；未定可让我按稿件内容推荐）。",
            "default_value": default_venues,
        },
        {
            "id": "Q3_style_exemplars",
            "title_en": "Narrative & Rigor Exemplars",
            "title_zh": "文风与叙事标杆范文",
            "prefilled_observation": "PaperArsenal calibrates section structure, abstract math density, and figure layout against K=5..10 real accepted target-venue `.tex` papers.",
            "question_en": "Are there 1–3 specific papers (e.g., your group's published papers or favorite venue exemplars via arXiv IDs or a local `.tex` folder) whose exposition style we should honor, or should PaperArsenal auto-fetch recent accepted exemplars from your target venue?",
            "question_zh": "有没有 1–3 篇你或课题组特别欣赏的标杆论文（给 arXiv 号或本地 `.tex` 目录即可）用来对齐叙述节奏？如果没有，我就自动拉取目标刊会近年真论文源码作标杆。",
            "default_value": "auto_fetch_target_venue_peers",
        },
        {
            "id": "Q4_autonomy_and_budget",
            "title_en": "Autonomy Tier & Compute Budget",
            "title_zh": "自主推进档位与算力/调用预算",
            "prefilled_observation": f"Detected compute backend `{compute_mode}`.",
            "question_en": (
                "Choose your preferred autonomy tier:\n"
                "  (a) `advise` (Default, read-only audits, peer positioning & TUI/HTML reports — modifies zero drafts)\n"
                "  (b) `copilot` (Drafts candidate revisions/figures in isolated `.foundry/candidates` worktrees for review; pauses before heavy compute)\n"
                "  (c) `overnight` (Continuous `PaperArsenal` closed-loop revision & experiment cycle within an agreed agent-call & GPU-hour budget; original files remain untouched)"
            ),
            "question_zh": (
                "你希望采用哪一档自动化程度？\n"
                "  (a) `advise`（默认最稳妥：纯只读体检、同行对标与 TUI/HTML 汇报，绝不改任何文件）\n"
                "  (b) `copilot`（在隔离候选区生成改稿 Diff 与新图供你审阅，跑大实验前先请示）\n"
                "  (c) `overnight`（在设定 Token/GPU 预算内持续自主改稿、补实验、双盲互审晋升，原稿依然 100% 不动）"
            ),
            "default_value": {"tier": "advise", "max_agent_calls_per_project": 150, "max_gpu_hours_per_project": 24.0},
        },
        {
            "id": "Q5_protected_boundaries",
            "title_en": "Protected Files, Co-Author Sections & Privacy Boundaries",
            "title_zh": "严禁触碰的文件边界与隐私约束",
            "prefilled_observation": "Original repository files outside `.arsenal`/`.foundry` are always SHA-256 locked by default.",
            "question_en": "Are there specific raw datasets, co-author sections, locked theorem statements, or layout-only projects (`scope=layout_only`) that must carry extra restrictions?",
            "question_zh": "是否有特定的原始数据目录、合作者章节、已锁死定理或仅允许做排版检查（`layout_only`）的课题需要额外标注保护？",
            "default_value": {p["project_id"]: p["candidate_protected_paths"] for p in projs},
        },
    ]


def write_alignment_contract(
    workspace_dir: Path,
    discovery: dict[str, Any],
    answers: dict[str, Any] | None = None,
    ledger: FoundryLedger | None = None,
    register_in_ledger: bool = True,
) -> dict[str, Any]:
    """Persist human-readable `ALIGNMENT.md` and `.arsenal/alignment.json` (and optionally onboard projects into Ledger)."""
    w_dir = workspace_dir.expanduser().resolve()
    ans = answers or {}
    projs = discovery.get("discovered_projects") or []

    ids = [p["project_id"] for p in projs]
    if len(set(ids)) != len(ids):
        raise ValueError("Ambiguous discovered project IDs")
    registered = ledger.list_projects() if ledger is not None else []
    by_id = {p["project_id"]: p for p in registered}
    by_path = {Path(p["workspace_dir"]).resolve(): p for p in registered if p.get("workspace_dir")}
    if len(by_path) != len([p for p in registered if p.get("workspace_dir")]):
        raise ValueError("Multiple registrations for the same project directory")
    pending = []
    seen = set()
    aliases = {pid: pid for pid in ids}
    for p in projs:
        existing = by_path.get((w_dir / p["project_dir"]).resolve())
        if existing:
            alias = existing["project_id"]
            if alias in aliases and aliases[alias] != p["project_id"]:
                raise ValueError("Ambiguous registry ID")
            aliases[alias] = p["project_id"]
    chosen = ans.get("active_projects", ids)
    if not isinstance(chosen, (list, tuple, set)) or not set(chosen).issubset(aliases):
        raise ValueError("active_projects must list known project IDs")
    selected_ids = {aliases[k] for k in chosen}

    def overrides(name: str) -> dict[str, str]:
        result = {}
        for key, value in dict(ans.get(name) or {}).items():
            if key not in aliases or aliases[key] in result:
                raise ValueError(f"Unknown or conflicting project override: {key}")
            result[aliases[key]] = value
        return result

    venue_overrides = overrides("target_venues")
    scope_overrides = overrides("project_scopes")
    strict = ans.get("strict_layout_only", False)
    if type(strict) is not bool or any(v not in ("full", "layout_only") or
                                      (strict and v != "layout_only") for v in scope_overrides.values()):
        raise ValueError("Invalid or conflicting project scope")
    autonomy_tier = str(ans.get("autonomy_tier") or "advise").lower()
    if autonomy_tier not in {"advise", "copilot", "overnight"}:
        raise ValueError("Unknown autonomy tier")
    immediate_goal = str(ans.get("immediate_goal") or "Establish verified baseline audit, peer calibration, and actionable improvement backlog.")
    exemplars = ans.get("style_exemplars") or "auto_fetch_target_venue_peers"
    max_calls = ans.get("max_agent_calls_per_project", 150)
    raw_hours = ans.get("max_gpu_hours_per_project", 24.0)
    if type(max_calls) is not int or max_calls < 0 or type(raw_hours) not in (int, float):
        raise ValueError("Invalid budget type or negative call count")
    max_gpuh = float(raw_hours)
    if max_gpuh < 0 or not math.isfinite(max_gpuh):
        raise ValueError("GPU budget must be finite and nonnegative")
    previous_file = w_dir / ".arsenal" / "alignment.json"
    previous = {}
    if previous_file.is_file():
        prior = json.loads(previous_file.read_text(encoding="utf-8"))
        previous = {Path(x["project_dir"]).resolve(): x for x in prior["projects"]}
    aligned_projects: list[dict[str, Any]] = []
    for p in projs:
        pid = p["project_id"]
        if pid not in selected_ids:
            continue
        ven = venue_overrides.get(pid) or (p["inferred_venue"] if p["inferred_venue"] != "UNDETERMINED" else "ICML")
        sc = scope_overrides.get(pid) or ("layout_only" if strict else "full")
        path = (w_dir / p["project_dir"]).resolve()
        if not path.is_relative_to(w_dir) or path in seen or not path.is_dir():
            raise ValueError(f"Invalid or duplicate project directory: {path}")
        seen.add(path)
        prior_entry = previous.get(path, {})
        existing = by_path.get(path)
        if prior_entry.get("scope") == "layout_only":
            if scope_overrides.get(pid) == "full" or (existing and (existing.get("autopilot") or {}).get("scope") == "full"):
                raise ValueError("Cannot widen a protected alignment")
            sc = "layout_only"
        if pid in by_id and existing != by_id[pid]:
            raise ValueError(f"Project ID already belongs to another workspace: {pid}")
        if sc not in {"layout_only", "full"}:
            raise ValueError(f"Invalid project scope: {sc}")
        if existing:
            current = existing.get("autopilot") or {}
            old_scope = current.get("scope") or "full"
            if (pid in scope_overrides or ans.get("strict_layout_only")) and old_scope != sc:
                raise ValueError("Use a separate explicit scope migration for a registered project")
            if pid in venue_overrides and existing.get("target_venue") != ven:
                raise ValueError("Use retarget for a registered project")
            pid = existing["project_id"]
            ven = existing.get("target_venue") or ven
            sc = old_scope
            p = dict(p, title_inferred=existing.get("title") or p["title_inferred"],
                     inferred_stage=existing.get("stage") or p["inferred_stage"])
        entry = {
            "project_id": pid,
            "project_dir": str(path),
            "title": p["title_inferred"],
            "target_venue": ven,
            "stage": p["inferred_stage"],
            "scope": sc,
            "protected_boundaries": list(dict.fromkeys(prior_entry.get("protected_boundaries", []) + p["candidate_protected_paths"])),
        }
        aligned_projects.append(entry)
        if register_in_ledger and ledger is not None and not existing:
            pending.append(entry)

    state_dir = w_dir / ".arsenal"
    if state_dir.is_symlink():
        raise ValueError("Alignment directory must be local to the workspace")
    state_dir.mkdir(parents=True, exist_ok=True)
    for entry in pending:
        onboard_project_to_foundry(ledger, Path(entry["project_dir"]), venue=entry["target_venue"],
                                   project_id=entry["project_id"], title=entry["title"], scope=entry["scope"])

    def publish(path: Path, text: str) -> None:
        with tempfile.NamedTemporaryFile(mode="w", dir=state_dir, encoding="utf-8", delete=False) as tmp:
            tmp.write(text)
        Path(tmp.name).replace(path)

    contract = {
        "schema_version": "arsenal.alignment/2.1",
        "aligned_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "workspace_root": str(w_dir),
        "immediate_goal": immediate_goal,
        "autonomy_tier": autonomy_tier,
        "budget": {
            "max_agent_calls_per_project": max_calls,
            "max_gpu_hours_per_project": max_gpuh,
        },
        "style_exemplars": exemplars,
        "compute_environment": discovery.get("compute", {}),
        "host_environment": discovery.get("host", {}),
        "agents_environment": discovery.get("agents", {}),
        "projects": aligned_projects,
        "non_negotiable_integrity_gates": list(NON_NEGOTIABLE_INTEGRITY_GATES),
    }

    json_path = state_dir / "alignment.json"
    publish(json_path, json.dumps(contract, indent=2, ensure_ascii=False) + "\n")

    md_lines = [
        "# PaperArsenal — Workspace & Research Alignment Agreement (`ALIGNMENT.md`)",
        "",
        f"- **Aligned At (UTC)**: `{contract['aligned_at_utc']}`",
        f"- **Workspace Root**: `{w_dir}`",
        f"- **Host & Compute**: `{(discovery.get('host') or {}).get('os', 'unknown')}` · `{(discovery.get('compute') or {}).get('mode', 'local')}`",
        f"- **Review Independence**: `{(discovery.get('agents') or {}).get('review_independence', 'deterministic-only')}`",
        f"- **Agreed Autonomy Tier**: **`{autonomy_tier.upper()}`** (`max_calls={max_calls}/proj`, `max_gpu_hours={max_gpuh}/proj`)",
        f"- **Immediate Research Goal**: {immediate_goal}",
        f"- **Style & Peer Exemplars**: `{exemplars}`",
        "",
        "## 1. Aligned Active Projects",
        "",
        "| Project ID | Target Venue | Inferred Stage | Scope | Protected Boundaries |",
        "|---|---|---|---|---|",
    ]
    if aligned_projects:
        for ap in aligned_projects:
            b_str = ", ".join(ap["protected_boundaries"]) or "Original tree SHA-256 lock"
            md_lines.append(f"| `{ap['project_id']}` | {ap['target_venue']} | `{ap['stage']}` | `{ap['scope']}` | {b_str} |")
    else:
        md_lines.append("| *(greenfield)* | TBD | `explore` | `full` | Original tree SHA-256 lock |")

    md_lines.extend(
        [
            "",
            "## 2. Non-Negotiable Scientific Integrity Gates (Enforced in Code)",
            "",
            "> Autonomy controls what PaperArsenal may *execute*. Deterministic gates control what PaperArsenal will *certify*.",
            "",
        ]
    )
    for g in NON_NEGOTIABLE_INTEGRITY_GATES:
        md_lines.append(f"- **`{g['gate_id']}`**: {g['rule']}")

    md_lines.extend(
        [
            "",
            "## 3. Everyday Observability & Steering Commands",
            "",
            "```bash",
            "arsenal top                  # Live full-screen terminal dashboard (works natively over SSH & Windows)",
            "arsenal watch                # Scrollback/tmux-safe streaming progress monitor",
            "arsenal serve                # Token-protected 127.0.0.1 live web workbench (auto-forwarded in VS Code SSH)",
            "arsenal                      # Conversational bilingual PI terminal console",
            "```",
            "",
        ]
    )
    md_path = state_dir / "ALIGNMENT.md"
    publish(md_path, "\n".join(md_lines))

    return {
        "alignment_json": str(json_path),
        "alignment_md": str(md_path),
        "autonomy_tier": autonomy_tier,
        "aligned_projects_count": len(aligned_projects),
        "aligned_projects": aligned_projects,
    }


def run_interactive_alignment_wizard(
    workspace_dir: Path,
    ledger: FoundryLedger | None = None,
    input_fn: Callable[[str], str] | None = None,
    output_fn: Callable[[str], None] | None = None,
    register_in_ledger: bool = True,
) -> dict[str, Any]:
    """Run an interactive terminal alignment interview when invoked by a human in TTY."""
    inp = input_fn or input
    out = output_fn or print

    disc = discover_environment_and_workspace(workspace_dir)
    questions = build_socratic_interview_questions(disc)
    host = disc["host"]
    comp = disc["compute"]
    out(f"=== PaperArsenal · Socratic Workspace Alignment ({host['os']} · {comp['mode']}) ===")
    out(f"Scanned: {disc['scanned_root']} | Found {len(disc['discovered_projects'])} project(s).")
    out("Press [Enter] on any question to accept the pre-filled safe default.\n")

    projs = disc["discovered_projects"]
    q1_raw = inp(f"[1/5] {questions[0]['question_zh']}\n  Default {[p['project_id'] for p in projs]} > ").strip()
    active_ids = [x.strip() for x in q1_raw.split(",") if x.strip()] if q1_raw else [p["project_id"] for p in projs]

    q2_def = questions[1]["default_value"]
    q2_raw = inp(f"[2/5] {questions[1]['question_zh']}\n  Default {q2_def} (format: proj=VENUE or single VENUE) > ").strip()
    venues_map: dict[str, str] = {}
    if q2_raw:
        if "=" in q2_raw:
            for pair in q2_raw.split(","):
                if "=" in pair:
                    k, v = pair.split("=", 1)
                    venues_map[k.strip()] = v.strip()
        else:
            for pid in active_ids:
                venues_map[pid] = q2_raw

    q3_raw = inp(f"[3/5] {questions[2]['question_zh']}\n  Default [auto_fetch_target_venue_peers] > ").strip()
    q4_raw = inp("[4/5] 自动化档位 (advise / copilot / overnight) [Default: advise] > ").strip().lower() or "advise"
    q5_raw = inp("[5/5] 需额外保护的只读路径或排版锁定目录 (逗号分隔，留空仅保持原稿 SHA-256 锁定) > ").strip()

    prot_list = [x.strip() for x in q5_raw.split(",") if x.strip()] if q5_raw else []
    answers = {
        "active_projects": active_ids,
        "target_venues": venues_map,
        "style_exemplars": q3_raw or "auto_fetch_target_venue_peers",
        "autonomy_tier": q4_raw,
        "protected_paths": prot_list,
    }
    res = write_alignment_contract(workspace_dir, disc, answers=answers, ledger=ledger, register_in_ledger=register_in_ledger)
    out(f"\n[OK] Alignment contract saved to: {res['alignment_md']}")
    return res
