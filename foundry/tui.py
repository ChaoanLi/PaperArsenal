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
from foundry.progress import (
    compute_project_progress_and_history,
    format_gate_label,
    render_progress_bar,
    resolve_ui_lang,
    save_ui_lang_preference,
)


_SPARK_UNICODE = "▁▂▃▄▅▆▇█"
_SPARK_ASCII = "._-~=+#@"

_TAB_TITLES_EN: tuple[tuple[int, str], ...] = (
    (1, "Progress & Next"),
    (2, "Versions (v0->vk)"),
    (3, "Review Critique"),
    (4, "Manuscript Diff"),
    (5, "Compute & Slurm"),
)

_TAB_TITLES_ZH: tuple[tuple[int, str], ...] = (
    (1, "进度与待办"),
    (2, "大版本记录 (v0->vk)"),
    (3, "审稿意见"),
    (4, "改稿前后对照"),
    (5, "算力与队列"),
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


def build_dashboard_snapshot(
    ledger: FoundryLedger,
    home_dir: Path,
    scratch_dir: Path,
    lang: str = "",
) -> dict[str, Any]:
    """Assemble the unified live state snapshot shared by `arsenal top`, `arsenal watch`, and `arsenal serve`."""
    ui_lang = resolve_ui_lang(lang, home_dir=home_dir)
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

        work_st = str(meta.get("work_state") or "IDLE")
        ven_str = str(p.get("target_venue") or "ICML")
        prog_summary = compute_project_progress_and_history(
            venue=ven_str,
            workspace_dir=w_dir,
            checklist=checklist_rows,
            tsv_rows=tsv_rows,
            review_state=rev_state,
            open_backlog=open_backlog,
            work_state=work_st,
            lang=ui_lang,
        )

        projects_out.append(
            {
                "project_id": str(p["project_id"]),
                "title": str(p.get("title") or p["project_id"]),
                "target_venue": ven_str,
                "workspace_dir": str(w_dir),
                "work_state": work_st,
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
                "progress": prog_summary,
            }
        )

    cwd_profile = _infer_project_profile(Path.cwd()) if not projects_out else None
    return {
        "schema_version": "arsenal.dashboard/2.1",
        "lang": ui_lang,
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
    lang: str = "",
) -> str:
    """Render one crisp terminal frame for `arsenal top` with strict single-language (`en` or `zh`) UX."""
    ui_lang = "zh" if (lang or snapshot.get("lang")) == "zh" else "en"
    is_zh = ui_lang == "zh"
    w = max(76, min(width, 160))
    pal = _AnsiPalette(color)
    rule_ch = "-" if ascii_only else "─"
    heavy_ch = "=" if ascii_only else "━"
    arrow_ch = "->" if ascii_only else "→"

    daemon = snapshot.get("daemon") or {}
    d_running = bool(daemon.get("daemon_running"))
    if is_zh:
        d_badge = (
            pal.green(f"● 运行中 (pid={daemon.get('pid')}, 第 {daemon.get('cycle')}/{daemon.get('max_cycles')} 轮)")
            if d_running
            else pal.brass("○ 待命（无后台空转）")
        )
    else:
        d_badge = (
            pal.green(f"● RUNNING (pid={daemon.get('pid')}, cycle={daemon.get('cycle')}/{daemon.get('max_cycles')})")
            if d_running
            else pal.brass("○ STANDBY (zero idle burn)")
        )
    if ascii_only:
        d_badge = d_badge.replace("●", "*").replace("○", "o")

    ready_agents = (snapshot.get("agents") or {}).get("ready") or []
    agents_badge = ", ".join(ready_agents) if ready_agents else ("确定性门禁" if is_zh else "deterministic-gates")
    chain_ok = bool(snapshot.get("chain_integrity_ok"))
    chain_badge = pal.green("零改动已校验" if is_zh else "UNTOUCHED") if chain_ok else pal.red("异常" if is_zh else "ALERT")

    lines: list[str] = []
    title_str = (
        f" PAPERARSENAL v{snapshot.get('version', __version__)} · 论文完成度、接收率与大版本追踪 "
        if is_zh
        else f" PAPERARSENAL v{snapshot.get('version', __version__)} · Progress, P(Accept) & Version History "
    )
    lines.append(pal.oxblood(heavy_ch * w))
    lines.append(f"{pal.bold(title_str)}  {pal.dim(str(snapshot.get('generated_at_utc', '')))}")
    if is_zh:
        lines.append(f" 后台: {d_badge}  |  评审模型: {pal.cyan(agents_badge)}  |  原稿保护: {chain_badge}")
    else:
        lines.append(f" Background: {d_badge}  |  Models: {pal.cyan(agents_badge)}  |  Original Files: {chain_badge}")
    lines.append(pal.dim(rule_ch * w))

    # Tab bar
    tabs = _TAB_TITLES_ZH if is_zh else _TAB_TITLES_EN
    tab_chunks: list[str] = []
    for t_num, t_name in tabs:
        lbl = f" [{t_num}] {t_name} "
        tab_chunks.append(pal.active_tab(lbl) if t_num == active_tab else pal.dim(lbl))
    lines.append("".join(tab_chunks))
    lines.append(pal.dim(rule_ch * w))

    projs: list[dict[str, Any]] = snapshot.get("projects") or []
    if not projs:
        if is_zh:
            lines.append(pal.brass(" 当前尚无已登记论文项目。"))
            cwd_hint = snapshot.get("cwd_unregistered_hint")
            if isinstance(cwd_hint, dict) and cwd_hint.get("main_tex"):
                lines.append(
                    pal.cyan(
                        f" 已在当前目录检测到手稿: `{cwd_hint['main_tex']}` "
                        f"（推断目标刊会: {cwd_hint.get('inferred_venue', 'UNDETERMINED')}）"
                    )
                )
            lines.append(" 零参数快速开始:")
            lines.append("   1. `arsenal check --lang zh`     （即刻只读体检并生成离线双栏 HTML 对照台）")
            lines.append("   2. `arsenal register`            （锁定 v0 原稿哈希并开启完成度与接收率追踪）")
            lines.append("   3. `arsenal align`               （五问交互式对齐多课题工作流）")
            lines.append(pal.dim(rule_ch * w))
            lines.append(pal.dim(" 快捷键: [1-5] 切换标签  [l] 切换中/英  [r] 刷新  [q] 退出  |  网页版: `arsenal serve`"))
        else:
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
            lines.append("   1. `arsenal check`        (instant read-only audit + offline HTML diff workbench)")
            lines.append("   2. `arsenal register`     (lock v0 SHA-256 baseline & track readiness / P(Accept))")
            lines.append("   3. `arsenal align`        (5-question workspace alignment & auto-onboarding)")
            lines.append(pal.dim(rule_ch * w))
            lines.append(pal.dim(" Keys: [1-5] Tab  [l] Language (EN/ZH)  [r] Refresh  [q] Quit  |  Web: `arsenal serve`"))
        return "\n".join(lines)

    sel_i = max(0, min(selected_idx, len(projs) - 1))
    sel = projs[sel_i]
    sel_prog = sel.get("progress") or compute_project_progress_and_history(
        venue=sel["target_venue"],
        workspace_dir=Path(sel["workspace_dir"]),
        checklist=sel.get("checklist") or [],
        tsv_rows=sel.get("results_tsv") or [],
        review_state=sel.get("review_state") or {},
        open_backlog=sel.get("open_backlog") or [],
        work_state=sel.get("work_state", "IDLE"),
        lang=ui_lang,
    )

    # First-Principles Multi-Project Roster Strip: Version, Readiness %, P(Accept) & Gain, Curve, Human Status!
    if is_zh:
        lines.append(
            pal.bold("  课题项目              目标刊会          版本  完成度              预估接收率 P(Accept)   曲线      当前进展")
        )
    else:
        lines.append(
            pal.bold("  PROJECT               VENUE             VER   READINESS           EST. P(ACCEPT)         CURVE     STATUS")
        )
    for idx, p in enumerate(projs[:8]):
        ptr = ">" if idx == sel_i else " "
        pg = p.get("progress") or sel_prog
        p_series = pg.get("p_accept_series") or p.get("score_history") or []
        spark = render_sparkline([float(x) for x in p_series], ascii_only=ascii_only)
        mini_bar = render_progress_bar(int(pg.get("readiness_pct", 0)), width=10, ascii_only=ascii_only)
        cur_p = float(pg.get("current_p_accept_pct", 0.0))
        d_p = float(pg.get("delta_p_accept_pct", 0.0))
        sign = "+" if d_p >= 0 else ""
        p_txt = f"{cur_p:>4.1f}% ({sign}{d_p:.1f}%)"
        st_human = _clip(str(pg.get("work_state_human") or p["work_state"]), 24)
        row_raw = (
            f"{ptr} {_clip(p['project_id'], 20):<20}  {_clip(p['target_venue'], 16):<16}  "
            f"{str(pg.get('current_version', 'v0')):<4}  {mini_bar:<18}  {p_txt:<21}  {spark:<8}  {st_human}"
        )
        lines.append(pal.cyan(row_raw) if idx == sel_i else row_raw)
    lines.append(pal.dim(rule_ch * w))

    # Selected project headline
    full_bar = render_progress_bar(int(sel_prog["readiness_pct"]), width=16, ascii_only=ascii_only)
    p_chain = f" {arrow_ch} ".join(f"{v:.1f}%" for v in (sel_prog.get("p_accept_series") or [])[-5:])
    d_tot = float(sel_prog.get("delta_p_accept_pct", 0.0))
    d_sign = "+" if d_tot >= 0 else ""
    if is_zh:
        hdr_detail = (
            f" 当前聚焦: `{sel['project_id']}` ({sel['target_venue']} · {sel_prog['current_version']})  "
            f"|  完成度: {full_bar}  |  预估接收率: {p_chain} ({d_sign}{d_tot:.1f}%)"
        )
    else:
        hdr_detail = (
            f" Focused: `{sel['project_id']}` ({sel['target_venue']} · {sel_prog['current_version']})  "
            f"|  Readiness: {full_bar}  |  Est. P(Accept): {p_chain} ({d_sign}{d_tot:.1f}%)"
        )
    lines.append(pal.bold(_clip(hdr_detail, w)))

    remaining_rows = max(8, height - len(lines) - 3)

    if active_tab == 1:
        # First show: "How close are we to done, and what exact steps remain?"
        rem_steps = sel_prog.get("remaining_steps") or []
        if is_zh:
            lines.append(pal.brass(f"  距可投稿还需完成 ({len(rem_steps)} 项重点) · 校准依据: {sel_prog.get('p_accept_basis', '')}:"))
        else:
            lines.append(pal.brass(f"  Remaining Before Submission-Ready ({len(rem_steps)}) · Basis: {sel_prog.get('p_accept_basis', '')}:"))
        for s_idx, step_txt in enumerate(rem_steps[:4], start=1):
            lines.append(f"    {s_idx}. {_clip(step_txt, w - 8)}")
        lines.append(pal.dim("  " + (rule_ch * max(20, w - 4))))

        for c in (sel.get("checklist") or [])[: max(4, remaining_rows - 6)]:
            st = c["status"]
            if is_zh:
                st_disp = {"PASS": "已通过", "DRAFTED": "已起草", "SKIPPED_BY_SCOPE": "按范围跳过", "PENDING": "待核验", "HOLD": "待修复", "FAIL": "未通过", "BLOCKED": "受阻"}.get(st, st)
            else:
                st_disp = st
            st_fmt = (
                pal.green(f"{st_disp:<14}")
                if st in {"PASS", "DRAFTED", "SKIPPED_BY_SCOPE"}
                else (pal.red(f"{st_disp:<14}") if st in {"BLOCKED", "FAIL", "HOLD"} else pal.dim(f"{st_disp:<14}"))
            )
            g_lbl = format_gate_label(c["item_id"], c.get("label_en", ""), lang=ui_lang)
            lines.append(f"  [{c['item_id'][:2]}] {g_lbl:<38} {st_fmt}")

    elif active_tab == 2:
        # Clean Major Version History (`v0 -> v1 -> v2`): What changed & How verified (no raw log soup!)
        milestones = sel_prog.get("milestones") or []
        disc_tot = int(sel_prog.get("discarded_trials_total", 0))
        if is_zh:
            lines.append(
                f"  大版本里程碑（共晋升 {max(0, len(milestones) - 1)} 个正式版本；自动回滚 {disc_tot} 次未达标尝试）:"
            )
        else:
            lines.append(
                f"  Major Version Milestones ({max(0, len(milestones) - 1)} promoted upgrade(s); {disc_tot} regressive trial(s) auto-reverted):"
            )
        for ms in milestones[-max(3, (remaining_rows - 2) // 2):]:
            v_badge = pal.green(f"[{ms['version']}]") if ms["version"] != "v0" else pal.cyan("[v0]")
            c_ref = f"({ms['commit']})" if ms.get("commit") and ms["commit"] not in {"-", "baseline"} else ""
            lines.append(f"  {v_badge} {pal.bold(_clip(ms['what_changed'], w - 22))} {pal.dim(c_ref)}")
            lines.append(f"       {pal.dim(_clip(ms['how_verified'], w - 10))}")

    elif active_tab == 3:
        rev = sel.get("review_state") or {}
        weaknesses = rev.get("weaknesses") or []
        if is_zh:
            lines.append(f"  跨模型审稿意见追踪（第 {rev.get('round', 0)} 轮 · 共 {len(weaknesses)} 条审稿指出项）:")
        else:
            lines.append(f"  Cross-Model Referee Critique (Round {rev.get('round', 0)} · {len(weaknesses)} tracked point(s)):")
        if not weaknesses:
            lines.append(pal.dim("  暂无待处理的审稿弱点记录。" if is_zh else "  No active referee weaknesses logged yet."))
        else:
            for wk in weaknesses[: max(5, remaining_rows - 2)]:
                wid = str(wk.get("id") or "W?")
                wst = str(wk.get("status") or "OPEN").upper()
                wsev = str(wk.get("severity") or "major")
                done = wst in {"RESOLVED", "FIXED", "CLOSED"}
                if is_zh:
                    wst_disp = "已解决" if done else "待解决"
                else:
                    wst_disp = wst
                badge = pal.green(f"[{wst_disp}]") if done else pal.oxblood(f"[{wst_disp}]")
                wsum = _clip(str(wk.get("summary") or wk.get("description") or ""), max(24, w - 34))
                lines.append(f"  {wid:<4} {badge:<12} ({wsev:<8}) {wsum}")

    elif active_tab == 4:
        diff_txt = sel.get("live_diff") or ""
        if not diff_txt:
            lines.append(
                pal.dim(
                    "  当前尚无候选改稿差异（原始手稿文件保持 100% 零改动）。"
                    if is_zh
                    else "  No candidate diff vs. v0 baseline yet (original manuscript files remain 100% untouched)."
                )
            )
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
        if is_zh:
            lines.append(
                f"  Slurm 调度可用: {'是' if comp.get('slurm_available') else '否'} | 已用模型调用: {sel['agent_calls_used']} 次 | 预留 GPU 小时: {sel['gpu_hours_reserved']:.2f}h"
            )
        else:
            lines.append(
                f"  Slurm Available: {comp.get('slurm_available', False)} | Agent Calls Used: {sel['agent_calls_used']} | Reserved GPU-Hours: {sel['gpu_hours_reserved']:.2f}h"
            )
        if sq:
            lines.append(pal.dim("  实时 `squeue` 作业:" if is_zh else "  Live `squeue` Jobs:"))
            for j in sq[:6]:
                lines.append(f"    Job {j['job_id']:<10} {j['state']:<10} {j['elapsed']:<10} {j['partition']:<14} {j['name']}")
        elif p_jobs:
            lines.append(pal.dim("  账本记录的超算作业:" if is_zh else "  Recorded Slurm Jobs:"))
            for jb in p_jobs[:6]:
                lines.append(
                    f"    {str(jb.get('slurm_job_id') or '-'):<10} {str(jb.get('state') or '-'):<14} {_clip(jb.get('job_key', ''), 48)}"
                )
        else:
            lines.append(pal.dim("  当前无排队或运行中的超算作业。" if is_zh else "  Zero active Slurm jobs queued right now."))
        lines.append("")
        lines.append(
            "  提示: 运行 `arsenal serve` 可打开带 192 位 Token 保护的本地网页工作台（VS Code SSH 自动转发）。"
            if is_zh
            else "  Tip: run `arsenal serve` for a token-protected `127.0.0.1` web view (auto-forwarded in VS Code SSH)."
        )

    lines.append(pal.oxblood(heavy_ch * w))
    if is_zh:
        lines.append(
            pal.dim(" 快捷键: [1-5] 切换标签  [j/k] 选择课题  [l] 切换中英文  [r] 刷新  [q] 退出  |  网页端: `arsenal serve`")
        )
    else:
        lines.append(
            pal.dim(" Keys: [1-5] Switch Tab  [j/k] Select Project  [l] Language (EN/ZH)  [r] Refresh  [q] Quit  |  Web: `arsenal serve`")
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
    lang: str = "",
) -> int:
    """Launch the interactive 5-tab `arsenal top` terminal dashboard (or emit one snapshot when `--once` / non-TTY)."""
    enable_windows_ansi()
    utf8_ok = _supports_utf8_stdout()
    use_ascii = ascii_only or (not utf8_ok)
    term_env = os.environ.get("TERM", "")
    use_color = (not no_color) and (not os.environ.get("NO_COLOR")) and (term_env != "dumb")

    cur_lang = resolve_ui_lang(lang, home_dir=home_dir)
    active_tab = max(1, min(5, initial_tab))
    selected_idx = 0

    is_tty = sys.stdin.isatty() and sys.stdout.isatty() and term_env != "dumb"
    if once or not is_tty:
        cols, rows = shutil.get_terminal_size((108, 32))
        snap = build_dashboard_snapshot(ledger, home_dir, scratch_dir, lang=cur_lang)
        print(
            render_tui_frame(
                snap,
                selected_idx=selected_idx,
                active_tab=active_tab,
                width=cols,
                height=rows,
                color=use_color and sys.stdout.isatty(),
                ascii_only=use_ascii,
                lang=cur_lang,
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
            snap = build_dashboard_snapshot(ledger, home_dir, scratch_dir, lang=cur_lang)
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
                lang=cur_lang,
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
            elif key in {"l", "L"}:
                cur_lang = "zh" if cur_lang == "en" else "en"
                save_ui_lang_preference(cur_lang, home_dir=home_dir)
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
    is_zh = snapshot.get("lang") == "zh"
    ts = snapshot.get("generated_at_utc", "")
    daemon = snapshot.get("daemon") or {}
    if is_zh:
        d_state = f"运行中(第{daemon.get('cycle')}轮)" if daemon.get("daemon_running") else "待命"
    else:
        d_state = f"RUNNING(cycle={daemon.get('cycle')})" if daemon.get("daemon_running") else "STANDBY"
    projs = snapshot.get("projects") or []
    if not projs:
        return f"[{ts}] PaperArsenal {d_state} | " + ("尚无纳管项目。" if is_zh else "0 registered projects.")
    hdr = f"[{ts}] PaperArsenal {d_state} | " + (f"{len(projs)} 个课题:" if is_zh else f"{len(projs)} project(s):")
    chunks = [hdr]
    for p in projs:
        pg = p.get("progress") or {}
        p_series = pg.get("p_accept_series") or p.get("score_history") or []
        spark = render_sparkline([float(x) for x in p_series], ascii_only=ascii_only)
        sign = "+" if float(pg.get("delta_p_accept_pct", 0.0)) >= 0 else ""
        if is_zh:
            chunks.append(
                f"  - {p['project_id']} ({p['target_venue']} · {pg.get('current_version', 'v0')}): "
                f"完成度={pg.get('readiness_pct', 0)}%  接收率={pg.get('current_p_accept_pct', 0.0):.1f}%({sign}{pg.get('delta_p_accept_pct', 0.0):.1f}%)  "
                f"曲线={spark}  状态={pg.get('work_state_human', p['work_state'])}"
            )
        else:
            chunks.append(
                f"  - {p['project_id']} ({p['target_venue']} · {pg.get('current_version', 'v0')}): "
                f"readiness={pg.get('readiness_pct', 0)}%  P(Accept)={pg.get('current_p_accept_pct', 0.0):.1f}%({sign}{pg.get('delta_p_accept_pct', 0.0):.1f}%)  "
                f"curve={spark}  state={pg.get('work_state_human', p['work_state'])}"
            )
    return "\n".join(chunks)


def run_arsenal_watch(
    ledger: FoundryLedger,
    home_dir: Path,
    scratch_dir: Path,
    once: bool = False,
    interval_sec: float = 5.0,
    ascii_only: bool = False,
    lang: str = "",
) -> int:
    """Stream append-only progress updates (`tmux`/scrollback-friendly)."""
    utf8_ok = _supports_utf8_stdout()
    use_ascii = ascii_only or (not utf8_ok)
    cur_lang = resolve_ui_lang(lang, home_dir=home_dir)
    if once or not sys.stdout.isatty():
        print(render_watch_line(build_dashboard_snapshot(ledger, home_dir, scratch_dir, lang=cur_lang), ascii_only=use_ascii))
        return 0
    try:
        while True:
            print(render_watch_line(build_dashboard_snapshot(ledger, home_dir, scratch_dir, lang=cur_lang), ascii_only=use_ascii), flush=True)
            time.sleep(max(0.5, interval_sec))
    except KeyboardInterrupt:
        return 0
