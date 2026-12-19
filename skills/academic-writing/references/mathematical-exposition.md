# Mathematical Exposition, Assumptions, and Proof Architecture

Synthesized from **Terence Tao** (*Advice on Writing Papers*), **Donald Knuth, Tracy Larrabee & Paul Roberts** (*Mathematical Writing*), **Paul Halmos** (*How to Write Mathematics*), **Scott Aaronson** (intuition before formalism), and empirical exposition patterns in top statistical and mathematical venues (*Annals of Statistics*, *JASA*, *Biometrika*, *JMLR*, *SIAM/ASA JUQ*).

---

## 1. Mathematical Sentence Grammar (Knuth--Halmos--Tao Rules)

Mathematical formulas are grammatical clauses—nouns, predicates, or prepositional phrases—inside normal English sentences.

1. **Avoid starting a sentence with a bare symbol or numeral**:
   - *Jarring*: `$f \in \mathcal{H}$ is unknown. $n$ denotes the sample size.`
   - *Clear*: `The regression function $f \in \mathcal{H}$ is unknown, and $n$ denotes the sample size.`
2. **Separate adjacent formulas with words**:
   - *Jarring*: `Suppose $f \in H^m$, $\|f\|_{H^m} \le 1$.`
   - *Clear*: `Suppose $f \in H^m$ satisfies $\|f\|_{H^m} \le 1$.`
