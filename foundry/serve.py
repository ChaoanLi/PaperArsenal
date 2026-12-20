"""Token-protected loopback HTTP live dashboard (`arsenal serve`) for SSH & local browsers.

Security design for multi-user HPC login nodes (e.g., Slurm clusters like VISION):
- Binds strictly to `127.0.0.1` by default (refuses `0.0.0.0` unless `--allow-lan` is explicitly set).
- Requires a 192-bit cryptographic random `?token=...` (or session cookie / Bearer header) on every
  request so other users logged into the same shared HPC login node cannot inspect `127.0.0.1:<port>`.
- Derives a stable per-user default port (`8700 + crc32(username) % 250`) with automatic OS free-port
  fallback so multiple researchers on one login node never collide on port `8000` / `8765`.
- Works seamlessly with VS Code / Cursor Remote-SSH automatic port forwarding or a single `ssh -N -L`.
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

from foundry import __version__
from foundry.ledger.store import FoundryLedger
from foundry.tui import build_dashboard_snapshot


_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def compute_default_user_port(username: str = "") -> int:
    """Compute a deterministic per-user preferred port in `[8700, 8949]` to avoid HPC login-node collisions."""
    user = username or os.environ.get("USER") or os.environ.get("USERNAME") or getpass.getuser() or "arsenal"
    return 8700 + (zlib.crc32(user.encode("utf-8")) % 250)


def _render_live_web_app_html() -> str:
    """Return the self-contained HTML5/CSS/JS live PaperArsenal Web Command Center."""
    return """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>PaperArsenal · Live Research & Integrity Command Center</title>
