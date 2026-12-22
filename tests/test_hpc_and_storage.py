from __future__ import annotations

import json
import os
from pathlib import Path
import time

import pytest

from paper_arsenal.config import load_cluster_profile
from paper_arsenal.hpc.deploy import (
    find_stale_home_tool_versions,
    init_cluster_workspace,
    parse_lfs_quota_output,
    parse_showquota_output,
    run_cluster_doctor,
)
from paper_arsenal.hpc.slurm import SlurmJobSpec, check_gpu_budget, plan_array_chunks, render_sbatch_script
from paper_arsenal.hpc.storage import (
    CleanupPlan,
    adopt_legacy_workspace,
    apply_cleanup_plan,
    build_cleanup_plan,
    format_cleanup_plan_zh,
    is_on_login_node,
    undo_cleanup_plan,
)


def test_parse_showquota_and_doctor(tmp_path: Path) -> None:
    profile = load_cluster_profile("hpc-lustre-enroot")
    home = tmp_path / "home"
    scratch = tmp_path / "scratch"
    init_cluster_workspace(home, scratch, profile, apply_symlinks=False)

    # Custom edits in cluster.toml are preserved on re-init
    toml_p = home / ".foundry" / "config" / "cluster.toml"
    toml_p.write_text("# custom override\n" + toml_p.read_text(encoding="utf-8"), encoding="utf-8")
    init_cluster_workspace(home, scratch, profile, apply_symlinks=False)
    assert toml_p.read_text(encoding="utf-8").startswith("# custom override")

    (home / ".conda").mkdir(parents=True)
    (home / ".conda" / "pkg.tar").write_bytes(b"x" * 1024)

    sq_sample = """
Your current disk quotas are:
Disk                        Disk Usage    Limit    File Usage    Limit
/home/fixture            1.8G          10.0G    3,800         10,000
/scratch/fixture    140.0G        1.0T     28,400        250,000
"""
    entries = parse_showquota_output(sq_sample)
    assert len(entries) == 2
    assert entries[0].limit_gb == 10.0
    assert entries[0].used_inodes == 3800
    assert entries[1].limit_gb == 1024.0

    rep = run_cluster_doctor(home, scratch, profile, showquota_text=sq_sample)
    assert str(home / ".conda") in rep.home_cache_bombs
    assert any("$HOME usage" in w for w in rep.warnings)

    # Test Lustre `lfs quota -h` parser & stale Claude CLI version detector
    lfs_sample = """
Disk quotas for usr researcher (uid 12345):
     Filesystem    used   quota   limit   grace   files   quota   limit   grace
       /scratch  450.1G      0k      1T       -  903486 5000000 5000000       -
"""
    lfs_q = parse_lfs_quota_output(lfs_sample)
    assert len(lfs_q) == 1 and lfs_q[0].limit_inodes == 5000000

    v_dir = home / ".local" / "share" / "claude" / "versions"
    v_dir.mkdir(parents=True)
    old_v = v_dir / "2.1.332"
    new_v = v_dir / "2.1.346"
    old_v.write_bytes(b"o" * 1024)
    new_v.write_bytes(b"n" * 1024)
    t_now = time.time()
    os.utime(old_v, (t_now - 1000, t_now - 1000))
    os.utime(new_v, (t_now, t_now))
    assert find_stale_home_tool_versions(home) == [old_v]


