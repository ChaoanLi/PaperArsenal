# Editorial Principles and Claim-Evidence Discipline

This guide covers prose clarity, epistemic calibration, referential consistency, and removal of high-friction AI writing patterns in mathematical, statistical, and machine learning manuscripts.

---

## 1. Epistemic Lock and Verb-Evidence Calibration

Every empirical or theoretical verb must match the exact type of evidence behind it. Never make a claim stronger while making a sentence cleaner.

| Evidence available in the manuscript | Calibrated verbs and phrasing | Over-claims to avoid (unless proved) |
| :--- | :--- | :--- |
| Full mathematical proof under Assumptions A1--A3 | `proves`, `establishes`, `shows`, `implies`, `yields` (scoped to A1--A3) | `universally guarantees`, dropping the assumption scope |
| Upper bound only | `bounds`, `obtains an upper bound`, `is O_P(...)` | `characterizes the exact rate`, `achieves minimax optimality` |
| Uniform upper bound $\sup_{\theta\in\mathcal{F}} R(\hat{\theta},\theta) \le C r_n$ paired with minimax lower bound $\inf_{\tilde{\theta}}\sup_{\theta\in\mathcal{F}} R(\tilde{\theta},\theta) \ge c r_n$ (same loss & class) | `establishes the minimax rate over \mathcal{F}`, `is rate-optimal in the minimax sense over \mathcal{F}` | claiming minimax optimality from an upper+lower bound on the *same* estimator, or extrapolating outside `\mathcal{F}` |
| Finite Monte Carlo simulations | `shows in our simulations`, `illustrates`, `maintains coverage near 0.95 across Settings 1--3` | `proves`, `guarantees`, `universally outperforms` |
| Observational or real-data illustration | `is associated with`, `identifies`, `achieves lower held-out error on...` | `causes`, `validates the true data-generating mechanism` |
| Plausible but unproved mechanism for an empirical pattern | `is consistent with`, `may reflect`, `suggests` | `is caused by`, `demonstrates` |
| Wall-clock timing on 3 sample sizes | `ran in 1.4 s at n = 10,000`, `scaled empirically near O(n^2)` | `proves quadratic asymptotic complexity` |

### Statistical qualifiers to protect (do NOT strip)
General-purpose "humanizers" often delete qualifiers that carry exact mathematical meaning. Always preserve:
- Probabilistic scope: `with probability tending to one`, `with probability at least 1 - \delta`, `almost surely`, `in distribution`.
- Conditioning and uniformity: `conditional on X`, `pointwise in \theta`, `uniformly over \theta \in \Theta`, `up to logarithmic factors`.
- Statistical terminology: `pivotal quantity`, `asymptotically pivotal statistic`, `statistically significant at the 0.05 level` (reserve `significant(ly)` strictly for statistical hypothesis tests accompanied by a level, $p$-value, or confidence interval; replace informal uses like `"significantly faster"` with the actual ratio `"4.2 times faster"`).

### Safe revision of defensive throat-clearing (evidence-locked example)
Never invent theorems, assumption numbers, or rates when stripping defensive filler:

- **Original draft**: *"It is important to note that while our theoretical analysis primarily focuses on the i.i.d. regime and does not claim to resolve arbitrary dependencies, our estimator can still potentially offer meaningful insights into finite-sample behavior."*
- **Wrong rewrite (fabricates unstated facts)**: *"Under Assumptions 1--3, Theorem 2 proves the variance rate $n^{-1}$ and Section 6 extends this to mixing processes."* *(Forbidden unless those exact results are already in the paper!)*
- **Safe evidence-locked rewrite**: *"Our theoretical analysis assumes independent and identically distributed observations; finite-sample performance is evaluated numerically in Section 5."* *(If Section 5 does not test dependent data, add a `[Triage]` note pointing out that dependent-data behavior is currently unsupported.)*

---

## 2. Referential Consistency (Ban "Elegant Variation")

LLMs are trained on general journalism rules that avoid repeating the same noun twice. In mathematics and statistics, **cycling synonyms breaks comprehension** because readers assume a new word denotes a new formal object.

