# Interpreting revision and peer scores

## What changed between drafts?

`arsenal progress` summarizes the checklist and the seed and kept trials in `.foundry/results.tsv`. Discarded trials do not become milestones. Readiness counts passed or executed checks as one and partial or drafted checks as 0.6. It excludes checks skipped by scope. With no applicable checks the uncapped value is 100%. Blockers cap readiness at the larger of 20 and 90 minus eight points per blocker. Review the scope even when the bar is full.

The **revision score** is a heuristic for inspecting one project's history. [The implementation](../foundry/progress.py) starts with a fixed venue prior (0.24 for unknown venues), converts it to log odds, subtracts 0.38 per blocker and adds one of two terms.

- With a positive review score `r`, add `0.48 * (r - 6.2)`.
- Otherwise add `0.11 * (passed_checks - 5)`. Historical rows lack check counts, so their adjustment is zero. Without trial rows the current checklist supplies the count.

Convert back with the logistic function, multiply by 100 and cap at 1 and 96. These constants are tuning choices. A larger score does not establish a higher probability of publication. The JSON fields `p_accept_series`, `current_p_accept_pct` and related milestone fields retain their legacy names for compatibility. `arsenal check` uses its own verifier pass fraction, scaled to ten checks for this score.

## How does a draft compare with its target venue?

The idea of blind comparison with accepted papers comes from [P-Accept](https://github.com/mikutyan4/P-Accept). The [peer-anchor workflow](../skills/peer-anchor/SKILL.md) selects recent work for a specific venue or program. Verify the papers, dates and text coverage yourself. A match may contain only an abstract. Keep the same cohort and rubric across drafts.

| Target | Reference set and review emphasis |
|---|---|
| ICML or NeurIPS | Accepted papers from that conference. Compare novelty, analysis and empirical baselines. |
| JASA | Choose Theory and Methods or Applications and Case Studies. Examine inference and assumptions or data and interpretation. |
| Management Science | Compare decisions, operational evidence and managerial implications. |
| SIAM/ASA JUQ | Compare uncertainty propagation, error analysis and numerical validation. |
| Funding program | Compare funded award summaries for that program. Examine aims, feasibility and contingency plans. |

These are prompts for reviewers. They carry no official venue endorsement. The host supplies independent reviews. With fewer than six selected peers the workflow reports descriptive checks only.

For each permutation, the fraction of peers ranked below the draft is `1 - (rank - 1) / K`. Average these fractions separately for scientific value V and evidence credibility H. [The composite](../skills/peer-anchor/scripts/pa_core/stats.py) averages their arithmetic and harmonic means. Pairwise duels are reported separately. A set of accepted papers or funded awards alone cannot identify acceptance odds.

Only the bundled ICLR profile adds an **illustrative P(Accept) estimate**. It applies the logistic function to `-2.42 + 3.35 * (V + H) / 2 + logit(target_prior) - logit(0.318)`. There is no validation dataset or reproducible fit in this repository. Do not transfer that model to another venue.

`progress` looks for a matching `positioning.json` under `.foundry/peers/`, then `reviews/`, then one directory below `reviews/` (newest first). It reports this result separately as `peer_comparison`. Verify the source path and draft identity before interpreting it. Use `compare-runs --strict-frozen` for paired changes. The dashboard cannot infer which revision a separate review evaluated.
