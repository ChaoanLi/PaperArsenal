<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/hero-light.svg">
  <img alt="PaperArsenal — LaTeX manuscript verification, peer calibration, and SSH research workflow" src="docs/assets/hero-light.svg" width="100%">
</picture>

<br/>

**[Online `.tex` Checker](https://chaoanli.com/PaperArsenal/)** · **[Agent Guide (`AGENT_GUIDE.md`)](AGENT_GUIDE.md)** · **[5-Tier Authority & Recovery (`AUTHORITY_HIERARCHY`)](docs/AUTHORITY_HIERARCHY.md)** · **[10-Pillar Methodology](docs/DESIGN_PLAYBOOK_AND_REFERENCES.md)** · **[CLI Reference](docs/CLI_REFERENCE.md)** · **[Capabilities](CAPABILITIES.md)** · **[Chinese Edition (`README.zh-CN.md`)](README.zh-CN.md)**

[![CI](https://github.com/ChaoanLi/PaperArsenal/actions/workflows/ci.yml/badge.svg)](https://github.com/ChaoanLi/PaperArsenal/actions/workflows/ci.yml)

</div>

---

**PaperArsenal** (**A**utonomous **R**esearch, **S**cientific **E**vidence, **N**arrative & **A**udit **L**oop) is a zero-dependency Python & Markdown research toolkit for checking, revising, and tracking **mathematics, statistics, optimization, and machine learning** manuscripts across **Windows, macOS, Linux, and Slurm HPC clusters**.

Coding agents draft fast, yet they routinely introduce quiet manuscript defects: rounding `6.34%` up to `6.4%`, miscomputing `190/200` as `94.8%`, chopping a 1.5-page introduction into seven `\paragraph{Why...}` blocks, stuffing undefined math into the abstract, or citing a theorem the primary paper never proved. PaperArsenal keeps your workflow practical and non-destructive:

- **Original files stay untouched**: Everything outside `.arsenal/` and `.foundry/` is SHA-256 hashed before and after every step. Revisions evolve in an isolated Git worktree (`keep` commit on blind A/B win, `git reset --hard` on regression).
- **Progress you can actually read**: Instead of dumping long agent logs, `arsenal progress` and `arsenal top` answer four human questions at a glance — *how close the draft is to submission-ready (`0–100%`), what concrete blockers remain, how estimated `P(Accept)` is climbing across versions, and what changed in each major milestone (`v0 → v1 → v2`)*.
- **Clean English / Chinese isolation**: Pass `--lang en` (default) or `--lang zh` (or press `l` live inside `arsenal top`) for strictly single-language output without mixed-language clutter.

---

## Quick Start (30 Seconds)

### Option 1 — Command Line (`Python 3.10+`, 0 third-party pip packages)

```bash
python -m pip install git+https://github.com/ChaoanLi/PaperArsenal.git
arsenal init --apply-symlinks

# Inside any paper repository: zero-flag read-only audit + offline HTML diff workbench
cd /path/to/your/paper
arsenal check

# Lock v0 baseline and track readiness %, Est. P(Accept), ETA & v0 -> v1 -> v2 milestones
arsenal register
arsenal progress
arsenal top                                 # Or: arsenal top --demo to explore the 4-project fixture

# Optional: extract LaTeX theorems into a Lean 4 blueprint & audit Git/Overleaf/$SCRATCH backup safety
arsenal formal scaffold paper/main.tex --out-dir formal
arsenal git status
arsenal git sync-overleaf . --out ../overleaf_bundle
```

### Option 2 — Drop One Link to Your Coding Agent

Paste these two lines into **Claude Code**, **Codex**, **Antigravity**, or **Cursor** on your laptop or cluster:

```text
Read https://github.com/ChaoanLi/PaperArsenal (start with AGENT_GUIDE.md), inspect my current
directory non-destructively, and ask me a few short questions to align our research workflow.
```

Your agent runs `arsenal align --dir . --discover --json` read-only (never assuming rigid folder names or cluster paths), asks up to 5 pre-filled alignment questions, and writes `.arsenal/ALIGNMENT.md`.

*(Or try the zero-upload browser checker directly at **[chaoanli.com/PaperArsenal](https://chaoanli.com/PaperArsenal/)** before installing anything.)*

---

## Progress, `P(Accept)` Trajectory & SSH Observability

Raw HTML reports are awkward over cluster SSH, while raw Git/agent logs obscure whether a paper is actually getting better. `arsenal top` (terminal), `arsenal progress` (summary), and `arsenal serve` (192-bit token-isolated `127.0.0.1` web bridge for shared HPC login nodes) share one milestone view:

<div align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/arsenal-top-preview-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/arsenal-top-preview.svg">
  <img src="docs/assets/arsenal-top-preview.svg" alt="arsenal top showing readiness %, P(Accept) trajectory, and v0 to v3 major version milestones" width="100%">
</picture>
</div>

| Command | Surface | What It Shows |
|---|---|---|
| `arsenal check` | Instant Terminal + HTML | Zero-flag read-only audit, readiness `%`, venue-prior `Est. P(Accept)`, top blockers, and offline side-by-side `.foundry/reports/workbench.html` |
| `arsenal progress` / `arsenal history` | Concise Executive Digest | Completion bar (`0–100%`), estimated remaining time (`ETA`), concrete remaining steps to submission, `P(Accept)` curve, and clean `v0 → v1 → v2` changelog |
| `arsenal top` / `arsenal top --demo` | 5-Tab SSH Terminal TUI | Zero-setup preview of the current folder (even before `register`) or `--demo` fixture (`[1–5]` tabs, `[j/k]` projects, `[l]` language toggle, `[q]` quit; preview SVG above is exported directly from `render_tui_frame()`) |
| `arsenal serve` | Token-Protected Web UI | Binds `127.0.0.1:<user-port>/?token=<192-bit-secret>` (auto-forwarded in VS Code / Cursor Remote-SSH; isolated from other users on shared login nodes) |
| `arsenal formal scaffold` / `check-lean` | Lean 4 Formal Math Bridge | Extracts LaTeX assumptions, lemmas, and theorems into a `leanblueprint` + `@[megatheorem]` Lean 4 project and verifies `#print axioms` (`0 sorryAx`) + quantifier alignment |
| `arsenal git status` / `sync-overleaf` | Git, Overleaf & `$SCRATCH` Hygiene | Audits unpushed `$SCRATCH` commits & double-blind remote risks, configures `.git/info/exclude`, exports `<20 MB` human-only Overleaf trees, and promotes verified candidates safely |

---

## What PaperArsenal Checks Mechanically

Every gate below is enforced in deterministic Python code and verified in CI ([`CAPABILITIES.md`](CAPABILITIES.md)):

| Common Manuscript Defect | Mechanical Check in PaperArsenal | Module |
|---|---|---|
| **In-place corruption of drafts or raw data** | Pre/post SHA-256 tree digest over all files outside `.arsenal/` & `.foundry/` | `foundry.autopilot.worktree` |
| **Rounding drift (`6.34%` $\rightarrow$ `6.4%`) or wrong ratio (`190/200` $\rightarrow$ `94.8%`)** | Exact `Decimal` provenance trace to JSON/CSV outputs + `--shuffle-verify` order-shuffled recomputation | `foundry.autopilot.engine` & `paper-rigor` |
| **Unread secondary citations (`"as shown by A"`) or fabricated DOIs** | Full-text SHA-256 vault, verbatim quote+locator check, primary-source trace queue & Crossref parity | `foundry.scholar.evidence_matrix` |
| **Vacuous theorem bounds or prose mutating formal assumptions** | AST numerical bound substitution, Lean 4 `#print axioms` parity & theorem-token preservation lock | `foundry.formal.lean_bridge` & `foundry.craft` |
| **AI prose tells (`Why...` heading bursts, rhetorical `?` spam, abstract symbol soup)** | 23-feature structural comparison against $K=5..10$ real accepted `.tex` sources from the target venue | `foundry.canon.tex_fingerprint` & `academic-writing` |
| **Type-3 Matplotlib fonts, raster `.png` line plots, CVD-unsafe palettes, orphan tables** | Two-layer LaTeX + PyMuPDF font/DPI/Okabe-Ito colorblind linter & trailing orphan-float detector | `foundry.visuals.fig_lint` |
| **Leaked `/scratch/<user>` paths or paper-vs-code hyperparameter mismatch** | 6-hyperparameter parity scanner, RNG seed audit, R/pip/Julia wrappers & clean-room anonymizer | `foundry.submission.release` & `code-release` |

---

## Ten-Pillar Methodology, Scholarly Guides & Open-Source Lineage

PaperArsenal distills battle-tested writing guides, visualization standards, formal-verification workflows, and open-source research harnesses into executable checks (full 3–5 solution matrix per detail in [`docs/DESIGN_PLAYBOOK_AND_REFERENCES.md`](docs/DESIGN_PLAYBOOK_AND_REFERENCES.md)):

| Lifecycle Pillar | Distilled Guides, Textbooks & Open-Source Ecosystems | PaperArsenal Entrypoint |
|---|---|---|
| **1. Problem Discovery & Kill-Test** | Hamming (*You and Your Research*), Uri Alon, Lipton & Steinhardt, [`HKUSTDial/Supervisor-Skills`](https://github.com/HKUSTDial/Supervisor-Skills), [`ScientistTwo`](https://scientist-two.github.io/), [`Panniantong/Agent-Reach`](https://github.com/Panniantong/Agent-Reach) | `arsenal pitch` |
| **2. Literature Vault & Cardiff Protocol** | PRISMA 2020, Cochrane Handbook, Cardiff 6-File Protocol, Codex Persistent `litdb.sqlite`, [`google-gemini/demolab`](https://github.com/google-gemini/demolab/tree/main/skills/deep-research), Zotero 7 / Better BibTeX / [`rebiber`](https://github.com/yuchenlin/rebiber) | `arsenal lit`, `arsenal cite` |
| **3. Formal Math & Lean 4 Bridge** | Patrick Massot [`leanblueprint`](https://github.com/PatrickMassot/leanblueprint), DeepMind [`formal-papers`](https://github.com/google-deepmind/formal-papers) (`@[megatheorem]`), [`mathlib4`](https://github.com/leanprover-community/mathlib4), [`LeanArchitect`](https://github.com/hanwenzhu/LeanArchitect) | `arsenal formal scaffold`, `check-lean`, `check-bound` |
| **4. Empirical & Simulation Rigor** | [`brycewang-stanford/Auto-Empirical-Research-Skills`](https://github.com/brycewang-stanford/Auto-Empirical-Research-Skills) (DID/IV/RDD/RCT), Morris et al. (2019 ADEMP), Dwork Reusable Holdout, [`google-research/rliable`](https://github.com/google-research/rliable) | `arsenal check --design ...` |
| **5. Prose & Peer `.tex` Calibration** | Terence Tao (*On Writing*), Knuth–Larrabee–Roberts, Halmos, Higham (*SIAM*), Gopen & Swan, Peyton Jones, Princeton [`zlab-princeton-internal/writing-guide`](https://github.com/zlab-princeton-internal/writing-guide) | `arsenal calibrate-tex`, `arsenal craft` |
| **6. Master Tables & Vector/CVD Figures** | Princeton [`zlab-princeton-internal/figure-guide`](https://github.com/zlab-princeton-internal/figure-guide), Kaiming He MAE `booktabs`+`siunitx`, Wilke, Rougier, Okabe-Ito CVD, [`tueplots`](https://github.com/pnkraemer/tueplots), [`SciencePlots`](https://github.com/garrettj403/SciencePlots) | `arsenal table-compile`, `arsenal fig-lint` |
| **7. Lifecycle Overhaul & R&R Workbench** | Belcher & Cayley Reverse Outlining, Whitesides, Noble (*10 Simple Rules for R&R*), CTAN `latexdiff` & `thmtools`, LLVM/`betterer` `L0–L5` Ratchet | `arsenal archive`, `arsenal lifecycle`, `arsenal revise` |
| **8. Submission Levers & `P(Accept)`** | [`mikutyan4/P-Accept`](https://github.com/mikutyan4/P-Accept), OpenReview Expertise / TPMS / SPECTER routing, [`zch6a/submit-check`](https://github.com/zch6a/submit-check), Haque & Ginsparg arXiv `14:01 ET` timing | `arsenal progress`, `arsenal submission` |
| **9. Git, Overleaf & Clean-Room Release** | Overleaf Git sync docs, Patrick Mineault ([*Good Research Code*](https://goodresearch.dev/)), NeurIPS Code Completeness Checklist, Wickham *R Packages*, [`arxiv-latex-cleaner`](https://github.com/google-research/arxiv-latex-cleaner), Nerfies page | `arsenal git`, `arsenal submission export-release` |
| **10. Autonomous Loop & SSH Observability** | [`karpathy/autoresearch`](https://github.com/karpathy/autoresearch), [`wanshuiyin/Auto-claude-code-research-in-sleep`](https://github.com/wanshuiyin/auto-claude-code-research-in-sleep) (`ARIS`), Anthropic Long-Running Harnesses, [`steveyegge/beads`](https://github.com/steveyegge/beads), [`marimo`](https://github.com/marimo-team/marimo), Winston *How to Speak* | `arsenal autopilot`, `arsenal top`, `arsenal serve`, `arsenal brief` |

---

## Six Bundled Agent Skills in One Repository

| Skill | Path | Role |
|---|---|---|
| **`paper-arsenal`** | [`skills/paper-arsenal/`](skills/paper-arsenal/SKILL.md) | Workspace alignment, Git worktree revision loop, `P(Accept)` & progress tracking, citation vault, and Slurm/quota tools |
| **`academic-writing`** | [`skills/academic-writing/`](skills/academic-writing/SKILL.md) | Mathematical, statistical & ML prose craft, target-venue `.tex` fingerprinting, and L0–L5 defect ratchet |
| **`paper-workbench`** | [`skills/paper-workbench/`](skills/paper-workbench/SKILL.md) | Offline KaTeX side-by-side HTML diff review (`workbench.html`), context-hashed patching, `response_letter.tex` & `latexdiff` |
| **`paper-rigor`** | [`skills/paper-rigor/`](skills/paper-rigor/SKILL.md) | `Decimal` numerical provenance tracer & empirical causal-identification (`did` / `iv` / `rdd` / `rct` / `observational`) checklists |
| **`code-release`** | [`skills/code-release/`](skills/code-release/SKILL.md) | RNG seed audit, paper-to-code hyperparameter parity, polyglot wrappers (`R` / `pip` / `Julia`), and double-blind export |
| **`peer-anchor`** | [`skills/peer-anchor/`](skills/peer-anchor/SKILL.md) | Blind peer-anchored positioning ($K=10$ real venue papers), Venue Taste Cards, TPMS routing check, and `v0` vs. `Candidate` duel gate |

Claude Code plugin marketplace install is also supported:

```bash
/plugin marketplace add ChaoanLi/PaperArsenal
/plugin install paper-arsenal@paper-arsenal
```

---

## Citation

```bibtex
@software{li2026paperarsenal,
  author  = {Li, Chaoan},
  title   = {{PaperArsenal}: LaTeX Manuscript Verification and Research Workflow Suite},
  year    = {2026},
  version = {2.1.0},
  url     = {https://github.com/ChaoanLi/PaperArsenal}
}
```

## License

Released under the [MIT License](LICENSE).
*Named in tribute to the author's favorite football club; PaperArsenal is an independent open-source academic project unaffiliated with Arsenal Football Club.*
