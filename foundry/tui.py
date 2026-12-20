"""Zero-dependency cross-platform Terminal TUI (`arsenal top`) and streaming monitor (`arsenal watch`).

Designed specifically so researchers working over bare SSH (e.g., Slurm HPC clusters where
terminal HTML rendering is poor) or Windows PowerShell / macOS / Linux get an instant,
keyboard-navigable 5-tab command center using only Python 3.10+ standard library.
"""

from __future__ import annotations

import getpass
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Any

from foundry import __version__
from foundry.agents.runners import probe_agent_clis
from foundry.align import _infer_project_profile
from foundry.autopilot.engine import get_daemon_status
from foundry.briefing.dashboard import CHECKLIST_SPEC
from foundry.ledger.store import FoundryLedger


_SPARK_UNICODE = "▁▂▃▄▅▆▇█"
_SPARK_ASCII = "._-~=+#@"

_TAB_TITLES: tuple[tuple[int, str], ...] = (
    (1, "Overview & Gates"),
    (2, "Trajectory (results.tsv)"),
    (3, "ARIS Reviews (W1..Wk)"),
    (4, "Live Diff (v0->incumbent)"),
    (5, "Compute & Slurm"),
)


def enable_windows_ansi() -> bool:
    """Enable VT100 ANSI escape processing on Windows consoles when running in a real terminal."""
    if os.name != "nt":
        return True
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)  # ENABLE_VIRTUAL_TERMINAL_PROCESSING
            return True
    except Exception:
        return False
    return False


def _supports_utf8_stdout() -> bool:
    enc = getattr(sys.stdout, "encoding", None) or ""
    if "utf" in enc.lower():
        return True
    reconf = getattr(sys.stdout, "reconfigure", None)
    if callable(reconf):
        try:
            reconf(encoding="utf-8", errors="replace")
            return True
        except Exception:
            return False
    return False


