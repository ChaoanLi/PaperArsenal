# First-Principles Authority Hierarchy & Autonomous Recovery Protocol

## 1. Why Flat Prompt Rules Degrade Manuscripts

Feeding an AI agent thirty equal-weight writing blogs, skimmability checklists, and autonomous-agent instructions causes **rule dilution**: a generic blog tip (*"add guiding rhetorical questions and bold mini-headings so skimmers don't get lost"*) overrides how real accepted **ICML**, **JASA**, or **Management Science** papers are actually written (*zero `$...$` math in the Abstract, zero `Why...` subheadings in the Introduction, declarative scholarly sentences*).

PaperArsenal resolves every conflict by **backward induction** from the ultimate goal of an academic project:

$$\text{Long-Term Citations} \implies \text{Target-Venue Acceptance (AC/AE/Referee Trust)} \implies \text{Manuscript \& Code Quality} \implies \text{PI Scientific Will}$$

Every rule and external source in PaperArsenal belongs to an explicit **5-Tier Precedence Pyramid (`T0 > T1 > T2 > T3 > T4`)** implemented in [`foundry/canon/authority_hierarchy.py`](../foundry/canon/authority_hierarchy.py) (`arsenal canon --hierarchy`). A lower tier can **never** override a higher tier.

---

## 2. The 5-Tier Precedence Pyramid (`T0 > T1 > T2 > T3 > T4`)

| Tier | Authority Layer | Core Invariants & Sources | Conflict & Enforcement Rule |
|---|---|---|---|
| **`T0`** | **Constitutional Scientific Integrity & Explicit PI Will** | 1. Original files untouched (`v0` SHA-256 lock; `layout_only` = strictly read-only).<br/>2. `Decimal`-exact prose-to-JSON/CSV parity & honest negative/boundary results.<br/>3. `100%` theorem/assumption math & quantifier preservation + Lean 4 `#print axioms`.<br/>4. Primary full-text citation grounding.<br/>5. **PI Monotonic Anti-AI Taste Bans**: never add rhetorical `?` questions to Abstract/Introduction, never chop Introductions into `\paragraph{Why...}` blocks, never inject AI clichés (`delve`, `pivotal`, `unleashing`, `seamlessly`), semicolon chains, or defensive throat-clearing. | **Hard mechanical pre-judge gate** (`verify_monotonic_style_and_taste_ratchet`). Violations are rolled back before blind judging and logged to `.foundry/taste_echo_log.jsonl`. |
| **`T1`** | **Empirical Target-Venue Accepted `.tex` Exemplars** | Quantitative 23-feature distribution measured directly on $K = 5\text{--}10$ recent accepted `.tex` sources of the **exact target venue** (e.g., ICML Spotlights: `0` Abstract `$...$` formulas and `0` Intro `\paragraph` blocks; JASA: `6--7` main sections + `<=5`-entry Supplement Proof Navigator). | **Overrides all generic writing guides (`T2`–`T4`)**. If a generic guide suggests bold mini-headings where `T1` venue `.tex` exemplars use continuous paragraphs, `T1` wins. |
| **`T2`** | **Task-Filtered Master Scholar & Lab Standards** | Injected **only for the active task type** (zero cross-task prompt clutter):<br/>- *Prose & Proofs*: Terence Tao, Halmos/Knuth/Higham, Gopen & Swan, Princeton Z-Lab `writing-guide`.<br/>- *Figures & Tables*: Princeton Z-Lab `figure-guide`, Kaiming He `booktabs`+`siunitx`, Claus Wilke & Okabe-Ito.<br/>- *Experiments & Code*: Hamming/Alon falsification, Morris ADEMP, Dwork Reusable Holdout, Mineault *Good Research Code*, Simon Peyton Jones 5-year reuse hook. | Compiled per action via `compile_task_filtered_authority_brief(action_type, venue)`. Math-Diet prescriptions explicitly forbid touching locked `\begin{theorem}` blocks. |
| **`T3`** | **Autonomous Execution & Verification Harnesses** | `karpathy/autoresearch` (Git `keep`/`discard`), `wanshuiyin/ARIS` (cross-model review memory), `steveyegge/beads` (DAG task splitting), `mikutyan4/P-Accept` (blind comparative calibration), Cardiff 6-file vault. | **Strictly invisible to manuscript prose.** Governs scheduling, recovery, and verification only — never injects agent rubric jargon into `.tex`. |
| **`T4`** | **Community Preflight Checklists & Submission Routing** | OpenReview/TPMS keyword & cover-letter routing, `arxiv-latex-cleaner` `%` comment scrubbing, arXiv `14:01 ET` submission checklist, banned-dataset & README hygiene checks. | Executed at preflight (`arsenal check` / `arsenal submission`), silenced whenever in tension with `T0`–`T2`. |

