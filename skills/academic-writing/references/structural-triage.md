# Structural Triage Playbook: Notation, Proof Reorganization, and Empirical Checks

When a passage resists plain, direct writing, the root cause is rarely vocabulary. Polished transitions cannot rescue colliding symbols, tangled proof dependencies, or an untested empirical claim.

Whenever prose revision alone would require hand-waving, separate **safe prose cleanup** (apply immediately) from **structural proposals** (report under `[Triage]` for author decision). Structural changes that alter theorem boundaries, `\label` anchors, global notation, or experimental claims are **proposals**, never silent edits, unless the user explicitly authorized restructuring.

---

## 1. Notation and Symbol Hygiene (`[Triage: Notation]`)

Evaluate notation by **overlapping scope and cognitive load**, not rigid mechanical counts. Reusing $C$ for local constants in separate proofs or $i, j$ as summation indices across disjoint sections is standard and harmless. Escalate only genuine friction:

### When to escalate
1. **Same-scope symbol collision**:
   - The same letter denotes two active objects in overlapping equations or proofs (e.g., $m$ denoting Sobolev smoothness order in Assumption 1 and emulator sample size or number of hypotheses in Section 3; $K$ denoting both the kernel function and fold count; $X$ denoting both a single $d$-vector and the $n \times d$ design matrix).
2. **Use-before-definition or distant cold definitions**:
   - A norm $\|\cdot\|_n$, asymptotic relation $\asymp$, or space $\mathcal{N}_\Phi(\Omega)$ appears pages before its definition, or 15 local appendix symbols are dumped into Section 1 and unused for 12 pages.
3. **Multi-tier accent and subscript overload**:
   - Symbols such as $\widetilde{\widehat{\theta}}_{n,m,\lambda}^{(k)}(x_{i_j})$ strain visual parsing.
   - *Caution*: Before proposing to drop a hat, tilde, or subscript, verify its mathematical role—$\widetilde{\widehat{\theta}}_n$ may distinguish a bias-corrected estimator from the pilot estimator $\widehat{\theta}_n$! Propose either a one-sentence convention suppressing ubiquitous indices (`While \hat{f} and \lambda depend on n, we omit the subscript n unless needed for clarity`) or operator notation (`(\mathcal{U}_{n,r} A)_I`).

### Internal check before proposing a symbol rename
List the symbol's canonical meaning, definition site, active sections, colliding object, proposed replacement, and every equation/theorem/supplement file that would need updating.

---

## 2. Theorem and Proof Reorganization (`[Triage: Math / Proof Structure]`)

### Diagnostic triggers and safe remedies

1. **Monolithic unmapped proof**:
   - *Symptom*: A single proof runs across multiple pages mixing deterministic identities, concentration bounds, and boundary cases with no intermediate milestones.
   - *Proposal*:
     - Draft a 3–4 sentence stage outline at the top of the proof (matched strictly to the existing steps).
     - Identify 1–3 self-contained intermediate bounds that can be factored into standalone `Lemma`s.
     - Suggest whether routine technical verification belongs in the Appendix/Supplement while keeping a short illuminating special case, decomposition, or proof sketch in the main text (subject to target venue norms).

2. **Overloaded theorem statement**:
   - *Symptom*: A theorem statement runs 15+ lines because it defines three auxiliary quantities inline and bundles distinct regimes into one sentence.
   - *Proposal*:
     - Move object definitions ($\operatorname{BIAS}$, $\operatorname{VAR}$, threshold $\widehat{t}$, event $\Xi_\epsilon$) *before* `\begin{theorem}`.
     - Prefer clean numbered clauses `(i)`, `(ii)`, `(iii)` inside one unified theorem when results share the exact same standing assumptions (splitting into three separate theorems can bloat cross-references and duplicate hypotheses); split into separate theorems only when the underlying assumptions or conceptual messages genuinely differ.

3. **Opaque technical assumption**:
   - *Symptom*: An abstract high-level condition drops into Section 3 with `"Under mild regularity conditions..."` and zero indication of which concrete models satisfy it.
   - *Proposal*: Ask whether a concrete sufficient condition (e.g., bounded design density, quasi-uniform grid, Matérn spectral decay, Gaussian factor structure) is known or provable in a short supplementary proposition, or whether the main theorem should be stated directly under the concrete condition.

### Dependency checklist before reordering any math
- Check standing assumptions versus local lemma hypotheses.
- Verify constant and event selection order so no circular dependency is created.
- Verify that quantifier order ($\forall \exists$ vs. $\exists \forall$) and uniformity (`sup` inside vs. outside $\mathbb{P}$) remain identical.
- Preserve all `\label` and `\ref`/`\eqref` targets unless the user approves re-labeling.

