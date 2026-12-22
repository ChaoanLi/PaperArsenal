"""Token-protected loopback HTTP live dashboard (`arsenal serve`) for SSH & local browsers.

Security design for multi-user HPC login nodes (e.g., Slurm clusters):
- Binds strictly to `127.0.0.1` by default (refuses `0.0.0.0` unless `--allow-lan` is explicitly set).
- Requires a 192-bit cryptographic random `?token=...` (or session cookie / Bearer header) on every
  request so other users logged into the same shared HPC login node cannot inspect `127.0.0.1:<port>`.
- Derives a stable per-user default port (`8700 + crc32(username) % 250`) with automatic OS free-port
  fallback so multiple researchers on one login node never collide on port `8000` / `8765`.
- Enforces strict `en` / `zh` UI language isolation and highlights Readiness `%`, `Revision score` trajectory,
  remaining steps to submission, and clean `v0 -> v1 -> v2` major version milestones.
"""

from __future__ import annotations

import getpass
import hmac
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import socket
from typing import Any
from urllib.parse import parse_qs, urlparse
import webbrowser
import zlib

from paper_arsenal import __version__
from paper_arsenal.ledger.store import FoundryLedger
from paper_arsenal.progress import resolve_ui_lang
from paper_arsenal.tui import build_dashboard_snapshot


_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def compute_default_user_port(username: str = "") -> int:
    """Compute a deterministic per-user preferred port in `[8700, 8949]` to avoid HPC login-node collisions."""
    user = username or os.environ.get("USER") or os.environ.get("USERNAME") or getpass.getuser() or "arsenal"
    return 8700 + (zlib.crc32(user.encode("utf-8")) % 250)


