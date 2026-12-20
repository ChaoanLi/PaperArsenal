---
name: paper-arsenal
description: Flagship autonomous research, 3-vendor adversarial verification, Socratic project alignment (`arsenal align`), terminal TUI & SSH web observability (`arsenal top` / `arsenal serve`), and manuscript acceptance engine bundling all 6 skills (`paper-arsenal`, `academic-writing`, `paper-workbench`, `paper-rigor`, `code-release`, `peer-anchor`) across Windows, macOS, Linux, and Slurm HPC.
---

# `paper-arsenal` (`arsenal` v2.1.0 — Autonomous Research, Scientific Evidence, Narrative & Audit Loop)

Use `arsenal` (`python -m arsenal`, with `foundry` preserved as a backward-compatible alias) as the single self-contained command center across Windows laptops, macOS/Linux workstations, and Slurm HPC clusters. All 6 skills (`paper-arsenal`, `academic-writing`, `paper-workbench`, `paper-rigor`, `code-release`, `peer-anchor`) are bundled in-box.

> **Cold-Start Agent Onboarding**: If a user gave you a repository link or asked you to set up PaperArsenal for their workspace, read [`AGENT_GUIDE.md`](../../AGENT_GUIDE.md) first: run `arsenal align --discover --json` (read-only), ask up to 5 adaptive pre-filled questions to align stage/venue/exemplars/autonomy/boundaries, and write `ALIGNMENT.md` before executing changes.

## Core Everyday Commands
- **Socratic Discovery & Alignment**: `arsenal align [--dir <workspace>] [--discover] [--defaults]`
- **Interactive PI Terminal Console**: `arsenal` (bare command in TTY) or `arsenal chat` (`/align`, `/register`, `/loop`, `/backlog`, `/diff`, `/daemon start`, `/portal`, `/roundtable`)
- **Terminal-Native Observability (Zero Browser Needed on SSH!)**: `arsenal top` (full-screen 5-tab ANSI dashboard with `results.tsv` sparklines & colorized diffs) · `arsenal watch` (`tmux`/log-safe event tail)
- **Token-Protected SSH-to-Browser Live Preview**: `arsenal serve` (loopback `127.0.0.1` + `?token=...` auth, auto-forwarded in VS Code / Cursor Remote-SSH)
- **One-Command 6-Skill Harmonizer**: `arsenal harmonize --project-dir <dir> --venue ICML --draft`
- **Continuous `autoresearch` + `ARIS` Team**: `arsenal autopilot --continuous [--max-cycles 100 --max-agent-calls 300 --max-gpu-hours 48]`
- **Specialist Craft, Rigor & Positioning**: `arsenal craft structure|math-diet|preserve-theorems` · `arsenal lit` · `arsenal cite` · `arsenal formal` · `arsenal table-compile` · `arsenal fig-lint` · `arsenal ratchet` · `arsenal lifecycle` · `arsenal submission` · `arsenal brief` · `arsenal doctor` · `arsenal storage`