def test_login_node_detection_and_slurm_guards(tmp_path: Path) -> None:
    profile = load_cluster_profile("hpc-lustre-enroot")
    assert is_on_login_node(profile, hostname="login02.cluster.local", environ={}) is True
    assert is_on_login_node(profile, hostname="login02.cluster.local", environ={"SLURM_JOB_ID": "9912"}) is False
    assert is_on_login_node(profile, hostname="dgx-h200-07", environ={}) is False

    chunks = plan_array_chunks(total_tasks=300, profile=profile, active_user_jobs=10, max_concurrent=8)
    assert chunks == ["1-150%8", "151-300%8"]

    # Saturated queue raises cleanly instead of silently forcing 1 illegal submission
    with pytest.raises(RuntimeError, match="saturated"):
        plan_array_chunks(total_tasks=10, profile=profile, active_user_jobs=165)

    # Unsafe multiline job_name injection blocked
    bad_inj = SlurmJobSpec(
        job_name="exp\n#SBATCH --qos=high",
        command="python train.py",
        work_dir=tmp_path,
        log_dir=tmp_path / "logs",
        event_dir=tmp_path / "events",
    )
    with pytest.raises(ValueError, match="Unsafe Slurm job_name"):
        render_sbatch_script(bad_inj, profile)

    bad_spec = SlurmJobSpec(
        job_name="exp",
        command="python train.py",
        work_dir=tmp_path,
        log_dir=tmp_path / "logs",
        event_dir=tmp_path / "events",
        mode="deadline",
    )
    with pytest.raises(ValueError, match="deadline_date"):
        render_sbatch_script(bad_spec, profile)

    startup_spec = SlurmJobSpec(
        job_name="sweep",
        command="python train.py",
        work_dir=tmp_path,
        log_dir=tmp_path / "logs",
        event_dir=tmp_path / "events",
        gpus=4,
        hours=24.0,
        array_total=2,
        mode="startup",
    )
    with pytest.raises(ValueError, match="90%"):
        check_gpu_budget(startup_spec, profile, used_gpu_hours=750.0, tier=1)

    ok_spec = SlurmJobSpec(
        job_name="main_run",
        command="python train.py",
        work_dir=tmp_path,
        log_dir=tmp_path / "logs",
        event_dir=tmp_path / "events",
        hours=60.0,
        gpus=2,
        container_sqfs="/scratch/containers/env.sqfs",
    )
    script = render_sbatch_script(ok_spec, profile, array_expr="1-20%4")
    assert "#SBATCH --time=47:30:00" in script
    assert "#SBATCH --signal=B:USR1@600" in script
    assert 'wait "$CHILD_PID" || EXIT_CODE=$?' in script
    assert 'checkpoints/task_"$TASK_TAG"' in script


