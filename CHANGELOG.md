# Changelog

All notable changes to `research-foundry` are documented in this file.

## [2.0.0] - 2026-12-19

### Added & Consolidated
- **`karpathy/autoresearch` Git State Machine (`results.tsv`) & `ARIS` Cross-Round `REVIEW_STATE.json` (`foundry.autopilot.worktree`, `foundry.autopilot.engine`, `foundry.agents.runners`, `P-30..P-33`)**:
  - Upgraded the closed-loop research team with an isolated local Git repository inside `<project>/.foundry/autoresearch_repo/` (`git commit` on `keep`, `git reset --hard` on `discard`/`crash`), a tab-separated `<project>/.foundry/results.tsv` trajectory ledger, and persistent cross-round `<project>/.foundry/REVIEW_STATE.json` tracking numbered reviewer weaknesses (`W1..Wk`) and `0..10` readiness scores.
  - Added `invoke_workspace_executor_agent` granting the Executor scoped file/edit/shell tool access inside the isolated trial worktree (`codex -s workspace-write`, `claude --permission-mode acceptEdits --allowedTools "Read,Edit,Write,Bash,Glob,Grep"`) while keeping Reviewers and Blind Judges strictly read-only (`invoke_headless_vendor_agent`).
- **Single-Source 6-Skill Architecture & Consolidated Package Hierarchy (`setup.py`, `foundry.lifecycle.engine`, `foundry.briefing.dashboard`, `foundry.autopilot`)**:
  - Removed the 150-file duplicate `foundry/_bundled_skills/` copy from Git (`skills/` is now the single source of truth, packaged automatically into wheel `foundry/_bundled_skills/` at build time by `setup.py`).
  - Consolidated `foundry.modes.workflows` into `foundry.lifecycle.engine`, merged `mission_control.py` + `marimo_app.py` + portal rendering into `foundry.briefing.dashboard`, merged `runner.py` + `executors.py` + `closed_loop.py` into `foundry.autopilot.{worktree,engine}`, and generalized `locate_active_manuscript_tex` across arbitrary manuscript layouts with 100% domain-neutral public textbook test fixtures.

## [1.1.0] - 2026-12-19

### Added
- **Closed-Loop Evolving Incumbent Working Tree & Atomic CAS Promotion (`foundry.autopilot`, `FoundryLedger` v4, `P-30`)**:
  - Replaced single-pass static `v0` re-auditing with an immutable `epoch_000_v0` seed + evolving `incumbent_epoch_id` pointer (`candidate_epochs` + `seen_content_hashes` tabu set blocking `A -> B -> A` cyclic reverts). Every trial edits an isolated `.foundry/candidates/<epoch>/worktree/` clone while original user repositories remain 100% read-only; promotions update `current_incumbent.json` and `reports/v0_to_incumbent.diff` atomically via SQLite compare-and-swap, while regressions or `HOLD` verdicts roll back in $O(1)$.
- **Lexicographically Tiered Research Backlog & Self-Healing `HOLD` Conversion (`research_backlog`, `audit_prose_claim_and_numeric_integrity`, `P-30`)**:
  - Automatically converts reviewer `HOLD` objections, decimal-rounding mismatches against ground-truth JSON/CSV (`DECIMAL_ROUNDING_MISMATCH`), statistical denominator/percentage mismatches (`DENOMINATOR_OR_RATIO_MISMATCH`), and over-absolute opening claims exceeding theorem assumptions (`UNSCOPED_UNIVERSAL_OVERCLAIM` / `CLAIM_STRENGTH_ESCALATION`) into Tier-1 self-healing retry tickets (`OPEN_RETRY` up to `max_attempts=3`, then `ESCALATED_TO_PI` -> `BLOCKED_NEEDS_PI`).
- **Four Autonomous Action Executors + Pre-Registered Anti-p-Hacking Experiments (`P-31..P-32`)**:
  - Implemented multi-file atomic patch sets (`apply_atomic_patch_set` with LaTeX brace/environment balance + `verify_theorem_math_preservation`), Kaiming-He table / vector PDF redraw execution, and autonomous experiment synthesis (`preregistered_experiments` freezing hypothesis/estimand/denominator/seeds before dispatch, preventive AST sandbox `verify_script_ast_sandbox` + credential-stripped/`bwrap` subprocess containment, 2-judge methodology review, Slurm `sbatch` or local execution, and `--shuffle-verify` order-shuffled independent recomputation).
