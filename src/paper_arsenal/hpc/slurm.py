"""Quota-, FairShare-, and walltime-aware Slurm job array and Enroot script builder."""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path, PurePosixPath
import re
import shlex

from paper_arsenal.config import ClusterProfile


_SAFE_IDENT_RE = re.compile(r"^[A-Za-z0-9._\-]+$")


def _to_posix_str(p: Path | PurePosixPath | str) -> str:
    if isinstance(p, PurePosixPath):
        return p.as_posix()
    if isinstance(p, Path):
        return p.as_posix()
    return str(p).replace("\\", "/")


@dataclass
class SlurmJobSpec:
    job_name: str
    command: str
    work_dir: Path | PurePosixPath
    log_dir: Path | PurePosixPath
    event_dir: Path | PurePosixPath
    hours: float = 12.0
    gpus: int = 1
    cpus_per_task: int = 8
    mem_gb: int = 64
    array_total: int = 1
    max_concurrent: int = 8
    mode: str = "exploratory"  # "exploratory" | "standard" | "deadline" | "startup"
    deadline_date: str = ""
    container_sqfs: str = ""
    partition: str = ""
    account: str = ""


def _validate_spec_fields(spec: SlurmJobSpec) -> None:
    if not _SAFE_IDENT_RE.match(spec.job_name):
        raise ValueError(f"Unsafe Slurm job_name: {spec.job_name!r}")
    if spec.partition and not _SAFE_IDENT_RE.match(spec.partition):
        raise ValueError(f"Unsafe Slurm partition: {spec.partition!r}")
    if spec.account and not _SAFE_IDENT_RE.match(spec.account):
        raise ValueError(f"Unsafe Slurm account: {spec.account!r}")
    if "\n" in spec.container_sqfs or "\r" in spec.container_sqfs:
        raise ValueError("container_sqfs cannot contain newline characters.")


def _walltime_seconds(hours: float, max_hours: float) -> int:
    clamped = max(0.1, min(hours, max_hours))
    return int(round(clamped * 3600))


def format_slurm_walltime(hours: float, max_hours: float) -> str:
    """Format hours into `HH:MM:SS`, clamping safely below cluster `max_walltime_hours`."""
    total_seconds = _walltime_seconds(hours, max_hours)
    hh = total_seconds // 3600
    mm = (total_seconds % 3600) // 60
    ss = total_seconds % 60
    return f"{hh:02d}:{mm:02d}:{ss:02d}"


def select_qos(spec: SlurmJobSpec, profile: ClusterProfile) -> str:
    """Select cluster QoS while protecting FairShare score from accidental `high` burn."""
    sl = profile.slurm
    if spec.mode == "startup":
        return sl.startup_qos
    if spec.mode == "deadline":
        if not spec.deadline_date:
            raise ValueError("`deadline` mode (`high` QoS) requires an explicit `deadline_date` authorization.")
        return sl.deadline_qos
    if spec.mode == "standard":
        return sl.standard_qos
    return sl.exploratory_qos


def check_gpu_budget(
    spec: SlurmJobSpec,
    profile: ClusterProfile,
    used_gpu_hours: float = 0.0,
    tier: int = 2,
) -> dict[str, float | bool | str]:
    """Validate per-job GPU ceilings and Startup Tier 970 GPU-hr cliff (90% fuse)."""
    sl = profile.slurm
    concurrent_tasks = min(max(1, spec.array_total), max(1, spec.max_concurrent))
    projected_gpu_hours = spec.gpus * spec.hours * max(1, spec.array_total)

    if tier == 1 or spec.mode == "startup":
        concurrent_gpus = spec.gpus * concurrent_tasks
        if concurrent_gpus > sl.startup_max_gpus:
            raise ValueError(
                f"Startup tier caps concurrent GPUs at {sl.startup_max_gpus}; requested {concurrent_gpus}."
            )
        fuse_cap = 0.90 * sl.startup_gpu_hour_cap
        if used_gpu_hours + projected_gpu_hours > fuse_cap:
            raise ValueError(
                f"Startup GPU-hour safety fuse triggered: used {used_gpu_hours:.1f} + projected "
                f"{projected_gpu_hours:.1f} exceeds 90% of {sl.startup_gpu_hour_cap:.1f} GPU-hr cap."
            )
    elif tier == 2:
        if spec.gpus > sl.tier2_max_gpus_per_job:
            raise ValueError(f"Tier 2 caps GPUs per job at {sl.tier2_max_gpus_per_job}; requested {spec.gpus}.")
    elif tier == 3:
        if spec.gpus > sl.tier3_max_gpus_per_job:
            raise ValueError(f"Tier 3 caps GPUs per job at {sl.tier3_max_gpus_per_job}; requested {spec.gpus}.")

    return {
        "allowed": True,
        "projected_gpu_hours": round(projected_gpu_hours, 2),
        "remaining_startup_headroom": round(max(0.0, sl.startup_gpu_hour_cap - used_gpu_hours - projected_gpu_hours), 2),
    }


