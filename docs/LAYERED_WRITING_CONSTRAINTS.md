# Six-Layer Monotonic Ratchet & Two-Sided Writing Constraints (`L0`–`L5`)

> **Generated deterministically from [`../constraints/layered_constraints.json`](../constraints/layered_constraints.json).**
> Schema: `aw.layered-constraints/1.0` · Version: `1.2.0`

## Why Layered Monotonic Editing Exists

Unconstrained multi-pass LLM editing causes **whack-a-mole regressions** and **over-defensive prose**:
1. Asking an editor pass to *"improve skimmability"* chops a coherent Introduction into 7 `\paragraph{Why...}` blocks and stuffs `$...$` symbols into an OpenReview Abstract.
2. Asking a revision pass to *"address a referee limitation"* sprays defensive disclaimers across every section instead of recording one measured boundary.
3. Asking a camera-ready pass to *"squeeze 8.4 pages into 8.0 pages"* injects desk-rejectable `\vspace{-5mm}` hacks or drops a load-bearing quantifier from a theorem.

**Architecture:** `LLVM PreservedAnalyses Pass Invalidation + Betterer Componentwise Monotonic Defect Ratchet + Two-Sided Peer-Calibrated Envelopes`. Every pass edits only its authorized layer `L_k`, freezes all lower-layer invariants `L_0..L_{k-1}` (requiring a PI-signed `reopen` ticket that invalidates higher-layer sign-offs if truth changes), enforces componentwise non-regression (`d'(r) <= d(r)`), and bounds stylistic habits inside **two-sided `[Floor, Ceiling]` envelopes**.

---

## The Six Editing Layers (`L0` -> `L5`)

### `L0` — Contract, Ownership & Protected Source Integrity
- **Authorized Edit Scope:** Project setup, venue target lock, file tree, `% aw:protect-begin/end` ranges, and explicit PI waiver/reopen manifests.
- **Frozen Lower-Layer Invariants:** Original read-only draft snapshot and coauthor-protected sections.
- **Under-Steering Floor (Minimum Rigor / Clarity):** Every `\input`/`\include` resolves inside the project root (`AW903`); zero duplicate labels (`AW902`); zero hidden prompt-injection text (`AW901`); unclosed protection blocks rejected (`AW904`).
- **Over-Steering Ceiling (Anti-Defensive / Anti-Template Restraint):** Never invent unverified venue prohibitions, never treat an absent observation as zero, and never silently map an unknown journal (e.g. Biometrika) to an ML conference template.
- **Authoritative Playbooks & Literature:**
  - LLVM New Pass Manager (`PreservedAnalyses` & stale-approval invalidation)
  - Anthropic Engineering ('Effective Harnesses for Long-Running Agents')
  - Official Venue Author Guidelines (ICML, NeurIPS, ICLR, CVPR, AoS, JASA, Biometrika, Management Science, Operations Research)

### `L1` — Scientific Truth, Per-Theorem Quantifiers & Restatement Identity
- **Authorized Edit Scope:** Assumptions, theorem/lemma statements, proofs, numerical macros (`numbers.tex`), and verified source quotes.
- **Frozen Lower-Layer Invariants:** L0 protected slices and file ownership.
- **Under-Steering Floor (Minimum Rigor / Clarity):** Every empirical number traces to code/CSV outputs (`paper-rigor`); per-theorem scoped quantifiers (`for all` vs `for some`, `uniformly` vs `pointwise`), inequalities (`<` vs `\le`), and constants are bound to their exact theorem ID (`evidence.py`); Appendix restatements match main-body theorems verbatim via `thmtools` `\begin{restatable}` (`AW804`); sentences obey mathematical grammar (`AW401`-`AW403`).
- **Over-Steering Ceiling (Anti-Defensive / Anti-Template Restraint):** Never weaken a theorem silently to pass a checker, never add unused decorative assumptions, and never fabricate pseudo-precision (`81.237%`) or synthetic arrays.
- **Authoritative Playbooks & Literature:**
  - Nicholas J. Higham (2020), 'Handbook of Writing for the Mathematical Sciences' (3rd ed., SIAM, Ch. 2)
  - Ulrich Schwarz, CTAN `thmtools` / `thm-restate` package manual (§1.4 single-source theorem restatement)
  - Paul R. Halmos (1970), 'How to Write Mathematics' (§§8-12)
  - Donald E. Knuth, Tracy Larrabee & Paul M. Roberts (1989), 'Mathematical Writing' (Stanford CS)

