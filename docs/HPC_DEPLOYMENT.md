# Running on a Slurm cluster

Install the CLI in a virtual environment visible to the relevant nodes. Review the [generic profile](../src/paper_arsenal/profiles/slurm-generic.toml) or [Lustre and Enroot example](../src/paper_arsenal/profiles/hpc-lustre-enroot.toml). Their paths, quotas, limits and partition names are examples. Pass a local TOML file with `--profile` before the command.

```sh
arsenal --profile slurm-generic doctor
arsenal slurm-plan --help
arsenal controller-job --help
arsenal storage advise --roots "$SCRATCH"
```

Set `SCRATCH` to a writable location first. Without an explicit scratch path the CLI falls back to `.arsenal/scratch` under the configured home. The ledger normally lives under `.foundry/state` in that home. Back up manuscript sources and unique experiment results independently of scratch retention.

Inspect generated scripts, account, resource requests, paths and resubmission limits before submitting. The controller script invokes `arsenal run` (with `foundry` preserved as a backward-compatible alias). The continuous revision loop can dispatch and poll experiments separately. A queue delay or an unavailable scheduler can leave a task pending. Check the scheduler before submitting again.

## Monitoring from another machine

Use `arsenal top` in an SSH terminal or `arsenal watch` for streaming output. For browser access, start `arsenal serve` on the remote machine, keep its loopback binding and forward the printed port over SSH. Use the printed token URL locally. Treat the URL like a password. Port forwarding depends on the client and cluster policy.

Review storage advice before applying a plan. Check for active jobs, unpushed commits and irreplaceable data. Compression, quarantine and deletion have different recovery requirements.