- **Order-Swapped 2-Judge Blind Promotion & Continuous Fair Multi-Project Scheduler (`foundry autopilot --continuous`, `/loop`, `/backlog`, `/diff`, `/daemon start`)**:
  - Enforces lexicographic factual dominance across swapped `(Version A, Version B)` presentation orders, rotates author/judge roles across `opus`, `astra`, and `carbon`, reserves `max_agent_calls` and `max_gpu_hours` transactionally before dispatch, and advances unblocked projects continuously (`default 100 cycles` in `/daemon start`) until `CONVERGED_READY_FOR_PI`.

## [1.0.0] - 2026-12-19

### Added
- **All-In-One 6-Skill Physical Bundle (`skills/*`, `foundry/_bundled_skills/*`, `tools/sync_bundled_skills.py`, `P-26`)**:
  - Physically embedded all 6 skills (`research-foundry`, `academic-writing`, `paper-workbench`, `paper-rigor`, `code-release`, `peer-anchor`) inside both `skills/` (for `npx skills add ChaoanLi/research-foundry -g`) and `foundry/_bundled_skills/` (shipped inside standard Python wheels with LF-normalized SHA-256 CI parity check), eliminating missing-sibling `BLOCKED` failures on clean machines and compute nodes.
  - Upgraded `foundry init --apply-symlinks` and `foundry doctor` to safely link/sync all 6 bundled skills into `~/.agents/skills`, `~/.claude/skills`, and `~/.codex/skills` without overwriting unmanaged user directories, while automatically detecting and repairing dangling symlinks.
- **Interactive Conversational PI Terminal Console & Active Non-Destructive Multi-Project Autopilot (`foundry` / `foundry chat`, `foundry register`, `foundry autopilot`, `foundry portal`, `P-29`)**:
  - Running bare `foundry` in a terminal (or `foundry chat`) opens a bilingual UTF-8 REPL where the PI chats in plain Chinese/English or uses deterministic slash commands (`/status`, `/register`, `/focus`, `/step`, `/peers`, `/structure`, `/math-diet`, `/roundtable`, `/directive`, `/daemon start|stop|status`, `/portal`, `/lead`).
  - Backed every turn and background cycle with a verifier-driven **10-Point Per-Project Master Checklist (`C0`–`C9`)** in SQLite so context compaction never loses track of peer `.tex` calibration, narrative writing, structure, math simplification, or experiments.
  - Enforced original-manuscript immutability (`compute_original_tree_digest` SHA-256 verification before and after every cycle, isolating 100% of candidate drafts, navigators, and 3-vendor roundtable critiques inside `.foundry/candidates/<epoch>/`), dispatcher-level `scope="layout_only"` locks, auto-discovery/download of matched arXiv peer `.tex` sources into `.foundry/peers/tex_src/`, and honest separation of background daemon liveness (`RUNNING` vs `STANDBY`) from per-project scientific states (`ACTIVE_WORK`, `WAITING_SLURM`, `WAITING_PI_DECISION`, `SCOPE_LOCKED`, `CANDIDATE_READY`).
- **Macro-Structure, `<=5`-Entry Supplement Proof Navigator, PDF Orphan-Float Detector & Math-Diet Engine (`foundry.craft.structure_and_math`, `foundry craft`, `P-27..P-28`)**:
  - Added `audit_macro_structure_and_supplement` comparing main-body `\section` counts against matched peer `.tex` cohorts, proposing technical section merges while keeping Simulation vs Real-Data Application separate, catching missing closing/Limitations sections and opaque `Part 1/2/3` supplement headings, detecting stranded float-only trailing PDF pages, and generating a label-verified candidate `\section*{Supplement Roadmap and Proof Locator}`.
  - Added `audit_math_cognitive_load` (macro-expanded 300-word new-symbol burst rate, multi-index script depth, and unbridged main-body display chains) paired with `verify_theorem_math_preservation` so readability edits never alter or weaken formal theorem statements.
- **Merged HPC Field-Test Hardening (`33c229f`, `5b726b9`, `18a0651`) & Bundled `academic-writing` `v1.5.0`**:
  - Preserved `--draft` disclosure deferral (`DRAFT_PASS` vs `PASS` vs `BLOCKED`), structured `_sibling_verdict` checks, dense-page PDF collision coverage reporting (`collision_check_skipped_pages`), `agy` `stream-json` high-effort invocation, Related-Work attribution stripping in empirical design audits, and root-relative security-preserving legacy directory skipping in `release_audit.py`.

## [0.5.0] - 2026-12-19

### Added
- **Archive-First Immutable Project Snapshots & Undo-Safe Restore (`foundry.archive.manager`, `foundry archive create|list|verify|diff|restore`, `R-032`)**:
  - Content-addressed SHA-256 blob store strictly outside Overleaf `paper/`, capturing `.tex/.bib/.sty/.cls/figures/configs/scripts/provenance/ratchet.sqlite` + Git `HEAD` & binary patches, explicitly logging oversized external artifacts without silent drops, computing semantic diffs (Title/Abstract/Sections/Labels/Citations), and taking automatic `pre-restore` undo checkpoints.
