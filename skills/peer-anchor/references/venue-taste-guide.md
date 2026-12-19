# Venue Taste & Editorial Screening Guide (Journals, Conferences & Grants)

Different scientific venues optimize for fundamentally different decision funnels and veto criteria. Use this reference alongside the deterministic **Venue Taste Card** (`taste_card.json`).

---

## 1. Decision-Process Structural Differences

| Venue Class | Decision Funnel | Primary Veto / Desk-Reject Triggers | What Moves Competitiveness Most |
| :--- | :--- | :--- | :--- |
| **Theory-First Statistics & Probability Journals** (*AoS*, *Bernoulli*) | Editor $\rightarrow$ AE screen $\rightarrow$ 2–3 deep technical referees (multi-month R&R) | Routine extension of known rates under *stronger* assumptions; missing minimax lower bound or necessity discussion; unproved remainder uniformity | Removing an assumption previously thought necessary; establishing sharp minimax phase transitions or non-trivial proof machinery |
| **Methodology & Applied-Driven Statistics Journals** (*JASA T&M*, *JASA ACS*, *JRSS-B*, *Biometrika*, *Technometrics*, *AOAS*, *JBES*) | Co-Editor / AE desk-reject (~30–45%) $\rightarrow$ referee rounds $\rightarrow$ mandatory **JASA ACS Reproducibility** review | **No substantive real-data or physical/engineering application** (synthetic-only drafts face high AE desk-reject risk at *JASA* and *Technometrics*); opaque tuning; missing reproducible code | Pairing clean methodological theory with a motivating real dataset or computer experiment where existing estimators demonstrably fail |
| **INFORMS Management Science & OR Journals** (*Management Science*, *Operations Research*, *M&SOM*) | Department Editor (DE) / AE desk-reject (~40–55%) $\rightarrow$ 2–3 referees $\rightarrow$ mandatory **INFORMS Data & Code Disclosure** | **Pure math/algorithmic formalism without concrete managerial, operational, or economic decision insight**; opening with heavy notation before motivating the decision-maker's trade-off; missing real archival/field/platform data or calibrated operational case study; bloating main body (>32–36 double-spaced pages) instead of moving technical proofs to the Electronic Companion | Opening with a sharp operational/economic decision tension, extracting explicit managerial takeaways alongside theorems/regret bounds, and validating counterfactual policy value on real or calibrated operational data |
| **Applied Math & UQ Journals** (*SIAM/ASA JUQ*, *SIAM J. Sci. Comput.*) | Editor $\rightarrow$ AE $\rightarrow$ 2–3 math/computational referees | Conflating observation noise, surrogate approximation error, and structural model discrepancy; missing computational complexity / scaling analysis | Rigorous error-source decomposition + realistic PDE/simulator benchmark demonstrating cost-accuracy Pareto gains |
| **Top ML Conferences** (*ICLR*, *NeurIPS*, *ICML*, *AISTATS*) | One-shot 3–4 reviewer score + AC discussion (~25–32% accept; high single-shot committee variance) | Over/under page limit; weak/untuned baselines; overclaiming complex math whose gain disappears against a well-tuned simple baseline (**Safe-Toy trap**) | Crisp 2–3 sentence problem hook, clean comparative ablations, self-contained figures/tables, and honest failure-case analysis |
| **Federal Research Grants** (*NSF DMS / CISE*, *NIH R01*) | Ad-hoc + Panel triage (Intellectual Merit + Broader Impacts; or NIH Importance + Rigor/Feasibility) $\rightarrow$ PO portfolio selection | Bold Aims with **zero preliminary feasibility evidence**; interdependent Aims where Aim 2 collapses if Aim 1 fails; missing/generic NSF Broader Impacts | Independent Aims, concrete preliminary simulation/prototype results proving feasibility for each Aim, and explicit fallback strategies |

---

## 2. Limitations Evaluators Must Disclose Honestly

1. **Accepted-Only Non-Identifiability ($f_0$ Gap)**: Observing $K=10$ published journal papers or funded NSF awards characterizes the positive distribution $f_1(s)$, not the rejected submission distribution $f_0(s)$. Always present Tier A standing as *comparative win-share against published/funded peers*, never as an oracle acceptance probability.
2. **Line-by-Line Proof Correctness**: Language-model evaluators assess mathematical framing, assumption plausibility, and visible proof architecture, **not** formal theorem-prover verification of subtle measure-theoretic bugs. Flag subtle proof steps for human verification.
3. **Grant Panel Portfolio & Track-Record Effects**: Public NSF/NIH award abstracts correspond to Project Summaries rather than 15-page Project Descriptions, and real funding panels also weigh investigator track record, budget balance, and programmatic portfolio priorities outside document text alone.
