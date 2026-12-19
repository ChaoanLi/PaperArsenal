---
name: paper-rigor
description: Verify factual, numerical, visual, and mathematical-statistical consistency across an academic manuscript, its figures, its result CSV/JSON files, and its simulation/analysis codebase. Replaces legacy paper-audit with data-backed figure-to-text checks, code-to-paper formula/parameter audits, statistical estimand/quantifier checks, and Decimal-exact numerical provenance tracing.
---

# Paper Rigor (Figure, Code, Statistical & Numerical Verification)

Use `paper-rigor` when a draft has computational experiments, proofs, or figures and you want to catch **factual contradictions, implementation mismatches, untraceable numbers, or silent statistical scope leaps** before submission or resubmission.

---

## Three Sequential Verification Passes

### Pass 1 — Numerical Provenance & Specificity Audit (`number_trace.py`)
Never trust coincidental 2-decimal matches across hundreds of CSV cells (`abs(v)` or global `1 - v` matching hides sign errors and achieves >99% false reassurance).
1. **Discovery Scan** (computes coincidental-match probability $p_{\text{coinc}}$ and flags multi-cell hits `AMBIGUOUS`):
   ```bash
   python "<skill>/scripts/number_trace.py" main.tex --results ../code/results --follow-inputs
   ```
2. **Exact Selector Verification** (against an explicit `trace.json` row+column selector manifest):
   ```bash
   python "<skill>/scripts/number_trace.py" main.tex --manifest trace.json --strict
   # Optional: emit LaTeX macros so tables/prose pull verified numbers by construction
   python "<skill>/scripts/number_trace.py" main.tex --manifest trace.json --emit-macros results_macros.tex
   ```

### Pass 2 — Figure-to-Text Verification (Data-First + Visual Check)
For every figure in the manuscript:
1. **Data-first check**: When the underlying CSV/JSON or plotting script is available, verify quantitative claims ("monotonic decrease in $n$", "lowest MSE across all $\rho$") directly on the numerical series.
2. **Visual asset check**: Read the rendered figure image/PDF directly (never from memory or caption text alone). Verify curve directions, crossovers, axis scales/log-transforms, legend labels, uncertainty bands ($\pm 1$ SE vs. $95\%$ CI), and panel letters `(a)`/`(b)` against every sentence referencing that figure. Distinguish what is visually decidable (ordering, slope sign) from third-decimal claims requiring CSV provenance.

### Pass 3 — Code-to-Paper & Statistical Estimand Audit
Read [references/scientific-checks.md](references/scientific-checks.md) and cross-check the live execution path of the codebase against the paper:
- **Algorithm & Formula Identity**: Does the code implement the exact objective, normalization ($1/n$ vs. $1/(n-p)$), kernel scaling, quadrature rule, and evaluation grid stated in the paper?
- **Protocol & Randomness Scope**: Do sample sizes $n$, noise parameters $\sigma^2$, replication counts $B$, hyperparameter grids, and **fixed-design vs. re-randomized design** placement (outside vs. inside the replication loop!) match the paper?
- **Statistical & Mathematical Validity**: Check marginal vs. conditional coverage, pointwise vs. simultaneous bands, minimax upper+lower bound quantifier compatibility, paired Monte Carlo standard errors, and hidden dependence of constants on the asymptotic index.

---

## Integration with `paper-workbench`
When proposing manuscript fixes for contradictions found by `paper-rigor`, emit `aw.review/1` items (`category: "evidence_claims"` or `"figures_tables"`, with explicit `declared_deltas` whenever correcting a mismatched number) so the author reviews and approves every factual correction in `paper-workbench`.
