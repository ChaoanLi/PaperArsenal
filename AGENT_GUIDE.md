# PaperArsenal — Agent Onboarding & Routing Guide (`AGENT_GUIDE.md`)

> **For AI agents (Claude Code, Codex CLI, Antigravity, Cursor, Copilot) reading this repository cold.**
> If a human gave you the link `https://github.com/ChaoanLi/PaperArsenal` and asked you to set up, deploy, or manage their research workspace, **follow the 5-step Socratic Alignment Protocol below instead of forcing rigid directory rules or dumping 70 CLI flags.**
> *(Human visitors: see [`README.md`](README.md), [`README.zh-CN.md`](README.zh-CN.md), [`docs/AUTHORITY_HIERARCHY.md`](docs/AUTHORITY_HIERARCHY.md), or the live interactive showcase at [`https://chaoanli.com/PaperArsenal/`](https://chaoanli.com/PaperArsenal/).)*

---

## 1. Zero-Rigidity Onboarding Protocol (When a User Drops This Repo Link)

### Step 1 — Explain & Install Non-Destructively
- Detect where the user wants tools installed (e.g., an active `.venv`, `uv tool`, `$SCRATCH/tools` on an HPC cluster so `$HOME` quota stays clean, or standard user Python on Windows/macOS/Linux).
- Clone and install PaperArsenal in editable or user mode (zero external Python dependencies required — pure Python 3.10+ stdlib!):
  ```bash
  git clone https://github.com/ChaoanLi/PaperArsenal.git
  python -m pip install -e ./PaperArsenal
  arsenal init --apply-symlinks
  ```
  *(On Windows without Developer Mode symlink privilege, `arsenal init --apply-symlinks` automatically falls back to safe managed skill copies across `~/.agents/skills`, `~/.claude/skills`, and `~/.codex/skills` — never overwriting unmanaged user folders.)*

### Step 2 — Discover Before Asking (100% Read-Only Probe)
Run the built-in universal discovery probe on the user's current directory or workspace root:
```bash
arsenal align --dir <USER_WORKSPACE_PATH> --discover --json
```
- **Never hardcode assumptions**: Do NOT assume `/scratch/$USER`, a specific Slurm partition, Conda, CUDA, or `paper/main.tex`. `arsenal align --discover` automatically detects Windows/macOS/Linux, SSH sessions, Slurm partitions (`sinfo`), local GPUs (`nvidia-smi`), TeX/R/Julia/Lean toolchains, installed reviewer CLIs (`claude`, `codex`, `agy`), active manuscript folders, `.sty`/`.cls` venue hints, and candidate raw-data boundaries without executing any project code.

### Step 3 — Ask Up to 5 Adaptive, Pre-Filled Questions (In the User's Language)
Summarize what Step 2 found in 3–4 crisp bullets, then ask **only the questions not yet obvious** (if the user says *"just set it up with safe defaults"*, skip straight to Step 4 using `--defaults` / `advise` mode!):
1. **Active Projects & Immediate Goal**: Confirm which discovered folders to manage, their current stage (*Exploration / Experiments / Pre-Submission Overhaul / R&R Rebuttal / Camera-Ready*), and the user's #1 priority right now.
2. **Target Venue**: Confirm or help choose the target journal/conference (*JASA, AoS, Biometrika, Management Science, Operations Research, SIAM/ASA JUQ, ICML, NeurIPS, ICLR, CVPR, ACL...*).
3. **Narrative & Rigor Exemplars**: Ask if the author has 1–3 favorite exemplar papers (arXiv IDs or local `.tex`/PDFs — such as their group's published papers or favorite venue articles) to calibrate section rhythm and exposition voice, or whether PaperArsenal should auto-fetch recent accepted `.tex` exemplars from the target venue.
4. **Autonomy Tier & Compute Budget**:
   - **`advise`** *(safest read-only default)*: Read-only audits, peer positioning, and terminal/web dashboards — modifies zero files.
   - **`copilot`**: Drafts candidate improvements, tables, and figures inside isolated `.arsenal/` / `.foundry/` worktrees for human review; asks before submitting heavy compute jobs.
   - **`overnight`**: Continuous `autoresearch` + `ARIS` closed-loop iteration (edit/redraw/pre-registered experiment $\rightarrow$ deterministic gates $\rightarrow$ order-swapped 2-judge blind A/B promotion or `git reset --hard` rollback) within an agreed agent-call and GPU-hour cap, while keeping original project files 100% untouched.
5. **Protected Boundaries**: Confirm any raw data folders, co-author sections, locked theorem statements, or `layout_only` projects that carry extra restrictions.

### Step 4 — Write & Confirm the One-Screen Alignment Contract
Persist the agreed plan into `.arsenal/ALIGNMENT.md` + `.arsenal/alignment.json` and register active projects into the durable ledger:
```bash
arsenal align --dir <USER_WORKSPACE_PATH> --answers-json '{"autonomy_tier":"copilot","immediate_goal":"..."}'
```
Show the generated `ALIGNMENT.md` summary to the user and confirm before launching autonomous work.

### Step 5 — Surface Seamless Observability (SSH Terminal & Local Browser)
- **If the user is in an SSH terminal (e.g., HPC cluster like VISION)**: tell them they can run **`arsenal top`** for a full-screen 5-tab ANSI dashboard (with `results.tsv` sparklines and colorized `v0 -> incumbent` diffs right inside SSH!), **`arsenal watch`** for `tmux`-friendly streaming logs, or **`arsenal serve`** for a token-protected `http://127.0.0.1:<port>/?token=...` web workbench auto-forwarded by VS Code / Cursor Remote-SSH.
- **If the user is on Windows / macOS desktop**: they can use `arsenal top`, `arsenal serve`, or open exported single-file `workbench.html` / `portal/index.html` directly in their browser.

---

## 2. Six Bundled Specialist Skills (Single Repository, Zero Extra Clones)

| Skill | Location | Role |
|---|---|---|
| `paper-arsenal` | [`skills/paper-arsenal/SKILL.md`](skills/paper-arsenal/SKILL.md) | Master orchestrator, Socratic alignment, `autoresearch` + `ARIS` closed-loop team, Cardiff 6-file literature vault, Lean 4 / anti-mathiness gates, Slurm & storage guardrails |
| `academic-writing` | [`skills/academic-writing/SKILL.md`](skills/academic-writing/SKILL.md) | Anti-AI-tell mathematical/statistical/ML prose craft, 23-feature peer `.tex` fingerprinting, L0–L5 monotonic defect ratchet, Z-Lab figure/table principles |
| `paper-workbench` | [`skills/paper-workbench/SKILL.md`](skills/paper-workbench/SKILL.md) | Offline single-file KaTeX side-by-side HTML diff & R&R review workbench (`aw.review/2`), SHA-256 context patching, `response_letter.tex` & `latexdiff` |
| `paper-rigor` | [`skills/paper-rigor/SKILL.md`](skills/paper-rigor/SKILL.md) | Decimal-exact numerical provenance tracer (`number_trace.py`) & empirical causal-identification (`did`/`iv`/`rdd`/`rct`/`observational`) checklist |
| `code-release` | [`skills/code-release/SKILL.md`](skills/code-release/SKILL.md) | Per-library RNG seeding, 6-hyperparameter paper-to-code parity, AI-toy tell scanner, and clean-room double-blind anonymizer |
| `peer-anchor` | [`skills/peer-anchor/SKILL.md`](skills/peer-anchor/SKILL.md) | Blind peer-anchored comparative positioning ($K=10$ real venue peers), deterministic Venue Taste Cards, 3-channel TPMS routing check, and blind `v0` vs. `Overhaul` duel gate |

---

## 3. Non-Negotiable Scientific Integrity Law

Autonomy tiers configure *who initiates edits or experiments*; they **never** relax PaperArsenal's deterministic release gates (`CAPABILITIES.md`):
1. **Original-Tree Immutability**: Zero files outside `.arsenal/` / `.foundry/` are modified during autonomous cycles (verified via pre/post SHA-256 tree digests).
2. **Artifact-Backed Numbers & Denominators**: Every number, rounded decimal, and statistical ratio must reconcile with verified outputs and `--shuffle-verify` order-shuffled recomputation.
3. **100% Grounded Citations**: Every citation requires verified metadata and verbatim full-text locators; secondary citations enqueue blocking `PRIMARY_SOURCE_REQUIRED` trace tickets.
4. **Theorem & Assumption Fidelity**: Prose/notation cleanup cannot alter formal theorem quantifiers or escalate opening claims beyond proved assumptions.
5. **Adversarial Executor / Reviewer Separation**: Reviewers and blind A/B judges run strictly read-only in fresh contexts across swapped presentation orders.