- **Rule**: Pick one canonical noun phrase for each formal object and repeat it verbatim throughout the paper.
- **High-risk substitutions that are NOT interchangeable**:
  - `estimator` (a function of the sample) $\neq$ `estimate` (its realized numerical value) $\neq$ `predictor` (targets a random future variable) $\neq$ `algorithm` (numerical routine computing the estimate).
  - `error` ($\varepsilon_i = y_i - f(x_i)$, unobservable) $\neq$ `residual` ($\hat{\varepsilon}_i = y_i - \hat{f}(x_i)$, observable).
  - `uncertainty` $\neq$ `variance` $\neq$ `entropy`.
  - `unbiasedness` $\neq$ `consistency`.
  - `confidence interval` (frequentist) $\neq$ `credible interval` (Bayesian).
  - `calibration` (estimating simulator parameters) $\neq$ `validation` (testing simulator adequacy).
  - `computational complexity` (operation count scaling) $\neq$ `wall-clock runtime`.

---

## 3. Seven High-Friction AI Prose Patterns and Concrete Fixes

### 1. Subheading, scan-hook, and rhetorical-question over-steering
- **Symptom**: Spawning a subheading or `\textbf{Why ...}` pseudo-heading every 80–130 words (or starting line 1 of the Introduction with a heading), stuffing undefined `$...$` formulas and `\Theta(...)` asymptotics into the Abstract, firing 3+ rhetorical questions / `(Q1)/(Q2)` prompts in half a page, or bolding `\textbf{...}` phrases inside the middle of ordinary prose sentences (`AW701`–`AW705`).
- **Fix**: Under journal profiles (`stats-journal`, `math-journal`), merge 1–2 paragraph fragments into cohesive subsections and carry transitions with causal topic sentences (`We now turn from the sample-label projection to its population target.` / `Next, we bound the bias term.`). Under `ml-conference`, **scope skimmability strictly by section**: spell Abstract rates out in plain English + concrete numbers, write the Introduction as 4–5 continuous linked paragraphs ending in at most one `Contributions` block (with `0` or `1` question mark), never replace deleted `\paragraph` commands with `\textbf{...}` pseudo-headings, and reserve functional `\paragraph{Datasets.}` locators for *Related Work* and *Experiments*. When matched target-venue `.tex` peers are available (`--peer-tex-dir`), follow the empirical peer cohort distribution (`AW710`).

### 2. Coined Title-Case buzzwords
- **Symptom**: Naming routine steps *"Dual-Regime Adaptive Calibration Architecture"* or *"the Bias-Variance Synergy Mechanism"*.
- **Fix**: Use standard mathematical terms (`the plug-in estimator`, `the penalized least-squares objective`, `the projection residual`). Across an entire manuscript, only genuinely new estimators, thresholds, or operators earn a dedicated name, introduced once at their defining equation in lowercase italics (`\emph{projected kernel calibration}`). Never alter existing method acronyms already used in the author's code or tables.

### 3. Semicolon chains and em-dash parentheticals
- **Symptom**: Gluing long English clauses together with `;`, or dropping `---` / `—` into every second paragraph.
- **Fix**: If both sides of `;` are complete sentences, split them with a period `.`. Keep `;` only for multi-work citations `(Wahba, 1990; van der Vaart, 1998)` or compact parallel math cases `(at r = 1 this is centering; at r = 2 it is U-centering)`. Replace em-dashes with commas, parentheses, colons, or a separate sentence.

### 4. Contrastive clichés, forced triads, and shallow `-ing` tails
- **Symptom**:
  - `"This is not merely a computational shortcut; it is a paradigm shift."`
  - `"Not only does Theorem 1 bound the bias, but it also illuminates variance."`
  - Trailing participle padding: `"...achieving 0.94 coverage, highlighting the effectiveness and underscoring the robustness of our framework."`
- **Fix**: Cut the negative setup unless correcting a real misconception (`"We do not assume independent p-values; Assumption 3 requires only strong mixing."` is informative and stays). Delete trailing `, highlighting...` / `, underscoring...` tails unless they state a distinct, verifiable consequence.

### 5. Formulaic openers, empty intensifiers, and novelty padding
- **Symptom**: Opening with `"In recent years, X has attracted increasing attention"`, padding claims with `"extensive experiments on a wide range of settings"`, or repeating `"novel"` four times per section.
- **Fix**: Open directly with the concrete scientific problem or mathematical model (`"Consider a nonparametric regression model y_i = f(x_i) + e_i..."`). Replace `"extensive experiments"` with the actual scope (`"simulations across three test functions, two noise distributions, and five sample sizes"`). Drop `"novel"` and let the exact mathematical comparison establish what is new.

