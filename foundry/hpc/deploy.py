"""Cluster-compliant workspace initialization, quota parsing, and health doctor."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
from typing import Any

from foundry.config import ClusterProfile, dump_toml_simple
from foundry.integrations import BUNDLE_SKILL_NAMES, resolve_bundled_skills_dir


_UNIT_TO_GB = {
    "B": 1.0 / (1024.0 ** 3),
    "K": 1.0 / (1024.0 ** 2),
    "KB": 1.0 / (1024.0 ** 2),
    "KIB": 1.0 / (1024.0 ** 2),
    "M": 1.0 / 1024.0,
    "MB": 1.0 / 1024.0,
    "MIB": 1.0 / 1024.0,
    "G": 1.0,
    "GB": 1.0,
    "GIB": 1.0,
    "T": 1024.0,
    "TB": 1024.0,
    "TIB": 1024.0,
    "P": 1024.0 * 1024.0,
}


@dataclass
class QuotaEntry:
    mount: str
    used_gb: float
    limit_gb: float
    used_inodes: int
    limit_inodes: int

    @property
    def byte_pct(self) -> float:
        return (100.0 * self.used_gb / self.limit_gb) if self.limit_gb > 0 else 0.0

    @property
    def inode_pct(self) -> float:
        return (100.0 * self.used_inodes / self.limit_inodes) if self.limit_inodes > 0 else 0.0


@dataclass
class DoctorReport:
    profile_name: str
    ok: bool
    quota_status: str  # "healthy" | "warn" | "soft_stop" | "hard_stop" | "unknown"
    home_used_gb: float
    home_inodes: int
    quotas: list[QuotaEntry] = field(default_factory=list)
    home_cache_bombs: list[str] = field(default_factory=list)
    unbacked_dirty_git_repos: list[str] = field(default_factory=list)
    dangling_skill_links: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    actions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["quotas"] = [
            {**asdict(q), "byte_pct": round(q.byte_pct, 2), "inode_pct": round(q.inode_pct, 2)}
            for q in self.quotas
        ]
        return d


def _parse_size_to_gb(token: str) -> float:
    cleaned = token.strip().rstrip("*").replace(",", "")
    m = re.match(r"^([0-9]+(?:\.[0-9]+)?)\s*([A-Za-z]*)$", cleaned)
    if not m:
        raise ValueError(f"Unrecognized quota size token: {token!r}")
    val = float(m.group(1))
    unit = (m.group(2) or "G").upper()
    factor = _UNIT_TO_GB.get(unit, 1.0)
    return val * factor


def parse_lfs_quota_output(text: str, mount_hint: str = "/scratch") -> list[QuotaEntry]:
    """Parse `lfs quota -h` or numeric `lfs quota -u/-p` output accurately (immune to `showquota` dot-username bug)."""
    entries: list[QuotaEntry] = []
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    idx = 0
    while idx < len(lines):
        ln = lines[idx]
        if ln.startswith("/"):
            parts = ln.split()
            # Sometimes Lustre wraps long mount names onto the next line
            if len(parts) == 1 and (idx + 1) < len(lines) and not lines[idx + 1].startswith("/"):
                parts = [parts[0]] + lines[idx + 1].split()
                idx += 1
            if len(parts) >= 8:
                try:
                    mount = parts[0]
                    # `lfs quota` columns: Filesystem(0) used(1) quota(2) limit(3) grace(4) files(5) quota(6) limit(7)
                    u_tok = parts[1].rstrip("*")
                    l_tok = parts[3].rstrip("*") if parts[2].rstrip("*") in ("0", "0k", "-") else parts[2].rstrip("*")
                    used_gb = (
                        float(u_tok) / (1024.0 ** 2)
                        if u_tok.isdigit()
                        else _parse_size_to_gb(u_tok)
                    )
                    limit_gb = (
                        float(l_tok) / (1024.0 ** 2)
                        if l_tok.isdigit()
                        else _parse_size_to_gb(l_tok)
                    )
                    u_ino = int(parts[5].rstrip("*").replace(",", ""))
                    q_ino = int(parts[6].rstrip("*").replace(",", ""))
                    lim_ino = int(parts[7].rstrip("*").replace(",", ""))
                    eff_lim_ino = q_ino if q_ino > 0 else lim_ino
                    if limit_gb > 0 or eff_lim_ino > 0:
                        entries.append(QuotaEntry(mount, used_gb, limit_gb, u_ino, eff_lim_ino))
                except (ValueError, IndexError):
                    pass
        idx += 1
    return entries


def find_stale_home_tool_versions(home_dir: Path) -> list[Path]:
    """Find inactive older Claude CLI binaries (`~/.local/share/claude/versions/*`) keeping active symlink target."""
    versions_dir = home_dir / ".local" / "share" / "claude" / "versions"
    if not versions_dir.is_dir():
        return []
    active_resolved: Path | None = None
    launcher = home_dir / ".local" / "bin" / "claude"
    if launcher.exists() or launcher.is_symlink():
        try:
            active_resolved = launcher.resolve()
        except OSError:
            active_resolved = None

    candidates = sorted(
        (p for p in versions_dir.iterdir() if p.is_file() and not p.is_symlink()),
        key=lambda p: p.stat().st_mtime_ns,
    )
    if len(candidates) <= 1:
        return []
    newest = candidates[-1].resolve()
    stale: list[Path] = []
    for cand in candidates:
        cr = cand.resolve()
        if cr == newest or (active_resolved is not None and cr == active_resolved):
            continue
        stale.append(cand)
    return stale


def parse_showquota_output(text: str) -> list[QuotaEntry]:
    """Parse standard HPRC `showquota` tabular output into QuotaEntry objects."""
    entries: list[QuotaEntry] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or not line.startswith("/"):
            continue
        parts = line.split()
        if len(parts) < 5:
            continue
        try:
            mount = parts[0]
            used_gb = _parse_size_to_gb(parts[1])
            limit_gb = _parse_size_to_gb(parts[2])
            used_inodes = int(parts[3].rstrip("*").replace(",", ""))
            limit_inodes = int(parts[4].rstrip("*").replace(",", ""))
            entries.append(
                QuotaEntry(
                    mount=mount,
                    used_gb=used_gb,
                    limit_gb=limit_gb,
                    used_inodes=used_inodes,
                    limit_inodes=limit_inodes,
                )
            )
        except ValueError:
            continue
    return entries


def build_env_sh(scratch_dir: Path, profile: ClusterProfile) -> str:
    """Generate shell-safe `env.sh` relocating package/model/container caches off $HOME onto $SCRATCH."""
    s = scratch_dir.as_posix()
    f_root = f"{s}/foundry"
    enroot_cache = f"{s}/{profile.containers.cache_relpath}"
    enroot_data = f"{s}/{profile.containers.data_relpath}"
    tmpdir_var = profile.storage.tmpdir_env
    if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", tmpdir_var):
        raise ValueError(f"Invalid tmpdir_env identifier: {tmpdir_var!r}")

    exports = {
        "FOUNDRY_SCRATCH_ROOT": f_root,
        "XDG_CACHE_HOME": f"{f_root}/cache/xdg",
        "UV_CACHE_DIR": f"{f_root}/cache/uv",
        "PIP_CACHE_DIR": f"{f_root}/cache/pip",
        "CONDA_PKGS_DIRS": f"{f_root}/cache/conda-pkgs",
        "CONDA_ENVS_PATH": f"{f_root}/envs",
        "HF_HOME": f"{f_root}/cache/hf",
        "TORCH_HOME": f"{f_root}/cache/torch",
        "TRITON_CACHE_DIR": f"{f_root}/cache/triton",
        "WANDB_DIR": f"{f_root}/runs/wandb",
        "MLFLOW_TRACKING_URI": f"file:{f_root}/mlflow",
        "ENROOT_CACHE_PATH": enroot_cache,
        "ENROOT_DATA_PATH": enroot_data,
    }
    lines = ["# Generated by research-foundry (`foundry init`) — protects $HOME space and inode quotas"]
    for var, val in exports.items():
        lines.append(f"export {var}={shlex.quote(val)}")
    if profile.containers.use_node_tmpdir_runtime:
        lines.append(f'export ENROOT_RUNTIME_PATH="${{{tmpdir_var}:-/tmp}}/enroot"')
    lines.append("")
    return "\n".join(lines)


def init_cluster_workspace(
    home_dir: Path,
    scratch_dir: Path,
    profile: ClusterProfile,
    apply_symlinks: bool = False,
    overwrite_config: bool = False,
) -> dict[str, Any]:
    """Initialize `$HOME/.foundry` durable vault + `$SCRATCH/foundry` high-I/O layout non-destructively."""
    home_foundry = home_dir / ".foundry"
    for sub in ("config", "state/snapshots", "traces", "recovery"):
        (home_foundry / sub).mkdir(parents=True, exist_ok=True)

    scratch_foundry = scratch_dir / "foundry"
    scratch_subdirs = (
        "cache/xdg",
        "cache/uv",
        "cache/pip",
        "cache/conda-pkgs",
        "cache/hf",
        "cache/torch",
        "cache/triton",
        "dot/vscode-server",
        "dot/claude-projects",
        "dot/codex-sessions",
        "envs",
        "projects",
        "runs",
        "events",
        "catalog",
        "archives",
        "quarantine",
        "plans",
        "mlflow",
        "vault",
    )
    for sub in scratch_subdirs:
        (scratch_foundry / sub).mkdir(parents=True, exist_ok=True)

    for c_sub in (
        profile.containers.cache_relpath,
        profile.containers.data_relpath,
        profile.containers.images_relpath,
    ):
        (scratch_dir / c_sub).mkdir(parents=True, exist_ok=True)

    cluster_toml_path = home_foundry / "config" / "cluster.toml"
    if overwrite_config or not cluster_toml_path.exists():
        cluster_toml_path.write_text(dump_toml_simple(profile.to_dict()), encoding="utf-8", newline="\n")

    env_sh_path = home_foundry / "env.sh"
    env_sh_path.write_text(build_env_sh(scratch_dir, profile), encoding="utf-8", newline="\n")

    symlink_targets = {
        home_dir / ".vscode-server": scratch_foundry / "dot" / "vscode-server",
        home_dir / ".cache": scratch_foundry / "cache" / "xdg",
        home_dir / ".claude" / "projects": scratch_foundry / "dot" / "claude-projects",
        home_dir / ".codex" / "sessions": scratch_foundry / "dot" / "codex-sessions",
    }
    created_links: list[str] = []
    existing_dirs_needing_migration: list[str] = []

    for link_path, target_path in symlink_targets.items():
        if link_path.is_symlink():
            continue
        if link_path.exists():
            existing_dirs_needing_migration.append(str(link_path))
            continue
        if apply_symlinks:
            link_path.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.symlink(target_path, link_path, target_is_directory=True)
                created_links.append(f"{link_path} -> {target_path}")
            except OSError:
                existing_dirs_needing_migration.append(str(link_path))

    skill_install = install_bundled_skills_to_agent_homes(home_dir, apply_install=apply_symlinks)

    return {
        "home_foundry": str(home_foundry),
        "scratch_foundry": str(scratch_foundry),
        "cluster_toml": str(cluster_toml_path),
        "env_sh": str(env_sh_path),
        "created_symlinks": created_links,
        "existing_dirs_needing_migration": existing_dirs_needing_migration,
        "bundled_skills": skill_install,
    }


def install_bundled_skills_to_agent_homes(home_dir: Path, apply_install: bool = False) -> dict[str, Any]:
    """Safely link or managed-copy all 6 bundled skills into `~/.agents/skills`, `~/.claude/skills`, and `~/.codex/skills`."""
    bundle_root = resolve_bundled_skills_dir()
    agent_skill_homes = (
        home_dir / ".agents" / "skills",
        home_dir / ".claude" / "skills",
        home_dir / ".codex" / "skills",
    )
    linked_or_synced: list[str] = []
    repaired_dangling: list[str] = []
    preserved_unmanaged: list[str] = []

    for skill_home in agent_skill_homes:
        legacy_link = skill_home / "research-foundry"
        if apply_install and (legacy_link.is_symlink() or (legacy_link / ".foundry_managed_skill.json").is_file()):
            if legacy_link.is_symlink() or legacy_link.is_file():
                legacy_link.unlink(missing_ok=True)
            else:
                shutil.rmtree(legacy_link)
        for skill_name in BUNDLE_SKILL_NAMES:
            src = bundle_root / skill_name
            if not (src / "SKILL.md").is_file():
                continue
            dst = skill_home / skill_name
            managed_marker = dst / ".foundry_managed_skill.json"

            if dst.is_symlink():
                if not dst.exists():
                    if apply_install:
                        dst.unlink()
                        os.symlink(src, dst, target_is_directory=True)
                        repaired_dangling.append(f"{dst} -> {src}")
                    else:
                        repaired_dangling.append(f"{dst} (dangling; pass --apply-symlinks to repair)")
                continue

            if dst.exists():
                if not managed_marker.is_file():
                    preserved_unmanaged.append(str(dst))
                    continue
                if apply_install:
                    shutil.rmtree(dst)
                else:
                    continue

            if apply_install:
                skill_home.mkdir(parents=True, exist_ok=True)
                try:
                    os.symlink(src, dst, target_is_directory=True)
                    linked_or_synced.append(f"{dst} -> {src}")
                except OSError:
                    shutil.copytree(src, dst)
                    managed_marker.write_text(
                        json.dumps({"managed_by": "research-foundry", "source": str(src)}, indent=2) + "\n",
                        encoding="utf-8",
                    )
                    linked_or_synced.append(f"{dst} <= {src} (managed-copy)")

    return {
        "bundle_root": str(bundle_root),
        "skills": list(BUNDLE_SKILL_NAMES),
        "installed": linked_or_synced,
        "repaired_dangling": repaired_dangling,
        "preserved_unmanaged": preserved_unmanaged,
    }


def find_dangling_skill_links(home_dir: Path) -> list[str]:
    dangling: list[str] = []
    for sub in (".agents/skills", ".claude/skills", ".codex/skills"):
        s_dir = home_dir / sub
        if not s_dir.is_dir():
            continue
        try:
            with os.scandir(s_dir) as it:
                for entry in it:
                    p = Path(entry.path)
                    if p.is_symlink() and not p.exists():
                        dangling.append(str(p))
        except OSError:
            continue
    return sorted(dangling)


def _quick_tree_usage(root: Path, max_entries: int = 25000) -> tuple[float, int, bool]:
    """Bounded non-symlink-following stat scan for small `$HOME` health check."""
    total_bytes = 0
    inodes = 0
    truncated = False
    stack = [root]
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    inodes += 1
                    if inodes >= max_entries:
                        truncated = True
                        return total_bytes / (1024.0 ** 3), inodes, truncated
                    if entry.is_symlink():
                        continue
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        else:
                            total_bytes += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return total_bytes / (1024.0 ** 3), inodes, truncated


def find_dirty_or_unpushed_git_repos(scratch_dir: Path, max_depth: int = 4) -> list[str]:
    """Find Git repositories on unbacked-up `$SCRATCH` with uncommitted changes, unpushed branches, or failed git checks (fail-closed!)."""
    risky: list[str] = []
    if not scratch_dir.is_dir():
        return risky

    def _walk(cur: Path, depth: int) -> None:
        if depth > max_depth:
            return
        git_marker = cur / ".git"
        if git_marker.exists():
            reasons: list[str] = []
            try:
                st = subprocess.run(
                    ["git", "-C", str(cur), "status", "--porcelain"],
                    capture_output=True,
                    text=True,
                    timeout=6,
                    check=False,
                )
                if st.returncode != 0:
                    reasons.append(f"git status check failed (exit {st.returncode}) — protected fail-closed")
                elif st.stdout.strip():
                    reasons.append("uncommitted changes")

                rem = subprocess.run(
                    ["git", "-C", str(cur), "remote"],
                    capture_output=True,
                    text=True,
                    timeout=6,
                    check=False,
                )
                if rem.returncode != 0 or not rem.stdout.strip():
                    reasons.append("no remote backup configured")
                else:
                    unpushed = subprocess.run(
                        ["git", "-C", str(cur), "log", "--branches", "--not", "--remotes", "--oneline"],
                        capture_output=True,
                        text=True,
                        timeout=6,
                        check=False,
                    )
                    if unpushed.returncode != 0:
                        reasons.append("unable to verify remote push state — protected fail-closed")
                    elif unpushed.stdout.strip():
                        cnt = len(unpushed.stdout.strip().splitlines())
                        reasons.append(f"{cnt} unpushed commit(s)")
            except (OSError, subprocess.SubprocessError):
                reasons.append("git inspection timed out/errored — protected fail-closed")

            if reasons:
                risky.append(f"{cur} ({', '.join(reasons)})")
            # Continue walking 2 levels deeper to catch nested sub-repos (e.g. `reviews/public_submission_repo`)

        try:
            with os.scandir(cur) as it:
                for entry in it:
                    if entry.is_symlink() or not entry.is_dir(follow_symlinks=False):
                        continue
                    if entry.name.startswith(".") and entry.name not in (".foundry",):
                        continue
                    if entry.name in ("quarantine", "cache", "enroot", "envs", "node_modules", "archives", "catalog"):
                        continue
                    _walk(Path(entry.path), depth + 1)
        except OSError:
            return

    _walk(scratch_dir, 0)
    return risky


def run_cluster_doctor(
    home_dir: Path,
    scratch_dir: Path,
    profile: ClusterProfile,
    showquota_text: str | None = None,
) -> DoctorReport:
    """Audit `$HOME` / `$SCRATCH` quota pressure, `$HOME` cache bombs, and unbacked-up `$SCRATCH` Git work."""
    quotas: list[QuotaEntry] = []
    if showquota_text is not None:
        quotas = parse_showquota_output(showquota_text) or parse_lfs_quota_output(showquota_text)
    else:
        # Prefer `lfs quota` on Lustre $SCRATCH first (immune to `showquota` username-with-dot bug)
        if profile.storage.lustre_find_cmd and scratch_dir.exists():
            user = os.environ.get("USER") or os.environ.get("USERNAME") or ""
            if user:
                try:
                    lfs_p = subprocess.run(
                        [profile.storage.lustre_find_cmd, "quota", "-h", "-u", user, str(scratch_dir)],
                        capture_output=True,
                        text=True,
                        timeout=8,
                        check=False,
                    )
                    if lfs_p.returncode == 0 and lfs_p.stdout:
                        quotas.extend(parse_lfs_quota_output(lfs_p.stdout))
                except (OSError, subprocess.SubprocessError):
                    pass
        if not quotas and profile.storage.quota_cmd:
            try:
                proc = subprocess.run(
                    [profile.storage.quota_cmd],
                    capture_output=True,
                    text=True,
                    timeout=8,
                    check=False,
                )
                if proc.returncode == 0 and proc.stdout:
                    # Guard against broken `showquota` username fallback reporting multi-TB parent aggregate (>10x limit)
                    parsed_sq = parse_showquota_output(proc.stdout)
                    quotas = [
                        q for q in parsed_sq if q.limit_gb <= 0 or q.used_gb <= 5.0 * q.limit_gb
                    ]
            except (OSError, subprocess.SubprocessError):
                pass

    home_gb, home_inodes, home_truncated = _quick_tree_usage(home_dir)
    for q in quotas:
        if q.mount.startswith("/home"):
            home_gb = max(home_gb, q.used_gb)
            home_inodes = max(home_inodes, q.used_inodes)

    cache_bombs: list[str] = []
    for suspect in (".conda", ".cache", ".vscode-server", ".singularity", ".apptainer", ".local/lib"):
        p = home_dir / suspect
        if p.exists() and not p.is_symlink():
            cache_bombs.append(str(p))
    for stale_bin in find_stale_home_tool_versions(home_dir):
        cache_bombs.append(f"{stale_bin} (inactive old CLI binary)")

    dirty_repos = (
        find_dirty_or_unpushed_git_repos(scratch_dir)
        if not profile.storage.scratch_backed_up
        else []
    )
    dangling_skills = find_dangling_skill_links(home_dir)

    max_pct = max(
        [
            100.0 * home_gb / max(profile.storage.home_quota_gb, 0.1),
            100.0 * home_inodes / max(profile.storage.home_inode_limit, 1),
        ]
        + [max(q.byte_pct, q.inode_pct) for q in quotas]
    )

    if max_pct >= profile.storage.quota_hard_stop_pct or home_truncated:
        q_status = "hard_stop" if max_pct >= profile.storage.quota_hard_stop_pct else "warn"
    elif max_pct >= profile.storage.quota_soft_stop_pct:
        q_status = "soft_stop"
    elif max_pct >= profile.storage.quota_warn_pct:
        q_status = "warn"
    else:
        q_status = "healthy"

    warnings: list[str] = []
    actions: list[str] = []

    if home_gb > profile.storage.home_budget_gb or home_inodes > profile.storage.home_budget_inodes or home_truncated:
        warnings.append(
            f"$HOME usage ({home_gb:.2f} GB, {home_inodes:,}{'+' if home_truncated else ''} files) exceeds recommended Foundry budget "
            f"({profile.storage.home_budget_gb:.1f} GB / {profile.storage.home_budget_inodes:,} files)."
        )
        actions.append("Run `foundry storage advise` to relocate caches and pack cold environments into `.sqfs`.")

    if cache_bombs:
        warnings.append(f"Found {len(cache_bombs)} un-redirected cache/tool directories inside $HOME.")
        actions.append("Source `$HOME/.foundry/env.sh` in `~/.bashrc` and relocate existing $HOME caches to $SCRATCH.")

    if dirty_repos:
        warnings.append(
            f"Found {len(dirty_repos)} Git repositories on unbacked-up $SCRATCH with uncommitted or unpushed work!"
        )
        actions.append("Commit and `git push` precious code/manuscripts on $SCRATCH so purge rules cannot cause data loss.")

    if dangling_skills:
        warnings.append(f"Found {len(dangling_skills)} dangling skill symlink(s) under $HOME.")
        actions.append("Run `foundry init --apply-symlinks` to repair dangling skill links from the bundled 6-skill suite.")

    ok = q_status == "healthy" and not dirty_repos and not cache_bombs and not dangling_skills
    return DoctorReport(
        profile_name=profile.profile_name,
        ok=ok,
        quota_status=q_status,
        home_used_gb=round(home_gb, 3),
        home_inodes=home_inodes,
        quotas=quotas,
        home_cache_bombs=cache_bombs,
        unbacked_dirty_git_repos=dirty_repos,
        dangling_skill_links=dangling_skills,
        warnings=warnings,
        actions=actions,
    )