def render_sparkline(scores: list[float], ascii_only: bool = False) -> str:
    """Render a compact Unicode (`▁▂▃▄▅▆▇█`) or ASCII (`._-~=+#@`) trajectory sparkline."""
    if not scores:
        return "-" if ascii_only else "—"
    alphabet = _SPARK_ASCII if ascii_only else _SPARK_UNICODE
    lo = min(scores)
    hi = max(scores)
    if hi - lo < 1e-9:
        mid = alphabet[len(alphabet) // 2]
        return mid * min(len(scores), 16)
    window = scores[-16:]
    chars: list[str] = []
    scale = len(alphabet) - 1
    for val in window:
        idx = int(round(((val - lo) / (hi - lo)) * scale))
        idx = max(0, min(scale, idx))
        chars.append(alphabet[idx])
    return "".join(chars)


def _parse_results_tsv(tsv_path: Path) -> list[dict[str, Any]]:
    if not tsv_path.is_file():
        return []
    lines = [ln for ln in tsv_path.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
    if len(lines) <= 1:
        return []
    headers = lines[0].split("\t")
    rows: list[dict[str, Any]] = []
    for raw in lines[1:]:
        parts = raw.split("\t")
        rec: dict[str, Any] = {}
        for idx, h in enumerate(headers):
            rec[h] = parts[idx] if idx < len(parts) else ""
        try:
            rec["review_score_num"] = float(rec.get("review_score") or 0.0)
        except ValueError:
            rec["review_score_num"] = 0.0
        try:
            rec["must_fix_num"] = int(rec.get("must_fix_count") or 0)
        except ValueError:
            rec["must_fix_num"] = 0
        rows.append(rec)
    return rows


def _read_review_state(json_path: Path) -> dict[str, Any]:
    if not json_path.is_file():
        return {"round": 0, "scores": [], "weaknesses": []}
    try:
        data = json.loads(json_path.read_text(encoding="utf-8", errors="replace"))
        if isinstance(data, dict):
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return {"round": 0, "scores": [], "weaknesses": []}


def _read_project_diff(w_dir: Path, max_lines: int = 160) -> str:
    candidates = [
        w_dir / ".foundry" / "candidates" / "v0_to_incumbent.diff",
        w_dir / ".foundry" / "reports" / "v0_to_incumbent.diff",
    ]
    cand_root = w_dir / ".foundry" / "candidates"
    if cand_root.is_dir():
        diffs = sorted(cand_root.rglob("*.diff"), key=lambda p: p.stat().st_mtime if p.exists() else 0.0, reverse=True)
        candidates.extend(diffs[:2])
    for fp in candidates:
        if fp.is_file():
            raw_lines = fp.read_text(encoding="utf-8", errors="replace").splitlines()
            if raw_lines:
                clipped = raw_lines[:max_lines]
                if len(raw_lines) > max_lines:
                    clipped.append(f"... ({len(raw_lines) - max_lines} additional diff lines truncated)")
                return "\n".join(clipped)
    return ""


def _probe_live_squeue() -> list[dict[str, str]]:
    squeue_bin = shutil.which("squeue")
    if not squeue_bin:
        return []
    user = os.environ.get("USER") or os.environ.get("USERNAME") or getpass.getuser()
    try:
        pr = subprocess.run(
            [squeue_bin, "-u", user, "-h", "-o", "%i|%j|%T|%M|%P"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=3.5,
            check=False,
        )
        if pr.returncode != 0:
            return []
        jobs: list[dict[str, str]] = []
        for ln in pr.stdout.splitlines():
            parts = [x.strip() for x in ln.split("|")]
            if len(parts) >= 5:
                jobs.append(
                    {
                        "job_id": parts[0],
                        "name": parts[1],
                        "state": parts[2],
                        "elapsed": parts[3],
                        "partition": parts[4],
                    }
                )
        return jobs[:20]
    except (OSError, subprocess.SubprocessError):
        return []


def build_dashboard_snapshot(ledger: FoundryLedger, home_dir: Path, scratch_dir: Path) -> dict[str, Any]:
    """Assemble the unified live state snapshot shared by `arsenal top`, `arsenal watch`, and `arsenal serve`."""
    raw_projects = ledger.list_projects()
    daemon = get_daemon_status(home_dir)
    probed_agents = probe_agent_clis()
    ready_agents = [name for name, info in probed_agents.items() if info.get("installed")]
    live_squeue = _probe_live_squeue()

    projects_out: list[dict[str, Any]] = []
    for p in raw_projects:
        w_dir = Path(str(p.get("workspace_dir") or "."))
        meta = p.get("autopilot") or {}
        chk_raw = p.get("checklist") or []
        chk_map = {c["item_id"]: c for c in chk_raw}
        checklist_rows: list[dict[str, str]] = []
        passed_gates = 0
        for item_id, en_lbl, zh_lbl in CHECKLIST_SPEC:
            c = chk_map.get(item_id, {"status": "PENDING", "summary": ""})
            st = str(c.get("status") or "PENDING")
            if st in {"PASS", "DRAFTED", "SKIPPED_BY_SCOPE"}:
                passed_gates += 1
            checklist_rows.append(
                {
                    "item_id": item_id,
                    "label_en": en_lbl,
                    "label_zh": zh_lbl,
                    "status": st,
                    "summary": str(c.get("summary") or ""),
                }
            )

        tsv_rows = _parse_results_tsv(w_dir / ".foundry" / "results.tsv")
        scores = [float(r["review_score_num"]) for r in tsv_rows if r["review_score_num"] > 0]
        rev_state = _read_review_state(w_dir / ".foundry" / "REVIEW_STATE.json")
        history = rev_state.get("score_history") or rev_state.get("scores")
        if isinstance(history, list) and history:
            scores = []
            for s_item in history:
                if isinstance(s_item, (int, float)):
                    scores.append(float(s_item))
                elif isinstance(s_item, dict) and isinstance(s_item.get("score"), (int, float)):
                    scores.append(float(s_item["score"]))

        keep_cnt = sum(1 for r in tsv_rows if r.get("status") == "keep")
        discard_cnt = sum(1 for r in tsv_rows if r.get("status") in {"discard", "crash"})
        backlog_items = p.get("backlog") or []
        open_backlog = [b for b in backlog_items if b.get("status") in {"OPEN", "OPEN_RETRY", "IN_FLIGHT_SLURM"}]
        resolved_backlog = [b for b in backlog_items if b.get("status") == "RESOLVED"]

        align_data: dict[str, Any] = {}
        for align_cand in (w_dir / ".arsenal" / "alignment.json", w_dir.parent / ".arsenal" / "alignment.json"):
            if align_cand.is_file():
                try:
                    align_data = json.loads(align_cand.read_text(encoding="utf-8", errors="replace"))
                    break
                except (OSError, json.JSONDecodeError):
                    pass

        projects_out.append(
            {
                "project_id": str(p["project_id"]),
                "title": str(p.get("title") or p["project_id"]),
                "target_venue": str(p.get("target_venue") or "ICML"),
                "workspace_dir": str(w_dir),
                "work_state": str(meta.get("work_state") or "IDLE"),
                "scope": str(meta.get("scope") or "full"),
                "promotions_count": int(meta.get("promotions_count") or 0),
                "agent_calls_used": int(meta.get("agent_calls_used") or 0),
                "gpu_hours_reserved": float(meta.get("gpu_hours_reserved") or 0.0),
                "latest_epoch_id": str(meta.get("incumbent_epoch_id") or meta.get("latest_epoch_id") or "-"),
                "last_summary": str(meta.get("last_summary") or ""),
                "original_sha256": str(meta.get("baseline_tree_sha256") or meta.get("original_tree_sha256") or "")[:16],
                "passed_gates": passed_gates,
                "total_gates": len(CHECKLIST_SPEC),
                "checklist": checklist_rows,
                "results_tsv": tsv_rows[-25:],
                "score_history": scores,
                "keep_count": keep_cnt,
                "discard_count": discard_cnt,
                "review_state": rev_state,
                "open_backlog": open_backlog[:12],
                "open_backlog_count": len(open_backlog),
                "resolved_backlog_count": len(resolved_backlog),
                "live_diff": "" if meta.get("scope") == "layout_only" else _read_project_diff(w_dir),
                "slurm_jobs": p.get("slurm_jobs") or [],
                "autonomy_tier": str(align_data.get("autonomy_tier") or "advise"),
            }
        )

    cwd_profile = _infer_project_profile(Path.cwd()) if not projects_out else None
    return {
        "schema_version": "arsenal.dashboard/2.1",
        "version": __version__,
        "generated_at_utc": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
        "chain_integrity_ok": ledger.verify_chain_integrity(),
        "daemon": daemon,
        "agents": {
            "probed": probed_agents,
            "ready": ready_agents,
            "cross_vendor_ready": len(ready_agents) >= 2,
        },
        "compute": {
            "slurm_available": bool(shutil.which("sbatch")),
            "live_squeue": live_squeue,
        },
        "cwd_unregistered_hint": cwd_profile,
        "projects": projects_out,
    }


class _AnsiPalette:
    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled

    def wrap(self, code: str, text: str) -> str:
        return f"\x1b[{code}m{text}\x1b[0m" if self.enabled else text

    def bold(self, text: str) -> str:
        return self.wrap("1", text)

    def dim(self, text: str) -> str:
        return self.wrap("2", text)

    def oxblood(self, text: str) -> str:
        return self.wrap("1;31", text)

    def brass(self, text: str) -> str:
        return self.wrap("1;33", text)

    def green(self, text: str) -> str:
        return self.wrap("1;32", text)

    def cyan(self, text: str) -> str:
        return self.wrap("1;36", text)

    def red(self, text: str) -> str:
        return self.wrap("31", text)

    def active_tab(self, text: str) -> str:
        return self.wrap("1;37;41", text)


def _clip(text: str, max_len: int) -> str:
    clean = " ".join(str(text).splitlines()).strip()
    if len(clean) <= max_len:
        return clean
    return clean[: max(1, max_len - 1)] + ("~" if max_len < 4 else "...")


def render_tui_frame(
    snapshot: dict[str, Any],
    selected_idx: int = 0,
    active_tab: int = 1,
    width: int = 108,
    height: int = 32,
    color: bool = True,
    ascii_only: bool = False,
) -> str:
    """Render one crisp terminal frame for `arsenal top`."""
    w = max(76, min(width, 160))
    pal = _AnsiPalette(color)
    rule_ch = "-" if ascii_only else "─"
    heavy_ch = "=" if ascii_only else "━"

    daemon = snapshot.get("daemon") or {}
    d_running = bool(daemon.get("daemon_running"))
    d_badge = (
        pal.green(f"● RUNNING (pid={daemon.get('pid')}, cycle={daemon.get('cycle')}/{daemon.get('max_cycles')})")
        if d_running
        else pal.brass("○ STANDBY (zero idle burn)")
    )
    if ascii_only:
        d_badge = d_badge.replace("●", "*").replace("○", "o")

    ready_agents = (snapshot.get("agents") or {}).get("ready") or []
    agents_badge = ", ".join(ready_agents) if ready_agents else "deterministic-gates"
    chain_badge = pal.green("VERIFIED") if snapshot.get("chain_integrity_ok") else pal.red("ALERT")

    lines: list[str] = []
    title_str = f" PAPERARSENAL v{snapshot.get('version', __version__)} · TERMINAL RESEARCH & INTEGRITY COMMAND CENTER "
    lines.append(pal.oxblood(heavy_ch * w))
    lines.append(f"{pal.bold(title_str)}  {pal.dim(str(snapshot.get('generated_at_utc', '')))}")
    lines.append(f" Daemon: {d_badge}  |  Agents: {pal.cyan(agents_badge)}  |  Ledger Hash-Chain: {chain_badge}")
    lines.append(pal.dim(rule_ch * w))

    # Tab bar
    tab_chunks: list[str] = []
    for t_num, t_name in _TAB_TITLES:
        lbl = f" [{t_num}] {t_name} "
        tab_chunks.append(pal.active_tab(lbl) if t_num == active_tab else pal.dim(lbl))
    lines.append("".join(tab_chunks))
    lines.append(pal.dim(rule_ch * w))

    projs: list[dict[str, Any]] = snapshot.get("projects") or []
    if not projs:
        lines.append(pal.brass(" No projects registered in ledger yet."))
        cwd_hint = snapshot.get("cwd_unregistered_hint")
        if isinstance(cwd_hint, dict) and cwd_hint.get("main_tex"):
            lines.append(
                pal.cyan(
                    f" Detected manuscript in current folder: `{cwd_hint['main_tex']}` "
                    f"(inferred venue: {cwd_hint.get('inferred_venue', 'UNDETERMINED')})"
                )
            )
        lines.append(" Zero-flag quick commands:")
        lines.append("   1. `arsenal check`        (instant read-only 6-skill audit + offline HTML diff workbench)")
        lines.append("   2. `arsenal align`        (5-question Socratic workspace alignment & auto-onboarding)")
        lines.append("   3. `arsenal register`     (lock v0 SHA-256 baseline & add current folder to this TUI)")
        lines.append(pal.dim(rule_ch * w))
        lines.append(pal.dim(" Keys: [1-5] Switch Tab  [r] Refresh  [q] Quit  |  Live SSH Web Bridge: `arsenal serve`"))
        return "\n".join(lines)

    sel_i = max(0, min(selected_idx, len(projs) - 1))
    sel = projs[sel_i]

    # Multi-project roster strip
    lines.append(
        pal.bold("  PROJECT ID           VENUE               STATE                 GATES   PROMO   TRAJECTORY        BUDGET")
    )
    for idx, p in enumerate(projs[:8]):
        ptr = ">" if idx == sel_i else " "
        spark = render_sparkline(p.get("score_history") or [], ascii_only=ascii_only)
        gates_txt = f"{p['passed_gates']}/{p['total_gates']}"
        promo_txt = f"+{p['promotions_count']}"
        bud_txt = f"{p['agent_calls_used']}c/{p['gpu_hours_reserved']:.1f}h"
        row_raw = (
            f"{ptr} {_clip(p['project_id'], 19):<19}  {_clip(p['target_venue'], 18):<18}  "
            f"{_clip(p['work_state'], 20):<20}  {gates_txt:<6}  {promo_txt:<6}  {spark:<16}  {bud_txt}"
        )
        lines.append(pal.cyan(row_raw) if idx == sel_i else row_raw)
    lines.append(pal.dim(rule_ch * w))

    # Active tab detail pane for selected project
    hdr_detail = (
        f" Selected: `{sel['project_id']}` ({sel['target_venue']}, tier={sel['autonomy_tier']}, scope={sel['scope']}) "
        f"| v0 SHA-256 Lock: {sel['original_sha256'] or 'LOCKED'} | Epoch: {sel['latest_epoch_id']}"
    )
    lines.append(pal.bold(_clip(hdr_detail, w)))

    remaining_rows = max(8, height - len(lines) - 3)

    if active_tab == 1:
        for c in sel.get("checklist") or []:
            st = c["status"]
            st_fmt = (
                pal.green(f"{st:<16}")
                if st in {"PASS", "DRAFTED", "SKIPPED_BY_SCOPE"}
                else (pal.red(f"{st:<16}") if st in {"BLOCKED", "FAIL", "HOLD"} else pal.brass(f"{st:<16}"))
            )
            summ = _clip(c.get("summary") or "-", max(24, w - 48))
            lines.append(f"  [{c['item_id'][:2]}] {c['label_en']:<24} {st_fmt} {summ}")
        open_bl = sel.get("open_backlog") or []
        if open_bl and len(lines) < height - 4:
            lines.append(pal.dim(f"  Open EV Backlog ({sel['open_backlog_count']} open / {sel['resolved_backlog_count']} resolved):"))
            for b in open_bl[:3]:
                b_title = _clip(str(b.get("title") or b.get("action_type") or ""), w - 26)
                lines.append(f"    - [{b.get('status', 'OPEN')}] {b_title}")

    elif active_tab == 2:
        tsv_rows = sel.get("results_tsv") or []
        spark_full = render_sparkline(sel.get("score_history") or [], ascii_only=ascii_only)
        lines.append(
            f"  Autoresearch Git Ledger (`results.tsv`): keep={sel['keep_count']} | discard={sel['discard_count']} | curve={pal.cyan(spark_full)}"
        )
        if not tsv_rows:
            lines.append(pal.dim("  No autoresearch trials recorded yet. Run `arsenal autopilot --continuous` to start closed-loop evolution."))
        else:
            lines.append(pal.dim("  COMMIT    EPOCH            ACTION               MUST_FIX  SCORE   STATUS    DESCRIPTION"))
            for r in tsv_rows[-max(4, remaining_rows - 3):]:
                st_raw = str(r.get("status") or "")
                st_col = pal.green(f"{st_raw:<8}") if st_raw in {"keep", "seed"} else pal.brass(f"{st_raw:<8}")
                desc = _clip(str(r.get("description") or ""), max(20, w - 78))
                lines.append(
                    f"  {_clip(r.get('commit', '-'), 8):<8}  {_clip(r.get('epoch_id', '-'), 15):<15}  "
                    f"{_clip(r.get('action_type', '-'), 19):<19}  {str(r.get('must_fix_count', '0')):<8}  "
                    f"{str(r.get('review_score', '-')):<6}  {st_col}  {desc}"
                )

    elif active_tab == 3:
        rev = sel.get("review_state") or {}
        weaknesses = rev.get("weaknesses") or []
        lines.append(f"  ARIS Cross-Model Review State (`REVIEW_STATE.json`): round={rev.get('round', 0)} | tracked_weaknesses={len(weaknesses)}")
        if not weaknesses:
            lines.append(pal.dim("  No active W1..Wk referee weaknesses logged yet."))
        else:
            for wk in weaknesses[: max(5, remaining_rows - 2)]:
                wid = str(wk.get("id") or "W?")
                wst = str(wk.get("status") or "OPEN").upper()
                wsev = str(wk.get("severity") or "major")
                badge = pal.green(f"[{wst}]") if wst in {"RESOLVED", "FIXED", "CLOSED"} else pal.oxblood(f"[{wst}]")
                wsum = _clip(str(wk.get("summary") or wk.get("description") or ""), max(24, w - 34))
                lines.append(f"  {wid:<4} {badge:<12} ({wsev:<8}) {wsum}")

    elif active_tab == 4:
        diff_txt = sel.get("live_diff") or ""
        if not diff_txt:
            lines.append(pal.dim("  No candidate diff vs. v0 baseline yet (original manuscript remains 100% untouched)."))
        else:
            for d_ln in diff_txt.splitlines()[: max(6, remaining_rows - 1)]:
                clipped_ln = _clip(d_ln, w - 4)
                if d_ln.startswith("+") and not d_ln.startswith("+++"):
                    lines.append("  " + pal.green(clipped_ln))
                elif d_ln.startswith("-") and not d_ln.startswith("---"):
                    lines.append("  " + pal.red(clipped_ln))
                elif d_ln.startswith("@@"):
                    lines.append("  " + pal.cyan(clipped_ln))
                else:
                    lines.append("  " + clipped_ln)

    elif active_tab == 5:
        comp = snapshot.get("compute") or {}
        sq = comp.get("live_squeue") or []
        p_jobs = sel.get("slurm_jobs") or []
        lines.append(
            f"  Slurm Available: {comp.get('slurm_available', False)} | Project Calls Used: {sel['agent_calls_used']} | Reserved GPU-Hours: {sel['gpu_hours_reserved']:.2f}"
        )
        if sq:
            lines.append(pal.dim("  Live `squeue` Jobs:"))
            for j in sq[:6]:
                lines.append(f"    Job {j['job_id']:<10} {j['state']:<10} {j['elapsed']:<10} {j['partition']:<14} {j['name']}")
        elif p_jobs:
            lines.append(pal.dim("  Ledger Recorded Slurm Jobs:"))
            for jb in p_jobs[:6]:
                lines.append(
                    f"    {str(jb.get('slurm_job_id') or '-'):<10} {str(jb.get('state') or '-'):<14} {_clip(jb.get('job_key', ''), 48)}"
                )
        else:
            lines.append(pal.dim("  Zero active Slurm jobs queued right now."))
        lines.append("")
        lines.append("  SSH Browser Tip: run `arsenal serve` for a token-protected `127.0.0.1` web workbench (auto-forwarded in VS Code SSH).")

    lines.append(pal.oxblood(heavy_ch * w))
    lines.append(
        pal.dim(" Keys: [1-5] Switch Tab  [j/k] Select Project  [r] Refresh  [q] Quit  |  SSH Web: `arsenal serve`")
    )
    return "\n".join(lines)


def _poll_keypress_windows(timeout_sec: float) -> str:
    import msvcrt

    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        if msvcrt.kbhit():
            ch = msvcrt.getwch()
            if ch in ("\x00", "\xe0") and msvcrt.kbhit():
                code = msvcrt.getwch()
                if code == "H":
                    return "k"
                if code == "P":
                    return "j"
                return ""
            return ch
        time.sleep(0.05)
    return ""


def _poll_keypress_posix(fd: int, timeout_sec: float) -> str:
    import select

    rlist, _, _ = select.select([fd], [], [], timeout_sec)
    if not rlist:
        return ""
    try:
        raw = os.read(fd, 8).decode("utf-8", errors="ignore")
    except OSError:
        return ""
    if raw.startswith("\x1b[A"):
        return "k"
    if raw.startswith("\x1b[B"):
        return "j"
    return raw[:1]


def run_arsenal_top(
    ledger: FoundryLedger,
    home_dir: Path,
    scratch_dir: Path,
    once: bool = False,
    refresh_sec: float = 2.0,
    no_color: bool = False,
    ascii_only: bool = False,
    initial_tab: int = 1,
) -> int:
    """Launch the interactive 5-tab `arsenal top` terminal dashboard (or emit one snapshot when `--once` / non-TTY)."""
    enable_windows_ansi()
    utf8_ok = _supports_utf8_stdout()
    use_ascii = ascii_only or (not utf8_ok)
    term_env = os.environ.get("TERM", "")
    use_color = (not no_color) and (not os.environ.get("NO_COLOR")) and (term_env != "dumb")

    active_tab = max(1, min(5, initial_tab))
    selected_idx = 0

    is_tty = sys.stdin.isatty() and sys.stdout.isatty() and term_env != "dumb"
    if once or not is_tty:
        cols, rows = shutil.get_terminal_size((108, 32))
        snap = build_dashboard_snapshot(ledger, home_dir, scratch_dir)
        print(
            render_tui_frame(
                snap,
                selected_idx=selected_idx,
                active_tab=active_tab,
                width=cols,
                height=rows,
                color=use_color and sys.stdout.isatty(),
                ascii_only=use_ascii,
            )
        )
        return 0

    posix_old_attrs = None
    stdin_fd = -1
    if os.name != "nt":
        import termios
        import tty

        stdin_fd = sys.stdin.fileno()
        posix_old_attrs = termios.tcgetattr(stdin_fd)

    try:
        if os.name != "nt" and posix_old_attrs is not None:
            import tty

            tty.setcbreak(stdin_fd)
        sys.stdout.write("\x1b[?1049h\x1b[?25l")
        sys.stdout.flush()

        while True:
            cols, rows = shutil.get_terminal_size((108, 32))
            snap = build_dashboard_snapshot(ledger, home_dir, scratch_dir)
            projs = snap.get("projects") or []
            if projs:
                selected_idx = max(0, min(selected_idx, len(projs) - 1))
            frame = render_tui_frame(
                snap,
                selected_idx=selected_idx,
                active_tab=active_tab,
                width=cols,
                height=rows,
                color=use_color,
                ascii_only=use_ascii,
            )
            sys.stdout.write("\x1b[H\x1b[2J" + frame)
            sys.stdout.flush()

            key = (
                _poll_keypress_windows(max(0.25, refresh_sec))
                if os.name == "nt"
                else _poll_keypress_posix(stdin_fd, max(0.25, refresh_sec))
            )
            if key in {"q", "Q", "\x03"}:
                break
            if key in {"1", "2", "3", "4", "5"}:
                active_tab = int(key)
            elif key in {"j", "J"} and projs:
                selected_idx = (selected_idx + 1) % len(projs)
            elif key in {"k", "K"} and projs:
                selected_idx = (selected_idx - 1) % len(projs)
    except KeyboardInterrupt:
        pass
    finally:
        if os.name != "nt" and posix_old_attrs is not None and stdin_fd >= 0:
            import termios

            termios.tcsetattr(stdin_fd, termios.TCSADRAIN, posix_old_attrs)
        sys.stdout.write("\x1b[?25h\x1b[?1049l")
        sys.stdout.flush()
    return 0


def render_watch_line(snapshot: dict[str, Any], ascii_only: bool = False) -> str:
    """Format a scrollback/`tmux`-safe streaming status block for `arsenal watch`."""
    ts = snapshot.get("generated_at_utc", "")
    daemon = snapshot.get("daemon") or {}
    d_state = f"RUNNING(cycle={daemon.get('cycle')})" if daemon.get("daemon_running") else "STANDBY"
    projs = snapshot.get("projects") or []
    if not projs:
        return f"[{ts}] PaperArsenal {d_state} | 0 registered projects."
    chunks = [f"[{ts}] PaperArsenal {d_state} | {len(projs)} project(s):"]
    for p in projs:
        spark = render_sparkline(p.get("score_history") or [], ascii_only=ascii_only)
        chunks.append(
            f"  - {p['project_id']} ({p['target_venue']}): state={p['work_state']} "
            f"gates={p['passed_gates']}/{p['total_gates']} promo=+{p['promotions_count']} "
            f"curve={spark} open_backlog={p['open_backlog_count']}"
        )
    return "\n".join(chunks)


def run_arsenal_watch(
    ledger: FoundryLedger,
    home_dir: Path,
    scratch_dir: Path,
    once: bool = False,
    interval_sec: float = 5.0,
    ascii_only: bool = False,
) -> int:
    """Stream append-only progress updates (`tmux`/scrollback-friendly)."""
    utf8_ok = _supports_utf8_stdout()
    use_ascii = ascii_only or (not utf8_ok)
    if once or not sys.stdout.isatty():
        print(render_watch_line(build_dashboard_snapshot(ledger, home_dir, scratch_dir), ascii_only=use_ascii))
        return 0
    try:
        while True:
            print(render_watch_line(build_dashboard_snapshot(ledger, home_dir, scratch_dir), ascii_only=use_ascii), flush=True)
            time.sleep(max(0.5, interval_sec))
    except KeyboardInterrupt:
        return 0
