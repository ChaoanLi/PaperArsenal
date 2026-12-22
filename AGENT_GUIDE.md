# Set up PaperArsenal for a research workspace

Start with the [10-second demo](README.md#try-the-10-second-demo). The Python package supplies the `arsenal` executable. Plugins supply instructions and scripts for an agent host. You can use the CLI alone.

## Optional host plugins

In Claude Code, add the GitHub marketplace and install the plugin.

```text
/plugin marketplace add ChaoanLi/PaperArsenal
/plugin install paper-arsenal@paper-arsenal
```

With a Codex CLI that supports `codex plugin add`, run these commands from a checkout of this repository.

```sh
codex plugin marketplace add .
codex plugin add paper-arsenal@paper-arsenal
codex plugin list
```

The [Claude marketplace](.claude-plugin/marketplace.json) and [Codex marketplace](.agents/plugins/marketplace.json) point to the repository root. Both use [skills/](skills/). Restart the host if its skill list is stale. Check that the host can run `arsenal --version` in its own environment.

## Onboard a project

1. From the workspace, run `arsenal align --dir . --discover --json`. This probes the environment and suggests projects without registering them. Treat inferred venues, paths and tool availability as hints.
2. Ask up to five questions to resolve missing details. Confirm active projects and goals, venues, exemplars, permissions and budgets, and protected files or layout-only work.
3. Run `arsenal align --dir .` interactively, or pass `--answers-json answers.json` with the agreed answers. This writes `.arsenal/ALIGNMENT.md` and `.arsenal/alignment.json` and normally registers selected projects. Use `--no-register` for a contract only.
4. Review the contract, snapshots and [research protocol](handbook/SUPERVISOR_PLAYBOOK.md). Set explicit execution limits when launching a loop. Confirm provider access and compute permissions before sending text or running jobs.
5. Use `arsenal progress` or `arsenal top --once` to inspect state. Report skipped or unavailable checks alongside findings.

## Choose a skill

| Task | Instructions |
|---|---|
| Coordinate a workspace and review revisions | [paper-arsenal](skills/paper-arsenal/SKILL.md) |
| Edit mathematical prose and inspect structure | [academic-writing](skills/academic-writing/SKILL.md) |
| Review proposals and apply selected changes | [paper-workbench](skills/paper-workbench/SKILL.md) |
| Check numbers against results | [paper-rigor](skills/paper-rigor/SKILL.md) |
| Inspect code for reproducibility and identifying details | [code-release](skills/code-release/SKILL.md) |
| Plan blinded comparisons against matched peers | [peer-anchor](skills/peer-anchor/SKILL.md) |

## State directory layout

| Purpose | Default location | Notes |
|---|---|---|
| Workspace alignment contract | `<workspace>/.arsenal/alignment.json` & `ALIGNMENT.md` | Enforced by `arsenal autopilot` (`advise`, `copilot`, `overnight`, budgets, `protected_paths`) |
| Per-project audit reports & trial worktrees | `<project>/.foundry/reports/` & `<project>/.foundry/candidates/` | Redirected to `~/.foundry/reports/<project>` on Overleaf git-sync roots; add `.foundry/` and `.arsenal/` to `.gitignore` |
| Department rules, R&D proposals & FTS5 index | `<project>/.foundry/rd/` & `<project>/.foundry/knowledge.sqlite` | PI-approved rules in `.foundry/rd/promoted_rules.json` gate `arsenal rules verify` and `arsenal autopilot` |
| Global project ledger & vendor quota cooldowns | `~/.foundry/state/ledger.sqlite` | Shared across registered projects under `--home` |
| Private synthesis prototypes (`--scaffold`) | `~/.arsenal/private/synthesis/` | Outside project repositories by default |