- **Five-Mode Paper Lifecycle Engine, Reverse-Outline, Crosswalk & Blind `v0` Overhaul Gate (`foundry.lifecycle.engine`, `foundry lifecycle`, `docs/LIFECYCLE_OVERHAUL_PLAYBOOK.md`, `R-033..R-036`)**:
  - Encoded explicit governance rules for `explore`, `pre_submit_overhaul` (finished unsubmitted drafts forced through zero-sunk-cost upstream critical path), `post_review_rebuttal` (`3A`), `post_review_invited_rr` (`3B` with supportive Reviewer **Champion Ledger** & contractual `Reject & Resubmit` continuity), `post_review_relaunch` (`3C` full post-rejection repackaging), and `needs_classification`.
  - Added paragraph/section Reverse-Outline diagnostician (`BURIED_PUNCHLINE`, `BLOATED_PRELIMINARIES`, `ORPHAN_SECTION`, `DUPLICATE_EXPOSITION`, `BROKEN_ABSTRACT_DELIVERY`, `APPENDIX_BURIAL`) and deterministic `Old -> New` label/similarity Crosswalk supporting section/file moves in `verify_response_promise_ledger`.
  - Added Multi-Option Packaging Portfolio validator (Anti-Slop Specificity Floor), `P0..P3` Experiment-Redo ROI planner forbidding timid prose-hedging on `P0/P1` gaps, order-swapped `v0` vs. `Candidate` promotion gate, subtraction-safe distinct-set `L1` ratchet epochs (`foundry ratchet rebaseline`), and oscillation-free archive restore transitions.

## [0.4.0] - 2026-12-19

### Added
- **Persistent SQLite `L0`–`L5` Monotonic Ratchet, Submission Preflight & Durable Constraint Book (`foundry.ratchet.monitor`, `foundry.submission.compliance`, `docs/LAYERED_WRITING_CONSTRAINTS.md`, `R-026..R-031`)**:
  - Added single-writer hash-chained SQLite ratchet monitor (`foundry ratchet adopt|check|advance|release`) stored in `.foundry/ratchet.sqlite` (outside Overleaf `paper/`), locking per-theorem scoped quantifiers, optional-argument citations, numbers, main-vs-appendix restatement parity, hostile citation counts, layout integrity, and two-sided peer scaffolding envelopes across passes with `A -> B -> A` oscillation blocks and PI-signed `reopen` invalidation.
  - Added `foundry submission preflight` checking negative `\vspace`/`\linespread`/`geometry` hacks, unresolved `??`, URL shorteners, non-anonymous double-blind URLs, mandatory venue sections (`ICML Impact Statement`, `NeurIPS Paper Checklist`), portal plain-text abstract leaks, and the 5-step legal page-squeeze planner.
  - Closed 7 audit false-pass counterexamples: explicit venue policies for `Biometrika`/`JRSS-B`/`SIAM-JUQ`/`Bernoulli`/`JMLR`/`AISTATS`/`Technometrics` + soft double-anonymous `Operations Research` (zero silent `ICML` fallback); per-work surname deduplication in double-blind self-citation checks; Introduction-isolated `\Cref`/`\ref` contribution anchors; diff-hunk verification in `verify_response_promise_ledger`; theorem/page locator contradiction checks in `verify_claim_against_source`; optional-argument `\citep[see]{key}` preservation in `run_subtraction_audit`; SHA-256 peer deduplication in `tex_fingerprint`; and non-empty macro/BibTeX verification in Stage 4 & Stage 5 gates.

## [0.3.0] - 2026-12-19

### Added
- **Empirical Peer `.tex` Source Fingerprinting, Priority-0 Section Override & Anti-Displacement Gate (`foundry.canon.tex_fingerprint`, `foundry calibrate-tex`, `R-025`)**:
  - Added 23-feature section-scoped LaTeX `.tex` structural extractor over local `.tex` files, unpacked arXiv directories (`00README` aware), and `.tar.gz`/`.gz` e-print archives (`--peers-dir` / `--arxiv-ids`), byte-compatible with `ChaoanLi/academic-writing` `v1.1.0` and `ChaoanLi/peer-anchor` `v0.2.0`.
  - Added small-$K$ zero-inflated order-statistic + Gamma-Poisson outlier detector with Leave-One-Out (LOO) peer self-calibration, automatically injecting **Priority-0 Matched-Peer `.tex` Section Norms** above generic static guides in `build_writer_canon_brief` (preventing Abstract `$...$` formula pollution, Introduction `Why...` subheading fragmentation, `(Q1)/(Q2)` rhetorical question barrages, and mid-sentence `\textbf{...}` bolding).
  - Upgraded `run_subtraction_audit` (`foundry.agents.editorial`) with **Anti-Displacement Scaffolding Mass** tracking so converting deleted `\paragraph` headings into `\noindent\textbf` pseudo-headings is caught automatically.

