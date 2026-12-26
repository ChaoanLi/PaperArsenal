"""Unified command-line interface & interactive PI console for `PaperArsenal` (`arsenal` v2.2)."""

from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import subprocess
import sys
from typing import Any

from paper_arsenal import __version__
from paper_arsenal.align import (
    build_socratic_interview_questions,
    discover_environment_and_workspace,
    infer_venue_for_dir,
    run_interactive_alignment_wizard,
    write_alignment_contract,
)
from paper_arsenal.agents.blind_arena import (
    parse_candidate_spec,
    run_blind_panel,
    run_blind_tournament,
    run_pairwise_blind_duel,
    sanitize_blind_manuscript,
)
from paper_arsenal.agents.editorial import adjudicate_honest_mixed_results, run_subtraction_audit
from paper_arsenal.agents.runners import probe_agent_clis
from paper_arsenal.archive.manager import FoundryArchiveManager
from paper_arsenal.autopilot.engine import (
    ClosedLoopBudget,
    build_active_stage_handlers,
    get_daemon_status,
    onboard_project_to_foundry,
    render_self_resubmitting_controller_sbatch,
    run_autopilot_pipeline,
    run_continuous_autonomous_team,
    run_multi_project_autopilot,
)
from paper_arsenal.beads.engine import BeadEngine, builtin_v02_contract_path
from paper_arsenal.briefing.builder import build_briefing_pack
from paper_arsenal.company.cli import add_company_commands
from paper_arsenal.briefing.dashboard import (
    render_mission_control_html,
    render_multi_project_portal_html,
    write_marimo_mission_control_app,
)
from paper_arsenal.canon.knowledge_packs import build_writer_canon_brief, discover_or_build_project_peer_fingerprint
from paper_arsenal.canon.tex_fingerprint import build_peer_tex_fingerprint, compare_candidate_to_peer_fingerprint
from paper_arsenal.console.repl import add_steer_arguments, apply_steer, run_interactive_console
from paper_arsenal.craft.structure_and_math import (
    audit_abstract_and_cumulative_bloat,
    audit_macro_structure_and_supplement,
    audit_math_cognitive_load,
    verify_theorem_math_preservation,
)
from paper_arsenal.lifecycle.engine import (
    LIFECYCLE_POLICIES,
    adopt_existing_draft,
    build_reverse_outline,
    build_structural_crosswalk,
    classify_and_parse_review_decision,
    compile_numbers_macros,
    evaluate_overhaul_comparison_gate,
    evaluate_packaging_portfolio,
    get_lifecycle_policy,
    lint_four_view_workspace,
    parse_decision_letter,
    rank_experiment_redo_plan,
    retarget_manuscript,
    scaffold_four_view_project,
)
from paper_arsenal.demo import materialize_simulation_demo
from paper_arsenal.radar.synthesis import (
    format_synthesis_report,
    run_multi_anchor_synthesis,
    scaffold_seed_working_paper,
)
from paper_arsenal.ratchet.monitor import ORDERED_LAYERS, FoundryRatchetMonitor
from paper_arsenal.submission.compliance import audit_submission_compliance, plan_legal_page_squeeze
from paper_arsenal.config import ClusterProfile, load_cluster_profile
from paper_arsenal.formal.lean_bridge import (
    audit_anti_mathiness_suite,
    audit_math_hygiene_diagnostics,
    evaluate_bound_non_vacuous,
    scaffold_lean4_blueprint_from_latex,
    verify_latex_to_lean_statement_alignment,
    verify_lean4_file,
)
from paper_arsenal.hpc.deploy import init_cluster_workspace, run_cluster_doctor
from paper_arsenal.hpc.remote_cockpit import (
    connect_and_install_local_cockpit,
    default_local_config_path,
    discover_local_ssh_hosts,
    init_server_remote_profile,
)
from paper_arsenal.hpc.slurm import SlurmJobSpec, check_gpu_budget, plan_array_chunks, render_sbatch_script
from paper_arsenal.hpc.storage import (
    CleanupPlan,
    adopt_legacy_workspace,
    apply_cleanup_plan,
    build_cleanup_plan,
    format_cleanup_plan_zh,
    undo_cleanup_plan,
    unpack_single_archive,
)
from paper_arsenal.integrations import discover_sibling_scripts, run_harmonized_cross_repo_check
from paper_arsenal.ledger.store import FoundryLedger
from paper_arsenal.radar.pitch import (
    audit_title_against_venue_trends,
    evaluate_reduction_kill_test,
    format_pitch_cards_zh,
    generate_pitch_cards,
)
from paper_arsenal.scholar.citations import (
    audit_bibliography_hygiene,
    audit_related_work_laundry_list,
    compile_venue_styled_bib,
    discover_active_subtopic_reviewer_groups,
    verify_bib_entries_doi_and_title,
    verify_claim_against_source,
)
from paper_arsenal.scholar.evidence_matrix import EvidenceMatrixManager
from paper_arsenal.scholar.vault import ScholarVault
from paper_arsenal.submission.levers import (
    build_rebuttal_bank_plan,
    build_routing_and_nomination_pack,
    diagnose_abstract_and_champion_kit,
    draft_cover_letter_template,
)
from paper_arsenal.submission.release import (
    build_arxiv_1401_et_checklist,
    build_nerfies_project_page_and_outreach,
    export_clean_room_release,
    scaffold_polyglot_trust_wrapper,
    scan_bundle_for_anonymity_and_secret_leaks,
    scrub_latex_comments_for_arxiv,
    verify_single_core_and_five_year_reuse_surface,
)
from paper_arsenal.serve import run_arsenal_serve
from paper_arsenal.progress import (
    _revision_score,
    format_progress_report,
    lookup_venue_base_rate,
    render_progress_bar,
    resolve_ui_lang,
)
from paper_arsenal.tui import build_dashboard_snapshot, run_arsenal_top, run_arsenal_watch
from paper_arsenal.visuals.fig_lint import (
    audit_manuscript_visuals_and_tells,
    audit_palette_accessibility,
    export_matplotlib_style_py,
    lint_compiled_pdf,
    recommend_chart_type,
)
from paper_arsenal.visuals.tables import compile_kaiming_ablation_table, compile_kaiming_benchmark_table


def _resolve_roots(args: argparse.Namespace, profile: ClusterProfile) -> tuple[Path, Path]:
    home_var = profile.storage.home_env
    scratch_var = profile.storage.scratch_env
    home = Path(getattr(args, "home", None) or os.environ.get(home_var) or Path.home()).resolve()
    scratch_raw = getattr(args, "scratch", None) or os.environ.get(scratch_var)
    if scratch_raw:
        scratch = Path(scratch_raw).resolve()
    else:
        scratch = (home / ".arsenal" / "scratch").resolve()
    return home, scratch


_ID_COLUMNS = {
    "projects": "project_id playbook",
    "hypotheses": "project_id hypothesis_id playbook",
    "sealed_holdouts": "project_id opened_by_hypothesis",
    "blind_audit_seals": "project_id seal_id hypothesis_id",
    "directives": "project_id",
    "project_autopilot_meta": "project_id latest_epoch_id incumbent_epoch_id",
    "project_checklists": "project_id item_id",
    "slurm_jobs": "project_id job_key slurm_job_id epoch_id backlog_item_id dispatch_token",
    "candidate_epochs": "project_id epoch_id parent_epoch_id backlog_item_id",
    "promotion_receipts": "project_id epoch_id",
    "seen_content_hashes": "project_id first_epoch_id",
    "research_backlog": "project_id item_id resolution_epoch_id fingerprint",
    "preregistered_experiments": "project_id exp_id backlog_item_id base_epoch_id slurm_job_key local_claim_token",
}


def _ledger_identifier_warnings(path: Path) -> list[str]:
    """Inspect the on-disk schema without initializing, upgrading or healing it."""
    warnings = []
    if not path.is_file():
        return warnings
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as conn:
            for table, names in _ID_COLUMNS.items():
                available = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
                columns = [name for name in names.split() if name in available]
                if table == "project_autopilot_meta" and {"project_id", "work_state", "last_summary"} <= available:
                    for pid, reason in conn.execute(
                        "SELECT project_id, last_summary FROM project_autopilot_meta WHERE work_state='BLOCKED_SLURM_CONFIG'"
                    ):
                        warnings.append(f"WARNING: {pid}: {reason}")
                if table == "slurm_jobs" and {"project_id", "slurm_job_id", "state"} <= available:
                    for pid, jid in conn.execute("SELECT project_id, slurm_job_id FROM slurm_jobs WHERE state='OUTCOME_UNKNOWN'"):
                        warnings.append(f"WARNING: {pid}: Slurm job {jid} OUTCOME_UNKNOWN. GPU reservation retained.")
                if not columns:
                    continue
                for rowid, *values in conn.execute(f"SELECT rowid, {', '.join(columns)} FROM {table}"):
                    for column, value in zip(columns, values):
                        if isinstance(value, str) and value != value.strip():
                            warnings.append(f"WARNING: non-canonical identifier in {table} rowid={rowid}, {column}={value!r}")
    except sqlite3.Error as exc:
        warnings.append(f"WARNING: could not inspect ledger identifiers ({exc})")
    return warnings


def _open_default_ledger(home: Path, scratch: Path, *, ingest: bool = True) -> FoundryLedger:
    db_path = home / ".foundry" / "state" / "ledger.sqlite"
    events_dir = scratch / "foundry" / "events"
    snap_dir = home / ".foundry" / "state" / "snapshots"
    ledger = FoundryLedger(db_path=db_path, events_dir=events_dir, snapshot_dir=snap_dir)
    if ingest:
        ledger.ingest_spool_events()
    return ledger


def _print_out(data: Any, as_json: bool = False) -> None:
    if as_json or not isinstance(data, str):
        print(json.dumps(data, indent=2, ensure_ascii=False))
    else:
        print(data)