### `L2` — Argument Spine (Promise <-> Theorem <-> Experiment) & Single-Home Scope
- **Authorized Edit Scope:** Title, Abstract core claim, Introduction contribution bullets, and a single consolidated Scope/Limitations discussion.
- **Frozen Lower-Layer Invariants:** L0-L1 citations, numerical literals, math expressions, and per-theorem scoped quantifiers (cannot be altered in L2-L5 without a signed PI `reopen` ticket).
- **Under-Steering Floor (Minimum Rigor / Clarity):** Every Contribution bullet states a refutable claim with an explicit forward pointer (`\Cref{thm:...}`, `Section~\ref{...}`, `Table~\ref{...}`) (`AW801`); claim verb modality never exceeds evidence modality (`we prove` requires a theorem/proof, `AW802`); unanchored `'under mild conditions'` (`AW204`) and unbacked `'commonly assumed'` (`AW209`) are anchored to numbered Assumptions or citations.
- **Over-Steering Ceiling (Anti-Defensive / Anti-Template Restraint):** State a limitation or boundary condition ONCE with a measured regime threshold (plus at most one pointer) — never diffuse `'we do not claim / beyond the scope'` disclaimers across >=3 body sections (`AW803`).
- **Authoritative Playbooks & Literature:**
  - Simon Peyton Jones, 'How to Write a Great Research Paper' (refutable forward-linked contribution bullets)
  - Zachary C. Lipton & Jacob Steinhardt (2018), 'Troubling Trends in Machine Learning Scholarship'
  - Brett Mensh & Konrad Kording (2017), 'Ten simple rules for structuring papers' (PLOS Comput Biol, Context-Content-Conclusion triad)

### `L3` — Reader Path, Peer `.tex` Section Anatomy & Notation Working Memory
- **Authorized Edit Scope:** Section/paragraph transitions, proof roadmaps, symbol introduction timing, and matched-peer `.tex` structural alignment.
- **Frozen Lower-Layer Invariants:** L0-L2 claims, forward pointers, numbers, citations, and theorem statements.
- **Under-Steering Floor (Minimum Rigor / Clarity):** Multi-step proofs open with a verified stage decomposition (`AW501`); every labeled Assumption (`\label{ass:...}`) is explicitly referenced where it enters (`AW805`); theorems name their required Assumptions explicitly rather than `'under the above conditions'` (`AW807`); symbols are defined at point of first substantive use rather than abandoned as opening zombie notation (`AW806`).
- **Over-Steering Ceiling (Anti-Defensive / Anti-Template Restraint):** Empirical matched-peer `.tex` distributions (`AW710`, `--peer-tex-dir`, deduplicated by SHA-256 and Leave-One-Out calibrated at K>=4) override generic static allowances per section: prevent OpenReview Abstract symbolic formula dumps (`AW701`), Introduction line-1 headings & `Why... / Why...` subheading/pseudo-heading tofu-chopping (`AW702`), `(Q1)/(Q2)` rhetorical question barrages (`AW703`), mid-sentence `\textbf{...}` blog highlighting & `Takeaway` boxes (`AW704`), promotional theorem titles (`AW705`), and sneaky `\paragraph` -> `\textbf` scaffolding displacement (`total_scaffolding_mass`).
- **Authoritative Playbooks & Literature:**
  - Terence Tao, 'On Writing' & Mathematical Exposition blog essays
  - Steven L. Kleiman & Glenn Tesler, 'Writing a Math Phase Two Paper' (MIT Mathematical Communication)
  - Empirical 23-Feature arXiv `.tex` Cohort Calibration (`tex_fingerprint.py` small-K order-statistic + Gamma-Poisson + LOO engine)
  - Sida Peng / Open ML Writing Notes (`pengsida/learning_research`, paragraph-level naked-eye flow)