## [0.2.0] - 2026-12-19

### Added
- **Anti-Amnesia Work-Beads & 24-Clause Contract Engine (`foundry.beads`, `foundry/contracts/v02_requirements.jsonl`)**: Immutable requirement contract, cold-start Bead briefs, independent verifier with artifact SHA-256 stale-evidence detection, and 100% `R-001..R-024` release coverage audit.
- **Anti-Goodhart Governance, Canon Packs & 1-Round Editorial Protocol (`foundry.gates`, `foundry.canon`, `foundry.agents.editorial`)**: Universal `PASS/FAIL/BLOCKED/UNAVAILABLE/NOT_APPLICABLE/WAIVED` gate contract; built-in Tao/Aaronson/Princeton Z-Lab/Kaiming He/Wilke/Rougier/Bang Wong canon packs; capped 1-round critique (`<=3` issues/critic, anti-caveat rule, Carbon editorial authority, honest mixed-result preservation, and fresh-context Subtraction Pass).
- **7-Stage Unattended Autopilot & Self-Resubmitting Slurm Controller (`foundry.autopilot`, `foundry.agents.runners`)**: NFS-safe `O_EXCL` controller leases, stage-boundary PI directive receipts, materialized prose-blind Phase-1 audit sandbox, outbound egress probe, and bounded self-resubmitting CPU Slurm controller job (`foundry controller-job`).
- **Full-Text Literature Vault, Upgrade Invalidation & Zotero Sync (`foundry.scholar.vault`, `citations.py`)**: arXiv `.tar.gz`/`.gz` e-print & OpenAlex OA PDF acquisition waterfall, NFKC ligature + cross-line de-hyphenation normalization, `rf-inbox` `FULLTEXT_REQUIRED` blocker, `rebiber`-style arXiv-to-published quote/locator invalidation, `\citep/\citet` grammar detector, and optional `pyzotero` write-back.
- **Zero-`eval()` Safe AST Non-Vacuous Bound Gate & Lean 4 `#print axioms` Verifier (`foundry.formal.lean_bridge`)**: Domain-baseline bound evaluation, `#print axioms` `sorryAx` & unauthorized axiom rejection, `leanblueprint` manifest export, and math hygiene diagnostics.
- **Programmatic Kaiming-He Table Compiler & Pixel/CVD Visual Linter (`foundry.visuals.tables`, `fig_lint.py`)**: Seeded paired-bootstrap CI co-bolding, `black!65` Oracle panel, `gray!12` default ablation row, chart-type recommender, CTM glyph size & bounding-box overlap detection, waiverable ink density, CIE $\Delta L^*$ grayscale contrast, and Machado (2009) protanopia/deuteranopia checks.
- **Submission Levers, `arxiv-latex-cleaner`, Polyglot Wrappers & Clean-Room Release (`foundry.submission`)**: Versioned 2026 venue policies, Rebuttal Bank (`CVPR` appendix inoculation vs `ICML/JASA` warm bank), double-blind self-citation cluster warning, Cover Letter drafter, `verbatim`-safe comment scrubber, `/scratch` & XMP leak scanner, `14:01 ET` checklist, `R`/`Gradio`/`Julia` wrappers, `release.toml` exporter, and Nerfies `gh-pages` generator.
- **5-Section Interactive PI Briefing, Reactive `marimo` Console & File-Store `MLflow` (`foundry.briefing`, `integrations.py`)**: Vulnerability card, `M`-trial graveyard & editorial disagreement log in `briefing.html`, button-gated `marimo` app (`foundry ui`), file-store `MLflow` logger, and Lustre `lfs find --lazy` / `rmlint` JSON fast paths in `foundry.hpc.storage`.

## [0.1.1] - 2026-12-19

### Improved
- Prefer Lustre `lfs quota` over `showquota` for domain usernames, raise scratch inode ceiling to `5,000,000`, scan nested Git sub-repositories, and detect stale CLI binaries.

## [0.1.0] - 2026-12-19

### Added
- Initial HPC compliance, 4-tier storage janitor, Slurm job-array script builder, hash-chained SQLite ledger, and foundational CLI.
