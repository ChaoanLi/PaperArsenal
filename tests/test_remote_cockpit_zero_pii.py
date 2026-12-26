"""Tests for privacy-preserving `arsenal remote` cockpit bootstrap & strict zero-PII enforcement."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess

from paper_arsenal.cli import build_parser
from paper_arsenal.hpc.remote_cockpit import (
    connect_and_install_local_cockpit,
    discover_local_ssh_hosts,
    init_server_remote_profile,
    render_local_shortcut_script,
)


def test_discover_ssh_hosts_and_one_command_connect(tmp_path: Path) -> None:
    fake_home = tmp_path / "laptop_home"
    ssh_dir = fake_home / ".ssh"
    ssh_dir.mkdir(parents=True)
    (ssh_dir / "config").write_text(
        "\n".join(
            [
                "Host github.com",
                "    User git",
                "Host my-hpc",
                "    Hostname login.example.org",
                "    User researcher",
                "Host *",
                "    AddKeysToAgent yes",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    hosts = discover_local_ssh_hosts(ssh_dir / "config")
    assert len(hosts) == 1
    assert hosts[0]["alias"] == "my-hpc"
    assert hosts[0]["hostname"] == "login.example.org"

    server_prof_path = tmp_path / "cluster_home" / ".arsenal" / "remote_profile.json"
    srv = init_server_remote_profile(
        server_prof_path,
        remote_manager_bin="~/.local/bin/papers",
        default_target="hq",
        default_shortcut="hc",
        git_author_name="Jane Researcher",
        git_author_email="12345+janer@users.noreply.github.com",
    )
    assert Path(srv["profile_path"]).is_file()
    assert (os.stat(server_prof_path).st_mode & 0o777) == 0o600

    def fake_ssh_runner(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        assert cmd[0] == "ssh" and cmd[1] == "my-hpc"
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(srv["profile"]), stderr="")

    res = connect_and_install_local_cockpit(
        home_dir=fake_home,
        ssh_runner=fake_ssh_runner,
    )
    assert res["ssh_host_alias"] == "my-hpc"
    assert res["shortcut_name"] == "hc"
    launcher = Path(res["launcher_path"])
    assert launcher.is_file()
    assert os.access(launcher, os.X_OK)
    cfg_file = Path(res["local_config_path"])
    assert (os.stat(cfg_file).st_mode & 0o777) == 0o600

    # Verify generated bash launcher passes `bash -n` syntax check
    chk = subprocess.run(["bash", "-n", str(launcher)], capture_output=True, text=True, check=False)
    assert chk.returncode == 0, chk.stderr


def test_remote_cockpit_source_contains_zero_hardcoded_institution_or_user_pii() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    cockpit_src = (repo_root / "src" / "paper_arsenal" / "hpc" / "remote_cockpit.py").read_text(encoding="utf-8")
    low = cockpit_src.lower()
    # Construct forbidden tokens dynamically so this test file itself contains zero literal institution identifiers
    forbidden_tokens = ("." + "ta" + "mu", "ta" + "mus", "slogin" + "-", "users.noreply." + "github.com", "id_ed25519" + "_")
    for forbidden_fragment in forbidden_tokens:
        assert forbidden_fragment not in low

    script = render_local_shortcut_script(ssh_host_alias="cluster-a", shortcut_name="rc")
    assert "cluster-a" in script
    assert "--stay" in script
    assert "--hop" in script

    parser = build_parser()
    ns = parser.parse_args(["remote", "connect", "--host", "cluster-a", "--shortcut", "vp", "--sync-git-identity"])
    assert ns.cmd == "remote" and ns.remote_cmd == "connect" and ns.sync_git_identity is True
