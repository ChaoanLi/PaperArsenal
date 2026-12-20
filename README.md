<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/hero-light.svg">
  <img alt="PaperArsenal — Autonomous Research, Scientific Evidence, Narrative & Audit Loop" src="docs/assets/hero-light.svg" width="100%">
</picture>

<br/>

[![Live Showcase](https://img.shields.io/badge/Interactive_Showcase-GitHub_Pages-8E1B24?style=flat-square)](https://chaoanli.github.io/PaperArsenal/)
[![Agent Guide](https://img.shields.io/badge/Drop_a_Link-AGENT__GUIDE.md-101C32?style=flat-square)](AGENT_GUIDE.md)
[![Bundled Skills](https://img.shields.io/badge/Unified_Skills-6_Built--In-B8933A?style=flat-square)](#all-6-specialist-skills-in-one-repository)
[![Verified Gates](https://img.shields.io/badge/Verified_Capabilities-36_CI--Locked-1F7A4C?style=flat-square)](CAPABILITIES.md)
[![CI](https://github.com/ChaoanLi/PaperArsenal/actions/workflows/ci.yml/badge.svg)](https://github.com/ChaoanLi/PaperArsenal/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-4B5873?style=flat-square)](LICENSE)

**[Live Interactive Showcase](https://chaoanli.github.io/PaperArsenal/)** · **[Agent Onboarding (`AGENT_GUIDE.md`)](AGENT_GUIDE.md)** · **[CLI Reference](docs/CLI_REFERENCE.md)** · **[Capability Registry (`CAPABILITIES.md`)](CAPABILITIES.md)** · **[简体中文 (`README.zh-CN.md`)](README.zh-CN.md)**

</div>

---

**PaperArsenal** (**ARSENAL** — *Autonomous Research, Scientific Evidence, Narrative & Audit Loop*) is a zero-dependency Python & Markdown research operating system that turns coding agents (**Claude Code / Opus**, **Codex / Astra**, **Antigravity / Carbon**) into a disciplined, self-auditing scientific team across **Windows, macOS, Linux, and Slurm HPC clusters**.

Most AI research tools fail in one of two ways: either they hallucinate citations, silently round metrics (`6.3%` $\rightarrow$ `6.4%`), and flatten prose into AI-template bullet soup — or they enforce rigid directory rules that break real-world lab repositories. **PaperArsenal** separates **flexible Socratic project alignment** from **hard, deterministic scientific integrity gates**:

- **Zero-Rigidity Onboarding**: Drop one link to your agent. It probes your OS, toolchains, Slurm partitions, and existing manuscripts read-only, asks up to 5 pre-filled questions, and aligns to *your* folder structure and autonomy comfort (`advise`, `copilot`, or `overnight`).
- **100% Original-Tree Immutability**: Your source `.tex`, raw data, and code outside `.arsenal/` / `.foundry/` are SHA-256 hashed before and after every step. Candidate edits evolve inside an isolated Git-backed `autoresearch` worktree (`keep` commit on blind A/B win, `git reset --hard` on regression).
- **First-Class SSH & Terminal Observability**: Built for researchers who live in SSH terminals where raw HTML is unusable — inspect everything live via **`arsenal top`** (zero-dependency 5-tab ANSI dashboard) or **`arsenal serve`** (192-bit token-protected `127.0.0.1` web workbench auto-forwarded in VS Code / Cursor Remote-SSH).

---

## Drop One Link to Your Agent (60-Second Onboarding)

Whether you are polishing a single manuscript on a laptop or running multi-project experiments on an HPC cluster across **JASA**, **Management Science**, **SIAM/ASA JUQ**, **ICML**, **NeurIPS**, or **ACL**, paste these two lines into your agent (**Claude Code**, **Codex**, **Antigravity**, or **Cursor**):

```text
Read https://github.com/ChaoanLi/PaperArsenal (start with AGENT_GUIDE.md), inspect my current
workspace non-destructively, and interview me to align our research projects and autonomy level.
```

What your agent does automatically (see [`AGENT_GUIDE.md`](AGENT_GUIDE.md)):
1. Installs `paper-arsenal` cleanly (pure Python 3.10+ stdlib — **0 third-party pip packages** to break cluster environments) and links all 6 specialist skills.
2. Runs `arsenal align --dir . --discover --json` (100% read-only) to detect Windows/macOS/Linux, Slurm partitions, GPUs, LaTeX/R/Julia/Lean toolchains, and active manuscript stages.
3. Conducts a concise **5-question Socratic interview** (active projects & goal, target venue, exemplar papers whose prose style you admire, autonomy tier `advise` / `copilot` / `overnight`, and protected boundaries) and saves `.arsenal/ALIGNMENT.md`.

---

## Built for SSH Terminals & Local Workstations (`arsenal top` & `arsenal serve`)

Terminal sessions over SSH handle raw HTML poorly, while shared HPC login nodes make naive web servers unsafe. PaperArsenal ships three synchronized observability surfaces backed by the same SQLite hash-chained ledger:

<div align="center">
  <img src="docs/assets/arsenal-top-preview.svg" alt="arsenal top 5-tab terminal dashboard over SSH" width="100%">
</div>

| Surface | Command | Best For | Key Capabilities |
|---|---|---|---|
| **5-Tab Terminal TUI** | `arsenal top` | Bare SSH, `tmux`, Windows PowerShell, macOS Terminal | Zero dependencies; keyboard tabs `[1-5]`, `results.tsv` Unicode sparklines (`▁▃▄▆▇█`), `ARIS` `W1..Wk` review status, colorized `v0 -> incumbent` diffs, and live `squeue` jobs |
| **Streaming Log** | `arsenal watch` | `tmux` split panes & Slurm `.out` logs | Scrollback-safe append-only trajectory ticks (`--once` / `--ascii` supported) |
| **Token-Protected SSH Web Bridge** | `arsenal serve` | VS Code / Cursor Remote-SSH & local browsers | Binds `127.0.0.1` on a deterministic per-user port (`8700..8949`) gated by a **192-bit cryptographic `?token=...`** so other users on a shared HPC login node cannot read your workspace |
| **Offline HTML Workbenches** | `arsenal check` / `arsenal portal` | Offline review & co-author sharing | Single-file offline KaTeX side-by-side manuscript diff cards (`aw.review/2`), `latexdiff`, and 5-section technical briefings |

---

## How the Closed-Loop Research Engine Works

PaperArsenal synthesizes **`karpathy/autoresearch`** (isolated Git `keep`/`discard` ratcheting + `results.tsv`), **`ARIS`** (`REVIEW_STATE.json` cross-model adversarial review loops), and **36 deterministic scientific integrity gates**:

```mermaid
flowchart LR
    A["Socratic Align<br/>(ALIGNMENT.md + v0 SHA-256 Lock)"] --> B["Workspace Executor<br/>(Isolated Git Worktree)"]
    B --> C["6 Deterministic Gates<br/>(Decimal / Citations / Theorems / PDF)"]
    C -- "Must-Fix > 0 (HOLD)" --> D["Self-Healing Backlog<br/>+ git reset --hard"]
    D --> B
    C -- "0 Blockers" --> E["2 Read-Only Blind Judges<br/>(Swapped A/B + B/A Orders)"]
    E -- "Strict Win" --> F["git commit (keep)<br/>Update results.tsv & TUI"]
    E -- "Tie / Regression" --> D
    F --> G["Clean-Room Bundle<br/>& PI Chalk-Talk Briefing"]
```

1. **Executor $\neq$ Judges**: One tool-enabled Executor edits candidate `.tex`, redraws vector figures, or runs AST-sandboxed pre-registered experiments inside `.foundry/autoresearch_repo/`. Two independent vendor models audit strictly **read-only** (`--tools ""` / `-s read-only`) across **both presentation orders (`A vs B` and `B vs A`)** to eliminate position bias.
2. **Priority-0 Empirical Peer `.tex` Calibration**: Before rewriting a word, `arsenal calibrate-tex` unpacks $K=5..10$ real accepted `.tex` sources from your target venue (`ICML`, `JASA`, `Management Science`, `SIAM/ASA JUQ`, `ACL`) to calibrate abstract math density (e.g., 0 raw `$...$` formulas in top-conference abstracts), section counts, `\paragraph` cadence, and question-mark restraint.
3. **Self-Healing `HOLD` Conversion**: When a deterministic check or referee catches an error (e.g., a rounded percentage mismatch, an unverified secondary citation, or an opening claim stronger than Theorem 1), PaperArsenal converts the critique into a Tier-1 backlog task and iterates automatically instead of stalling.

---

## Every Claim Backed by Its Artifacts (What PaperArsenal Refuses to Certify)

Autonomy tiers (`advise`, `copilot`, `overnight`) control what PaperArsenal may *run*; deterministic code gates control what PaperArsenal will *certify*. Every gate below is verified in CI ([`CAPABILITIES.md`](CAPABILITIES.md)):

| Failure Mode Caught in Real Papers | Deterministic Gate in PaperArsenal | Enforcing Module |
|---|---|---|
| **In-place corruption of author drafts or raw data** | Pre/post SHA-256 tree lock over all files outside `.arsenal/` & `.foundry/` | `foundry.autopilot.worktree` (`P-30`, `P-33`) |
| **Decimal rounding drift (`6.34%` written as `6.4%`) or wrong statistical denominator** | Exact `Decimal` provenance trace against JSON/CSV artifacts + `--shuffle-verify` order-shuffled recomputation | `foundry.autopilot.engine` & `paper-rigor` (`P-30`, `P-31`) |
| **Hallucinated citations, unread secondary `"as shown by A"`, or 1800s textbook padding** | Cardiff 6-file vault, verbatim quote+locator check, blocking `PRIMARY_SOURCE_REQUIRED` queue & Crossref DOI parity | `foundry.scholar.evidence_matrix` (`P-16`..`P-19`, `P-25`) |
| **Vacuous mathiness bounds (bound $> 1$ at $n=1000$) or prose mutating theorem quantifiers** | AST numerical bound evaluator, Lean 4 `#print axioms` + quantifier parity & cryptographic theorem lock | `foundry.formal.lean_bridge` & `foundry.craft` (`P-06`, `P-20`, `P-28`) |
| **AI-template prose (`Why...` heading spam, rhetorical `?` bursts, abstract symbol soup)** | 23-feature peer `.tex` fingerprint + Terence Tao / Z-Lab / Kaiming He exposition & table craft rules | `foundry.canon.tex_fingerprint` & `academic-writing` (`P-01`..`P-09`) |
| **Type-3 Matplotlib fonts, raster `.png` line plots, CVD-unsafe colors, or orphan last-page tables** | Two-layer LaTeX + PyMuPDF pixel/font/Okabe-Ito CVD linter & trailing orphan-float detector | `foundry.visuals.fig_lint` & `foundry.craft` (`P-21`, `P-22`, `P-27`) |
| **Double-blind `/scratch/<user>` path leaks, paper-vs-code hyperparameter drift, or `except: pass`** | 6-hyperparameter parity scanner, AST silent-fallback detector & clean-room anonymizer | `foundry.submission.release` & `code-release` (`P-13`, `P-23`) |

---

## All 6 Specialist Skills in One Repository

Everything is unified inside **`ChaoanLi/PaperArsenal`** — no multi-repo juggling or extra downloads required:

| Skill | Path | Core Responsibility |
|---|---|---|
| **`paper-arsenal`** | [`skills/paper-arsenal/`](skills/paper-arsenal/SKILL.md) | Master Socratic alignment, closed-loop `autoresearch` + `ARIS` engine, Cardiff literature vault, Lean 4 / anti-mathiness gates, Slurm & storage janitor |
| **`academic-writing`** | [`skills/academic-writing/`](skills/academic-writing/SKILL.md) | Anti-AI-tell mathematical, statistical & ML exposition craft, peer `.tex` fingerprinting, and L0–L5 monotonic defect ratchet |
| **`paper-workbench`** | [`skills/paper-workbench/`](skills/paper-workbench/SKILL.md) | Single-file offline KaTeX side-by-side HTML diff & R&R review workbench (`aw.review/2`), SHA-256 patching, `response_letter.tex` & `latexdiff` |
| **`paper-rigor`** | [`skills/paper-rigor/`](skills/paper-rigor/SKILL.md) | Decimal-exact numerical provenance tracer & causal-identification (`did` / `iv` / `rdd` / `rct` / `observational`) design auditor |
| **`code-release`** | [`skills/code-release/`](skills/code-release/SKILL.md) | Per-library RNG seed audit, paper-to-code hyperparameter parity, polyglot trust wrappers (`R` / `pip` / `Julia JuMP`), and double-blind clean-room export |
| **`peer-anchor`** | [`skills/peer-anchor/`](skills/peer-anchor/SKILL.md) | Blind comparative positioning against $K=10$ real venue papers, deterministic Venue Taste Cards, TPMS routing check, and `v0` vs. `Overhaul` duel gate |

---

## Installation & Quick Start

### Option A — 1-Line CLI + All 6 Agent Skills (Windows, macOS, Linux, Slurm HPC)

Requires only **Python 3.10+** (zero external Python dependencies):

```bash
# Install directly in one line (or git clone + pip install -e ./PaperArsenal)
python -m pip install git+https://github.com/ChaoanLi/PaperArsenal.git

# Safely link/install all 6 skills into ~/.agents/skills, ~/.claude/skills, and ~/.codex/skills
arsenal init --apply-symlinks

# Inside any paper repository: zero-flag read-only audit + offline HTML diff workbench
cd /path/to/your/paper
arsenal check

# Or align a multi-project workspace & launch the 5-tab terminal dashboard
arsenal align
arsenal top
```

> **HPC Cluster Tip (`$HOME` Quota Safe)**: On Lustre/GPFS clusters where `$HOME` has strict inode limits, clone and create your `.venv` on `$SCRATCH`, set `PIP_CACHE_DIR=$SCRATCH/.cache/pip`, and run `arsenal init --apply-symlinks`. Use `arsenal doctor` and `arsenal storage advise --roots $SCRATCH` anytime to audit quotas and reversible cleanup tiers.

### Option B — Claude Code / Codex Plugin Marketplace

```bash
# Inside Claude Code:
/plugin marketplace add ChaoanLi/PaperArsenal
/plugin install paper-arsenal@paper-arsenal
```

---

## Repository Architecture

```text
PaperArsenal/
├── arsenal/                  # Primary `arsenal` / `paper-arsenal` CLI package
├── foundry/                  # Core verification, alignment, TUI, SSH web bridge & autopilot engine
│   ├── align.py              # Universal OS/HPC discovery & 5-question Socratic ALIGNMENT.md builder
│   ├── tui.py                # Zero-dependency 5-tab ANSI Terminal TUI (`arsenal top` / `watch`)
│   ├── serve.py              # 192-bit token-protected 127.0.0.1 Web Command Center (`arsenal serve`)
│   ├── autopilot/            # Git-backed `autoresearch` worktree, `results.tsv` & `ARIS` closed loop
│   ├── canon/                # 23-feature peer `.tex` fingerprinting & Tao/Z-Lab/He craft briefs
│   ├── craft/                # Macro-structure consolidation, Proof Navigator & Math-Diet lock
│   ├── formal/               # Lean 4 bridge, AST non-vacuous bound evaluator & 6-trap anti-mathiness
│   ├── scholar/              # SHA-256 full-text vault, Cardiff 6-file matrix & `.bib` ISO-4 compiler
│   ├── visuals/              # Two-layer LaTeX/PyMuPDF Type-3/CVD linter & Kaiming-He table compiler
│   ├── submission/           # Champion kit, TPMS routing, Rebuttal Bank & clean-room anonymizer
│   └── hpc/                  # FairShare Slurm array planner, quota doctor & reversible storage janitor
├── skills/                   # Single-source bundle of all 6 specialist agent skills
├── docs/                     # Interactive GitHub Pages showcase (`index.html`), SVGs & CLI reference
├── AGENT_GUIDE.md            # Cold-start Socratic onboarding protocol for AI coding agents
└── CAPABILITIES.md           # 36 CI-verified capability-to-symbol-to-test contracts
```

---

## Citation

```bibtex
@software{li2026paperarsenal,
  author  = {Li, Chaoan},
  title   = {{PaperArsenal}: Autonomous Research, Scientific Evidence, Narrative and Audit Loop},
  year    = {2026},
  version = {2.1.0},
  url     = {https://github.com/ChaoanLi/PaperArsenal}
}
```

## License & Note

Released under the [MIT License](LICENSE).
*Named in tribute to the author's favorite football club; PaperArsenal is an independent academic open-source project unaffiliated with Arsenal Football Club.*
