---
name: peer-anchor
description: Plan blind comparisons of a manuscript or proposal against papers from its target venue or awards from its funding program. Compare revisions with a frozen cohort.
---

# Compare a draft against matched peers

Use recent accepted papers or funded awards from the chosen venue or program. Review the matches, dates and available text before interpreting ranks. The host must run the review tasks separately. Keep sealed files private.

### Step 1 — Choose the cohort

Run these examples from the skill directory. Fetching may contact public services. Supply only public search terms. Choose the year window and number of peers for the project.

```bash
python scripts/peer_anchor_cli.py venues

python scripts/peer_anchor_cli.py fetch-cohort \
  --candidate main.tex \
  --venue JASA-TM \
  --k 10 \
  --year-from 2024 --year-to 2026 \
  --fetch-tex \
  --out-dir reviews/pa_run_v1

# Or directly fingerprint & calibrate a .tex draft against any local folder of accepted arXiv .tex sources (e.g. reviews/peers/tex_src):
python scripts/peer_anchor_cli.py tex-fingerprint \
  --tex-dir reviews/peers/tex_src \
  --venue ICML \
  --candidate main.tex \
  --out reviews/pa_run_v1/peer_tex_fingerprint.json \
  --calibration-out reviews/pa_run_v1/tex_calibration.json
```
The optional TeX fingerprint describes document structure. It does not perform a blind review. Use `--local-dir` for local sources. Check whether reviewers will see full text or only abstracts.

### Step 2 — Plan & Run Isolated Blind Subagent Waves (`A -> B -> C`)
> **Isolation Rule**: Never inspect or pass `.sealed_manifest.json` to any evaluator subagent! Run every task inside `tasks_stage*.json` in an isolated subagent (`invoke_subagent` / `run_workflow` / Claude `Task` / `codex exec` with web search disabled), saving responses keyed by `task_id` to `responses_stage*.json`.

1. **Stage A (Quote-Verified Factual Skeletons + Recognition Probe)**:
   ```bash
   python scripts/peer_anchor_cli.py plan --work-dir reviews/pa_run_v1 --stage A
   ```
   Execute each task in `tasks_stageA.json` independently and write `responses_stageA.json`.
2. **Stage B (Physically Isolated Scientific Value $V$ vs. Evidence Credibility $H$ Rankings, $M=3$ Permutations)**:
   ```bash
   python scripts/peer_anchor_cli.py plan --work-dir reviews/pa_run_v1 --stage B --permutations 3
   ```
   Execute each task in `tasks_stageB.json` (complete ordinal rankings of `Doc_01..Doc_{K+1}`, zero numeric scores) and write `responses_stageB.json`.
3. **Stage C (Bidirectional `(A,B)` & `(B,A)` Prosecutor $\rightarrow$ Evidence-Bound Defender $\rightarrow$ Judge Duels)**:
   ```bash
   python scripts/peer_anchor_cli.py plan --work-dir reviews/pa_run_v1 --stage C
   ```
   Execute each duel task in `tasks_stageC.json` and write `responses_stageC.json`.

To check whether a judge scores even accepted papers harshly, add `--score-model MODEL` to Stage A for each judge. Run each `tasks_scores.json` prompt separately with its specified model and record `model`, `score` and `verdict` by task ID in `responses_scores.json`. Keep the same rubric and excerpt length for all blinded documents. Frozen runs reuse matching peer scores. Read the peer median, IQR, reject fraction and draft percentile (half credit for ties) beside the win-shares. Without rejected papers the percentile cannot give acceptance odds.

### Step 3 — Ingest & Compile Dashboard + Workbench Bottlenecks
```bash
python scripts/peer_anchor_cli.py ingest --work-dir reviews/pa_run_v1
```
Inspect `dashboard.html`, `report.md`, `positioning.json` and `bottlenecks.review.json`. Report the separate value and credibility rankings, composite standing and any disagreement across review orders.

### Step 4 — Interpret the results

With fewer than six selected peers the workflow produces descriptive results. Other runs report relative standing. Only ICLR adds an illustrative model estimate, with no bundled validation evidence. Read the [venue guide](references/venue-taste-guide.md).

### Step 5 — Compare revisions

Keep the original cohort and sealed cache together. Repeat the review with the same settings.

```bash
python scripts/peer_anchor_cli.py fetch-cohort \
  --candidate main_v2.tex \
  --venue JASA-TM \
  --freeze-from reviews/pa_run_v1/cohort.json \
  --out-dir reviews/pa_run_v2

# (run plan A -> B -> C and ingest on reviews/pa_run_v2)
python scripts/peer_anchor_cli.py compare-runs --strict-frozen \
  reviews/pa_run_v1/positioning.json \
  reviews/pa_run_v2/positioning.json

# Optional: Offline 3-channel TPMS/SPECTER topical routing check, private collaborator .tex style prior & blind v0 vs Overhaul gate
python scripts/peer_anchor_cli.py routing-check reviews/routing_spec.json --out reviews/routing_report.json
python scripts/peer_anchor_cli.py coauthor-profile --tex-dir local_coauthor_papers/ --out reviews/coauthor_voice.json
python scripts/peer_anchor_cli.py compare-drafts --work-dir reviews/overhaul_gate --v0 archived_v0.tex --candidate main_overhaul.tex --venue JASA-TM
```
