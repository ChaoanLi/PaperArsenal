# Research and revision protocol

These are instructions for authors and agents. Several steps require human judgment. See the [CLI examples](../docs/CLI_REFERENCE.md) and [implementation index](../CAPABILITIES.md).

## Before changing a manuscript

Confirm scope, target venue, protected files, budget and permission to use model providers. Before a structural overhaul, retargeting or response to reviews, take a snapshot and verify it with `arsenal archive verify`. Check the snapshot manifest for exclusions. Back up raw data separately.

```sh
arsenal archive create --project-dir . --tag v0-baseline --mode pre_submit_overhaul
```

Keep scratch notes, databases, HTML workbenches and files over 1 MB out of `paper/`. Use `.foundry/` for machine state. Keep experiment code and release copies outside the manuscript tree.

## Build the evidence before writing

1. Freeze the question, identification design and inclusion criteria in `protocol.md` with `arsenal lit init-protocol`. Log bounded search tracks and screening reasons with `arsenal lit log-search`.
2. Retrieve full text with `arsenal cite fetch`. Record quotes, page or theorem locators, assumptions and limitations using `arsenal lit add-evidence`. Use `AUTHOR_ORIGINAL_FINDING` for the source's own result. Use `CITED_PRIOR_CLAIM` for a secondary attribution. Keep the `PRIMARY_SOURCE_REQUIRED` trace open until the original is verified, then use `arsenal lit resolve-trace`. Keep `AGENT_INFERENCE` separate from source claims.
3. Preserve disagreements in `contradictions.md`. Mark unsupported sentences `[EVIDENCE NEEDED]`. A single paper's omission does not establish a field gap. Require at least three logged database searches and two verified evidence families through `arsenal lit check-gap` before considering a field-wide claim.
4. Organize related work by shared assumptions with `arsenal lit taxonomy` and `arsenal cite audit-related-work`. Before locking prose, run `arsenal lit cold-audit` in a fresh session without the writing history. Inspect the source passages yourself.

## Compare revisions and prepare for reuse

- Before writing, compare five to ten recent, verified target-venue TeX sources with `arsenal calibrate-tex`. Consider abstract math, introduction headings and questions in context. Avoid adding boilerplate to satisfy a count. See [peer comparison](../docs/DESIGN_PLAYBOOK_AND_REFERENCES.md).
- Check theorem assumptions against proofs. Recompute headline numbers from saved results, including denominators and rounding. Document seeds, data access and a minimal reproduction command. Test it from a clean checkout.
- For a major revision, keep the original for an order-swapped comparison. Inspect the [overhaul workflow](../docs/LIFECYCLE_OVERHAUL_PLAYBOOK.md) before rebaselining.
- Before handing off a milestone, run `arsenal harmonize --project-dir . --venue ICML --ai-assisted` with the actual venue and disclosure setting. Inspect the printed workbench and checkpoint paths, resolve must-fix items and record any unavailable checks. Prepare the briefing with `arsenal brief`. Review the submission and code export manually.