### 6. Citation dumping without mechanistic distinction
- **Symptom**: `"Many calibration methods have been studied [3, 7, 9, 12, 15, 18]."`
- **Fix**: Group prior work by mathematical mechanism, assumption, or guarantee (`"Bayesian calibration methods model model discrepancy via a Gaussian process prior [3, 7], whereas L2-projection methods define the target parameter through population risk minimization [12, 15]."`). Never drop citation keys merely to shorten a list; if individual paper mechanisms are unknown from the manuscript context, keep all citation keys intact and flag the sentence for author specification.

### 7. Heading echo, meta-document narration, and revision residue
- **Symptom**:
  - Heading echo: `\subsection{Asymptotic Normality}` followed by `"In this subsection, we study the asymptotic normality of our estimator."`
  - Meta-narration: `"The following table presents the results of our simulation study."`
  - Revision residue: `"In this revision, we added heavy-tailed noise experiments"` inside the manuscript body rather than the response letter.
- **Fix**: Start the subsection directly with the mathematical setup or main condition. Lead table/figure paragraphs with the substantive finding (`"Table 2 reports empirical coverage across sample sizes: under Gaussian noise, coverage stays within 0.01 of the nominal 0.95 level for n >= 300."`). End body paragraphs once the evidence is stated rather than appending a content-free recap (`"Overall / Taken together, these findings confirm the effectiveness of our approach"`), while **preserving deductive proof and derivation signposts** (`"Hence the bias term decays at rate O(h^2), completing Step 1."`). Remove revision-history narration from manuscript files.

### 8. Promotional copula-avoidance and hollow light-verb wrappers
- **Symptom**: Avoiding plain `is`, `has`, and `uses` in favor of marketing verbs (`"Dataset X boasts 10,000 samples"`, `"This estimator stands as a unified framework"`, `"harnesses"`, `"unleashes"`, `"unlocks"`, `"spearheads"`, `"serves as a testament/cornerstone"`), or wrapping simple verbs in hollow `of`-phrases (`"make use of"`, `"conduct an investigation of"`, `"due to the fact that"`).
- **Fix**: Use `is`, `has`, `uses`, `investigate`, and `because`. **Safe harbors**: Do not flag mathematical `functions` (`loss functions`, `basis functions`), legitimate statistical baselines (`"serves as a plug-in baseline"`), or standard `-tion/-ity` domain nouns (`regularization`, `concentration`, `calibration`, `identifiability`, `optimality`).

---

## 3.5 Three-Column Register Guardrail & Quantitative Safe Harbors (Prevent Over-Correction)

Removing AI clichés has an asymmetric failure mode: an unanchored editor often drifts *past* formal academic prose into conversational blog voice, rhetorical questions, or choppy fragments. Judge every prose edit against both walls below:

| Scene | Machine Boilerplate *(Fix)* | Colloquial / Rhetorical Over-Correction *(Forbidden)* | Target Quantitative Register *(Goal)* |
| :--- | :--- | :--- | :--- |
| **Opening** | *"In recent years, with the rapid development of ML, distribution shift has garnered significant attention."* | *"Distribution shift is everywhere now—and why do standard bounds suddenly fall apart?"* | *"Standard split-conformal intervals lose finite-sample validity when the test distribution shifts after calibration."* |
| **Role / Property** | *"The proposed estimator stands as a cornerstone and boasts distribution-free guarantees."* | *"Our estimator is basically a go-to fix that packs distribution-free guarantees."* | *"The proposed estimator is distribution-free under exchangeable sampling and has coverage at level $1-\alpha$."* |
| **Methods / Setup** | *"Through a series of carefully designed steps, we harnessed three benchmarks to showcase robustness."* | *"We drew 500 samples, and then we tuned the bandwidth, and then we checked what happened."* | *"Covariates are drawn independently from $\mathcal{N}(0,\Sigma)$, and bandwidths are selected by five-fold cross-validation across 500 replications."* |
| **Result & Closing** | *"Table 1 shows miscoverage. Overall, taken together, these findings confirm superior robustness."* | *"You can tell right away from Table 1 that our method wins across the board."* | *"In Table 1, empirical coverage stays within 0.01 of the nominal 0.95 level under $t_2$ errors, whereas OLS drops to 0.58."* *(Stop on the evidence.)* |
| **Boundary** | *"Although promising results have been achieved, this study still faces certain limitations."* | *"Of course, our method isn't a silver bullet when samples get tiny."* | *"When the effective sample size falls below $n = 40$, interval width exceeds the trivial range (Figure 4)."* |

