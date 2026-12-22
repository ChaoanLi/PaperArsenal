# PaperArsenal

Revise a LaTeX paper, trace its claims to data, and see how it compares with recent work at your target venue.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-dark.svg">
  <img alt="PaperArsenal" src="docs/assets/hero-light.svg" width="100%">
</picture>

[Chinese](README.zh-CN.md) · [Try the browser checker](https://chaoanli.com/PaperArsenal/#checker) · [Install](#install) · [CLI reference](docs/CLI_REFERENCE.md)

## What it does

[Research departments](docs/COMPANY_ARCHITECTURE.md) share scoped checks, verified handoffs, local evidence search and PI-approved improvements through the CLI and MCP.

### Write & revise

Clarify notation and proof steps. Review edits side by side offline, apply approved changes and generate a point-by-point response to reviewers.

### Verify evidence

Trace a table entry to a CSV row or JSON value, including rounding. Record quotations and source locations with `arsenal lit`. Check structure, references, figures and code together with `arsenal check`.

### Review & iterate

`peer-anchor` builds a frozen cohort of recent papers from **your target venue**. Compare revisions against the same papers from journals such as JASA, AoS, Management Science and SIAM/ASA JUQ or conferences such as ICML, NeurIPS and ICLR. For proposals, use awards from the target NSF or NIH program.

Your agent host runs blind reviews. **Peer win-share** is the fraction of peers your draft outranks, measured separately for scientific value and evidence credibility. Pairwise comparisons in both orders reveal which objections tipped the decision.

For venues with a calibration model, `peer-anchor` also estimates P(Accept). The current [ICLR model](docs/DESIGN_PLAYBOOK_AND_REFERENCES.md) is illustrative. [P-Accept](https://github.com/mikutyan4/P-Accept) inspired the comparison method.

### Release & observe

Check reuse instructions with `arsenal submission check-reuse --project-dir .`. Export selected files and scan for identifying paths and secrets. Track reviews, diffs and Slurm jobs from a terminal or browser.

## Bundled skills

| Skill | What it does | When to use it |
| --- | --- | --- |
| [academic-writing](skills/academic-writing/SKILL.md) | Refines prose, notation and proof structure | Drafting a theorem or explaining an experiment |
| [paper-workbench](skills/paper-workbench/SKILL.md) | Shows diffs and applies approved edits | Responding to reviewers |
| [paper-rigor](skills/paper-rigor/SKILL.md) | Checks reported numbers against results and code | After rerunning an analysis |
| [peer-anchor](skills/peer-anchor/SKILL.md) | Compares drafts against a fixed cohort | Assessing venue fit or measuring a revision |
| [code-release](skills/code-release/SKILL.md) | Audits Python and R code and builds a leak-checked ZIP | Packaging a double-blind supplement |
| [paper-arsenal](skills/paper-arsenal/SKILL.md) | Coordinates project setup, revisions and experiments | Managing a research workspace |

## Install

### CLI with pip

Use a Python 3.10+ virtual environment with Git on your path.

```sh
python -m pip install git+https://github.com/ChaoanLi/PaperArsenal.git
```

The CLI works on its own. Add a plugin for the six agent skills.

### Claude Code plugin

Run inside Claude Code.

```text
/plugin marketplace add ChaoanLi/PaperArsenal
/plugin install paper-arsenal@paper-arsenal
```

### Codex plugin

From a checkout of this repository, use a Codex CLI that supports `codex plugin add`.

```sh
codex plugin marketplace add .
codex plugin add paper-arsenal@paper-arsenal
codex plugin list
```

## Quickstart

In a trusted project containing `paper/main.tex` or `main.tex`, run the local audit. No agent or cluster is needed.

```sh
arsenal --version
arsenal check
```

1. Open the printed **HTML Diff** path. For `paper/main.tex`, it’s `.foundry/reports/workbench.html`. For `main.tex` at the root, look in the sibling `.foundry_<project>/reports/` directory.
2. Check the inferred venue. The fallback is ICML. Override it with `arsenal check --venue JASA`. A completed audit exits with `0` on pass or `2` for blockers or failed checks.
3. To track revisions, run `arsenal register --venue JASA` with your venue, then `arsenal progress`. Registration records a baseline snapshot and a SQLite ledger entry.

## How the revision loop works

```text
arsenal register -> baseline + SQLite ledger
                            |
arsenal autopilot --continuous
        |
        v
   select task -> executor prepares trial
        ^                 |
        |       +---------+----------+
        |       |                    |
        |   edit checks       experiment review
        |   blind A/B, B/A    local CPU or Slurm
        |       |                    |
        +-- record keep, discard or deferral
```

- **Check the edit.** The loop checks theorem formulas and factual claims. By default, a hard style ratchet rejects edits that add questions or `Why...` headings to the introduction or increase the count of flagged clichés. Venue or peer rules can also block added inline math in the abstract.
- **Run a blind duel.** The executor cannot judge its own edit. For long revisions, multi-scale review separates structural changes from individual passages. The trial must win every comparison in both orders.
- **Run experiments.** Set agent-call and GPU-hour budgets. The loop tracks Slurm submissions and collects results. Recognized quota and infrastructure failures defer work without counting as failed research attempts.
- **Inspect the history.** In a separate Git repository under `.foundry/`, the loop commits kept trials and rolls back discards. `results.tsv` logs both. Review the diff before applying changes to your source.

For stage-by-stage checks from topic selection through release, use `arsenal run`.

## Observability

| Command | What you see |
| --- | --- |
| `arsenal top` | Live terminal dashboard over SSH with reviews, diffs and compute jobs. Use `--once` for one frame. |
| `arsenal serve` | Token-protected web dashboard bound to `127.0.0.1` by default. |
| `arsenal progress` | Checklist, blockers, revision milestones and any matching peer results. |

## Limits

- Automated checks can miss proof errors, citation problems and identifying details.
- Continuous mode can send text to providers, run code and submit jobs. Configure agent CLIs, permissions and budgets first.
- The revision score is a heuristic. Peer win-share needs at least six usable peers. Neither predicts acceptance.

[Agent setup](AGENT_GUIDE.md) · [Research workflow](handbook/SUPERVISOR_PLAYBOOK.md) · [Slurm](docs/HPC_DEPLOYMENT.md) · [Checks and tests](CAPABILITIES.md) · [Citation](CITATION.cff) · [MIT license](LICENSE)
