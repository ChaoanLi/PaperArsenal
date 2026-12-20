<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/hero-light.svg">
  <img alt="PaperArsenal — LaTeX manuscript verification, peer calibration, and SSH research workflow" src="docs/assets/hero-light.svg" width="100%">
</picture>

<br/>

**[Online `.tex` Checker](https://chaoanli.com/PaperArsenal/)** · **[Agent Guide (`AGENT_GUIDE.md`)](AGENT_GUIDE.md)** · **[CLI Reference](docs/CLI_REFERENCE.md)** · **[Verified Capabilities](CAPABILITIES.md)** · **[简体中文 (`README.zh-CN.md`)](README.zh-CN.md)**

[![CI](https://github.com/ChaoanLi/PaperArsenal/actions/workflows/ci.yml/badge.svg)](https://github.com/ChaoanLi/PaperArsenal/actions/workflows/ci.yml)

</div>

---

**PaperArsenal** is a zero-dependency Python & Markdown research toolkit for checking, revising, and tracking **mathematics, statistics, optimization, and machine learning** manuscripts across **Windows, macOS, Linux, and Slurm HPC clusters**.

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

# Lock v0 baseline and track readiness %, Est. P(Accept) climb & v0 -> v1 -> v2 milestones
arsenal register
arsenal progress
arsenal top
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
| `arsenal progress` / `arsenal history` | Concise Executive Digest | Completion bar (`0–100%`), concrete remaining steps to submission, `P(Accept)` curve, and clean `v0 → v1 → v2` changelog (auto-collapsing reverted trials) |
| `arsenal top` | 5-Tab SSH Terminal TUI | Keyboard navigation (`[1–5]` tabs, `[j/k]` projects, `[l]` language toggle, `[q]` quit) — works natively in bare SSH, `tmux`, and Windows PowerShell |
| `arsenal serve` | Token-Protected Web UI | Binds `127.0.0.1:<user-port>/?token=<192-bit-secret>` (auto-forwarded in VS Code / Cursor Remote-SSH; isolated from other users on shared login nodes) |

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
