# Supervisor Playbook: First-Principles Paper Production & Revision

This human-readable handbook mirrors the machine skills enforced by `foundry`, `academic-writing`, and `peer-anchor` (dual-track design inspired by `HKUSTDial/Supervisor-Skills`, `karpathy/autoresearch`, `ScientistTwo`, `Auto-claude-code-research-in-sleep`, and `Auto-Empirical-Research-Skills`).

---

## 1. Stage 0–1: Finding Real Problems & Killing Cosmetics Early

1. **Stress-Breakdown Over Module-Patchwork**:
   - Reproduce a high-cited, rarely stress-tested baseline under its exact configuration first (4-point bug-elimination gate).
   - Vary sample size, noise tail, correlation structure, or budget boundary until the claimed gain breaks down, then explain the exact mathematical mechanism behind the breakdown.
2. **Pre-Compute 1-Page Reduction Kill Test**:
   - Before burning GPU hours, test whether your proposed estimator/objective collapses algebraically to the closest prior paper (`alpha = 0`, `lambda = 1`, linear Link, or standard Hoeffding/pinsker plug-in).
   - Survive only if you can exhibit a **named mathematical/mechanistic obstruction** (e.g., broken exchangeability under covariate shift, non-Donsker entropy divergence) and score cleanly along the **5D Novelty Axes** (*Higher / Faster / Stronger / Cheaper / Broader*).
3. **Subset-Before-Scale**:
   - Validate directional signal on a small seed-controlled subset before launching full Slurm array sweeps (`foundry slurm-plan`).

---

## 2. Stage 2: PhD-Long Evidence Matrix & Zero-Hallucination Literature

| Artifact | Purpose | Machine Gate |
|---|---|---|
| `protocol.md` | Freezes research question, identification design (`theoretical`, `rct`, `did`, `iv`, `rdd`, `observational`), and screening criteria before search begins | `foundry lit init-protocol` |
| `search_log.csv` | Bounded parallel search tracks (max queries per track) so literature updates are reproducible | `foundry lit log-search` |
| `evidence_matrix.{jsonl,csv}` + `~/.foundry/state/litdb.sqlite` | Stores verbatim `<=40`-word quote, page/theorem locator, assumptions, limitations, and `claim_origin` across your entire PhD | `foundry lit add-evidence` |
| `trace_queue.jsonl` | Blocks release whenever a secondary citation (`CITED_PRIOR_CLAIM`) has not been traced back to the original primary PDF/TeX | `foundry lit resolve-trace` |
| `contradictions.md` | Preserves real disagreements across papers so the LLM never invents fake consensus | `foundry lit cold-audit` |
| `audit_log.md` | Logs agent sessions, prompts, human edits, and verification steps for accurate submission AI disclosure | `foundry lit ai-disclosure` |

---

## 3. Stage 3–4: Math Rigor, Honest Table 1, & Peer-Calibrated Visuals

1. **Zero Mathiness**:
   - Plug actual experimental `(n, p, delta)` into every main theorem (`foundry formal check-bound`) to guarantee non-vacuous numerical values below the trivial baseline.
   - Verify novel inequality chains in Lean 4 (`@[megatheorem]`, `#print axioms` free of `sorryAx`) **and** check LaTeX-to-Lean statement alignment (`foundry formal check-alignment`) so quantifiers are never silently weakened from uniform to pointwise.
   - Bridge any linear/convex theorem to non-convex deep-network experiments explicitly (`foundry formal anti-mathiness`).
2. **Table 1 Builds Trust**:
   - Track `Reported` vs. matched-budget `Re-run` baselines side-by-side on identical `seed_ids`, co-bold every method inside the seeded paired-bootstrap CI, and include **one honest boundary column** where your method ties or loses to a classical baseline with a clear mechanistic explanation.
3. **Figure 1 & Empirical Peer `.tex` Calibration**:
   - Fingerprint $K=5..10$ recent accepted `.tex` bundles from your target venue (`foundry calibrate-tex`) to learn real abstract formula norms, Intro paragraph flow, and Figure-1 layout (`Pain-Point Contrast -> Core Mechanism`) instead of relying on generic templates.

---

## 4. Stage 5–7: Champion Building, Lifecycle Overhauls & Clean Release

- **Build an 8-Score Champion**: Echo one crisp core contribution claim across Abstract, Intro ending, and Conclusion; anchor every contribution bullet to `\Cref{thm:...}` / `\Cref{fig:...}`; state limitations as **measured quantitative thresholds** rather than fake-humble *"requires a GPU"*.
- **5-Mode Lifecycle Overhauls**: Whether polishing a pre-submission draft (`pre_submit_overhaul`), answering an OpenReview window (`post_review_rebuttal`), executing an invited journal R&R (`post_review_invited_rr`), or relaunching a rejected paper (`post_review_relaunch`), snapshot `v0` first and require any major overhaul to beat `v0` in an order-swapped blind comparison (`foundry lifecycle compare-gate`).
- **5-Year Citation-Reuse Surface**: Ship one single authoritative algorithm core wrapped for the target community (`R` package + Vignette for `JASA`/`Biometrika`, `pip` + Gradio for `ICML`/`CVPR`, `Julia JuMP` for `OR`/`MS`) with a **30-second** named theorem/hook, **3-minute** runnable toy script, and **30-minute** plug-your-own-data entrypoint (`foundry submission check-reuse`).
