# Changelog

## [Unreleased]

### Added

- Lean project scaffolding and Git commands for inspecting projects and exporting Overleaf copies.
- A Codex marketplace for installing the bundled skills from a local checkout.
- Review of long edits in smaller units and retry handling for provider quota interruptions.

### Changed

- The browser checker now reports line-level findings without readiness or acceptance meters. Percentage checks use exact rounding.
- Progress separates the revision score from venue-matched peer reviews. The ICLR estimate is labeled illustrative. Existing score fields remain available in JSON.
- The quickstart explains where audits write reports and when agents are needed.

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
