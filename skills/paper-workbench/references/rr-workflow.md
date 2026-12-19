# Journal Revise-and-Resubmit (R&R) Workflow Guide

When `mode` is `"revise_and_resubmit"`, follow these discipline rules to keep multi-round journal revisions accurate, private, and traceably linked to reviewer concerns.

---

## 1. Execution Order (Freeze Results Before Prose)

Never draft manuscript claims or response-letter promises for experiments or theorems that do not yet exist:
1. **Intake & Comment Register**: Transcribe the Editor (`ED-*`), Associate Editor (`AE-*`), and Referee (`R1-*`, `R2-*`) reports **verbatim** into `review.json`'s `comments` array. Never paraphrase away a hard sub-question.
2. **Reasoned Disposition (Not Blind Obedience)**: Every reviewer request requires a **reasoned disposition**—not automatic compliance if a requested change is mathematically invalid, out of scope, or contradicts another referee. State clearly whether you **Agree & Implement**, **Clarify / Scope Existing Result**, or **Respectfully Decline with Evidence**.
3. **Method $\rightarrow$ Code $\rightarrow$ Experiments $\rightarrow$ Prose**: Run new simulations, proofs, or real-data checks in the code repository first. Verify new output CSVs with `paper-rigor` (`number_trace.py`) before generating `edit` proposals in `review.json`.
4. **Keep Reviews Private**: Store `revision/` or `reviews/` (containing decision letters, referee reports, `review.json`, `review.html`, and `decisions.json`) outside Git commits (add `reviews/` and `revision/` to `.gitignore`).

---

## 2. Point-by-Point Response Letter Architecture

Avoid sycophantic apologies (*"We deeply apologize for our confusing failure..."*) or scientifically inaccurate concessions. Structure every `reply_draft` in four concise parts:

1. **Core Concern & Position**: Acknowledge the technical question directly and state your scientific position in the first sentence.
2. **Evidence**: Cite the specific theorem, lemma, simulation table, or mathematical counterexample addressing the point.
3. **Action Taken (or Reason for Declining)**: State exactly what changed in the manuscript—or why the original formulation is retained—quoting the updated sentence or formula concisely when helpful.
4. **Exact Manuscript Location**: Name the section, page/equation/table label (e.g., `Section 4.2, Theorem 3, and Table 2`). Never claim *"We added an experiment"* unless the experiment output and applied manuscript patch exist in `receipt.json`.
