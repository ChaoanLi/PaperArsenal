---
name: paper-arsenal
description: Use the PaperArsenal CLI to inspect a research workspace, review a LaTeX draft, track revisions and monitor experiments.
---

# PaperArsenal

Check `arsenal --version` first. If missing, follow the [installation guide](https://github.com/ChaoanLi/PaperArsenal#quickstart).

- For onboarding, follow the [agent guide](https://github.com/ChaoanLi/PaperArsenal/blob/main/AGENT_GUIDE.md). Start with `arsenal align --dir . --discover --json`. Confirm projects, venues, examples, protected files and budgets before registering.
- For an audit, run `arsenal check` in the trusted project directory. Inspect the reported paths and explain blockers and unavailable checks. Reports are written to disk.
- For tracking, use `arsenal register` to record the baseline, then `arsenal progress`, `arsenal history` or `arsenal top`. Treat readiness and acceptance estimates as heuristics.
- Before using `arsenal autopilot --continuous`, agree on provider access, execution permissions and budgets. Inspect `arsenal autopilot --help` and specify the project and limits. Review any kept changes before applying them to source.