### `L4` — Prose Clarity, Generous Related-Work Attribution & Self-Contained Displays
- **Authorized Edit Scope:** Sentence rhythm, fixed technical referents, generous prior-work contrast, figure/table captions, and uncertainty unit labels.
- **Frozen Lower-Layer Invariants:** L0-L3 structural scaffolding envelope, section anatomy, theorem bindings, numbers, and citations.
- **Under-Steering Floor (Minimum Rigor / Clarity):** Correct `\citet` vs `\citep` / `\parencite` grammar and spacing (`AW210`); zero contractions (`AW208`); every float labeled, referenced in prose, and accompanied by body analysis (`AW604`-`AW605`); figure/table captions state the substantive finding/mechanism rather than a bare noun label (`'Overview of our framework.'`, `AW809`); tables/captions reporting `\pm` explicitly define whether `\pm` is SE, SD, or CI and state replication count (`AW810`).
- **Over-Steering Ceiling (Anti-Defensive / Anti-Template Restraint):** Zero dismissive/hostile verbs adjacent to citations (`'fails to'`, `'suffers from'`, `'naive'`, `'flawed'`, `'ignores'`, `AW808`) — credit what prior work solved under its regime first, then state the changed condition; zero AI buzzwords (`delve`, `tapestry`, `pivotal role`, `AW201`), contrastive clichés (`AW202`), coined Title-Case buzzword nouns (`AW206`), or prose semicolon chains (`AW101`-`AW102`).
- **Authoritative Playbooks & Literature:**
  - Jean-luc Doumont (2009), 'Trees, Maps, and Theorems' (Principiae: sentence-summary captions & signal-to-noise)
  - Zhuang Liu Lab @ Princeton (`zlab-princeton-internal/writing-guide` & `figure-guide`)
  - Tim P. Morris, Ian R. White & Michael J. Crowther (2019), 'Using simulation studies to evaluate statistical methods' (ADEMP, Statistics in Medicine)
  - Ken Hyland (1998), 'Hedging in Scientific Research Articles' & Kaiming He MAE / Simon Fear `booktabs` table grammar
  - Claus O. Wilke, Nicolas P. Rougier & Bang Wong (colorblind/grayscale-safe vector graphics)

### `L5` — Legal Page-Budget Compression, Layout Compliance & Submission Preflight
- **Authorized Edit Scope:** Approved 5-step legal page tightening, float placement, double-blind link hygiene, and venue checklist verification.
- **Frozen Lower-Layer Invariants:** All L0-L4 scientific facts, theorem quantifiers, spine anchors, peer `.tex` scaffolding bounds, and generous tone.
- **Under-Steering Floor (Minimum Rigor / Clarity):** Zero unresolved `??` / `[?]` markers or opaque URL shorteners (`AW813`); double-blind submissions free of non-anonymous `github.com/<owner>` URLs (`AW814`) and dominant self-citation clusters; OpenReview/arXiv plain-text abstract synced cleanly.
- **Over-Steering Ceiling (Anti-Defensive / Anti-Template Restraint):** Zero illegal spacing/template hacks (`\vspace{-...}`, `\vskip -...`, `\baselinestretch`, `\linespread`, `\enlargethispage`, float-skip `\setlength`, `geometry` overrides, `AW812`). When over the page limit, apply ONLY the 5 legal squeeze steps in order: (1) trim 1-2 word widow lines at paragraph ends, (2) merge duplicate section-preview/recap sentences, (3) move secondary technical lemma proofs to Appendix via `\begin{restatable}` leaving a 1-sentence intuition + `\Cref`, (4) size multi-panel figures to exact `1:1` column width, (5) tighten verbose captions down to their informative floor.
- **Authoritative Playbooks & Literature:**
  - `zch6a/submit-check` & `ChkTeX` / `TeXtidote` / `Vale` LaTeX pre-submission linters
  - Charlin & Zemel (2013) Toronto Paper Matching System (TPMS) & Cohan et al. (2020) SPECTER topical affinity
  - Google Research `arxiv-latex-cleaner` & JASA ACS / NeurIPS Reproducibility Checklists