def build_parser() -> argparse.ArgumentParser:
    invoked = Path(sys.argv[0]).stem.lower() if sys.argv else "arsenal"
    prog_name = invoked if invoked in {"arsenal", "paper-arsenal", "foundry"} else "arsenal"
    parser = argparse.ArgumentParser(
        prog=prog_name,
        description="PaperArsenal: Audit LaTeX papers against CSV/JSON results, explore mastery-calibrated research directions, review revisions side by side, and prepare reproducible research code.",
    )
    parser.add_argument("--version", action="version", version=f"PaperArsenal {__version__}")
    parser.add_argument("--profile", default="hpc-lustre-enroot", help="Cluster profile name or path to cluster.toml")
    parser.add_argument("--home", default="", help="Override $HOME directory")
    parser.add_argument("--scratch", default="", help="Override $SCRATCH directory")
    parser.add_argument("--lang", default="", choices=["", "en", "zh"], help="UI output language (`en` pure English or `zh` pure Chinese)")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON output")

    sub = parser.add_subparsers(dest="cmd", required=False)

    # 0. Front-Door Deterministic Audit, Multi-Anchor Research Synthesis & SSH Observability
    p_chk = sub.add_parser("check", help="Audit a LaTeX project offline (no LLM) against CSV/JSON results, references, math & code")
    p_chk.add_argument("project_dir", nargs="?", default=".", help="Project folder to inspect (defaults to current directory `.`)")
    p_chk.add_argument("--demo", action="store_true", help="Run a 10-second offline audit on the bundled miniature simulation paper (needs no API key)")
    p_chk.add_argument("--demo-fixed", action="store_true", help="Run the bundled simulation demo in its corrected zero-blocker state")
    p_chk.add_argument("--manifest", default="", help="Optional trace.json manifest for row-bound CSV/JSON numerical verification")
    p_chk.add_argument("--results", nargs="*", default=None, help="Optional CSV/JSON files or directories for numerical discovery scan")
    p_chk.add_argument("--venue", default="auto", help="Target journal/conference (defaults to `auto` inference from LaTeX macros/styles)")
    p_chk.add_argument("--strict-submission", action="store_true", help="Enforce final submission gates including mandatory AI-usage disclosure")
    p_chk.add_argument("--design", default="auto", choices=["auto", "theoretical", "observational", "rct", "did", "iv", "rdd"])
    p_chk.add_argument("--lang", dest="sub_lang", default="", choices=["", "en", "zh"], help="Scorecard output language (`en` or `zh`)")
    p_chk.add_argument("--json", action="store_true", help="Emit full machine-readable JSON report instead of human scorecard")

    p_syn = sub.add_parser("synthesize", help="Explore research gaps, capability/mastery fit & venue sweet spots from scholars, liked papers or topics")
    p_syn.add_argument("--topic", default="", help="Research direction or broad topic (optional when scholars or papers are given)")
    p_syn.add_argument("--venue", default="auto", help="Target journal/conference, comma-separated candidates, or `auto` sweet-spot router")
    p_syn.add_argument("--me", default="", help="Your name, ORCID, OpenAlex ID, Google Scholar URL, `.bib` path, or paper folder")
    p_syn.add_argument("--me-bib", default="", help="Path to your exported Google Scholar / Zotero `.bib` file")
    p_syn.add_argument("--me-dir", default="", help="Local directory of your prior `.tex`/`.bib`/notes")
    p_syn.add_argument("--my-skills", default="", help="Comma-separated methods/tools you already own (e.g. 'empirical process, conformal, R')")
    p_syn.add_argument("--scholar", action="append", default=[], help="Advisor or collaborator (`Name`, `advisor:Name`, `ORCID`, `.bib`, or folder; repeatable)")
    p_syn.add_argument("--paper", action="append", default=[], help="Liked/seed paper (`arXiv ID/URL`, `DOI`, local `.tex`/`.bib`, or title; repeatable)")
    p_syn.add_argument("--has-real-dataset", action="store_true", help="Indicate access to a substantive non-toy domain dataset")
    p_syn.add_argument("--no-gpu", action="store_true", help="Constrain venue & blueprint routing to CPU-only workflows")
    p_syn.add_argument("--online", action="store_true", help="Fetch live OpenAlex 4-tier Topics, arXiv abstracts, and NSF award signals")
    p_syn.add_argument("--scaffold", type=int, choices=[0, 1, 2, 3], default=0, help="Materialize working-paper seed workspace (`protocol.md`, `ACC_FORM.md`, pilot sim, `trace.json`, `main.tex` & `briefing.html`) for Option 1/2/3")
    p_syn.add_argument("--out-dir", default="", help="Output directory for `--scaffold` (defaults to unique private `.arsenal/private/synthesis/<slug>-<hash8>`)")
    p_syn.add_argument("--overwrite", action="store_true", help="Explicitly allow `--scaffold` to overwrite an existing non-git directory")
    p_syn.add_argument("--lang", dest="sub_lang", default="", choices=["", "en", "zh"], help="Report language (`en` or `zh`)")
    p_syn.add_argument("--json", action="store_true", help="Emit JSON output")

    p_top = sub.add_parser("top", help="Launch zero-dependency 5-tab full-screen Terminal TUI dashboard (`results.tsv` sparklines, review critiques & live diffs over SSH)")
    p_top.add_argument("--once", action="store_true", help="Render a single terminal dashboard frame and exit (ideal for pipes, tmux captures, or CI)")
    p_top.add_argument("--tab", type=int, default=1, choices=[1, 2, 3, 4, 5], help="Initial tab (1=Progress, 2=Versions, 3=Review Critique, 4=Manuscript Diff, 5=Compute)")
    p_top.add_argument("--refresh-sec", type=float, default=2.0, help="Refresh interval in seconds in interactive TTY mode")
    p_top.add_argument("--no-color", action="store_true", help="Disable ANSI colors")
    p_top.add_argument("--ascii", action="store_true", help="Use pure ASCII borders and sparklines")
    p_top.add_argument("--demo", action="store_true", help="Render the built-in 4-project demonstration fixture (try immediately before registering)")
    p_top.add_argument("--lang", dest="sub_lang", default="", choices=["", "en", "zh"], help="UI language (`en` or `zh`; press [l] inside TUI to toggle)")

    p_align = sub.add_parser("align", help="Discover a workspace or write an alignment contract (`ALIGNMENT.md`)")
    p_align.add_argument("--dir", default=".", help="Workspace or project directory to inspect and align")
    p_align.add_argument("--discover", action="store_true", help="Emit read-only environment & project discovery report + 5 pre-filled Socratic questions")
    p_align.add_argument("--defaults", action="store_true", help="Write safe `advise`-tier alignment contract immediately using inferred defaults")
    p_align.add_argument("--answers-json", default="", help="Inline JSON string or path to JSON file with Socratic interview answers")
    p_align.add_argument("--no-register", action="store_true", help="Write ALIGNMENT.md without registering discovered projects into SQLite ledger")
    p_align.add_argument("--json", action="store_true", help="Emit JSON output")

    p_reg = sub.add_parser("register", help="Onboard an existing project with a v0 snapshot and a filtered tree digest")
    p_reg.add_argument("project_dir", nargs="?", default=".", help="Path to existing research project workspace (defaults to `.`)")
    p_reg.add_argument("--venue", default="auto", help="Target journal or conference (`auto` infers from .tex, or e.g. JASA, ICML, ACL, Management Science)")
    p_reg.add_argument("--id", "--project-id", dest="id", default="", help="Optional project slug ID")
    p_reg.add_argument("--title", default="", help="Optional human-readable project title")
    p_reg.add_argument("--scope", default="full", choices=["full", "layout_only"], help="Use layout_only for read-only layout/math-diet monitoring")
    p_reg.add_argument("--design", default="auto", help="Empirical design profile (auto, theoretical, observational, rct, did, iv, rdd)")

    p_prog = sub.add_parser("progress", help="Show checklist readiness (0-100%%), revision scores, peer results and blockers")
    p_prog.add_argument("project_id", nargs="?", default="", help="Optional project ID filter (defaults to all registered projects)")
    p_prog.add_argument("--lang", dest="sub_lang", default="", choices=["", "en", "zh"], help="UI language (`en` or `zh`)")
    p_prog.add_argument("--ascii", action="store_true", help="Use pure ASCII progress bars and arrows")
    p_prog.add_argument("--json", action="store_true", help="Emit JSON output")

    p_hist = sub.add_parser("history", help="Show clean v0 -> v1 -> v2 major version changelog (what changed, how verified, revision score change)")
    p_hist.add_argument("project_id", nargs="?", default="", help="Optional project ID filter")
    p_hist.add_argument("--lang", dest="sub_lang", default="", choices=["", "en", "zh"], help="UI language (`en` or `zh`)")
    p_hist.add_argument("--ascii", action="store_true", help="Use pure ASCII progress bars and arrows")
    p_hist.add_argument("--json", action="store_true", help="Emit JSON output")

    p_watch = sub.add_parser("watch", help="Stream scrollback/tmux-safe progress updates across all registered projects")
    p_watch.add_argument("--once", action="store_true", help="Emit one streaming status snapshot and exit")
    p_watch.add_argument("--interval-sec", type=float, default=5.0, help="Seconds between streaming status updates")
    p_watch.add_argument("--ascii", action="store_true", help="Use pure ASCII sparklines")
    p_watch.add_argument("--lang", dest="sub_lang", default="", choices=["", "en", "zh"], help="UI language (`en` or `zh`)")

    p_serve = sub.add_parser("serve", help="Launch token-protected `127.0.0.1` live Web Command Center (forward the port for remote use)")
    p_serve.add_argument("--host", default="127.0.0.1", help="Bind address (defaults strictly to 127.0.0.1 for multi-user HPC login-node safety)")
    p_serve.add_argument("--port", type=int, default=0, help="Optional TCP port (defaults to per-user deterministic port in 8700..8949 with auto-fallback)")
    p_serve.add_argument("--allow-lan", action="store_true", help="Explicitly permit binding a non-loopback interface")
    p_serve.add_argument("--open-browser", action="store_true", help="Open local desktop browser automatically when not inside an SSH session")
    p_serve.add_argument("--lang", dest="sub_lang", default="", choices=["", "en", "zh"], help="Initial web UI language (`en` or `zh`)")

    # 0b. Interactive Conversational Terminal Console & Multi-Project Autopilot (v1.0+)
    p_chat = sub.add_parser("chat", help="Launch interactive conversational PI terminal console")
    p_chat.add_argument("--lead", default="", choices=["", "opus", "astra", "carbon"], help="Preferred lead conversational model")
    p_chat.add_argument("--lang", dest="sub_lang", default="", choices=["", "en", "zh"], help="Console language (`en` or `zh`)")

    p_auto = sub.add_parser("autopilot", help="Run closed-loop autonomous multi-project research team (edit, redraw, experiment, blind A/B promote/rollback)")
    p_auto.add_argument("--project", default="", help="Optional single project_id filter (defaults to all registered projects)")
    p_auto.add_argument("--continuous", action="store_true", help="Enable closed-loop evolving incumbent -> trial -> blind judge promotion/rollback team")
    p_auto.add_argument("--max-cycles", type=int, default=50, help="Maximum multi-project autonomous cycles (default: 50 in --continuous, 1 in static scan)")
    p_auto.add_argument("--interval-sec", type=float, default=45.0, help="Poll interval in seconds while waiting on Slurm jobs")
    p_auto.add_argument("--max-agent-calls", type=int, default=300, help="Per-project LLM call budget cap")
    p_auto.add_argument("--slurm-accounting-grace-sec", type=float, default=ClosedLoopBudget.slurm_accounting_grace_sec)
    p_auto.add_argument("--max-gpu-hours", type=float, default=48.0, help="Per-project Slurm GPU-hour reservation cap")
    p_auto.add_argument("--max-no-improve", type=int, default=5, help="Consecutive rejected trials before marking a project STALLED_NO_IMPROVEMENT")
    p_auto.add_argument("--lean-mode", default="auto", choices=["auto", "require", "off"], help="Lean 4 formal theorem gate mode (`require` enforces Lean 4 compilation on all formal claims)")
    p_auto.add_argument("--git-branch-prefix", default="arsenal", help="Native Git branch prefix (`arsenal/<project_id>`) synced inside project `.git` on each promotion")
    p_auto.add_argument("--final-cold-gate", action="store_true", help="Require a final 3-vendor zero-memory cold blind panel score gate before marking CONVERGED_READY_FOR_PI")
    p_auto.add_argument("--min-cold-score", type=float, default=7.8, help="Minimum mean 0-10 cold blind score required by --final-cold-gate (default: 7.8)")
    p_auto.add_argument("--min-cold-presentation", type=float, default=7.0, help="Minimum mean 0-10 cold presentation subscore required by --final-cold-gate (default: 7.0)")
    p_auto.add_argument("--online-peers", action="store_true", help="Auto-fetch matched target-venue arXiv .tex exemplars into .foundry/peers/tex_src")
    p_auto.add_argument("--invoke-agents", action="store_true", help="Request critiques from configured agents")
    p_auto.add_argument("--stop", action="store_true", help="Signal a running background autopilot daemon to stop safely")
    p_auto.add_argument("--cancel-slurm", action="store_true", help="When combined with --stop, also scancel active Foundry-submitted Slurm jobs")
    p_auto.add_argument("--status", action="store_true", help="Report honest background daemon liveness, incumbent promotions, and research backlog")

    p_port = sub.add_parser("portal", help="Compile single-file offline Multi-Project Reading & Comparison Portal HTML")
    p_port.add_argument("--out", default="", help="Output HTML path (defaults to $SCRATCH/foundry/portal/index.html)")

    p_craft = sub.add_parser("craft", help="Macro-structure, <=5-entry Supplement Proof Navigator, PDF orphan-float & Math-Diet diagnostics")
    cr_sub = p_craft.add_subparsers(dest="craft_cmd", required=True)
    p_cr_st = cr_sub.add_parser("structure", help="Audit section fragmentation, closing/Limitations, PDF orphan floats & generate Supplement Proof Navigator")
    p_cr_st.add_argument("tex_file", help="Main manuscript .tex file")
    p_cr_st.add_argument("--supplement", default="", help="Optional standalone supplement/appendix .tex file")
    p_cr_st.add_argument("--venue", default="jasa", help="Target venue")
    p_cr_st.add_argument("--peers-dir", default="", help="Optional directory of matched peer .tex sources")
    p_cr_st.add_argument("--pdf", default="", help="Optional compiled PDF for trailing orphan-float page check")
    p_cr_st.add_argument("--out-navigator", default="", help="Optional path to write candidate Supplement Roadmap & Proof Locator .tex")

    p_cr_md = cr_sub.add_parser("math-diet", help="Diagnose symbol introduction bursts, deep multi-index subscripts & unbridged display chains")
    p_cr_md.add_argument("tex_file", help="Main manuscript .tex file")
    p_cr_md.add_argument("--peers-dir", default="", help="Optional directory of matched peer .tex sources")

    p_cr_pr = cr_sub.add_parser("preserve-theorems", help="Cryptographically verify that a candidate edit preserved 100%% of formal theorem/assumption math")
    p_cr_pr.add_argument("before_tex")
    p_cr_pr.add_argument("after_tex")

    p_cr_ab = cr_sub.add_parser("abstract-bloat", help="Audit Abstract caveat accretion and cumulative word-count drift against v0")
    p_cr_ab.add_argument("tex_file", help="Current manuscript .tex file")
    p_cr_ab.add_argument("--before-tex", default="", help="Optional previous-epoch .tex file")
    p_cr_ab.add_argument("--v0-tex", default="", help="Optional frozen v0 baseline .tex file")
    p_cr_ab.add_argument("--venue", default="icml", help="Target venue")
    p_cr_ab.add_argument("--max-v0-ratio", type=float, default=1.18, help="Maximum cumulative word ratio vs v0 (default: 1.18)")

    p_arena = sub.add_parser("arena", help="Run 3-vendor zero-memory blind review panel, swapped AB/BA duel, or multi-version tournament + roundtable")
    ar_sub = p_arena.add_subparsers(dest="arena_cmd", required=True)
    p_ar_pn = ar_sub.add_parser("panel", help="3-vendor independent zero-memory blind review panel")
    p_ar_pn.add_argument("--venue", default="ICML")
    p_ar_pn.add_argument("--entry", required=True, help="Path to main .tex file")
    p_ar_pn.add_argument("--supp", default="", help="Optional standalone supplement .tex file")
    p_ar_pn.add_argument("--out", required=True, help="Output directory for blind panel artifacts")
    p_ar_pn.add_argument("--vendors", default="carbon,astra,opus", help="Comma-separated blind referee vendors")

    p_ar_dl = ar_sub.add_parser("duel", help="Position-swapped (AB & BA) 3-vendor pairwise blind comparison")
    p_ar_dl.add_argument("--venue", default="ICML")
    p_ar_dl.add_argument("--v1", required=True, help="LABEL1=/path/to/v1/main.tex[::/path/to/supp.tex]")
    p_ar_dl.add_argument("--v2", required=True, help="LABEL2=/path/to/v2/main.tex[::/path/to/supp.tex]")
    p_ar_dl.add_argument("--out", required=True, help="Output directory for swapped blind duel")
    p_ar_dl.add_argument("--vendors", default="carbon,astra,opus", help="Comma-separated blind referee vendors")

    p_ar_tn = ar_sub.add_parser("tournament", help="All-pairs position-swapped AB/BA tournament + 3-chair anonymized Blind Roundtable")
    p_ar_tn.add_argument("--venue", default="ICML")
    p_ar_tn.add_argument("--candidate", action="append", required=True, help="Repeatable LABEL=/path/to/main.tex[::/path/to/supp.tex]")
    p_ar_tn.add_argument("--out", required=True, help="Output directory for tournament & roundtable report")
    p_ar_tn.add_argument("--vendors", default="carbon,astra,opus", help="Comma-separated blind referee vendors")

    # 1. Autonomous Autopilot & Self-Resubmitting Slurm Controller
    p_run = sub.add_parser("run", help="Run the 7-stage unattended research state machine on a project")
    p_run.add_argument("--project", required=True, help="Project slug ID")
    p_run.add_argument("--dir", required=True, help="Project workspace directory")
    p_run.add_argument("--until", default="completed", help="Stop at target stage")
    p_run.add_argument("--active", action="store_true", help="Attach non-destructive active candidate stage handlers")
    p_run.add_argument("--online-peers", action="store_true", help="Allow fetching arXiv peer .tex exemplars when active")
    p_run.add_argument("--invoke-agents", action="store_true", help="Invoke 3-vendor roundtable during active stages")

    p_ctrl = sub.add_parser("controller-job", help="Emit a login-node-free self-resubmitting CPU Slurm controller script")
    p_ctrl.add_argument("--project", required=True)
    p_ctrl.add_argument("--dir", required=True, help="Cluster POSIX project workspace path")
    p_ctrl.add_argument("--max-hops", type=int, default=12)
    p_ctrl.add_argument("--out", default="")

    # 2. Anti-Amnesia Beads & Contract Coverage Engine
    p_bd = sub.add_parser("beads", help="Externalized Work-Beads DAG & immutable requirement contract verifier")
    bd_sub = p_bd.add_subparsers(dest="beads_cmd", required=True)
    p_bd_r = bd_sub.add_parser("ready", help="List cold-start ready Work Beads")
    p_bd_r.add_argument("--db", required=True)
    p_bd_b = bd_sub.add_parser("brief", help="Render cold-start fresh-session brief for a Bead")
    p_bd_b.add_argument("--db", required=True)
    p_bd_b.add_argument("bead_id")
    p_bd_c = bd_sub.add_parser("coverage", help="Audit 100%% immutable requirement contract coverage")
    p_bd_c.add_argument("--db", required=True)
    p_bd_c.add_argument("--root", default="")

    # 3. Topic, Funding, Collaborator & Oral-Trend Radar
    p_pitch = sub.add_parser("pitch", help="Run Stage 0-1 Topic, NSF/NIH Funding, Collaborator & Kill-Test Radar")
    p_pitch.add_argument("--topic", required=True)
    p_pitch.add_argument("--venues", default="ICML,JASA,Management Science")
    p_pitch.add_argument("--collaborator", default="")
    p_pitch.add_argument("--online", action="store_true")
    p_pitch.add_argument("--check-title", default="", help="Optional candidate title to check against AI-cliche & Oral rules")
    p_pitch.add_argument("--lang", dest="sub_lang", default="", choices=["", "en", "zh"], help="Output language (`en` or `zh`)")

    # 4. Four Entry Workflows + Canon & 4-View Workspace Linter
    p_new = sub.add_parser("new", help="Create a conflict-free 4-view project (`paper/` Overleaf + `experiments/` + `deliveries/`)")
    p_new.add_argument("--id", required=True)
    p_new.add_argument("--title", required=True)
    p_new.add_argument("--venue", default="ICML")
    p_new.add_argument("--playbook", default="A_stress_breakdown")
    p_new.add_argument("--dir", default="")

    p_adopt = sub.add_parser("adopt", help="Read-only snapshot & inventory an unfinished manuscript + codebase")
    p_adopt.add_argument("draft_dir")
    p_adopt.add_argument("--id", default="")

    p_ret = sub.add_parser("retarget", help="Scrub residual venue macros & retarget a finished draft to a new venue")
    p_ret.add_argument("tex_dir")
    p_ret.add_argument("--from-venue", required=True)
    p_ret.add_argument("--to-venue", required=True)

    p_rev = sub.add_parser("revise", help="Parse AE & Referee decision letters with priority ranking & conflict detection")
    p_rev.add_argument("letter_file")

    p_canon = sub.add_parser("canon", help="Emit strictly ordered T0>T1>T2 writing/figure hierarchy & run monotonic taste ratchet checks")
    p_canon.add_argument("--venue", default="ICML")
    p_canon.add_argument("--stage", default="stage5_peer_anchored_craft")
    p_canon.add_argument("--project-dir", default="")
    p_canon.add_argument("--hierarchy", action="store_true", help="Emit full 5-tier backward-induction authority pyramid (`T0 > T1 > T2 > T3 > T4`)")
    p_canon.add_argument("--ratchet-before", default="", help="Optional baseline `.tex` path for monotonic taste/style non-regression check")
    p_canon.add_argument("--ratchet-after", default="", help="Optional candidate `.tex` path for monotonic taste/style non-regression check")

    p_ctex = sub.add_parser("calibrate-tex", help="Fetch/unpack K=5..10 matched peer arXiv .tex sources, compute 23-feature fingerprint & detect over-steering")
    p_ctex.add_argument("--peers-dir", required=True, help="Directory of peer .tex sources/archives (e.g. reviews/peers/tex_src)")
    p_ctex.add_argument("--arxiv-ids", nargs="*", default=[], help="Optional arXiv IDs to download e-print .tex bundles into --peers-dir first")
    p_ctex.add_argument("--venue", default="ICML")
    p_ctex.add_argument("--candidate", default="", help="Optional candidate .tex draft to audit against peer .tex norms")
    p_ctex.add_argument("--before", default="", help="Optional pre-revision .tex draft for anti-displacement scaffolding check")
    p_ctex.add_argument("--out", default="", help="Optional path to save peer_tex_fingerprint.json")

    p_ws = sub.add_parser("workspace-lint", help="Check 4-view clutter rules, `<20MB` Overleaf cap, & subtraction bloat")
    p_ws.add_argument("project_dir")
    p_ws.add_argument("--before-tex", default="")
    p_ws.add_argument("--after-tex", default="")

    # 5. Scholar Full-Text Vault & Citations
    p_cite = sub.add_parser("cite", help="Source vault, quote checks & `.bib` hygiene")
    cite_sub = p_cite.add_subparsers(dest="cite_cmd", required=True)

    p_c_fet = cite_sub.add_parser("fetch", help="Acquire arXiv TeX/PDF or OA DOI full text into SHA-256 vault")
    p_c_fet.add_argument("--key", required=True)
    p_c_fet.add_argument("--arxiv", default="")
    p_c_fet.add_argument("--doi", default="")
    p_c_fet.add_argument("--email", default="")

    p_c_ver = cite_sub.add_parser("verify-quote", help="Verify <=40-word verbatim quote (with ligature/hyphen healing)")
    p_c_ver.add_argument("--key", required=True)
    p_c_ver.add_argument("--source-file", required=True)
    p_c_ver.add_argument("--quote", required=True)
    p_c_ver.add_argument("--locator", required=True)

    p_c_aud = cite_sub.add_parser("audit-bib", help="Audit `.tex` + `.bib` for antique padding, missing deps, grammar & Tribe-Fit")
    p_c_aud.add_argument("--tex", required=True)
    p_c_aud.add_argument("--bib", required=True)
    p_c_aud.add_argument("--venue", default="jasa")
    p_c_aud.add_argument("--deps", default="")

    p_c_doi = cite_sub.add_parser("verify-doi", help="Verify `.bib` entries against malformed/fake DOIs and optional Crossref title parity")
    p_c_doi.add_argument("bib_file")
    p_c_doi.add_argument("--online", action="store_true")

    p_c_cmp = cite_sub.add_parser("compile-bib", help="Compile `.bib` with `{Bayesian}` protection, `et al.` check & Full<->ISO-4 journal switching")
    p_c_cmp.add_argument("bib_file")
    p_c_cmp.add_argument("--venue", default="jasa")
    p_c_cmp.add_argument("--out", default="")

    p_c_grp = cite_sub.add_parser("active-groups", help="Discover active recent sub-topic research groups / likely referees to prevent missing citations")
    p_c_grp.add_argument("--topic", required=True)
    p_c_grp.add_argument("--bib", default="")
    p_c_grp.add_argument("--online", action="store_true")

    p_c_rw = cite_sub.add_parser("audit-related-work", help="Detect author-by-author laundry-list Related Work vs Assumption-School taxonomy")
    p_c_rw.add_argument("tex_file")

    p_c_in = cite_sub.add_parser("ingest-inbox", help="Auto-match & ingest author-dropped paywalled PDFs from `pdf_inbox/` (no filename rename needed)")
    p_c_in.add_argument("--project-dir", default=".", help="Project folder containing `pdf_inbox/` (defaults to `.`)")
    p_c_in.add_argument("--bib", default="", help="Optional explicit `.bib` path (auto-discovered from project when omitted)")

    # 5b. Cardiff 6-File Evidence Workspace & Persistent PhD Literature DB (`foundry lit`)
    p_lit = sub.add_parser("lit", help="Cardiff 6-file evidence protocol, primary-source trace queue, cold paragraph auditor & persistent litdb")
    lit_sub = p_lit.add_subparsers(dest="lit_cmd", required=True)

    p_lt_ip = lit_sub.add_parser("init-protocol", help="Freeze `protocol.md` before literature search (prevents scope drift)")
    p_lt_ip.add_argument("--project-dir", required=True)
    p_lt_ip.add_argument("--question", required=True)
    p_lt_ip.add_argument("--design", default="theoretical", help="theoretical|rct|did|iv|rdd|observational|simulation")
    p_lt_ip.add_argument("--inclusion", nargs="+", default=["Peer-reviewed or arXiv full text verified"])
    p_lt_ip.add_argument("--exclusion", nargs="+", default=["Unverified blog posts or abstract-only paywalled stubs"])

    p_lt_ls = lit_sub.add_parser("log-search", help="Append bounded query track to `search_log.csv`")
    p_lt_ls.add_argument("--project-dir", required=True)
    p_lt_ls.add_argument("--track", required=True)
    p_lt_ls.add_argument("--database", required=True)
    p_lt_ls.add_argument("--query", required=True)
    p_lt_ls.add_argument("--hits", type=int, required=True)
    p_lt_ls.add_argument("--kept", type=int, required=True)
    p_lt_ls.add_argument("--reason", required=True)

    p_lt_ae = lit_sub.add_parser("add-evidence", help="Record structured evidence row in `evidence_matrix` + persistent `litdb.sqlite`")
    p_lt_ae.add_argument("--project-dir", required=True)
    p_lt_ae.add_argument("--spec-json", required=True)

    p_lt_rt = lit_sub.add_parser("resolve-trace", help="Resolve a secondary-citation `PRIMARY_SOURCE_REQUIRED` ticket")
    p_lt_rt.add_argument("--project-dir", required=True)
    p_lt_rt.add_argument("--trace-id", required=True)
    p_lt_rt.add_argument("--primary-key", required=True)
    p_lt_rt.add_argument("--source-file", required=True)
    p_lt_rt.add_argument("--locator", required=True)
    p_lt_rt.add_argument("--quote", required=True)

    p_lt_gap = lit_sub.add_parser("check-gap", help="Epistemological guard: distinguish single-paper scope from verified field research gap")
    p_lt_gap.add_argument("--project-dir", required=True)
    p_lt_gap.add_argument("--statement", required=True)

    p_lt_ca = lit_sub.add_parser("cold-audit", help="Cold-session paragraph auditor (zero chat history: checks `[EVIDENCE NEEDED]`, causal inflation, contradictions)")
    p_lt_ca.add_argument("--project-dir", required=True)
    p_lt_ca.add_argument("tex_file")

    p_lt_ai = lit_sub.add_parser("ai-disclosure", help="Compile accurate venue AI-usage disclosure statement from `audit_log`")
    p_lt_ai.add_argument("--project-dir", required=True)
    p_lt_ai.add_argument("--venue", default="icml")

    p_lt_tx = lit_sub.add_parser("taxonomy", help="Group `evidence_matrix` rows by Assumption School for Related Work synthesis")
    p_lt_tx.add_argument("--project-dir", required=True)

    # 6. Formal Math & Non-Vacuous Bound Verification
    p_fm = sub.add_parser("formal", help="Lean 4 `#print axioms` verification & zero-eval non-vacuous bound gate")
    fm_sub = p_fm.add_subparsers(dest="formal_cmd", required=True)
    p_fm_b = fm_sub.add_parser("check-bound", help="Plug experimental parameters into theorem bound safely without eval()")
    p_fm_b.add_argument("--expr", required=True, help="Math bound formula, e.g. '4 * sqrt((p * log(2/delta)) / n)'")
    p_fm_b.add_argument("--params-json", required=True, help="JSON dict of experimental parameters")
    p_fm_b.add_argument("--trivial-baseline", type=float, default=1.0)
    p_fm_l = fm_sub.add_parser("check-lean", help="Verify Lean 4 file is free of `sorryAx` and unapproved axioms")
    p_fm_l.add_argument("lean_file")
    p_fm_l.add_argument("--theorems", nargs="+", required=True)
    p_fm_l.add_argument("--megatheorems", nargs="*", default=[])
    p_fm_m = fm_sub.add_parser("audit-tex", help="Diagnostic check for unused `(A1)` assumptions & proof handwaving")
    p_fm_m.add_argument("tex_file")
    p_fm_al = fm_sub.add_parser("check-alignment", help="Verify LaTeX theorem statement vs Lean 4 `@[megatheorem]` quantifier/hypothesis alignment")
    p_fm_al.add_argument("tex_file")
    p_fm_al.add_argument("lean_file")
    p_fm_am = fm_sub.add_parser("anti-mathiness", help="Audit full 6-trap Anti-Mathiness suite (theory-exp disconnect, textbook Theorem 1, unindexed E, bare whp)")
    p_fm_am.add_argument("tex_file")
    p_fm_sc = fm_sub.add_parser("scaffold", help="Extract LaTeX theorems/lemmas/assumptions into a Lean 4 `leanblueprint` + `@[megatheorem]` project")
    p_fm_sc.add_argument("tex_file", help="Path to main LaTeX `.tex` file")
    p_fm_sc.add_argument("--out-dir", default="formal", help="Output directory for `PaperProofs.lean`, `lakefile.toml`, and `leanblueprint.json`")
    p_fm_sc.add_argument("--module-name", default="PaperProofs", help="Lean 4 module name")
    p_fm_sc.add_argument("--lang", dest="sub_lang", default="", choices=["", "en", "zh"])

    # 6b. Unified Git, Overleaf Dual-View Sync, Scratch Backup Audit & Candidate Promotion (`arsenal git`)
    p_git = sub.add_parser("git", help="Audit Git/Scratch backup safety, configure Overleaf/AI ignore rules, export `<20MB` Overleaf tree & promote verified candidates")
    git_sub = p_git.add_subparsers(dest="git_cmd", required=True)

    p_g_st = git_sub.add_parser("status", help="Audit Git working tree, unpushed `$SCRATCH` commits, double-blind remote risk & Overleaf `<20MB` footprint")
    p_g_st.add_argument("project_dir", nargs="?", default=".")
    p_g_st.add_argument("--single-blind", action="store_true", help="Disable double-blind GitHub remote warning")
    p_g_st.add_argument("--lang", dest="sub_lang", default="", choices=["", "en", "zh"])
    p_g_st.add_argument("--json", dest="sub_json", action="store_true")

    p_g_au = git_sub.add_parser("audit", help="Alias for `arsenal git status` (supports scanning multiple project folders via `--roots`)")
    p_g_au.add_argument("project_dir", nargs="?", default=".")
    p_g_au.add_argument("--roots", nargs="*", default=[], help="Optional root directory(ies) to scan for nested Git repositories")
    p_g_au.add_argument("--single-blind", action="store_true")
    p_g_au.add_argument("--lang", dest="sub_lang", default="", choices=["", "en", "zh"])
    p_g_au.add_argument("--json", dest="sub_json", action="store_true")

    p_g_ig = git_sub.add_parser("init-ignore", help="Add idempotent `.arsenal/` + `.foundry/` + LaTeX auxiliary exclusions to `.git/info/exclude` or `.gitignore`")
    p_g_ig.add_argument("project_dir", nargs="?", default=".")
    p_g_ig.add_argument("--tracked-gitignore", action="store_true", help="Write to tracked `.gitignore` instead of local `.git/info/exclude`")
    p_g_ig.add_argument("--lang", dest="sub_lang", default="", choices=["", "en", "zh"])

    p_g_ol = git_sub.add_parser("sync-overleaf", help="Export clean `<20MB` human-only Overleaf manuscript bundle (excludes `.foundry/`, `.arsenal/`, `.git/` & scrubs `%%` comments)")
    p_g_ol.add_argument("project_dir", nargs="?", default=".")
    p_g_ol.add_argument("--out", required=True, help="Disjoint output directory for Overleaf sync bundle")
    p_g_ol.add_argument("--keep-comments", action="store_true", help="Preserve LaTeX `%%` comments instead of scrubbing")
    p_g_ol.add_argument("--lang", dest="sub_lang", default="", choices=["", "en", "zh"])

    p_g_pr = git_sub.add_parser("promote", help="Preview (or land with `--apply` after undo-safe `archive` snapshot) verified `autoresearch` candidate changes")
    p_g_pr.add_argument("project_dir", nargs="?", default=".")
    p_g_pr.add_argument("--apply", action="store_true", help="Create undo snapshot and copy verified candidate files into working tree")
    p_g_pr.add_argument("--lang", dest="sub_lang", default="", choices=["", "en", "zh"])

    p_g_br = git_sub.add_parser("branch", help="Sync verified candidate revisions onto a native Git branch (`arsenal/<project>`) and optionally check out a `git worktree`")
    p_g_br.add_argument("project_dir", nargs="?", default=".")
    p_g_br.add_argument("--name", default="", help="Target branch name (defaults to `arsenal/<project_slug>`)")
    p_g_br.add_argument("--worktree", default="", help="Optional external path to create a live `git worktree` checkout of the branch")

    # 7. Kaiming-He Table Compiler & Two-Layer Figure/PDF Linter
    p_tb = sub.add_parser("table-compile", help="Compile JSON spec into Kaiming-He `booktabs` benchmark or ablation LaTeX table")
    p_tb.add_argument("spec_json")
    p_tb.add_argument("--venue", default="icml")
    p_tb.add_argument("--ablation", action="store_true")

    p_fig = sub.add_parser("fig-lint", help="Two-layer master figure/table linter, PDF pixel/overlap/CVD inspector & style emitter")
    p_fig.add_argument("--venue", default="icml")
    p_fig.add_argument("--tex", default="")
    p_fig.add_argument("--pdf", default="")
    p_fig.add_argument("--waive-ink-density", action="store_true")
    p_fig.add_argument("--palette", nargs="*", default=[], help="Hex colors to check CIE Delta L* grayscale & Machado CVD")
    p_fig.add_argument("--recommend-chart", default="", help="Question type (`accuracy_or_coverage`, `speed_vs_accuracy`, etc.)")
    p_fig.add_argument("--emit-style", action="store_true")

    # 8. Submission Levers, `arxiv-latex-cleaner`, Polyglot Wrappers & Clean-Room Release
    p_subm = sub.add_parser("submission", help="Acceptance levers, Rebuttal Bank, arXiv cleaner, wrappers & clean-room release")
    sm_sub = p_subm.add_subparsers(dest="subm_cmd", required=True)

    p_sm_rb = sm_sub.add_parser("rebuttal-bank", help="Generate manuscript-aware Pre-Staged Rebuttal & Inoculation plan")
    p_sm_rb.add_argument("--venue", required=True)
    p_sm_rb.add_argument("--domain", default="stats")
    p_sm_rb.add_argument("--tex", default="")

    p_sm_dg = sm_sub.add_parser("diagnose-paper", help="4-beat Abstract, 3-site Champion echo, filler-bullet & measured-boundary check")
    p_sm_dg.add_argument("tex_file")
    p_sm_dg.add_argument("--venue", default="jasa")

    p_sm_nm = sm_sub.add_parser("nominations", help="Build COI-screened DE/AE/Reviewer nomination & contribution-tag routing pack")
    p_sm_nm.add_argument("--venue", required=True)
    p_sm_nm.add_argument("--bib", required=True)
    p_sm_nm.add_argument("--coi-surnames", nargs="*", default=[])
    p_sm_nm.add_argument("--keywords", nargs="*", default=[])

    p_sm_ru = sm_sub.add_parser("check-reuse", help="Check for a reusable core and examples in project documentation")
    p_sm_ru.add_argument("--project-dir", required=True)
    p_sm_ru.add_argument("--tex", default="")

    p_sm_cl = sm_sub.add_parser("clean-arxiv", help="Scrub `%%` comments & `\\iffalse` safely (`verbatim`-preserving) + 14:01 ET check")
    p_sm_cl.add_argument("tex_file")
    p_sm_cl.add_argument("--out", required=True)
    p_sm_cl.add_argument("--title", default="")

    p_sm_wr = sm_sub.add_parser("scaffold-wrapper", help="Generate single-core venue trust wrapper (`R`, `Gradio`, or `Julia`)")
    p_sm_wr.add_argument("--out-dir", required=True)
    p_sm_wr.add_argument("--pkg-name", required=True)
    p_sm_wr.add_argument("--venue", required=True)

    p_sm_ex = sm_sub.add_parser("export-release", help="Clean-room export via `release.toml` allowlist + leak scan + project page")
    p_sm_ex.add_argument("--project-dir", required=True)
    p_sm_ex.add_argument("--release-toml", required=True)
    p_sm_ex.add_argument("--export-dir", required=True)

    p_sm_pf = sm_sub.add_parser("preflight", help="L5 submission compliance gate (layout hacks, ??, double-blind URLs, AI disclosure & legal squeeze)")
    p_sm_pf.add_argument("tex_file")
    p_sm_pf.add_argument("--venue", required=True)
    p_sm_pf.add_argument("--portal-abstract", default="")
    p_sm_pf.add_argument("--camera-ready", action="store_true")
    p_sm_pf.add_argument("--ai-assisted", action="store_true")

    p_harm = sub.add_parser("harmonize", help="One-command cross-skill audit (`PaperArsenal` 6-skill suite -> `workbench.html` + `checkpoint.md`)")
    p_harm.add_argument("--project-dir", default=".", help="Project folder to audit (defaults to `.`)")
    p_harm.add_argument("--venue", default="auto", help="Target venue (`auto` infers from .tex, or explicit e.g. ICML, JASA)")
    p_harm.add_argument("--before-tex", default="")
    p_harm.add_argument("--old-rev", default="")
    p_harm.add_argument("--ai-assisted", action="store_true")
    p_harm.add_argument("--draft", action="store_true", help="Defer AI disclosure to the author during draft review only")
    p_harm.add_argument("--design", default="auto", choices=["auto", "theoretical", "observational", "rct", "did", "iv", "rdd"],
                        help="Empirical design of this study, excluding designs cited in related work")
    p_harm.add_argument("--peers-dir", type=Path, help="Directory of matched peer TeX sources")

    p_rat = sub.add_parser("ratchet", help="Persistent SQLite L0-L5 monotonic ratchet & epoch monitor")
    p_rat.add_argument("mode", choices=["adopt", "check", "advance", "release", "rebaseline"])
    p_rat.add_argument("--project-dir", required=True)
    p_rat.add_argument("--venue", default="icml")
    p_rat.add_argument("--layer", choices=list(ORDERED_LAYERS), default="L0")
    p_rat.add_argument("--reopen-json", default="", help="Optional JSON list of PI-signed reopen tickets")
    p_rat.add_argument("--archive-id", default="", help="Verified v0 archive snapshot ID (for `rebaseline`)")
    p_rat.add_argument("--gate-receipt", default="", help="JSON receipt from `lifecycle compare-gate` (for `rebaseline`)")

    # 8b. Immutable Content-Addressed Archive Manager (`foundry archive`)
    p_arch = sub.add_parser("archive", help="Content-addressed Overleaf-safe snapshots, verification, semantic diffs & undo-safe restore")
    arch_sub = p_arch.add_subparsers(dest="arch_cmd", required=True)

    p_ar_c = arch_sub.add_parser("create", help="Create a verified `RESTORABLE` snapshot outside Overleaf `paper/`")
    p_ar_c.add_argument("--project-dir", required=True)
    p_ar_c.add_argument("--tag", required=True)
    p_ar_c.add_argument("--mode", default="pre_submit_overhaul")
    p_ar_c.add_argument("--pin", nargs="*", default=[], help="Force-inline large artifacts exceeding max_inline_mb")
    p_ar_c.add_argument("--note", default="")

    p_ar_l = arch_sub.add_parser("list", help="List archived snapshots for a project")
    p_ar_l.add_argument("--project-dir", required=True)

    p_ar_v = arch_sub.add_parser("verify", help="Re-hash every stored blob and optionally test staging reconstruction")
    p_ar_v.add_argument("--project-dir", required=True)
    p_ar_v.add_argument("snapshot")
    p_ar_v.add_argument("--deep", action="store_true")

    p_ar_d = arch_sub.add_parser("diff", help="File-level + semantic manuscript diff between snapshots or live WORKTREE")
    p_ar_d.add_argument("--project-dir", required=True)
    p_ar_d.add_argument("--from-snap", required=True)
    p_ar_d.add_argument("--to-snap", default="WORKTREE")

    p_ar_r = arch_sub.add_parser("restore", help="Undo-safe stage-verified restore of an archived snapshot")
    p_ar_r.add_argument("--project-dir", required=True)
    p_ar_r.add_argument("snapshot")

    # 8c. Five-Mode Lifecycle Governance, Reverse-Outline, Crosswalk & Zero-Sunk-Cost Overhaul Gate (`foundry lifecycle`)
    p_lc = sub.add_parser("lifecycle", help="5-mode lifecycle policies, reverse-outline, crosswalk, packaging & blind v0 overhaul gate")
    lc_sub = p_lc.add_subparsers(dest="lc_cmd", required=True)

    p_lc_p = lc_sub.add_parser("policy", help="Inspect allowed surgeries, locked obligations & upstream checks for a lifecycle mode")
    p_lc_p.add_argument("mode", choices=sorted(LIFECYCLE_POLICIES))

    p_lc_cl = lc_sub.add_parser("classify-letter", help="Classify review/decision letter into 3A Rebuttal, 3B Invited R&R, or 3C Relaunch + Champion Ledger")
    p_lc_cl.add_argument("letter_file")
    p_lc_cl.add_argument("--venue", default="")

    p_lc_ro = lc_sub.add_parser("reverse-outline", help="Build paragraph/section reverse outline and flag buried punchlines or bloated preliminaries")
    p_lc_ro.add_argument("tex_file")
    p_lc_ro.add_argument("--out", default="")

    p_lc_cw = lc_sub.add_parser("crosswalk", help="Compute deterministic `Old -> New` section/theorem/figure crosswalk & verify zero dangling refs")
    p_lc_cw.add_argument("before_tex")
    p_lc_cw.add_argument("after_tex")
    p_lc_cw.add_argument("--out", default="")

    p_lc_pk = lc_sub.add_parser("packaging", help="Audit `v0` + candidate Title/Abstract/Framing options against Anti-Slop Specificity Floor")
    p_lc_pk.add_argument("portfolio_json")

    p_lc_rd = lc_sub.add_parser("redo-plan", help="Tier (`P0..P3`) and ROI-rank proposed experiment redos/additions")
    p_lc_rd.add_argument("candidates_json")

    p_lc_cg = lc_sub.add_parser("compare-gate", help="Evaluate bidirectional `v0` vs. `Candidate` overhaul promotion gate")
    p_lc_cg.add_argument("gate_input_json")
    p_lc_cg.add_argument("--out", default="")

    # 9. PI Briefing, Reactive Marimo UI & Mission Control
    p_br = sub.add_parser("brief", help="Compile 5-section interactive `briefing.html` + 15-min `chalk_talk.md`")
    p_br.add_argument("--spec-json", required=True)
    p_br.add_argument("--out-dir", required=True)

    p_ui = sub.add_parser("ui", help="Generate (and optionally launch) reactive `marimo` Mission Control console")
    p_ui.add_argument("--out", default="")
    p_ui.add_argument("--launch", action="store_true")

    add_steer_arguments(sub.add_parser("steer", help="Change persistent PI controls for a project"))
    p_dir = sub.add_parser("directive", help="Drop a non-disruptive PI steering directive into a project inbox")
    p_dir.add_argument("project_id")
    p_dir.add_argument("message")

    sub.add_parser("status", help="Show multi-project ledger status and verify event hash chain")

    p_dash = sub.add_parser("dashboard", help="Render offline HTML Mission Control dashboard")
    p_dash.add_argument("--out", default="")

    # 10. HPC Infrastructure, Quotas, Storage Janitor & Slurm
    p_init = sub.add_parser("init", help="Initialize $HOME/.foundry and $SCRATCH/foundry cache redirections")
    p_init.add_argument("--apply-symlinks", action="store_true")
    p_init.add_argument("--overwrite-config", action="store_true")

    p_doc = sub.add_parser("doctor", help="Audit HPC quotas, $HOME cache bombs, agent CLIs, sibling skills, and dirty Git repos")
    p_doc.add_argument("--showquota-file", default="")

    p_st = sub.add_parser("storage", help="Non-destructive legacy workspace organizer & 4-tier cleanup advisor")
    st_sub = p_st.add_subparsers(dest="storage_cmd", required=True)
    p_st_adopt = st_sub.add_parser("adopt-legacy", help="Catalog existing messy directories via virtual symlinks")
    p_st_adopt.add_argument("--roots", nargs="+", required=True)
    p_st_adv = st_sub.add_parser("advise", help="Generate 4-tier plain-Chinese cleanup & .sqfs/.tar.zst compression advice")
    p_st_adv.add_argument("--roots", nargs="+", required=True)
    p_st_adv.add_argument("--cold-days", type=float, default=14.0)
    p_st_adv.add_argument("--min-pack-inodes", type=int, default=20)
    p_st_app = st_sub.add_parser("apply", help="Apply an approved cleanup plan transactionally")
    p_st_app.add_argument("plan_ref")
    p_st_app.add_argument("--tiers", default="1,2,3")
    p_st_app.add_argument("--approve", action="store_true")
    p_st_app.add_argument("--urgent", action="store_true")
    p_st_undo = st_sub.add_parser("undo", help="Restore quarantined files and unpack archives for a plan_id")
    p_st_undo.add_argument("plan_id")
    p_st_unp = st_sub.add_parser("unpack", help="Unpack a Tier-2 `.sqfs`, `.tar.zst`, or `.tar.gz` archive safely")
    p_st_unp.add_argument("archive")
    p_st_unp.add_argument("--dest", required=True)

    p_sl = sub.add_parser("slurm-plan", help="Generate quota/FairShare-safe Slurm array & 48h USR1 auto-requeue sbatch script(s)")
    p_sl.add_argument("--job-name", required=True)
    p_sl.add_argument("--command", required=True)
    p_sl.add_argument("--work-dir", required=True)
    p_sl.add_argument("--hours", type=float, default=24.0)
    p_sl.add_argument("--gpus", type=int, default=1)
    p_sl.add_argument("--array-total", type=int, default=1)
    p_sl.add_argument("--max-concurrent", type=int, default=8)
    p_sl.add_argument("--mode", choices=["exploratory", "standard", "deadline", "startup"], default="exploratory")
    p_sl.add_argument("--deadline-date", default="")
    p_sl.add_argument("--container-sqfs", default="")
    p_sl.add_argument("--out-script", default="")

    p_rem = sub.add_parser(
        "remote",
        help="Bootstrap privacy-preserving local->HPC persistent cockpit launcher (`--stay` auto-reconnect, `board`, `peek`, `send`)",
    )
    rem_sub = p_rem.add_subparsers(dest="remote_cmd", required=True)
    p_rm_ls = rem_sub.add_parser("discover-ssh", help="List non-wildcard SSH host aliases from local ~/.ssh/config")
    p_rm_ls.add_argument("--ssh-config", default="", help="Optional path to SSH config")

    p_rm_cn = rem_sub.add_parser(
        "connect",
        help="Pull private `0600` cluster profile over SSH and install local one-command cockpit shortcut (e.g., `vp`)",
    )
    p_rm_cn.add_argument("--host", default="", help="SSH Host alias from ~/.ssh/config (auto-detected if unambiguous)")
    p_rm_cn.add_argument("--shortcut", default="", help="Local command name to install in ~/.local/bin (defaults to profile setting)")
    p_rm_cn.add_argument("--bin-dir", default="", help="Optional target directory for shortcut binary (default: ~/.local/bin)")
    p_rm_cn.add_argument(
        "--sync-git-identity",
        action="store_true",
        help="Also apply the cluster profile's verified Git user.name & user.email to local `git config --global`",
    )

    p_rm_sv = rem_sub.add_parser(
        "init-server-profile",
        help="Write private `0600` cluster profile on the remote HPC `$HOME` (never stored in Git)",
    )
    p_rm_sv.add_argument("--out", default="~/.config/papers/remote_profile.json", help="Private profile path on cluster")
    p_rm_sv.add_argument("--manager-bin", default="~/.local/bin/papers", help="Remote workspace manager executable")
    p_rm_sv.add_argument("--default-target", default="hq", help="Default session/command opened when shortcut runs with no args")
    p_rm_sv.add_argument("--shortcut", default="vp", help="Preferred local shortcut command name")
    p_rm_sv.add_argument("--control-persist", default="12h", help="SSH ControlPersist duration (default: 12h)")
    p_rm_sv.add_argument("--git-name", default="", help="Verified Git author name to sync to new workstations")
    p_rm_sv.add_argument("--git-email", default="", help="Verified Git author email to sync to new workstations")

    p_rm_st = rem_sub.add_parser("status", help="Show active local->HPC remote cockpit configuration")
    p_rm_st.add_argument("--check-ssh", action="store_true", help=" unused/optional flag reserved for SSH mux check")

    # 11. Advanced Research-Company Rules, Scoped Departments, FTS5 Search & MCP Server
    add_company_commands(sub)

    return parser


