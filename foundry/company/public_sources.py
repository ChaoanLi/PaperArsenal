"""Read-only public discovery. No authenticated or browser-backed channels."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unicodedata
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def validate_public_rd_query(query: str) -> str:
    if (
        not 1 <= len(query) <= 80
        or len(query.split()) > 8
        or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9-]{0,23}(?: +[a-zA-Z0-9][a-zA-Z0-9-]{0,23})*", query)
        or re.search(
            r"(?i)\b(?:sk-|gh[pousr]-|akia|bearer|token|secret|password|passwd|passphrase|pwd|credential|api-?key|"
            r"unpublished|private|confidential|internal|project|draft|manuscript|worktree|foundry|arsenal|"
            r"bead-|rfc-|trial-|run-|exp-|paper-|v0\b)|\d{5}|[a-f0-9]{12}",
            query,
        )
        or any(
            re.search(r"[a-z][A-Z][a-z]", term)
            and term.casefold()
            not in {"openalex", "github", "pytorch", "latex", "bibtex", "sqlite", "openreview", "arxiv"}
            for term in query.split()
        )
    ):
        raise ValueError("Use at most eight short public keywords without paths, IDs or credentials")
    return " ".join(query.split())


def _clean(value, limit):
    return "".join(c for c in str(value or "") if not unicodedata.category(c).startswith("C"))[:limit]


def _signal(channel, item):
    title = item.get("title") or item.get("full_name") or item.get("display_name")
    return {
        "epistemic_tag": "UNTRUSTED_EXTERNAL_SCOUT_SIGNAL",
        "channel": channel,
        "title": _clean(title, 180),
        "url": _clean(item.get("html_url") or item.get("url") or item.get("doi") or item.get("id"), 500),
        "snippet": _clean(item.get("snippet") or item.get("text") or item.get("description") or title, 500),
    }


def _public_api(channel, query):
    if channel == "github":
        url = "https://api.github.com/search/repositories?" + urlencode({"q": query + " is:public", "per_page": 10})
    else:
        url = "https://api.openalex.org/works?" + urlencode({"search": query, "per_page": 10})
    with urlopen(Request(url, headers={"User-Agent": "PaperArsenal-public-scout"}), timeout=10) as response:
        data = json.loads(response.read(2_000_000))
    return data.get("items", data.get("results", []))


def _run(argv, timeout):
    with tempfile.TemporaryDirectory() as home:
        env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP") if key in os.environ}
        env.update(
            HOME=home,
            USERPROFILE=home,
            APPDATA=home,
            LOCALAPPDATA=home,
            XDG_CONFIG_HOME=home,
            GH_CONFIG_DIR=home,
            PYTHONNOUSERSITE="1",
        )
        return subprocess.run(
            argv,
            capture_output=True,
            encoding="utf-8",
            timeout=timeout,
            cwd=home,
            env=env,
            stdin=subprocess.DEVNULL,
            check=False,
        )


def agent_reach_search(query, runner_fn=None, timeout=20):
    exe = shutil.which("agent-reach") or ("agent-reach" if runner_fn else None)
    if not exe:
        return None
    run = runner_fn or (lambda args: _run(args, timeout))
    doctor = run([exe, "doctor"])
    diagnostic = getattr(doctor, "stdout", doctor)
    if isinstance(diagnostic, str):
        try:
            diagnostic = json.loads(diagnostic)
        except ValueError:
            pass
    version = diagnostic.get("version", "") if isinstance(diagnostic, dict) else str(diagnostic)
    old = re.search(r"(?i)(?:^|agent-reach\s+)v?1\.[0-5](?:\.|\b)", version)
    modern = [exe, "github", "search", query, "--backend", "github-api"]
    legacy = [exe, "search", query, "--json"]
    for argv in [legacy] if old else [modern, legacy]:
        result = run(argv)
        raw = getattr(result, "stdout", result)
        if getattr(result, "returncode", 0) and not raw:
            if getattr(result, "returncode") == 2:
                continue
            raise ValueError("Public source unavailable")
        data = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
        if isinstance(data, dict) and data.get("ok") is False:
            # Do not switch backends after a login, rate or platform block.
            if (data.get("error") or {}).get("code") == "BAD_INPUT":
                continue
            raise ValueError("Public source unavailable")
        if isinstance(data, dict):
            data = data.get("items", data.get("results", data.get("data", [])))
        if isinstance(data, dict):
            data = data.get("items", data.get("results", []))
        return data if isinstance(data, list) else []
    return []


def collect_signals(query, channels, runner_fn=None, timeout=20):
    query = validate_public_rd_query(query)
    signals, unavailable = [], []
    for channel in dict.fromkeys(channels):
        if channel not in ("github", "openalex"):
            raise ValueError("Unsupported public channel")
        try:
            rows = agent_reach_search(query, runner_fn, timeout) if channel == "github" else None
            if rows is None:
                rows = _public_api(channel, query)
            signals.extend(_signal(channel, row) for row in rows[:10] if isinstance(row, dict))
        except (ValueError, OSError, subprocess.SubprocessError, TypeError, AttributeError):
            unavailable.append(channel)
    return signals, unavailable