---

## Registered Automated Detectors (`AW701`–`AW814`)

| Rule ID | Layer | Ratchet Kind | Protected Invariant / Two-Sided Check |
| :--- | :---: | :---: | :--- |
| `AW701` | `L3` | `ENVELOPE` | Abstract symbolic/asymptotic math overload vs cold-reader & OpenReview plain-text safety |
| `AW702` | `L3` | `ENVELOPE` | Introduction subheading & bold pseudo-heading fragmentation (`Why...` chains, line-1 headings) |
| `AW703` | `L3` | `ENVELOPE` | Introduction rhetorical question & `(Q1)/(Q2)` prompt overload |
| `AW704` | `L3` | `ENVELOPE` | Mid-sentence `\textbf{...}` phrase highlighting & repeated `Takeaway` callout boxes |
| `AW705` | `L3` | `MONO_DOWN` | Promotional marketing adjectives inside theorem optional titles |
| `AW710` | `L3` | `ENVELOPE` | Empirical matched-peer `.tex` cohort outlier (SHA-256 deduplicated, LOO-calibrated) |
| `AW801` | `L2` | `MONO_DOWN` | Contribution bullets missing forward `\ref`/`\Cref` anchors to theorems, sections, or tables |
| `AW802` | `L2` | `MONO_DOWN` | Contribution/abstract claim strength (`we prove`) exceeds evidence modality (0 theorem/proof envs) |
| `AW803` | `L2` | `ENVELOPE` | Defensive scope disclaimers diffused across >=3 non-Discussion sections |
| `AW804` | `L1` | `HARD_EQ` | Appendix theorem restatement differs in quantifiers, inequalities, or constants from main text (`thm-restate`) |
| `AW805` | `L3` | `MONO_DOWN` | Labeled `assumption`/`condition` never referenced in theorems or proofs |
| `AW806` | `L3` | `MONO_DOWN` | Opening-section zombie symbol defined via `Let $...$ denote` and never used in later sections |
| `AW807` | `L3` | `MONO_DOWN` | Theorem statement relies on opaque `'under the above conditions'` without explicit Assumption ref |
| `AW808` | `L4` | `MONO_DOWN` | Dismissive/antagonistic verbs (`fails to`, `suffers from`, `naive`, `flawed`) adjacent to `\cite` |
| `AW809` | `L4` | `MONO_DOWN` | Label-only non-informative caption (`'Overview of our framework.'`) lacking a substantive finding verb |
| `AW810` | `L4` | `MONO_DOWN` | `\pm` uncertainty reported without specifying SD, SE, or CI and replication/seed count |
| `AW812` | `L5` | `MONO_DOWN` | Forbidden spacing/layout tampering (`\vspace{-...}`, `\baselinestretch`, `\linespread`, float skips, `geometry`) |
| `AW813` | `L5` | `HARD_EQ` | Unresolved `??` / `[?]` LaTeX markers or forbidden opaque URL shorteners |
| `AW814` | `L5` | `MONO_DOWN` | Non-anonymous GitHub/GitLab/HuggingFace URL in double-blind conference main body |

---

## CLI Usage (`audit_manuscript.py`)

```bash
# 1. Initialize L0 baseline lock before multi-pass editing
python skills/academic-writing/scripts/audit_manuscript.py main.tex \
  --profile ml-conference --follow-inputs \
  --peer-tex-dir reviews/peers/tex_src --venue ICML \
  --ratchet-init reviews/.ratchet.lock.json

# 2. Verify & advance after an L3 structure pass or L5 page-fit pass (blocks any L0..Lk regression!)
python skills/academic-writing/scripts/audit_manuscript.py main.tex \
  --profile ml-conference --follow-inputs \
  --peer-tex-dir reviews/peers/tex_src --venue ICML \
  --ratchet-verify reviews/.ratchet.lock.json --layer L4 --ratchet-advance
```
