# Resolving conflicting editing instructions

[The authority module](../foundry/canon/authority_hierarchy.py) assigns priorities to editing guidance. Use this order when preparing a revision.

| Priority | What to consult |
|---|---|
| T0 | The author's explicit boundaries, evidence, theorem assumptions and protected files |
| T1 | Verified recent sources from the target venue |
| T2 | Writing and figure guidance relevant to this edit |
| T3 | Execution, review and recovery procedures |
| T4 | Preflight and submission suggestions |

An author's scope restriction takes priority over a stylistic preference. A reviewer should flag an ambiguous denominator for clarification. Changing prose to hide the discrepancy would compromise the result.

The automated checks cover selected patterns. For example, `measure_manuscript_taste_profile` counts introduction questions, headings beginning with Why, inline math in abstracts and sentences with multiple semicolons. Inspect the context before editing. These counts cannot determine authorship or scientific quality.

See [the research protocol](../handbook/SUPERVISOR_PLAYBOOK.md) and [the revision checks](LAYERED_WRITING_CONSTRAINTS.md).
