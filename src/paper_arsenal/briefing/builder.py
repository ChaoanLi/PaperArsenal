"""Generate 5-section offline interactive `briefing.html` and 15-min `chalk_talk.md`."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from paper_arsenal.company.departments import HandoffPlayback, validate_playback


def build_briefing_pack(
    output_dir: Path,
    project_title: str,
    target_venue: str,
    plain_summary_zh: str,
    core_mechanism_zh: str,
    assumptions: list[dict[str, str]],
    graveyard_lessons: list[dict[str, str]],
    referee_qa: list[dict[str, str]],
    weakest_point_zh: str = "",
    portfolio_trials_m: int = 1,
    verification_badges: dict[str, str] | None = None,
    editorial_disagreements: list[dict[str, str]] | None = None,
    pi_decisions_needed: list[str] | None = None,
    playback: dict[str, Any] | None = None,
) -> dict[str, str]:
    """Compile 5-section self-contained offline `briefing.html` and MIT Patrick Winston `chalk_talk.md`."""
    output_dir.mkdir(parents=True, exist_ok=True)
    esc_title = html.escape(project_title)
    if playback is not None:
        intent = HandoffPlayback(**playback)
        validation = validate_playback(intent, project_title)
        if not validation["passed"]:
            raise ValueError(", ".join(validation["errors"]))
    else:
        intent = HandoffPlayback(project_title, plain_summary_zh,
                                 "Explain the mechanism and identify which assumption would invalidate it.")
    plain = [("Goal", intent.goal), ("Problem", intent.problem), ("Success Check", intent.success_check)]
    plain_html = "".join(f"<li><strong>{label}</strong> &mdash; {html.escape(value)}</li>" for label, value in plain)
    esc_venue = html.escape(target_venue)
    esc_summary = html.escape(plain_summary_zh)
    esc_mech = html.escape(core_mechanism_zh)
    esc_weak = html.escape(weakest_point_zh or "待填入实测适用边界与最脆弱假设（严禁隐瞒局限或编造未验证边界）。")

    badges = verification_badges if verification_badges else {
        "数值精确溯源": "UNVERIFIED",
        "密封测试集单次开封": "UNVERIFIED",
        "100% 原文引文核对": "UNVERIFIED",
        "定理非平凡界 / Lean 4": "UNVERIFIED",
        "图表像素与色觉体检": "UNVERIFIED",
        "双盲与隐私脱敏": "UNVERIFIED",
    }
    badges_html = " ".join(
        f"<span class='vbadge {'vok' if v == 'PASS' else 'vwarn'}'>{html.escape(k)}: {html.escape(v)}</span>"
        for k, v in badges.items()
    )

    decisions = (pi_decisions_needed or ["确认目标投递期刊/会议分区", "确认作者署名与致谢基金号", "浏览实测输赢边界列是否符合预期"])[:3]
    decisions_li = "".join(f"<li>{html.escape(d)}</li>" for d in decisions)

    payload_json = json.dumps(
        {
            "assumptions": assumptions,
            "graveyard": graveyard_lessons,
            "disagreements": editorial_disagreements or [],
            "qa": referee_qa,
        },
        ensure_ascii=False,
    ).replace("<", "\\u003c")

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>PI 20分钟吃透汇报台 — {esc_title}</title>
<style>
  :root {{
    --bg: #f8fafc; --card: #ffffff; --ink: #0f172a; --muted: #475569;
    --accent: #0072B2; --warn: #D55E00; --ok: #009E73; --border: #e2e8f0;
  }}
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background: var(--bg); color: var(--ink); margin: 0; padding: 28px; line-height: 1.65; }}
  .wrap {{ max-width: 980px; margin: 0 auto; }}
  .badge {{ display: inline-block; background: #e0f2fe; color: var(--accent); font-weight: 600; padding: 3px 10px; border-radius: 999px; font-size: 13px; }}
  .vbadge {{ display: inline-block; padding: 3px 9px; border-radius: 6px; font-size: 12px; font-weight: 600; margin: 4px 6px 0 0; }}
  .vok {{ background: #dcfce7; color: #166534; }}
  .vwarn {{ background: #fef3c7; color: #92400e; }}
  .card {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 22px 26px; margin-bottom: 20px; box-shadow: 0 1px 2px rgba(15,23,42,0.04); }}
  h1 {{ font-size: 24px; margin: 10px 0 6px; }}
  h2 {{ font-size: 18px; margin-top: 0; color: var(--accent); }}
  .toggle-row {{ display: flex; align-items: center; justify-content: space-between; padding: 12px 14px; border: 1px solid var(--border); border-radius: 8px; margin-bottom: 10px; }}
  .broken {{ background: #fff7ed; border-color: var(--warn); }}
  button {{ cursor: pointer; background: var(--accent); color: #fff; border: none; border-radius: 6px; padding: 7px 14px; font-size: 13px; font-weight: 600; }}
  button.alt {{ background: #334155; }}
  .answer-box {{ display: none; margin-top: 10px; padding: 12px 14px; background: #f1f5f9; border-left: 4px solid var(--ok); border-radius: 6px; }}
  .grave-item {{ padding: 10px 14px; border-left: 4px solid var(--warn); background: #fffaf5; margin-bottom: 10px; border-radius: 4px; }}
  .weak-box {{ padding: 12px 16px; background: #fef2f2; border-left: 4px solid #dc2626; border-radius: 6px; margin-bottom: 14px; }}
</style>
</head>
<body>
<div class="wrap">
  <div class="card">
    <span class="badge">目标刊：{esc_venue} · 赛马尝试总次数 M = {int(portfolio_trials_m)} · 防认知债交卷包</span>
    <h1>{esc_title}</h1>
    <h2>In Plain Words</h2>
    <ul>{plain_html}</ul>
    <div style="margin-top:8px;">{badges_html}</div>
  </div>

  <div class="card">
    <h2>第一部分：3分钟大白话全局图（唯一核心主张 &amp; 破局一招）</h2>
    <p><strong>痛点与卖点：</strong>{esc_summary}</p>
    <p><strong>破局核心机制：</strong>{esc_mech}</p>
  </div>

  <div class="card">
    <h2>第二部分：交互式假设黑板（先猜后看：关掉任一假设，看证明哪步断、实验怎么崩）</h2>
    <div id="assumption-board"></div>
  </div>

  <div class="card">
    <h2>第三部分：最脆弱软肋、淘汰墓地（M={int(portfolio_trials_m)}）与三模型审稿分歧备忘</h2>
    <div class="weak-box"><strong>本文最脆弱的软肋（防报喜不报忧）：</strong>{esc_weak}</div>
    <div id="graveyard-board"></div>
    <div id="disagreement-board"></div>
  </div>

  <div class="card">
    <h2>第四部分：5道审稿人夺命追问（先在心里想10秒，再点揭晓看账本铁证回复）</h2>
    <div id="qa-board"></div>
  </div>

  <div class="card">
    <h2>第五部分：仅需作者拍板的 &le; 3 件事</h2>
    <ol>{decisions_li}</ol>
  </div>
</div>
<script>
const DATA = {payload_json};

function renderAssumptions() {{
  const el = document.getElementById("assumption-board");
  el.innerHTML = "";
  (DATA.assumptions || []).forEach((a) => {{
    const active = a._off !== true;
    const row = document.createElement("div");
    row.className = "toggle-row" + (active ? "" : " broken");
    const info = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = a.name + (active ? " [开启]" : " [已关闭 -> 触发崩溃反例！]");
    const desc = document.createElement("div");
    desc.style.fontSize = "14px";
    desc.textContent = active ? a.intuition : ("断链位置与反例现象：" + a.what_breaks);
    info.appendChild(title);
    info.appendChild(desc);
    const btn = document.createElement("button");
    btn.className = active ? "alt" : "";
    btn.textContent = active ? "尝试关掉此假设" : "恢复假设";
    btn.onclick = () => {{ a._off = active; renderAssumptions(); }};
    row.appendChild(info);
    row.appendChild(btn);
    el.appendChild(row);
  }});
}}

function renderGraveyard() {{
  const el = document.getElementById("graveyard-board");
  (DATA.graveyard || []).forEach(g => {{
    const d = document.createElement("div");
    d.className = "grave-item";
    const h = document.createElement("strong");
    h.textContent = "已淘汰路线：" + g.route;
    const p = document.createElement("div");
    p.textContent = "死因与教训：" + g.why_failed;
    d.appendChild(h);
    d.appendChild(p);
    el.appendChild(d);
  }});
  const disEl = document.getElementById("disagreement-board");
  (DATA.disagreements || []).forEach(item => {{
    const d = document.createElement("div");
    d.className = "grave-item";
    d.style.borderLeftColor = "#0072B2";
    const h = document.createElement("strong");
    h.textContent = "品味分歧备忘 [" + item.critic + " @ " + item.anchor + "]";
    const p = document.createElement("div");
    p.textContent = "挑刺建议：" + item.suggestion + " | 执笔主模型婉拒理由：" + item.carbon_why_declined;
    d.appendChild(h);
    d.appendChild(p);
    disEl.appendChild(d);
  }});
}}

function renderQA() {{
  const el = document.getElementById("qa-board");
  (DATA.qa || []).forEach((item, idx) => {{
    const wrap = document.createElement("div");
    wrap.style.marginBottom = "14px";
    const q = document.createElement("div");
    q.style.fontWeight = "600";
    q.textContent = "Q" + (idx + 1) + ": " + item.q;
    const btn = document.createElement("button");
    btn.style.marginTop = "6px";
    btn.textContent = "先想好再点：查看账本铁证回复";
    const ans = document.createElement("div");
    ans.className = "answer-box";
    ans.textContent = item.a;
    btn.onclick = () => {{
      const open = ans.style.display === "block";
      ans.style.display = open ? "none" : "block";
      btn.textContent = open ? "先想好再点：查看账本铁证回复" : "收起回复";
    }};
    wrap.appendChild(q);
    wrap.appendChild(btn);
    wrap.appendChild(ans);
    el.appendChild(wrap);
  }});
}}

renderAssumptions();
renderGraveyard();
renderQA();
</script>
</body>
</html>
"""
    briefing_path = output_dir / "briefing.html"
    briefing_path.write_text(html_doc, encoding="utf-8")

    chalk_lines = [
        f"# 15分钟脱稿组会 / Seminar 讲稿：{project_title}",
        f"*按 MIT Patrick Winston《How to Speak》结构编排 · 目标刊：{target_venue} · 赛马尝试总次数 M={int(portfolio_trials_m)}*",
        "",
        "## In Plain Words",
        *[f"- **{label}** — {value}" for label, value in plain],
        "",
        "## 1. 开场赋能承诺（0:00–1:30）",
        f"- 今天用 15 分钟讲透一件事：{plain_summary_zh}",
        "",
        "## 2. 近邻对比与核心破局一招（1:30–6:00）",
        f"- 以前方法为什么会坑人，以及我们的唯一关键机制：{core_mechanism_zh}",
        "",
        "## 3. 黑板极简三步关键假设与最脆弱边界（6:00–10:30）",
        f"- **诚实边界底牌**：{weakest_point_zh or '见实测边界图'}",
    ]
    for a in assumptions:
        chalk_lines.append(f"- **{a.get('name', '')}**：直觉是 {a.get('intuition', '')}；一旦去掉，{a.get('what_breaks', '')}。")
    chalk_lines.extend(["", "## 4. 我们替大家踩过并排除的弯路（10:30–12:30）"])
    for g in graveyard_lessons:
        chalk_lines.append(f"- *{g.get('route', '')}* -> 排除原因：{g.get('why_failed', '')}")
    chalk_lines.extend(["", "## 5. Q&A 备战速查卡（12:30–15:00）"])
    for idx, qa in enumerate(referee_qa, start=1):
        chalk_lines.append(f"- **追问 {idx}**：{qa.get('q', '')}\n  - **回答要点**：{qa.get('a', '')}")
    chalk_lines.append("")

    chalk_path = output_dir / "chalk_talk.md"
    chalk_path.write_text("\n".join(chalk_lines), encoding="utf-8")
    return {"briefing_html": str(briefing_path), "chalk_talk_md": str(chalk_path)}