### Quantitative Safe Harbors (Do NOT "Humanize" Away)
- **Methods & simulation passive voice**: Agentless passive in *Methods*, *Simulation Design*, and *Experimental Setup* (`"Samples are generated..."`, `"Hyperparameters were selected via..."`) is standard quantitative convention (empirically ~1.6–2x more frequent in human papers than in unguided LLM prose). Never rewrite it into repetitive first-person narrative (`"We generated... and then we selected..."`).
- **Mathematical triples and parallel structure**: Never break genuine triples (`bias, variance, and covariance`; `train, validation, and test splits`; `coverage, width, and runtime`) or symmetric `Case 1..k` / `Setting 1..k` paragraphs to manufacture artificial "burstiness."
- **Canonical `-tion / -ity` technical terms**: Never count or replace domain nouns (`regularization`, `concentration`, `distribution`, `calibration`, `identifiability`) as "nominalization bloat."

---

## 4. Micro-Craft Rules (Z-Lab Writing & Submission Discipline)

1. **Paragraph unity and length**: Keep most body paragraphs around 5–8 rendered lines focused on a single message that a reader can summarize in one short sentence. Merge 1–2 line fragments into neighboring paragraphs; split 12+ line multi-topic blocks. Keep abstracts concise (roughly 10–17 single-column lines).
2. **Keep method weeds out of the Introduction**: High-level problem, motivation, and a crystal-clear 2–3 sentence statement of core contributions belong in the Introduction. Defer dataset version IDs, hyperparameter settings, and unintroduced notation to the Method or Experiments sections.
3. **Conclusions must go beyond the Abstract**: Briefly anchor the main result, then add substantive implications, theoretical/practical trade-offs, or forward-looking questions absent from the Abstract (often titled `Conclusion and Discussion` or `Discussion`).
4. **`\citet` vs. `\citep` removal test and citation hygiene**:
   - Delete the citation mentally: if the host sentence remains grammatically complete, use `\citep{key}` (`...as shown in prior work \citep{wahba1990}`). If deleting it leaves a missing subject or object, use `\citet{key}` (`\citet{wahba1990} establishes...`).
   - Leave a space or `~` before every parenthetical citation (`model~\citep{...}`, never `model\citep{...}`), order multi-work citations chronologically when natural, prefer published venue BibTeX entries over stale arXiv preprints when a published version exists, eliminate duplicate `.bib` entries, and verify that every cited work genuinely exists.
5. **No unattributed `"commonly assumed"` claims**: Never write `"it is commonly assumed"` or `"it is widely believed"` without an immediate citation—either cite the specific papers holding that assumption or state the mathematical condition directly.
6. **Prune hollow relative clauses, contractions, and subjective praise**:
   - Shorten `"X is a method that estimates..."` to `"X estimates..."`.
   - Expand all contractions (`don't -> do not`, `isn't -> is not`, `can't -> cannot`).
   - Drop self-congratulatory adjectives (`novel`, `great`, `critical`, `remarkable`); use factual descriptors (`new`, `exact`, `distribution-free`) where accurate.
   - Maintain consistent simple present tense within sections, expand every non-standard acronym on first appearance, and keep notation/formatting choices (`e.g.` italicization, math-mode vs. text-mode numerals, method macros `\method`) uniform from page 1 through the Appendix.
7. **Pre-submission & arXiv source hygiene**: Remember that arXiv makes full LaTeX sources public—strip commented-out old drafts, author `% TODO` notes, rebuttal files, and unused figures before packaging, and re-proofread all figure/table captions after last-minute edits (syncing OpenReview/arXiv plain-text abstracts so raw LaTeX macros like `\emph{}` or `\citet{}` do not leak).
