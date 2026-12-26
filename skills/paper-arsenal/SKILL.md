---
name: paper-arsenal
description: Use the PaperArsenal CLI to inspect a research workspace, review a LaTeX draft, track revisions and monitor experiments.
---

# PaperArsenal

Check `arsenal --version` first (`2.2.0+`). If missing, follow the [installation guide](https://github.com/ChaoanLi/PaperArsenal#try-the-10-second-demo).

Before non-trivial work, give an **In Your Own Words** playback in three bullets.

- **Goal** — Describe the intended result.
- **Problem** — Explain what currently prevents it and flag assumptions.
- **Success Check** — Name the observable evidence that will show the work succeeded.

Continue reversible trials under `.foundry/` without waiting for playback approval. When executing multi-step revisions across sessions or sub-sessions, issue scoped work orders via `arsenal company work-order`, check mandatory rules with `arsenal rules verify`, verify handoff packets with `arsenal company verify-handoff`, and use `arsenal mcp` or `arsenal search` for local evidence lookup rather than dumping long chat transcripts.

- For onboarding, follow the [agent guide](https://github.com/ChaoanLi/PaperArsenal/blob/main/AGENT_GUIDE.md). Start with `arsenal align --dir . --discover --json`. Confirm projects, venues, examples, protected files and budgets before registering.
- For an audit, run `arsenal check` in the trusted project directory. Inspect the reported paths and explain blockers and unavailable checks. Reports are written to disk.
- For tracking, use `arsenal register` to record the baseline, then `arsenal progress`, `arsenal history` or `arsenal top`. Treat readiness and revision scores as heuristics.
- Before using `arsenal autopilot --continuous`, agree on provider access, execution permissions and budgets. Inspect `arsenal autopilot --help` (including `--final-cold-gate`) and specify the project and limits. Review any kept changes before applying them to source.
- For zero-memory 3-vendor blind evaluation and anti-accretion checks, use `arsenal arena {panel,duel,tournament}` and `arsenal craft abstract-bloat`.
- For privacy-preserving local-to-HPC persistent cockpit bootstrap on a new laptop, run `arsenal remote connect --host <ssh-alias> --sync-git-identity`.