def test_storage_janitor_four_tiers_and_p0_safety_guards(tmp_path: Path) -> None:
    root_a = tmp_path / "messy_a"
    root_b = tmp_path / "messy_b"
    root_a.mkdir()
    root_b.mkdir()
    old_ts = time.time() - 30 * 86400

    # P0 regression 1: research project containing "cache" in its name MUST NOT be Tier 1 cache!
    kv_research = root_a / "kv_cache_ablation"
    kv_research.mkdir()
    (kv_research / "paper_notes.md").write_text("Important ablation notes\n", encoding="utf-8")

    # P0 regression 2: dedicated cache folder pinned by active Slurm job MUST go to Tier 4!
    pinned_cache = root_b / "pip_cache"
    pinned_cache.mkdir()
    (pinned_cache / "active.whl").write_bytes(b"p" * 2048)

    # Genuine cold Tier 1 dedicated cache
    cache_dir = root_a / "pip_cache"
    cache_dir.mkdir()
    (cache_dir / "wheel.whl").write_bytes(b"a" * 4096)
    os.utime(cache_dir / "wheel.whl", (old_ts, old_ts))
    os.utime(cache_dir, (old_ts, old_ts))

    # Tier 2: Two identically named cold envs across root_a and root_b (collision-free archives!)
    for rt in (root_a, root_b):
        old_env = rt / "old_venv"
        old_env.mkdir()
        (old_env / "pyvenv.cfg").write_text("home = /usr/bin\n", encoding="utf-8")
        for idx in range(6):
            fp = old_env / f"mod_{idx}.py"
            fp.write_text(f"X = {idx}\n", encoding="utf-8")
            os.utime(fp, (old_ts, old_ts))
        os.utime(old_env / "pyvenv.cfg", (old_ts, old_ts))
        os.utime(old_env, (old_ts, old_ts))

    # Tier 3: Checkpoints in run_dir + sharded weights + separate sub-experiments that must NOT be pooled!
    run_dir = root_a / "finished_exp"
    run_dir.mkdir()
    for i, name in enumerate(
        [
            "epoch_01.pt",
            "epoch_02.pt",
            "best_model.pt",
            "epoch_03.pt",
            "model-00001-of-00002.safetensors",
            "model-00002-of-00002.safetensors",
        ]
    ):
        cp = run_dir / name
        cp.write_bytes(b"w" * 512)
        os.utime(cp, (old_ts + i * 10, old_ts + i * 10))

    # Separate sub-runs with 1 checkpoint each must NEVER be thinned against each other!
    for sub_idx in range(4):
        sub_r = run_dir / f"seed_{sub_idx}"
        sub_r.mkdir()
        sp = sub_r / "epoch_10.pt"
        sp.write_bytes(b"s" * 512)
        os.utime(sp, (old_ts, old_ts))
        os.utime(sub_r, (old_ts, old_ts))

    dup_payload = b"DATASET_BLOCK_" * 200
    ds_a = run_dir / "train_a.bin"
    ds_b = run_dir / "train_b_copy.bin"
    ds_a.write_bytes(dup_payload)
    ds_b.write_bytes(dup_payload)
    os.utime(ds_a, (old_ts, old_ts))
    os.utime(ds_b, (old_ts, old_ts))
    os.utime(run_dir, (old_ts + 100, old_ts + 100))

    active_dir = root_a / "running_project"
    active_dir.mkdir()
    (active_dir / "model.pt").write_bytes(b"active" * 500)

    catalog_res = adopt_legacy_workspace(
        [root_a, root_b],
        catalog_dir=tmp_path / "catalog",
        squeue_workdirs=[str(active_dir), str(pinned_cache)],
    )
    assert len(catalog_res["entries"]) >= 5

    # Pass overlapping roots `[root_a, root_a, root_b]` to test duplicate-root immunity!
    plan = build_cleanup_plan(
        roots=[root_a, root_a, root_b],
        archive_dir=tmp_path / "archives",
        squeue_workdirs=[str(active_dir), str(pinned_cache)],
        cold_days=14.0,
        min_pack_inodes=5,
        min_duplicate_bytes=1000,
    )
    zh_card = format_cleanup_plan_zh(plan)
    assert "第一档" in zh_card and "第二档" in zh_card and "第三档" in zh_card and "第四档" in zh_card

    # Verify kv_cache_ablation and pinned_cache are in Tier 4 (protected), NEVER Tier 1!
    tier_by_path = {Path(i.target_path).resolve(): i.tier for i in plan.items}
    assert tier_by_path[kv_research.resolve()] == 4
    assert tier_by_path[pinned_cache.resolve()] == 4
    assert tier_by_path[cache_dir.resolve()] == 1

    # Verify distinct archive names for root_a/old_venv and root_b/old_venv
    t2_archives = [i.archive_target for i in plan.items if i.tier == 2]
    assert len(t2_archives) == 2 and len(set(t2_archives)) == 2

    # Verify tamper detection on serialized plan JSON
    tampered_raw = plan.to_dict()
    tampered_raw["items"][0]["target_path"] = "/etc/passwd"
    with pytest.raises(ValueError, match="integrity"):
        CleanupPlan.from_dict(tampered_raw)

    q_root = tmp_path / "quarantine"
    exec_res = apply_cleanup_plan(plan, quarantine_root=q_root, approve=True)
    assert exec_res["mode"] == "executed"

    # Re-applying the same executed plan is blocked to protect journal!
    with pytest.raises(FileExistsError):
        apply_cleanup_plan(plan, quarantine_root=q_root, approve=True)

    # Protected & sharded & per-seed checkpoints all survived untouched!
    assert (kv_research / "paper_notes.md").is_file()
    assert (pinned_cache / "active.whl").is_file()
    assert (run_dir / "best_model.pt").is_file()
    assert (run_dir / "epoch_03.pt").is_file()
    assert (run_dir / "model-00001-of-00002.safetensors").is_file()
    assert (run_dir / "model-00002-of-00002.safetensors").is_file()
    for sub_idx in range(4):
        assert (run_dir / f"seed_{sub_idx}" / "epoch_10.pt").is_file()
    assert not (run_dir / "epoch_01.pt").exists()
    assert not (root_a / "old_venv").exists()
    assert not (root_b / "old_venv").exists()

    # Regret-proof undo restores everything cleanly (including Tier 1 cache & both packed envs)!
    undo_res = undo_cleanup_plan(plan.plan_id, quarantine_root=q_root)
    assert undo_res["unrestored"] == []
    assert (cache_dir / "wheel.whl").is_file()
    assert (root_a / "old_venv" / "pyvenv.cfg").is_file()
    assert (root_b / "old_venv" / "pyvenv.cfg").is_file()
    assert (run_dir / "epoch_01.pt").is_file()
