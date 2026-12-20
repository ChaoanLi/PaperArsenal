# Archive-First Paper Lifecycle & Zero-Sunk-Cost Overhaul Playbook

> **Supreme Governance Principle**  
> **Preserve recoverability, scientific truth, and explicit obligations. Challenge everything else.**  
> *(Immutable archival grants the freedom to overhaul boldly; blind comparison decides whether the overhaul earns promotion.)*

---

## 1. Why Polishing Alone Traps 70-Point Drafts

A monotonic preservation ratchet (`L0` $\rightarrow$ `L5`) prevents late-stage prose or page-squeeze passes from accidentally breaking theorem quantifiers, numbers, or citations. **Applied too early to an unsubmitted draft or a rejected manuscript, however, a preservation ratchet becomes a sunk-cost trap**:

- An already-written 9-page draft whose **direction packaging** undersells its core mechanism, whose **Title & Abstract** reflect how the code evolved chronologically rather than why the result matters, whose **section order** buries Theorem 1 behind 4 pages of notation preliminaries, or whose **experiments** dodge the one decisive baseline/stress test cannot be rescued by line-level polishing.
- Conversely, letting an AI rewrite everything *without* an immutable archive and *without* a blind `v0` comparison gate risks destructive churn—replacing concrete technical claims with generic buzzwords.

The solution is a **Two-Phase Overhaul Engine** governed by **Five Lifecycle Regimes**:

```text
Phase I: Archive-First Tear-Down (U0..U5)        Blind Comparison Gate          Phase II: Monotonic Convergence
┌─────────────────────────────────────────┐     ┌────────────────────────┐     ┌─────────────────────────────────┐
│ 1. Verified RESTORABLE Snapshot (v0)    │     │ Frozen Peer Cohort +   │     │ Rebaseline New Ratchet Epoch    │
│ 2. Reverse Outline & Section Surgery    │ ──► │ Order-Swapped (v0, v1) │ ──► │ Lock L0 -> L1 -> L2 -> L3       │
│ 3. 3-Option Packaging (v0 vs A vs B)    │     │ & (v1, v0) Prosecutor  │     │ -> L4 -> L5 Preflight           │
│ 4. P0/P1 Experiment-Redo ROI Triage     │     │ + Anti-Slop Floor      │     │ (Undo-safe restore at any step) │
└─────────────────────────────────────────┘     └────────────────────────┘     └─────────────────────────────────┘
```

---

## 2. Five Lifecycle Regimes & Rules of Engagement

