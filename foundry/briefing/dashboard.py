"""Consolidated multi-project Mission Control HTML, Reading Portal, and reactive `marimo` app builders."""

from __future__ import annotations

import html as html_mod
from pathlib import Path
from typing import Any

from foundry.hpc.deploy import DoctorReport
from foundry.ledger.store import FoundryLedger


CHECKLIST_SPEC: tuple[tuple[str, str, str], ...] = (
    ("C0_archive_lock", "v0 Snapshot & Immutability Lock", "原稿快照与零破坏哈希锁"),
    ("C1_peer_tex_cohort", "Matched Target-Venue Peer .tex Cohort", "同刊真论文 TeX 范文校准"),
    ("C2_macro_structure_navigator", "Macro-Structure & Supplement Proof Navigator", "章节架构与补充材料证明导航"),
    ("C3_math_cognitive_load", "Mathematical Cognitive-Load (Math Diet)", "数学符号减负与定理保真锁"),
    ("C4_experiments_and_recompute", "Empirical Design, Experiments & Recompute", "研究设计、实验推进与独立复算"),
    ("C5_narrative_and_opening", "Candidate Opening & Section Narrative", "标题摘要开篇与正文候选改写"),
    ("C6_figures_tables_and_layout", "Figures, Tables & PDF Collision Coverage", "图表规范与 PDF 版面碰撞全覆盖"),
    ("C7_fulltext_citations_and_bib", "Full-Text Grounded Citations & .bib Hygiene", "全文核验引文与期刊 Bib 规范"),
    ("C8_three_vendor_duel_and_ratchet", "3-Vendor Blind Critique & L0-L5 Ratchet", "三模型交叉盲审与防退化棘轮"),
    ("C9_workbench_and_reading_portal", "Interactive Workbench & Multi-Project Portal", "离线对照看板与多项目阅读门户"),
)


def render_mission_control_html(
    ledger: FoundryLedger,
    output_path: Path,
    doctor: DoctorReport | None = None,
) -> str:
    """Compile a zero-daemon, refreshable single-file HTML Mission Control dashboard."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    projects = ledger.list_projects()

    quota_badge = "未采集配额"
    if doctor is not None:
        quota_badge = (
            f"集群状态: {html_mod.escape(doctor.quota_status.upper())} · "
            f"$HOME: {doctor.home_used_gb:.2f} GB / {doctor.home_inodes:,} 文件"
        )

    cards_html: list[str] = []
    if not projects:
        cards_html.append("<div class='card'><p>当前暂无在跑项目。使用 <code>foundry pitch</code> 或 <code>foundry new</code> 开启第一个课题。</p></div>")
    for p in projects:
        hyps_parts: list[str] = []
        for h in p.get("hypotheses", []):
            h_id = html_mod.escape(str(h["hypothesis_id"]))
            h_pb = html_mod.escape(str(h["playbook"]))
            h_st = html_mod.escape(str(h["status"]))
            h_sm = html_mod.escape(str(h["summary"]))
            f_rsn = str(h.get("failure_reason") or "")
            f_tag = f" <em>(淘汰原因: {html_mod.escape(f_rsn)})</em>" if f_rsn else ""
            hyps_parts.append(f"<li><code>{h_id}</code> [{h_pb}] — <strong>{h_st}</strong>: {h_sm}{f_tag}</li>")
        hyps_li = "".join(hyps_parts) or "<li>尚无赛马分支记录</li>"

        dirs_parts: list[str] = []
        for d in p.get("directives", []):
            d_id = d["directive_id"]
            d_st = html_mod.escape(str(d["status"]))
            d_ms = html_mod.escape(str(d["message"]))
            dirs_parts.append(f"<li>[#{d_id} · {d_st}] {d_ms}</li>")
        dirs_li = "".join(dirs_parts) or "<li>暂无待执行老板灵感指令</li>"

        p_title = html_mod.escape(str(p["title"]))
        p_id = html_mod.escape(str(p["project_id"]))
        p_ven = html_mod.escape(str(p["target_venue"]))
        p_mode = html_mod.escape(str(p["entry_mode"]))
        p_stg = html_mod.escape(str(p["stage"]))
        p_wdir = html_mod.escape(str(p["workspace_dir"]))
        cards_html.append(
            f"""
            <div class="card">
              <div style="display:flex;justify-content:space-between;align-items:center;">
                <h2 style="margin:0;">{p_title} <small style="color:#64748b;">({p_id})</small></h2>
                <span class="pill">{p_ven} · {p_mode} · {p_stg}</span>
              </div>
              <p style="font-size:13px;color:#475569;">路径：<code>{p_wdir}</code></p>
              <h3>Slurm 赛马分支与静默淘汰账本</h3>
              <ul>{hyps_li}</ul>
              <h3>老板灵感与转向收件箱（<code>foundry directive {p_id} "..."</code>）</h3>
              <ul>{dirs_li}</ul>
            </div>
            """
        )

    joined_cards = "".join(cards_html)
    doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>research-foundry 多项目总控后台 (Mission Control)</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background: #f1f5f9; color: #0f172a; margin: 0; padding: 28px; }}
  .wrap {{ max-width: 1020px; margin: 0 auto; }}
  .top {{ background: #0f172a; color: #f8fafc; padding: 20px 24px; border-radius: 12px; margin-bottom: 20px; display: flex; justify-content: space-between; align-items: center; }}
  .card {{ background: #fff; border: 1px solid #cbd5e1; border-radius: 10px; padding: 20px 24px; margin-bottom: 16px; }}
  .pill {{ background: #e0f2fe; color: #0369a1; padding: 4px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; }}
  h3 {{ font-size: 14px; color: #334155; margin: 14px 0 6px; }}
  code {{ background: #f1f5f9; padding: 2px 5px; border-radius: 4px; }}
</style>
</head>
<body>
<div class="wrap">
  <div class="top">
    <div>
      <strong style="font-size:19px;">research-foundry · 多项目与超算空间总控后台</strong>
      <div style="font-size:13px;color:#94a3b8;margin-top:4px;">支持 Open OnDemand / VS Code 端口转发 · 零公网暴露</div>
    </div>
    <div style="font-size:13px;background:#1e293b;padding:8px 14px;border-radius:8px;">{quota_badge}</div>
  </div>
  {joined_cards}
</div>
</body>
</html>
"""
    output_path.write_text(doc, encoding="utf-8")
    return str(output_path)


