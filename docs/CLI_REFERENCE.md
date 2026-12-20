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
arsenal submission preflight paper/main.tex --venue icml --ai-assisted
arsenal submission check-reuse --project-dir .
```

`check` runs a draft audit unless you request strict submission checks. Inspect verifier statuses and the generated `harmonized_review.json`, `harmonized_checkpoint.md` and `workbench.html`. A strict check also enables AI-assisted disclosure checks. The audit does not perform live DOI verification. Generated reports may contain manuscript text. Keep them private.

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

## Compare, revise and export

`run` checks the ordered project stages. The default `autopilot` path scans registered projects. Its `--continuous` mode can invoke external models and execute experiments. Inspect `arsenal run --help` and `arsenal autopilot --help` before launching either command. Set the project, cycle limit, agent-call budget and GPU-hour budget explicitly.

```sh
arsenal archive list --project-dir .
arsenal calibrate-tex --peers-dir .foundry/peers/tex_src --venue ICML --candidate paper/main.tex
arsenal formal scaffold paper/main.tex --out-dir formal
arsenal formal check-lean proofs/MainTheorem.lean --theorems main_thm
arsenal git status
arsenal git sync-overleaf . --out ../overleaf_tree
arsenal harmonize --project-dir . --venue ICML --draft
arsenal submission export-release --project-dir . --release-toml release.toml --export-dir ../anonymous_bundle
```

Supply peer sources and a release allowlist yourself. Inspect scaffolded Lean statements and fill proof holes before verification. Use fresh output directories and inspect every exported file. A leak scan only catches known patterns.