---

## 3. Empirical Gaps and Statistically Sound Experiment Proposals (`[Triage: Empirical Evidence]`)

Defensive hedging in methods or simulation prose often signals an **evidence gap**:
- *"Although our theory assumes Gaussian errors / independent tests / known smoothness, the method is generally robust in practice..."* (with no simulation column testing it)
- *"Performance is insensitive to the choice of tuning parameter $\lambda$..."* (evaluated at a single tuned or oracle $\lambda$)
- *"The algorithm is highly scalable to massive datasets..."* (with neither complexity analysis nor runtime timings)

### First question: Do we need an experiment at all? (Core-claim alignment & zero-experiment option)
1. **Check alignment with core contributions**: Verify that the majority of experiments directly test the paper's **claimed core contributions** against essential baselines rather than wandering into disconnected side phenomena while leaving a primary claim lightly supported. Also check whether **failure cases or breakdown regimes** are shown honestly (in the main text or Appendix); manuscripts that display only cherry-picked successes lose reviewer trust, especially in generative, vision, or complex modeling tasks.
2. **Do not propose experiments to fill a quota**: Often the cleanest fix for an over-broad sentence is **narrowing the prose claim** to match existing evidence (`"Under Gaussian errors, Table 1 shows..."`, `"With \lambda selected by GCV, coverage remains..."`, or discussing untested regimes as open extensions). Propose a new experiment **only** when narrowing the claim would weaken a core thesis of the paper.

### Statistical design rigor when proposing minimal checks (1–3 max)
Whenever you do propose a supplementary numerical check, make sure its experimental design is statistically sound:

1. **Isolate tail effects from variance inflation**:
   - When adding a heavy-tailed Student-$t_\nu$ stress check alongside $N(0, \sigma^2)$ noise (e.g., $\nu = 3$ or $\nu = 4$), **standardize to match variance**: draw $\varepsilon_i = \sigma \sqrt{(\nu - 2)/\nu}\, T_i$ with $T_i \sim t_\nu$ (so for $\nu = 3$, $\varepsilon_i = (\sigma/\sqrt{3}) T_i$ has variance $\sigma^2$, not $3\sigma^2$!). Also note whether finite fourth moments required by the theory fail at $\nu \le 4$, framing the run explicitly as a beyond-theory robustness stress test.
2. **Account for Monte Carlo uncertainty**:
   - With $B$ replications at nominal coverage $p = 0.95$, the Monte Carlo standard error is $\sqrt{p(1-p)/B}$ ($\approx 0.010$ at $B = 500$, $\approx 0.007$ at $B = 1000$). Never diagnose `0.938` at $B = 500$ as systematic theoretical breakdown without checking Monte Carlo SE!
3. **Prevent test-set leakage in tuning sensitivity checks**:
   - Separate oracle rates ($\lambda = c n^{-1}$) from data-driven selectors (GCV, $K$-fold CV), give competing baselines comparable tuning budgets, and never tune hyperparameters on held-out evaluation data.
4. **Distinguish approximate crossover regions and empirical scaling**:
   - Finite parameter grids ($\rho \in \{0, 0.2, 0.4, 0.6, 0.8\}$) identify an *approximate crossover region* (with error bars), not an exact analytical threshold. Wall-clock timings on finite $n$ illustrate *empirical runtime scaling* on specified hardware, complementing rather than proving asymptotic complexity.

### Concise reporting format for `[Triage]` items

```markdown
### Diagnostic Triage
- **[Notation]** Symbol `$m$` denotes Sobolev smoothness in Assumption 1 (L74) and emulator run count in (12) (L218) within the same proof scope. *Proposal*: Keep `$m$` for smoothness and rename emulator runs to `$N$` across Sections 2--3.
- **[Proof Structure]** The proof of Theorem 2 (L310--425, ~620 words, 8 displays) mixes empirical-to-$L_2$ norm comparability with the main bias bound. *Proposal*: Add a 3-step outline at L311 and consider extracting L335--368 as a standalone norm-comparability lemma.
- **[Empirical Evidence]** Section 4.2 claims insensitivity to `$\lambda$`, while Section 5 reports GCV only. *Options*: (a) Narrow L245 to state that GCV tuning is used throughout without claiming general insensitivity (0 new runs), or (b) add a compact sensitivity check varying `$\lambda / \hat{\lambda}_{\mathrm{GCV}} \in \{0.25, 0.5, 1, 2, 4\}$` on Setting 1.
```
