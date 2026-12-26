"""Privacy-preserving Remote HPC Persistent Cockpit & One-Command New-Machine Bootstrap (`arsenal remote`).

Design Principles:
1. **Zero PII in Open-Source Code**: Contains zero hardcoded institution hostnames, usernames, SSH key filenames,
   personal email addresses, or private project names.
2. **Cluster-Hosted Private Profile (`0600`)**: Personal customizations (preferred shortcut name, default HQ target,
   remote workspace manager path, SSH ControlPersist policy, and optional locked Git author identity) live exclusively
   on the user's private remote cluster `$HOME` (`~/.config/papers/remote_profile.json` or `~/.arsenal/remote_profile.json`,
   permissions `0600`) and local laptop `~/.config/paper-arsenal/remote.json` (`0600`).
3. **One-Command New-Laptop Setup**: On a new computer with `PaperArsenal` and `~/.ssh/config`, running
   `arsenal remote connect [--host <alias>] [--shortcut <name>] [--sync-git-identity]` discovers the SSH host, pulls
   the private profile from the cluster, locks Git author identity locally if requested, and installs the local
   one-command launcher (`--stay` lid-close auto-reconnect, `board`, `peek`, `send`, and single-SSH `--hop` routing).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shlex
import subprocess
from typing import Any


REMOTE_PROFILE_CANDIDATES: tuple[str, ...] = (
    "~/.config/papers/remote_profile.json",
    "~/.arsenal/remote_profile.json",
)

_IGNORED_SSH_HOSTS = {
    "*",
    "github.com",
    "gitlab.com",
    "bitbucket.org",
    "ssh.github.com",
    "gist.github.com",
}

_SAFE_SHORTCUT_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_-]{0,23}$")
_SAFE_HOST_RE = re.compile(r"^[a-zA-Z0-9._-]+$")


def discover_local_ssh_hosts(ssh_config_path: Path | None = None) -> list[dict[str, str]]:
    """Parse local `~/.ssh/config` for non-wildcard, non-git-forge SSH Host aliases without leaking secrets."""
    cfg_path = ssh_config_path or (Path.home() / ".ssh" / "config")
    if not cfg_path.is_file():
        return []

    hosts: list[dict[str, str]] = []
    current_aliases: list[str] = []
    current_hostname = ""
    current_user = ""

    def _flush() -> None:
        for alias in current_aliases:
            low = alias.lower()
            if "*" in alias or "?" in alias or low in _IGNORED_SSH_HOSTS:
                continue
            hosts.append(
                {
                    "alias": alias,
                    "hostname": current_hostname or alias,
                    "user": current_user,
                }
            )

    for raw_line in cfg_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) < 2:
            continue
        key, val = parts[0].lower(), parts[1].strip()
        if key == "host":
            _flush()
            current_aliases = val.split()
            current_hostname = ""
            current_user = ""
        elif key == "hostname":
            current_hostname = val
        elif key == "user":
            current_user = val
    _flush()
    return hosts


def default_local_config_path(home_dir: Path | None = None) -> Path:
    base = home_dir or Path.home()
    return base / ".config" / "paper-arsenal" / "remote.json"


def write_private_json(path: Path, payload: dict[str, Any]) -> Path:
    """Write JSON atomically with strict `0600` user-only permissions."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    tmp = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.replace(str(tmp), str(path))
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def init_server_remote_profile(
    out_path: Path | None = None,
    *,
    remote_manager_bin: str = "~/.local/bin/papers",
    default_target: str = "hq",
    default_shortcut: str = "vp",
    control_persist: str = "12h",
    server_alive_interval: int = 15,
    git_author_name: str = "",
    git_author_email: str = "",
) -> dict[str, Any]:
    """Create or update a private `0600` remote profile on the HPC cluster `$HOME`."""
    if not _SAFE_SHORTCUT_RE.match(default_shortcut):
        raise ValueError(f"Invalid shortcut name: {default_shortcut!r}")
    dest = (out_path or Path("~/.arsenal/remote_profile.json")).expanduser().resolve()

    if not git_author_name:
        r_n = subprocess.run(["git", "config", "--global", "user.name"], capture_output=True, text=True, check=False)
        git_author_name = r_n.stdout.strip()
    if not git_author_email:
        r_e = subprocess.run(["git", "config", "--global", "user.email"], capture_output=True, text=True, check=False)
        git_author_email = r_e.stdout.strip()

    profile: dict[str, Any] = {
        "schema": "paper_arsenal.remote_profile/1.0",
        "remote_manager_bin": remote_manager_bin,
        "default_target": default_target,
        "default_shortcut": default_shortcut,
        "control_persist": control_persist,
        "server_alive_interval": int(server_alive_interval),
        "git_author_name": git_author_name,
        "git_author_email": git_author_email,
    }
    write_private_json(dest, profile)
    return {"profile_path": str(dest), "profile": profile}


