---
name: peer-anchor
description: Benchmark an academic manuscript or grant proposal against K=10 real, recently published papers or funded awards from a target journal (AoS, JASA, Management Science, Operations Research, Biometrika, JRSS-B, Technometrics, SIAM/ASA JUQ, Bernoulli, JMLR, or any Crossref journal), ML conference (ICLR, NeurIPS, ICML, AISTATS), or funding program (NSF DMS/CISE, NIH R01). Builds deterministic Venue Taste Cards, checks desk-reject vetoes, runs strict blind comparative Value vs. Credibility rankings and Prosecutor/Defender duels via isolated host subagents, exports bottlenecks to academic-writing's paper-workbench, and tracks frozen-cohort revision deltas.
---

# Peer-Anchor: Blind Peer-Anchored Positioning for Journals, Conferences & Grants

Naive "LLM-as-a-Reviewer" prompts suffer from sycophancy, harshness drift, and uncalibrated 1–10 ratings. Conversely, extrapolating an AI-conference logistic probability formula onto *Annals of Statistics*, *JASA*, or *NSF DMS* violates statistical transportability because rejected journal manuscripts and unfunded grant proposals are unobservable ($f_0$ non-identifiability).

`peer-anchor` adapts the blind comparative anchoring paradigm pioneered by [`mikutyan4/P-Accept`](https://github.com/mikutyan4/P-Accept) (MIT) to **statistics, applied mathematics, uncertainty quantification (UQ), machine learning venues, and federal grant programs** under an **honest three-tier statistical ladder** (`METHODOLOGY.md`).

---

## Five-Step Workflow (Zero Paid API Keys Required)

### Step 1 — Retrieve Matched Published Peers / Funded Awards & Build Venue Taste Card
List built-in venues (`AOS`, `JASA-TM`, `JASA-ACS`, `BIOMETRIKA`, `JRSSB`, `TECHNOMETRICS`, `AOAS`, `JBES`, `MANAGEMENT-SCIENCE` / `MS`, `OPERATIONS-RESEARCH` / `OR`, `MSOM`, `SIAM-JUQ`, `BERNOULLI`, `JMLR`, `ICLR`, `NEURIPS`, `ICML`, `AISTATS`, `NSF-DMS-STAT`, `NSF-DMS-CM`, `NSF-CISE-III`, `NIH-R01-BIOSTAT` — or pass any journal title for live Crossref ISSN lookup) and fetch $K=10$ recent topic-matched peers (for broad multi-department journals like `MANAGEMENT-SCIENCE`, you may pass a 2–3 word public field name via `--topic`, e.g. `--topic "dynamic pricing bandit"`, never raw draft text):
```bash
python "<skill>/scripts/peer_anchor_cli.py" venues

python "<skill>/scripts/peer_anchor_cli.py" fetch-cohort \
  --candidate main.tex \
  --venue JASA-TM \
  --k 10 \
  --year-from 2024 --year-to 2026 \
  --fetch-tex \
  --out-dir reviews/pa_run_v1

# Or directly fingerprint & calibrate a .tex draft against any local folder of accepted arXiv .tex sources (e.g. reviews/peers/tex_src):
python "<skill>/scripts/peer_anchor_cli.py" tex-fingerprint \
  --tex-dir reviews/peers/tex_src \
  --venue ICML \
  --candidate main.tex \
  --out reviews/pa_run_v1/peer_tex_fingerprint.json \
  --calibration-out reviews/pa_run_v1/tex_calibration.json
```
- **Privacy Guarantee**: Candidate draft text is ranked **100% locally** via BM25 + bigram TF-IDF + Maximal Marginal Relevance (MMR) and is **never** sent to external search APIs.
- **Empirical Peer `.tex` Source Fingerprinting (`--fetch-tex` / `tex-fingerprint`)**: Downloads matched peers' arXiv `.tex` e-print sources (`tex_src/`), extracts a 23-feature section-scoped structural fingerprint (`peer_tex_fingerprint.json`, schema `peer-tex-fingerprint/1.0`) with Leave-One-Out (LOO) self-calibration, and flags "AI over-steering" outliers (Abstract `$...$` undefined math, Intro `\paragraph{Why...}` tofu-chopping, Intro `(Q1)/(Q2)` rhetorical question barrages, mid-sentence `\textbf{...}` highlighting) for [`ChaoanLi/academic-writing`](https://github.com/ChaoanLi/academic-writing) (`--peer-fingerprint`).
- **Paywalled Journals**: Pass `--local-dir /path/to/reference_pdfs` to include user-downloaded published PDFs/TeX files; if fewer than 6 verified peers are available, `peer-anchor` drops cleanly to **Tier D (Descriptive Taste Card Only)** rather than padding with unverified preprints.

### Step 2 — Plan & Run Isolated Blind Subagent Waves (`A -> B -> C`)
> **Isolation Rule**: Never inspect or pass `.sealed_manifest.json` to any evaluator subagent! Run every task inside `tasks_stage*.json` in an isolated subagent (`invoke_subagent` / `run_workflow` / Claude `Task` / `codex exec` with web search disabled), saving responses keyed by `task_id` to `responses_stage*.json`.

1. **Stage A (Quote-Verified Factual Skeletons + Recognition Probe)**:
   ```bash
   python "<skill>/scripts/peer_anchor_cli.py" plan --work-dir reviews/pa_run_v1 --stage A
   ```
   Execute each task in `tasks_stageA.json` independently and write `responses_stageA.json`.
2. **Stage B (Physically Isolated Scientific Value $V$ vs. Evidence Credibility $H$ Rankings, $M=3$ Permutations)**:
   ```bash
   python "<skill>/scripts/peer_anchor_cli.py" plan --work-dir reviews/pa_run_v1 --stage B --permutations 3
   ```
   Execute each task in `tasks_stageB.json` (complete ordinal rankings of `Doc_01..Doc_{K+1}`, zero numeric scores) and write `responses_stageB.json`.
3. **Stage C (Bidirectional `(A,B)` & `(B,A)` Prosecutor $\rightarrow$ Evidence-Bound Defender $\rightarrow$ Judge Duels)**:
   ```bash
   python "<skill>/scripts/peer_anchor_cli.py" plan --work-dir reviews/pa_run_v1 --stage C
   ```
   Execute each duel task in `tasks_stageC.json` and write `responses_stageC.json`.

### Step 3 — Ingest & Compile Dashboard + Workbench Bottlenecks
```bash
python "<skill>/scripts/peer_anchor_cli.py" ingest --work-dir reviews/pa_run_v1
```
Generates:
- `dashboard.html`: Single-file offline CSP-hardened positioning dashboard (Value-vs-Credibility quadrant, 90% Jeffreys intervals, Venue Taste Card, Desk-Reject Veto table, and Counterfactual-Flip Bottlenecks),
- `report.md` & `positioning.json`,
- `bottlenecks.review.json`: Conforms to `aw.review/1` so bottlenecks open directly in [`ChaoanLi/academic-writing`](https://github.com/ChaoanLi/academic-writing)'s `paper-workbench`!

### Step 4 — Honest Reporting Rules (Read [references/venue-taste-guide.md](references/venue-taste-guide.md))
- **Tier A (Journals & Grants)**: Report **Peer Win Fraction** ($\hat{q}_V, \hat{q}_H$) with **90% Jeffreys intervals**, **Swap Consistency**, **Safe-Toy Alerts**, and **Editorial Veto Flags**. **Never** invent or report unvalidated point acceptance probabilities for journals or grants!
- **Tier C (OpenReview Calibrated Conference — `ICLR`)**: Report anchored peer standing alongside the OpenReview symmetric-Borda calibrated $P(\text{Accept})$ and its exact validation provenance ($N$, ROC-AUC, ECE). (`NEURIPS`, `ICML`, and `AISTATS` default to Tier A unless a venue-validated calibrator is provided.)

### Step 5 — Frozen-Cohort Revision $\Delta$-Loop
After addressing bottlenecks in the manuscript, lock the baseline cohort via `--freeze-from` (zero external network calls) and compare:
```bash
python "<skill>/scripts/peer_anchor_cli.py" fetch-cohort \
  --candidate main_v2.tex \
  --venue JASA-TM \
  --freeze-from reviews/pa_run_v1/cohort.json \
  --out-dir reviews/pa_run_v2

# (run plan A -> B -> C and ingest on reviews/pa_run_v2)
python "<skill>/scripts/peer_anchor_cli.py" compare-runs \
  reviews/pa_run_v1/positioning.json \
  reviews/pa_run_v2/positioning.json

# Optional: Offline 3-channel TPMS/SPECTER topical routing check, private collaborator .tex style prior & blind v0 vs Overhaul gate
python "<skill>/scripts/peer_anchor_cli.py" routing-check reviews/routing_spec.json --out reviews/routing_report.json
python "<skill>/scripts/peer_anchor_cli.py" coauthor-profile --tex-dir local_coauthor_papers/ --out reviews/coauthor_voice.json
python "<skill>/scripts/peer_anchor_cli.py" compare-drafts --work-dir reviews/overhaul_gate --v0 archived_v0.tex --candidate main_overhaul.tex --venue JASA-TM
```
