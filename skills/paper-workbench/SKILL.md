---
name: paper-workbench
description: Build an interactive offline HTML review and revise-and-resubmit (R&R) workbench for LaTeX or Markdown manuscripts. Categorizes proposed edits and triage items by severity and reviewer ID, renders side-by-side diffs with KaTeX math and three-part rationale cards (why, evidence, downstream consequences), exports author decisions to JSON, applies approved patches deterministically via exact context hashes, and generates point-by-point response letters and latexdiff PDFs.
---

# Paper Workbench (Interactive HTML Review & R&R Suite)

Use `paper-workbench` whenever a manuscript revision involves **multiple coordinated edits, coauthor review, or a formal journal Revise-and-Resubmit (R&R)** where sequential one-by-one chat proposals are too slow and hard to inspect in context.

> **Golden Rule**: Never overwrite manuscript `.tex`/`.md` files or response letters without author approval. Present all proposed edits and triage findings in one categorized, offline HTML workbench so the author can inspect every visual diff, rationale, and downstream impact at once, approve/reject/annotate in the browser, and apply approved changes deterministically.

---

## Four-Step Workbench Pipeline

### Step 1 — Assemble `review.json` (`aw.review/1`)
1. For a **pre-submission draft overhaul** (`mode: "draft_review"`): run `academic-writing` (`audit_manuscript.py --follow-inputs`) and/or `paper-rigor` (`number_trace.py`), and group proposed edits and structural triage items into `review.json` conforming to `schemas/aw.review.v1.json`.
2. For a **journal Revise-and-Resubmit** (`mode: "revise_and_resubmit"`): read [references/rr-workflow.md](references/rr-workflow.md). Log every editor and referee point verbatim in `comments` with stable IDs (`ED-1`, `AE-1`, `R1-1`, `R2-1`), freeze method/code/experiment updates *before* drafting prose claims, and attach `addresses: ["R1-1"]` + `reply_draft` to each proposal.
3. Every `edit` proposal **must** include:
   - Exact context anchors (`anchor.before`, `anchor.target`, `anchor.after` — copied verbatim from the source file; line numbers are navigation hints only),
   - **Why (`why`)**: the concrete logical ambiguity, reviewer concern, or exposition flaw in the original passage,
   - **Evidence Basis (`evidence_basis`)**: the exact CSV row/column, theorem/assumption label, or original scope supporting the edit,
   - **Downstream Consequences (`consequences`)**: ripple effects on abstracts, theorem assumptions, or response letters (`build_review_html.py` also automatically scans the project and appends deterministic repeat-number and cross-reference sites!),
   - **Declared Deltas (`declared_deltas`)**: whenever an edit intentionally updates a numeric literal, citation, macro, or mathematical expression, declare the exact `-`/`+` token delta so the post-apply integrity gate verifies that *only* authorized evidence changed.

### Step 2 — Compile & Validate the Single-File HTML Workbench
```bash
python "<skill>/scripts/build_review_html.py" review.json \
  --project-root . \
  --out reviews/review-workbench.html

python "<skill>/scripts/validate_html.py" reviews/review-workbench.html
```
- Save generated `.html`, `review.json`, and `decisions.json` inside a gitignored `reviews/` or `revision/` workspace (or outside the repository) so review artifacts never pollute manuscript commits.
- Point the author to `reviews/review-workbench.html`. In the browser, the author can:
  - Filter by **Category** (`Evidence & Claims`, `Math & Proofs`, `Structure`, `Figures & Tables`, `Citations`, `Prose`) or **Reviewer ID** (`AE-1`, `R1-2`, with a live disposition coverage bar),
  - Toggle between **Rendered Math (KaTeX)** and **Raw LaTeX Diff**,
  - Click **Accept / Reject / Defer** (or bulk-accept low-risk prose polish; math/number/protected edits always require individual review), add notes, and click **Export `decisions.json`**.

### Step 3 — Dry-Run & Deterministically Apply Approved Decisions
```bash
# 1. Dry-run preview (verifies review_sha256, source SHA-256, dependencies, conflicts, and unified diff)
python "<skill>/scripts/apply_decisions.py" review.json decisions.json --project-root . --dry-run

# 2. Atomic apply + declared-delta evidence gate + optional R&R response letter
python "<skill>/scripts/apply_decisions.py" review.json decisions.json \
  --project-root . \
  --apply \
  --receipt reviews/receipt.json \
  --response-letter reviews/response_letter.tex
```
- `apply_decisions.py` refuses stale `decisions.json` files whose `review_sha256` does not match `review.json`, refuses fuzzy/ambiguous anchors, enforces `requires` and `conflicts`, preserves `LF`/`CRLF` line endings, and automatically rolls back if `_vendor/aw_lint` detects any undeclared mutation to math, numbers, citations, labels, macros, logical qualifiers, or protected text.

### Step 4 — Marked-Changes PDF (`latexdiff`)
For R&R resubmissions, generate a clean redline PDF against the submitted Git tag (`--math-markup=whole` by default to prevent `align` breakage in mathematical manuscripts):
```bash
python "<skill>/scripts/latexdiff_runner.py" main.tex --old-rev submitted-v1 --out reviews/changes.pdf
```

---

## Requirements & Outputs
- **Requirements**: Python 3.10+ standard library only (`latexdiff` + TeX distribution optional for Step 4 PDF redlines).
- **Outputs**: Self-contained CSP-hardened `review-workbench.html`, `receipt.json`, unified `.patch`, and optional `response_letter.tex` / `changes.pdf`.