def render_multi_project_portal_html(
    ledger: FoundryLedger,
    out_path: Path,
    daemon_state: dict[str, Any] | None = None,
) -> str:
    """Compile a single-file offline bilingual Reading & Comparison Portal across all registered projects."""
    projects = ledger.list_projects()
    d_info = daemon_state or {"daemon_running": False, "mode": "manual"}
    d_badge = "RUNNING (后台常驻运行中)" if d_info.get("daemon_running") else "STANDBY (按需/手动触发)"

    proj_cards: list[str] = []
    for p in projects:
        title = html_mod.escape(str(p["title"]))
        venue = html_mod.escape(str(p["target_venue"]))
        meta = p.get("autopilot") or {}
        w_state = html_mod.escape(str(meta.get("work_state", "IDLE")))
        scope = html_mod.escape(str(meta.get("scope", "full")))
        epoch = html_mod.escape(str(meta.get("latest_epoch_id", "-")))
        last_sum = html_mod.escape(str(meta.get("last_summary", "")))
        w_dir = Path(str(p["workspace_dir"]))
        wb_file = w_dir / ".foundry" / "reports" / "workbench.html"
        v0_diff_file = w_dir / ".foundry" / "reports" / "v0_to_incumbent.diff"
        results_tsv = w_dir / ".foundry" / "results.tsv"
        review_state_fp = w_dir / ".foundry" / "REVIEW_STATE.json"
        cand_plan = w_dir / ".foundry" / "candidates" / str(meta.get("latest_epoch_id", "_none")) / "candidate_improvement_plan.md"
        inc_ep = html_mod.escape(str(meta.get("incumbent_epoch_id") or "-"))
        promos = int(meta.get("promotions_count") or 0)
        calls_used = int(meta.get("agent_calls_used") or 0)
        gpu_used = float(meta.get("gpu_hours_reserved") or 0.0)

        chk_map = {c["item_id"]: c for c in (p.get("checklist") or [])}
        rows_html: list[str] = []
        for item_id, en_lbl, zh_lbl in CHECKLIST_SPEC:
            c_obj = chk_map.get(item_id, {"status": "PENDING", "summary": ""})
            st = html_mod.escape(str(c_obj.get("status", "PENDING")))
            sm = html_mod.escape(str(c_obj.get("summary", "")))
            cls = "ok" if st in {"PASS", "DRAFTED"} else ("skip" if st == "SKIPPED_BY_SCOPE" else "pend")
            c_code = html_mod.escape(item_id[:2])
            c_zh = html_mod.escape(zh_lbl)
            c_en = html_mod.escape(en_lbl)
            rows_html.append(
                f"<tr><td><code>{c_code}</code> {c_zh} <small>({c_en})</small></td>"
                f"<td class='{cls}'><strong>{st}</strong></td><td>{sm}</td></tr>"
            )

        backlog_items = p.get("backlog") or []
        bl_rows: list[str] = []
        for bl in backlog_items[:12]:
            b_st = html_mod.escape(str(bl.get("status", "")))
            b_cls = "ok" if b_st == "RESOLVED" else ("pend" if b_st in {"OPEN", "OPEN_RETRY", "IN_FLIGHT_SLURM"} else "skip")
            b_tier = int(bl.get("tier", 3))
            b_ev = float(bl.get("ev_score", 0))
            b_act = html_mod.escape(str(bl.get("action_type", "")))
            b_att = int(bl.get("attempt_count", 0))
            b_prob = html_mod.escape(str(bl.get("problem_statement", ""))[:160])
            bl_rows.append(
                f"<tr><td>T{b_tier} ({b_ev:.0f})</td>"
                f"<td><code>{b_act}</code></td>"
                f"<td class='{b_cls}'><strong>{b_st}</strong> (#{b_att})</td>"
                f"<td>{b_prob}</td></tr>"
            )
        joined_bl = "".join(bl_rows)
        bl_html = (
            "<table><thead><tr><th>优先级(EV)</th><th>动作类型</th><th>状态(尝试次数)</th><th>自主发现/HOLD待修任务</th></tr></thead>"
            f"<tbody>{joined_bl}</tbody></table>"
            if bl_rows
            else ""
        )

        links: list[str] = []
        if v0_diff_file.is_file():
            diff_uri = v0_diff_file.resolve().as_posix()
            links.append(f"<a href='file:///{diff_uri}'>查看 v0 → 当前最优主干 (`{inc_ep}`) 完整 Diff</a>")
        if results_tsv.is_file():
            tsv_uri = results_tsv.resolve().as_posix()
            links.append(f"<a href='file:///{tsv_uri}'>实验/晋升账本 (`results.tsv`)</a>")
        if review_state_fp.is_file():
            rs_uri = review_state_fp.resolve().as_posix()
            links.append(f"<a href='file:///{rs_uri}'>跨轮审稿缺陷状态 (`REVIEW_STATE.json`)</a>")
        if wb_file.is_file():
            wb_uri = wb_file.resolve().as_posix()
            links.append(f"<a href='file:///{wb_uri}'>打开交互式 Workbench 对照页</a>")
        if cand_plan.is_file():
            cp_uri = cand_plan.resolve().as_posix()
            links.append(f"<a href='file:///{cp_uri}'>查看候选方案 ({epoch})</a>")
        links_bar = " · ".join(links) if links else "<span>尚未生成候选包 (运行 <code>/loop</code> 或 <code>/daemon start</code> 自动推进)</span>"

        joined_rows = "".join(rows_html)
        proj_cards.append(
            f"<section class='proj'><h2>{title} <span class='tag'>{venue}</span> <span class='tag'>scope={scope}</span> "
            f"<span class='tag'>主干={inc_ep} (+{promos} 次晋升)</span> "
            f"<span class='tag'>额度={calls_used} calls / {gpu_used:.1f} GPUh</span> "
            f"<span class='state state-{w_state}'>{w_state}</span></h2>"
            f"<p class='sum'>{last_sum}</p><p class='links'>{links_bar}</p>"
            f"{bl_html}"
            f"<table><thead><tr><th>10 项全流程质量门禁</th><th>状态</th><th>证据摘要</th></tr></thead>"
            f"<tbody>{joined_rows}</tbody></table></section>"
        )

    body = "\n".join(proj_cards) if proj_cards else "<p>暂无已注册项目。请在终端运行 <code>foundry</code> 输入 <code>/register &lt;项目路径&gt; --venue JASA</code>。</p>"
    chain_ok = "OK" if ledger.verify_chain_integrity() else "BROKEN"
    esc_badge = html_mod.escape(d_badge)
    html_doc = (
        "<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>"
        "<title>Research Foundry v2.0 — 多项目总控与候选稿阅读门户</title>"
        "<style>body{font-family:system-ui,-apple-system,sans-serif;max-width:1120px;margin:1.8rem auto;padding:0 1.2rem;background:#f6f5f0;color:#1a1a18}"
        "header{background:#182b24;color:#f8faf9;padding:18px 22px;border-radius:10px;margin-bottom:20px}"
        ".proj{background:#fff;border:1px solid #dcd9ce;border-radius:10px;padding:16px 20px;margin-bottom:18px}"
        ".tag{font-size:0.8rem;background:#eef2ef;color:#1f5c4b;padding:2px 8px;border-radius:99px;margin-left:6px}"
        ".state{font-size:0.8rem;padding:3px 9px;border-radius:6px;background:#e5e7eb;margin-left:6px}"
        ".state-CANDIDATE_READY,.state-CONVERGED_READY_FOR_PI{background:#dcfce7;color:#166534}.state-WAITING_SLURM{background:#dbeafe;color:#1e40af}"
        ".state-WAITING_PI_DECISION,.state-BLOCKED_NEEDS_PI{background:#fef3c7;color:#92400e}.state-SCOPE_LOCKED{background:#f3e8ff;color:#6b21a8}"
        "table{width:100%;border-collapse:collapse;font-size:0.9rem;margin-top:10px}"
        "th,td{border-bottom:1px solid #eceae2;padding:7px 8px;text-align:left}"
        ".ok{color:#15803d}.skip{color:#6b7280}.pend{color:#b45309}a{color:#1f5c4b;font-weight:600}</style></head>"
        "<body><header><h1>Research Foundry v2.0 · 多项目科研总控与阅读门户</h1>"
        f"<p>后台巡航进程状态 (Controller Liveness): <strong>{esc_badge}</strong> · "
        f"账本哈希链完整性: <strong>{chain_ok}</strong> · "
        f"已纳管项目数: <strong>{len(projects)}</strong>（所有原稿 100% 零修改锁死）</p></header>"
        f"{body}</body></html>\n"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html_doc, encoding="utf-8")
    return str(out_path)


