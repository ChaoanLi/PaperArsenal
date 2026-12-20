# PaperArsenal CLI & Interactive Console Reference (`docs/CLI_REFERENCE.md`)

PaperArsenal installs three equivalent CLI entrypoints (`arsenal`, `paper-arsenal`, and the backward-compatible `foundry` alias). All commands run cross-platform on Windows, macOS, Linux, and Slurm HPC clusters with **zero third-party Python runtime dependencies**.

---

## 1. Everyday Onboarding, Observability & Conversational Steering

```bash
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

# 4. Bilingual conversational PI terminal console (anti-amnesia SQLite 10-Point Checklists)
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

## 2. Autonomous Closed-Loop Research &Harmonized Verification

```bash
# Onboard an existing draft/codebase (locks v0 SHA-256 tree digest; zero in-place edits)
arsenal register ./my-paper --venue JASA

# Run one-command cross-skill audit (6 bundled skills -> workbench.html + latexdiff + ARIS checkpoint)
arsenal harmonize --project-dir ./my-paper --venue JASA --draft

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
arsenal lit log-search --project-dir . --track T1 --database Crossref --query "..." --hits 42
arsenal cite fetch --key smith2024 --arxiv 2401.00001
arsenal cite verify-quote --key smith2024 --source-file paper.tex --quote "..." --locator "Theorem 2, p. 6"
arsenal cite audit-bib --tex paper/main.tex --bib paper/refs.bib --venue jasa
arsenal cite compile-bib paper/refs.bib --venue jasa --out paper/refs_clean.bib

# Priority-0 empirical peer .tex calibration (K=5..10 real accepted papers)
arsenal calibrate-tex --peers-dir .foundry/peers/tex_src --venue ICML --candidate paper/main.tex

# Anti-mathiness 6-trap suite, non-vacuous numerical bound check & Lean 4 alignment
arsenal formal anti-mathiness paper/main.tex
arsenal formal check-bound --expr "2 * sqrt(log(n) / n)" --bindings '{"n": 1000}' --trivial-ceiling 1.0
arsenal formal align-lean --latex-theorem "..." --lean-file proofs/MainTheorem.lean --theorem-name main_thm
```

---

## 4. Visuals, Kaiming-He Tables, Submission Levers & Clean-Room Release

```bash
# Two-layer figure/table/code-tell & compiled PDF pixel/Type-3/CVD linter
arsenal visuals audit-draft paper/main.tex --code-dir src --venue ICML
arsenal visuals lint-pdf paper/main.pdf --venue ICML

# Abstract 4-beat & 8-Score Champion diagnostic, TPMS routing rehearsal, and Rebuttal Bank
arsenal submission champion-kit paper/main.tex --venue ICML
arsenal submission routing-pack --title "..." --abstract-file abs.txt --keywords "conformal prediction,..." --venue JASA
arsenal submission compliance paper/main.tex --venue ICML --ai-assisted

# Clean-room double-blind release bundle, polyglot R/pip/Julia wrappers & 14:01 ET arXiv scrub
arsenal release clean-room --src . --out ../anonymous_bundle --scrub-tokens "AuthorName,ClusterPath"
arsenal release arxiv-prep paper/main.tex --locked-title "..." --out-clean-tex paper/main_arxiv.tex

# HPC quota doctor & 4-tier reversible storage janitor
arsenal init --apply-symlinks
arsenal doctor
arsenal storage advise --roots $SCRATCH
```
