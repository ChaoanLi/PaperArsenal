# PaperArsenal

Check a LaTeX draft against its evidence, review revisions, and prepare code that readers can reuse.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-dark.svg">
  <img alt="PaperArsenal" src="docs/assets/hero-light.svg" width="100%">
</picture>

[Chinese](README.zh-CN.md) · [Try the browser checker](https://chaoanli.com/PaperArsenal/) · [CLI reference](docs/CLI_REFERENCE.md)

## What it does

- **Review a draft.** Inspect structure, bibliography issues, figures and code warnings in an HTML report. Open the source to decide which findings need action.
- **Trace a claim.** Record quotes and locators with `arsenal lit`, or use [paper-rigor](skills/paper-rigor/SKILL.md) to compare reported numbers with JSON or CSV results.
- **Prepare a release.** Check reuse instructions with `arsenal submission check-reuse` and scan an export for identifying paths and other leaks.

## Quickstart

Use Python 3.10+ and Git in an activated virtual environment. Run these commands from a trusted project with `paper/main.tex` or `main.tex`. No agent or cluster is required.

```sh
python -m pip install git+https://github.com/ChaoanLi/PaperArsenal.git
arsenal --version
arsenal check
```

Open the printed **HTML Diff** path. For `paper/main.tex` the report is normally `.foundry/reports/workbench.html`. For a top-level manuscript, look in the sibling `.foundry_<project>/reports/` directory. A completed audit returns 0 on pass or 2 for blockers or failed checks. Verify the inferred venue, which falls back to ICML. To override it, run `arsenal check --venue JASA`.

To track revisions, run `arsenal register --venue JASA` with your target venue, then `arsenal progress`. Registration writes a baseline snapshot and ledger entry. Keep a separate backup.

## How the optional revision loop works

```text
register -> SQLite ledger (baseline, queue, budgets, events)
               |
autopilot --continuous -> select task -> executor prepares trial
               ^                           |
               |              +------------+-------------+
               |              |                          |
               |          edit checks            experiment review
               |              |                  local or Slurm
               |       other roles judge          wait for results
               |       A/B in both orders                |
               |              |                          |
               +---- record outcome <---- keep, discard or defer
```

The executor cannot judge its own edit. A kept trial updates a working copy under `.foundry/`. Review the diff before promoting it to your source. The separate `arsenal run` command advances a project through stage checks from topic selection to release.

## Limits

- Checks can miss errors. They do not establish proof correctness, verify every citation or guarantee anonymity. PDF inspection and Lean verification need additional tools.
- The continuous loop needs configured agent CLIs and can send material to providers, run code and submit jobs. Review permissions and budgets first.
- Readiness summarizes checks. The revision score is a heuristic. Only an imported ICLR model result shows an estimated P(Accept). [Peer comparison](docs/DESIGN_PLAYBOOK_AND_REFERENCES.md) requires separate reviews against a fixed target-venue cohort. Neither predicts publication or citations.

[Agent setup](AGENT_GUIDE.md) · [Research workflow](handbook/SUPERVISOR_PLAYBOOK.md) · [Slurm](docs/HPC_DEPLOYMENT.md) · [Checks and tests](CAPABILITIES.md) · [Citation](CITATION.cff) · [MIT license](LICENSE)