def plan_array_chunks(
    total_tasks: int,
    profile: ClusterProfile,
    active_user_jobs: int = 0,
    max_submit_jobs: int | None = None,
    max_concurrent: int = 8,
) -> list[str]:
    """Chunk Slurm job arrays so total array elements never breach `MaxSubmitJobs` (keeping 20% headroom)."""
    if total_tasks <= 0:
        return []
    cap = max_submit_jobs if max_submit_jobs is not None else profile.slurm.max_submit_jobs_default
    allowed_total = max(1, int(math.floor(cap * (1.0 - profile.slurm.submit_headroom_pct / 100.0))))
    available_slots = allowed_total - max(0, active_user_jobs)
    if available_slots <= 0:
        raise RuntimeError(
            f"Slurm submission queue saturated: active_user_jobs={active_user_jobs} leaves 0 slots under "
            f"{allowed_total} headroom-adjusted MaxSubmitJobs cap."
        )

    chunks: list[str] = []
    start = 1
    while start <= total_tasks:
        end = min(total_tasks, start + available_slots - 1)
        throttle = min(max(1, max_concurrent), end - start + 1)
        if start == end:
            chunks.append(f"{start}")
        else:
            chunks.append(f"{start}-{end}%{throttle}")
        start = end + 1
    return chunks