---

## 3. Five Autonomous Resilience & Recovery Guarantees

Real multi-day HPC runs face API quota windows, `120,000+` character manuscripts, and multi-section restructuring tasks. [`foundry/autopilot/engine.py`](../foundry/autopilot/engine.py) enforces five production recovery rules without relaxing scientific rigor:

1. **Quota Exhaustion Never Counts as Scientific Failure**:
   - `classify_agent_failure()` separates `QUOTA_EXHAUSTED` (`429`, usage/credit limits, capacity overload) and `TRANSIENT_INFRA` (timeouts, network resets) from scientific rejections.
   - `VendorHealthRegistry` (`.foundry/vendor_health.json`) places an exhausted vendor into exponential cooldown and automatically fails over its swapped blind ballot to a healthy independent judge (`2/2` order-swapped `AB`/`BA` wins still required).
   - If all models are temporarily cooling down, the trial enters `DEFERRED_QUOTA_WAIT` (`WAITING_QUOTA_RECOVERY`) with **zero** increment to `attempt_count` or `no_improve_streak`, and automatically resumes once any vendor's cooldown expires.
2. **Multi-Scale Blind Review for `100,000+` Character Manuscripts**:
   - Edits whose focused diff fits within `7,500` characters use the fast single-window `2`-ballot swapped duel.
   - Large structural overhauls (e.g., `104k–125k` character JASA or Management Science manuscripts) automatically decompose into **`MACRO_STRUCTURE_OVERVIEW`** (Title, Abstract, full Section/Subsection word/theorem/float crosswalk, Opening & Closing) plus **section-aligned changed hunk clusters (`SECTION_CHUNK_1..k`)**, each evaluated via order-swapped blind ballots. No legitimate overhaul is ever dropped for exceeding a single prompt window.
3. **Zero Deadlock Between `Math-Diet` and `Theorem-Preservation`**:
   - `audit_math_cognitive_load()` measures multi-index density strictly outside formal `\begin{theorem|lemma|proposition|corollary|assumption}` blocks and restricts all Math-Diet prescriptions to surrounding prose intuition bridges and post-theorem remarks.
4. **Autonomous Reflection, Task Decomposition & Strategy Switching**:
   - Broad multi-section tasks (`>= 3` `\section` headings) that fail scientifically are automatically decomposed into surgical single-section child tasks (`SPLIT_INTO_SUBTASKS`).
   - Before exhausting a task's attempt budget, `_record_scientific_failure_with_autonomous_recovery()` diagnoses the failure cause and injects an explicit `STRATEGY_SWITCH` (`PROSE_BRIDGE_OUTSIDE_THEOREMS`, `DECLARATIVE_VENUE_PROSE`, `NARROW_TO_EXACT_DATA`, or `SURGICAL_SINGLE_PARAGRAPH`).
   - One stubborn task never starves untried open tasks in the same project.
5. **Strict Separation of `TRUE_PI_DECISION_ONLY` vs. Agent-Solvable Work**:
   - Routine LaTeX, layout, rounding alignment, prose clarity, and section splitting are resolved autonomously across vendor rotations; only genuine human-ownership questions (irreconcilable raw-data denominator ambiguity, theorem-claim changes, missing paywalled datasets, or final AI disclosure) escalate to `PI` review.
