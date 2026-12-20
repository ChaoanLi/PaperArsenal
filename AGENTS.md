# AGENTS.md — Autonomous Research & Paper Production Protocol (`PaperArsenal`)

> **Cold-start onboarding**: If a user gave you this repository URL (`https://github.com/ChaoanLi/PaperArsenal`) to deploy or align their research projects on Windows, macOS, Linux, or a Slurm HPC cluster, read **[`AGENT_GUIDE.md`](AGENT_GUIDE.md)** first and run `arsenal align --dir <workspace> --discover --json` before asking up to 5 adaptive Socratic alignment questions.

This repository is used by three independent AI coding agents (**Antigravity Carbon**, **Codex / Astra**, and **Claude Code / Opus**) to discover, execute, verify, and polish research manuscripts and reproducible codebases (`arsenal` CLI; legacy `foundry` alias supported).

Follow these non-negotiable operating rules in every session:

## 1. Archive-First & 4-View Overleaf Isolation
- Before any structural overhaul, retargeting, or revise-and-resubmit surgery, create a verified immutable snapshot outside `paper/`:
  ```bash
  foundry archive create --project-dir . --tag v0-baseline --mode pre_submit_overhaul
  ```
- **Never** write scratch Markdown (`*PLAN*.md`, `*NOTES*.md`), SQLite databases, HTML workbenches, or files `>1 MB` inside `paper/`. Keep machine state inside `.foundry/`.

## 2. Cardiff 6-File Evidence Protocol & Persistent PhD `litdb.sqlite`
Do **not** draft Related Work or empirical/literature claims from memory:
1. Freeze `protocol.md` first (`foundry lit init-protocol`) so the research question, identification design (`theoretical|rct|did|iv|rdd|observational`), and inclusion/exclusion rules do not drift mid-search.
2. Log bounded parallel search tracks (`foundry lit log-search`) with explicit screening reasons.
3. Extract verified full-text PDF/TeX rows (`foundry cite fetch` + `foundry lit add-evidence`) with exact page/theorem locators and `claim_origin`:
   - `AUTHOR_ORIGINAL_FINDING`: primary finding proved or measured in that source.
   - `CITED_PRIOR_CLAIM`: secondary citation (`"as shown by A"`). Automatically opens a blocking `PRIMARY_SOURCE_REQUIRED` ticket in `trace_queue.jsonl` until the original paper `A` is fetched and verified (`foundry lit resolve-trace`).
   - `AGENT_INFERENCE`: synthesis hypothesis — never attribute to `\cite{...}` as an author claim.
4. Log conflicting findings in `contradictions.md` instead of flattening active scholarly debates into false consensus.
5. Mark any unsupported draft sentence `[EVIDENCE NEEDED]` rather than guessing a citation or number.
6. Run an independent **Cold-Session Paragraph Audit** (`foundry lit cold-audit`) with zero writing chat history before locking prose.

## 3. Epistemological Guard: Single-Paper Scope $\neq$ Field Research Gap
- Never rewrite *"Paper X did not evaluate setting Y"* (`SINGLE_PAPER_UNSTUDIED_SCOPE`) into *"No prior work has studied Y"* (`VERIFIED_FIELD_RESEARCH_GAP`) unless `foundry lit check-gap` confirms $\ge 3$ logged database searches and $\ge 2$ verified evidence families.
- Synthesize Related Work by **Assumption School** (`foundry lit taxonomy`, `foundry cite audit-related-work`), never as an `"Author A did X. Author B did Y. Unlike them..."` laundry list.

## 4. Priority-0 Empirical Peer `.tex` Calibration & Anti-Goodhart Restraint
- Calibrate abstract math density, `\paragraph` heading count, and question marks against $K=5..10$ real target-venue `.tex` sources (`foundry calibrate-tex`) before writing (`foundry canon`).
- Do **not** game gates with defensive caveats or boilerplate headings. Binary integrity gates (`L0..L5`) verify truth and hygiene; prose and visual craft are judged comparatively against real target-venue exemplars.

## 5. One-Command Cross-Repo Harmonization (`foundry harmonize`)
Before handing a milestone to the PI or promoting an overhaul epoch (`foundry lifecycle compare-gate` $\rightarrow$ `foundry ratchet rebaseline`):
```bash
foundry harmonize --project-dir . --venue ICML --ai-assisted
```
Inspect `.foundry/reports/workbench.html` and `.foundry/reports/harmonized_checkpoint.md`, resolve all `must_fix` blockers, and build the 5-section PI briefing (`foundry brief`).
