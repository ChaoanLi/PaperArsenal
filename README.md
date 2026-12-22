# PaperArsenal

**Check your LaTeX paper against your data. Explore tractable research gaps. Review every revision.**

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-dark.svg">
  <img alt="PaperArsenal" src="docs/assets/hero-light.svg" width="100%">
</picture>

[Chinese](README.zh-CN.md) · [Browser checker (no install)](https://chaoanli.com/PaperArsenal/#checker) · [10-second demo](#try-the-10-second-demo) · [Detection benchmark (`RESULTS.md`)](RESULTS.md) · [CLI reference](docs/CLI_REFERENCE.md)

## A simulation was rerun. Did every table cell in `main.tex` update?

| Exhibit | Reported in `paper/main.tex` | Ground truth in `results/coverage.csv` | `arsenal check` verdict |
| --- | ---: | ---: | --- |
| Table 1, `OLS (scale-contaminated)` | `64.2%` | `0.5800` (`58.0%`, `290/500`) | **`CONTRADICTED`** (stale rerun cell, exit `2`) |
| Table 1, `Huber` vs `Trimmed mean` | `95.2%` / `94.8%` | `0.9480` (`94.8%`) / `0.9520` (`95.2%`) | **`CONTRADICTED`** (swapped rows, exit `2`) |
| Section 1 cross-reference | `Figure~\ref{fig:missing_diagnostics}` | missing `\label` | **`must_fix`** (broken reference `[AW903]`, exit `2`) |

PaperArsenal is a local-first toolkit for quantitative researchers in **statistics, machine learning, econometrics, operations research, and uncertainty quantification**. Its Python CLI uses **zero third-party runtime dependencies**, never modifies your original manuscript files in place, and separates offline deterministic checks from optional multi-agent research workflows.

## Choose how much of PaperArsenal to use

| Operating mode | LLM / API key required? | External network calls? | What it does |
| --- | --- | --- | --- |
| **1. Browser checker** ([chaoanli.com/PaperArsenal](https://chaoanli.com/PaperArsenal/#checker)) | No | **None** (`connect-src 'none'`) | Instant in-browser percentage rounding, missing `\ref` check, and venue-aware (`ML` vs `Stats/Math`) prose lint |
| **2. Local CLI audit** (`arsenal check`) | No | **None** by default | Cell-coordinate CSV/JSON-to-LaTeX provenance, theorem non-vacuity, bibliography hygiene, figure/code leak checks, and offline HTML audit report (exits `2` on blockers) |
| **3. Research synthesis & revision loop** (`arsenal synthesize`, `autopilot`, 6 skills) | Optional (`--online` / configured agent CLIs) | Opt-in only (OpenAlex/arXiv/NSF or configured providers) | Multi-anchor research gap synthesis, proximal-mastery & venue sweet-spot routing, side-by-side diff workbench, order-swapped blind duels, and Slurm job reconciliation |

## Try the 10-second demo

Install into a Python 3.10+ virtual environment and run the bundled robust-statistics Monte Carlo audit (no API keys, no LLM, and no edits to your working directory):

```sh
python -m pip install git+https://github.com/ChaoanLi/PaperArsenal.git
arsenal check --demo
arsenal check --demo --demo-fixed
```

- `arsenal check --demo` audits [examples/simulation-demo](examples/simulation-demo/README.md) in disposable scratch space, flags the stale cell, swapped table rows, and broken figure reference, writes an offline **HTML Audit Report**, and exits with `2`.
- `arsenal check --demo --demo-fixed` verifies the corrected counterpart and exits with `0`.
- See [RESULTS.md](RESULTS.md) for the full planted-defect and negative-control verification matrix.

## Multi-anchor research synthesis & venue routing (`arsenal synthesize`)

Starting from any combination of your own prior papers/skills (`--me-bib`, `--my-skills`), collaborator portfolios (`--scholar`), favorite seed papers (`--paper`), or a broad topic (`--topic`), `arsenal synthesize` builds:

1. **Chronological Chain-of-Ideas**: Orders resolved papers from foundational baseline to open methodological bottleneck (inspired by `CoI-Agent` and `SciMuse`), using OpenAlex 4-tier `Topics` when `--online` is enabled.
2. **Proximal Mastery & Science-of-Science Fit**: Computes portfolio relatedness density ($\omega$), cross-cluster structural bridges, Swanson `A-B-C` literature-based discovery sketches, and a targeted 1-2 week ramp-up reading list (`DIRECT_MASTERY`, `STRETCH_LEARNABLE`, or `COAUTHOR_COMPLEMENT`).
3. **Bibliometric Venue Sweet-Spot Router**: Ranks target journals and conferences (`JASA (T&M)`, `JASA (ACS)`, `AoS`, `Biometrika`, `Technometrics`, `SIAM/ASA JUQ`, `Management Science`, `Operations Research`, `AISTATS`, `ICML`, `NeurIPS`, `ACL`, `EJS`) across proof depth, real-data expectations, compute scale, and historical venue affinity.
4. **Verified Working-Paper Seed Workspace (`--scaffold 1|2|3`)**: Materializes `protocol.md`, a JASA-standard `ACC_FORM.md` reproducibility checklist, a seeded pilot falsification script (`code/run_pilot.py`), row-bound `trace.json`, a venue-styled `paper/main.tex` (with real-only citations and explicit `[EVIDENCE NEEDED]` slots), and a 20-minute mastery `briefing.html` under private gitignored storage.

```sh
arsenal synthesize --topic "conformal prediction under covariate shift" \
  --my-skills "empirical process, R, Python" --venue auto --scaffold 2
```

## SSH terminal & web observability

When working over bare SSH on university Slurm clusters where opening remote HTML ports is inconvenient, `arsenal top` renders a zero-dependency 5-tab ANSI dashboard (`arsenal top --demo --once` previews immediately):

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/arsenal-top-preview-dark.svg">
  <img alt="arsenal top terminal dashboard preview" src="docs/assets/arsenal-top-preview.svg" width="100%">
</picture>

| Command | What you see |
| --- | --- |
| `arsenal top` | Live 5-tab terminal dashboard over SSH (`Progress`, `Versions`, `Review Critique`, `Manuscript Diff`, `Compute & Slurm`). |
| `arsenal serve` | Token-protected local web dashboard bound strictly to `127.0.0.1` by default. |
| `arsenal progress` | Checklist readiness, blockers, `v0 -> v1 -> v2` milestones, and venue-matched peer win-share. |
| `arsenal chat` | Interactive conversational terminal console backed by persistent SQLite project checklists. |

## Install agent skills (Claude Code, Codex & universal `skills` CLI)

The Python CLI works standalone. Add the six bundled skills to your coding agent host if desired:

### Claude Code plugin

```text
/plugin marketplace add ChaoanLi/PaperArsenal
/plugin install paper-arsenal@paper-arsenal
```

### Codex plugin (from a local checkout)

```sh
codex plugin marketplace add .
codex plugin add paper-arsenal@paper-arsenal
```

### Universal agent skills (`npx skills`)

```sh
npx skills add ChaoanLi/PaperArsenal
```

| Bundled skill | What it does | When to use it |
| --- | --- | --- |
| [paper-rigor](skills/paper-rigor/SKILL.md) | Cell-coordinate CSV/JSON numerical provenance & empirical design checks | After rerunning simulations or regressions |
| [academic-writing](skills/academic-writing/SKILL.md) | Refines mathematical prose, notation scoping, and proof organization | Clarifying dense proofs or introductions |
| [paper-workbench](skills/paper-workbench/SKILL.md) | Offline side-by-side KaTeX diff viewer, context-hashed patching & response letters | Major revisions and R&R replies |
| [peer-anchor](skills/peer-anchor/SKILL.md) | Freezes a target-venue peer cohort and measures blind pairwise win-share | Assessing venue fit and revision deltas |
| [code-release](skills/code-release/SKILL.md) | Audits Python/R reproducibility and builds double-blind leak-checked archives | Pre-submission code & JASA ACC packaging |
| [paper-arsenal](skills/paper-arsenal/SKILL.md) | Coordinates workspace alignment, multi-project revision loops, and Slurm budgets | Managing multi-stage research projects |

## Audit & track your own manuscript

```sh
arsenal check . --venue JASA
arsenal register . --venue JASA
arsenal progress
```

- Reports write cleanly to `.foundry/reports/` inside your project (or `~/.foundry/reports/<project>` for Overleaf git-sync roots—never polluting parent directories).
- In `arsenal autopilot --continuous`, candidate edits are tested in isolated Git worktrees under `.foundry/`, theorem formulas are cryptographically locked, and executors cannot judge their own trials (order-swapped `A/B` and `B/A` blind duels with distinct judge quorum; provider quota cooldowns defer cleanly without counting as research failures).
- Advanced multi-department rules, hashed handoffs, local SQLite FTS5 search, and the `stdio` MCP server are documented in [docs/COMPANY_ARCHITECTURE.md](docs/COMPANY_ARCHITECTURE.md).

## Limits

- Automated checks reduce preventable errors but cannot guarantee mathematical truth, exhaustive literature coverage, or complete anonymization.
- Continuous and `--online` modes can query public scholarly APIs, send prompts to configured model providers, or submit Slurm jobs; review permissions and budgets (`--max-agent-calls`, `--max-gpu-hours`) first.
- Venue-fit indices, revision scores, and peer win-share (`>=6` peers required; inspired by [P-Accept](https://github.com/mikutyan4/P-Accept)) are decision aids and do not predict acceptance.

[Detection benchmark (`RESULTS.md`)](RESULTS.md) · [Agent setup](AGENT_GUIDE.md) · [Research playbook](handbook/SUPERVISOR_PLAYBOOK.md) · [Slurm guide](docs/HPC_DEPLOYMENT.md) · [Architecture](docs/COMPANY_ARCHITECTURE.md) · [Capabilities](CAPABILITIES.md) · [Citation](CITATION.cff) · [MIT license](LICENSE)