<style>
  :root {
    --bg: #0c1322;
    --panel: #121c31;
    --panel-alt: #17233d;
    --border: #263659;
    --text: #eef2f8;
    --muted: #9aa8c2;
    --oxblood: #b82935;
    --oxblood-soft: rgba(184, 41, 53, 0.18);
    --brass: #d4ab4c;
    --green: #33c481;
    --red: #f0626d;
    --cyan: #57c1e8;
    --mono: "JetBrains Mono", "Cascadia Code", "SFMono-Regular", Consolas, monospace;
    --sans: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  }
  [data-theme="light"] {
    --bg: #faf8f3;
    --panel: #ffffff;
    --panel-alt: #f3efe6;
    --border: #dcd5c7;
    --text: #101c32;
    --muted: #5a667d;
    --oxblood: #8e1b24;
    --oxblood-soft: rgba(142, 27, 36, 0.10);
    --brass: #9a7420;
    --green: #167c4c;
    --red: #c42b36;
    --cyan: #0b6e99;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font-family: var(--sans);
    line-height: 1.5;
  }
  header {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 14px 22px;
    background: var(--panel);
    border-bottom: 2px solid var(--oxblood);
  }
  .brand {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .brand-shield {
    width: 30px;
    height: 34px;
    background: var(--oxblood);
    clip-path: polygon(50% 0%, 100% 18%, 100% 72%, 50% 100%, 0% 72%, 0% 18%);
    display: grid;
    place-items: center;
    color: #fff;
    font-weight: 800;
    font-family: Georgia, serif;
    font-size: 15px;
  }
  .brand h1 {
    margin: 0;
    font-size: 18px;
    letter-spacing: 0.04em;
    font-family: Georgia, "Times New Roman", serif;
  }
  .brand span {
    font-size: 12px;
    color: var(--muted);
    font-family: var(--mono);
  }
  .meta-pills {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px;
    font-size: 12px;
    font-family: var(--mono);
  }
  .pill {
    padding: 4px 10px;
    border-radius: 999px;
    background: var(--panel-alt);
    border: 1px solid var(--border);
  }
  .btn {
    cursor: pointer;
    padding: 5px 12px;
    border-radius: 6px;
    border: 1px solid var(--border);
    background: var(--panel-alt);
    color: var(--text);
    font-size: 12px;
    font-family: var(--mono);
  }
  .layout {
    display: grid;
    grid-template-columns: 290px 1fr;
    min-height: calc(100vh - 66px);
  }
  @media (max-width: 880px) {
    .layout { grid-template-columns: 1fr; }
  }
  aside {
    border-right: 1px solid var(--border);
    background: var(--panel);
    padding: 16px;
  }
  aside h2 {
    margin: 0 0 12px;
    font-size: 12px;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: var(--muted);
  }
  .proj-card {
    padding: 11px 12px;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: var(--panel-alt);
    margin-bottom: 10px;
    cursor: pointer;
    transition: border-color 0.15s;
  }
  .proj-card.active {
    border-color: var(--oxblood);
    background: var(--oxblood-soft);
  }
  .proj-title {
    font-weight: 700;
    font-size: 14px;
    display: flex;
    justify-content: space-between;
    gap: 6px;
  }
  .proj-sub {
    font-size: 12px;
    color: var(--muted);
    font-family: var(--mono);
    margin-top: 4px;
  }
  main {
    padding: 18px 24px;
    overflow-x: auto;
  }
  .tabs {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-bottom: 18px;
    border-bottom: 1px solid var(--border);
    padding-bottom: 10px;
  }
  .tab {
    padding: 7px 14px;
    border-radius: 6px;
    border: 1px solid var(--border);
    background: var(--panel);
    color: var(--muted);
    cursor: pointer;
    font-size: 13px;
    font-weight: 600;
  }
  .tab.active {
    background: var(--oxblood);
    border-color: var(--oxblood);
    color: #ffffff;
  }
  .card {
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 16px;
    margin-bottom: 16px;
  }
  table {
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
  }
  th, td {
    text-align: left;
    padding: 8px 10px;
    border-bottom: 1px solid var(--border);
  }
  th {
    color: var(--muted);
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.06em;
  }
  .st-pass { color: var(--green); font-weight: 700; font-family: var(--mono); }
  .st-warn { color: var(--brass); font-weight: 700; font-family: var(--mono); }
  .st-fail { color: var(--red); font-weight: 700; font-family: var(--mono); }
  pre.diff-box {
    margin: 0;
    padding: 14px;
    border-radius: 8px;
    background: var(--panel-alt);
    font-family: var(--mono);
    font-size: 12px;
    overflow-x: auto;
    line-height: 1.45;
  }
  .diff-add { color: var(--green); }
  .diff-del { color: var(--red); }
  .diff-hunk { color: var(--cyan); font-weight: 600; }
</style>
</head>
<body>
<header>
  <div class="brand">
    <div class="brand-shield">A</div>
    <div>
      <h1>PAPERARSENAL</h1>
      <span id="hdr-sub">Autonomous Research, Scientific Evidence, Narrative &amp; Audit Loop</span>
    </div>
  </div>
  <div class="meta-pills">
    <span class="pill" id="pill-daemon">Daemon: ...</span>
    <span class="pill" id="pill-agents">Agents: ...</span>
    <span class="pill" id="pill-chain">Ledger: ...</span>
    <button class="btn" id="btn-theme" type="button">Light / Dark</button>
  </div>
</header>
<div class="layout">
  <aside>
    <h2>Active Research Portfolio</h2>
    <div id="proj-list"></div>
  </aside>
  <main>
    <div class="tabs" id="tab-bar">
      <button class="tab active" data-tab="1">[1] Overview &amp; 10-Point Gates</button>
      <button class="tab" data-tab="2">[2] Autoresearch Trajectory</button>
      <button class="tab" data-tab="3">[3] ARIS Reviews (W1..Wk)</button>
      <button class="tab" data-tab="4">[4] Live Diff (v0 &rarr; incumbent)</button>
      <button class="tab" data-tab="5">[5] Compute &amp; Slurm</button>
    </div>
    <div id="pane-content"></div>
  </main>
</div>
<script>
(function() {
  let state = null;
  let selectedIdx = 0;
  let activeTab = 1;
  const params = new URLSearchParams(window.location.search);
  const token = params.get("token") || "";

  document.getElementById("btn-theme").addEventListener("click", () => {
    const cur = document.documentElement.getAttribute("data-theme");
    document.documentElement.setAttribute("data-theme", cur === "light" ? "dark" : "light");
  });

  document.getElementById("tab-bar").addEventListener("click", (ev) => {
    const btn = ev.target.closest(".tab");
    if (!btn) return;
    activeTab = Number(btn.dataset.tab || 1);
    document.querySelectorAll(".tab").forEach(b => b.classList.toggle("active", Number(b.dataset.tab) === activeTab));
    render();
  });

  function esc(s) {
    return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }

  function statusClass(st) {
    const u = String(st || "").toUpperCase();
    if (["PASS", "DRAFTED", "SKIPPED_BY_SCOPE", "KEEP", "SEED", "RESOLVED", "FIXED"].includes(u)) return "st-pass";
    if (["BLOCKED", "FAIL", "HOLD", "CRASH"].includes(u)) return "st-fail";
    return "st-warn";
  }

  function renderChart(scores) {
    if (!scores || !scores.length) return "<p style='color:var(--muted)'>No score trajectory recorded yet.</p>";
    const w = 560, h = 110, pad = 18;
    const lo = Math.min(...scores), hi = Math.max(...scores);
    const span = (hi - lo) < 1e-6 ? 1 : (hi - lo);
    const pts = scores.map((v, i) => {
      const x = pad + (scores.length === 1 ? (w - 2 * pad) / 2 : (i / (scores.length - 1)) * (w - 2 * pad));
      const y = h - pad - ((v - lo) / span) * (h - 2 * pad);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    }).join(" ");
    return `<svg viewBox="0 0 ${w} ${h}" style="width:100%;max-width:${w}px;height:${h}px;background:var(--panel-alt);border-radius:8px;border:1px solid var(--border)">
      <polyline fill="none" stroke="var(--oxblood)" stroke-width="2.5" points="${pts}" />
    </svg>`;
  }

  function render() {
    if (!state) return;
    const d = state.daemon || {};
    document.getElementById("pill-daemon").textContent = d.daemon_running
      ? `Daemon: RUNNING (cycle ${d.cycle}/${d.max_cycles})`
      : "Daemon: STANDBY";
    const ag = (state.agents && state.agents.ready && state.agents.ready.length) ? state.agents.ready.join(", ") : "deterministic";
    document.getElementById("pill-agents").textContent = `Agents: ${ag}`;
    document.getElementById("pill-chain").textContent = state.chain_integrity_ok ? "Ledger: SHA-256 OK" : "Ledger: ALERT";
    document.getElementById("hdr-sub").textContent = `v${state.version} · Updated ${state.generated_at_utc}`;

    const projs = state.projects || [];
    const listEl = document.getElementById("proj-list");
    if (!projs.length) {
      listEl.innerHTML = "<div class='proj-sub'>0 projects registered.</div>";
      document.getElementById("pane-content").innerHTML =
        "<div class='card'><h3>No Registered Projects Yet</h3><p>Run <code>arsenal align --dir &lt;workspace&gt;</code> or drop the PaperArsenal GitHub link to your AI agent.</p></div>";
      return;
    }
    if (selectedIdx >= projs.length) selectedIdx = 0;
    listEl.innerHTML = projs.map((p, idx) => `
      <div class="proj-card ${idx === selectedIdx ? 'active' : ''}" data-idx="${idx}">
        <div class="proj-title"><span>${esc(p.project_id)}</span><span>${p.passed_gates}/${p.total_gates}</span></div>
        <div class="proj-sub">${esc(p.target_venue)} · ${esc(p.work_state)} · +${p.promotions_count}</div>
      </div>
    `).join("");
    listEl.querySelectorAll(".proj-card").forEach(el => {
      el.addEventListener("click", () => { selectedIdx = Number(el.dataset.idx || 0); render(); });
    });

    const p = projs[selectedIdx];
    const pane = document.getElementById("pane-content");
    const summaryBar = `<div class="card">
      <strong>${esc(p.title)}</strong> <span style="color:var(--muted);font-family:var(--mono)">(${esc(p.target_venue)} · tier=${esc(p.autonomy_tier)} · scope=${esc(p.scope)} · v0_sha256=${esc(p.original_sha256 || 'LOCKED')})</span>
      <div style="margin-top:6px;font-size:13px;color:var(--muted)">Workspace: <code>${esc(p.workspace_dir)}</code> | Epoch: <code>${esc(p.latest_epoch_id)}</code></div>
    </div>`;

    if (activeTab === 1) {
      const rows = (p.checklist || []).map(c => `
        <tr>
          <td style="font-family:var(--mono)">${esc(c.item_id)}</td>
          <td>${esc(c.label_en)} <span style="color:var(--muted)">(${esc(c.label_zh)})</span></td>
          <td class="${statusClass(c.status)}">${esc(c.status)}</td>
          <td>${esc(c.summary || '-')}</td>
        </tr>`).join("");
      pane.innerHTML = summaryBar + `<div class="card"><h3>10-Point Anti-Amnesia Integrity Checklist</h3><table><thead><tr><th>Gate</th><th>Dimension</th><th>Status</th><th>Evidence Summary</th></tr></thead><tbody>${rows}</tbody></table></div>`;
    } else if (activeTab === 2) {
      const tsv = (p.results_tsv || []).map(r => `
        <tr>
          <td style="font-family:var(--mono)">${esc(r.commit)}</td>
          <td style="font-family:var(--mono)">${esc(r.epoch_id)}</td>
          <td>${esc(r.action_type)}</td>
          <td>${esc(r.must_fix_count)}</td>
          <td>${esc(r.review_score)}</td>
          <td class="${statusClass(r.status)}">${esc(r.status)}</td>
          <td>${esc(r.description)}</td>
        </tr>`).join("");
      pane.innerHTML = summaryBar + `<div class="card"><h3>Autoresearch Score Trajectory (keep=${p.keep_count}, discard=${p.discard_count})</h3>${renderChart(p.score_history || [])}</div>` +
        `<div class="card"><h3>Git Trial Ledger (<code>results.tsv</code>)</h3><table><thead><tr><th>Commit</th><th>Epoch</th><th>Action</th><th>Must-Fix</th><th>Score</th><th>Decision</th><th>Description</th></tr></thead><tbody>${tsv || '<tr><td colspan="7">No trials recorded yet.</td></tr>'}</tbody></table></div>`;
    } else if (activeTab === 3) {
      const rev = p.review_state || {};
      const wks = (rev.weaknesses || []).map(w => `
        <tr>
          <td style="font-family:var(--mono)">${esc(w.id)}</td>
          <td>${esc(w.severity || 'major')}</td>
          <td class="${statusClass(w.status)}">${esc(w.status || 'OPEN')}</td>
          <td>${esc(w.summary || w.description || '')}</td>
        </tr>`).join("");
      pane.innerHTML = summaryBar + `<div class="card"><h3>ARIS Cross-Model Review Loop (Round ${esc(rev.round || 0)})</h3><table><thead><tr><th>ID</th><th>Severity</th><th>Status</th><th>Referee Critique</th></tr></thead><tbody>${wks || '<tr><td colspan="4">No active W1..Wk weaknesses tracked yet.</td></tr>'}</tbody></table></div>`;
    } else if (activeTab === 4) {
      const raw = p.live_diff || "";
      const htmlDiff = raw ? raw.split("\\n").map(ln => {
        if (ln.startsWith("+") && !ln.startsWith("+++")) return `<div class="diff-add">${esc(ln)}</div>`;
        if (ln.startsWith("-") && !ln.startsWith("---")) return `<div class="diff-del">${esc(ln)}</div>`;
        if (ln.startsWith("@@")) return `<div class="diff-hunk">${esc(ln)}</div>`;
        return `<div>${esc(ln)}</div>`;
      }).join("") : "No candidate diff vs. v0 baseline yet (original manuscript files remain 100% untouched).";
      pane.innerHTML = summaryBar + `<div class="card"><h3>Unified Candidate Diff (<code>v0 &rarr; incumbent</code>)</h3><pre class="diff-box">${htmlDiff}</pre></div>`;
    } else {
      const sq = ((state.compute && state.compute.live_squeue) || []).map(j =>
        `<tr><td>${esc(j.job_id)}</td><td>${esc(j.name)}</td><td>${esc(j.state)}</td><td>${esc(j.elapsed)}</td><td>${esc(j.partition)}</td></tr>`
      ).join("");
      pane.innerHTML = summaryBar + `<div class="card"><h3>Compute &amp; Slurm Queue</h3><p>Agent Calls Used: <strong>${p.agent_calls_used}</strong> | Reserved GPU-Hours: <strong>${Number(p.gpu_hours_reserved || 0).toFixed(2)}</strong></p><table><thead><tr><th>Job ID</th><th>Name</th><th>State</th><th>Elapsed</th><th>Partition</th></tr></thead><tbody>${sq || '<tr><td colspan="5">Zero active Slurm jobs in squeue.</td></tr>'}</tbody></table></div>`;
    }
  }

  async function poll() {
    try {
      const q = token ? `?token=${encodeURIComponent(token)}` : "";
      const res = await fetch(`/api/state${q}`, { credentials: "same-origin" });
      if (res.ok) {
        state = await res.json();
        render();
      }
    } catch (_e) {}
  }

  poll();
  setInterval(poll, 3000);
})();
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

    preferred_port = compute_default_user_port() if port is None else int(port)

    class _ArsenalDashboardHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return  # Suppress noisy per-poll access logs containing URL query strings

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

            if parsed.path in {"/", "/index.html"}:
                body = _render_live_web_app_html().encode("utf-8")
                self.send_response(200)
                self._send_security_headers(set_cookie=from_query)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            if parsed.path == "/api/state":
                snap = build_dashboard_snapshot(ledger, home_dir, scratch_dir)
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


def format_serve_banner(url_with_token: str, host: str, port: int) -> str:
    """Format the SSH-friendly startup banner with VS Code Remote-SSH & `ssh -L` instructions."""
    user = os.environ.get("USER") or os.environ.get("USERNAME") or "<user>"
    hostname = socket.gethostname() or "<cluster-login-node>"
    lines = [
        f"=== PaperArsenal v{__version__} · Token-Protected Live Web Bridge ===",
        f"  Local / VS Code & Cursor Remote-SSH URL (1-click auto-forwarded):",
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
) -> int:
    """Run the foreground `arsenal serve` HTTP dashboard loop until interrupted."""
    httpd, url, _tok = create_dashboard_http_server(
        ledger,
        home_dir=home_dir,
        scratch_dir=scratch_dir,
        host=host,
        port=port,
        allow_lan=allow_lan,
    )
    bound_port = int(httpd.server_address[1])
    print(format_serve_banner(url, host=host, port=bound_port), flush=True)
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
