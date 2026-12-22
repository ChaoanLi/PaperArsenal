"""Configurable 3-vendor headless agent runners, egress probes, and materialized prose-blind sandboxes."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
from typing import Any

from paper_arsenal.gates import GateResult


@dataclass
class AgentRosterConfig:
    carbon_cmd: str = "agy"
    astra_cmd: str = "codex"
    astra_model: str = "gpt-6.3-astra"
    opus_cmd: str = "claude"
    opus_model: str = "claude-opus-5-5"
    timeout_sec: int = 240
    carbon_model: str = "gemini-4-carbon-high"
    astra_effort: str = "high"
    opus_effort: str = "high"
    carbon_effort: str = "high"


def probe_agent_clis(cfg: AgentRosterConfig | None = None) -> dict[str, dict[str, Any]]:
    """Probe installed CLI binaries and versions without hardcoding host paths."""
    c = cfg or AgentRosterConfig()
    out: dict[str, dict[str, Any]] = {}
    for role, binary in (("carbon", c.carbon_cmd), ("astra", c.astra_cmd), ("opus", c.opus_cmd)):
        resolved = shutil.which(binary)
        out[role] = {"binary": binary, "installed": resolved is not None, "resolved_path": resolved or ""}
    return out


def probe_network_egress(host: str = "api.openalex.org", port: int = 443, timeout: float = 3.0) -> bool:
    """Check whether the current node (e.g., an HPC compute node) has outbound HTTPS egress."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def materialize_phase1_blind_bundle(
    dest_dir: Path,
    raw_metrics: dict[str, Any],
    theorem_skeleton: str,
    code_diff: str,
) -> dict[str, str]:
    """Materialize an isolated prose-blind directory containing ZERO `.git` history and ZERO `paper/*.tex` prose."""
    if dest_dir.exists():
        # Refuse wiping any directory containing `.git` or unexpected user trees!
        existing_items = {p.name for p in dest_dir.iterdir()}
        if not existing_items.issubset({"raw_metrics.json", "theorem_skeleton.tex", "code.diff", "astra_output.txt"}):
            raise RuntimeError(f"Refusing to overwrite non-empty directory `{dest_dir}` for blind sandbox.")
        shutil.rmtree(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    m_path = dest_dir / "raw_metrics.json"
    t_path = dest_dir / "theorem_skeleton.tex"
    d_path = dest_dir / "code.diff"

    m_path.write_text(json.dumps(raw_metrics, indent=2, ensure_ascii=False), encoding="utf-8")
    t_path.write_text(theorem_skeleton, encoding="utf-8")
    d_path.write_text(code_diff, encoding="utf-8")

    # Mechanically assert no `.git` metadata or unauthorized files exist in the blind sandbox
    allowed = {"raw_metrics.json", "theorem_skeleton.tex", "code.diff"}
    present = {p.relative_to(dest_dir).as_posix() for p in dest_dir.rglob("*") if p.is_file()}
    if present != allowed or (dest_dir / ".git").exists():
        raise RuntimeError(f"Blind sandbox contamination detected: {present}")

    manifest_payload = (
        hashlib.sha256(m_path.read_bytes()).hexdigest()
        + "|"
        + hashlib.sha256(t_path.read_bytes()).hexdigest()
        + "|"
        + hashlib.sha256(d_path.read_bytes()).hexdigest()
    )
    bundle_sha = hashlib.sha256(manifest_payload.encode("utf-8")).hexdigest()
    return {
        "blind_dir": str(dest_dir),
        "bundle_sha256": bundle_sha,
    }


def _cli_usage(proc: subprocess.CompletedProcess) -> dict[str, Any]:
    """Keep CLI counters separate from the model's answer."""
    metadata: dict[str, Any] = {}
    tokens = re.search(r"(?im)^tokens used:?\s*(\d[\d,]*)", proc.stderr or "")
    if tokens:
        metadata["usage"] = {"total_tokens": int(tokens[1].replace(",", ""))}
    for line in (proc.stdout or "").splitlines():
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("event") == "result" and isinstance(event.get("result"), dict):
            event = event["result"]
        elif event.get("type") not in ("turn.completed", "result"):
            continue
        usage = event.get("usage") or event.get("token_usage")
        if isinstance(usage, dict):
            metadata["usage"] = usage
        if type(event.get("retries")) is int:
            metadata["retries"] = event["retries"]
    return metadata


def _opus_response(text: str) -> str:
    """Unwrap the CLI envelope without passing its usage or session metadata to a reviewer."""
    try:
        envelope = json.loads(text)
    except ValueError:
        return text
    if isinstance(envelope, dict) and envelope.get("type") == "result":
        return str(envelope.get("result") or "")
    return text


def invoke_headless_vendor_agent(
    role: str,
    prompt: str,
    work_dir: Path,
    cfg: AgentRosterConfig | None = None,
) -> GateResult:
    """Invoke `astra` (`codex`) or `opus` (`claude`) or `carbon` safely via stdin (`PYTHONUTF8=1`, `shell=False`)."""
    c = cfg or AgentRosterConfig()
    child_env = dict(os.environ)
    child_env["PYTHONUTF8"] = "1"

    payload = prompt
    if role not in {"astra", "opus", "carbon"}:
        raise ValueError(f"Unknown agent role: {role}")
    if role == "astra":
        exe = shutil.which(c.astra_cmd)
        if not exe:
            return GateResult(
                gate_name="agent_astra",
                status="UNAVAILABLE",
                summary=f"`{c.astra_cmd}` CLI is not installed on PATH.",
                remediation="Install Codex CLI or run Phase-1 audit on a node with agent access.",
            )
        out_file = work_dir / f"astra_output_{os.getpid()}.txt"
        if out_file.exists():
            out_file.unlink()
        cmd = [
            exe,
            "exec",
            "-m",
            c.astra_model,
            "-c", f'model_reasoning_effort="{c.astra_effort}"',
            "--ephemeral",
            "-s",
            "read-only",
            "-C",
            str(work_dir),
            "--skip-git-repo-check",
            "-o",
            str(out_file),
            "-",
        ]
    elif role == "opus":
        exe = shutil.which(c.opus_cmd)
        if not exe:
            return GateResult(
                gate_name="agent_opus",
                status="UNAVAILABLE",
                summary=f"`{c.opus_cmd}` CLI is not installed on PATH.",
                remediation="Install Claude Code CLI or run narrative review on a login/controller node.",
            )
        out_file = None
        cmd = [exe, "-p", "--model", c.opus_model, "--effort", c.opus_effort,
               "--output-format", "json", "--no-session-persistence", "--tools", ""]
    else:
        exe = shutil.which(c.carbon_cmd)
        if not exe:
            return GateResult(
                gate_name="agent_carbon",
                status="UNAVAILABLE",
                summary=f"`{c.carbon_cmd}` CLI is not installed on PATH.",
                remediation="Configure `carbon_cmd` in AgentRosterConfig.",
            )
        out_file = None
        # A bare -p can ignore piped input. Keep prompts off the process list.
        cmd = [exe, "--no-server", "--model", c.carbon_model, "--effort", c.carbon_effort,
               "--disable-slash-commands", "--input-format", "stream-json",
               "--output-format", "stream-json"]
        payload = json.dumps({"event": "user", "message": {
            "content": [{"type": "text", "text": prompt}]}}) + "\n"

    try:
        proc = subprocess.run(
            cmd,
            input=payload,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            cwd=str(work_dir),
            env=child_env,
            timeout=c.timeout_sec,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return GateResult(
            gate_name=f"agent_{role}",
            status="BLOCKED",
            summary=f"{role} invocation timed out after {c.timeout_sec}s.",
            remediation="Retry or check API network latency from this cluster node.",
        )
    except OSError as exc:
        return GateResult(
            gate_name=f"agent_{role}",
            status="BLOCKED",
            summary=f"OS error invoking {role}: {exc}",
        )

    combined_err = f"{proc.stderr or ''}\n{proc.stdout or ''}".lower()
    if proc.returncode != 0:
        is_quota_or_auth = any(
            tok in combined_err
            for tok in (
                "quota",
                "rate limit",
                "rate_limit",
                "usage limit",
                "hit your limit",
                "credit balance",
                "insufficient_quota",
                "too many requests",
                "overloaded",
                "capacity",
                "billing",
                "unauthorized",
                "401",
                "429",
                "502",
                "503",
                "504",
                "network",
                "connection",
            )
        )
        detail = ((proc.stderr or "").strip() or (proc.stdout or "").strip())[:180]
        sum_msg = f"{role} exited with code {proc.returncode}" + (f": {detail}" if detail else ".")
        return GateResult(
            gate_name=f"agent_{role}",
            status="BLOCKED" if is_quota_or_auth else "FAIL",
            summary=sum_msg,
            evidence={"stderr": (proc.stderr or "")[:600], "stdout_tail": (proc.stdout or "")[-600:], **_cli_usage(proc)},
            remediation="Reconnect API credentials / wait for quota reset / check compute-node egress before resuming autopilot.",
        )

    text_out = (
        out_file.read_text(encoding="utf-8", errors="replace")
        if (out_file is not None and out_file.is_file())
        else (proc.stdout or "")
    )
    if role == "opus":
        text_out = _opus_response(text_out)
    if role == "carbon":
        raw_stream = text_out
        try:
            events = [json.loads(line) for line in raw_stream.splitlines() if line.strip()]
            models = [e["init"]["model"] for e in events if e["event"] == "init"]
            result = events[-1]["result"]
            if models != [c.carbon_model] or result["status"] != "SUCCESS":
                raise ValueError
            resp_val = result["response"]
            if not isinstance(resp_val, str):
                raise TypeError
            text_out = resp_val
        except (ValueError, TypeError, IndexError, KeyError):
            low_stream = raw_stream.lower()
            stream_quota = any(
                tok in low_stream for tok in ("quota", "rate limit", "rate_limit", "429", "overloaded", "capacity", "resource_exhausted")
            )
            return GateResult(
                gate_name="agent_carbon",
                status="BLOCKED" if stream_quota else "FAIL",
                summary="Invalid agy stream, unsuccessful result or unexpected model.",
                evidence={"stdout_tail": raw_stream[-600:], **_cli_usage(proc)},
            )
    if not text_out.strip():
        return GateResult(
            gate_name=f"agent_{role}",
            status="FAIL",
            summary=f"{role} exited 0 but returned empty output.",
        )
    return GateResult(
        gate_name=f"agent_{role}",
        status="PASS",
        summary=f"{role} completed headless review.",
        evidence={"output": text_out, **_cli_usage(proc)},
    )


def _assert_no_escaping_symlinks(worktree_dir: Path) -> list[str]:
    """Verify no symlink inside `worktree_dir` escapes outside the isolated trial worktree."""
    wt = worktree_dir.resolve()
    escapes: list[str] = []
    if not wt.is_dir():
        return escapes
    for p in wt.rglob("*"):
        if p.is_symlink():
            try:
                target = p.resolve()
                if not target.is_relative_to(wt):
                    escapes.append(f"{p.relative_to(wt).as_posix()} -> {target}")
            except OSError:
                escapes.append(p.relative_to(wt).as_posix())
    return escapes


def invoke_workspace_executor_agent(
    role: str,
    prompt: str,
    worktree_dir: Path,
    cfg: AgentRosterConfig | None = None,
) -> GateResult:
    """Invoke an `ARIS`/`autoresearch`-style tool-enabled Executor scoped strictly to `worktree_dir`.

    Unlike `invoke_headless_vendor_agent` (which keeps Reviewers/Judges strictly read-only with `--tools ""`
    and `-s read-only`), the Executor may read, edit, and run local verification tools inside the isolated
    trial `worktree_dir` while never touching the user's original project tree outside `.foundry/`.
    """
    c = cfg or AgentRosterConfig()
    wt = worktree_dir.resolve()
    wt.mkdir(parents=True, exist_ok=True)
    child_env = dict(os.environ)
    child_env["PYTHONUTF8"] = "1"
    child_env["MPLBACKEND"] = "Agg"

    payload = prompt
    out_file: Path | None = None
    if role not in {"astra", "opus", "carbon"}:
        raise ValueError(f"Unknown agent role: {role}")

    if role == "astra":
        exe = shutil.which(c.astra_cmd)
        if not exe:
            return GateResult(
                gate_name="executor_astra",
                status="UNAVAILABLE",
                summary=f"`{c.astra_cmd}` CLI is not installed on PATH.",
            )
        out_file = wt.parent / f"executor_astra_{os.getpid()}.txt"
        if out_file.exists():
            out_file.unlink()
        cmd = [
            exe,
            "exec",
            "-m",
            c.astra_model,
            "-c",
            f'model_reasoning_effort="{c.astra_effort}"',
            "--ephemeral",
            "-s",
            "workspace-write",
            "-C",
            str(wt),
            "--skip-git-repo-check",
            "-o",
            str(out_file),
            "-",
        ]
    elif role == "opus":
        exe = shutil.which(c.opus_cmd)
        if not exe:
            return GateResult(
                gate_name="executor_opus",
                status="UNAVAILABLE",
                summary=f"`{c.opus_cmd}` CLI is not installed on PATH.",
            )
        cmd = [
            exe,
            "-p",
            "--model",
            c.opus_model,
            "--effort",
            c.opus_effort,
            "--output-format", "json",
            "--no-session-persistence",
            "--permission-mode",
            "acceptEdits",
            "--allowedTools",
            "Read,Edit,Write,Bash,Glob,Grep",
        ]
    else:
        exe = shutil.which(c.carbon_cmd)
        if not exe:
            return GateResult(
                gate_name="executor_carbon",
                status="UNAVAILABLE",
                summary=f"`{c.carbon_cmd}` CLI is not installed on PATH.",
            )
        cmd = [
            exe,
            "--no-server",
            "--model",
            c.carbon_model,
            "--effort",
            c.carbon_effort,
            "--disable-slash-commands",
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
        ]
        payload = json.dumps({"event": "user", "message": {"content": [{"type": "text", "text": prompt}]}}) + "\n"

    try:
        proc = subprocess.run(
            cmd,
            input=payload,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            cwd=str(wt),
            env=child_env,
            timeout=c.timeout_sec,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return GateResult(
            gate_name=f"executor_{role}",
            status="BLOCKED",
            summary=f"{role} workspace executor timed out after {c.timeout_sec}s.",
        )
    except OSError as exc:
        return GateResult(
            gate_name=f"executor_{role}",
            status="BLOCKED",
            summary=f"OS error invoking {role} executor: {exc}",
        )

    escapes = _assert_no_escaping_symlinks(wt)
    if escapes:
        return GateResult(
            gate_name=f"executor_{role}",
            status="FAIL",
            summary=f"Blocked escaping symlink(s) created in trial worktree: {escapes}",
        )

    combined_err = f"{proc.stderr or ''}\n{proc.stdout or ''}".lower()
    if proc.returncode != 0:
        is_quota_or_auth = any(
            tok in combined_err
            for tok in (
                "quota",
                "rate limit",
                "rate_limit",
                "usage limit",
                "hit your limit",
                "credit balance",
                "insufficient_quota",
                "too many requests",
                "overloaded",
                "capacity",
                "billing",
                "unauthorized",
                "401",
                "429",
                "502",
                "503",
                "504",
                "network",
                "connection",
            )
        )
        detail = ((proc.stderr or "").strip() or (proc.stdout or "").strip())[:180]
        sum_msg = f"{role} executor exited with code {proc.returncode}" + (f": {detail}" if detail else ".")
        return GateResult(
            gate_name=f"executor_{role}",
            status="BLOCKED" if is_quota_or_auth else "FAIL",
            summary=sum_msg,
            evidence={"stderr": (proc.stderr or "")[:600], "stdout_tail": (proc.stdout or "")[-600:], **_cli_usage(proc)},
        )

    text_out = (
        out_file.read_text(encoding="utf-8", errors="replace")
        if (out_file is not None and out_file.is_file())
        else (proc.stdout or "")
    )
    if role == "opus":
        text_out = _opus_response(text_out)
    if role == "carbon":
        raw_stream = text_out
        try:
            events = [json.loads(line) for line in raw_stream.splitlines() if line.strip()]
            models = [e["init"]["model"] for e in events if e["event"] == "init"]
            result = events[-1]["result"]
            if models != [c.carbon_model] or result["status"] != "SUCCESS":
                raise ValueError
            resp_val = result["response"]
            if not isinstance(resp_val, str):
                raise TypeError
            text_out = resp_val
        except (ValueError, TypeError, IndexError, KeyError):
            low_stream = raw_stream.lower()
            stream_quota = any(
                tok in low_stream for tok in ("quota", "rate limit", "rate_limit", "429", "overloaded", "capacity", "resource_exhausted")
            )
            return GateResult(
                gate_name="executor_carbon",
                status="BLOCKED" if stream_quota else "FAIL",
                summary="Invalid agy stream, unsuccessful result or unexpected model.",
                evidence={"stdout_tail": raw_stream[-600:], **_cli_usage(proc)},
            )

    return GateResult(
        gate_name=f"executor_{role}",
        status="PASS",
        summary=f"{role} completed workspace trial execution.",
        evidence={"output": text_out, **_cli_usage(proc)},
    )
