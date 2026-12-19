# Descriptive Style Profile: Reference Corpus in Statistics and Uncertainty Quantification

The default `stats-journal` advisory thresholds in [../assets/profiles.json](../assets/profiles.json) are informed by classical mathematical writing guides (Terence Tao, Paul Halmos, Donald Knuth, Scott Aaronson) together with an anonymized descriptive analysis of **13 full-text LaTeX manuscripts (100,188 prose words)** in mathematical statistics, high-dimensional inference, and uncertainty quantification (*The Annals of Statistics*, *JASA*, *Biometrika*, *JMLR*, *SIAM/ASA Journal on Uncertainty Quantification*, and statistical theory preprints).

> **Scope note**: This descriptive sample provides concrete empirical reference points for heading density and punctuation habits in mathematical statistics and uncertainty quantification. It is not a universal rulebook for all journals, nor an AI-detection classifier. Aggregate metrics are recorded in `benchmarks/aggregate-results.json`, and users can compute customized baselines on their own past papers via `benchmarks/compute_corpus_metrics.py`.

---

## 1. Empirical Summary ($N = 13$ Full-Text LaTeX Manuscripts)

| Metric (`aw_lint 0.2.0` unified lexer) | Overall Reference Corpus ($N = 13$, 100,188 prose words) | Subfield A: UQ & Kernel Methods ($n = 7$, 49,180 words) | Subfield B: High-Dim & Multiple Testing ($n = 6$, 51,008 words) | `stats-journal` Review Threshold |
| :--- | :--- | :--- | :--- | :--- |
| **Prose words / heading** *(paper median, IQR)* | **355.9** (IQR 236.1–453.6; min 206.9, max 738.6; pooled 314.1) | **338.0** (IQR 231.4–366.2; pooled 279.4) | **466.0** (IQR 355.1–526.8; pooled 356.7) | Review below **250** |
| **Papers with `0` `\subsubsection`s** | **10 / 13** (77%) | **5 / 7** | **5 / 6** | Review when `> 0` |
| **Papers with `0` `\paragraph` headings** | **10 / 13** (77%) | **6 / 7** | **4 / 6** | Review when `> 0` |
| **Prose semicolons / 1k words** *(excl. citation lists; median, IQR)* | **2.33** (IQR 1.73–3.61; min 0.44, max 5.85; pooled 2.90) | **1.92** (IQR 1.11–3.08; pooled 2.22) | **3.09** (IQR 1.98–3.86; pooled 3.57) | Review above **4.00** |
| **Em-dashes / 1k words** *(median, IQR)* | **0.00** (IQR 0.00–0.00; min 0.00, max 0.30; pooled 0.08) | **0.00** (IQR 0.00–0.09; 0 in 5/7 papers) | **0.00** (IQR 0.00–0.00; 0 in 5/6 papers) | Review above **0.50** |
| **Mean sentence length (words)** *(paper median, IQR)* | **15.53** (IQR 14.57–17.01; range 13.06–20.81) | **15.02** (IQR 14.75–16.30) | **15.88** (IQR 14.42–18.89) | Flag individual sentences `> 42` words |

### Key empirical takeaways
1. **Substantive sections, rare micro-headings**: Both subfields average roughly 300–460 prose words per heading and rely almost exclusively on `\section` and `\subsection`. When internal signposting is needed inside a literature review or a 100-line constructive proof, light inline italics (`\emph{Error bounds for KRR.}` or `\emph{Tail separation.}`) are used sparingly rather than deep heading trees.
2. **Near-absence of parenthetical em-dashes**: Ten of the thirteen manuscripts contain **zero** prose em-dashes; across all 100,188 prose words, the pooled rate is `0.08` per 1,000 words.
3. **Restrained prose semicolons**: After excluding citation-list separators (`\cite{a}; \cite{b}`), median semicolon density is `2.33` per 1,000 words, concentrated in parallel mathematical definitions rather than stitched English clauses.
4. **Crisp declarative cadence**: Paper-level median mean sentence length sits at `15.5` words (counting inline mathematical expressions as single grammatical nouns), pairing short 8–12 word logical pivots (`"This is why we need \delta > 0."`) with 22–30 word technical statements.
5. **Deductive connectors over rhetorical hype**: Stock AI buzzwords (*notably, crucially, intriguingly, tapestry, testament, holistic, synergistic, paradigm shift, sheds light, paves the way, cornerstone*) appear **0 times** across the 100k-word corpus, whereas deductive connectors (*therefore, thus, note that, however, hence, specifically, in particular, for example, on the other hand, suppose that, recall that*) carry explicit logical transitions. Occasional human phrases such as `"It is worth noting that"` do appear a handful of times (~0.14/1k words), illustrating why individual phrases are treated as editorial review signals rather than rigid validity tests.

---

## 2. Qualitative Exposition Habits Worth Emulating

### 1. Introductions move briskly from model to exact mathematical friction
- Open directly with the statistical model or scientific measurement process and its baseline formula, not sweeping claims about modern technology.
- Pinpoint **precisely what fails** in closest prior methods (e.g., prior-dependent limits caused by discrepancy non-identifiability; breakdown of fixed-cutoff marginal symmetry when a threshold is selected adaptively from correlated data).
- Summarize the core operational idea in 2–3 sentences, list 2–4 concrete contributions (optionally paired with a compact rate or property comparison table), and close with a one-paragraph section outline.

### 2. Assumptions are interpreted immediately after statement
- Each numbered `Assumption` or `Condition` is followed by 2–4 plain sentences explaining why edge parameter values fail (e.g., why $\delta = 0$ is vacuous or why $m > d/2$ is needed for point evaluation), which concrete designs satisfy it (pointing to a supplementary verification when non-trivial), and which theorems use which parts.

### 3. Proofs separate conceptual leverage from routine verification
- Short proofs (10–25 lines) that reveal structural insight—such as an explicit projection matrix inverse explaining residual degrees of freedom—appear right after the theorem.
- Heavy empirical-process, covering-number, and multi-stage asymptotic proofs move to a dedicated `Technical Proofs` section or Supplement, preceded by an explicit 3-step roadmap or parameter-selection order that rules out circular constant dependencies.

### 4. Honest, mechanistic reporting of finite-sample boundaries
- When an estimator under-covers or loses power in a hard simulation regime (such as multimodal functions under high noise at small $n$), report the exact numerical table values, explain the mathematical mechanism behind the finite-sample difficulty, and show how performance evolves across $n$ or noise tail thickness.