def render_local_shortcut_script(
    *,
    ssh_host_alias: str,
    remote_manager_bin: str = "~/.local/bin/papers",
    default_target: str = "hq",
    control_persist: str = "12h",
    server_alive_interval: int = 15,
    shortcut_name: str = "vp",
) -> str:
    """Render a zero-PII, self-healing POSIX/Bash launcher script for a local workstation."""
    if not _SAFE_HOST_RE.match(ssh_host_alias):
        raise ValueError(f"Unsafe SSH host alias: {ssh_host_alias!r}")
    if not _SAFE_SHORTCUT_RE.match(shortcut_name):
        raise ValueError(f"Invalid shortcut name: {shortcut_name!r}")

    # Expand leading `~/` safely on the remote side via `$HOME/`
    if remote_manager_bin.startswith("~/"):
        remote_bin_expr = "$HOME/" + remote_manager_bin[2:]
    else:
        remote_bin_expr = remote_manager_bin

    lines = [
        "#!/usr/bin/env bash",
        f"# Auto-generated by `arsenal remote` (local user-private launcher `{shortcut_name}`)",
        "set -euo pipefail",
        "",
        f'REMOTE_HOST="${{ARSENAL_REMOTE_HOST:-{ssh_host_alias}}}"',
        f'DEFAULT_TARGET="${{ARSENAL_REMOTE_TARGET:-{default_target}}}"',
        'SOCK_DIR="$HOME/.ssh/sockets"',
        'mkdir -p -m 700 "$SOCK_DIR"',
        "",
        "COMMON_SSH_OPTS=(",
        '  -o "ControlMaster=auto"',
        f'  -o "ControlPath=$SOCK_DIR/{shortcut_name}-%C"',
        f'  -o "ControlPersist={control_persist}"',
        f'  -o "ServerAliveInterval={int(server_alive_interval)}"',
        '  -o "ServerAliveCountMax=3"',
        ")",
        "",
        "cleanup_dead_mux() {",
        '  if ssh "${COMMON_SSH_OPTS[@]}" -O check "$REMOTE_HOST" >/dev/null 2>&1; then',
        "    return 0",
        "  fi",
        f'  rm -f "$SOCK_DIR"/{shortcut_name}-* 2>/dev/null || true',
        "}",
        "",
        "wait_for_network_ready() {",
        "  local host port",
        '  host="$(ssh -G "$REMOTE_HOST" 2>/dev/null | awk \'/^hostname / {print $2; exit}\')"',
        '  port="$(ssh -G "$REMOTE_HOST" 2>/dev/null | awk \'/^port / {print $2; exit}\')"',
        '  host="${host:-$REMOTE_HOST}"',
        '  port="${port:-22}"',
        "  local waited=0",
        '  while ! timeout 3 bash -c "</dev/tcp/${host}/${port}" >/dev/null 2>&1; do',
        '    if [ "$waited" -eq 0 ]; then',
        '      printf "\\n[%s] Waiting for network reachability (%s:%s)...\\n" '
        f'"{shortcut_name}" "$host" "$port"',
        "    fi",
        "    waited=1",
        "    sleep 3",
        "  done",
        "}",
        "",
        'if [ "${1:-}" = "--stay" ] || [ "${1:-}" = "stay" ]; then',
        "  shift || true",
        '  if [ "$#" -eq 0 ]; then',
        '    STAY_TARGET=("$DEFAULT_TARGET")',
        "  else",
        '    STAY_TARGET=("$@")',
        "  fi",
        "  while true; do",
        "    wait_for_network_ready",
        "    cleanup_dead_mux",
        f'    printf "\\n[{shortcut_name}] Connecting to %s (%s)...\\n" "$REMOTE_HOST" "${{STAY_TARGET[*]}}"',
        "    set +e",
        '    "$0" "${STAY_TARGET[@]}"',
        "    rc=$?",
        "    set -e",
        '    if [ "$rc" -eq 0 ]; then',
        f'      printf "\\n[{shortcut_name}] Detached cleanly (remote sessions remain active). Press [Enter] to reconnect or [q] to quit: "',
        "      read -r ans || exit 0",
        '      case "$ans" in q|Q|exit) exit 0 ;; esac',
        "    else",
        f'      printf "\\n[{shortcut_name}] Connection dropped (code=%d). Auto-reconnecting in 3s (Ctrl+C to stop)...\\n" "$rc"',
        "      sleep 3",
        "    fi",
        "  done",
        "fi",
        "",
        'if [ "$#" -eq 0 ]; then',
        '  set -- "$DEFAULT_TARGET" --hop',
        "fi",
        "",
        'SUB="${1:-}"',
        'NON_TTY_CMDS="^(b|board|peek|send|list|status|jobs|doctor|migration-status|autopilot|arena|check|progress|history|help|--help|-h|--version|-V)$"',
        "USE_TTY=1",
        'if [[ "$SUB" =~ $NON_TTY_CMDS ]] && [[ " $* " != *" --watch "* ]] && [[ " $* " != *" --popup "* ]] && [[ " $* " != *" --attach "* ]]; then',
        "  USE_TTY=0",
        "fi",
        "",
        "NEED_HOP=0",
        'if [ "$USE_TTY" -eq 1 ]; then',
        '  case "$SUB" in',
        "    menu|m|switcher|agents|top) NEED_HOP=0 ;;",
        "    *)",
        '      if [[ " $* " != *" --hop "* ]] && [[ " $* " != *" --no-hop "* ]]; then',
        "        NEED_HOP=1",
        "      fi",
        "      ;;",
        "  esac",
        "fi",
        "",
        "cleanup_dead_mux",
        "",
        'REMOTE_ARGS=""',
        'for arg in "$@"; do',
        "  printf -v q '%q' \"$arg\"",
        '  REMOTE_ARGS="$REMOTE_ARGS $q"',
        "done",
        'if [ "$NEED_HOP" -eq 1 ]; then',
        '  REMOTE_ARGS="$REMOTE_ARGS --hop"',
        "fi",
        f'REMOTE_CMD="{remote_bin_expr}${{REMOTE_ARGS}}"',
        "",
        'if [ "$USE_TTY" -eq 0 ]; then',
        '  exec ssh "${COMMON_SSH_OPTS[@]}" "$REMOTE_HOST" "$REMOTE_CMD"',
        "fi",
        'exec ssh -t "${COMMON_SSH_OPTS[@]}" "$REMOTE_HOST" "$REMOTE_CMD"',
        "",
    ]
    return "\n".join(lines)


