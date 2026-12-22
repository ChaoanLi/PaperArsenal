# CLI reference

The Python package installs `arsenal`, `paper-arsenal` and `foundry`. Use `python -m arsenal` with the same arguments when the executable is outside your PATH. Put global options such as `--home`, `--scratch` and `--profile` before the command.

## Inspect a project

Run from the project root. Replace sample paths and venues with your own. These examples are independent.

```sh
arsenal align --dir . --discover --json
arsenal check
arsenal check --venue JASA --json
arsenal check --strict-submission
arsenal craft structure paper/main.tex
arsenal craft math-diet paper/main.tex
arsenal fig-lint --tex paper/main.tex --pdf paper/main.pdf --venue icml
arsenal cite audit-bib --tex paper/main.tex --bib paper/refs.bib --venue jasa
arsenal cite ingest-inbox --project-dir .
arsenal submission preflight paper/main.tex --venue icml --ai-assisted
arsenal submission check-reuse --project-dir .
```

`check` runs a draft audit unless you request strict submission checks. Inspect verifier statuses and the generated `harmonized_review.json`, `harmonized_checkpoint.md` and `workbench.html`. A strict check also enables AI-assisted disclosure checks. The audit does not perform live DOI verification. Generated reports may contain manuscript text. Keep them private.

## Research departments

Run from a project root or add `--project-dir PATH` after the subcommand. Commands return JSON. Verification exits nonzero on a mandatory blocker. See the [architecture](COMPANY_ARCHITECTURE.md) for the evidence model.

```sh
arsenal rules list
arsenal rules resolve --department independent_audit --stage review --venue ICML --file paper/main.tex
arsenal rules verify --department editorial_math_craft --stage revision --file .foundry/candidates/main.tex --baseline-tex paper/main.tex --candidate-tex .foundry/candidates/main.tex
arsenal company org
arsenal company work-order --department editorial_math_craft --stage revision --objective "Revise the introduction while preserving theorem statements" --input paper/main.tex --output .foundry/candidates/main.tex
arsenal company verify-handoff --work-order order.json --packet packet.json
arsenal search "confidence intervals" --kind evidence --limit 5
arsenal rd status
arsenal rd scout "figure accessibility" --channel github --allow-network
arsenal rd propose --spec-json proposal.json
arsenal rd evaluate RFC_ID
arsenal rd approve RFC_ID --approver PI
arsenal rd rollback RULE_ID
arsenal mcp --print-config
arsenal mcp --project-dir .
```

Save the work order JSON as `order.json`. Repeat `--file`, `--input`, `--output` or `--fact` as needed. Rule selection includes declared outputs and any explicit files. A packet contains `order_id`, `playback` (goal, problem, success_check, assumptions), `output_artifacts` (relative paths mapped to SHA-256), `writes` (paths) and `rule_receipts` (the verifier's receipts array). Pass attributed reviews to `rules verify --audit-receipts reviews.json` as a JSON array.

The proposal JSON requires `observed_problem`, `primary_sources` (array), `target_department`, `proposed_rule_card` (a card from `rules list` with a new ID and scope), `regression_pass_fixture` and `regression_fail_fixture`. Use the returned RFC ID for evaluation and approval. Omit `--allow-network` for an offline query check.

Search kinds are `evidence`, `vault`, `playbook` and `rd`. The CLI includes the configured scratch vault. MCP searches the project only. Use the printed `mcpServers` entry with JSON clients. For Codex TOML, use the same command and arguments under `[mcp_servers.paper-arsenal]`.

## Track revisions

Registration records a baseline in the project and a project entry in the home ledger. Use a unique project ID. The terminal and web dashboards read project state. The demo uses sample data.

```sh
arsenal register . --id draft --venue JASA
arsenal progress draft
arsenal history draft --lang zh
arsenal top --demo --once
arsenal top --once --tab 2
arsenal watch --once
arsenal serve
arsenal autopilot --status
arsenal status
```

See [score definitions](DESIGN_PLAYBOOK_AND_REFERENCES.md). Use [the Slurm guide](HPC_DEPLOYMENT.md) for remote access. The [terminal previews](assets/arsenal-top-preview.svg) show the built-in demo fixture.

### PI steering

```sh
arsenal steer draft --pause
arsenal steer draft --guidance "Focus on the theoretical argument."
arsenal steer draft --executor astra
arsenal steer draft --effort high
arsenal steer draft --resume
arsenal directive draft "Clarify the proof of Lemma 2."
```

Use one option per command, or use `/steer` and `/directive` in the console. A pause blocks new calls, including focused console chat, and promotions while the controller keeps polling and harvesting Slurm jobs. Resume preserves the other settings. Guidance persists across restarts until replaced. Guidance that conflicts with T0 integrity rules receives a `REJECTED` receipt with a reason and leaves prior guidance in effect. Executor choices are `astra`, `opus` and `carbon`. Effort choices are `low`, `medium` and `high`. Both settings apply only to the executor.

`top`, `serve` and `progress` show effective controls and pending tasks. Use `status` for receipt history. One-time directives move from `RECEIVED` to `EFFECTIVE` at a checkpoint. Retries stay effective. Resolution marks the task `COMPLETED`, and terminal failure records `REJECTED` with a reason.

### Shared vendor cooldowns

Projects using the same ledger share vendor and model cooldowns. Each project retains its own call and GPU budgets. Each blind review unit requires valid ballots from the configured number of distinct judges. Missing quorum defers the trial without charging a scientific attempt or increasing the no-improvement streak.

After an authentication or configuration failure, the vendor becomes eligible for another call after 30 minutes. Set `ARSENAL_CONFIG_REPROBE_SEC` to a positive number of seconds to change the interval. Run `arsenal steer --reset-vendor opus` to clear that vendor's configuration blocks across projects immediately. Quota cooldowns retain their own expiry.

The controller imports each existing `.foundry/vendor_health.json` once, keeps the latest live expiry per vendor and model, and leaves the files untouched. The SQLite `agent_invocations` table records vendor, model, effort, role, latency, retries and available CLI token counts.

## Compare, revise and export

`run` checks the ordered project stages. The default `autopilot` path scans registered projects. Its `--continuous` mode can invoke external models and execute experiments. Inspect `arsenal run --help` and `arsenal autopilot --help` before launching either command. Set the project, cycle limit, agent-call budget and GPU-hour budget explicitly.

```sh
arsenal archive list --project-dir .
arsenal calibrate-tex --peers-dir .foundry/peers/tex_src --venue ICML --candidate paper/main.tex
arsenal formal scaffold paper/main.tex --out-dir formal
arsenal formal check-lean proofs/MainTheorem.lean --theorems main_thm
arsenal git status
arsenal git branch . --name arsenal/revisions
arsenal git sync-overleaf . --out ../overleaf_tree
arsenal autopilot --project draft --continuous --lean-mode require --max-agent-calls 100
arsenal harmonize --project-dir . --venue ICML --draft
arsenal submission export-release --project-dir . --release-toml release.toml --export-dir ../anonymous_bundle
```

Supply peer sources and a release allowlist yourself. Inspect scaffolded Lean statements and fill proof holes before verification. Use fresh output directories and inspect every exported file. A leak scan only catches known patterns.
