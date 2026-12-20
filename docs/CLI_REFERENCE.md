# PaperArsenal CLI & Interactive Console Reference (`docs/CLI_REFERENCE.md`)

PaperArsenal installs three equivalent CLI entrypoints (`arsenal`, `paper-arsenal`, and the backward-compatible `foundry` alias). All commands run cross-platform on Windows, macOS, Linux, and Slurm HPC clusters with **zero third-party Python runtime dependencies**.

---

## 1. Zero-Flag Quick Audit, Onboarding & SSH/Web Observability

```bash
# 0. Zero-flag instant read-only audit on the current folder (auto-infers venue & builds workbench.html)
arsenal check                                        # Pure English scorecard (or: arsenal check --lang zh)
arsenal progress                                     # Completion %, Est. P(Accept) curve, ETA, remaining steps & v0->vk history
arsenal history --lang zh                            # Clean Chinese major version changelog
arsenal top --demo                                   # Interactive 4-project demonstration TUI before registering
arsenal formal scaffold paper/main.tex --out-dir formal  # Extract LaTeX theorems into Lean 4 blueprint
arsenal git status                                   # Audit Git/Scratch backup, double-blind remote & Overleaf <20MB
arsenal git init-ignore                              # Exclude .arsenal/ & .foundry/ cleanly via .git/info/exclude
arsenal git sync-overleaf . --out ../overleaf_tree   # Export <20MB human-only Overleaf manuscript bundle

# 1. Universal OS/HPC discovery + 5-question Socratic alignment contract (ALIGNMENT.md)
arsenal align --dir <workspace> --discover --json
arsenal align --dir <workspace>                      # Interactive 5-question alignment wizard
arsenal align --dir <workspace> --defaults           # Instant safe `advise`-tier alignment

# 2. Live 5-tab full-screen Terminal TUI (works natively over bare SSH & Windows PowerShell)
arsenal top                                          # Interactive: [1-5] tabs, [j/k] projects, [q] quit
arsenal top --once --tab 2                           # Single-frame snapshot (pipes, tmux, CI)
arsenal watch                                        # Scrollback / tmux-safe streaming monitor

# 3. Token-protected 127.0.0.1 Web Command Center (auto-forwarded by VS Code / Cursor Remote-SSH)
arsenal serve                                        # Generates 192-bit ?token=... on per-user port 8700..8949

# 4. Bilingual conversational terminal console (anti-amnesia SQLite 10-Point Checklists)
arsenal                                              # Or: arsenal chat --lead opus
```

### Interactive Console Slash Commands (`arsenal`)
- `/align [dir]` — Probe environment & write safe `ALIGNMENT.md` contract
- `/top [1-5]` — Render 5-tab dashboard snapshot inline
- `/register <dir> --venue <venue> [--scope full|layout_only]` — Lock `v0` SHA-256 baseline & register project
- `/status [project_id]` — Show daemon liveness, promotions, budget, and 10-Point Checklist (`C0..C9`)
- `/backlog [project_id]` — Inspect EV-ranked open hypotheses and self-healing `HOLD` retries
- `/loop [project_id|all] --cycles 20` — Run foreground closed-loop `autoresearch` + `ARIS` evolution
- `/daemon start|stop|status` — Manage persistent background autonomous research loop
- `/diff [project_id]` — Inspect unified diff from `v0` baseline to promoted `incumbent`
- `/peers <project_id> [--arxiv ID...]` — Fetch matched target-venue arXiv `.tex` exemplars & build 23-feature fingerprint
- `/structure <project_id>` / `/math-diet <project_id>` — Section consolidation, `<=5`-entry Supplement Proof Navigator, & cognitive-load check
- `/roundtable <project_id> <question>` — Convene parallel Carbon + Astra + Opus blind roundtable
- `/portal` — Export offline single-file Multi-Project Reading & Comparison Portal HTML

---

## 2. Autonomous Closed-Loop Research & Harmonized Verification

```bash
# Onboard an existing draft/codebase (defaults to `.` and auto-infers venue from .tex; locks v0 SHA-256)
arsenal register
arsenal register ./my-paper --venue JASA

# Run one-command cross-skill audit (6 bundled skills -> workbench.html + latexdiff + ARIS checkpoint)
arsenal harmonize --draft

# Run continuous Git-backed autoresearch + ARIS closed-loop evolution within budget caps
arsenal autopilot --continuous --max-cycles 50 --max-agent-calls 200 --max-gpu-hours 24

# Emit a login-node-free self-resubmitting Slurm CPU controller sbatch script
arsenal controller-job --project my-paper --dir /path/to/my-paper --max-hops 12 --out controller.sbatch
```

---

## 3. Literature Evidence Vault, Peer `.tex` Calibration & Anti-Mathiness

```bash
# Cardiff 6-file literature protocol & persistent PhD litdb.sqlite
arsenal lit init-protocol --project-dir . --question "..." --design observational
arsenal lit log-search --project-dir . --track T1 --database Crossref --query "..." --hits 42 --kept 12 --reason "Matched venue & design"
arsenal cite fetch --key smith2024 --arxiv 2401.00001
arsenal cite verify-quote --key smith2024 --source-file paper.tex --quote "..." --locator "Theorem 2, p. 6"
arsenal cite audit-bib --tex paper/main.tex --bib paper/refs.bib --venue jasa
arsenal cite compile-bib paper/refs.bib --venue jasa --out paper/refs_clean.bib

# Priority-0 empirical peer .tex calibration (K=5..10 real accepted papers)
arsenal calibrate-tex --peers-dir .foundry/peers/tex_src --venue ICML --candidate paper/main.tex

# Anti-mathiness 6-trap suite, non-vacuous numerical bound check & Lean 4 alignment
arsenal formal anti-mathiness paper/main.tex
arsenal formal check-bound --expr "2 * sqrt(log(n) / n)" --params-json '{"n": 1000}' --trivial-baseline 1.0
arsenal formal check-lean proofs/MainTheorem.lean --theorems main_thm
arsenal formal check-alignment paper/main.tex proofs/MainTheorem.lean
```

---

## 4. Visuals, Kaiming-He Tables, Submission Levers & Clean-Room Release

```bash
# Two-layer figure/table/code-tell & compiled PDF pixel/Type-3/CVD linter
arsenal fig-lint --tex paper/main.tex --pdf paper/main.pdf --venue icml
arsenal table-compile tables/benchmark_spec.json --venue icml

# Abstract 4-beat & 8-Score Champion diagnostic, COI-screened nominations, Rebuttal Bank & preflight
arsenal submission diagnose-paper paper/main.tex --venue icml
arsenal submission nominations --venue "Management Science" --bib paper/refs.bib
arsenal submission rebuttal-bank --venue icml --tex paper/main.tex
arsenal submission preflight paper/main.tex --venue icml --ai-assisted

# Clean-room double-blind release bundle, polyglot R/pip/Julia wrappers & 14:01 ET arXiv scrub
arsenal submission export-release --project-dir . --release-toml release.toml --export-dir ../anonymous_bundle
arsenal submission scaffold-wrapper --out-dir wrappers/r_pkg --pkg-name mymethod --venue jasa
arsenal submission clean-arxiv paper/main.tex --out paper/main_arxiv.tex --title "Manuscript Title"

# HPC quota doctor & 4-tier reversible storage janitor
arsenal init --apply-symlinks
arsenal doctor
arsenal storage advise --roots $SCRATCH
```