def render_sbatch_script(
    spec: SlurmJobSpec,
    profile: ClusterProfile,
    array_expr: str = "",
) -> str:
    """Generate a cluster-compliant `sbatch` script with node-local `$TMPDIR`, Enroot `.sqfs`, and 48h `USR1` auto-requeue."""
    _validate_spec_fields(spec)
    qos = select_qos(spec, profile)
    walltime = format_slurm_walltime(
        min(spec.hours, profile.slurm.default_job_hours),
        profile.slurm.max_walltime_hours,
    )
    sig_sec = profile.slurm.pre_timeout_signal_seconds
    tmpdir_var = profile.storage.tmpdir_env
    if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", tmpdir_var):
        raise ValueError(f"Invalid tmpdir_env: {tmpdir_var!r}")

    work_posix = _to_posix_str(spec.work_dir)
    log_posix = _to_posix_str(spec.log_dir)
    event_posix = _to_posix_str(spec.event_dir)

    lines = [
        "#!/usr/bin/env bash",
        f"#SBATCH --job-name={spec.job_name}",
        f"#SBATCH --qos={qos}",
        f"#SBATCH --time={walltime}",
        f"#SBATCH --cpus-per-task={spec.cpus_per_task}",
        f"#SBATCH --mem={spec.mem_gb}G",
        f"#SBATCH --signal=B:USR1@{sig_sec}",
        "#SBATCH --requeue",
        f"#SBATCH --chdir={work_posix}",
        f"#SBATCH --output={log_posix}/{spec.job_name}-%A_%a.out",
    ]
    if spec.gpus > 0:
        lines.append(f"#SBATCH --gres=gpu:{spec.gpus}")
    if spec.partition:
        lines.append(f"#SBATCH --partition={spec.partition}")
    if spec.account:
        lines.append(f"#SBATCH --account={spec.account}")
    if array_expr:
        if not re.match(r"^[0-9,\-%]+$", array_expr):
            raise ValueError(f"Unsafe Slurm array expression: {array_expr!r}")
        lines.append(f"#SBATCH --array={array_expr}")
    if spec.container_sqfs and profile.containers.runtime == "enroot-pyxis":
        lines.append(f"#SBATCH --container-image={spec.container_sqfs}")
        lines.append(f"#SBATCH --container-mounts={work_posix}:{work_posix}")

    q_event = shlex.quote(event_posix)
    q_work = shlex.quote(work_posix)

    body = f"""
set -euo pipefail

TASK_TAG="${{SLURM_ARRAY_TASK_ID:-0}}"
JOB_TAG="${{SLURM_JOB_ID:-local}}"
PERSIST_CKPT_DIR={q_work}/checkpoints/task_"$TASK_TAG"
EVENT_DIR={q_event}
export FOUNDRY_NODE_SCRATCH="${{{tmpdir_var}:-/tmp}}/foundry_${{JOB_TAG}}_${{TASK_TAG}}"
mkdir -p "$FOUNDRY_NODE_SCRATCH/checkpoints" "$PERSIST_CKPT_DIR" "$EVENT_DIR"

# Restore prior checkpoints onto fast node-local NVMe upon requeue resume
if [ -n "$(ls -A "$PERSIST_CKPT_DIR" 2>/dev/null || true)" ]; then
    cp -a "$PERSIST_CKPT_DIR/." "$FOUNDRY_NODE_SCRATCH/checkpoints/"
fi

_emit_atomic_event() {{
    local payload="$1"
    local tmp_ev="$EVENT_DIR/.tmp_${{JOB_TAG}}_${{TASK_TAG}}_$$_$RANDOM.json"
    local dst_ev="$EVENT_DIR/slurm_${{JOB_TAG}}_${{TASK_TAG}}_$(date +%s)_$$_$RANDOM.json"
    printf '%s\\n' "$payload" > "$tmp_ev"
    mv -f "$tmp_ev" "$dst_ev"
}}

_sync_checkpoints_to_scratch() {{
    if [ -d "$FOUNDRY_NODE_SCRATCH/checkpoints" ]; then
        cp -a "$FOUNDRY_NODE_SCRATCH/checkpoints/." "$PERSIST_CKPT_DIR/"
    fi
}}

CHILD_PID=""
_foundry_pre_timeout_requeue() {{
    echo "[foundry] Caught USR1 {sig_sec}s before walltime cutoff; signaling child and syncing checkpoints..."
    if [ -n "$CHILD_PID" ] && kill -0 "$CHILD_PID" 2>/dev/null; then
        kill -TERM "$CHILD_PID" 2>/dev/null || true
        wait "$CHILD_PID" 2>/dev/null || true
    fi
    _sync_checkpoints_to_scratch
    rm -rf "$FOUNDRY_NODE_SCRATCH"
    if [ -n "${{SLURM_JOB_ID:-}}" ]; then
        if scontrol requeue "$SLURM_JOB_ID"; then
            _emit_atomic_event "$(printf '{{"event":"pre_timeout_requeue","job_id":"%s","task_id":"%s","status":"requeued","ts":%s}}' "$JOB_TAG" "$TASK_TAG" "$(date +%s)")"
            exit 0
        else
            _emit_atomic_event "$(printf '{{"event":"pre_timeout_requeue","job_id":"%s","task_id":"%s","status":"requeue_failed","ts":%s}}' "$JOB_TAG" "$TASK_TAG" "$(date +%s)")"
            exit 1
        fi
    fi
    exit 0
}}
trap '_foundry_pre_timeout_requeue' USR1

{spec.command} &
CHILD_PID=$!
EXIT_CODE=0
wait "$CHILD_PID" || EXIT_CODE=$?

_sync_checkpoints_to_scratch
rm -rf "$FOUNDRY_NODE_SCRATCH"

_emit_atomic_event "$(printf '{{"event":"job_completed","job_id":"%s","task_id":"%s","exit_code":%d,"ts":%s}}' "$JOB_TAG" "$TASK_TAG" "$EXIT_CODE" "$(date +%s)")"

exit "$EXIT_CODE"
"""
    return "\n".join(lines) + body
