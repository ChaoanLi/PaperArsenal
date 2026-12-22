"""Conversational PI Chief-of-Staff REPL backed by persistent SQLite 10-Point Checklists.

Allows the PI to run `foundry` (or `foundry chat`) directly in a terminal, converse in plain
Chinese or English without manually invoking external agent CLIs, and manage multi-project
autonomous research with zero context-compaction amnesia and 100% original-manuscript safety.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
from typing import Any, Callable

from paper_arsenal import __version__
from paper_arsenal.align import discover_environment_and_workspace, write_alignment_contract
from paper_arsenal.agents.runners import AgentRosterConfig, invoke_headless_vendor_agent, probe_agent_clis
from paper_arsenal.autopilot.engine import (
    ClosedLoopBudget,
    VendorHealthRegistry,
    discover_and_fetch_peer_tex_cohort,
    execute_project_active_cycle,
    get_daemon_status,
    onboard_project_to_foundry,
    run_continuous_autonomous_team,
    run_three_vendor_roundtable,
)
from paper_arsenal.briefing.dashboard import CHECKLIST_SPEC, render_multi_project_portal_html
from paper_arsenal.craft.structure_and_math import audit_macro_structure_and_supplement, audit_math_cognitive_load
from paper_arsenal.integrations import discover_sibling_scripts, locate_active_manuscript_tex
from paper_arsenal.ledger.store import FoundryLedger, ProjectPaused
from paper_arsenal.progress import format_progress_report, render_progress_bar, resolve_ui_lang, save_ui_lang_preference
from paper_arsenal.radar.synthesis import format_synthesis_report, run_multi_anchor_synthesis
from paper_arsenal.tui import build_dashboard_snapshot, render_tui_frame


HELP_TEXT_EN = """Commands (or ask directly in natural language):
  /progress [project_id]               Show completion %, Revision score curve, remaining steps & v0->vk version summary
  /synthesize <topic> [--venue auto]   Explore research intersections, capability/mastery fit & venue sweet spots
  /history [project_id]                Show clean major version changelog (what changed & how verified)
  /lang en|zh                          Switch console language cleanly between pure English and pure Chinese
  /align [dir]                         Auto-discover workspace & write alignment contract (ALIGNMENT.md)
  /top [1-5]                           Render 5-tab terminal dashboard snapshot inline
  /status [project_id]                 Show daemon liveness, readiness %, Revision score & 10-point gates
  /register [dir] --venue <venue>      Lock v0 SHA-256 baseline & onboard project
  /focus <project_id>                  Switch active focused project
  /loop [project_id|all] [--cycles 20] Run closed-loop revision & blind A/B promotion/rollback
  /diff [project_id]                   Inspect unified diff from v0 baseline to current version
  /step [project_id|all]               Run single audit & candidate generation pass
  /peers <project_id>                  Fetch matched target-venue arXiv .tex exemplars & calibrate
  /structure <project_id>              Check section flow, proof navigator & trailing orphan floats
  /math-diet <project_id>              Audit symbol density & verify theorem preservation
  /steer <project_id> <option>         Set --pause, --resume, --guidance, --executor or --effort
  /steer --reset-vendor <vendor>       Clear shared auth and configuration blocks
  /directive <project_id> <text>       Queue an author steering instruction
  /daemon start|stop|status            Manage background autonomous research daemon
  /portal                              Export single-file offline HTML reading portal
  /lead opus|astra|carbon              Switch lead conversational model
  /help                                Show this help
  /quit                                Exit console
"""

HELP_TEXT_ZH = """可用命令 (也可直接输入自然语言对话):
  /progress [项目ID]                   查看投稿完成度 %、修订评分 曲线、距完稿待办与大版本摘要
  /synthesize <方向> [--venue auto]    多锚点选题孵化、驾驭度评估（直接驾驭 vs 1-2周补学）与刊会甜点导航
  /history [项目ID]                    查看干净的 v0->v1->v2 大版本演进记录（改了什么、怎么验证的）
  /lang en|zh                          一键切换纯英文 / 纯中文界面
  /align [目录]                        零死板自动探测环境与课题并写入安全对齐契约 (ALIGNMENT.md)
  /top [1-5]                           在终端直接渲染 5 标签看板快照 (Progress / Versions / Reviews / Diff / Compute)
  /status [项目ID]                     查看后台进程存活状态 + 各项目主干晋升次数、预算消耗与 10 项门禁
  /backlog [项目ID]                    查看按研究价值(EV)排序的待办池 (含 HOLD 自愈重试与新实验任务)
  /loop [项目ID|all] [--cycles 20]     在前台运行全闭环自主迭代 (改稿/重画图/跑新实验 -> 换序盲审晋升或变差回退)
  /diff [项目ID]                       查看从初始原稿 v0 到当前最优候选主干 (incumbent) 的完整改动 Diff
  /register <目录> --venue <刊会>      纳管项目并自动锁定 v0 原稿快照 (--scope full|layout_only --design auto)
  /focus <项目ID>                      切换当前深度聚焦项目 (防止多项目上下文稀释)
  /step [项目ID|all] [--agents]        执行单轮静态体检与候选方案生成
  /peers <项目ID> [--arxiv ID...]      自动检索/下载同刊 arXiv TeX 范文并完成 23 维结构指纹校准
  /structure <项目ID>                  检查章节拆分、生成 <=5 入口的补充材料证明导航、排查孤立末页图表
  /math-diet <项目ID>                  执行数学认知负担体检 (符号爆发率/多层下标/无过渡公式链)
  /roundtable <项目ID> <问题>          并行召集 Carbon + Astra 6.3 + Opus 5.5 独立盲评并汇总共识与分歧
  /steer <项目ID> <选项>               设置 --pause、--resume、--guidance、--executor 或 --effort
  /directive <项目ID> <指令内容>       向指定项目写入持久化 PI 指导意见 (自动转入最高优 Tier-1 任务池)
  /daemon start|stop|status            启动断线常驻全闭环自主科研团队 (默认 100 轮 + 预算上限 + 自动自愈推进)
  /portal                              生成离线单文件《多项目总控与候选稿对照阅读门户》HTML
  /lead opus|astra|carbon              切换当前终端主对话模型
  /help                                显示本帮助
  /quit                                退出终端控制台 (后台常驻 daemon 不受影响)