def _print_getting_started(lang: str = "en") -> None:
    if lang == "zh":
        print(
            f"PaperArsenal v{__version__} · 定量论文核验、防走样修订与多锚点选题孵化套件\n\n"
            "三步快速上手（前两项纯本地零联网、无需配置任何大模型密钥）：\n"
            "  1. 10秒体验内置论文查错 : arsenal check --demo\n"
            "  2. 检查你当前的论文目录 : arsenal check . --venue JASA\n"
            "  3. 选题孵化与驾驭度评估 : arsenal synthesize --topic \"conformal prediction\" --venue auto\n"
            "  4. SSH 5标签终端看板    : arsenal top --demo --once\n"
            "  5. 交互式科研总控对话台 : arsenal chat --lang zh\n\n"
            "查看全部子命令说明请运行  : arsenal --help"
        )
    else:
        print(
            f"PaperArsenal v{__version__} · LaTeX Data Verification, Revision Workbench & Research Synthesis\n\n"
            "Quickstart (Steps 1-2 run 100% offline with zero LLM or network calls):\n"
            "  1. Try the 10-second demo audit : arsenal check --demo\n"
            "  2. Audit your own paper folder  : arsenal check . --venue JASA\n"
            "  3. Explore topics & venue fit   : arsenal synthesize --topic \"conformal prediction\" --venue auto\n"
            "  4. Preview SSH terminal TUI     : arsenal top --demo --once\n"
            "  5. Launch interactive console   : arsenal chat\n\n"
            "Run `arsenal --help` for the full command reference."
        )


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    profile = load_cluster_profile(args.profile)
    home, scratch = _resolve_roots(args, profile)
    if hasattr(args, "company_handler"):
        return args.company_handler(args, scratch)

    ui_lang = resolve_ui_lang(getattr(args, "sub_lang", "") or getattr(args, "lang", ""), home_dir=home)

    if args.cmd is None:
        _print_getting_started(ui_lang)
        return 0

    if args.cmd == "chat":
        ledger = _open_default_ledger(home, scratch)
        return run_interactive_console(ledger, home_dir=home, scratch_dir=scratch, lead_agent=args.lead, lang=ui_lang)

    if args.cmd in {"progress", "history"}:
        ledger = _open_default_ledger(home, scratch, ingest=False)
        snap = build_dashboard_snapshot(ledger, home, scratch, lang=ui_lang)
        if args.json:
            _print_out(snap, as_json=True)
        else:
            for project in snap["projects"]:
                for job in project["slurm_jobs"]:
                    if job["state"] == "OUTCOME_UNKNOWN":
                        project["progress"]["remaining_steps"].insert(0, f"Slurm job {job['slurm_job_id']} OUTCOME_UNKNOWN. GPU reservation retained.")
                if project["work_state"] == "BLOCKED_SLURM_CONFIG":
                    project["progress"]["remaining_steps"].insert(0, project["last_summary"])
            print(format_progress_report(snap, project_filter=args.project_id, lang=ui_lang, ascii_only=args.ascii))
        return 0

    if args.cmd == "align":
        w_dir = Path(args.dir).resolve()
        disc = discover_environment_and_workspace(w_dir)
        questions = build_socratic_interview_questions(disc)
        if args.discover:
            _print_out({"discovery": disc, "socratic_questions": questions}, as_json=True)
            return 0
        ledger = None if args.no_register and not (home / ".foundry/state/ledger.sqlite").is_file() else _open_default_ledger(home, scratch, ingest=False)
        if args.answers_json or args.defaults or not (sys.stdin.isatty() and sys.stdout.isatty()):
            ans: dict[str, Any] = {}
            if args.answers_json:
                cand_p = Path(args.answers_json)
                raw_json = args.answers_json if args.answers_json.lstrip().startswith("{") else cand_p.read_text(encoding="utf-8")
                ans = json.loads(raw_json)
            res = write_alignment_contract(
                w_dir,
                disc,
                answers=ans,
                ledger=ledger,
                register_in_ledger=not args.no_register,
            )
            _print_out(res, as_json=True)
            return 0
        res = run_interactive_alignment_wizard(w_dir, ledger=ledger, register_in_ledger=not args.no_register)
        if args.json:
            _print_out(res, as_json=True)
        return 0

    if args.cmd == "top":
        ledger = _open_default_ledger(home, scratch, ingest=False)
        return run_arsenal_top(
            ledger,
            home_dir=home,
            scratch_dir=scratch,
            once=args.once,
            refresh_sec=args.refresh_sec,
            no_color=args.no_color,
            ascii_only=args.ascii,
            initial_tab=args.tab,
            lang=ui_lang,
            demo=args.demo,
        )

    if args.cmd == "watch":
        ledger = _open_default_ledger(home, scratch, ingest=False)
        return run_arsenal_watch(
            ledger,
            home_dir=home,
            scratch_dir=scratch,
            once=args.once,
            interval_sec=args.interval_sec,
            ascii_only=args.ascii,
            lang=ui_lang,
        )

    if args.cmd == "serve":
        ledger = _open_default_ledger(home, scratch, ingest=False)
        return run_arsenal_serve(
            ledger,
            home_dir=home,
            scratch_dir=scratch,
            host=args.host,
            port=(args.port if args.port > 0 else None),
            allow_lan=args.allow_lan,
            open_browser=args.open_browser,
            lang=ui_lang,
        )

    if args.cmd == "synthesize":
        rep_s = run_multi_anchor_synthesis(
            topic=args.topic,
            venue=args.venue,
            me=args.me,
            me_bib=Path(args.me_bib).expanduser().resolve() if args.me_bib else None,
            me_dir=Path(args.me_dir).expanduser().resolve() if args.me_dir else None,
            my_skills=args.my_skills,
            scholars=list(args.scholar or []),
            liked_papers=list(args.paper or []),
            has_real_dataset=bool(args.has_real_dataset),
            has_hpc_gpu=not bool(args.no_gpu),
            online=bool(args.online),
        )
        if args.scaffold > 0 and rep_s.get("status") != "ABSTAIN_UNRECOGNIZED_TOPIC":
            import re as _re
            import time as _time

            raw_topic = rep_s["topic_resolved"]
            slug = _re.sub(r"[^A-Za-z0-9._-]+", "-", raw_topic).strip("-").lower()[:32] or "topic"
            digest8 = hashlib.sha256(f"{raw_topic}:{args.scaffold}:{int(_time.time() * 1000)}".encode("utf-8")).hexdigest()[:8]
            default_priv = home / ".arsenal" / "private" / "synthesis" / f"{slug}-opt{args.scaffold}-{digest8}"
            out_target = Path(args.out_dir).expanduser() if args.out_dir else default_priv
            rep_s["scaffold"] = scaffold_seed_working_paper(
                rep_s,
                option_id=args.scaffold,
                out_dir=out_target,
                run_pilot_now=True,
                overwrite=bool(args.overwrite),
                lang=ui_lang,
            )
        if args.json:
            _print_out(rep_s, as_json=True)
        else:
            print(format_synthesis_report(rep_s, lang=ui_lang))
            if rep_s.get("scaffold"):
                sc = rep_s["scaffold"]
                if ui_lang == "zh":
                    print(f"\n[已生成私密 85 分起点工作区]: {sc['scaffold_dir']}")
                    print(f"  - 主稿与表格溯源: {sc['files_created']['main_tex']}  |  {sc['files_created']['trace_manifest']}")
                    print(f"  - JASA 复现清单 : {sc['files_created']['acc_form_md']}")
                    print(f"  - 20分钟吃透包  : {sc['files_created']['briefing_html']}")
                    print(f"  - 合作敲门备忘  : {sc['files_created']['collaborator_note_md']}")
                else:
                    print(f"\n[Materialized private seed workspace]: {sc['scaffold_dir']}")
                    print(f"  - Manuscript & trace : {sc['files_created']['main_tex']}  |  {sc['files_created']['trace_manifest']}")
                    print(f"  - JASA ACC checklist : {sc['files_created']['acc_form_md']}")
                    print(f"  - 20-min mastery pack: {sc['files_created']['briefing_html']}")
                    print(f"  - Co-author note     : {sc['files_created']['collaborator_note_md']}")
        return 0

    if args.cmd == "check":
        if args.demo or args.demo_fixed:
            demo_parent = scratch / "foundry" / "demos"
            p_dir = materialize_simulation_demo(demo_parent, fixed=bool(args.demo_fixed))
            resolved_venue = "JASA" if args.venue.lower() == "auto" else args.venue
        else:
            p_dir = Path(args.project_dir).resolve()
            resolved_venue = infer_venue_for_dir(p_dir, fallback="ICML") if args.venue.lower() == "auto" else args.venue
        rep_c = run_harmonized_cross_repo_check(
            project_dir=p_dir,
            venue=resolved_venue,
            draft=not args.strict_submission,
            design=args.design,
            ai_assisted=args.strict_submission,
            global_litdb_path=home / ".foundry" / "state" / "litdb.sqlite",
            manifest_path=Path(args.manifest).expanduser().resolve() if args.manifest else None,
            results_paths=[Path(rp).expanduser().resolve() for rp in args.results] if args.results else None,
        )
        if args.json:
            _print_out(rep_c, as_json=True)
        else:
            ver_map = rep_c.get("verifier_statuses") or {}
            ver_line = " | ".join(f"{k}={v}" for k, v in ver_map.items())
            reports = rep_c.get("reports") or {}
            mf = int(rep_c.get("must_fix_count") or 0)
            tot_v = max(1, len(ver_map))
            pass_v = sum(1 for v in ver_map.values() if str(v).upper() in {"PASS", "EXECUTED"})
            est_ready = min(100 if mf == 0 else max(25, 88 - 10 * mf), int(round((pass_v / tot_v) * 100)))
            est_p = _revision_score(
                base_rate=lookup_venue_base_rate(str(rep_c["venue"])),
                review_score=None,
                must_fix_count=mf,
                passed_gates=int(round((pass_v / tot_v) * 10)),
            )
            r_bar = render_progress_bar(est_ready, width=14, ascii_only=False)
            is_zh = ui_lang == "zh"
            if is_zh:
                print(f"=== PaperArsenal v{__version__} · 稿件检查 (`arsenal check`) ===")
                print(f"  项目目录   : {rep_c['project_dir']}")
                print(f"  主稿与刊会 : {rep_c.get('main_tex') or '(未检测到)'}  |  目标刊会: {rep_c['venue']}")
                print(f"  当前完成度 : {r_bar}  |  修订评分: {est_p:.1f}%  (必改项={mf}, 总项数={rep_c['total_triage_items']})")
            else:
                print(f"=== PaperArsenal v{__version__} · Manuscript Audit (`arsenal check`) ===")
                print(f"  Project     : {rep_c['project_dir']}")
                print(f"  Manuscript  : {rep_c.get('main_tex') or '(none detected)'}  |  Venue: {rep_c['venue']}")
                print(f"  Readiness   : {r_bar}  |  Revision score: {est_p:.1f}%  (must_fix={mf}, total_findings={rep_c['total_triage_items']})")
            if ver_line:
                print(f"  {'子项状态   ' if is_zh else 'Gates       '}: {ver_line}")
            rev_fp = Path(str(reports.get("review_json") or ""))
            if rev_fp.is_file():
                try:
                    rev_obj = json.loads(rev_fp.read_text(encoding="utf-8"))
                    raw_props = rev_obj.get("proposals") if isinstance(rev_obj.get("proposals"), list) else (rev_obj.get("items") or [])
                    must_items = [it for it in raw_props if isinstance(it, dict) and it.get("severity") == "must_fix"]
                    if must_items:
                        print("  优先待解决 :" if is_zh else "  Top Blockers:")
                        for it in must_items[:4]:
                            lbl = str(it.get("title") or it.get("why") or it.get("category") or "Issue").strip()
                            print(f"    - {lbl}")
                except (OSError, json.JSONDecodeError):
                    pass
            if reports.get("workbench_html"):
                print(f"  {'HTML核查报告' if is_zh else 'HTML Report '}: {reports['workbench_html']}")
            if reports.get("checkpoint_md"):
                print(f"  {'汇总报告   ' if is_zh else 'Summary MD  '}: {reports['checkpoint_md']}")
            if is_zh:
                print("  下一步建议 : `arsenal register` (锁定 v0 开启版本与修订评分追踪) | `arsenal top --lang zh` (终端看板)")
            else:
                print("  Next Steps  : `arsenal register` (track v0->v1 & Revision score) | `arsenal top` (5-tab SSH TUI) | `arsenal serve`")
        return 0 if rep_c["passed"] else 2

    if args.cmd == "register":
        ledger = _open_default_ledger(home, scratch)
        reg_dir = Path(args.project_dir).resolve()
        reg_venue = infer_venue_for_dir(reg_dir, fallback="ICML") if args.venue.lower() == "auto" else args.venue
        res = onboard_project_to_foundry(
            ledger,
            reg_dir,
            venue=reg_venue,
            project_id=args.id,
            title=args.title,
            scope=args.scope,
            design=args.design,
        )
        _print_out(res, as_json=True)
        return 0

    if args.cmd == "autopilot":
        if not (args.stop or args.status) and get_daemon_status(home).get("daemon_running"):
            _print_out({"error": "Controller already running. Use arsenal watch or autopilot --status."}, as_json=True)
            return 2
        ledger = _open_default_ledger(home, scratch, ingest=not args.status)
        if args.stop:
            stop_fp = home / ".foundry" / "state" / "autopilot.stop"
            stop_fp.parent.mkdir(parents=True, exist_ok=True)
            stop_fp.write_text("stop\n", encoding="utf-8")
            cancelled: list[str] = []
            if args.cancel_slurm and shutil.which("scancel"):
                for p in ledger.list_projects():
                    for jb in p.get("slurm_jobs") or []:
                        jid = str(jb.get("slurm_job_id", "")).strip()
                        if jid and str(jb.get("state", "")).upper() in {"WAITING_SLURM", "RUNNING", "PENDING"}:
                            subprocess.run([shutil.which("scancel") or "scancel", jid], check=False, timeout=8)
                            ledger.upsert_slurm_job(jb["job_key"], p["project_id"], jb["script_path"], "CANCELLED", slurm_job_id=jid)
                            cancelled.append(jid)
            _print_out({"stop_signal_written": str(stop_fp), "cancelled_slurm_jobs": cancelled}, as_json=True)
            return 0
        if args.status:
            _print_out(
                {"daemon": get_daemon_status(home), "projects": ledger.list_projects()},
                as_json=True,
            )
            return 0
        if args.continuous:
            b_cfg = ClosedLoopBudget(
                max_cycles=args.max_cycles,
                max_agent_calls_per_project=args.max_agent_calls,
                max_gpu_hours_per_project=args.max_gpu_hours,
                slurm_accounting_grace_sec=args.slurm_accounting_grace_sec,
                max_no_improve_streak=args.max_no_improve,
                poll_interval_sec=args.interval_sec,
                lean_mode=args.lean_mode,
                git_branch_prefix=args.git_branch_prefix,
                enforce_final_cold_gate=bool(args.final_cold_gate),
                min_cold_blind_score=float(args.min_cold_score),
                min_cold_presentation_score=float(args.min_cold_presentation),
            )
            res = run_continuous_autonomous_team(
                ledger,
                home_dir=home,
                scratch_dir=scratch,
                project_filter=args.project,
                budget=b_cfg,
                profile=profile,
            )
            _print_out(res, as_json=True)
            return 0
        res = run_multi_project_autopilot(
            ledger,
            home_dir=home,
            scratch_dir=scratch,
            project_filter=args.project,
            max_cycles=min(args.max_cycles, 1) if "--max-cycles" not in (argv or sys.argv) else args.max_cycles,
            interval_sec=args.interval_sec,
            allow_online_peers=args.online_peers,
            invoke_agents=args.invoke_agents,
        )
        _print_out(res, as_json=True)
        return 0

    if args.cmd == "portal":
        ledger = _open_default_ledger(home, scratch)
        out_p = Path(args.out).resolve() if args.out else (scratch / "foundry" / "portal" / "index.html")
        written = render_multi_project_portal_html(ledger, out_p, get_daemon_status(home))
        _print_out({"portal_html": written}, as_json=True)
        return 0

    if args.cmd == "craft":
        if args.craft_cmd == "structure":
            tex_s = Path(args.tex_file).read_text(encoding="utf-8", errors="ignore")
            supp_s = Path(args.supplement).read_text(encoding="utf-8", errors="ignore") if args.supplement else ""
            peers_d = Path(args.peers_dir).resolve() if args.peers_dir else None
            pdf_p = Path(args.pdf).resolve() if args.pdf else None
            rep = audit_macro_structure_and_supplement(
                tex_s,
                supplement_tex=supp_s,
                venue=args.venue,
                peer_tex_dir=peers_d,
                compiled_pdf=pdf_p,
            )
            if args.out_navigator:
                out_nav = Path(args.out_navigator).resolve()
                out_nav.parent.mkdir(parents=True, exist_ok=True)
                out_nav.write_text(rep["supplement_navigator"]["navigator_latex"], encoding="utf-8")
            _print_out(rep, as_json=True)
            return 0 if rep["passed"] else 2
        if args.craft_cmd == "math-diet":
            tex_s = Path(args.tex_file).read_text(encoding="utf-8", errors="ignore")
            peers_d = Path(args.peers_dir).resolve() if args.peers_dir else None
            _print_out(audit_math_cognitive_load(tex_s, peer_tex_dir=peers_d), as_json=True)
            return 0
        if args.craft_cmd == "preserve-theorems":
            b_tex = Path(args.before_tex).read_text(encoding="utf-8", errors="ignore")
            a_tex = Path(args.after_tex).read_text(encoding="utf-8", errors="ignore")
            rep = verify_theorem_math_preservation(b_tex, a_tex)
            _print_out(rep, as_json=True)
            return 0 if rep["passed"] else 2
        if args.craft_cmd == "abstract-bloat":
            cur_t = Path(args.tex_file).read_text(encoding="utf-8", errors="ignore")
            bef_t = Path(args.before_tex).read_text(encoding="utf-8", errors="ignore") if args.before_tex else ""
            v0_t = Path(args.v0_tex).read_text(encoding="utf-8", errors="ignore") if args.v0_tex else ""
            rep_ab = audit_abstract_and_cumulative_bloat(
                cur_t,
                before_tex=bef_t,
                baseline_v0_tex=v0_t,
                venue=args.venue,
                max_cumulative_word_ratio=args.max_v0_ratio,
            )
            _print_out(rep_ab, as_json=True)
            return 0 if rep_ab["passed"] else 2

    if args.cmd == "arena":
        v_tuple = tuple(x.strip() for x in str(args.vendors).split(",") if x.strip()) or ("carbon", "astra", "opus")
        out_p = Path(args.out).resolve()
        if args.arena_cmd == "panel":
            supp_p = Path(args.supp).resolve() if args.supp else None
            res_pn = run_blind_panel(args.venue, Path(args.entry).resolve(), supp_p, out_p, vendors=v_tuple)
            _print_out(res_pn, as_json=True)
            return 0 if res_pn.get("responded_count", 0) > 0 else 2
        if args.arena_cmd == "duel":
            lb1, p1, s1 = parse_candidate_spec(args.v1)
            lb2, p2, s2 = parse_candidate_spec(args.v2)
            res_dl = run_pairwise_blind_duel(
                args.venue,
                lb1,
                sanitize_blind_manuscript(p1, s1),
                lb2,
                sanitize_blind_manuscript(p2, s2),
                out_p,
                vendors=v_tuple,
            )
            _print_out(res_dl, as_json=True)
            return 0
        if args.arena_cmd == "tournament":
            if len(args.candidate) < 2:
                parser.error("`arsenal arena tournament` requires at least two `--candidate` arguments.")
            cands = [parse_candidate_spec(spec) for spec in args.candidate]
            res_tn = run_blind_tournament(args.venue, cands, out_p, vendors=v_tuple)
            _print_out(res_tn, as_json=True)
            return 0

    if args.cmd == "run":
        ledger = _open_default_ledger(home, scratch)
        handlers = (
            build_active_stage_handlers(
                ledger,
                allow_online_peers=args.online_peers,
                invoke_agents=args.invoke_agents,
            )
            if args.active
            else None
        )
        res = run_autopilot_pipeline(
            ledger,
            args.project,
            Path(args.dir).resolve(),
            stage_handlers=handlers,
            until_stage=args.until,
        )
        _print_out(res, as_json=True)
        return 0 if res.get("status") in ("active", "completed") else 2

    if args.cmd == "controller-job":
        w_dir: Path | PurePosixPath = PurePosixPath(args.dir) if args.dir.startswith("/") else Path(args.dir).resolve()
        script = render_self_resubmitting_controller_sbatch(args.project, w_dir, profile, max_resubmits=args.max_hops)
        if args.out:
            Path(args.out).write_text(script, encoding="utf-8", newline="\n")
        print(script)
        return 0

    if args.cmd == "beads":
        eng = BeadEngine(Path(args.db).resolve(), contract_path=builtin_v02_contract_path())
        if args.beads_cmd == "ready":
            _print_out([b.__dict__ for b in eng.ready_beads()], as_json=True)
            return 0
        if args.beads_cmd == "brief":
            print(eng.render_cold_start_brief(args.bead_id))
            return 0
        if args.beads_cmd == "coverage":
            rt = Path(args.root).resolve() if args.root else Path.cwd().resolve()
            cov = eng.audit_contract_coverage(root_dir=rt)
            _print_out(cov, as_json=True)
            return 0 if cov["all_requirements_verified"] else 2

    if args.cmd == "pitch":
        venues = [v.strip() for v in args.venues.split(",") if v.strip()]
        cards = generate_pitch_cards(args.topic, venues, collaborator=args.collaborator, online_lookup=args.online)
        if args.check_title:
            _print_out(
                {"pitches": [c.to_dict() for c in cards], "title_audit": audit_title_against_venue_trends(args.check_title)},
                as_json=True,
            )
        elif args.json:
            _print_out([c.to_dict() for c in cards], as_json=True)
        elif ui_lang == "zh":
            print(format_pitch_cards_zh(cards))
        else:
            for idx_c, c in enumerate(cards, start=1):
                d = c.to_dict()
                print(f"[{idx_c}] {d.get('title', args.topic)} ({', '.join(d.get('target_venues') or venues)})")
                print(f"    Playbook : {d.get('playbook', '-')}  |  Velocity: {d.get('topic_velocity_score', '-')}")
                print(f"    Angle    : {d.get('plain_pitch') or d.get('core_question') or d.get('summary', '-')}")
        return 0

    if args.cmd == "new":
        proj_dir = Path(args.dir).resolve() if args.dir else (scratch / "foundry" / "projects" / args.id)
        layout = scaffold_four_view_project(proj_dir, args.id, args.title, args.venue)
        ledger = _open_default_ledger(home, scratch)
        ledger.register_project(args.id, args.title, "new", args.venue, args.playbook, proj_dir, stage="stage0_radar")
        _print_out(layout, as_json=True)
        return 0

    if args.cmd == "adopt":
        d_dir = Path(args.draft_dir).resolve()
        snap = d_dir / ".foundry" / "adopt_snapshot"
        rep = adopt_existing_draft(d_dir, snap)
        proj_id = args.id or f"{d_dir.name}-{hashlib.sha256(str(d_dir).encode('utf-8')).hexdigest()[:6]}"
        ledger = _open_default_ledger(home, scratch)
        proj_id = ledger._project_ref(proj_id)
        ledger.register_project(proj_id, d_dir.name, "adopt", "TBD", "adopted", d_dir)
        rep["project_id"] = proj_id
        _print_out(rep, as_json=True)
        return 0

    if args.cmd == "retarget":
        _print_out(retarget_manuscript(Path(args.tex_dir).resolve(), args.from_venue, args.to_venue), as_json=True)
        return 0

    if args.cmd == "revise":
        _print_out(parse_decision_letter(Path(args.letter_file).read_text(encoding="utf-8")), as_json=True)
        return 0

    if args.cmd == "canon":
        from paper_arsenal.canon.authority_hierarchy import AUTHORITY_PYRAMID, verify_monotonic_style_and_taste_ratchet

        p_dir = Path(args.project_dir).resolve() if args.project_dir else None
        if args.ratchet_before and args.ratchet_after:
            bef = Path(args.ratchet_before).read_text(encoding="utf-8", errors="ignore")
            aft = Path(args.ratchet_after).read_text(encoding="utf-8", errors="ignore")
            res_r = verify_monotonic_style_and_taste_ratchet(bef, aft, venue=args.venue, project_dir=p_dir)
            _print_out(res_r, as_json=True)
            return 0 if res_r["passed"] else 2
        if args.hierarchy:
            _print_out({"precedence": "T0 > T1 > T2 > T3 > T4", "tiers": AUTHORITY_PYRAMID}, as_json=True)
            return 0
        print(build_writer_canon_brief(args.stage, args.venue, project_dir=p_dir))
        return 0

    if args.cmd == "calibrate-tex":
        import time
        import urllib.request

        p_dir = Path(args.peers_dir).resolve()
        p_dir.mkdir(parents=True, exist_ok=True)
        for idx, raw_aid in enumerate(args.arxiv_ids or []):
            clean_aid = raw_aid.strip().replace("arXiv:", "")
            if not clean_aid:
                continue
            dest = p_dir / f"{clean_aid.replace('/', '_')}.gz"
            if dest.is_file() and dest.stat().st_size > 128:
                continue
            if idx > 0:
                time.sleep(3.0)
            req = urllib.request.Request(
                f"https://arxiv.org/e-print/{clean_aid}",
                headers={"User-Agent": "PaperArsenal/2.2 (https://github.com/ChaoanLi/PaperArsenal)"},
            )
            with urllib.request.urlopen(req, timeout=25) as resp:
                raw_b = resp.read(60 * 1024 * 1024 + 1)
            if len(raw_b) <= 60 * 1024 * 1024 and raw_b[:5] != b"%PDF-":
                dest.write_bytes(raw_b)

        children = sorted(p_dir.iterdir())
        sources = (
            [c for c in children if c.is_dir() and not c.name.startswith(".")]
            + [c for c in children if c.is_file() and c.name.lower().endswith((".tar.gz", ".tgz", ".tar", ".gz", ".tex", ".ltx"))]
        )
        peer_fp = build_peer_tex_fingerprint(sources, venue=args.venue)
        if args.out:
            out_fp = Path(args.out).resolve()
            out_fp.parent.mkdir(parents=True, exist_ok=True)
            out_fp.write_text(json.dumps(peer_fp, indent=2, ensure_ascii=False), encoding="utf-8")
        res_payload: dict[str, Any] = {"peer_fingerprint": peer_fp}
        if args.candidate:
            bef = Path(args.before).resolve() if args.before else None
            res_payload["candidate_calibration"] = compare_candidate_to_peer_fingerprint(
                Path(args.candidate).resolve(),
                peer_fp,
                before_source=bef,
            )
        _print_out(res_payload, as_json=True)
        return 0

    if args.cmd == "workspace-lint":
        out_w = lint_four_view_workspace(Path(args.project_dir).resolve())
        if args.before_tex and args.after_tex:
            out_w["subtraction_audit"] = run_subtraction_audit(
                Path(args.before_tex).read_text(encoding="utf-8"),
                Path(args.after_tex).read_text(encoding="utf-8"),
            )
        _print_out(out_w, as_json=True)
        return 0

    if args.cmd == "cite":
        vault = ScholarVault(scratch / "foundry" / "vault")
        if args.cite_cmd == "fetch":
            gate = vault.fetch_remote_fulltext(args.key, arxiv_id=args.arxiv, doi=args.doi, contact_email=args.email)
            _print_out(gate.to_dict(), as_json=True)
            return 0 if gate.status == "PASS" else 2
        if args.cite_cmd == "verify-quote":
            src = Path(args.source_file).read_text(encoding="utf-8", errors="ignore")
            card = verify_claim_against_source(args.key, src, args.quote, args.locator)
            _print_out(card.to_dict(), as_json=True)
            return 0 if card.verified else 2
        if args.cite_cmd == "audit-bib":
            tex_t = Path(args.tex).read_text(encoding="utf-8", errors="ignore")
            bib_t = Path(args.bib).read_text(encoding="utf-8", errors="ignore")
            dep_t = Path(args.deps).read_text(encoding="utf-8", errors="ignore") if args.deps else ""
            _print_out(audit_bibliography_hygiene(tex_t, bib_t, target_venue=args.venue, dependency_files_text=dep_t), as_json=True)
            return 0
        if args.cite_cmd == "verify-doi":
            bib_t = Path(args.bib_file).read_text(encoding="utf-8", errors="ignore")
            gate = verify_bib_entries_doi_and_title(bib_t, online_lookup=args.online)
            _print_out(gate.to_dict(), as_json=True)
            return 0 if gate.status == "PASS" else 2
        if args.cite_cmd == "compile-bib":
            bib_t = Path(args.bib_file).read_text(encoding="utf-8", errors="ignore")
            j_style = "iso4" if args.venue.strip().lower() in {"aos", "annals-of-statistics", "biometrika", "bernoulli", "siam-juq", "iso4"} else "full"
            res_b = compile_venue_styled_bib(bib_t, journal_style=j_style)
            if args.out:
                Path(args.out).write_text(res_b["compiled_bib"], encoding="utf-8", newline="\n")
            _print_out(res_b, as_json=True)
            return 0 if res_b["clean"] else 2
        if args.cite_cmd == "active-groups":
            bib_t = Path(args.bib).read_text(encoding="utf-8", errors="ignore") if args.bib else ""
            _print_out(discover_active_subtopic_reviewer_groups(args.topic, bib_t, online_lookup=args.online), as_json=True)
            return 0
        if args.cite_cmd == "audit-related-work":
            tex_t = Path(args.tex_file).read_text(encoding="utf-8", errors="ignore")
            rep_rw = audit_related_work_laundry_list(tex_t)
            _print_out(rep_rw, as_json=True)
            return 0 if not rep_rw["laundry_list_detected"] else 2
        if args.cite_cmd == "ingest-inbox":
            p_in = Path(args.project_dir).resolve()
            if args.bib:
                bib_t = Path(args.bib).read_text(encoding="utf-8", errors="ignore")
            else:
                bib_t = "\n".join(b.read_text(encoding="utf-8", errors="ignore") for b in sorted(p_in.rglob("*.bib")))
            local_vault = ScholarVault(p_in / ".foundry" / "vault") if (p_in / "pdf_inbox").is_dir() else vault
            rep_in = local_vault.ingest_pdf_inbox(p_in, bib_text=bib_t)
            _print_out(rep_in, as_json=True)
            return 0

    if args.cmd == "lit":
        ev_mgr = EvidenceMatrixManager(Path(args.project_dir).resolve(), global_litdb_path=home / ".foundry" / "state" / "litdb.sqlite")
        if args.lit_cmd == "init-protocol":
            _print_out(
                ev_mgr.init_protocol(
                    research_question=args.question,
                    study_design=args.design,
                    inclusion_criteria=list(args.inclusion),
                    exclusion_criteria=list(args.exclusion),
                ),
                as_json=True,
            )
            return 0
        if args.lit_cmd == "log-search":
            _print_out(
                ev_mgr.log_search_track(
                    track_id=args.track,
                    database=args.database,
                    query=args.query,
                    hit_count=args.hits,
                    included_count=args.kept,
                    screening_rationale=args.reason,
                ),
                as_json=True,
            )
            return 0
        if args.lit_cmd == "add-evidence":
            spec_ev = json.loads(Path(args.spec_json).read_text(encoding="utf-8"))
            _print_out(ev_mgr.add_evidence_row(**spec_ev), as_json=True)
            return 0
        if args.lit_cmd == "resolve-trace":
            _print_out(
                ev_mgr.resolve_primary_trace(
                    ticket_id=args.trace_id,
                    primary_cite_key=args.primary_key,
                    primary_full_text=Path(args.source_file).read_text(encoding="utf-8", errors="ignore"),
                    primary_locator=args.locator,
                    primary_quote=args.quote,
                ),
                as_json=True,
            )
            return 0
        if args.lit_cmd == "check-gap":
            res_g = ev_mgr.evaluate_field_gap_claim(args.statement)
            _print_out(res_g, as_json=True)
            return 0 if res_g["verified_field_gap"] else 2
        if args.lit_cmd == "cold-audit":
            tex_t = Path(args.tex_file).read_text(encoding="utf-8", errors="ignore")
            gate_ca = ev_mgr.run_cold_session_paragraph_audit(tex_t)
            _print_out(gate_ca.to_dict(), as_json=True)
            return 0 if gate_ca.status == "PASS" else 2
        if args.lit_cmd == "ai-disclosure":
            _print_out({"venue": args.venue, "statement": ev_mgr.compile_ai_disclosure_statement(args.venue)}, as_json=True)
            return 0
        if args.lit_cmd == "taxonomy":
            _print_out(ev_mgr.build_assumption_school_taxonomy(), as_json=True)
            return 0

    if args.cmd == "formal":
        if args.formal_cmd == "check-bound":
            params = json.loads(args.params_json)
            gate = evaluate_bound_non_vacuous(args.expr, params, trivial_baseline=args.trivial_baseline)
            _print_out(gate.to_dict(), as_json=True)
            return 0 if gate.status == "PASS" else 2
        if args.formal_cmd == "check-lean":
            gate = verify_lean4_file(Path(args.lean_file).resolve(), args.theorems, set(args.megatheorems or []))
            _print_out(gate.to_dict(), as_json=True)
            return 0 if gate.status == "PASS" else 2
        if args.formal_cmd == "audit-tex":
            _print_out(audit_math_hygiene_diagnostics(Path(args.tex_file).read_text(encoding="utf-8")), as_json=True)
            return 0
        if args.formal_cmd == "check-alignment":
            gate = verify_latex_to_lean_statement_alignment(
                Path(args.tex_file).read_text(encoding="utf-8", errors="ignore"),
                Path(args.lean_file).read_text(encoding="utf-8", errors="ignore"),
            )
            _print_out(gate.to_dict(), as_json=True)
            return 0 if gate.status == "PASS" else 2
        if args.formal_cmd == "anti-mathiness":
            rep_am = audit_anti_mathiness_suite(Path(args.tex_file).read_text(encoding="utf-8", errors="ignore"))
            _print_out(rep_am, as_json=True)
            return 0 if rep_am["passed"] else 2
        if args.formal_cmd == "scaffold":
            tex_src = Path(args.tex_file).read_text(encoding="utf-8", errors="ignore")
            res_sc = scaffold_lean4_blueprint_from_latex(tex_src, Path(args.out_dir), module_name=args.module_name)
            _print_out(res_sc, as_json=True)
            return 0

    if args.cmd == "git":
        from paper_arsenal.submission.git_workflow import (
            audit_git_and_overleaf_hygiene,
            export_clean_overleaf_bundle,
            install_human_ai_git_ignore,
            manage_native_arsenal_branch,
            promote_verified_incumbent_to_working_tree,
        )

        if args.git_cmd in {"status", "audit"}:
            roots = getattr(args, "roots", []) or []
            if roots:
                reports_list = []
                for rt_s in roots:
                    rt_p = Path(rt_s).resolve()
                    git_dirs = [rt_p] if (rt_p / ".git").exists() else [g.parent for g in sorted(rt_p.rglob(".git"))[:25]]
                    for gd in (git_dirs or [rt_p]):
                        reports_list.append(audit_git_and_overleaf_hygiene(gd, double_blind=not args.single_blind, lang=ui_lang))
                _print_out({"repositories": reports_list}, as_json=True)
                return 0
            rep_g = audit_git_and_overleaf_hygiene(Path(args.project_dir), double_blind=not args.single_blind, lang=ui_lang)
            if args.json or getattr(args, "sub_json", False):
                _print_out(rep_g, as_json=True)
            else:
                if ui_lang == "zh":
                    print(f"=== PaperArsenal Git & Overleaf 仓库状态 ({rep_g['project_dir']}) ===")
                    print(f"  Git 分支与远端 : {rep_g['branch'] or '(未初始化)'} | 远端={len(rep_g['remotes'])} | 未推送 commit={rep_g['unpushed_commits']} | 修改文件={rep_g['modified_files']}")
                    print(f"  人机隔离与体积 : .arsenal/.foundry 已忽略={'是' if rep_g['ai_dirs_ignored'] else '否'} | Overleaf 手稿体积={rep_g['overleaf_manuscript_mb']} MB")
                else:
                    print(f"=== PaperArsenal Git & Overleaf Hygiene ({rep_g['project_dir']}) ===")
                    print(f"  Git & Backup   : branch={rep_g['branch'] or '(none)'} | remotes={len(rep_g['remotes'])} | unpushed={rep_g['unpushed_commits']} | modified={rep_g['modified_files']}")
                    print(f"  Overleaf & AI  : .arsenal/.foundry ignored={rep_g['ai_dirs_ignored']} | Overleaf paper size={rep_g['overleaf_manuscript_mb']} MB")
                for rk in rep_g["risks"]:
                    print(f"  [{rk['severity']}] {rk['message']}")
            return 0
        if args.git_cmd == "init-ignore":
            res_ig = install_human_ai_git_ignore(Path(args.project_dir), local_only=not args.tracked_gitignore)
            _print_out(res_ig, as_json=True)
            return 0
        if args.git_cmd == "sync-overleaf":
            res_ol = export_clean_overleaf_bundle(
                Path(args.project_dir),
                Path(args.out),
                scrub_comments=not args.keep_comments,
            )
            _print_out(res_ol, as_json=True)
            return 0 if (res_ol["leak_scan_status"] == "PASS" and res_ol["within_20mb_overleaf_cap"]) else 2
        if args.git_cmd == "promote":
            res_pr = promote_verified_incumbent_to_working_tree(Path(args.project_dir), apply=args.apply)
            _print_out(res_pr, as_json=True)
            return 0
        if args.git_cmd == "branch":
            wt_p = Path(args.worktree).expanduser().resolve() if args.worktree else None
            res_br = manage_native_arsenal_branch(Path(args.project_dir), branch_name=args.name, checkout_worktree=wt_p)
            _print_out(res_br, as_json=True)
            return 0 if res_br.get("synced") else 2

    if args.cmd == "table-compile":
        spec_d = json.loads(Path(args.spec_json).read_text(encoding="utf-8"))
        if args.ablation:
            print(compile_kaiming_ablation_table(spec_d["caption"], spec_d["label"], spec_d["headers"], spec_d["rows"]))
        else:
            print(
                compile_kaiming_benchmark_table(
                    spec_d["caption"],
                    spec_d["label"],
                    spec_d["metrics"],
                    spec_d["fair_rows"],
                    oracle_rows=spec_d.get("oracle_rows"),
                    venue=args.venue,
                    note_text=spec_d.get("note_text", ""),
                )
            )
        return 0

    if args.cmd == "fig-lint":
        if args.emit_style:
            print(export_matplotlib_style_py(args.venue))
            return 0
        out_res: dict[str, Any] = {}
        if args.recommend_chart:
            out_res["chart_recommendation"] = recommend_chart_type(args.recommend_chart)
        if args.palette:
            out_res["palette_accessibility"] = audit_palette_accessibility(list(args.palette))
        if args.tex:
            out_res["tex_audit"] = audit_manuscript_visuals_and_tells(
                Path(args.tex).read_text(encoding="utf-8", errors="ignore"),
                venue=args.venue,
            )
        if args.pdf:
            out_res["pdf_audit"] = lint_compiled_pdf(Path(args.pdf), waive_ink_density=args.waive_ink_density)
        _print_out(out_res, as_json=True)
        return 0

    if args.cmd == "submission":
        if args.subm_cmd == "rebuttal-bank":
            tex_opt = Path(args.tex).read_text(encoding="utf-8", errors="ignore") if args.tex else ""
            _print_out(build_rebuttal_bank_plan(args.venue, domain=args.domain, tex_text=tex_opt), as_json=True)
            return 0
        if args.subm_cmd == "diagnose-paper":
            txt = Path(args.tex_file).read_text(encoding="utf-8", errors="ignore")
            _print_out(diagnose_abstract_and_champion_kit(txt), as_json=True)
            return 0
        if args.subm_cmd == "nominations":
            from paper_arsenal.scholar.citations import parse_bibtex_entries

            bib_entries = parse_bibtex_entries(Path(args.bib).read_text(encoding="utf-8", errors="ignore"))
            _print_out(
                build_routing_and_nomination_pack(
                    venue=args.venue,
                    tex_text="",
                    bib_entries=bib_entries,
                    coi_surnames_or_institutions=list(args.coi_surnames),
                ),
                as_json=True,
            )
            return 0
        if args.subm_cmd == "check-reuse":
            tex_opt = Path(args.tex).read_text(encoding="utf-8", errors="ignore") if args.tex else ""
            gate_ru = verify_single_core_and_five_year_reuse_surface(Path(args.project_dir).resolve(), tex_text=tex_opt)
            _print_out(gate_ru.to_dict(), as_json=True)
            return 0 if gate_ru.status == "PASS" else 2
        if args.subm_cmd == "clean-arxiv":
            cleaned = scrub_latex_comments_for_arxiv(Path(args.tex_file).read_text(encoding="utf-8"))
            Path(args.out).write_text(cleaned, encoding="utf-8", newline="\n")
            _print_out({"cleaned_tex": args.out, "checklist": build_arxiv_1401_et_checklist(args.title or "Manuscript")}, as_json=True)
            return 0
        if args.subm_cmd == "scaffold-wrapper":
            _print_out(scaffold_polyglot_trust_wrapper(Path(args.out_dir).resolve(), args.pkg_name, args.venue), as_json=True)
            return 0
        if args.subm_cmd == "export-release":
            gate = export_clean_room_release(
                Path(args.project_dir).resolve(),
                Path(args.release_toml).resolve(),
                Path(args.export_dir).resolve(),
            )
            _print_out(gate.to_dict(), as_json=True)
            return 0 if gate.status == "PASS" else 2
        if args.subm_cmd == "preflight":
            src = Path(args.tex_file).read_text(encoding="utf-8", errors="ignore")
            gate = audit_submission_compliance(
                src,
                venue=args.venue,
                portal_plain_abstract=args.portal_abstract,
                is_camera_ready=args.camera_ready,
                ai_assisted=args.ai_assisted,
            )
            payload_pf = gate.to_dict()
            payload_pf["legal_page_squeeze_plan"] = plan_legal_page_squeeze(src, venue=args.venue)
            _print_out(payload_pf, as_json=True)
            return 0 if gate.status == "PASS" else 2

    if args.cmd == "harmonize":
        bef = Path(args.before_tex).resolve() if args.before_tex else None
        h_dir = Path(args.project_dir).resolve()
        h_venue = infer_venue_for_dir(h_dir, fallback="icml") if args.venue.lower() == "auto" else args.venue
        rep_h = run_harmonized_cross_repo_check(
            project_dir=h_dir,
            venue=h_venue,
            before_tex_path=bef,
            old_git_rev=args.old_rev,
            draft=args.draft,
            peers_dir=args.peers_dir,
            design=args.design,
            ai_assisted=args.ai_assisted,
            global_litdb_path=home / ".foundry" / "state" / "litdb.sqlite",
        )
        _print_out(rep_h, as_json=True)
        return 0 if rep_h["passed"] else 2

    if args.cmd == "ratchet":
        p_dir = Path(args.project_dir).resolve()
        paper_d = p_dir / "paper" if (p_dir / "paper").is_dir() else p_dir
        db_p = p_dir / ".foundry" / "ratchet.sqlite"
        if db_p.is_relative_to(paper_d):
            db_p = home / ".foundry" / "ratchet" / f"{p_dir.name}_ratchet.sqlite"
        mon = FoundryRatchetMonitor(db_p, paper_d)
        peer_fp_opt = discover_or_build_project_peer_fingerprint(p_dir, args.venue)
        if args.mode == "adopt":
            gate = mon.adopt(venue=args.venue, peer_fingerprint=peer_fp_opt)
        elif args.mode == "rebaseline":
            receipt_obj = json.loads(Path(args.gate_receipt).read_text(encoding="utf-8")) if args.gate_receipt else {}
            gate = mon.rebaseline_epoch(
                archive_id=args.archive_id,
                gate_receipt=receipt_obj,
                venue=args.venue,
                signed_by="PI",
                peer_fingerprint=peer_fp_opt,
            )
        else:
            tickets = json.loads(Path(args.reopen_json).read_text(encoding="utf-8")) if args.reopen_json else None
            gate = mon.step(args.mode, layer=args.layer, venue=args.venue, peer_fingerprint=peer_fp_opt, reopen_tickets=tickets)
        _print_out(gate.to_dict(), as_json=True)
        return 0 if gate.status == "PASS" else 2

    if args.cmd == "archive":
        p_dir = Path(args.project_dir).resolve()
        mgr = FoundryArchiveManager(p_dir)
        if args.arch_cmd == "create":
            _print_out(mgr.create_snapshot(tag=args.tag, lifecycle_mode=args.mode, pin_paths=args.pin, note=args.note), as_json=True)
            return 0
        if args.arch_cmd == "list":
            _print_out({"snapshots": mgr.list_snapshots()}, as_json=True)
            return 0
        if args.arch_cmd == "verify":
            ver = mgr.verify_snapshot(args.snapshot, deep_stage=args.deep)
            _print_out(ver, as_json=True)
            return 0 if ver["verified"] else 2
        if args.arch_cmd == "diff":
            _print_out(mgr.diff_snapshots(args.from_snap, args.to_snap), as_json=True)
            return 0
        if args.arch_cmd == "restore":
            paper_d = p_dir / "paper" if (p_dir / "paper").is_dir() else p_dir
            db_p = p_dir / ".foundry" / "ratchet.sqlite"
            mon_opt = FoundryRatchetMonitor(db_p, paper_d) if db_p.is_file() and not db_p.is_relative_to(paper_d) else None
            _print_out(mgr.restore_snapshot(args.snapshot, ratchet_monitor=mon_opt), as_json=True)
            return 0

    if args.cmd == "lifecycle":
        if args.lc_cmd == "policy":
            _print_out(get_lifecycle_policy(args.mode), as_json=True)
            return 0
        if args.lc_cmd == "classify-letter":
            txt = Path(args.letter_file).read_text(encoding="utf-8", errors="ignore")
            _print_out(classify_and_parse_review_decision(txt, venue=args.venue), as_json=True)
            return 0
        if args.lc_cmd == "reverse-outline":
            txt = Path(args.tex_file).read_text(encoding="utf-8", errors="ignore")
            rep = build_reverse_outline(txt, doc_id=Path(args.tex_file).name)
            if args.out:
                Path(args.out).write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
            _print_out(rep, as_json=True)
            return 0
        if args.lc_cmd == "crosswalk":
            b_txt = Path(args.before_tex).read_text(encoding="utf-8", errors="ignore")
            a_txt = Path(args.after_tex).read_text(encoding="utf-8", errors="ignore")
            rep = build_structural_crosswalk(b_txt, a_txt)
            if args.out:
                Path(args.out).write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
            _print_out(rep, as_json=True)
            return 0 if rep["valid"] else 2
        if args.lc_cmd == "packaging":
            spec = json.loads(Path(args.portfolio_json).read_text(encoding="utf-8"))
            _print_out(evaluate_packaging_portfolio(spec.get("v0", {}), spec.get("alternatives", [])), as_json=True)
            return 0
        if args.lc_cmd == "redo-plan":
            cands = json.loads(Path(args.candidates_json).read_text(encoding="utf-8"))
            _print_out(rank_experiment_redo_plan(cands if isinstance(cands, list) else cands.get("candidates", [])), as_json=True)
            return 0
        if args.lc_cmd == "compare-gate":
            gi = json.loads(Path(args.gate_input_json).read_text(encoding="utf-8"))
            rep = evaluate_overhaul_comparison_gate(**gi)
            if args.out:
                Path(args.out).write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
            _print_out(rep, as_json=True)
            return 0 if rep["approved_for_phase2_ratchet_rebaseline"] else 2

    if args.cmd == "brief":
        spec_d = json.loads(Path(args.spec_json).read_text(encoding="utf-8"))
        res = build_briefing_pack(
            output_dir=Path(args.out_dir).resolve(),
            project_title=spec_d["title"],
            target_venue=spec_d.get("venue", "ICML"),
            plain_summary_zh=spec_d["plain_summary_zh"],
            core_mechanism_zh=spec_d["core_mechanism_zh"],
            assumptions=spec_d.get("assumptions", []),
            graveyard_lessons=spec_d.get("graveyard_lessons", []),
            referee_qa=spec_d.get("referee_qa", []),
            weakest_point_zh=spec_d.get("weakest_point_zh", ""),
            portfolio_trials_m=int(spec_d.get("portfolio_trials_m", 1)),
            verification_badges=spec_d.get("verification_badges"),
            editorial_disagreements=spec_d.get("editorial_disagreements"),
            pi_decisions_needed=spec_d.get("pi_decisions_needed"),
            playback=spec_d.get("playback"),
        )
        _print_out(res, as_json=True)
        return 0

    if args.cmd == "ui":
        app_p = Path(args.out).resolve() if args.out else (scratch / "foundry" / "mission_control_app.py")
        written = write_marimo_mission_control_app(app_p, home, scratch)
        if args.launch and shutil.which("marimo"):
            subprocess.run(["marimo", "run", written, "--headless"], check=False)
        _print_out({"marimo_app": written, "launch_hint": f"marimo run {written}"}, as_json=True)
        return 0

    if args.cmd == "steer":
        try:
            _print_out(apply_steer(_open_default_ledger(home, scratch), args), as_json=True)
        except ValueError as exc:
            parser.error(str(exc))
        return 0

    if args.cmd == "directive":
        ledger = _open_default_ledger(home, scratch)
        did = ledger.queue_directive(args.project_id, args.message)
        _print_out({"directive_id": did, "project_id": args.project_id, "status": "RECEIVED"}, as_json=True)
        return 0

    if args.cmd == "status":
        ledger = _open_default_ledger(home, scratch)
        _print_out({"chain_integrity_ok": ledger.verify_chain_integrity(), "projects": ledger.list_projects()}, as_json=True)
        return 0

    if args.cmd == "dashboard":
        ledger = _open_default_ledger(home, scratch)
        doc = run_cluster_doctor(home, scratch, profile)
        out_p = Path(args.out).resolve() if args.out else (scratch / "foundry" / "mission_control.html")
        _print_out({"dashboard_html": render_mission_control_html(ledger, out_p, doctor=doc)}, as_json=True)
        return 0

    if args.cmd == "init":
        res = init_cluster_workspace(
            home,
            scratch,
            profile,
            apply_symlinks=args.apply_symlinks,
            overwrite_config=args.overwrite_config,
        )
        _print_out(res, as_json=True)
        return 0

    if args.cmd == "doctor":
        sq_txt = Path(args.showquota_file).read_text(encoding="utf-8") if args.showquota_file else None
        rep = run_cluster_doctor(home, scratch, profile, showquota_text=sq_txt)
        out = rep.to_dict()
        out["warnings"].extend(_ledger_identifier_warnings(home / ".foundry" / "state" / "ledger.sqlite"))
        out["discovered_agent_clis"] = probe_agent_clis()
        out["discovered_sibling_skills"] = discover_sibling_scripts()
        _print_out(out, as_json=True)
        return 0

    if args.cmd == "storage":
        f_scratch = scratch / "foundry"
        if args.storage_cmd == "adopt-legacy":
            roots = [Path(r).resolve() for r in args.roots]
            _print_out(adopt_legacy_workspace(roots, catalog_dir=f_scratch / "catalog"), as_json=True)
            return 0
        if args.storage_cmd == "advise":
            roots = [Path(r).resolve() for r in args.roots]
            plan = build_cleanup_plan(
                roots=roots,
                archive_dir=f_scratch / "archives",
                cold_days=args.cold_days,
                min_pack_inodes=args.min_pack_inodes,
            )
            plan_dir = f_scratch / "plans"
            plan_dir.mkdir(parents=True, exist_ok=True)
            plan_path = plan_dir / f"{plan.plan_id}.json"
            plan_path.write_text(json.dumps(plan.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
            if args.json:
                out_d = plan.to_dict()
                out_d["plan_file"] = str(plan_path)
                _print_out(out_d, as_json=True)
            else:
                print(format_cleanup_plan_zh(plan, plan_file_hint=str(plan_path)))
                print(f"\n[计划文件已保存]: {plan_path}")
            return 0
        if args.storage_cmd == "apply":
            cand = Path(args.plan_ref)
            if not cand.is_file():
                cand = f_scratch / "plans" / f"{args.plan_ref}.json"
            plan = CleanupPlan.from_dict(json.loads(cand.read_text(encoding="utf-8")))
            tiers = tuple(int(x.strip()) for x in args.tiers.split(",") if x.strip())
            res = apply_cleanup_plan(
                plan,
                quarantine_root=f_scratch / "quarantine",
                tiers=tiers,
                approve=args.approve,
                urgent=args.urgent,
            )
            _print_out(res, as_json=True)
            return 0
        if args.storage_cmd == "undo":
            _print_out(undo_cleanup_plan(args.plan_id, quarantine_root=f_scratch / "quarantine"), as_json=True)
            return 0
        if args.storage_cmd == "unpack":
            _print_out({"unpacked_to": unpack_single_archive(Path(args.archive).resolve(), Path(args.dest).resolve())}, as_json=True)
            return 0

    if args.cmd == "slurm-plan":
        w_dir = PurePosixPath(args.work_dir) if args.work_dir.startswith("/") else Path(args.work_dir).resolve()
        ev_dir: Path | PurePosixPath = (
            PurePosixPath(f"{w_dir.as_posix()}/.foundry/events")
            if isinstance(w_dir, PurePosixPath)
            else (scratch / "foundry" / "events")
        )
        spec = SlurmJobSpec(
            job_name=args.job_name,
            command=args.command,
            work_dir=w_dir,
            log_dir=PurePosixPath(f"{w_dir.as_posix()}/logs") if isinstance(w_dir, PurePosixPath) else (w_dir / "logs"),
            event_dir=ev_dir,
            hours=args.hours,
            gpus=args.gpus,
            array_total=args.array_total,
            max_concurrent=args.max_concurrent,
            mode=args.mode,
            deadline_date=args.deadline_date,
            container_sqfs=args.container_sqfs,
        )
        budget = check_gpu_budget(spec, profile)
        chunks = plan_array_chunks(args.array_total, profile, max_concurrent=args.max_concurrent) if args.array_total > 1 else [""]
        scripts = [render_sbatch_script(spec, profile, array_expr=ch) for ch in chunks]

        written_files: list[str] = []
        if args.out_script:
            base_out = Path(args.out_script)
            if len(scripts) == 1:
                base_out.write_text(scripts[0], encoding="utf-8", newline="\n")
                written_files.append(str(base_out))
            else:
                for idx, sc in enumerate(scripts, start=1):
                    cp = base_out.with_name(f"{base_out.stem}_chunk{idx}{base_out.suffix or '.sbatch'}")
                    cp.write_text(sc, encoding="utf-8", newline="\n")
                    written_files.append(str(cp))

        if args.json:
            _print_out({"budget": budget, "array_chunks": chunks, "written_files": written_files, "scripts": scripts}, as_json=True)
        else:
            print("\n# --- NEXT ARRAY CHUNK ---\n".join(scripts))
        return 0

    if args.cmd == "remote":
        if args.remote_cmd == "discover-ssh":
            cfg_p = Path(args.ssh_config).expanduser().resolve() if args.ssh_config else None
            _print_out({"ssh_hosts": discover_local_ssh_hosts(cfg_p)}, as_json=True)
            return 0
        if args.remote_cmd == "init-server-profile":
            res_sv = init_server_remote_profile(
                Path(args.out).expanduser(),
                remote_manager_bin=args.manager_bin,
                default_target=args.default_target,
                default_shortcut=args.shortcut,
                control_persist=args.control_persist,
                git_author_name=args.git_name,
                git_author_email=args.git_email,
            )
            _print_out(res_sv, as_json=True)
            return 0
        if args.remote_cmd == "connect":
            b_dir = Path(args.bin_dir).expanduser().resolve() if args.bin_dir else None
            res_cn = connect_and_install_local_cockpit(
                ssh_host_alias=args.host,
                shortcut_name=args.shortcut,
                bin_dir=b_dir,
                home_dir=home,
                sync_git_identity=bool(args.sync_git_identity),
            )
            _print_out(res_cn, as_json=True)
            return 0
        if args.remote_cmd == "status":
            cfg_fp = default_local_config_path(home)
            payload_rm = json.loads(cfg_fp.read_text(encoding="utf-8")) if cfg_fp.is_file() else {"configured": False}
            _print_out(payload_rm, as_json=True)
            return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
