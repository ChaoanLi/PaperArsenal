# Reviewing a major revision

Start with the [archive and evidence protocol](../handbook/SUPERVISOR_PLAYBOOK.md). Identify which claims, reviewer requests and source files must survive the revision.

1. Inspect `arsenal lifecycle policy pre_submit_overhaul` for a new draft. For a decision letter, use `arsenal lifecycle classify-letter` and check the proposed mode against the actual decision.
2. Run `arsenal lifecycle reverse-outline` on the original TeX. Identify the question, main claim, supporting result and limitation in each section. Keep a copy of the original outline.
3. Revise a separate copy. Use `arsenal lifecycle crosswalk` with both TeX paths and check moved proofs, references, changed assumptions and obligations manually.
4. Compare the two drafts in both orders. Keep evaluator instructions and the [peer cohort](DESIGN_PLAYBOOK_AND_REFERENCES.md) fixed. Inspect the inputs required by `arsenal lifecycle compare-gate --help`. Record dissent and any missing evidence.
5. Rebaseline only after reviewing the comparison and resolving mandatory findings. Run the [layer checks](LAYERED_WRITING_CONSTRAINTS.md) as you polish the revision.
