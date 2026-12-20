# PaperArsenal Architecture, Ten-Pillar Framework & Mature Solutions Matrix

This document records the complete first-principles architecture of **PaperArsenal**, the separation between hard factual integrity gates and comparative scholarly taste, and the **3 to 5 battle-tested human textbooks, guides, papers, and open-source repositories** integrated into every stage of the research lifecycle.

---

## 1. Two Meta-Architectural Laws

1. **Externalized State & Fresh-Context Work Waves (Defeating Long-Horizon Amnesia & Task-Skipping)**
   - Long-horizon research sessions routinely degrade after context compaction if state lives only in chat history.
   - Modeled on Anthropic's *Effective Harnesses for Long-Running Agents*, Steve Yegge's [`beads`](https://github.com/steveyegge/beads), OpenAI *ExecPlans*, [`karpathy/autoresearch`](https://github.com/karpathy/autoresearch) (`results.tsv` + Git worktree keep/reset), and [`wanshuiyin/Auto-claude-code-research-in-sleep`](https://github.com/wanshuiyin/auto-claude-code-research-in-sleep) (`ARIS` `REVIEW_STATE.json`), PaperArsenal persists all obligations, weaknesses (`W1..Wk`), checklists (`C0..C9`), and trial commits in SQLite + JSONL + Git outside `paper/`.

2. **Mechanical Factual Gates vs. Comparative Exemplar Taste (Defeating Goodhart's Law & Defensive Slop)**
   - **Hard Binary Gates apply strictly to factual and mechanical truth**: exact `Decimal` number provenance, order-shuffled independent recomputation (`--shuffle-verify`), verbatim full-text citation quotes + locators, non-vacuous theorem bounds, Lean 4 `#print axioms` verification, compiled PDF Type-3 font / collision hygiene, and zero double-blind or secret leaks.
   - **Scholarly taste, prose flow, notation density, figure composition, and framing are NEVER forced through rigid regex quotas** (which push LLMs into defensive disclaimers and awkward circumlocutions). Instead, PaperArsenal uses **empirical matched-peer `.tex` distributions ($K=5..10$ accepted target-venue sources)**, **two-sided `[Floor, Ceiling]` envelopes**, **capped critic budgets ($\le 3$ high-leverage issues per pass)**, and a **Terence Tao / Princeton Z-Lab Subtraction Pass**.

---

## 2. Ten-Pillar Research Framework (`3–5 Mature Solutions Per Detail`)

### Pillar 1 — Research Taste, Problem Discovery & 1-Page Reduction Kill-Test

| Detail | Mature Guides, Papers & Open-Source Ecosystems (3–5) | PaperArsenal Module & CLI |
|---|---|---|
| **Selecting consequential problems** | • Richard Hamming (*You and Your Research*)<br>• Uri Alon (2009, *Mol. Cell*, *"How to Choose a Good Scientific Problem"*)<br>• John Schulman (*An Opinionated Guide to ML Research*)<br>• [`HKUSTDial/Supervisor-Skills`](https://github.com/HKUSTDial/Supervisor-Skills) | `foundry.radar.pitch` · `arsenal pitch` |
| **Stress-testing high-citation under-replicated baselines** | • [`ScientistTwo`](https://scientist-two.github.io/) (baseline reproduction before scaling)<br>• OpenAlex REST API + NSF Awards v1 / NIH RePORTER v2<br>• NeurIPS Reproducibility Checklist<br>• Andrej Karpathy (*A Recipe for Training Neural Networks*) | `foundry.radar.pitch` · `arsenal pitch --online` |
| **Pre-compute 1-Page Reduction Kill-Test** | • Zachary Lipton & Jacob Steinhardt (2018, *"Troubling Trends in ML Scholarship"*)<br>• Imre Lakatos (*Proofs and Refutations*)<br>• [`HKUSTDial/Supervisor-Skills`](https://github.com/HKUSTDial/Supervisor-Skills) (5D novelty axes)<br>• [`wanshuiyin/ARIS`](https://github.com/wanshuiyin/auto-claude-code-research-in-sleep) | `foundry.radar.pitch::evaluate_reduction_kill_test` (`P-07`) |
| **Privacy-bounded practitioner pain-point signals** | • [`Panniantong/Agent-Reach`](https://github.com/Panniantong/Agent-Reach)<br>• OpenAlex & Crossref REST APIs<br>• [`stanford-oval/storm`](https://github.com/stanford-oval/storm) | `foundry.radar.pitch::probe_community_pain_points` (off by default; blocks $>6$-word draft leaks) |

### Pillar 2 — Reproducible Literature Protocol, 100% Full-Text Vault & Persistent PhD Library

| Detail | Mature Guides, Papers & Open-Source Ecosystems (3–5) | PaperArsenal Module & CLI |
|---|---|---|
| **Scope-locked search protocol & bounded query tracks** | • PRISMA 2020 Statement & Cochrane Handbook (Ch. 4–5)<br>• Cardiff 6-File Reproducible Evidence Workflow (`protocol.md`, `search_log.csv`, `evidence_matrix`, `contradictions.md`, `audit_log.md`)<br>• [`google-gemini/demolab` (`skills/deep-research`)](https://github.com/google-gemini/demolab/tree/main/skills/deep-research) | `foundry.scholar.evidence_matrix` · `arsenal lit init-protocol`, `arsenal lit log-search` (`P-25`) |
| **Full-text PDF/TeX vault & primary-source trace queue** | • Zotero 7 + [Better BibTeX](https://retorque.re/zotero-better-bibtex/) + [`pyzotero`](https://github.com/urschrei/pyzotero)<br>• [`Future-House/paper-qa`](https://github.com/Future-House/paper-qa) (`PaperQA2`) & [`grobidOrg/grobid`](https://github.com/grobidOrg/grobid)<br>• PyMuPDF (`fitz`) de-hyphenation & NFKC ligature normalization | `foundry.scholar.vault` & `evidence_matrix` · `arsenal cite fetch`, `arsenal cite verify-quote`, `arsenal lit resolve-trace` (`P-16`) |
| **Epistemological Scope-vs-Field-Gap guard & Cold Auditor** | • Codex 25-Minute Related-Work Workflow & Cross-Project `litdb.sqlite`<br>• PRISMA Heterogeneity & Contradiction Tracking<br>• Cold-Session Zero-History Paragraph Verification | `foundry.scholar.evidence_matrix` · `arsenal lit check-gap`, `arsenal lit cold-audit` (`P-25`) |
| **Venue `.bib` compilation, antique filter & reverse dependency scan** | • [`yuchenlin/rebiber`](https://github.com/yuchenlin/rebiber) (published replacement + stale-locator invalidation)<br>• [`FlamingTempura/bibtex-tidy`](https://github.com/FlamingTempura/bibtex-tidy)<br>• FORCE11 Software Citation Principles & [`CITATION.cff`](https://citation-file-format.github.io/) | `foundry.scholar.citations` · `arsenal cite audit-bib`, `arsenal cite verify-doi`, `arsenal cite compile-bib` (`P-17`, `P-18`) |

### Pillar 3 — Formal Mathematics, Lean 4 Verification & Anti-Mathiness

| Detail | Mature Guides, Papers & Open-Source Ecosystems (3–5) | PaperArsenal Module & CLI |
|---|---|---|
| **LaTeX-to-Lean 4 blueprint scaffolding & `@[megatheorem]` axioms** | • Patrick Massot [`leanblueprint`](https://github.com/PatrickMassot/leanblueprint) (`\lean`, `\uses`, `\leanok`)<br>• Google DeepMind [`formal-papers`](https://github.com/google-deepmind/formal-papers) (`@[megatheorem]` prerequisite isolation)<br>• [`leanprover-community/mathlib4`](https://github.com/leanprover-community/mathlib4) & [`LeanProject`](https://github.com/leanprover-community/LeanProject)<br>• [`hanwenzhu/LeanArchitect`](https://github.com/hanwenzhu/LeanArchitect) | `foundry.formal.lean_bridge` · `arsenal formal scaffold`, `arsenal formal check-lean` (`P-06`, `P-37`) |
| **LaTeX-vs-Lean quantifier/hypothesis parity & `#print axioms`** | • Lean 4 Reference Manual (`#print axioms`, `sorryAx` & `trustCompiler` checks)<br>• DeepMind `formal-papers` human-model statement audit<br>• CTAN [`thmtools`](https://ctan.org/pkg/thmtools) (`restatable` main-vs-appendix parity `AW804`) | `foundry.formal.lean_bridge::verify_latex_to_lean_statement_alignment` · `arsenal formal check-alignment`, `arsenal check` (`P-06`) |
| **Non-vacuous numerical bounds & 6-Trap Anti-Mathiness** | • Paul Romer / Lipton & Steinhardt (*Mathiness* & pseudo-rigor taxonomy)<br>• Nicholas J. Higham (2020, *Handbook of Writing for the Mathematical Sciences*, SIAM)<br>• Paul R. Halmos (*How to Write Mathematics*) & Knuth–Larrabee–Roberts (*Mathematical Writing*) | `foundry.formal.lean_bridge::evaluate_bound_non_vacuous` & `audit_anti_mathiness_suite` · `arsenal formal check-bound`, `arsenal formal anti-mathiness` (`P-20`) |

### Pillar 4 — Empirical Identification, Statistical Simulation & Numerical Provenance

| Detail | Mature Guides, Papers & Open-Source Ecosystems (3–5) | PaperArsenal Module & CLI |
|---|---|---|
| **Causal & empirical identification checklists** | • [`brycewang-stanford/Auto-Empirical-Research-Skills`](https://github.com/brycewang-stanford/Auto-Empirical-Research-Skills) (Stanford REAP / StatsPAI)<br>• AEA Data and Code Availability Policy<br>• Angrist & Pischke / Cunningham (*Causal Inference: The Mixtape* — DID, IV, RDD, RCT) | `skills/paper-rigor` · `arsenal check --design did|iv|rdd|rct|observational` |
| **Monte Carlo simulation design & uncertainty reporting** | • Tim P. Morris et al. (2019, *Statistics in Medicine*, ADEMP simulation framework)<br>• Janez Demšar (2006, *JMLR*) & Rishabh Agarwal et al. (2021, [`google-research/rliable`](https://github.com/google-research/rliable))<br>• Cynthia Dwork et al. (2015, *Science*, *The Reusable Holdout*) | `foundry.visuals.tables` & `foundry.autopilot.engine` (`--shuffle-verify`, paired bootstrap CI) |
| **Exact `Decimal` prose-to-artifact number tracing** | • [`ScientistTwo`](https://scientist-two.github.io/) artifact-level audit<br>• [`mlflow/mlflow`](https://github.com/mlflow/mlflow) file-store metric tracking<br>• JASA Associate Editor for Reproducibility (AER) checklist | `skills/paper-rigor/scripts/number_trace.py` & `foundry.autopilot.engine` (`P-30`, `P-31`) |

### Pillar 5 — Mathematical Exposition & Empirical Matched-Peer `.tex` Calibration

| Detail | Mature Guides, Papers & Open-Source Ecosystems (3–5) | PaperArsenal Module & CLI |
|---|---|---|
| **Mathematical & statistical prose clarity** | • Terence Tao (*Advice on Writing Papers*)<br>• Princeton Zhuang Liu Lab [`zlab-princeton-internal/writing-guide`](https://github.com/zlab-princeton-internal/writing-guide)<br>• George Gopen & Judith Swan (1990, *The Science of Scientific Writing*)<br>• Simon Peyton Jones (*How to Write a Great Research Paper*) & Scott Aaronson | `skills/academic-writing` & `foundry.canon.knowledge_packs` · `arsenal canon`, `arsenal check` |
| **Empirical $K=5..10$ accepted peer `.tex` section calibration** | • arXiv e-Print `.tex` source corpus (`00README` / multi-file virtual flattener)<br>• Brett Mensh & Konrad Kording (2017, *PLOS Comput. Biol.*, Context-Content-Conclusion)<br>• Ken Hyland (1998, *Hedging in Scientific Research Articles*) | `foundry.canon.tex_fingerprint` · `arsenal calibrate-tex` (`P-27`, `P-28`) |
| **Macro-structure consolidation & Math-Diet cognitive load** | • Steven Kleiman & Glenn Tesler (MIT *Writing a Math Phase Two Paper*)<br>• Nicholas Higham (SIAM, 3rd ed.)<br>• [`ChkTeX`](https://www.nongnu.org/chktex/), [`TeXtidote`](https://github.com/sylvainhalle/textidote), & [`Vale`](https://github.com/errata-ai/vale) | `foundry.craft.structure_and_math` · `arsenal craft structure`, `arsenal craft math-diet` (`P-27`, `P-28`) |

### Pillar 6 — Two-Layer Master Figures, `booktabs` Tables & PDF/CVD Inspection

| Detail | Mature Guides, Papers & Open-Source Ecosystems (3–5) | PaperArsenal Module & CLI |
|---|---|---|
| **Self-contained captions, Figure 1 & chart selection** | • Princeton Zhuang Liu Lab [`zlab-princeton-internal/figure-guide`](https://github.com/zlab-princeton-internal/figure-guide)<br>• Claus O. Wilke (*Fundamentals of Data Visualization*)<br>• Nicolas P. Rougier et al. (2014, *Ten Simple Rules for Better Figures*)<br>• Jean-luc Doumont (*Trees, Maps, and Theorems*) | `foundry.visuals.fig_lint` · `arsenal fig-lint --recommend-chart`, `extract_peer_figure1_trends` (`P-05`, `P-22`) |
| **Kaiming-He `booktabs` + `siunitx` benchmark & ablation tables** | • Kaiming He (MAE / ResNet LaTeX table grammar: fair budget panel vs `black!65` Oracle panel, `gray!12` default setting, zero `\resizebox`)<br>• Simon Fear ([`booktabs`](https://ctan.org/pkg/booktabs)) & Joseph Wright ([`siunitx`](https://ctan.org/pkg/siunitx))<br>• Paired-seed `Reported` vs `Re-run` + honest boundary regime | `foundry.visuals.tables` · `arsenal table-compile` (`P-09`, `P-21`) |
| **Vector PDF Type-3 font, collision & Okabe-Ito CVD linting** | • Bang Wong (2011, *Nature Methods*, Okabe-Ito colorblind-safe palette)<br>• Gustavo Machado et al. (2009, *IEEE TVCG* CVD matrices) & W3C WCAG Contrast<br>• [`pnkraemer/tueplots`](https://github.com/pnkraemer/tueplots) & [`garrettj403/SciencePlots`](https://github.com/garrettj403/SciencePlots)<br>• PyMuPDF (`fitz`) glyph bbox & `pdf.fonttype = 42` inspector | `foundry.visuals.fig_lint::lint_compiled_pdf` · `arsenal fig-lint --pdf`, `arsenal fig-lint --emit-style` (`P-22`) |

### Pillar 7 — Five-Mode Lifecycle, Archive-First Overhaul & HTML R&R Workbench

| Detail | Mature Guides, Papers & Open-Source Ecosystems (3–5) | PaperArsenal Module & CLI |
|---|---|---|
| **Archive-first zero-sunk-cost tear-down & Reverse Outlining** | • Wendy Laura Belcher (2019, *Writing Your Journal Article in Twelve Weeks*)<br>• Rachael Cayley (*Explorations of Style: Reverse Outlines*)<br>• George M. Whitesides (2004, *Adv. Mater.*, *"Writing a Paper"*)<br>• Kayvon Fatahalian & Fredo Durand | `foundry.archive.manager` & `foundry.lifecycle.engine` · `arsenal archive`, `arsenal lifecycle reverse-outline` |
| **Journal R&R obligation ledger, Champion Ledger & `latexdiff`** | • William Stafford Noble (2017, *PLOS Comput. Biol.*, *Ten Simple Rules for Writing a Response to Reviewers*)<br>• CTAN [`latexdiff`](https://ctan.org/pkg/latexdiff) (`--math-markup=whole`)<br>• Interactive KaTeX side-by-side HTML diff (`workbench.html`) | `skills/paper-workbench` & `foundry.lifecycle.engine` · `arsenal revise`, `arsenal lifecycle crosswalk` (`P-24`) |
| **`L0–L5` Monotonic Non-Regression Ratchet** | • LLVM New Pass Manager (`PreservedAnalyses`)<br>• Andreas Zeller (2002, *Delta Debugging*)<br>• [`phenomnomnominal/betterer`](https://github.com/phenomnomnominal/betterer) componentwise ratchet | `foundry.ratchet.monitor` · `arsenal ratchet` ([`LAYERED_WRITING_CONSTRAINTS.md`](LAYERED_WRITING_CONSTRAINTS.md)) |

### Pillar 8 — First-Principles Submission Levers & Peer-Anchored `P(Accept)`

| Detail | Mature Guides, Papers & Open-Source Ecosystems (3–5) | PaperArsenal Module & CLI |
|---|---|---|
| **Blind peer-anchored comparative ranking & `P(Accept)`** | • [`mikutyan4/P-Accept`](https://github.com/mikutyan4/P-Accept) (calibrated peer-anchored acceptance positioning)<br>• Bradley-Terry / Borda comparative ranking & held-out probability calibration<br>• Bundled `peer-anchor` 22-venue Taste Cards (ICML, NeurIPS, ICLR, ACL, JASA, AoS, Biometrika, MS, OR, JUQ, NSF/NIH) | `skills/peer-anchor` & `foundry.progress` · `arsenal progress`, `arsenal top` (`P-39`) |
| **Reviewer/AE routing, Champion hooks & Pre-Staged Rebuttal Bank** | • Laurent Charlin & Richard Zemel (2013, *TPMS*) & [`openreview/openreview-expertise`](https://github.com/openreview/openreview-expertise)<br>• Arman Cohan et al. (2020, *SPECTER*)<br>• Official ICML / NeurIPS / CVPR / JASA / Management Science author guidelines | `foundry.submission.levers` · `arsenal submission diagnose-paper`, `nominations`, `rebuttal-bank` (`P-02`, `P-08`, `P-10`, `P-11`) |
| **Desk-reject layout preflight & `14:01 ET` arXiv timing** | • [`zch6a/submit-check`](https://github.com/zch6a/submit-check) (negative `\vspace` / `\baselinestretch` / geometry squeeze detection)<br>• Asif-ul Haque & Paul Ginsparg (2009, positional visibility in arXiv mailings)<br>• Official arXiv TeX & announcement schedule docs | `foundry.submission.compliance` & `release` · `arsenal submission preflight`, `clean-arxiv` (`P-13`, `P-14`) |

### Pillar 9 — Git, Overleaf Dual-View Hygiene, Polyglot Wrappers & Clean-Room Release

| Detail | Mature Guides, Papers & Open-Source Ecosystems (3–5) | PaperArsenal Module & CLI |
|---|---|---|
| **Daily Git hygiene, `$SCRATCH` backup & `<20 MB` Overleaf sync** | • [Overleaf Git & GitHub Synchronization Docs](https://docs.overleaf.com/integrations-and-add-ons/git-integration-and-github-synchronization/git-integration)<br>• [`google-research/arxiv-latex-cleaner`](https://github.com/google-research/arxiv-latex-cleaner)<br>• Git `worktree`, `bundle`, and `.git/info/exclude` dual human/AI view isolation | `foundry.submission.git_workflow` · `arsenal git status`, `init-ignore`, `sync-overleaf`, `promote` (`P-38`) |
| **Research code hygiene & single-core polyglot wrappers** | • Patrick Mineault ([*The Good Research Code Handbook*](https://goodresearch.dev/))<br>• Papers with Code / NeurIPS ML Code Completeness Checklist<br>• Hadley Wickham (*R Packages*, 2nd ed. / JASA AER), [`astral-sh/uv`](https://github.com/astral-sh/uv), Julia [`JuMP`](https://jump.dev/), [`gradio-app/gradio`](https://github.com/gradio-app/gradio) | `skills/code-release` & `foundry.submission.release` · `arsenal submission scaffold-wrapper`, `check-reuse` (`P-12`, `P-15`, `P-23`) |
| **Double-blind clean-room export & academic project page** | • AEA & Management Science Replication Package Guidelines<br>• GitHub Secret Scanning & PDF XMP/`/Author` scrubber<br>• [`nerfies/nerfies.github.io`](https://github.com/nerfies/nerfies.github.io) / [`Academic-project-page-template`](https://github.com/eliahuhorwitz/Academic-project-page-template) | `foundry.submission.release::export_clean_room_release` · `arsenal submission export-release` (`P-13b`) |

### Pillar 10 — Autonomous Execution, HPC Safety, SSH Observability & PI Briefing

| Detail | Mature Guides, Papers & Open-Source Ecosystems (3–5) | PaperArsenal Module & CLI |
|---|---|---|
| **Git-backed autonomous loop & cross-vendor blind review** | • [`karpathy/autoresearch`](https://github.com/karpathy/autoresearch) (`results.tsv` + Git reset)<br>• [`wanshuiyin/Auto-claude-code-research-in-sleep`](https://github.com/wanshuiyin/auto-claude-code-research-in-sleep) (`ARIS` cross-model review loop)<br>• Anthropic *Effective Harnesses for Long-Running Agents* & [`steveyegge/beads`](https://github.com/steveyegge/beads) | `foundry.autopilot.engine` & `worktree` · `arsenal autopilot --continuous`, `arsenal beads` (`P-30..P-33`) |
| **Slurm scheduling, `$HOME` inode protection & `.sqfs` storage** | • Slurm `sbatch`, `squeue`, `sacct` manuals & [`facebookincubator/submitit`](https://github.com/facebookincubator/submitit)<br>• Lustre `lfs quota` / `lfs find --lazy`, [`rmlint`](https://github.com/sahib/rmlint), [`gdu`](https://github.com/dundee/gdu)<br>• NVIDIA Pyxis / Enroot SquashFS (`.sqfs`) single-inode containerization | `foundry.hpc` · `arsenal init`, `arsenal doctor`, `arsenal storage`, `arsenal slurm-plan` ([`HPC_DEPLOYMENT.md`](HPC_DEPLOYMENT.md)) |
| **SSH terminal TUI, token loopback web & zero-debt PI briefing** | • [`Textualize/rich`](https://github.com/Textualize/rich), [`Textual`](https://github.com/Textualize/textual), & `wcwidth` CJK cell-width rules<br>• [`marimo-team/marimo`](https://github.com/marimo-team/marimo) & VS Code Remote-SSH loopback forwarding<br>• Patrick Winston (MIT *How to Speak*) & Bret Victor (*Explorable Explanations*) | `foundry.tui`, `foundry.serve`, `foundry.briefing` · `arsenal top`, `arsenal progress`, `arsenal serve`, `arsenal brief` (`P-35`, `P-36`, `P-39`) |
