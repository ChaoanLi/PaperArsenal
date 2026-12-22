---
name: paper-arsenal
description: Use the PaperArsenal CLI to inspect a research workspace, review a LaTeX draft, track revisions and monitor experiments.
---

# PaperArsenal

Check `arsenal --version` first. If missing, follow the [installation guide](https://github.com/ChaoanLi/PaperArsenal#quickstart).

Before non-trivial work, give an **In Your Own Words** playback in three bullets.

- **Goal** — Describe the intended result.
- **Problem** — Explain what currently prevents it and flag assumptions.
- **Success Check** — Name the observable evidence that will show the work succeeded.

Continue reversible trials under `.foundry/` without waiting for playback approval. Use `arsenal rules` for scoped checks, `arsenal company` for handoffs, `arsenal rd` for quarantined proposals and `arsenal mcp` for local tool access.

- For onboarding, follow the [agent guide](https://github.com/ChaoanLi/PaperArsenal/blob/main/AGENT_GUIDE.md). Start with `arsenal align --dir . --discover --json`. Confirm projects, venues, examples, protected files and budgets before registering.
- For an audit, run `arsenal check` in the trusted project directory. Inspect the reported paths and explain blockers and unavailable checks. Reports are written to disk.
- For tracking, use `arsenal register` to record the baseline, then `arsenal progress`, `arsenal history` or `arsenal top`. Treat readiness and revision scores as heuristics.
- Before using `arsenal autopilot --continuous`, agree on provider access, execution permissions and budgets. Inspect `arsenal autopilot --help` and specify the project and limits. Review any kept changes before applying them to source.