def write_marimo_mission_control_app(app_path: Path, home_dir: Path, scratch_dir: Path) -> str:
    """Emit a pure-Python reactive `marimo` app with button-gated idempotent directive submission (zero auto-resubmit)."""
    app_path.parent.mkdir(parents=True, exist_ok=True)
    h_str = home_dir.as_posix()
    s_str = scratch_dir.as_posix()

    code = f'''import marimo

__generated_with = "0.10.0"
app = marimo.App(width="medium")


@app.cell
def _():
    import json
    from pathlib import Path
    import marimo as mo
    from foundry.ledger.store import FoundryLedger
    from foundry.scholar.vault import ScholarVault

    home = Path({h_str!r})
    scratch = Path({s_str!r})
    ledger = FoundryLedger(
        db_path=home / ".foundry" / "state" / "ledger.sqlite",
        events_dir=scratch / "foundry" / "events",
        snapshot_dir=home / ".foundry" / "state" / "snapshots",
    )
    ledger.ingest_spool_events()
    vault = ScholarVault(scratch / "foundry" / "vault")
    projects = ledger.list_projects()
    mo.md("# `research-foundry` 多项目与中央文献库总控台 (Marimo Reactive Console)")
    return Path, json, ledger, mo, projects, scratch, vault


@app.cell
def _(mo, projects):
    proj_ids = [p["project_id"] for p in projects] or ["(no-projects-yet)"]
    selector = mo.ui.dropdown(options=proj_ids, value=proj_ids[0], label="切换当前课题 (Select Project)")
    idea_input = mo.ui.text_area(label="投递新灵感 / 补充实验指令（在下一安全节点生效，不打断在跑任务）")
    submit_btn = mo.ui.run_button(label="提交指令进收件箱 (Queue Directive)")
    mo.vstack([selector, idea_input, submit_btn])
    return idea_input, selector, submit_btn


@app.cell
def _(idea_input, ledger, mo, selector, submit_btn):
    receipt_msg = ""
    if submit_btn.value and idea_input.value.strip() and selector.value != "(no-projects-yet)":
        did = ledger.queue_directive(selector.value, idea_input.value.strip())
        receipt_msg = f"已安全写入指令 #{{did}}（将在下一阶段边界自动领取并回执）。"
    mo.md(receipt_msg)
    return (receipt_msg,)


@app.cell
def _(json, mo, projects, selector, vault):
    selected = [p for p in projects if p["project_id"] == selector.value]
    vault_works = vault._load_index().get("works", {{}})
    mo.vstack([
        mo.md("## 当前课题状态与赛马分支"),
        mo.md("```json\\n" + json.dumps(selected, indent=2, ensure_ascii=False) + "\\n```"),
        mo.md(f"## 跨项目中央真文献库（已收录 `{{len(vault_works)}}` 篇原文）"),
        mo.md("```json\\n" + json.dumps(vault_works, indent=2, ensure_ascii=False) + "\\n```"),
    ])
    return selected, vault_works


if __name__ == "__main__":
    app.run()
'''
    app_path.write_text(code, encoding="utf-8", newline="\n")
    return str(app_path)