"""


def add_steer_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("project_id", nargs="?")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--reset-vendor", choices=("astra", "opus", "carbon"),
                       help="Clear this vendor's auth/config blocks across projects, preserving quota cooldowns")
    for action in ("pause", "resume"):
        group.add_argument("--" + action, dest="control", action="store_const", const=action)
    group.add_argument("--guidance")
    group.add_argument("--executor", choices=("astra", "opus", "carbon"))
    group.add_argument("--effort", choices=("low", "medium", "high"))


def apply_steer(ledger: FoundryLedger, args: argparse.Namespace) -> dict[str, Any]:
    if args.reset_vendor:
        if args.project_id:
            raise ValueError("--reset-vendor applies across projects and takes no project ID")
        return {"vendor": args.reset_vendor, "blocks_cleared": ledger.reset_vendor_config(args.reset_vendor)}
    if not args.project_id:
        raise ValueError("A project ID is required for project controls")
    kind = args.control or next(k for k in ("guidance", "executor", "effort") if getattr(args, k) is not None)
    receipt = ledger.steer_with_receipt(args.project_id, kind, getattr(args, kind, ""))
    return {"project_id": args.project_id, **receipt, "controls": ledger.effective_controls(args.project_id)}


def _pick_default_lead(probed: dict[str, dict[str, Any]], requested: str = "") -> str:
    if requested in {"opus", "astra", "carbon"}:
        return requested
    for role in ("opus", "astra", "carbon"):
        if probed.get(role, {}).get("installed"):
            return role
    return "opus"


class FoundryConsoleSession:
    """Stateful anti-amnesia terminal session reading/writing SQLite ground truth on every turn."""

    def __init__(
        self,
        ledger: FoundryLedger,
        home_dir: Path,
        scratch_dir: Path,
        lead_agent: str = "",
        agent_cfg: AgentRosterConfig | None = None,
        lang: str = "",
    ) -> None:
        self.ledger = ledger
        self.home_dir = home_dir
        self.scratch_dir = scratch_dir
        self.lang = resolve_ui_lang(lang, home_dir=home_dir)
        self.agent_cfg = agent_cfg or AgentRosterConfig()
        self.probed_agents = probe_agent_clis(self.agent_cfg)
        self.lead_agent = _pick_default_lead(self.probed_agents, lead_agent)
        self.focused_project_id = ""
        self.recent_turns: list[tuple[str, str]] = []
        projs = self.ledger.list_projects()
        if projs:
            self.focused_project_id = str(projs[0]["project_id"])

    def render_banner(self) -> str:
        skills = discover_sibling_scripts()
        daemon = get_daemon_status(self.home_dir)
        agents_str = ", ".join(
            f"{r}:{'READY' if info.get('installed') else 'OFFLINE'}"
            for r, info in self.probed_agents.items()
        )
        if self.lang == "zh":
            d_str = f"运行中 (pid={daemon.get('pid')})" if daemon.get("daemon_running") else "STANDBY (待命无空转)"
            lines = [
                f"=== PaperArsenal v{__version__} (`arsenal`) · 论文进度、版本演进与修订评分终端 ===",
                f"内嵌技能: {len(skills)}/7 校验器就绪 (6 项技能内置) | 模型: {agents_str}",
                f"后台状态: {d_str} | 主对话模型: {self.lead_agent} | 输入 /help 查看命令，/lang en 切换英文",
                "",
                self.render_status_table(self.focused_project_id if len(self.ledger.list_projects()) == 1 else ""),
            ]
            return "\n".join(lines)
        d_str = f"RUNNING (pid={daemon.get('pid')})" if daemon.get("daemon_running") else "STANDBY (zero idle burn)"
        lines = [
            f"=== PaperArsenal v{__version__} (`arsenal`) · Manuscript Progress & Verification Console ===",
            f"Bundled verifiers: {len(skills)}/7 ready (6 skills built-in) | Models: {agents_str}",
            f"Daemon: {d_str} | Lead model: {self.lead_agent} | Type /help for commands or /lang zh for Chinese",
            "",
            self.render_status_table(self.focused_project_id if len(self.ledger.list_projects()) == 1 else ""),
        ]
        return "\n".join(lines)

    def render_status_table(self, project_id: str = "") -> str:
        self.ledger.ingest_spool_events()
        snap = build_dashboard_snapshot(self.ledger, self.home_dir, self.scratch_dir, lang=self.lang)
        projs = snap.get("projects") or []
        daemon = snap.get("daemon") or {}
        is_zh = self.lang == "zh"
        if is_zh:
            d_line = (
                f"[后台进程] RUNNING (pid={daemon.get('pid')}, 第 {daemon.get('cycle')}/{daemon.get('max_cycles')} 轮)"
                if daemon.get("daemon_running")
                else "[后台进程] STANDBY (待命，未开启后台循环)"
            )
            if not projs:
                return f"{d_line}\n暂无已纳管项目。使用 `/register <项目目录>` 一键锁定原稿快照并开启进度追踪。"
        else:
            d_line = (
                f"[Daemon] RUNNING (pid={daemon.get('pid')}, cycle={daemon.get('cycle')}/{daemon.get('max_cycles')})"
                if daemon.get("daemon_running")
                else "[Daemon] STANDBY (no background loop active)"
            )
            if not projs:
                return f"{d_line}\nNo registered projects yet. Run `/register <dir>` to lock v0 baseline and track progress."

        if project_id:
            return d_line + "\n\n" + format_progress_report(snap, project_filter=project_id, lang=self.lang)

        lines = [d_line, ""]
        if is_zh:
            lines.append("项目ID                | 目标刊会          | 版本 | 投稿完成度           | 修订评分  | 当前状态")
        else:
            lines.append("PROJECT ID            | VENUE             | VER  | READINESS            | REVISION SCORE        | WORK STATE")
        lines.append("-" * 108)
        for p in projs:
            pg = p.get("progress") or {}
            bar = render_progress_bar(int(pg.get("readiness_pct", 0)), width=10)
            cur_p = float(pg.get("current_p_accept_pct", 0.0))
            d_p = float(pg.get("delta_p_accept_pct", 0.0))
            sign = "+" if d_p >= 0 else ""
            p_str = f"{cur_p:>4.1f}% ({sign}{d_p:.1f}%)"
            mark = "*" if p["project_id"] == self.focused_project_id else " "
            st_disp = f"{p['work_state']} ({pg.get('work_state_human', '')})" if not is_zh else f"{pg.get('work_state_human', '')} [{p['work_state']}]"
            lines.append(
                f"{mark}{str(p['project_id']):<20} | {str(p['target_venue']):<17} | {str(pg.get('current_version', 'v0')):<4} | "
                f"{bar:<20} | {p_str:<21} | {st_disp}"
            )
        return "\n".join(lines)

    def build_anti_amnesia_context(self) -> str:
        """Build token-disciplined persistent SQLite context: full checklist for focused project, 1-line for others."""
        projs = self.ledger.list_projects()
        daemon = get_daemon_status(self.home_dir)
        out = [
            f"FOUNDRY_PERSISTENT_STATE (v{__version__}):",
            f"- Background daemon running: {bool(daemon.get('daemon_running'))}",
            f"- Focused project: {self.focused_project_id or '(none)'}",
            f"- Total registered projects: {len(projs)}",
        ]
        for p in projs:
            pid = str(p["project_id"])
            meta = p.get("autopilot") or {}
            chks = {c["item_id"]: c for c in (p.get("checklist") or [])}
            passed_cnt = sum(1 for c in chks.values() if c.get("status") in {"PASS", "DRAFTED", "SKIPPED_BY_SCOPE"})
            if pid == self.focused_project_id or len(projs) <= 2:
                out.append(
                    f"\n[ACTIVE PROJECT `{pid}`] venue={p['target_venue']} scope={meta.get('scope', 'full')} "
                    f"work_state={meta.get('work_state', 'IDLE')} workspace={p['workspace_dir']}"
                )
                for item_id, en_lbl, _zh in CHECKLIST_SPEC:
                    c = chks.get(item_id, {"status": "PENDING", "summary": ""})
                    out.append(f"  - {item_id} ({en_lbl}): {c['status']} — {c.get('summary', '')}")
            else:
                out.append(
                    f"- [OTHER PROJECT `{pid}`] venue={p['target_venue']} state={meta.get('work_state', 'IDLE')} "
                    f"gates={passed_cnt}/10 summary={meta.get('last_summary', '')[:90]}"
                )
        return "\n".join(out)

    def handle_line(self, raw_line: str) -> tuple[bool, str]:
        """Process one REPL input line; returns `(should_continue, output_text)`."""
        line = raw_line.strip()
        if not line:
            return True, ""
        if line in {"/quit", "/exit", "exit", "quit"}:
            msg = "已退出 PaperArsenal 终端控制台（已保存进度）。" if self.lang == "zh" else "Exited PaperArsenal console (all SQLite progress saved)."
            return False, msg
        if line == "/help":
            return True, (HELP_TEXT_ZH if self.lang == "zh" else HELP_TEXT_EN)
        if line.startswith("/lang"):
            parts = shlex.split(line)
            if len(parts) < 2 or parts[1].lower() not in {"en", "zh"}:
                return True, (f"当前语言: `{self.lang}`。用法: `/lang en|zh`" if self.lang == "zh" else f"Current language: `{self.lang}`. Usage: `/lang en|zh`")
            self.lang = save_ui_lang_preference(parts[1].lower(), home_dir=self.home_dir)
            return True, ("界面已切换为纯中文。" if self.lang == "zh" else "Switched console UI to pure English.")
        if line.startswith(("/progress", "/history")):
            parts = shlex.split(line)
            target = parts[1] if len(parts) > 1 else ""
            snap = build_dashboard_snapshot(self.ledger, self.home_dir, self.scratch_dir, lang=self.lang)
            return True, format_progress_report(snap, project_filter=target, lang=self.lang)
        if line.startswith("/synthesize"):
            parts = shlex.split(line)[1:]
            p_s = argparse.ArgumentParser(prog="/synthesize", add_help=False)
            p_s.add_argument("topic_words", nargs="*")
            p_s.add_argument("--topic", default="")
            p_s.add_argument("--venue", default="auto")
            p_s.add_argument("--me", default="")
            p_s.add_argument("--me-bib", default="")
            p_s.add_argument("--me-dir", default="")
            p_s.add_argument("--my-skills", default="")
            p_s.add_argument("--scholar", action="append", default=[])
            p_s.add_argument("--paper", action="append", default=[])
            p_s.add_argument("--has-real-dataset", action="store_true")
            p_s.add_argument("--no-gpu", action="store_true")
            p_s.add_argument("--online", action="store_true")
            p_s.add_argument("--scaffold", type=int, default=0, choices=[0, 1, 2, 3])
            p_s.add_argument("--out-dir", default="")
            try:
                ns_s = p_s.parse_args(parts)
                topic_q = ns_s.topic or " ".join(ns_s.topic_words)
                rep_s = run_multi_anchor_synthesis(
                    topic=topic_q,
                    venue=ns_s.venue,
                    me=ns_s.me,
                    me_bib=Path(ns_s.me_bib).expanduser().resolve() if ns_s.me_bib else None,
                    me_dir=Path(ns_s.me_dir).expanduser().resolve() if ns_s.me_dir else None,
                    my_skills=ns_s.my_skills,
                    scholars=list(ns_s.scholar or []),
                    liked_papers=list(ns_s.paper or []),
                    has_real_dataset=bool(ns_s.has_real_dataset),
                    has_hpc_gpu=not bool(ns_s.no_gpu),
                    online=bool(ns_s.online),
                )
                txt_out = format_synthesis_report(rep_s, lang=self.lang)
                if ns_s.scaffold > 0 and rep_s.get("status") != "ABSTAIN_UNRECOGNIZED_TOPIC":
                    from paper_arsenal.radar.synthesis import scaffold_seed_working_paper
                    import hashlib as _hl
                    import time as _tm

                    slug = "".join(ch if ch.isalnum() else "-" for ch in rep_s["topic_resolved"]).strip("-").lower()[:28] or "seed"
                    d8 = _hl.sha256(f"{slug}:{ns_s.scaffold}:{int(_tm.time()*1000)}".encode("utf-8")).hexdigest()[:8]
                    out_d = Path(ns_s.out_dir).expanduser() if ns_s.out_dir else (self.home_dir / ".arsenal" / "private" / "synthesis" / f"{slug}-opt{ns_s.scaffold}-{d8}")
                    sc = scaffold_seed_working_paper(rep_s, option_id=ns_s.scaffold, out_dir=out_d, run_pilot_now=True, lang=self.lang)
                    txt_out += f"\n\n[Scaffold]: {sc['scaffold_dir']}"
                return True, txt_out
            except (ValueError, FileNotFoundError, SystemExit) as exc:
                return True, f"Usage: `/synthesize <topic> [--venue auto|JASA|ICML] [--me-bib file.bib] [--my-skills \"...\"] [--scholar \"Name\"]` ({exc})"
        if line.startswith("/align"):
            parts = shlex.split(line)
            t_dir = Path(parts[1]).resolve() if len(parts) > 1 else Path.cwd().resolve()
            disc = discover_environment_and_workspace(t_dir)
            res = write_alignment_contract(t_dir, disc, ledger=self.ledger, register_in_ledger=True)
            if self.lang == "zh":
                return True, f"已完成环境探测与课题对齐 ({res['aligned_projects_count']} 个课题，档位={res['autonomy_tier']}): {res['alignment_md']}"
            return True, f"Aligned {res['aligned_projects_count']} project(s) (tier={res['autonomy_tier']}): {res['alignment_md']}"
        if line.startswith("/top"):
            parts = shlex.split(line)
            tab_n = int(parts[1]) if (len(parts) > 1 and parts[1].isdigit()) else 1
            snap = build_dashboard_snapshot(self.ledger, self.home_dir, self.scratch_dir, lang=self.lang)
            return True, render_tui_frame(snap, active_tab=max(1, min(5, tab_n)), color=False, ascii_only=False, lang=self.lang)
        if line.startswith("/serve"):
            if self.lang == "zh":
                return True, "请在另一终端或 tmux 窗格运行 `arsenal serve --lang zh` 启动带 192-bit Token 保护的本地网页总控台。"
            return True, "Run `arsenal serve` in another terminal/tmux pane to start the 192-bit token-protected 127.0.0.1 web view."
        if line.startswith("/status"):
            parts = shlex.split(line)
            target = parts[1] if len(parts) > 1 else ""
            return True, self.render_status_table(target)
        if line.startswith("/lead"):
            parts = shlex.split(line)
            if len(parts) < 2 or parts[1] not in {"opus", "astra", "carbon"}:
                return True, f"当前主对话模型: `{self.lead_agent}`。用法: `/lead opus|astra|carbon`"
            self.lead_agent = parts[1]
            return True, f"已将主对话模型切换为 `{self.lead_agent}`。"
        if line.startswith("/focus"):
            parts = shlex.split(line)
            if len(parts) < 2:
                return True, f"当前聚焦项目: `{self.focused_project_id or '(未设置)'}`。用法: `/focus <项目ID>`"
            known = {p["project_id"] for p in self.ledger.list_projects()}
            if parts[1] not in known:
                return True, f"未知项目 `{parts[1]}`。已注册项目: {sorted(known)}"
            self.focused_project_id = parts[1]
            return True, self.render_status_table(self.focused_project_id)
        if line.startswith("/register"):
            return True, self._cmd_register(line)
        if line.startswith("/backlog"):
            return True, self._cmd_backlog(line)
        if line.startswith("/loop"):
            return True, self._cmd_loop(line)
        if line.startswith("/diff"):
            return True, self._cmd_diff(line)
        if line.startswith("/step"):
            return True, self._cmd_step(line)
        if line.startswith("/peers"):
            return True, self._cmd_peers(line)
        if line.startswith("/structure"):
            return True, self._cmd_structure(line)
        if line.startswith("/math-diet"):
            return True, self._cmd_math_diet(line)
        if line.startswith("/roundtable"):
            return True, self._cmd_roundtable(line)
        if line.split()[0] == "/steer":
            parser = argparse.ArgumentParser(prog="/steer", add_help=False)
            add_steer_arguments(parser)
            try:
                args = parser.parse_args(shlex.split(line)[1:])
                return True, json.dumps(apply_steer(self.ledger, args), ensure_ascii=False)
            except (ValueError, SystemExit):
                return True, parser.format_usage()
        if line.startswith("/directive"):
            return True, self._cmd_directive(line)
        if line.startswith("/daemon"):
            return True, self._cmd_daemon(line)
        if line.startswith("/portal"):
            portal_p = self.scratch_dir / "foundry" / "portal" / "index.html"
            written = render_multi_project_portal_html(self.ledger, portal_p, get_daemon_status(self.home_dir))
            return True, f"已生成离线《多项目总控与候选稿阅读门户》: {written}"
        if line.startswith("/"):
            return True, f"未知命令 `{line.split()[0]}`。输入 `/help` 查看全部可用指令。"
        return True, self._chat_with_lead_agent(line)

    def _cmd_register(self, line: str) -> str:
        p = argparse.ArgumentParser(prog="/register", add_help=False)
        p.add_argument("dir")
        p.add_argument("--venue", default="ICML")
        p.add_argument("--id", default="")
        p.add_argument("--title", default="")
        p.add_argument("--scope", default="full", choices=["full", "layout_only"])
        p.add_argument("--design", default="auto")
        try:
            ns = p.parse_args(shlex.split(line)[1:])
            res = onboard_project_to_foundry(
                self.ledger,
                Path(ns.dir).expanduser(),
                venue=ns.venue,
                project_id=ns.id,
                title=ns.title,
                scope=ns.scope,
                design=ns.design,
            )
            self.focused_project_id = res["project_id"]
            return (
                f"已纳管项目 `{res['project_id']}` ({res['venue']}, scope={res['scope']})\n"
                f"  - 原稿保护快照: `{res['snapshot_id']}` (SHA-256: `{res['baseline_tree_sha256'][:12]}`)\n"
                f"  - 下一步可运行 `/step {res['project_id']}` 或 `/peers {res['project_id']}`。"
            )
        except ( Exception, SystemExit ) as exc:
            return f"注册失败: {exc}。用法: `/register <目录> --venue JASA [--id my-project] [--scope full|layout_only] [--design auto]`"

    def _cmd_step(self, line: str) -> str:
        tokens = shlex.split(line)[1:]
        invoke_agents = "--agents" in tokens
        online_peers = "--online-peers" in tokens
        pos = [t for t in tokens if not t.startswith("--")]
        target = pos[0] if pos else (self.focused_project_id or "all")

        projs = self.ledger.list_projects()
        if not projs:
            return "暂无已注册项目，请先 `/register <目录> --venue <刊会>`。"
        targets = [p["project_id"] for p in projs] if target == "all" else [target]
        summaries: list[str] = []
        for pid in targets:
            try:
                res = execute_project_active_cycle(
                    self.ledger,
                    pid,
                    allow_online_peers=online_peers,
                    invoke_agents=invoke_agents,
                    agent_cfg=self.agent_cfg,
                )
                summaries.append(f"- `{pid}` [{res['work_state']}]: {res['summary']}")
            except Exception as exc:
                summaries.append(f"- `{pid}` [ERROR]: {exc}")
        portal_p = self.scratch_dir / "foundry" / "portal" / "index.html"
        render_multi_project_portal_html(self.ledger, portal_p, get_daemon_status(self.home_dir))
        summaries.append(f"离线总控阅读门户已同步更新: {portal_p}")
        return "\n".join(summaries)

    def _cmd_peers(self, line: str) -> str:
        tokens = shlex.split(line)[1:]
        if not tokens and not self.focused_project_id:
            return "用法: `/peers <项目ID> [--arxiv 2401.00001 ...]`"
        pid = tokens[0] if (tokens and not tokens[0].startswith("--")) else self.focused_project_id
        arxiv_ids: list[str] = []
        if "--arxiv" in tokens:
            idx = tokens.index("--arxiv")
            arxiv_ids = [t for t in tokens[idx + 1 :] if not t.startswith("--")]
        projs = {p["project_id"]: p for p in self.ledger.list_projects()}
        if pid not in projs:
            return f"未知项目 `{pid}`。"
        p = projs[pid]
        res = discover_and_fetch_peer_tex_cohort(
            Path(p["workspace_dir"]),
            venue=str(p["target_venue"]),
            topic_hint=str(p["title"]),
            arxiv_ids=arxiv_ids or None,
            online=True,
        )
        self.ledger.upsert_checklist_item(
            pid,
            "C1_peer_tex_cohort",
            "PASS" if res["status"] == "EXECUTED" else res["status"],
            f"Peer `.tex` cohort {res['status']} (K={res['k_effective']}).",
            artifact_path=res.get("fingerprint_json", ""),
        )
        return json.dumps(res, indent=2, ensure_ascii=False)

    def _resolve_project_tex(self, pid: str) -> tuple[dict[str, Any] | None, str, str, Path | None]:
        projs = {p["project_id"]: p for p in self.ledger.list_projects()}
        proj = projs.get(pid)
        if not proj:
            return None, "", "", None
        p_dir = Path(proj["workspace_dir"]).resolve()
        _root_d, paper_dir, m_tex = locate_active_manuscript_tex(p_dir)
        cands = sorted(paper_dir.glob("*.tex")) if paper_dir.is_dir() else []
        tex_s = m_tex.read_text(encoding="utf-8", errors="ignore") if m_tex else ""
        s_tex_fp = next((f for f in cands if m_tex and f != m_tex and any(k in f.stem.lower() for k in ("supp", "appendix"))), None)
        supp_s = s_tex_fp.read_text(encoding="utf-8", errors="ignore") if s_tex_fp else ""
        pdf_fp = m_tex.with_suffix(".pdf") if (m_tex and m_tex.with_suffix(".pdf").is_file()) else None
        return proj, tex_s, supp_s, pdf_fp

    def _cmd_structure(self, line: str) -> str:
        tokens = shlex.split(line)[1:]
        pid = tokens[0] if tokens else self.focused_project_id
        proj, tex_s, supp_s, pdf_fp = self._resolve_project_tex(pid)
        if not proj:
            return f"未找到项目 `{pid}`。"
        if not tex_s:
            return f"项目 `{pid}` 尚无主稿 `.tex` 文件。"
        p_dir = Path(proj["workspace_dir"]).resolve()
        p_peers = p_dir / ".foundry" / "peers" / "tex_src"
        rep = audit_macro_structure_and_supplement(
            tex_s,
            supplement_tex=supp_s,
            venue=str(proj["target_venue"]),
            peer_tex_dir=p_peers if p_peers.is_dir() else None,
            compiled_pdf=pdf_fp,
        )
        nav_out = p_dir / ".foundry" / "reports" / "candidate_supplement_navigator.tex"
        nav_out.parent.mkdir(parents=True, exist_ok=True)
        nav_out.write_text(rep["supplement_navigator"]["navigator_latex"], encoding="utf-8")
        rep_short = {k: v for k, v in rep.items() if k != "supplement_navigator"}
        rep_short["candidate_navigator_saved_to"] = str(nav_out)
        return json.dumps(rep_short, indent=2, ensure_ascii=False)

    def _cmd_math_diet(self, line: str) -> str:
        tokens = shlex.split(line)[1:]
        pid = tokens[0] if tokens else self.focused_project_id
        proj, tex_s, _supp, _pdf = self._resolve_project_tex(pid)
        if not proj:
            return f"未找到项目 `{pid}`。"
        if not tex_s:
            return f"项目 `{pid}` 尚无主稿 `.tex` 文件。"
        p_dir = Path(proj["workspace_dir"]).resolve()
        p_peers = p_dir / ".foundry" / "peers" / "tex_src"
        rep = audit_math_cognitive_load(tex_s, peer_tex_dir=p_peers if p_peers.is_dir() else None)
        return json.dumps(rep, indent=2, ensure_ascii=False)

    def _cmd_roundtable(self, line: str) -> str:
        parts = line.split(maxsplit=2)
        if len(parts) < 3:
            return "用法: `/roundtable <项目ID> <需要三模型独立评议的问题>`"
        pid, question = parts[1].strip(), parts[2].strip()
        proj, tex_s, _supp, _pdf = self._resolve_project_tex(pid)
        if not proj:
            return f"未找到项目 `{pid}`。"
        p_dir = Path(proj["workspace_dir"]).resolve()
        sb_dir = p_dir / ".foundry" / "reports" / "roundtable_console"
        rt = run_three_vendor_roundtable(
            f"Project `{pid}` (venue={proj['target_venue']}). PI Question: {question}",
            sandbox_dir=sb_dir,
            untrusted_manuscript_excerpt=tex_s[:10000],
            cfg=self.agent_cfg, ledger=self.ledger, project_id=pid, project_dir=p_dir,
        )
        lines = [f"=== 三模型独立圆桌评议 (`{pid}`, quorum={rt['quorum_reached']}) ==="]
        for role, r_obj in rt["responses"].items():
            st = r_obj.get("status")
            txt = (r_obj.get("evidence") or {}).get("output", r_obj.get("summary", ""))
            lines.append(f"\n--- [{role.upper()} · {st}] ---\n{str(txt).strip()[:1600]}")
        return "\n".join(lines)

    def _cmd_directive(self, line: str) -> str:
        parts = line.split(maxsplit=2)
        if len(parts) < 3:
            return "用法: `/directive <项目ID> <持久化指导意见>`"
        pid, msg = parts[1].strip(), parts[2].strip()
        did = self.ledger.queue_directive(pid, msg)
        return f"已写入持久化 PI 指令 #{did} -> 项目 `{pid}`（下一轮 `/step` 或后台巡航检查点自动消费并留存回执）。"

    def _cmd_backlog(self, line: str) -> str:
        tokens = shlex.split(line)[1:]
        pid = tokens[0] if tokens else self.focused_project_id
        projs = {p["project_id"]: p for p in self.ledger.list_projects()}
        if not pid or pid not in projs:
            return f"请指定有效项目ID。已注册项目: {sorted(projs)}"
        p = projs[pid]
        meta = p.get("autopilot") or {}
        bls = p.get("backlog") or []
        lines = [
            f"=== 项目 `{pid}` 自主研究价值排序任务池 (当前主干: `{meta.get('incumbent_epoch_id') or '未初始化'}`, 已晋升 +{meta.get('promotions_count', 0)}) ==="
        ]
        if not bls:
            lines.append("当前任务池为空（运行 `/loop` 或 `/daemon start` 自动扫描或触发三模型缺口发现）。")
            return "\n".join(lines)
        for b in bls:
            holds = json.loads(b.get("hold_history_json") or "[]")
            hold_tail = f" | 最近 HOLD: {holds[-1][:90]}" if holds else ""
            lines.append(
                f"- [{b['item_id']}] T{b['tier']} (EV={b['ev_score']:.0f}) {b['status']} "
                f"({b['attempt_count']}/{b['max_attempts']}) `{b['action_type']}`: {b['problem_statement'][:110]}{hold_tail}"
            )
        return "\n".join(lines)

    def _cmd_loop(self, line: str) -> str:
        p = argparse.ArgumentParser(prog="/loop", add_help=False)
        p.add_argument("project", nargs="?", default="")
        p.add_argument("--cycles", type=int, default=15)
        p.add_argument("--max-calls", type=int, default=200)
        p.add_argument("--max-gpu-hours", type=float, default=48.0)
        try:
            ns = p.parse_args(shlex.split(line)[1:])
        except (Exception, SystemExit) as exc:
            return f"参数错误: {exc}。用法: `/loop [项目ID|all] [--cycles 15] [--max-calls 200]`"
        target = "" if ns.project in {"", "all"} else ns.project
        b_cfg = ClosedLoopBudget(
            max_cycles=ns.cycles,
            max_agent_calls_per_project=ns.max_calls,
            max_gpu_hours_per_project=ns.max_gpu_hours,
        )
        res = run_continuous_autonomous_team(
            self.ledger,
            home_dir=self.home_dir,
            scratch_dir=self.scratch_dir,
            project_filter=target,
            budget=b_cfg,
            agent_cfg=self.agent_cfg,
        )
        return json.dumps(res, indent=2, ensure_ascii=False)

    def _cmd_diff(self, line: str) -> str:
        tokens = shlex.split(line)[1:]
        pid = tokens[0] if tokens else self.focused_project_id
        projs = {p["project_id"]: p for p in self.ledger.list_projects()}
        if not pid or pid not in projs:
            return f"请指定有效项目ID。已注册项目: {sorted(projs)}"
        p_dir = Path(projs[pid]["workspace_dir"]).resolve()
        diff_fp = p_dir / ".foundry" / "reports" / "v0_to_incumbent.diff"
        if not diff_fp.is_file():
            return f"项目 `{pid}` 尚无已晋升的候选主干改动 Diff（原稿与当前主干一致）。"
        txt = diff_fp.read_text(encoding="utf-8", errors="replace")
        return f"=== `{pid}`: v0 -> 当前最优候选主干 Diff ({diff_fp}) ===\n" + (txt[:5000] or "(无文本差异)")

    def _cmd_daemon(self, line: str) -> str:
        tokens = shlex.split(line)[1:]
        sub_action = tokens[0] if tokens else "status"
        if sub_action == "status":
            return json.dumps(get_daemon_status(self.home_dir), indent=2, ensure_ascii=False)
        if sub_action == "stop":
            stop_fp = self.home_dir / ".foundry" / "state" / "autopilot.stop"
            stop_fp.parent.mkdir(parents=True, exist_ok=True)
            stop_fp.write_text("stop\n", encoding="utf-8")
            return f"已发送安全停止信号 (`{stop_fp}`)；常驻巡航进程将在当前秒级检查点安全退出。"
        if sub_action == "start":
            p = argparse.ArgumentParser(prog="/daemon start", add_help=False)
            p.add_argument("--cycles", type=int, default=100)
            p.add_argument("--interval", type=float, default=45.0)
            p.add_argument("--max-calls", type=int, default=300)
            p.add_argument("--max-gpu-hours", type=float, default=48.0)
            p.add_argument("--online-peers", action="store_true")
            ns = p.parse_args(tokens[1:])
            cmd = [
                sys.executable,
                "-m",
                "paper_arsenal.cli",
                "--home",
                str(self.home_dir),
                "--scratch",
                str(self.scratch_dir),
                "autopilot",
                "--continuous",
                "--max-cycles",
                str(ns.cycles),
                "--interval-sec",
                str(ns.interval),
                "--max-agent-calls",
                str(ns.max_calls),
                "--max-gpu-hours",
                str(ns.max_gpu_hours),
            ]
            if ns.online_peers:
                cmd.append("--online-peers")
            log_fp = self.home_dir / ".foundry" / "traces" / "autopilot_daemon.log"
            log_fp.parent.mkdir(parents=True, exist_ok=True)
            log_fh = log_fp.open("a", encoding="utf-8")
            popen_kw: dict[str, Any] = {
                "stdout": log_fh,
                "stderr": subprocess.STDOUT,
                "stdin": subprocess.DEVNULL,
                "cwd": str(self.home_dir),
            }
            if os.name == "nt":
                popen_kw["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            else:
                popen_kw["start_new_session"] = True
            proc = subprocess.Popen(cmd, **popen_kw)
            return (
                f"已启动全闭环断线常驻自主科研团队 (PID={proc.pid}, max_cycles={ns.cycles}, "
                f"max_calls/proj={ns.max_calls}, max_gpu_hours/proj={ns.max_gpu_hours}, 日志={log_fp})。"
            )
        return "用法: `/daemon start [--cycles 100] [--max-calls 300] [--max-gpu-hours 48]` | `/daemon stop` | `/daemon status`"

    def _chat_with_lead_agent(self, user_message: str) -> str:
        ctx_block = self.build_anti_amnesia_context()
        history_block = "\n".join(
            f"PI: {u}\nAssistant: {a[:500]}" for u, a in self.recent_turns[-4:]
        )
        prompt = (
            f"You are the built-in Chief-of-Staff inside `PaperArsenal` v{__version__} terminal console.\n"
            "Respond concisely in the user's language (plain, direct Chinese when asked in Chinese).\n"
            "Ground every answer strictly in FOUNDRY_PERSISTENT_STATE below so zero checklist items are ever forgotten.\n"
            "Never claim background research is running unless `Background daemon running: True` or a project is `ACTIVE_WORK`.\n"
            "When recommending concrete Foundry actions, mention exact console slash commands (`/step`, `/peers`, `/structure`, `/math-diet`, `/roundtable`, `/daemon start`, `/portal`).\n\n"
            f"{ctx_block}\n\n"
            f"RECENT_CONVERSATION:\n{history_block}\n\n"
            f"PI_MESSAGE:\n{user_message}\n"
        )
        chat_sb = self.home_dir / ".foundry" / "traces" / "console_chat_sandbox"
        chat_sb.mkdir(parents=True, exist_ok=True)
        if self.probed_agents.get(self.lead_agent, {}).get("installed"):
            registry = VendorHealthRegistry(self.home_dir / ".foundry" / "vendor_health.json",
                                            ledger=self.ledger, cfg=self.agent_cfg)
            try:
                res = registry.invoke(self.focused_project_id, self.lead_agent, "console", prompt, chat_sb,
                                      lambda v, q, d: invoke_headless_vendor_agent(v, q, d, cfg=self.agent_cfg))
            except ProjectPaused:
                return f"Project {self.focused_project_id} is paused."
            if res.status == "PASS":
                reply = str((res.evidence or {}).get("output", "")).strip()
                self.recent_turns.append((user_message, reply))
                return reply
            return (
                f"[{self.lead_agent} 调用暂不可用: {res.summary}]\n"
                "以下为基于本地 SQLite 账本的实时状态（可直接用 `/lead` 切换模型或使用 `/step`、`/structure`、`/math-diet` 确定性推进）：\n"
                + self.render_status_table(self.focused_project_id)
            )
        fallback = (
            f"[当前环境未检测到 `{self.lead_agent}` CLI，已切换为本地确定性总控面板输出]\n"
            + self.render_status_table(self.focused_project_id)
            + "\n提示: 可直接输入 `/step all`、`/structure <项目>`、`/math-diet <项目>` 或 `/portal` 执行全套内嵌引擎。"
        )
        self.recent_turns.append((user_message, fallback))
        return fallback


def run_interactive_console(
    ledger: FoundryLedger,
    home_dir: Path,
    scratch_dir: Path,
    lead_agent: str = "",
    input_fn: Callable[[str], str] | None = None,
    output_fn: Callable[[str], None] | None = None,
    lang: str = "",
) -> int:
    """Launch the interactive UTF-8 safe `arsenal` terminal console."""
    if input_fn is None and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if input_fn is None and hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")

    try:
        import readline  # noqa: F401
    except ImportError:
        pass

    out = output_fn or print
    inp = input_fn or input
    session = FoundryConsoleSession(ledger, home_dir=home_dir, scratch_dir=scratch_dir, lead_agent=lead_agent, lang=lang)
    out(session.render_banner())

    while True:
        focus_tag = f":{session.focused_project_id}" if session.focused_project_id else ""
        try:
            raw = inp(f"\narsenal [{session.lead_agent}{focus_tag}] > ")
        except (EOFError, KeyboardInterrupt):
            out("\n已退出 PaperArsenal 终端。" if session.lang == "zh" else "\nExited PaperArsenal console.")
            return 0
        keep_going, response = session.handle_line(raw)
        if response:
            out(response)
        if not keep_going:
            return 0
