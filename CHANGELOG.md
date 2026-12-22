# Changelog

## [2.2.0] - 2026-12-21

### Added

- Multi-anchor research synthesis, proximal-mastery calibration, and 4-factor bibliometric venue routing (`arsenal synthesize` and `/synthesize`), supporting self/collaborator profiles, CAPTCHA-safe Google Scholar `.bib` / OpenAlex 4-tier `Topics`, chronological `Chain-of-Ideas` tracking, Science-of-Science relatedness density and Swanson `A-B-C` bridges, and private working-paper scaffolding (`protocol.md`, JASA `ACC_FORM.md`, seeded pilot simulation, row-bound `trace.json`, and 20-minute `briefing.html`).
- Bundled 10-second miniature Monte Carlo demonstration (`arsenal check --demo` and `arsenal check --demo --demo-fixed`) plus the reproducible planted-defect benchmark in `RESULTS.md`.
- Cell-coordinate LaTeX tabular provenance in `skills/paper-rigor/scripts/number_trace.py` (`table_label`, `row`, `table_col`, `context`, and automatic swapped-row detection) wired directly into `arsenal check` (`--manifest` and `--results` with automatic `trace.json` discovery).
- Venue-profile toggle (`ML Conference` vs `Statistics / Math / OR`) and Open Graph metadata on the browser checker (`docs/index.html`).
- Seven research departments now share executable rules, hashed handoffs and plain-language playback. Public scouting feeds quarantined proposals with paired regression tests and PI approval. Local evidence search and eight stdio MCP tools use only the standard library.

- Persistent PI steering controls and task receipts are available through the CLI, console and dashboards. Pauses cover focused chat, and rejected guidance preserves prior settings.
- Projects share vendor cooldowns and record invocation usage in SQLite while retaining separate budgets. Auth and configuration blocks expire after 30 minutes by default or clear with `arsenal steer --reset-vendor`. Quota cooldowns keep their own expiry.
- Blind review requires distinct valid judges for each review unit. Missing quorum defers the trial without charging scientific attempts or increasing the no-improvement streak.

- Peer reviews can compare each judge's scores with accepted papers, and revision history uses only measurements tied to the draft hash.
- A trial win on HOLD counts only with a nonempty list of PREFERENCE objections, which retries show as optional suggestions.
- New or worsened errors in explicit metric attributions block promotion, and registered headline claims require fresh recomputation even with a Slurm receipt.

- Lean project scaffolding and Git commands for inspecting projects and exporting Overleaf copies.
- A Codex marketplace for installing the bundled skills from a local checkout.
- Review of long edits in smaller units and retry handling for provider quota interruptions.

### Changed

- The browser checker now reports line-level findings without readiness or acceptance meters. Percentage checks use exact rounding.
- Progress separates the revision score from venue-matched peer reviews. The ICLR estimate is labeled illustrative. Existing score fields remain available in JSON.
- The quickstart explains where audits write reports and when agents are needed.

### Fixed

- Promotions are fenced when the incumbent pointer is missing or empty. Replayed promotions return the original outcome and never rewrite an existing epoch.
- Slurm reconciliation is safer on real clusters. Accounting queries start from the submission time, so they work across midnight. Ambiguous `sbatch` failures, signals and timeouts keep the reservation until absence is confirmed twice after a grace period. Reused scheduler IDs and historical jobs are no longer adopted by mistake.
- GPU reservations use the final rendered job (adapter-adjusted GPUs and rounded wall time). Speculative refunds are refused when manifests are malformed or disagree.
- Competing legacy experiments for one task resolve with a single backlog transition. Jobs whose outcome cannot be established end as `OUTCOME_UNKNOWN` and return the task to the queue. Correctable configuration errors use a retryable `BLOCKED_CONFIG` state instead of stopping the controller.
- Slurm job names are sanitized. Registering or adopting an existing project keeps its exact identity. Ledger schema v6 is additive only, and `arsenal doctor` warns about non-canonical identifiers.

### Known issues

- Slurm handling is tested against mocked schedulers. Report cluster-specific behavior (accounting retention, unusual `sbatch` errors) as an issue.

## [2.1.0] - 2026-12-19

### Added

- Workspace discovery and alignment, a terminal dashboard, a streaming monitor and a local web dashboard.
- Draft checks from the current directory, a browser checker, and revision history in English and Chinese.

### Changed

- Renamed the toolkit to PaperArsenal and added the `arsenal` and `paper-arsenal` commands. The `foundry` command remains available.

## [2.0.0] - 2026-12-19

### Added

- Git-backed candidate revisions, a trial log and persistent review history.

### Changed

- Consolidated skill sources under `skills/` and bundled them when building wheels.

## [1.1.0] - 2026-12-19

### Added

- Continuous revision cycles with a work queue, experiment budgets and order-swapped draft reviews.

## [1.0.0] - 2026-12-19

### Added

- Project registration, the interactive console, a multi-project reading portal and manuscript structure checks.

## [0.5.0] - 2026-12-19

### Added

- Project snapshots, restore and comparison commands, and workflows for major revisions and rebuttals.

## [0.4.0] - 2026-12-19

### Added

- Persistent regression checks and submission preflight.

## [0.3.0] - 2026-12-19

### Added

- Structural comparisons against peer TeX sources.

## [0.2.0] - 2026-12-19

### Added

- Task tracking, citation records, theorem checks, figure and table diagnostics, release exports and briefings.

## [0.1.1] - 2026-12-19

### Changed

- Improved quota detection and discovery of nested Git projects.

## [0.1.0] - 2026-12-19

### Added

- Initial CLI, storage tools, Slurm script generation and SQLite project ledger.
