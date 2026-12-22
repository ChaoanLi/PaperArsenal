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
import re
import shutil
import subprocess
import sys
import time
from typing import Any

from paper_arsenal import __version__
from paper_arsenal.agents.runners import probe_agent_clis
from paper_arsenal.align import _infer_project_profile
from paper_arsenal.autopilot.engine import get_daemon_status
from paper_arsenal.briefing.dashboard import CHECKLIST_SPEC
from paper_arsenal.ledger.store import FoundryLedger
from paper_arsenal.progress import (
    compute_project_progress_and_history,
    format_steering,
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
        # New rows can follow a legacy seven-column header.
        if len(headers) == 7 and len(parts) >= 9:
            rec.update(draft_sha256=parts[7], score_source=parts[8])
        for idx, h in enumerate(headers):
            rec[h] = parts[idx] if idx < len(parts) else ""
        try:
            rec["review_score_num"] = float(rec.get("review_score") or "")
        except ValueError:
            rec["review_score_num"] = None
        try:
            rec["must_fix_num"] = int(rec.get("must_fix_count") or rec.get("must_fix") or 0)
        except ValueError:
            rec["must_fix_num"] = 0
        if "action_type" not in rec and "action" in rec:
            rec["action_type"] = rec["action"]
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
        raw_ws_str = str(p.get("workspace_dir") or "").strip()
        w_dir = Path(raw_ws_str) if raw_ws_str else Path("__missing_workspace__")
        meta = p.get("autopilot") or {}
        chk_raw = p.get("checklist") or []
        chk_map = {c["item_id"]: c for c in chk_raw}
        checklist_rows: list[dict[str, str]] = []
        passed_gates = 0
        applicable_gates = 0
        for item_id, en_lbl, zh_lbl in CHECKLIST_SPEC:
            c = chk_map.get(item_id, {"status": "PENDING", "summary": ""})
            st = str(c.get("status") or "PENDING")
            if st.upper() != "SKIPPED_BY_SCOPE":
                applicable_gates += 1
                if st.upper() in {"PASS", "EXECUTED"}:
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
        scores = [r["review_score_num"] for r in tsv_rows if r.get("score_source") == "measured"
                  and r.get("draft_sha256") and r["review_score_num"] is not None]
        rev_state = _read_review_state(w_dir / ".foundry" / "REVIEW_STATE.json")
        history = rev_state.get("score_history") or rev_state.get("scores")
        if isinstance(history, list) and history:
            scores = []
            for s_item in history:
                if isinstance(s_item, (int, float)):
                    scores.append(float(s_item))
                elif isinstance(s_item, dict) and s_item.get("score_source") not in {"inherited", "imputed"} and isinstance(s_item.get("score"), (int, float)):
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
        if (p.get("controls") or {}).get("paused"):
            work_st = "PAUSED"
        elif work_st == "PAUSED":
            work_st = "IDLE"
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
                "controls": p.get("controls", {}),
                "pending_directives": [d for d in p.get("directives", []) if d.get("kind", "task") == "task"
                                       and d["status"] in {"queued", "RECEIVED", "EFFECTIVE"}],
                "title": str(p.get("title") or p["project_id"]),
                "target_venue": ven_str,
                "workspace_dir": str(w_dir) if raw_ws_str else "",
                "work_state": work_st,
                "scope": str(meta.get("scope") or "full"),
                "promotions_count": int(meta.get("promotions_count") or 0),
                "agent_calls_used": int(meta.get("agent_calls_used") or 0),
                "gpu_hours_reserved": float(meta.get("gpu_hours_reserved") or 0.0),
                "latest_epoch_id": str(meta.get("incumbent_epoch_id") or meta.get("latest_epoch_id") or "-"),
                "last_summary": str(meta.get("last_summary") or ""),
                "original_sha256_full": str(meta.get("baseline_tree_sha256") or meta.get("original_tree_sha256") or "").strip(),
                "original_sha256": str(meta.get("baseline_tree_sha256") or meta.get("original_tree_sha256") or "")[:16],
                "passed_gates": prog_summary["passed_gates"],
                "total_gates": prog_summary["total_gates"],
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

    from paper_arsenal.autopilot.worktree import compute_original_tree_digest

    registered_dirs = {Path(p["workspace_dir"]).resolve() for p in projects_out if p.get("workspace_dir")}
    cwd_resolved = Path.cwd().resolve()
    cwd_profile = _infer_project_profile(cwd_resolved) if cwd_resolved not in registered_dirs else None
    if isinstance(cwd_profile, dict) and cwd_profile.get("main_tex"):
        cwd_dir = Path.cwd().resolve()
        inf_v = str(cwd_profile.get("inferred_venue") or "ICML")
        if inf_v.upper() == "UNDETERMINED":
            inf_v = "ICML"
        preview_chk: list[dict[str, str]] = []
        for idx_c, (item_id, en_lbl, zh_lbl) in enumerate(CHECKLIST_SPEC):
            preview_chk.append(
                {
                    "item_id": item_id,
                    "label_en": en_lbl,
                    "label_zh": zh_lbl,
                    "status": "PENDING",
                    "summary": "",
                }
            )
        prev_tsv = _parse_results_tsv(cwd_dir / ".foundry" / "results.tsv")
        prev_rev = _read_review_state(cwd_dir / ".foundry" / "REVIEW_STATE.json")
        prev_prog = compute_project_progress_and_history(
            venue=inf_v,
            workspace_dir=cwd_dir,
            checklist=preview_chk,
            tsv_rows=prev_tsv,
            review_state=prev_rev,
            open_backlog=[],
            work_state="IDLE",
            lang=ui_lang,
        )
        projects_out.append(
            {
                "project_id": cwd_dir.name or "current-draft",
                "title": f"{cwd_dir.name} ({cwd_profile['main_tex']})",
                "target_venue": inf_v,
                "workspace_dir": str(cwd_dir),
                "work_state": "IDLE",
                "unregistered_preview": True,
                "detected_main_tex": str(cwd_profile["main_tex"]),
                "scope": "full",
                "promotions_count": 0,
                "agent_calls_used": 0,
                "gpu_hours_reserved": 0.0,
                "latest_epoch_id": "v0-preview",
                "last_summary": "",
                "original_sha256": "read-only",
                "passed_gates": 0,
                "total_gates": len(CHECKLIST_SPEC),
                "checklist": preview_chk,
                "results_tsv": prev_tsv[-25:],
                "score_history": [],
                "keep_count": 0,
                "discard_count": 0,
                "review_state": prev_rev,
                "open_backlog": [],
                "open_backlog_count": 0,
                "resolved_backlog_count": 0,
                "live_diff": _read_project_diff(cwd_dir),
                "slurm_jobs": [],
                "autonomy_tier": "advise",
                "progress": prev_prog,
            }
        )
    verified_registered = 0
    has_tampered_registered = False
    has_unregistered_preview = any(bool(p.get("unregistered_preview")) for p in projects_out)
    for p in projects_out:
        if p.get("unregistered_preview"):
            continue
        raw_p_ws = str(p.get("workspace_dir") or "").strip()
        p_w = Path(raw_p_ws) if raw_p_ws else Path("__missing_workspace__")
        p_sha_full = str(p.get("original_sha256_full") or "").strip()
        if not raw_p_ws or not p_w.is_dir() or len(p_sha_full) != 64:
            has_tampered_registered = True
            break
        if compute_original_tree_digest(p_w) != p_sha_full:
            has_tampered_registered = True
            break
        verified_registered += 1
    registered_untouched = (verified_registered > 0) and (not has_tampered_registered)
    trees_untouched = registered_untouched and (not has_unregistered_preview)
    baseline_unregistered = (verified_registered == 0) and (not has_tampered_registered)

    return {
        "schema_version": "arsenal.dashboard/2.1",
        "lang": ui_lang,
        "version": __version__,
        "generated_at_utc": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
        "chain_integrity_ok": ledger.verify_chain_integrity() and (not has_tampered_registered),
        "original_files_untouched": trees_untouched,
        "registered_files_untouched": registered_untouched,
        "has_unregistered_preview": has_unregistered_preview,
        "baseline_unregistered": baseline_unregistered,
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


def _cell_width(text: str) -> int:
    import unicodedata

    total = 0
    for ch in text:
        total += 2 if unicodedata.east_asian_width(ch) in {"W", "F"} else 1
    return total


def _clip(text: str, max_cells: int) -> str:
    import unicodedata

    clean = " ".join(str(text).splitlines()).strip()
    if _cell_width(clean) <= max_cells:
        return clean
    if max_cells <= 3:
        return clean[:max_cells]
    budget = max_cells - 3
    out: list[str] = []
    used = 0
    for ch in clean:
        cw = 2 if unicodedata.east_asian_width(ch) in {"W", "F"} else 1
        if used + cw > budget:
            break
        out.append(ch)
        used += cw
    return "".join(out) + "..."


def _clip_ansi_cells(line: str, max_cells: int) -> str:
    """Clip an ANSI-styled line cleanly so its visible terminal cell width never exceeds `max_cells`."""
    import unicodedata

    plain = re.sub(r"\x1b\[[0-9;]*m", "", line)
    if _cell_width(plain) <= max_cells:
        return line
    tokens = re.split(r"(\x1b\[[0-9;]*m)", line)
    out: list[str] = []
    used = 0
    saw_ansi = False
    budget = max(1, max_cells - 1)
    for tok in tokens:
        if not tok:
            continue
        if tok.startswith("\x1b[") and tok.endswith("m"):
            out.append(tok)
            saw_ansi = True
            continue
        for ch in tok:
            cw = 2 if unicodedata.east_asian_width(ch) in {"W", "F"} else 1
            if used + cw > budget:
                if saw_ansi:
                    out.append("\x1b[0m")
                return "".join(out)
            out.append(ch)
            used += cw
    if saw_ansi:
        out.append("\x1b[0m")
    return "".join(out)


def _pad_cells(text: str, width_cells: int) -> str:
    clipped = _clip(text, width_cells)
    pad = max(0, width_cells - _cell_width(clipped))
    return clipped + (" " * pad)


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
    files_verified = snapshot.get("original_files_untouched", chain_ok)
    if chain_ok and files_verified:
        chain_badge = pal.green("零改动已校验" if is_zh else "UNTOUCHED")
    elif chain_ok and snapshot.get("registered_files_untouched") and snapshot.get("has_unregistered_preview"):
        chain_badge = pal.brass("已注册无改动 + 预览未锁" if is_zh else "REGISTERED OK + PREVIEW")
    elif chain_ok and snapshot.get("baseline_unregistered"):
        chain_badge = pal.brass("预览未锁定基线" if is_zh else "UNREGISTERED (preview)")
    else:
        chain_badge = pal.red("异常" if is_zh else "ALERT")

    lines: list[str] = []
    title_str = (
        f" PAPERARSENAL v{snapshot.get('version', __version__)} · 论文完成度、修订评分与大版本追踪 "
        if is_zh
        else f" PAPERARSENAL v{snapshot.get('version', __version__)} · Progress, Revision score & Version History "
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
            lines.append("   2. `arsenal register`            （锁定 v0 原稿哈希并开启完成度与修订评分追踪）")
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
            lines.append("   2. `arsenal register`     (lock v0 SHA-256 baseline & track readiness / Revision score)")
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

    # First-Principles Multi-Project Roster Strip: Version, Readiness %, Revision score & Gain, ETA, Curve, Human Status!
    compact_mode = w < 102
    if compact_mode:
        hdr_cols = (
            f"  {_pad_cells('课题项目' if is_zh else 'PROJECT', 16)}  "
            f"{_pad_cells('刊会' if is_zh else 'VENUE', 10)}  "
            f"{_pad_cells('版本' if is_zh else 'VER', 4)}  "
            f"{_pad_cells('完成度' if is_zh else 'READY', 8)}  "
            f"{_pad_cells('Revision score', 15)}  "
            f"{_pad_cells('剩余' if is_zh else 'ETA', 7)}  "
            f"{_pad_cells('状态' if is_zh else 'STATUS', max(8, w - 74))}"
        )
        lines.append(pal.bold(_clip(hdr_cols, w)))
    elif is_zh:
        lines.append(
            pal.bold("  课题项目            目标期刊/会议   版本  完成度            修订评分       预计剩余  趋势    当前进展")
        )
    else:
        lines.append(
            pal.bold("  PROJECT             VENUE           VER   READINESS         REVISION SCORE       ETA       TREND   STATUS")
        )
    for idx, p in enumerate(projs[:8]):
        ptr = ">" if idx == sel_i else " "
        pg = p.get("progress") or sel_prog
        p_series = pg.get("p_accept_series") or p.get("score_history") or []
        spark = render_sparkline([float(x) for x in p_series], ascii_only=ascii_only)
        mini_bar = render_progress_bar(int(pg.get("readiness_pct", 0)), width=9, ascii_only=ascii_only)
        cur_p = float(pg.get("current_p_accept_pct", 0.0))
        d_p = float(pg.get("delta_p_accept_pct", 0.0))
        sign = "+" if d_p >= 0 else ""
        p_txt = f"{cur_p:>4.1f}% ({sign}{d_p:.1f}%)"
        eta_s = str(pg.get("eta_short") or "~15m")
        st_human = str(pg.get("work_state_human") or p["work_state"])
        if compact_mode:
            row_raw = (
                f"{ptr} {_pad_cells(p['project_id'], 16)}  {_pad_cells(p['target_venue'], 10)}  "
                f"{_pad_cells(str(pg.get('current_version', 'v0')), 4)}  "
                f"{_pad_cells(str(pg.get('readiness_pct', 0)) + '%', 8)}  "
                f"{_pad_cells(p_txt, 15)}  {_pad_cells(eta_s, 7)}  "
                f"{_clip(st_human, max(8, w - 74))}"
            )
        else:
            row_raw = (
                f"{ptr} {_pad_cells(p['project_id'], 18)}  {_pad_cells(p['target_venue'], 14)}  "
                f"{_pad_cells(str(pg.get('current_version', 'v0')), 4)}  {_pad_cells(mini_bar, 16)}  "
                f"{_pad_cells(p_txt, 19)}  {_pad_cells(eta_s, 8)}  {_pad_cells(spark, 6)}  "
                f"{_clip(st_human, max(10, w - 99))}"
            )
        lines.append(pal.cyan(row_raw) if idx == sel_i else row_raw)
    lines.append(pal.dim(rule_ch * w))

    if sel.get("unregistered_preview"):
        det_tex = sel.get("detected_main_tex", "main.tex")
        if is_zh:
            lines.append(pal.cyan(f" 零配置实时预览: `{det_tex}` （运行 `arsenal register` 可持久化锁定 v0 并追踪多轮版本）"))
        else:
            lines.append(pal.cyan(f" Live zero-setup preview of `{det_tex}` (run `arsenal register` to persist v0 & track versions)"))

    # Selected project headline
    full_bar = render_progress_bar(int(sel_prog["readiness_pct"]), width=14, ascii_only=ascii_only)
    p_chain = f" {arrow_ch} ".join(f"{v:.1f}%" for v in (sel_prog.get("p_accept_series") or [])[-4:])
    d_tot = float(sel_prog.get("delta_p_accept_pct", 0.0))
    d_sign = "+" if d_tot >= 0 else ""
    eta_disp = str(sel_prog.get("eta_short") or "-")
    if is_zh:
        hdr_detail = (
            f" 当前聚焦: `{sel['project_id']}` ({sel['target_venue']} · {sel_prog['current_version']})  "
            f"|  完成度: {full_bar}  |  Revision score: {p_chain} ({d_sign}{d_tot:.1f}%)  |  预计剩余: {eta_disp}"
        )
    else:
        hdr_detail = (
            f" Focused: `{sel['project_id']}` ({sel['target_venue']} · {sel_prog['current_version']})  "
            f"|  Readiness: {full_bar}  |  Revision score: {p_chain} ({d_sign}{d_tot:.1f}%)  |  ETA: {eta_disp}"
        )
    lines.append(pal.bold(_clip(hdr_detail, w)))
    for line in format_steering(sel, ui_lang)[:3]:
        lines.append(_clip(line, w))

    remaining_rows = max(8, height - len(lines) - 3)

    if active_tab == 1:
        # First show: "How close are we to done, and what exact steps remain?"
        rem_steps = sel_prog.get("remaining_steps") or []
        if is_zh:
            lines.append(pal.brass(f"  距可投稿还需完成 ({len(rem_steps)} 项重点) · 评分依据: {sel_prog.get('p_accept_basis', '')}:"))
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
    return "\n".join(_clip_ansi_cells(ln, w) for ln in lines)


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


def build_demo_dashboard_snapshot(lang: str = "en") -> dict[str, Any]:
    """Construct a deterministic multi-project demonstration snapshot exercising the exact `progress.py` + `tui.py` pipeline."""
    ui_lang = "zh" if lang == "zh" else "en"
    specs = [
        (
            "conformal-band-jasa",
            "JASA",
            "PROMOTED",
            8,
            [
                {"commit": "a104f9c", "epoch_id": "ep-001", "action_type": "seed_v0_baseline", "must_fix_num": 4, "review_score_num": 6.1, "status": "seed", "description": "Locked v0 SHA-256 baseline"},
                {"commit": "b72d18e", "epoch_id": "ep-002", "action_type": "consolidate_sections", "must_fix_num": 2, "review_score_num": 7.0, "status": "keep", "description": "Merged 9 sections into 6 & added 5-entry Proof Navigator"},
                {"commit": "c94e02a", "epoch_id": "ep-003", "action_type": "rewrite_abstract_hook", "must_fix_num": 2, "review_score_num": 6.6, "status": "discard", "description": "Reverted: 6.34% rounded to 6.4%"},
                {"commit": "d38a77b", "epoch_id": "ep-004", "action_type": "fix_rounding_and_hook", "must_fix_num": 0, "review_score_num": 7.8, "status": "keep", "description": "Decimal parity verified & 4-beat abstract"},
                {"commit": "f89b11d", "epoch_id": "ep-005", "action_type": "prereg_tail_sim_grid", "must_fix_num": 0, "review_score_num": 8.4, "status": "keep", "description": "Order-shuffled heavy-tail simulation & vector Figure 2"},
            ],
        ),
        (
            "stochastic-opt-ms",
            "Management Sci",
            "CANDIDATE_READY",
            7,
            [
                {"commit": "110ab2c", "epoch_id": "ep-001", "action_type": "seed_v0_baseline", "must_fix_num": 3, "review_score_num": 6.2, "status": "seed", "description": "Initial baseline"},
                {"commit": "349df10", "epoch_id": "ep-002", "action_type": "REVISE_PROSE_CLAIM", "must_fix_num": 1, "review_score_num": 7.2, "status": "keep", "description": "Aligned empirical sample window"},
                {"commit": "778ca91", "epoch_id": "ep-003", "action_type": "REDRAW_FIGURE_TABLE", "must_fix_num": 0, "review_score_num": 7.9, "status": "keep", "description": "Compiled Kaiming booktabs Table 1"},
            ],
        ),
        (
            "multimodal-calib",
            "ICML",
            "IN_REVIEW_DUEL",
            9,
            [
                {"commit": "220ef01", "epoch_id": "ep-001", "action_type": "seed_v0_baseline", "must_fix_num": 3, "review_score_num": 6.0, "status": "seed", "description": "Initial baseline"},
                {"commit": "551bc22", "epoch_id": "ep-002", "action_type": "fix_intro", "must_fix_num": 1, "review_score_num": 7.1, "status": "keep", "description": "Removed Why... subheading fragmentation"},
                {"commit": "889ad44", "epoch_id": "ep-003", "action_type": "SIMPLIFY_MATH_DIET", "must_fix_num": 0, "review_score_num": 8.0, "status": "keep", "description": "Lean 4 #print axioms verified"},
            ],
        ),
        (
            "inverse-pde-juq",
            "SIAM/ASA JUQ",
            "WAITING_SLURM",
            6,
            [
                {"commit": "331aa09", "epoch_id": "ep-001", "action_type": "seed_v0_baseline", "must_fix_num": 2, "review_score_num": 6.3, "status": "seed", "description": "Initial baseline"},
                {"commit": "612cd88", "epoch_id": "ep-002", "action_type": "DESIGN_RUN_EXPERIMENT", "must_fix_num": 1, "review_score_num": 7.1, "status": "keep", "description": "Paired continuous-vs-discrete boundary grid"},
            ],
        ),
    ]

    projects_out: list[dict[str, Any]] = []
    fake_dir = Path("__nonexistent_demo_workspace__")
    for pid, ven, wst, pass_n, tsv in specs:
        for row in tsv:
            row.update(draft_sha256=row["commit"], score_source="measured")
        chk = [
            {
                "item_id": cid,
                "label_en": en_l,
                "label_zh": zh_l,
                "status": "PASS" if idx < pass_n else "PENDING",
                "summary": "",
            }
            for idx, (cid, en_l, zh_l) in enumerate(CHECKLIST_SPEC)
        ]
        prog = compute_project_progress_and_history(
            venue=ven,
            workspace_dir=fake_dir,
            checklist=chk,
            tsv_rows=tsv,
            review_state={"round": 2, "scores": [r["review_score_num"] for r in tsv if r["status"] != "discard"], "weaknesses": []},
            open_backlog=[],
            work_state=wst,
            lang=ui_lang,
        )
        projects_out.append(
            {
                "project_id": pid,
                "title": pid,
                "target_venue": ven,
                "workspace_dir": str(fake_dir),
                "work_state": wst,
                "scope": "full",
                "promotions_count": max(0, len([r for r in tsv if r["status"] == "keep"])),
                "agent_calls_used": 24,
                "gpu_hours_reserved": 2.5,
                "latest_epoch_id": tsv[-1]["epoch_id"],
                "last_summary": tsv[-1]["description"],
                "original_sha256": "9f41c820e7b14d02",
                "passed_gates": pass_n,
                "total_gates": len(CHECKLIST_SPEC),
                "checklist": chk,
                "results_tsv": tsv,
                "score_history": [r["review_score_num"] for r in tsv if r["status"] != "discard"],
                "keep_count": len([r for r in tsv if r["status"] == "keep"]),
                "discard_count": len([r for r in tsv if r["status"] == "discard"]),
                "review_state": {"round": 2, "weaknesses": []},
                "open_backlog": [],
                "open_backlog_count": 0,
                "resolved_backlog_count": 3,
                "live_diff": "--- v0/paper/main.tex\n+++ incumbent/paper/main.tex\n@@ -12,2 +12,2 @@\n-94.8% (190 out of 200)\n+95.0% (190 out of 200)",
                "slurm_jobs": [],
                "autonomy_tier": "overnight",
                "progress": prog,
            }
        )

    return {
        "schema_version": "arsenal.dashboard/2.1",
        "lang": ui_lang,
        "version": __version__,
        "generated_at_utc": "2026-12-19 23:45:00 UTC",
        "chain_integrity_ok": True,
        "original_files_untouched": True,
        "daemon": {"daemon_running": True, "pid": 48210, "cycle": 6, "max_cycles": 25},
        "agents": {"probed": {}, "ready": ["opus", "astra", "carbon"], "cross_vendor_ready": True},
        "compute": {"slurm_available": True, "live_squeue": []},
        "cwd_unregistered_hint": None,
        "projects": projects_out,
    }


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
    demo: bool = False,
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
        snap = build_demo_dashboard_snapshot(lang=cur_lang) if demo else build_dashboard_snapshot(ledger, home_dir, scratch_dir, lang=cur_lang)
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
            snap = build_demo_dashboard_snapshot(lang=cur_lang) if demo else build_dashboard_snapshot(ledger, home_dir, scratch_dir, lang=cur_lang)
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
                f"完成度={pg.get('readiness_pct', 0)}%  Revision score={pg.get('current_p_accept_pct', 0.0):.1f}%({sign}{pg.get('delta_p_accept_pct', 0.0):.1f}%)  "
                f"ETA={pg.get('eta_short', '-')}  曲线={spark}  状态={pg.get('work_state_human', p['work_state'])}"
            )
        else:
            chunks.append(
                f"  - {p['project_id']} ({p['target_venue']} · {pg.get('current_version', 'v0')}): "
                f"readiness={pg.get('readiness_pct', 0)}%  Revision score={pg.get('current_p_accept_pct', 0.0):.1f}%({sign}{pg.get('delta_p_accept_pct', 0.0):.1f}%)  "
                f"ETA={pg.get('eta_short', '-')}  curve={spark}  state={pg.get('work_state_human', p['work_state'])}"
            )
    return "\n".join(chunks)


_ANSI_ESCAPE_SPLIT_RE = re.compile(r"(\x1b\[[0-9;]*m)")


def render_tui_frame_to_svg(
    frame_ansi: str,
    *,
    dark: bool = False,
    zh: bool = False,
    top_caption: str = "",
) -> str:
    """Convert an actual ANSI `render_tui_frame(...)` string verbatim into an SVG terminal preview.

    Guarantees 100% WYSIWYG parity between `README.md` / `docs/index.html` and the real `arsenal top` CLI.
    """
    import html as _html

    if dark:
        bg, bar_bg, border, rule = "#1C1F1B", "#252924", "#383E36", "#2F352E"
        ink, muted, green, red, brass, cyan = "#ECEAE2", "#9BA294", "#6BB384", "#E25345", "#D6C59A", "#8AC0B8"
    else:
        bg, bar_bg, border, rule = "#FAF9F5", "#F0EFE9", "#252820", "#DCDDD3"
        ink, muted, green, red, brass, cyan = "#252820", "#636A5C", "#2F5E41", "#D63629", "#7A5413", "#1F4E5B"

    font_stack = (
        "'JetBrains Mono', ui-monospace, 'SFMono-Regular', Consolas, 'Microsoft YaHei', 'PingFang SC', monospace"
        if zh
        else "'JetBrains Mono', ui-monospace, 'SFMono-Regular', Consolas, monospace"
    )
    cap = top_caption or ("$ ssh cluster-login -t 'arsenal top --lang zh'" if zh else "$ ssh cluster-login -t 'arsenal top'")
    aria = (
        "arsenal top 真实终端输出（完成度、Revision score 曲线、ETA 与 v0->vk 大版本记录）"
        if zh
        else "Exact arsenal top terminal output showing readiness, Revision score, ETA, and v0->vk major versions"
    )

    raw_lines = frame_ansi.splitlines()
    line_h = 18
    pad_top = 52
    total_h = pad_top + len(raw_lines) * line_h + 18

    svg_rows: list[str] = []
    bg_rects: list[str] = []

    for row_idx, raw_ln in enumerate(raw_lines):
        y = pad_top + row_idx * line_h
        tokens = _ANSI_ESCAPE_SPLIT_RE.split(raw_ln)
        cur_color = ink
        cur_bold = False
        cur_active_tab = False
        tspans: list[str] = []
        col_chars = 0

        for tok in tokens:
            if not tok:
                continue
            if tok.startswith("\x1b[") and tok.endswith("m"):
                code = tok[2:-1]
                if code == "0":
                    cur_color, cur_bold, cur_active_tab = ink, False, False
                elif code == "1":
                    cur_bold = True
                elif code == "2":
                    cur_color = muted
                elif code in {"1;31", "31"}:
                    cur_color, cur_bold = red, ("1;" in code)
                elif code == "1;33":
                    cur_color, cur_bold = brass, True
                elif code == "1;32":
                    cur_color, cur_bold = green, True
                elif code == "1;36":
                    cur_color, cur_bold = cyan, True
                elif code == "1;37;41":
                    cur_color, cur_bold, cur_active_tab = "#FAF9F5", True, True
                continue

            esc = _html.escape(tok)
            deco_attr = ' text-decoration="underline"' if cur_active_tab else ""
            col_fill = red if cur_active_tab else cur_color
            fw_attr = ' font-weight="700"' if (cur_bold or cur_active_tab) else ""
            tspans.append(f'<tspan fill="{col_fill}"{fw_attr}{deco_attr}>{esc}</tspan>')
            col_chars += sum(2 if ord(ch) > 0x2E80 else 1 for ch in tok)

        svg_rows.append(f'  <text x="18" y="{y}" font-family="{font_stack}" font-size="11.6">{"".join(tspans)}</text>')

    return "\n".join(
        [
            f'<svg xmlns="http://www.w3.org/2000/svg" xml:space="preserve" viewBox="0 0 1060 {total_h}" width="100%" role="img" aria-label="{_html.escape(aria)}">',
            "  <style>text { white-space: pre; }</style>",
            f'  <rect x="1.5" y="1.5" width="1057" height="{total_h - 3}" fill="{bg}" stroke="{border}" stroke-width="1.5"/>',
            f'  <rect x="2.25" y="2.25" width="1055.5" height="29" fill="{bar_bg}"/>',
            f'  <line x1="1.5" y1="31.5" x2="1058.5" y2="31.5" stroke="{rule}" stroke-width="1"/>',
            f'  <text x="18" y="20.5" font-family="{font_stack}" font-size="11.5" fill="{muted}">{_html.escape(cap)}</text>',
            *bg_rects,
            *svg_rows,
            "</svg>",
            "",
        ]
    )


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