def pull_remote_profile_over_ssh(
    ssh_host_alias: str,
    *,
    runner: Any = subprocess.run,
    timeout_sec: int = 25,
) -> dict[str, Any]:
    """Fetch private `remote_profile.json` from the user's cluster `$HOME` over SSH."""
    if not _SAFE_HOST_RE.match(ssh_host_alias):
        raise ValueError(f"Unsafe SSH host alias: {ssh_host_alias!r}")
    probe_py = (
        "import json, os, pathlib\n"
        "for cand in ('~/.config/papers/remote_profile.json', '~/.arsenal/remote_profile.json'):\n"
        "    p = pathlib.Path(cand).expanduser()\n"
        "    if p.is_file():\n"
        "        print(p.read_text(encoding='utf-8'))\n"
        "        raise SystemExit(0)\n"
        "papers_bin = pathlib.Path('~/.local/bin/papers').expanduser()\n"
        "mgr = '~/.local/bin/papers' if papers_bin.is_file() else '~/.local/bin/arsenal'\n"
        "tgt = 'hq' if papers_bin.is_file() else 'top'\n"
        "print(json.dumps({'schema': 'paper_arsenal.remote_profile/1.0', 'remote_manager_bin': mgr, 'default_target': tgt}))\n"
    )
    remote_cmd = f"python3 -c {shlex.quote(probe_py)}"
    proc = runner(
        ["ssh", ssh_host_alias, remote_cmd],
        capture_output=True,
        text=True,
        timeout=timeout_sec,
        check=False,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()[:400]
        raise RuntimeError(f"SSH profile discovery failed for host {ssh_host_alias!r}: {err}")
    raw = (proc.stdout or "").strip()
    start = raw.find("{")
    end = raw.rfind("}")
    if start == -1 or end < start:
        raise RuntimeError(f"Invalid JSON profile returned from {ssh_host_alias!r}.")
    parsed = json.loads(raw[start : end + 1])
    if not isinstance(parsed, dict):
        raise RuntimeError("Remote profile payload must be a JSON object.")
    return parsed


def connect_and_install_local_cockpit(
    *,
    ssh_host_alias: str = "",
    shortcut_name: str = "",
    bin_dir: Path | None = None,
    home_dir: Path | None = None,
    sync_git_identity: bool = False,
    offline_profile: dict[str, Any] | None = None,
    ssh_runner: Any = subprocess.run,
) -> dict[str, Any]:
    """Bootstrap local workstation config (`0600`) and shortcut launcher from cluster profile."""
    home = home_dir or Path.home()
    host = ssh_host_alias.strip()
    if not host:
        discovered = discover_local_ssh_hosts(home / ".ssh" / "config")
        if len(discovered) == 1:
            host = discovered[0]["alias"]
        elif not discovered:
            raise ValueError("No SSH host specified and no host aliases found in ~/.ssh/config. Pass `--host <alias>`.")
        else:
            aliases = ", ".join(h["alias"] for h in discovered[:10])
            raise ValueError(f"Multiple SSH hosts found in ~/.ssh/config ({aliases}). Pass `--host <alias>`.")

    profile = dict(offline_profile) if offline_profile is not None else pull_remote_profile_over_ssh(host, runner=ssh_runner)
    eff_shortcut = (shortcut_name or str(profile.get("default_shortcut") or "vp")).strip()
    if not _SAFE_SHORTCUT_RE.match(eff_shortcut):
        raise ValueError(f"Invalid shortcut name: {eff_shortcut!r}")

    remote_mgr = str(profile.get("remote_manager_bin") or "~/.local/bin/papers")
    default_tgt = str(profile.get("default_target") or "hq")
    ctrl_persist = str(profile.get("control_persist") or "12h")
    alive_sec = int(profile.get("server_alive_interval") or 15)

    local_cfg = {
        "schema": "paper_arsenal.local_remote_config/1.0",
        "ssh_host_alias": host,
        "shortcut_name": eff_shortcut,
        "remote_manager_bin": remote_mgr,
        "default_target": default_tgt,
        "control_persist": ctrl_persist,
        "server_alive_interval": alive_sec,
    }
    cfg_path = write_private_json(default_local_config_path(home), local_cfg)

    sock_dir = home / ".ssh" / "sockets"
    sock_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(sock_dir, 0o700)
    except OSError:
        pass

    target_bin_dir = bin_dir or (home / ".local" / "bin")
    target_bin_dir.mkdir(parents=True, exist_ok=True)
    launcher_path = target_bin_dir / eff_shortcut
    script_text = render_local_shortcut_script(
        ssh_host_alias=host,
        remote_manager_bin=remote_mgr,
        default_target=default_tgt,
        control_persist=ctrl_persist,
        server_alive_interval=alive_sec,
        shortcut_name=eff_shortcut,
    )
    launcher_path.write_text(script_text, encoding="utf-8", newline="\n")
    os.chmod(launcher_path, 0o755)

    git_synced = False
    g_name = str(profile.get("git_author_name") or "").strip()
    g_mail = str(profile.get("git_author_email") or "").strip()
    if sync_git_identity and g_name and g_mail:
        subprocess.run(["git", "config", "--global", "user.name", g_name], check=False)
        subprocess.run(["git", "config", "--global", "user.email", g_mail], check=False)
        git_synced = True

    return {
        "ssh_host_alias": host,
        "shortcut_name": eff_shortcut,
        "launcher_path": str(launcher_path),
        "local_config_path": str(cfg_path),
        "remote_manager_bin": remote_mgr,
        "default_target": default_tgt,
        "git_identity_synced": git_synced,
    }