| Lifecycle Mode | When Active | Allowed Bold Surgeries | Strictly Locked Obligations | Mandatory Upstream Path (`U0`–`U5`) & Exit Gate |
| :--- | :--- | :--- | :--- | :--- |
| **1 · `explore`** *(Greenfield Discovery)* | Greenfield discovery & early hypothesis search | Pivot research question, change estimator/architecture, switch target venue/tribe, kill weak branches into Graveyard | Provenance macros (`numbers.tex`), total trial counter $M$, one-shot sealed holdout | Full `U0`–`U2` (Scoop radar, 1-Page Reduction Kill Test, 4-point bug gate, verified route) $\rightarrow$ enters Mode `2` |
| **2 · `pre_submit_overhaul`** *(Archive-First Pre-Submission Tear-Down)* | Existing complete/near-complete manuscript before submission (`adopt` / pre-deadline tear-down) | **Everything unlocked**: direction/tribe repackaging, brand-new Title & Abstract, Reverse-Outline section reordering/cutting, promoting buried theorems/figures, redoing or adding `P0`/`P1` decisive experiments, switching target venue | Verified `RESTORABLE` `v0` archive outside `paper/`, scientific truth, author `% aw:protect` blocks, **Anti-Slop Specificity Floor** | **Full `U0`–`U5`**. Overhaul candidate must beat (or tie + clarify) archived `v0` in order-swapped blind evaluation before locking Phase-II `L0`–`L5` ratchet |
| **3A · `post_review_rebuttal`** *(5–7 Day Conference Author Response)* | OpenReview / conference author-response window | Factual clarification anchored to submitted sections, fast `<= 72h` surgical falsification runs *only if venue policy permits*, ledgered camera-ready promises | Submitted `v0` PDF structure/numbering, venue character/page/link limits, zero unverified promises | Targeted `U2` + `U5` on borderline/misread reviews + **shadow Mode `3C` branch** opened on Day 1 |
| **3B · `post_review_invited_rr`** *(Invited Journal Major / Minor R&R)* | Invited journal revision (and contractual `Reject & Resubmit` requiring continuity with original reviewers) | Major new experiments or real-data case studies, proof/section restructuring, sharper Intro/Abstract, **AE-flagged** title refinement | Verified submitted `v0` archive, core invited paper identity, **Champion Ledger** (supportive reviewers' praised contributions), 100% diff-backed Promise Ledger, **deterministic `Old -> New` Crosswalk** | Full `U0`–`U5` scaled to Major/Minor + zero dangling `\Cref` + zero broken Champion anchors + `response_letter.tex` annotated with `"Theorem 1 (formerly Theorem 2)"` |
| **3C · `post_review_relaunch`** *(Post-Rejection Repackaging / Venue Switch)* | Rejected post-review or non-contractual relaunch / venue retargeting | **Full Mode `2` freedom restored**: weaponize rejection reviews as ground-truth Prosecutor autopsy, re-package direction for new tribe, new Title/Abstract, full structural reorder, replace criticized experiments | Verified archive of rejected draft + reviews, every fatal review flaw fixed or inoculated in body prose, new venue resubmission disclosure rules | Rejection Root-Cause Autopsy (`packaging` vs `missing_evidence` vs `venue_mismatch` vs `theory_gap`) + full `U0`–`U5` against new venue's $K=10$ peer cohort |

> **Safety Hold (`needs_classification`)**: When a decision letter's contractual continuity is ambiguous, `foundry lifecycle classify-letter` places the workspace in `needs_classification`—allowing safe archival and read-only diagnostics while blocking destructive rewrites until the PI confirms `3A`, `3B`, or `3C`.

---

## 3. Six Upstream Critical-Path Challenges (`U0`–`U5`)

Every finished pre-submission draft (`pre_submit_overhaul`) and post-rejection manuscript (`post_review_relaunch`) must walk through:

1. **`U0` · Literature & Scoop Refresh**: Check recent target-venue acceptances and preprints published since the draft was started so baselines and terminology are current.
2. **`U1` · Core Contribution & 1-Sentence Spine**: Ask from zero sunk cost—*if we could keep only one theorem, one figure, and one table, what is the sharpest non-trivial finding?*
3. **`U2` · Claim-to-Code Provenance & `P0`/`P1` Experiment-Redo Triage**:
   - Rank missing or flawed experiments by $\mathrm{ROI}(e) = \frac{P(\text{flips\_judgment}) \times \text{claim\_dependency} \times \text{feasibility}}{\text{compute\_days} + \text{eng\_days} + \text{delay\_cost}}$.
   - **`P0_INTEGRITY_MUST_FIX`** (leakage, irreproducible headline numbers, unfair baseline tuning, `< 3` seeds) and **`P1_DECISIVE_EVIDENCE`** (missing contemporary baseline, missing core ablation, missing stress boundary) set `forbid_prose_hedging_substitute = true`: **run the experiment rather than hiding behind defensive prose caveats**.
4. **`U3` · Multi-Option Packaging Portfolio (`v0` vs. `Option A` vs. `Option B`)**:
   - Compare `v0` against at least two genuinely distinct framings (`Option A`: same problem, restructured narrative & visual hook; `Option B`: reframed around the strongest empirical/theoretical mechanism or adjacent tribe).
   - Enforce the **Anti-Slop Specificity Floor**: reject cosmetic synonym swaps (`> 80%` overlap), AI cliché prefixes (*"Unleashing..."*, *"Towards a Unified Framework..."*), and abstracts that drop `v0`'s concrete domain objects or quantitative/rate anchors.
5. **`U4` · Reverse Outline & Deterministic `Old -> New` Crosswalk** *(Belcher 2019; Cayley; Gopen & Swan 1990; Whitesides 2004; Noble 2017)*:
   - Diagnose `BURIED_PUNCHLINE` (first core method/theorem after `50%` of main body or `>= 2` preliminary sections), `BLOATED_PRELIMINARIES` (`> 35%` main-body share), `ORPHAN_SECTION`, `DUPLICATE_EXPOSITION`, `BROKEN_ABSTRACT_DELIVERY`, and `APPENDIX_BURIAL`.
   - Emit a machine-verified `Old -> New` crosswalk (`Theorem 2 in §4 -> Theorem 1 in §3`) so R&R response letters and `\Cref` links never break.
6. **`U5` · Order-Swapped Blind `v0` vs. `Candidate` Comparison Gate**:
   - Evaluate `(v0, Candidate)` and `(Candidate, v0)` blindly against the frozen target-venue peer cohort.
   - Only promote `Candidate` to a new Phase-II Ratchet Epoch (`foundry ratchet rebaseline`) when integrity, contract, and specificity pass with zero credibility regression and order-consistent superiority (or bugfix override when `v0` had an empirical/mathematical error).

---

## 4. Authoritative References

- **Reverse Outlining & Macro-Structural Revision**: Wendy Laura Belcher (2019, *Writing Your Journal Article in Twelve Weeks*, 2nd ed.); Rachael Cayley (*Explorations of Style: Reverse Outlines*); George M. Whitesides (2004, *Adv. Mater.*, *"Writing a Paper"*); George D. Gopen & Judith A. Swan (1990, *American Scientist*, *"The Science of Scientific Writing"*).
- **Zero-Sunk-Cost Paper Tear-Down & Contribution Framing**: Simon Peyton Jones (*How to Write a Great Research Paper*); Kayvon Fatahalian (*What Makes a Good Systems Paper*); Fredo Durand (*Notes on Writing*).
- **R&R Etiquette, Crosswalks & Contractual Continuity**: William Stafford Noble (2017, *PLOS Comput. Biol.*, *"Ten Simple Rules for Writing a Response to Reviewers"*).
- **Experiment Redo & Simulation Rigor**: Andrej Karpathy (2019, *"A Recipe for Training Neural Networks"*); Tim P. Morris et al. (2019, *Statistics in Medicine*, ADEMP framework); Zachary C. Lipton & Jacob Steinhardt (2018, *"Troubling Trends in Machine Learning Scholarship"*).
