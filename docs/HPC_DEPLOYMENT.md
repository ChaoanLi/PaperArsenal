# HPC Cluster Deployment & Non-Destructive Storage Janitor Guide

`research-foundry` ships with an institution-neutral `hpc-lustre-enroot` cluster profile designed for modern GPU Slurm supercomputers with:
- Tight backed-up `$HOME` quotas (e.g., `10 GB` capacity / `10,000` file inode limit),
- Fast, unbacked-up parallel `$SCRATCH` storage (Lustre / DDN EXAScaler),
- Node-local NVMe scratch (`$TMPDIR`),
- Rootless **Pyxis + Enroot** `.sqfs` SquashFS containers,
- FairShare QoS scheduling with strict walltime ceilings (e.g., `48h`) and `MaxSubmitJobs` caps.

## 1. Customizing Local Cluster Overrides

Run:
```bash
foundry init --profile hpc-lustre-enroot --apply-symlinks
source "$HOME/.foundry/env.sh"
```
Site-specific partition names, Slurm account strings, or custom project scratch paths belong exclusively in your local `$HOME/.foundry/config/cluster.toml` (never committed to public repositories).

## 2. Protecting Irreplaceable Assets on Unbacked-Up `$SCRATCH`

- `$HOME/.foundry/state/snapshots/` holds rotated SQLite `.backup` snapshots of the research ledger (`journal_mode=DELETE` so network filesystems never corrupt WAL locks).
- Every `paper/` and `experiments/` repository on `$SCRATCH` should track a private GitHub / Overleaf remote; `foundry doctor` scans `$SCRATCH` and immediately flags any Git repository with uncommitted changes or unpushed commits.

## 3. Organizing Messy Legacy Directories Safely

1. **Virtual Shelf First (`foundry storage adopt-legacy`)**:
   Scans your roots, pins active `squeue` job directories, batch-script references, recent work, and dirty Git repos, and creates a clean symlink catalog under `$SCRATCH/foundry/catalog/<category>/` without altering any original path.
2. **4-Tier Cleanup & Inode-Deflation Plan (`foundry storage advise`)**:
   - **Tier 1**: Purges reproducible package/compiler caches.
   - **Tier 2**: Packs cold virtual environments and small-file run folders into single verified `.sqfs` or `.tar.zst` archives before removing loose files, collapsing tens of thousands of inodes down to `1`.
   - **Tier 3**: Quarantines byte-identical duplicate datasets and intermediate checkpoints (preserving `best`, `last`, and newest checkpoints) for 14 days with one-command `foundry storage undo <plan_id>`.
   - **Tier 4**: Read-only protection alerts for unpushed Git repositories and active job dependencies.

> **Login-Node Etiquette**: On cluster login nodes, submit large archival or cleanup runs through a lightweight CPU batch job (`foundry.hpc.storage.build_helper_sbatch_script`) rather than running heavy compression on shared gateway nodes.
