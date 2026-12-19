# Scientific, Statistical, and Code-to-Paper Rigor Checks

These checks target substantive technical discrepancies that lexical style linters cannot see. Treat every mismatch as an evidence-backed finding (`Location in Paper` $\leftrightarrow$ `Location in Code/Data` $\rightarrow$ `Action: Fix Paper | Fix Code | Narrow Claim`).

---

## 1. Code-to-Paper Traceability Matrix

Inspect the **effective runtime configuration** (CLI entrypoints, config files, and shell runners—not dead defaults):

| Manuscript Statement | Exact Implementation Check | Frequent Failure Mode |
| :--- | :--- | :--- |
| **Objective / Estimator Formula** | Signs, $1/n$ vs. $1/(2n)$ penalty scaling, centering/standardization of $X$ and $y$, boundary weights | Penalty parameter $\lambda$ in code absorbs a factor of $n$ or $2$, shifting theoretical rate comparisons |
| **Named Numerical Routine** | Quadrature rule, linear solver (`cholesky` vs. `lstsq` ridge jitter), optimizer stopping tolerance | Paper states exact projection or Gaussian quadrature; code uses coarse grid trapezoidal rule or adds `1e-4 * I` jitter |
| **Design & Randomization Loop** | Whether covariates $X_i$ or simulator design points are generated **once outside** or **re-drawn inside** the $B$-replication loop | Paper states *"fixed design $x_1,\ldots,x_n$"* while code re-draws $X$ on every Monte Carlo replication |
| **Tuning & Data Leakage** | Whether cross-validation, bandwidth selection, or normalization is refitted strictly inside each training split | Pre-standardizing full dataset or tuning baseline hyperparameters on a narrower grid than the proposed method |
| **Reported Metric & Uncertainty** | Aggregation (`mean` vs. `median`), root-MSE vs. MSE, SD across replications vs. Monte Carlo SE ($\mathrm{SD}/\sqrt{B}$) | Table caption says *"standard errors in parentheses"* when code prints raw standard deviations across replications |

---

## 2. High-Consequence Statistical & UQ Validity Checks

1. **Marginal vs. Conditional / Pointwise vs. Simultaneous Coverage**:
   - Confirm that marginal coverage $\mathbb{P}(Y_{n+1} \in \widehat{C}(X_{n+1})) \ge 1 - \alpha$ (conformal / predictive) is never described in prose as conditional coverage $\mathbb{P}(Y_{n+1} \in \widehat{C}(x) \mid X_{n+1} = x) \ge 1 - \alpha$, and pointwise confidence intervals at fixed $x_0$ are never described as uniform/simultaneous confidence bands over $x \in \Omega$.
2. **Minimax Optimality Quantifier Compatibility**:
   - Verify that upper bound $\sup_{\theta \in \Theta} R(\widehat{\theta}, \theta) \le C r_n$ and minimax lower bound $\inf_{\widetilde{\theta}} \sup_{\theta \in \Theta} R(\widetilde{\theta}, \theta) \ge c r_n$ use the **same loss function, norm, parameter space $\Theta$, observation model, and parameter-dependence regime** (e.g., $d$ fixed vs. $d \to \infty$).
3. **Constants Depending on Asymptotic Indices**:
   - Check theorem statements and proof steps for constants $C$ that tacitly depend on dimension $d$, condition number $\kappa$, or horizon $T$ when the prose claims high-dimensional or uniform scaling.
4. **UQ Source Separation**:
   - In computer-experiment and inverse-problem manuscripts, distinguish **observation noise** ($\varepsilon_i$), **emulator/surrogate approximation error** (GP posterior variance given finite simulator runs $N$), and **structural model discrepancy** ($\delta(x)$ between simulator and physical truth).
5. **Equivalence & Non-Significance Fallacies**:
   - Flag passages that infer *"Method A and Method B perform identically"* or *"the bias vanishes"* solely from a non-significant $p$-value ($p > 0.05$) at small replication count $B$ without reporting the confidence interval width or paired Monte Carlo SE.
