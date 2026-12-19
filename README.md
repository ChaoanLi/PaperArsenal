# research-foundry (`foundry`)

[![CI](https://github.com/ChaoanLi/research-foundry/actions/workflows/ci.yml/badge.svg)](https://github.com/ChaoanLi/research-foundry/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

[简体中文说明](README.zh-CN.md) · [CI-Verified Capabilities (`CAPABILITIES.md`)](CAPABILITIES.md) · [Agent Protocol (`AGENTS.md`)](AGENTS.md) · [Supervisor Playbook](handbook/SUPERVISOR_PLAYBOOK.md) · [Lifecycle Overhaul Playbook](docs/LIFECYCLE_OVERHAUL_PLAYBOOK.md) · [L0–L5 Layered Ratchet](docs/LAYERED_WRITING_CONSTRAINTS.md) · [Design & References](docs/DESIGN_PLAYBOOK_AND_REFERENCES.md) · [HPC Deployment](docs/HPC_DEPLOYMENT.md)

`research-foundry` (`foundry` CLI & interactive terminal console) is an all-in-one **autonomous research, 3-vendor blind verification, and manuscript acceptance engine** for statistics, machine learning, operations research, NLP, computer vision, and formal mathematics.

**All 6 skills are physically built in** (`research-foundry`, `academic-writing`, `paper-workbench`, `paper-rigor`, `code-release`, and `peer-anchor` — zero external sibling clones required, zero mandatory third-party Python dependencies). Run **`foundry`** directly in your terminal to chat in plain Chinese or English with a persistent SQLite **10-Point Per-Project Master Checklist** that orchestrates `Carbon`, `Astra 6.3` (`codex`), and `Opus 5.5` (`claude`), submits/monitors Slurm experiments, calibrates against real target-venue `.tex` sources, reorganizes sections & supplements, simplifies dense math notation without touching theorem truth, and compiles offline HTML comparison portals — **without ever mutating your original manuscript repositories**.

---

## Why `research-foundry` Exists: Solving Two Classic AI-Research Failure Modes

1. **No Long-Horizon Amnesia or Silent Task-Skipping (`foundry beads` & `foundry run`)**
   - Combines Anthropic's immutable contract pattern, `Beads`-style SQLite+JSONL dependency DAGs, and wave-scoped `ExecPlans`. Every atomic **Work Bead** starts fresh with a cold-start brief; workers cannot delete contract items or mark their own work done—an independent verifier checks artifacts and hashes evidence.
2. **No Goodhart's Law or Over-Defensive "Gate-Gaming" Prose (`foundry.agents.editorial` & `foundry.canon`)**
   - **Hard Binary Gates are limited strictly to 6 factual integrity invariants** (code-to-paper number provenance, one-shot sealed holdout, verbatim full-text citation support, non-vacuous math / Lean 4 `sorryAx`-free axioms, clean Type-42 vector PDF compilation, and zero double-blind/secret leaks).
   - **Six-Layer (`L0`–`L5`) Monotonic Ratchet & Two-Sided Envelopes (`foundry ratchet` & [`docs/LAYERED_WRITING_CONSTRAINTS.md`](docs/LAYERED_WRITING_CONSTRAINTS.md))**: Modeled after LLVM `PreservedAnalyses` and `betterer` defect ratchets, every manuscript edit executes at an explicit layer (`L0` Contract $\rightarrow$ `L1` Evidence/Claims $\rightarrow$ `L2` C-C-C Spine $\rightarrow$ `L3` Math/Notation Hygiene $\rightarrow$ `L4` Prose/Figures/Citations $\rightarrow$ `L5` Legal Page Squeeze & Preflight). Edits at layer $k$ must preserve all frozen invariants in layers $< k$ (stored in `.foundry/ratchet.sqlite`, strictly outside Overleaf `paper/`), stay inside two-sided `[Floor, Ceiling]` tension envelopes (preventing both over-steering and defensive disclaimer diffusion), and pass `A -> B -> A` oscillation checks.

---

## Architecture & Seven-Stage Research Pipeline

1. **Stage 0–1 · Topic, Funding, Collaborator & Kill-Test Radar (`foundry pitch`)**
   - Queries OpenAlex citation velocity, NSF Awards v1, and NIH RePORTER v2; extracts explicit Future-Work hooks from collaborator papers; audits candidate titles against AI-cliché blacklists and Oral trends; runs a **1-Page Reduction Kill Test** before burning GPU hours.
2. **Four Entry Workflows & Conflict-Free 4-View Workspace (`new` · `adopt` · `retarget` · `revise`)**
   - **4-View Separation**: hidden `.foundry/` machine state (blocks `*PLAN*.md`/`*NOTES*.md` clutter on `main`), `<20 MB` Overleaf-clean `paper/` (`sections/` human prose vs `generated/numbers.tex` machine macros + sidecar provenance), `experiments/`, and `deliveries/`.
   - Supports greenfield discovery (`new`), unfinished draft completion (`adopt` with read-only snapshot, orphan-number & paper-vs-code hyperparameter drift check), venue switching (`retarget`), and AE/Referee R&R (`revise` ranking `Editor > AE > Multi-Referee Consensus > Single Referee`, conflict escalation, and Response-Letter Promise Ledger).
3. **Stage 2–4 · Slurm Tournaments, 3-Vendor Blind Court & Lean 4 Formal Checks (`run` · `formal`)**
   - Enforces Karpathy's 4-point baseline bug-elimination gate, Playbook A (`>3.5x` paired SE breakdown `n>=5` + out-of-sample boundary prediction), and Playbook B (error-slice concentration + 2×2 anti-A+B-patchwork gate), tracking total portfolio trials `M`.
   - Materializes a prose-blind Phase-1 sandbox (zero `.git` or `paper/*.tex`) for technical/math auditing before permitting a single final evaluation on the immutable sealed holdout; verifies theorem bounds safely via AST (zero `eval()`) and checks Lean 4 `#print axioms` against `sorryAx`.
4. **Stage 5a · 100% Full-Text Citation Vault & `.bib` Compiler (`foundry cite`)**
   - Acquires arXiv e-print TeX tarballs/gzipped sources and OpenAlex/Unpaywall OA PDFs into a SHA-256 deduplicated `vault/` (routing paywalled items to `rf-inbox` as `FULLTEXT_REQUIRED`, never guessing from abstracts); folds PDF ligatures (`ﬁ`->`fi`) and heals line-break hyphens to verify $\le 40$-word verbatim quotes; invalidates stale quotes on `rebiber`-style arXiv-to-published upgrades; syncs notes to Zotero; reverse-scans lockfiles for missing software citations.
5. **Stage 5b · Two-Layer Master Figures, Kaiming-He Table Compiler & Pixel/CVD Linter (`table-compile` · `fig-lint`)**
   - Compiles JSON/CSV results into Kaiming-He `booktabs` LaTeX tables (matched-budget Panel A with seeded paired-bootstrap CI co-bolding + honest boundary columns, `black!65` Oracle Panel B, `gray!12` default ablation row, zero `\resizebox`, `*OR*` tables-at-end support).
   - Emits `tueplots`/Okabe-Ito 1:1 column-width Matplotlib styles and inspects compiled PDFs for Type-3 fonts, CTM-scaled `<7.5pt` text, bounding-box label collisions, ink density, CIE $\Delta L^* \ge 15$ grayscale contrast, and Machado (2009) protanopia/deuteranopia separation.
6. **Stage 5c–6 · Acceptance Levers, Clean-Room Release & Anti-Cognitive-Debt PI Briefing (`submission` · `brief` · `ui`)**
   - Venue-versioned Pre-Staged Rebuttal Bank (`CVPR` 1-page appendix inoculation vs `ICML/JASA` warm checkpoints), double-blind self-citation cluster detector, Cover Letter drafter, `verbatim`-safe `arxiv-latex-cleaner` + `14:01 ET` checklist, polyglot wrappers (`R/Rcpp`, `Python+Gradio`, `Julia JuMP`), `release.toml` clean-room exporter + Nerfies `gh-pages` generator.
   - Delivers a 5-section offline interactive **`briefing.html`** ("Student Teaching the PI": verification scorecard, assumption-toggle blackboard, honest weakest-point & `M`-trial graveyard + editorial disagreement log, 5 referee ambush Q&As, $\le 3$ PI decisions), 15-minute **`chalk_talk.md`**, and a reactive **`marimo` + file-store `MLflow` Mission Control (`foundry ui`)**.
7. **Cluster Infrastructure Layer · HPC Quota Protection, Slurm Guardrails & 4-Tier Storage Janitor (`init` · `doctor` · `slurm-plan` · `storage`)**
   - Protects tight `$HOME` quotas (`10 GB / 10,000` files) via `env.sh` cache redirection to `$SCRATCH` and rotated `$HOME` SQLite backups; chunks Slurm arrays with 20% `MaxSubmitJobs` headroom, Pyxis/Enroot `.sqfs` mounts, node-local `$TMPDIR` staging, and `48h` `USR1` auto-requeue; catalogs messy legacy folders via virtual symlinks and generates `fsync`-journaled 4-tier cleanup & single-file `.sqfs`/`.tar.zst` inode-deflation plans accelerated by Lustre `lfs find --lazy` and `rmlint`.

---

## `30s / 3m / 30m` Quick Start & Stage Router

```bash
git clone https://github.com/ChaoanLi/research-foundry.git && cd research-foundry && python -m pip install -e .
# Optional on HPC / local workstations: link all 6 bundled skills into ~/.agents, ~/.claude, and ~/.codex in one shot
foundry init --apply-symlinks

# [Interactive PI Terminal Console] Run bare `foundry` (or `foundry chat`) — talk in Chinese/English, zero context amnesia!
foundry
# Inside the console (`v2.0.0` `autoresearch` + `ARIS` Autonomous Research Team):
#   /register /path/to/stats-repo --venue JASA --design auto
#   /register /path/to/camera-ready-repo --venue ICML --scope layout_only
#   /peers stats-repo
#   /backlog stats-repo                                 # inspect EV-ranked backlog & self-healing HOLD tickets
#   /loop all --cycles 20                               # foreground loop: edit/redraw/experiment -> blind A/B keep or git reset
#   /diff stats-repo                                    # inspect exact v0 -> promoted incumbent unified diff
#   /daemon start --cycles 100 --max-calls 300          # detached SSH-safe continuous loop across all projects!
#   /portal                                             # offline Multi-Project Reading & Comparison Portal HTML

# [30 seconds] One-command 6-skill harmonization (all bundled in-box -> `.foundry/reports/workbench.html`)
foundry harmonize --project-dir ./my-paper-repo --venue ICML --draft
# Add --draft to defer AI disclosure to the author. Remove it and keep --ai-assisted at final review.
# Use --design observational for archival studies and --peers-dir for matched peer TeX sources.
# DRAFT_PASS covers local required checks only. Inspect peer coverage and online DOI status separately.

# [3 minutes] Macro-Structure, <=5-entry Supplement Proof Navigator & Math-Diet Cognitive-Load Check
foundry craft structure ./my-paper-repo/paper/main.tex --supplement ./my-paper-repo/paper/supplement.tex --venue jasa --out-navigator ./navigator.tex
foundry craft math-diet ./my-paper-repo/paper/main.tex
foundry craft preserve-theorems ./before.tex ./after.tex

# [30 minutes] Full Cardiff 6-file Evidence Matrix + Lean/Anti-Mathiness + Kaiming-He Table 1 + Clean-Room Release & PI Briefing
foundry lit init-protocol --project-dir . --question "Finite-sample conformal risk control under covariate shift" --design theoretical
foundry cite fetch --key lei2018 --arxiv 1604.04173
foundry formal check-bound --expr "4 * sqrt((p * log(2/delta)) / n)" --params-json '{"n":2000,"p":15,"delta":0.05}'
foundry formal anti-mathiness paper/main.tex
foundry table-compile ./results/table1_spec.json --venue jasa
foundry fig-lint --venue jasa --tex paper/main.tex --palette "#0072B2" "#D55E00" "#64748B"
foundry submission preflight paper/main.tex --venue ICML --ai-assisted
foundry brief --spec-json deliveries/spec.json --out-dir deliveries/final
```

| Research Stage | What It Solves | Command |
|---|---|---|
| **0–1 · Pitch & Kill Test** | OpenAlex + NSF/NIH velocity, Oral title IQR, algebraic-collapse **1-Page Kill Test** + 5D axes | `foundry pitch` |
| **2 · PhD Evidence Matrix** | Cardiff 6-file protocol, blocking `PRIMARY_SOURCE_REQUIRED` trace queue, scope-vs-gap guard, cold paragraph audit, persistent `litdb.sqlite` | `foundry lit` · `foundry cite` |
| **3–4 · Math & Blind Court** | 3-vendor prose-blind verification, one-shot sealed holdout, Lean 4 `@[megatheorem]` + LaTeX-to-Lean alignment, 6-trap Anti-Mathiness | `foundry run` · `foundry formal` |
| **5 · Tables, Figures & Craft** | Paired-seed `Reported` vs `Re-run` Table 1 + honest boundary column, Peer Figure-1 trends, PyMuPDF Type-3/overlap/CVD linter, L0–L5 Ratchet | `foundry table-compile` · `foundry fig-lint` · `foundry ratchet` |
| **6 · Lifecycle & Submission** | Archive-first 5-mode overhauls, blind `v0` duel gate, manuscript-aware Rebuttal Bank, COI nominations, single-core `R`/`Gradio`/`JuMP` wrappers, `14:01 ET` arXiv scrub, `workbench.html` | `foundry archive` · `foundry lifecycle` · `foundry submission` · `foundry harmonize` |
| **7 · PI Briefing & HPC** | 5-section `briefing.html`, `marimo` Mission Control, `$HOME` quota guard, FairShare/`USR1` Slurm arrays, 4-tier storage janitor | `foundry brief` · `foundry ui` · `foundry init` · `foundry doctor` · `foundry storage` |

## License

MIT License. See [LICENSE](LICENSE).
