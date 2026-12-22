# PaperArsenal

**Autonomous research and deterministic verification for quantitative papers.**

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-dark.svg">
  <img alt="PaperArsenal" src="docs/assets/hero-light.svg" width="100%">
</picture>

[Chinese](README.zh-CN.md) · [Browser checker (zero network)](https://chaoanli.com/PaperArsenal/#checker) · [10-second demo](#try-the-10-second-demo) · [Detection benchmark (`RESULTS.md`)](RESULTS.md) · [CLI reference](docs/CLI_REFERENCE.md)

PaperArsenal (`arsenal`) is a local-first Python toolkit (zero third-party `pip` dependencies; Python 3.10+) for researchers in **statistics, machine learning, mathematics, econometrics, operations research, and uncertainty quantification**.

Use it in two ways:
1. **Verify and revise an existing LaTeX draft** — audit every table cell and prose number against CSV/JSON outputs, check citations against primary PDFs (with non-blocking `pdf_inbox/` drag-and-drop for paywalled papers), calibrate section style against accepted target-venue `.tex` sources, and review changes in an offline side-by-side KaTeX diff workbench.
2. **Run autonomous research on a Git branch** — explore tractable problems from your papers/co-authors (`arsenal synthesize`), run preregistered local or Slurm experiments with order-shuffled recomputation, verify novel mathematical claims in **Lean 4** (`#print axioms`), and commit blind-reviewed improvements onto a native `arsenal/<project>` Git branch while keeping `main` untouched.

## Try the 10-second demo

Install into a virtual environment and run the bundled robust-statistics Monte Carlo audit (requires no API keys, makes zero network calls, and never edits your working directory):

```sh
python -m pip install git+https://github.com/ChaoanLi/PaperArsenal.git
arsenal check --demo
arsenal check --demo --demo-fixed
```

Verbatim terminal output from `arsenal check --demo` (exits with code `2` after catching a stale rerun cell, two swapped rows, and a broken figure `\ref`):

```text
$ arsenal check --demo
=== PaperArsenal v2.2.0 · Manuscript Audit (`arsenal check`) ===
  Manuscript  : paper/main.tex  |  Venue: JASA
  Readiness   : █████░░░░░░░░░ 33%  |  Revision score: 2.2%  (must_fix=4, total_findings=4)
  Gates       : academic_writing_audit=FAIL | paper_rigor_design=FAIL | code_release_audit=PASS
  Top Blockers:
    - [number_provenance] [CONTRADICTED] tab1_ols_heavy (58.0\%): Bound table cell (row='OLS (scale-contaminated)'...
    - [number_provenance] [CONTRADICTED] tab1_huber_clean (94.8\%): Bound table cell (row='Huber M-estimator'...
    - [number_provenance] [CONTRADICTED] tab1_trimmed_clean (95.2\%): Bound table cell (row='Trimmed mean (10%)'...
    - [broken_reference] [AW903] Line 25: Reference to undefined label 'fig:missing_diagnostics' across project...
```

Running `arsenal check --demo --demo-fixed` verifies the corrected manuscript (`7/7` simulated numbers matched, `0` blockers, exit `0`). Full planted-defect and negative-control benchmarks are in [RESULTS.md](RESULTS.md).

## Workflow 1: Verify and revise an existing paper

Run offline deterministic checks on any LaTeX project folder:

```sh
arsenal check . --venue JASA
arsenal formal scaffold paper/main.tex --out-dir formal
arsenal fig-lint --tex paper/main.tex --pdf paper/main.pdf --venue JASA
```

- **Cell-coordinate data provenance**: Parses multi-file LaTeX `tabular` cells (`\input`, headerless tables, `\multicolumn`, escaped underscores) and compares every reported number against CSV/JSON outputs using exact `Decimal` rounding intervals (`ROUND_HALF_UP` and `ROUND_HALF_EVEN`).
- **Non-blocking paywalled PDFs (`pdf_inbox/`)**: Open-access arXiv `.tex` and DOI PDFs are fetched automatically. Paywalled papers are marked `PROVISIONAL_METADATA` so drafting and experiments never stall—drop downloaded PDFs into `<project>/pdf_inbox/` **without renaming files**, and `arsenal check` / `arsenal cite ingest-inbox` automatically matches them to `.bib` entries by DOI or title.
- **Venue-calibrated prose & figures**: Compares section structure, abstract math conventions (`ML` plain-text abstracts vs. `JASA/AoS` inline math), rhetorical-question restraint, `booktabs` tables, Type-3 fonts, and Okabe-Ito colorblind contrast against matched target-venue exemplars.
- **R&R side-by-side workbench**: Generates a single-file offline `workbench.html`, tracks `Old -> New` theorem/section numbering crosswalks, and checks point-by-point response letters against `latexdiff`.

## Workflow 2: Autonomous research on a native Git branch

Start from a research topic, your own `.bib` / skills, seed papers, or a collaborator portfolio:

```sh
# 1. Discover proximal-mastery problems, venue sweet spots, and scaffold a seed working paper
arsenal synthesize --topic "conformal prediction under covariate shift" \
  --my-skills "empirical process, R, Python" --venue auto --scaffold 2

# 2. Register a Git-backed project and run closed-loop autonomous research with Lean 4 verification
arsenal register . --id conformal-shift --venue JASA
arsenal autopilot --project conformal-shift --continuous --lean-mode require \
  --max-agent-calls 120 --max-gpu-hours 12

# 3. Inspect every promoted revision using standard Git commands (your main branch stays untouched)
git log --oneline main..arsenal/conformal-shift
git diff main..arsenal/conformal-shift
```

- **Lean 4 mathematical correctness gate (`--lean-mode require|auto`)**: Classical textbook inequalities are isolated as PI-approved `@[megatheorem]` prerequisites (following `leanblueprint` and `formal-papers`), while every novel theorem or lemma proposed during auto-research must compile with **zero `sorryAx`** under `#print axioms` and pass LaTeX-to-Lean quantifier alignment before promotion.
- **Preregistered experiments & Slurm budgets**: Freezes estimands, denominators, and seeds prior to execution; runs locally or via FairShare-safe Slurm `sbatch` scripts; verifies headline claims under input-order shuffling (`--shuffle-verify`).
- **Executor $\neq$ blind judges**: Candidate edits run in isolated worktrees. Two independent models evaluate anonymized `A/B` and `B/A` order-swapped ballots (`<UNTRUSTED_VERSION_A/B>`). Provider quota `429` cooldowns pause gracefully without counting as failed research attempts.

## SSH terminal & local web monitoring

On headless SSH cluster login nodes, inspect live checklist progress, `v0 -> v1 -> v2` milestones, review critiques, and Slurm jobs directly in the terminal (`arsenal progress` or 5-tab `arsenal top`):

```text
$ arsenal register . --id robust-ci-sim --venue JASA && arsenal top --once --no-color
 PAPERARSENAL v2.2.0 · Progress, Revision score & Version History
 Background: ○ STANDBY (zero idle burn)  |  Models: carbon, astra, opus  |  Original Files: UNTOUCHED
 [1] Progress & Next  [2] Versions (v0->vk)  [3] Review Critique  [4] Manuscript Diff  [5] Compute & Slurm
  PROJECT             VENUE           VER   READINESS         REVISION SCORE       ETA       TREND   STATUS
> robust-ci-sim       JASA            v0    █░░░░░░░░ 10%     7.7% (+0.0%)         ~13m      ▅       Ready
```

| Command | Purpose |
| --- | --- |
| `arsenal top` | Interactive 5-tab ANSI terminal dashboard over bare SSH (`[l]` toggles EN/ZH). |
| `arsenal progress` / `history` | Plain-text readiness meter, remaining submission blockers, and `v0 -> vk` changelog. |
| `arsenal serve` | Token-protected local web dashboard bound strictly to `127.0.0.1` for SSH port-forwarding. |
| `arsenal chat` / `steer` | Conversational terminal console and live steering (`--pause`, `--guidance`, `--executor`). |

## Coding-agent plugins & repository layout

The `arsenal` Python CLI works standalone. You can also load the six bundled skills (`paper-rigor`, `academic-writing`, `paper-workbench`, `peer-anchor`, `code-release`, `paper-arsenal`) into Claude Code, Codex, or any `skills`-compatible coding agent:

```sh
# Claude Code:
#   /plugin marketplace add ChaoanLi/PaperArsenal
#   /plugin install paper-arsenal@paper-arsenal

# Codex (from a local checkout):
codex plugin marketplace add . && codex plugin add paper-arsenal@paper-arsenal

# Universal skills CLI:
npx skills add ChaoanLi/PaperArsenal
```

Repository layout follows the standard PyPA `src/` structure:
- `src/paper_arsenal/` — Core zero-dependency Python package (`radar`, `scholar`, `formal`, `craft`, `visuals`, `lifecycle`, `autopilot`, `submission`, `company`, `hpc`).
- `skills/` — Single-source definitions and scripts for the 6 bundled agent skills.
- `examples/simulation-demo/` — Reproducible Monte Carlo manuscript and CSV data powering `arsenal check --demo`.
- `docs/` & `tests/` — Reference guides and 300+ deterministic unit, adversarial, and packaging tests.

## Limits

- Automated checks catch preventable data, citation, formalization, and formatting errors, but human authors remain responsible for scientific validity, domain literature completeness, and final anonymization.
- `--online` and `--continuous` modes only contact public scholarly APIs, configured model CLIs, or Slurm queues when explicitly invoked; always set `--max-agent-calls` and `--max-gpu-hours`.
- Venue-fit indices, revision scores, and frozen-cohort peer win-share (`>=6` peers; inspired by [P-Accept](https://github.com/mikutyan4/P-Accept)) are comparative decision aids, not calibrated acceptance probabilities.

[Detection benchmark (`RESULTS.md`)](RESULTS.md) · [Agent setup](AGENT_GUIDE.md) · [Research playbook](docs/SUPERVISOR_PLAYBOOK.md) · [CLI reference](docs/CLI_REFERENCE.md) · [Slurm guide](docs/HPC_DEPLOYMENT.md) · [Architecture](docs/COMPANY_ARCHITECTURE.md) · [Capabilities](CAPABILITIES.md) · [Citation](CITATION.cff) · [MIT license](LICENSE)
