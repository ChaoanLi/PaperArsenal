# Venue and Document-Register Profiles

Academic exposition principles (epistemic honesty, fixed technical referents, clear assumptions, readable proofs) hold everywhere, but **structural density norms vary substantially across venues and document types**. All numerical lint thresholds are defined in a single canonical configuration file: [../assets/profiles.json](../assets/profiles.json).

---

## Choosing the Right Profile

| Profile (`--profile`) | Target Venues / Contexts | Structural & Heading Strategy |
| :--- | :--- | :--- |
| **`stats-journal`** *(default)* | *Annals of Statistics*, *JASA*, *Biometrika*, *JRSS-B*, *Bernoulli*, *JMLR*, *Statistica Sinica*, *Technometrics* | Favor continuous multi-paragraph exposition under `\section` and `\subsection`. Avoid `\subsubsection`, decorative `\paragraph` headers, and slide-style bullet lists. Move heavy empirical-process and remainder proofs to an Appendix or Supplement while keeping problem decompositions and illuminating short proofs in the main text. |
| **`math-journal`** | *SIAM* journals, *SIAM/ASA JUQ*, *PTRF*, *Numerische Mathematik*, pure & applied math preprints | Prioritize explicit logical dependency order among definitions, lemmas, propositions, and theorems. Run-in `\paragraph` or italic stage headers (`\emph{Step 2: Tail separation.}`) inside long constructive proofs are welcome when they clarify stage structure. |
| **`or-management`** | *Management Science*, *Operations Research*, *M&SOM*, *JBES*, *Econometrica* (INFORMS `informs3` / `informs4`) | Open with a concrete operational, managerial, or economic decision tension before introducing formal notation. Pair main-body theorems/regret bounds with explicit managerial or policy takeaways; allow `\subsubsection` and run-in `\paragraph` locators in model and empirical sections while moving heavy technical proofs to the Electronic Companion (`e-companion`). |
| **`ml-conference`** | *NeurIPS*, *ICML*, *ICLR*, *CVPR*, *AISTATS*, *COLT*, *AAAI*, *KDD* | **Section-scoped skimmability (never over-steer!)**: Keep the **Abstract** free of undefined `$...$` formulas and Big-$O$ symbols (state scaling laws in plain English + concrete numbers for cold readers and OpenReview plain-text safety). Keep the **Introduction** as 4–5 continuous, cohesive paragraphs ending in a single `Contributions` block (avoid opening line-1 subheadings, repeated `Why... / Why...` `\paragraph` or `\textbf` blocks, and `(Q1)/(Q2)` rhetorical question barrages; use `0` or at most `1` central question). Reserve run-in `\paragraph{Datasets.}` locators for **Experiments** and **Related Work** (placed before Conclusion in 2–4 topic blocks when prior definitions are not prerequisite). Whenever $K \ge 4$ matched accepted `.tex` sources exist (`--peer-tex-dir`), let empirical peer section distributions override generic allowances. |
| **`supplement`** | Appendices and online Supplementary Materials | Fine-grained `\subsection` / `\subsubsection` organization, step-by-step algebraic derivations, standalone technical lemmas (with active assumptions recapped!), and additional simulation tables are expected. |
| **`proposal`** | NSF Project Summary / Description, NIH Specific Aims / Research Strategy | Evaluated on **vision + feasibility** rather than completed theorems alone. Keep forward-looking ambition framing (`long-term goal`, `central hypothesis`, run-in **Aim / Thrust** lead-ins) and enforce **claim $\leftrightarrow$ feasibility** pairing (attaching preliminary results, classical foundations, or fallback plans to bold aims). |
| **`snippet`** | Single pasted paragraph, abstract, or local theorem/proof edit in chat | Disables whole-document heading-density and connector-per-10k ratios so short excerpts do not trigger document-level warnings. |

---

## Automatic Inference Rules

When the user does not specify a profile:
1. If the input is a short pasted passage (< 350 words) rather than a full section or file, use `snippet`.
2. If inspecting a `.tex` project, check `\documentclass` and `\usepackage`:
   - `imsart`, `biometrika`, `jrss`, `jmlr2e`, or standard `article` targeting statistics journals -> `stats-journal`.
   - `siamart`, `siamonline`, `amsart` -> `math-journal`.
   - `informs3`, `informs4` -> `or-management`.
   - `neurips_*`, `icml*`, `iclr*`, `aistats*`, `IEEEtran` (conference) -> `ml-conference`.
   - Filename matching `*supp*`, `*appendix*` -> `supplement`.
3. Follow the target venue's official LaTeX template first whenever template requirements (such as required section names, structured abstracts, or numbered paragraphs) conflict with default preferences.