def _render_live_web_app_html(initial_lang: str = "en") -> str:
    """Return the self-contained HTML5/CSS/JS live PaperArsenal Progress & Version Dashboard."""
    init_l = "zh" if initial_lang == "zh" else "en"
    return f"""<!DOCTYPE html>
<html lang="{init_l}" data-theme="light">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>PAPERARSENAL · Manuscript Progress &amp; Version Tracker</title>
<style>
  :root {{
    --paper: #f7f6f2;
    --surface: #fcfbf8;
    --code-bg: #efefea;
    --ink: #252820;
    --muted: #62695b;
    --line: #dedfd5;
    --line-strong: #c5c7ba;
    --green: #2d6a4f;
    --red: #d63629;
    --amber: #8a5a10;
    --serif: Georgia, "Songti SC", "STSong", "Times New Roman", serif;
    --sans: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
    --mono: "SFMono-Regular", Consolas, "Liberation Mono", Menlo, monospace;
  }}
  [data-theme="dark"] {{
    --paper: #141714;
    --surface: #1b1f1b;
    --code-bg: #222722;
    --ink: #f0efe8;
    --muted: #959c8f;
    --line: #2c312b;
    --line-strong: #3e453d;
    --green: #40c07b;
    --red: #ea4d3e;
    --amber: #e2b24a;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    background: var(--paper);
    color: var(--ink);
    font-family: var(--sans);
    font-size: 14.5px;
    line-height: 1.65;
    -webkit-font-smoothing: antialiased;
  }}
  header {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 14px;
    padding: 14px 24px;
    background: var(--paper);
    border-bottom: 1px solid var(--line);
  }}
  .brand {{
    display: flex;
    align-items: center;
    gap: 12px;
  }}
  .brand h1 {{
    margin: 0;
    font: 400 22px var(--serif);
    letter-spacing: -0.4px;
  }}
  .brand h1 span {{ color: var(--red); }}
  .brand small {{
    display: block;
    font-size: 11.5px;
    color: var(--muted);
    font-family: var(--mono);
  }}
  .controls {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px;
    font-family: var(--mono);
    font-size: 12px;
    color: var(--muted);
  }}
  .btn {{
    cursor: pointer;
    padding: 5px 11px;
    border: 1px solid var(--line-strong);
    background: transparent;
    color: var(--ink);
    font-family: var(--mono);
    font-size: 12px;
  }}
  .btn:hover {{ border-color: var(--ink); }}
  .layout {{
    display: grid;
    grid-template-columns: 290px minmax(0, 1fr);
    min-height: calc(100vh - 68px);
  }}
  @media (max-width: 860px) {{
    .layout {{ grid-template-columns: 1fr; }}
  }}
  aside {{
    border-right: 1px solid var(--line);
    padding: 18px;
  }}
  aside h2 {{
    margin: 0 0 12px;
    font: 600 11.5px var(--mono);
    color: var(--muted);
  }}
  .proj-item {{
    padding: 12px;
    border: 1px solid var(--line);
    background: var(--surface);
    margin-bottom: 10px;
    cursor: pointer;
  }}
  .proj-item.active {{
    border-color: var(--ink);
    border-left: 3px solid var(--red);
  }}
  .proj-top {{
    display: flex;
    justify-content: space-between;
    font-weight: 600;
    font-size: 14px;
  }}
  .proj-meta {{
    font-family: var(--mono);
    font-size: 12px;
    color: var(--muted);
    margin-top: 4px;
  }}
  .bar-track {{
    height: 6px;
    background: var(--code-bg);
    margin-top: 8px;
    overflow: hidden;
  }}
  .bar-fill {{
    height: 100%;
    background: var(--green);
  }}
  main {{
    padding: 22px 28px;
    overflow-x: auto;
  }}
  .summary-grid {{
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 18px;
    padding-bottom: 20px;
    border-bottom: 1px solid var(--line);
    margin-bottom: 18px;
  }}
  @media (max-width: 780px) {{
    .summary-grid {{ grid-template-columns: 1fr; }}
  }}
  .metric-box {{
    border: 1px solid var(--line);
    background: var(--surface);
    padding: 14px 16px;
  }}
  .metric-lbl {{
    font-family: var(--mono);
    font-size: 11.5px;
    color: var(--muted);
  }}
  .metric-val {{
    font: 400 28px var(--serif);
    margin: 4px 0;
  }}
  .metric-sub {{
    font-size: 12.5px;
    color: var(--muted);
  }}
  .tabs {{
    display: flex;
    flex-wrap: wrap;
    gap: 18px;
    border-bottom: 1px solid var(--line);
    margin-bottom: 20px;
  }}
  .tab {{
    padding: 8px 2px;
    border: none;
    border-bottom: 2px solid transparent;
    background: transparent;
    color: var(--muted);
    cursor: pointer;
    font-size: 13.5px;
  }}
  .tab.active {{
    color: var(--ink);
    border-bottom-color: var(--red);
    font-weight: 600;
  }}
  .section-box {{
    margin-bottom: 24px;
  }}
  .section-box h3 {{
    font: 400 20px var(--serif);
    margin: 0 0 10px;
  }}
  .version-row {{
    padding: 14px 0;
    border-bottom: 1px solid var(--line);
  }}
  .version-tag {{
    font-family: var(--mono);
    font-weight: 700;
    color: var(--red);
    margin-right: 8px;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 13.5px;
  }}
  th, td {{
    text-align: left;
    padding: 9px 10px 9px 0;
    border-bottom: 1px solid var(--line);
  }}
  th {{
    font-family: var(--mono);
    font-size: 11px;
    color: var(--muted);
  }}
  .ok {{ color: var(--green); font-family: var(--mono); font-weight: 600; }}
  .warn {{ color: var(--amber); font-family: var(--mono); }}
  .err {{ color: var(--red); font-family: var(--mono); font-weight: 600; }}
  pre.diff-box {{
    margin: 0;
    padding: 14px;
    background: var(--code-bg);
    border: 1px solid var(--line);
    font-family: var(--mono);
    font-size: 12px;
    overflow-x: auto;
    line-height: 1.5;
  }}
  .diff-add {{ color: var(--green); }}
  .diff-del {{ color: var(--red); }}
  .diff-hunk {{ color: var(--muted); font-weight: 600; }}
</style>
</head>
<body>
<!-- PAPERARSENAL LIVE WORKBENCH -->
<header>
  <div class="brand">
    <svg width="34" height="34" viewBox="0 0 220 220" aria-hidden="true">
      <path d="M 20,138 L 18,18 L 202,16 L 204,200 L 20,202 L 20,178" fill="none" stroke="currentColor" stroke-width="11" stroke-linecap="round" stroke-linejoin="round"/>
      <path d="M 88,36 L 180,32 L 184,142 L 92,146 Z" fill="none" stroke="currentColor" stroke-width="9" stroke-linejoin="round"/>
      <path d="M 104,101 L 147,91 M 154,93 L 161,101 L 173,83" fill="none" stroke="#D63629" stroke-width="11" stroke-linecap="round" stroke-linejoin="round"/>
      <path d="M 20,145 L 92,88" fill="none" stroke="currentColor" stroke-width="13" stroke-linecap="round"/>
    </svg>
    <div>
      <h1>Paper<span>Arsenal</span></h1>
      <small id="hdr-sub">Loading...</small>
    </div>
  </div>
  <div class="controls">
    <span id="meta-daemon"></span>
    <button class="btn" id="btn-lang" type="button">中文</button>
    <button class="btn" id="btn-theme" type="button">Dark / Light</button>
  </div>
</header>
<div class="layout">
  <aside>
    <h2 id="aside-title">PROJECTS</h2>
    <div id="proj-list"></div>
  </aside>
  <main>
    <div id="summary-area"></div>
    <div class="tabs" id="tab-bar"></div>
    <div id="pane-content"></div>
  </main>
</div>
<script>
(function() {{
  let lang = "{init_l}";
  let state = null;
  let selectedIdx = 0;
  let activeTab = 1;
  const params = new URLSearchParams(window.location.search);
  const token = params.get("token") || "";

  const UI = {{
    en: {{
      aside: "PROJECTS",
      tabs: ["Progress & What's Left", "Major Versions (v0 → vk)", "Review Critique", "Manuscript Diff", "Compute & Slurm"],
      no_proj: "No projects registered yet. Run `arsenal register` or `arsenal check` inside a paper folder.",
      readiness: "Submission Readiness",
      p_accept: "Revision score (heuristic)",
      version: "Current Milestone",
      whats_left: "Remaining Before Submission-Ready",
      gates_hdr: "Verification Dimensions",
      th_dim: "Dimension",
      th_st: "Status",
      ver_hdr: "Major Version Milestones",
      rev_hdr: "Tracked Referee Weaknesses",
      diff_hdr: "Manuscript Diff (v0 → current)",
      no_diff: "No candidate diff vs. v0 baseline yet (original files remain 100% untouched).",
      comp_hdr: "Compute & Slurm Queue",
      lang_btn: "中文"
    }},
    zh: {{
      aside: "在研论文列表",
      tabs: ["当前进度与待办", "大版本记录 (v0 → vk)", "审稿意见追踪", "改稿前后对照", "算力与超算作业"],
      no_proj: "当前尚无已登记项目。进入论文目录运行 `arsenal register` 或 `arsenal check` 即可开启追踪。",
      readiness: "投稿完成度",
      p_accept: "修订评分",
      version: "当前大版本",
      whats_left: "距可投稿还需完成",
      gates_hdr: "十项核验状态",
      th_dim: "核验维度",
      th_st: "当前状态",
      ver_hdr: "大版本演进摘要（自动折叠无效退化尝试）",
      rev_hdr: "跨模型审稿指出项",
      diff_hdr: "改稿前后对照 (v0 → 当前主干)",
      no_diff: "当前尚无候选改稿差异（原始手稿保持 100% 零改动）。",
      comp_hdr: "算力消耗与 Slurm 队列",
      lang_btn: "EN"
    }}
  }};

  function esc(s) {{
    return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }}

  function renderCurveSvg(vals) {{
    if (!vals || !vals.length) return "";
    const w = 520, h = 92, pad = 16;
    const lo = Math.max(0, Math.min(...vals) - 4);
    const hi = Math.min(100, Math.max(...vals) + 4);
    const span = Math.max(1, hi - lo);
    const pts = vals.map((v, i) => {{
      const x = pad + (vals.length === 1 ? (w - 2 * pad) / 2 : (i / (vals.length - 1)) * (w - 2 * pad));
      const y = h - pad - ((v - lo) / span) * (h - 2 * pad);
      return `${{x.toFixed(1)}},${{y.toFixed(1)}}`;
    }}).join(" ");
    return `<svg viewBox="0 0 ${{w}} ${{h}}" style="width:100%;max-width:${{w}}px;height:${{h}}px;background:var(--code-bg);border:1px solid var(--line);margin-bottom:14px">
      <polyline fill="none" stroke="var(--red)" stroke-width="2.2" points="${{pts}}" />
    </svg>`;
  }}

  function render() {{
    const t = UI[lang];
    document.getElementById("btn-lang").textContent = t.lang_btn;
    document.getElementById("aside-title").textContent = t.aside;

    const tabBar = document.getElementById("tab-bar");
    tabBar.innerHTML = t.tabs.map((name, idx) =>
      `<button class="tab ${{activeTab === idx + 1 ? 'active' : ''}}" data-tab="${{idx + 1}}" type="button">${{esc(name)}}</button>`
    ).join("");
    tabBar.querySelectorAll(".tab").forEach(b => {{
      b.addEventListener("click", () => {{ activeTab = Number(b.dataset.tab); render(); }});
    }});

    if (!state) return;
    const d = state.daemon || {{}};
    document.getElementById("hdr-sub").textContent = `v${{state.version}} · ${{state.generated_at_utc}}`;
    document.getElementById("meta-daemon").textContent = d.daemon_running
      ? (lang === "zh" ? `后台运行中 (${{d.cycle}}/${{d.max_cycles}})` : `Running (${{d.cycle}}/${{d.max_cycles}})`)
      : (lang === "zh" ? "待命（零空转）" : "Standby");

    const projs = state.projects || [];
    const listEl = document.getElementById("proj-list");
    if (!projs.length) {{
      listEl.innerHTML = "";
      document.getElementById("summary-area").innerHTML = "";
      document.getElementById("pane-content").innerHTML = `<p style="color:var(--muted)">${{esc(t.no_proj)}}</p>`;
      return;
    }}
    if (selectedIdx >= projs.length) selectedIdx = 0;

    listEl.innerHTML = projs.map((p, idx) => {{
      const pg = p.progress || {{}};
      const pct = Number(pg.readiness_pct || 0);
      const curP = Number(pg.current_p_accept_pct || 0).toFixed(1);
      const dP = Number(pg.delta_p_accept_pct || 0);
      const sign = dP >= 0 ? "+" : "";
      return `<div class="proj-item ${{idx === selectedIdx ? 'active' : ''}}" data-idx="${{idx}}">
        <div class="proj-top"><span>${{esc(p.project_id)}}</span><span>${{esc(pg.current_version || 'v0')}}</span></div>
        <div class="proj-meta">${{esc(p.target_venue)}} · ${{pct}}% · P(Acc) ${{curP}}% (${{sign}}${{dP.toFixed(1)}}%)</div>
        <div class="bar-track"><div class="bar-fill" style="width:${{pct}}%"></div></div>
      </div>`;
    }}).join("");
    listEl.querySelectorAll(".proj-item").forEach(el => {{
      el.addEventListener("click", () => {{ selectedIdx = Number(el.dataset.idx); render(); }});
    }});

    const p = projs[selectedIdx];
    const pg = p.progress || {{}};
    const pct = Number(pg.readiness_pct || 0);
    const dP = Number(pg.delta_p_accept_pct || 0);
    const sign = dP >= 0 ? "+" : "";

    document.getElementById("summary-area").innerHTML = `
      <div class="summary-grid">
        <div class="metric-box">
          <div class="metric-lbl">${{esc(t.readiness)}}</div>
          <div class="metric-val">${{pct}}%</div>
          <div class="bar-track" style="margin-bottom:6px"><div class="bar-fill" style="width:${{pct}}%"></div></div>
          <div class="metric-sub">${{pg.passed_gates || 0}}/${{pg.total_gates || 10}} · ${{pg.active_must_fix || 0}} ${{lang === 'zh' ? '处必改项' : 'blockers'}}</div>
        </div>
        <div class="metric-box">
          <div class="metric-lbl">${{esc(t.p_accept)}}</div>
          <div class="metric-val">${{Number(pg.current_p_accept_pct || 0).toFixed(1)}}% <span style="font-size:15px;color:var(--green)">(${{sign}}${{dP.toFixed(1)}}%)</span></div>
          <div class="metric-sub">${{esc(pg.p_accept_basis || '')}}</div>
        </div>
        <div class="metric-box">
          <div class="metric-lbl">${{esc(t.version)}}</div>
          <div class="metric-val">${{esc(pg.current_version || 'v0')}}</div>
          <div class="metric-sub">${{esc(pg.work_state_human || p.work_state)}}</div>
        </div>
      </div>
      <div class="metric-sub">PI ${{p.controls?.paused ? 'PAUSED' : 'enabled'}} ·
        executor=${{esc(p.controls?.executor || 'auto')}} · effort=${{esc(p.controls?.effort || 'default')}} ·
        pending=${{(p.pending_directives || []).length}}
        <div>${{esc(p.controls?.guidance || '')}}</div>
        ${{(p.pending_directives || []).map(d => `<div>#${{esc(d.directive_id)}} ${{esc(d.status)}} ${{esc(d.message)}}</div>`).join('')}}
      </div>`;

    const pane = document.getElementById("pane-content");
    if (activeTab === 1) {{
      const rem = (pg.remaining_steps || []).map(s => `<li>${{esc(s)}}</li>`).join("");
      const rows = (p.checklist || []).map(c => {{
        const lbl = lang === "zh" ? c.label_zh : c.label_en;
        const ok = ["PASS", "DRAFTED", "SKIPPED_BY_SCOPE"].includes(c.status);
        const cls = ok ? "ok" : (["FAIL", "BLOCKED", "HOLD"].includes(c.status) ? "err" : "warn");
        const stTxt = lang === "zh"
          ? ({{PASS:"已通过",DRAFTED:"已起草",SKIPPED_BY_SCOPE:"按范围跳过",PENDING:"待核验",HOLD:"待修复",FAIL:"未通过",BLOCKED:"受阻"}}[c.status] || c.status)
          : c.status;
        return `<tr><td>${{esc(lbl)}}</td><td class="${{cls}}">${{esc(stTxt)}}</td></tr>`;
      }}).join("");
      pane.innerHTML = `<div class="section-box"><h3>${{esc(t.whats_left)}}</h3><ol style="padding-left:20px;margin:8px 0">${{rem}}</ol></div>` +
        `<div class="section-box"><h3>${{esc(t.gates_hdr)}}</h3><table><thead><tr><th>${{esc(t.th_dim)}}</th><th>${{esc(t.th_st)}}</th></tr></thead><tbody>${{rows}}</tbody></table></div>`;
    }} else if (activeTab === 2) {{
      const msHtml = (pg.milestones || []).slice().reverse().map(m => `
        <div class="version-row">
          <div><span class="version-tag">[${{esc(m.version)}}]</span><strong>${{esc(m.what_changed)}}</strong></div>
          <div style="font-size:13px;color:var(--muted);margin-top:4px">${{esc(m.how_verified)}}</div>
        </div>`).join("");
      pane.innerHTML = `<div class="section-box"><h3>${{esc(t.ver_hdr)}}</h3>${{renderCurveSvg(pg.p_accept_series || [])}}${{msHtml}}</div>`;
    }} else if (activeTab === 3) {{
      const wks = ((p.review_state && p.review_state.weaknesses) || []).map(w => `
        <tr><td style="font-family:var(--mono)">${{esc(w.id)}}</td><td>${{esc(w.status || 'OPEN')}}</td><td>${{esc(w.summary || w.description || '')}}</td></tr>`
      ).join("");
      pane.innerHTML = `<div class="section-box"><h3>${{esc(t.rev_hdr)}}</h3><table><tbody>${{wks || '<tr><td>—</td></tr>'}}</tbody></table></div>`;
    }} else if (activeTab === 4) {{
      const raw = p.live_diff || "";
      const htmlDiff = raw ? raw.split("\\n").map(ln => {{
        if (ln.startsWith("+") && !ln.startsWith("+++")) return `<div class="diff-add">${{esc(ln)}}</div>`;
        if (ln.startsWith("-") && !ln.startsWith("---")) return `<div class="diff-del">${{esc(ln)}}</div>`;
        if (ln.startsWith("@@")) return `<div class="diff-hunk">${{esc(ln)}}</div>`;
        return `<div>${{esc(ln)}}</div>`;
      }}).join("") : esc(t.no_diff);
      pane.innerHTML = `<div class="section-box"><h3>${{esc(t.diff_hdr)}}</h3><pre class="diff-box">${{htmlDiff}}</pre></div>`;
    }} else {{
      const sq = ((state.compute && state.compute.live_squeue) || []).map(j =>
        `<tr><td>${{esc(j.job_id)}}</td><td>${{esc(j.name)}}</td><td>${{esc(j.state)}}</td><td>${{esc(j.elapsed)}}</td><td>${{esc(j.partition)}}</td></tr>`
      ).join("");
      pane.innerHTML = `<div class="section-box"><h3>${{esc(t.comp_hdr)}}</h3><table><tbody>${{sq || '<tr><td>0 active Slurm jobs</td></tr>'}}</tbody></table></div>`;
    }}
  }}

  async function poll() {{
    try {{
      const qs = new URLSearchParams();
      if (token) qs.set("token", token);
      qs.set("lang", lang);
      const res = await fetch(`/api/state?${{qs.toString()}}`, {{ credentials: "same-origin" }});
      if (res.ok) {{
        state = await res.json();
        render();
      }}
    }} catch (_e) {{}}
  }}

  document.getElementById("btn-lang").addEventListener("click", () => {{
    lang = lang === "en" ? "zh" : "en";
    poll();
  }});
  document.getElementById("btn-theme").addEventListener("click", () => {{
    const cur = document.documentElement.getAttribute("data-theme");
    document.documentElement.setAttribute("data-theme", cur === "dark" ? "light" : "dark");
  }});

  render();
  poll();
  setInterval(poll, 3000);
}})();
</script>
</body>
</html>
"""


