# Deterministic Verification Benchmark (`RESULTS.md`)

PaperArsenal's front-door audit (`arsenal check` and `skills/paper-rigor/scripts/number_trace.py`) executes deterministic, offline Python checks with exact `Decimal` arithmetic, cell-coordinate LaTeX tabular parsing, and strict project-root path containment.

## 1. End-to-End Miniature Monte Carlo Audit (`arsenal check --demo`)

Reproduce locally with zero API keys or network calls:

```sh
arsenal check --demo
arsenal check --demo --demo-fixed
```

Verified by `tests/test_synthesis_and_provenance.py::test_arsenal_check_demo_catches_planted_errors_and_passes_fixed_control`:

| Fixture Case | Planted Defect / Condition | Expected Verdict | Observed Verdict | Exit Code |
|---|---|---|---|---:|
| `tab1_ols_clean` (clean cell) | `Table 1` reports `94.4%`; `coverage.csv` (`OLS,clean`) = `0.9440` (`472/500`) | `VERIFIED` | `VERIFIED` | — |
| `tab1_ols_heavy` (stale cell vs. updated abstract) | `Table 1` reports `64.2%` while abstract says `58.0%`; `coverage.csv` (`OLS,heavy_tail`) = `0.5800` (`290/500`) | `CONTRADICTED` (`must_fix`) | `CONTRADICTED` (`must_fix`) | `2` |
| `tab1_huber_clean` & `tab1_trimmed_clean` (swapped rows) | `Huber` (`95.2%`) and `Trimmed mean` (`94.8%`) reversed relative to `0.9480` (`474/500`) and `0.9520` (`476/500`) | `CONTRADICTED` (`must_fix`) | `CONTRADICTED` (`must_fix`) | `2` |
| `tab1_huber_heavy` (clean cell) | `Table 1` reports `95.4%`; `coverage.csv` (`Huber,heavy_tail`) = `0.9540` (`477/500`) | `VERIFIED` | `VERIFIED` | — |
| Undefined cross-reference | `Figure~\ref{fig:missing_diagnostics}` lacks matching `\label{...}` | `broken_reference` `[AW903]` (`must_fix`) | `broken_reference` `[AW903]` (`must_fix`) | `2` |
| Clean negative control (`--demo-fixed`) | All 5 table cells + 2 small-sample ($n = 10$) boundary claims aligned to `coverage.csv` and figure reference fixed | `0` blockers (`DRAFT_PASS`) | `0` blockers (`DRAFT_PASS`) | `0` |

## 2. Adversarial Defect & Negative-Control Regression Matrix

| Check Surface | Adversarial Positive Test | Negative Control | Enforcing Test |
|---|---|---|---|
| Browser percentage checker (`docs/index.html`) | `19 of 20 cases (94.8\%)` caught (`95.0% != 94.8%`); `[EVIDENCE NEEDED: ...]` flagged | `19 of 20 cases (95.0\%)` and `% 3/4 (12\%)` emit 0 errors | `tests/test_browser_checker.py::test_browser_checker_matches_style_counts_and_rounds_ratios` |
| Venue-aware abstract math (`docs/index.html`) | ML Conference profile flags inline `$x$` in abstract as a style note | Statistics / Math / OR profile (`JASA / AoS / MS / JUQ`) emits 0 abstract-math warnings | `tests/test_browser_checker.py::test_browser_checker_matches_style_counts_and_rounds_ratios` |
| Cell-coordinate & swapped-row guard (`number_trace.py`) | Catches swapped `A`/`B` rows (bound, `table_label`-only, and selector-only), `A` vs `A_baseline` / `A\_baseline` identifier collisions, duplicate-tabular labels, `\iffalse...\fi` inactive TeX, integer-prefix matches (`94` vs `94.9%`), `\multicolumn` cells, and missing `\label` | Identical table (including via `\input{...}`) with `A -> 94.8%` and `B -> 95.1%` passes `ROUNDING_CONSISTENT` | `tests/test_synthesis_and_provenance.py::test_cell_coordinate_provenance_adversarial_matrix` |
| Manifest path containment & schema guard (`number_trace.py`) | Rejects `../` path traversal, absolute paths, `{}` empty manifests, and `{"traceEvents": []}` unrelated files (both explicit and auto-discovered `trace.json`) | Valid in-project `trace.json` certifies `manifest_certified` | `tests/test_synthesis_and_provenance.py::test_manifest_containment_and_empty_schema_rejection` |
| Theorem math preservation (`craft preserve-theorems`) | Changing quantifiers or inequality exponents blocks candidate promotion | Prose edits preserving theorem math pass | `tests/test_structure_math_and_skills.py::test_math_diet_and_theorem_preservation_lock` |
| Seed working-paper prototype (`arsenal synthesize --scaffold`) | Certifies 3/3 pilot table cells while `cold_evidence_audit` blocks unresolved `[EVIDENCE NEEDED: ...]` obligations | Refuses non-empty `--out-dir` without `--overwrite` | `tests/test_synthesis_and_provenance.py::test_multi_anchor_synthesis_modes_captcha_safety_and_seed_scaffold` |

## 3. Rounding Policy & Limitations

- **Rounding tie policies**: The single-file browser checker (`docs/index.html`) uses exact integer `ROUND_HALF_UP` (`1/8 = 12.5% -> 13%`, flagging `12%`). Python's `number_trace.py` accepts both `decimal.ROUND_HALF_UP` and `decimal.ROUND_HALF_EVEN` (banker's rounding, standard in R and IEEE-754) so tables exported from either R or Python round-to-even pipelines are not falsely rejected on `.5` ties.
- **Peer win-share & synthesis heuristics**: `peer-anchor` measures relative pairwise win-share against a frozen target-venue cohort, and `arsenal synthesize` computes exploratory portfolio-overlap and venue-fit heuristics. Neither is a calibrated acceptance probability.
- **Slurm scheduler testing**: Midnight `sacct` windows, job-ID rollover guards, and uncertain-submission grace periods are tested against mocked schedulers in CI.