3. **Punctuate displayed equations consistently according to host-sentence grammar**:
   - When a displayed equation ends a clause followed by `where ...` or `for all ...`, end the display with a comma (unless the target journal's house style omits display punctuation consistently across the entire file) and ensure no blank line precedes `where` (so LaTeX does not indent `where` as a new paragraph).
4. **Do not use formal logic symbols as prose abbreviations**:
   - Keep `\forall`, `\exists`, `\implies`, `\iff` inside formal symbolic set/logic definitions where standard (`\{x \in \Omega : \exists y \in \Theta \text{ with } g(x,y)=0\}`); never drop them inline into English prose (`"Notably, $\forall f \in \mathcal{H}$, the bound holds"` -> `"For every $f \in \mathcal{H}$, the bound holds"`).
5. **Attach semantic type nouns when introducing or recalling symbols**:
   - Writing `the subspace $\mathcal{G}$`, `the smoothing parameter $\lambda$`, and `the high-probability event $\Xi_\epsilon$` spares the reader from flipping back three pages to recall symbol types. Once a symbol is active inside the same paragraph, plain `$\lambda$` is fine.
6. **Guard quantifier order and uniformity strictly**:
   - Never reorder clauses in a way that blurs $\forall x\,\exists C_x$ versus $\exists C\,\forall x$, or `pointwise in \theta` versus `uniformly over \theta \in \Theta`.
7. **Respect established LaTeX macros and operator typography**:
   - Use the manuscript's existing preamble macros (`\E`, `\Pp`, `\Var`, `\norm{\cdot}`, `\cH`). When writing new multi-letter math operators, use `\operatorname{Var}`, `\operatorname*{argmin}`, `\mathrm{FDR}` rather than bare math italics `$Var$`.

---

## 2. Framing Assumptions, Theorems, and Remarks

### A. Assumptions: What It Enables, Where It Enters, and Verified Examples
Avoid dumping five uninterpreted technical assumptions in a row, and avoid claiming an assumption is *necessary* when it is merely *sufficient* or *convenient* for the proof:

1. **Role sentence before the block**: State in one plain sentence what aspect of the problem the assumption governs (`We next state regularity conditions linking the empirical norm $\|\cdot\|_n$ and the $L_2(\Omega)$ norm.`).
2. **Precise statement inside the block**: Keep quantifiers and constant dependencies explicit (`There exist constants $C_1 > 0$ and, for each $\epsilon > 0$, $C_\epsilon > 0$ independent of $n$ and $X$ such that...`).
3. **Interpretation right after the block (2–4 sentences)**:
   - Explain what the condition enables mathematically (e.g., `The requirement $m > d/2$ guarantees continuous Sobolev embedding so that point evaluation $f(x)$ is well-defined`, or `Sub-Gaussian tails allow us to apply Bernstein-type exponential concentration in Lemma 3`).
   - State which theorems rely on which parts (`Condition (a) suffices for the upper bound in Theorem 1, whereas Theorem 2 also uses (b)`).
   - **Verified concrete examples only**: If the manuscript or cited literature establishes that standard settings satisfy the assumption (e.g., i.i.d. designs with bounded positive density, or quasi-uniform fixed designs), state them clearly. If no concrete example has been verified yet, raise a `[Triage]` item rather than asserting an unverified example in the text.

### B. Bridging Intuition Before Heavy Theorems
Before stating technical asymptotic theorems, include a clean conceptual bridge so readers grasp the mechanism first:
- **Algebraic split**: Dedicate a short subsection to the governing decomposition (e.g., splitting $\langle \hat{f} - f, g \rangle_{\mathcal{H}}$ into conditional $\operatorname{BIAS}$ and stochastic $\operatorname{VAR}$).
- **Small-$n$ or low-dimensional special case**: When introducing higher-order or abstract operators, work out a 6–10 line concrete case (such as $n = 4$ edges or $d = 1$) showing directly where degrees of freedom or cancellations come from.

### C. Remarks and Right Placement of Statements
- Keep each kind of statement in its proper home:
  - **Theory sections**: what holds and under which assumptions; concise remarks comparing assumption strength against specific prior theorems or explaining genuine rate transitions.
  - **Methodology / computation sections**: what to compute, algorithmic complexity, tuning selectors (such as GCV or CV), and practical defaults—without forward-referencing theorems that have not yet been stated.
  - **Numerical sections**: data-generating setup, competing implementations, replication count, conclusion-first numerical reading (consistent decimal precision), and mechanistic explanation of regimes where performance degrades.
- **Grayscale-safe figure references**: Refer to curves and panels by line style, marker shape, or position (`the dashed curve with circle markers`, `the bottom-right panel`) rather than color names alone (`the red line`), *only* when those visual attributes are confirmed from the figure or plotting code.

---

## 3. Proof Exposition: Preventing "Lost in Proof" Syndrome

### 1. Open substantial proofs with a verified outline
When a proof spans multiple conceptual stages (roughly 180+ prose words or 4+ display blocks), open with 2–5 sentences explaining the architecture:
- Name the key decomposition or reduction (`We establish Theorem 3 in three steps: (1) a pointwise Bernstein bound for fixed $v$ (Lemma 2), (2) a peeling argument over $L_2$ shells (Lemma 3), and (3) homogeneous rescaling.`).
- In multi-parameter or constructive proofs, state the **order in which constants or events are chosen** (`We first fix a compact high-probability range for the common factor, next choose thresholds achieving tail separation on that range, and only afterward select the alternative fraction. This order avoids circular dependence among the constants.`).
- **Verification rule**: Every step named in an outline must correspond to an actual step in the proof body. Never prepend a generic outline you have not matched to the derivation.

### 2. Reductions vs. nested backward chains
- A single clean reduction (`To prove (12), it suffices by Markov's inequality to bound $\mathbb{E}[T_n^2]$.`) is natural and helpful—keep it.
- Avoid chaining 3–4 nested backward reductions (`To prove A it suffices to show B, which would follow from C provided D holds...`). Reorder auxiliary claims forward ($D \implies C \implies B \implies A$) or extract $D$ and $C$ as standalone lemmas.

### 3. Modularize lemmas and attribute lineage explicitly
- Factor a sub-argument into a standalone `Lemma` whenever it is used more than once or isolates a self-contained mechanism (e.g., norm comparability on a high-probability event, or a deterministic projection matrix inverse). Recap active assumptions inside each standalone lemma so readers consulting the appendix out of order know what is assumed.
- **Explicit lemma attribution** (prevents silent plagiarism or reviewer confusion):
  - **Borrowed**: `\begin{lemma}[Lemma 3.9 of \cite{kanagawa2018}]` — state under the source's exact hypotheses and omit the proof.
  - **Adapted**: `\begin{lemma}[Adapted from Lemma 5.16 of \cite{vandegeer2000}]` — state clearly in 1 sentence before or inside the proof what changed (e.g., weakening boundedness to sub-Gaussianity) and prove the modified step.
  - **New**: state and prove directly.

### 4. Local notation scoping ("information hiding") and justified inequalities
- Define local shorthands at the start of a proof (`For this proof, abbreviate $\mathcal{A}_{m,\epsilon} = \{...\}$`), and never reuse internal proof shorthands outside that proof as if they were global definitions.
- In multi-line `align` derivations, name the tool behind every non-trivial step (`by Cauchy--Schwarz`, `by Sobolev interpolation (14)`, `uniformly on $[-M, -\delta]$ by Mills' ratio`). Never write `"Clearly"` or `"Obviously"` to bridge a 4-line gap.