def create_dashboard_http_server(
    ledger: FoundryLedger,
    home_dir: Path,
    scratch_dir: Path,
    host: str = "127.0.0.1",
    port: int | None = None,
    token: str | None = None,
    allow_lan: bool = False,
    lang: str = "",
) -> tuple[ThreadingHTTPServer, str, str]:
    """Create and bind a token-authenticated `ThreadingHTTPServer`, returning `(server, url_with_token, token)`."""
    clean_host = host.strip() or "127.0.0.1"
    if not allow_lan and clean_host not in _LOOPBACK_HOSTS:
        raise ValueError(
            f"Refusing to bind `{clean_host}` without `--allow-lan`. "
            "On shared HPC login nodes or workstations, `arsenal serve` binds `127.0.0.1` by default."
        )

    auth_token = token if token is not None else secrets.token_urlsafe(24)
    if len(auth_token) < 12:
        raise ValueError("`arsenal serve` requires a non-empty cryptographic token (>= 12 chars).")

    default_lang = resolve_ui_lang(lang, home_dir=home_dir)
    preferred_port = compute_default_user_port() if port is None else int(port)

    class _ArsenalDashboardHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _check_auth(self, parsed_query: dict[str, list[str]]) -> tuple[bool, bool]:
            q_toks = parsed_query.get("token") or []
            if q_toks and hmac.compare_digest(q_toks[0], auth_token):
                return True, True
            auth_hdr = self.headers.get("Authorization") or ""
            if auth_hdr.startswith("Bearer ") and hmac.compare_digest(auth_hdr[7:].strip(), auth_token):
                return True, False
            raw_cookie = self.headers.get("Cookie") or ""
            if raw_cookie:
                jar = cookies.SimpleCookie()
                try:
                    jar.load(raw_cookie)
                    morsel = jar.get("arsenal_session")
                    if morsel is not None and hmac.compare_digest(morsel.value, auth_token):
                        return True, False
                except cookies.CookieError:
                    pass
            return False, False

        def _send_security_headers(self, set_cookie: bool = False) -> None:
            self.send_header("Cache-Control", "no-store, max-age=0")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            if set_cookie:
                self.send_header("Set-Cookie", f"arsenal_session={auth_token}; HttpOnly; SameSite=Strict; Path=/")

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)
            ok, from_query = self._check_auth(query)
            if not ok:
                body = b"403 Forbidden: valid ?token=... required for PaperArsenal loopback bridge.\n"
                self.send_response(403)
                self._send_security_headers(set_cookie=False)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            req_lang = (query.get("lang") or [default_lang])[0]
            if parsed.path in {"/", "/index.html"}:
                body = _render_live_web_app_html(initial_lang=req_lang).encode("utf-8")
                self.send_response(200)
                self._send_security_headers(set_cookie=from_query)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            if parsed.path == "/api/state":
                snap = build_dashboard_snapshot(ledger, home_dir, scratch_dir, lang=req_lang)
                body = json.dumps(snap, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self._send_security_headers(set_cookie=False)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            if parsed.path == "/healthz":
                body = b'{"ok":true}'
                self.send_response(200)
                self._send_security_headers(set_cookie=False)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            body = b"404 Not Found\n"
            self.send_response(404)
            self._send_security_headers(set_cookie=False)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    try:
        httpd = ThreadingHTTPServer((clean_host, preferred_port), _ArsenalDashboardHandler)
    except OSError:
        if port not in {None, 0}:
            raise
        httpd = ThreadingHTTPServer((clean_host, 0), _ArsenalDashboardHandler)

    bound_port = int(httpd.server_address[1])
    display_host = "127.0.0.1" if clean_host in {"127.0.0.1", "localhost"} else clean_host
    url_with_token = f"http://{display_host}:{bound_port}/?token={auth_token}"
    return httpd, url_with_token, auth_token


def format_serve_banner(url_with_token: str, host: str, port: int, lang: str = "en") -> str:
    """Format the SSH-friendly startup banner with VS Code Remote-SSH & `ssh -L` instructions."""
    user = os.environ.get("USER") or os.environ.get("USERNAME") or "<user>"
    hostname = socket.gethostname() or "<cluster-login-node>"
    if lang == "zh":
        lines = [
            f"=== PaperArsenal v{__version__} · Token 保护实时网页总控台 ===",
            "  本地浏览器 / VS Code & Cursor Remote-SSH 自动转发链接:",
            f"    {url_with_token}",
            "",
            "  普通 SSH 终端端口转发（在本机运行）:",
            f"    ssh -N -L {port}:127.0.0.1:{port} {user}@{hostname}",
            f"    随后打开: {url_with_token}",
            "",
            f"  安全隔离: 仅绑定 `{host}:{port}` + 192 位随机 Token（与同登录节点其他用户完全隔离）。按 Ctrl+C 停止。",
        ]
        return "\n".join(lines)
    lines = [
        f"=== PaperArsenal v{__version__} · Token-Protected Live Web Bridge ===",
        "  Local / VS Code & Cursor Remote-SSH URL (1-click auto-forwarded):",
        f"    {url_with_token}",
        "",
        "  Plain SSH Terminal Tunnel (run on your laptop if not using VS Code SSH):",
        f"    ssh -N -L {port}:127.0.0.1:{port} {user}@{hostname}",
        f"    Then open: {url_with_token}",
        "",
        f"  Security: bound to `{host}:{port}` + 192-bit session token (isolated from other HPC login-node users).",
        "  Press Ctrl+C to stop.",
    ]
    return "\n".join(lines)


def run_arsenal_serve(
    ledger: FoundryLedger,
    home_dir: Path,
    scratch_dir: Path,
    host: str = "127.0.0.1",
    port: int | None = None,
    allow_lan: bool = False,
    open_browser: bool = False,
    lang: str = "",
) -> int:
    """Run the foreground `arsenal serve` HTTP dashboard loop until interrupted."""
    ui_lang = resolve_ui_lang(lang, home_dir=home_dir)
    httpd, url, _tok = create_dashboard_http_server(
        ledger,
        home_dir=home_dir,
        scratch_dir=scratch_dir,
        host=host,
        port=port,
        allow_lan=allow_lan,
        lang=ui_lang,
    )
    bound_port = int(httpd.server_address[1])
    print(format_serve_banner(url, host=host, port=bound_port, lang=ui_lang), flush=True)
    if open_browser and not (os.environ.get("SSH_CONNECTION") or os.environ.get("SSH_TTY")):
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0
