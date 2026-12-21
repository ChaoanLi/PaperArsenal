"""CSP-hardened Interactive HTML Positioning Dashboard and aw.review/1 Workbench Exporter."""
from __future__ import annotations

import datetime as dt
import hashlib
import json


def safe_json_embed(obj: object) -> str:
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return (
        raw.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def export_bottlenecks_to_workbench(positioning: dict) -> dict:
    """Export bottlenecks and flagged vetoes into Repo 1's aw.review/1 JSON contract."""
    cohort = positioning.get("cohort") or {}
    cand_path = cohort.get("candidate_path") or "main.tex"
    standing = positioning.get("standing") or {}
    vetoes = positioning.get("veto_flags") or []
    proposals: list[dict] = []

    for vf in vetoes:
        if vf.get("status") != "flagged":
            continue
        proposals.append(
            {
                "id": f"PA-{vf['flag_id']}",
                "revision": 1,
                "category": "structure" if "PAGE" in vf["flag_id"] else "evidence_claims",
                "severity": "blocker" if vf.get("severity") == "high" else "major",
                "kind": "triage",
                "title": f"[{cohort.get('venue_code')}] Editorial Screening Flag: {vf['flag_id']}",
                "why": vf["detail"],
                "evidence_basis": f"peer-anchor deterministic Venue Taste Card ({cohort.get('venue_name')})",
                "consequences": ["Resolve before submission to reduce desk-reject / panel-triage risk."],
                "edits": [],
            }
        )

    for idx, bn in enumerate(standing.get("bottlenecks") or [], start=1):
        proposals.append(
            {
                "id": f"PA-BN-{idx:02d}",
                "revision": 1,
                "category": "evidence_claims",
                "severity": "major" if bn.get("impact_weight", 0) >= 1.0 else "minor",
                "kind": "triage",
                "title": f"Peer Duel Bottleneck vs. {str(bn.get('against_peer', 'Matched Peer'))[:55]}",
                "why": bn.get("objection", ""),
                "evidence_basis": f"Evidence-bound defense check: {bn.get('defense_gap', 'UNRESOLVED')}",
                "consequences": [f"Counterfactual flip action: {bn.get('counterfactual_fix', '')}"],
                "edits": [],
            }
        )

    raw_sha = str(cohort.get("candidate_sha256") or "")
    cand_sha = raw_sha if (len(raw_sha) == 64 and all(c in "0123456789abcdef" for c in raw_sha)) else "0" * 64
    cand_basename = str(cand_path).replace("\\", "/").split("/")[-1] or "main.tex"
    return {
        "schema_version": "aw.review/1",
        "review_id": f"pa-{cohort.get('venue_code', 'venue').lower()}-triage",
        "project_id": cohort.get("candidate_title", "manuscript"),
        "title": f"Peer-Anchor Bottlenecks for {cohort.get('venue_name', 'Target Venue')}",
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "mode": "draft_review",
        "sources": [{"path": cand_basename, "sha256": cand_sha, "eol": "lf"}],
        "comments": [],
        "proposals": proposals,
    }


def render_markdown_report(positioning: dict) -> str:
    cohort = positioning.get("cohort") or {}
    tc = positioning.get("taste_card") or {}
    vetoes = positioning.get("veto_flags") or []
    st = positioning.get("standing") or {}
    tier = st.get("tier_mode", cohort.get("tier_mode", "A"))

    lines = [
        f"# Peer-Anchor Positioning Report — {cohort.get('venue_name')} (`{cohort.get('venue_code')}`)",
        "",
        f"- **Candidate**: `{cohort.get('candidate_title')}`",
        f"- **Inference Tier**: **Tier {tier}** (`K = {cohort.get('selected_k')}` selected peers, window `{cohort.get('year_window')}`)",
        f"- **Positioning Band**: **{st.get('positioning_band', 'Descriptive Taste Card Only')}**",
        "",
    ]
    if tier in {"A", "C"} and st.get("scientific_value"):
        sv = st["scientific_value"]
        ec = st["evidence_credibility"]
        ov = st["composite_standing"]
        lines.extend(
            [
                "## 1. Blind Peer-Anchored Standing",
                "",
                "| Dimension | Peer Win Fraction | Equiv. Wins | 90% Jeffreys Interval | Permutation Spread |",
                "| :--- | ---: | ---: | :---: | ---: |",
                f"| **Scientific Value ($V$)** | `{sv['peer_win_fraction']:.3f}` | `{sv['equiv_wins']}` | `[{sv['jeffreys_90_ci'][0]:.3f}, {sv['jeffreys_90_ci'][1]:.3f}]` | `{sv['permutation_spread']:.3f}` |",
                f"| **Evidence Credibility ($H$)** | `{ec['peer_win_fraction']:.3f}` | `{ec['equiv_wins']}` | `[{ec['jeffreys_90_ci'][0]:.3f}, {ec['jeffreys_90_ci'][1]:.3f}]` | `{ec['permutation_spread']:.3f}` |",
                f"| **Composite Standing ($V \\times H$)** | `{ov['peer_win_fraction']:.3f}` | — | `[{ov['jeffreys_90_ci'][0]:.3f}, {ov['jeffreys_90_ci'][1]:.3f}]` | — |",
                "",
            ]
        )
        for judge in st.get("judge_harshness", []):
            lines.append(
                f"- **{judge['model']}** gave accepted peers a median of {judge['peer_median']:g} "
                f"(IQR {judge['peer_iqr']:g}) and rejected {judge['peer_reject_fraction']:.1%}. "
                f"Draft score {judge['candidate_score']:g}, empirical percentile {judge['candidate_percentile']:.1f}.\n"
            )
        if st.get("safe_toy_warning"):
            lines.append("> **Safe-Toy Warning**: High execution credibility paired with low scientific value relative to matched peers. Adding more routine tables is unlikely to raise competitiveness without sharpening the core scientific contribution.\n")
        if tier == "C" and st.get("calibrated_conference_probability"):
            cp = st["calibrated_conference_probability"]
            lines.append(
                f"- **Illustrative ICLR P(Accept) estimate** `{cp['p_accept']:.1%}` "
                f"(assumed prior `{cp['venue_base_rate']:.1%}`, no validation data supplied).\n"
            )
        else:
            lines.append(
                f"Standing is relative to the selected peers at `{cohort.get('venue_code')}`. "
                "It does not measure the probability of acceptance or funding.\n"
            )

    lines.extend(
        [
            "## 2. Deterministic Venue Taste Card & Veto Checks",
            "",
            f"- **Assumed prior**: `{tc.get('historical_base_rate')}` ({tc.get('historical_base_rate_source')})",
            f"- **Peer Real-Data Prevalence**: `{tc.get('peer_real_data_prevalence')}` | **Peer Theory Prevalence**: `{tc.get('peer_theory_prevalence')}` | **Candidate Scope Cohesion Percentile**: `{tc.get('candidate_scope_alignment_percentile')}%`",
            "",
        ]
    )
    for vf in vetoes:
        badge = "FLAGGED" if vf["status"] == "flagged" else "CLEAR"
        lines.append(f"- **[{badge}] `{vf['flag_id']}`**: {vf['detail']}")

    bns = st.get("bottlenecks") or []
    if bns:
        lines.extend(["", "## 3. Highest-Leverage Revision Bottlenecks", ""])
        for b in bns:
            lines.append(f"1. **`{b['bottleneck_id']}`** (vs. *{b['against_peer']}*): {b['objection']}  \n   *Counterfactual flip action*: {b['counterfactual_fix']}")

    return "\n".join(lines) + "\n"


DASHBOARD_HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:;">
<title>__DASH_TITLE__</title>
<style>
:root {
  --bg: #f6f7fb;
  --panel: #ffffff;
  --ink: #161822;
  --muted: #5b6073;
  --border: #dcdfec;
  --accent: #2e3a8c;
  --accent-soft: #e8ebfa;
  --ok-bg: #e3f5ea;
  --ok-ink: #135c33;
  --warn-bg: #fef3de;
  --warn-ink: #824f08;
  --err-bg: #fde8e8;
  --err-ink: #8e1d1d;
  --code-bg: #eef0f7;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #11131c;
    --panel: #191c29;
    --ink: #eceef6;
    --muted: #9da3b8;
    --border: #2c3147;
    --accent: #7485ff;
    --accent-soft: #22294a;
    --ok-bg: #163624;
    --ok-ink: #97e6b7;
    --warn-bg: #362811;
    --warn-ink: #f4cb80;
    --err-bg: #3a1b1b;
    --err-ink: #f7a6a6;
    --code-bg: #232738;
  }
}
* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  background: var(--bg);
  color: var(--ink);
  line-height: 1.55;
}
header {
  background: var(--panel);
  border-bottom: 1px solid var(--border);
  padding: 18px 28px;
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  justify-content: space-between;
  align-items: center;
}
.title { font-size: 1.25rem; font-weight: 700; }
.meta { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.8rem; color: var(--muted); }
button {
  cursor: pointer;
  background: var(--accent);
  color: #fff;
  border: none;
  border-radius: 8px;
  padding: 8px 14px;
  font-weight: 600;
  font-size: 0.85rem;
}
.wrap { max-width: 1240px; margin: 0 auto; padding: 24px 28px 64px; }
.grid-2 { display: grid; grid-template-columns: 1.15fr 0.85fr; gap: 20px; margin-bottom: 20px; }
@media (max-width: 900px) { .grid-2 { grid-template-columns: 1fr; } }
.card {
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 20px 22px;
  margin-bottom: 20px;
}
.card h2 { margin: 0 0 12px; font-size: 1.02rem; letter-spacing: -0.01em; }
.band-pill {
  display: inline-block;
  padding: 5px 12px;
  border-radius: 99px;
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 700;
  font-size: 0.86rem;
  margin-bottom: 12px;
}
.meter-row { margin: 14px 0; }
.meter-lbl { display: flex; justify-content: space-between; font-size: 0.88rem; font-weight: 600; margin-bottom: 5px; }
.meter-track {
  position: relative;
  height: 14px;
  background: var(--code-bg);
  border-radius: 99px;
  overflow: hidden;
}
.meter-ci {
  position: absolute;
  top: 2px;
  bottom: 2px;
  background: var(--accent-soft);
  border: 1px solid var(--accent);
  border-radius: 99px;
}
.meter-dot {
  position: absolute;
  top: 0;
  bottom: 0;
  width: 6px;
  background: var(--accent);
  border-radius: 3px;
}
.honesty-box {
  background: var(--code-bg);
  border-left: 4px solid var(--accent);
  padding: 11px 14px;
  border-radius: 8px;
  font-size: 0.84rem;
  color: var(--muted);
  margin-top: 14px;
}
table { width: 100%; border-collapse: collapse; font-size: 0.88rem; }
th, td { text-align: left; padding: 9px 10px; border-bottom: 1px solid var(--border); }
th { color: var(--muted); font-size: 0.76rem; text-transform: uppercase; letter-spacing: 0.05em; }
.tag { font-size: 0.74rem; font-weight: 700; padding: 2px 8px; border-radius: 6px; text-transform: uppercase; }
.tag-ok { background: var(--ok-bg); color: var(--ok-ink); }
.tag-warn { background: var(--warn-bg); color: var(--warn-ink); }
.tag-err { background: var(--err-bg); color: var(--err-ink); }
.bn-item {
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 12px 14px;
  margin-bottom: 10px;
  background: var(--bg);
}
</style>
</head>
<body>
<script id="pa-positioning-data" type="application/json">__SAFE_POS_JSON__</script>
<header>
  <div>
    <div class="title" id="hdr-title"></div>
    <div class="meta" id="hdr-meta"></div>
  </div>
  <div>
    <button type="button" id="btn-export-wb">Export Bottlenecks for paper-workbench (.json)</button>
  </div>
</header>
<div class="wrap">
  <div class="grid-2">
    <section class="card" id="standing-card"></section>
    <section class="card" id="quadrant-card"></section>
  </div>
  <section class="card" id="veto-card"></section>
  <section class="card" id="bottleneck-card"></section>
  <section class="card" id="taste-card"></section>
  <section class="card" id="peers-card"></section>
</div>
<script>
(function() {
  "use strict";
  const POS = JSON.parse(document.getElementById("pa-positioning-data").textContent);
  const COHORT = POS.cohort || {};
  const ST = POS.standing || {};
  const TC = POS.taste_card || {};
  const VETOES = POS.veto_flags || [];

  function el(tag, cls, txt) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (txt !== undefined && txt !== null) n.textContent = String(txt);
    return n;
  }

  document.getElementById("hdr-title").textContent =
    "peer-anchor · " + (COHORT.venue_name || COHORT.venue_code || "Venue Positioning");
  document.getElementById("hdr-meta").textContent =
    "Candidate: " + (COHORT.candidate_title || "") +
    " · Tier " + (ST.tier_mode || COHORT.tier_mode || "A") +
    " · Matched Peers K=" + (COHORT.selected_k || 0) +
    " · Window " + ((COHORT.year_window || []).join("-"));

  // 1. Standing Card
  const sc = document.getElementById("standing-card");
  sc.appendChild(el("h2", "", "1. Blind Peer-Anchored Standing"));
  sc.appendChild(el("div", "band-pill", ST.positioning_band || "Descriptive Taste Card Only"));

  function addMeter(label, obj) {
    if (!obj) return;
    const row = el("div", "meter-row");
    const lbl = el("div", "meter-lbl");
    lbl.appendChild(el("span", "", label));
    const ci = obj.jeffreys_90_ci || [0, 1];
    lbl.appendChild(el("span", "meta", Math.round(obj.peer_win_fraction * 100) + "% win-share (90% CI " + Math.round(ci[0]*100) + "%–" + Math.round(ci[1]*100) + "%)"));
    row.appendChild(lbl);
    const tr = el("div", "meter-track");
    const ciBar = el("div", "meter-ci");
    ciBar.style.left = (ci[0] * 100) + "%";
    ciBar.style.width = Math.max(2, (ci[1] - ci[0]) * 100) + "%";
    tr.appendChild(ciBar);
    const dot = el("div", "meter-dot");
    dot.style.left = "calc(" + (obj.peer_win_fraction * 100) + "% - 3px)";
    tr.appendChild(dot);
    row.appendChild(tr);
    sc.appendChild(row);
  }

  addMeter("Scientific Value (V)", ST.scientific_value);
  addMeter("Evidence Credibility (H)", ST.evidence_credibility);
  addMeter("Composite standing", ST.composite_standing);
  for (const j of ST.judge_harshness || []) {
    sc.appendChild(el("div", "meta", j.model + " · accepted peer median " + j.peer_median +
      " (IQR " + j.peer_iqr + ") · rejected " + (100*j.peer_reject_fraction).toFixed(1) +
      "% · draft score " + j.candidate_score + " · empirical percentile " + j.candidate_percentile.toFixed(1)));
  }

  if (ST.calibrated_conference_probability) {
    const cp = ST.calibrated_conference_probability;
    const pBox = el("div", "honesty-box");
    pBox.textContent =
      "Illustrative ICLR P(Accept) estimate (unvalidated): " + (cp.p_accept * 100).toFixed(1) +
      "% (90% interval " + (cp.ci_90[0] * 100).toFixed(1) + "%–" + (cp.ci_90[1] * 100).toFixed(1) +
      "%, base rate " + (cp.venue_base_rate * 100).toFixed(1) + "%).";
    sc.appendChild(pBox);
  } else {
    sc.appendChild(el("div", "honesty-box",
      "What This Number Is (and Is Not): Win-share measures blind comparative standing against K=" +
      (COHORT.selected_k || 0) + " selected peers at " + (COHORT.venue_code || "this venue") +
      ". Because rejected journal/grant submissions are unobservable (f_0 non-identifiability), peer-anchor refuses to fabricate unvalidated point acceptance probabilities."));
  }

  // 2. 2D Value vs. Credibility SVG Quadrant
  const qc = document.getElementById("quadrant-card");
  qc.appendChild(el("h2", "", "2. Value (V) vs. Credibility (H) Map"));
  const svgNS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(svgNS, "svg");
  svg.setAttribute("viewBox", "0 0 300 230");
  svg.style.width = "100%";
  svg.style.maxHeight = "220px";

  function svgEl(name, attrs, text) {
    const n = document.createElementNS(svgNS, name);
    Object.keys(attrs).forEach(function(k) { n.setAttribute(k, attrs[k]); });
    if (text) n.textContent = text;
    return n;
  }
  svg.appendChild(svgEl("rect", { x: 40, y: 15, width: 240, height: 180, fill: "none", stroke: "#8b92a8", "stroke-width": "1.2" }));
  svg.appendChild(svgEl("line", { x1: 160, y1: 15, x2: 160, y2: 195, stroke: "#8b92a8", "stroke-dasharray": "4,4" }));
  svg.appendChild(svgEl("line", { x1: 40, y1: 105, x2: 280, y2: 105, stroke: "#8b92a8", "stroke-dasharray": "4,4" }));
  svg.appendChild(svgEl("text", { x: 160, y: 218, "text-anchor": "middle", "font-size": "11", fill: "#6b7280" }, "Evidence Credibility (H) →"));
  svg.appendChild(svgEl("text", { x: 14, y: 105, "text-anchor": "middle", "font-size": "11", fill: "#6b7280", transform: "rotate(-90 14 105)" }, "Scientific Value (V) →"));
  svg.appendChild(svgEl("text", { x: 220, y: 34, "text-anchor": "middle", "font-size": "10", fill: "#135c33" }, "Strong Contender"));
  svg.appendChild(svgEl("text", { x: 100, y: 34, "text-anchor": "middle", "font-size": "10", fill: "#824f08" }, "Bold / Under-Proved"));
  svg.appendChild(svgEl("text", { x: 220, y: 184, "text-anchor": "middle", "font-size": "10", fill: "#8e1d1d" }, "Polished Safe-Toy"));

  if (ST.scientific_value && ST.evidence_credibility) {
    const cx = 40 + (ST.evidence_credibility.peer_win_fraction * 240);
    const cy = 195 - (ST.scientific_value.peer_win_fraction * 180);
    svg.appendChild(svgEl("circle", { cx: cx, cy: cy, r: 7, fill: "#2e3a8c" }));
    svg.appendChild(svgEl("text", { x: Math.min(245, cx + 10), y: Math.max(28, cy - 6), "font-size": "11", "font-weight": "700", fill: "#2e3a8c" }, "Draft"));
  }
  qc.appendChild(svg);

  // 3. Editorial & Desk-Reject Veto Checks
  const vc = document.getElementById("veto-card");
  vc.appendChild(el("h2", "", "3. Editorial Screening & Desk-Reject Veto Checks"));
  const vTbl = el("table");
  const vHead = el("tr");
  ["Check", "Status", "Diagnostic Detail"].forEach(function(h) { vHead.appendChild(el("th", "", h)); });
  vTbl.appendChild(vHead);
  VETOES.forEach(function(v) {
    const tr = el("tr");
    tr.appendChild(el("td", "meta", v.flag_id));
    const tdS = el("td");
    tdS.appendChild(el("span", "tag " + (v.status === "flagged" ? "tag-err" : "tag-ok"), v.status));
    tr.appendChild(tdS);
    tr.appendChild(el("td", "", v.detail));
    vTbl.appendChild(tr);
  });
  vc.appendChild(vTbl);

  // 4. Counterfactual-Flip Bottlenecks
  const bc = document.getElementById("bottleneck-card");
  bc.appendChild(el("h2", "", "4. Highest-Leverage Revision Bottlenecks (Stage C Prosecutor / Defender Duels)"));
  const bns = ST.bottlenecks || [];
  if (!bns.length) {
    bc.appendChild(el("div", "meta", "No unresolved Stage C duel bottlenecks recorded (or run is in Taste-Card-only mode)."));
  } else {
    bns.forEach(function(b) {
      const box = el("div", "bn-item");
      box.appendChild(el("strong", "", b.bottleneck_id + " · vs. " + b.against_peer));
      box.appendChild(el("div", "", "Objection: " + b.objection));
      box.appendChild(el("div", "meta", "Defense check: " + (b.defense_gap || "UNRESOLVED")));
      box.appendChild(el("div", "", "Highest-leverage fix: " + b.counterfactual_fix));
      bc.appendChild(box);
    });
  }

  // 5. Venue Taste Card
  const tCard = document.getElementById("taste-card");
  tCard.appendChild(el("h2", "", "5. Deterministic Venue Taste Card"));
  const cf = TC.candidate_features || {};
  const tTbl = el("table");
  const tHdr = el("tr");
  ["Feature", "Matched Venue Cohort", "Your Draft"].forEach(function(h) { tHdr.appendChild(el("th", "", h)); });
  tTbl.appendChild(tHdr);
  const tRows = [
    ["Assumed prior", (TC.historical_base_rate ? Math.round(TC.historical_base_rate * 100) + "% (" + (TC.historical_base_rate_source || "") + ")" : "n/a"), "—"],
    ["Typical Main Pages (IQR)", (TC.typical_pages_iqr ? TC.typical_pages_iqr.join("–") + " pp" : "n/a"), (cf.estimated_main_pages || "n/a") + " pp est."],
    ["Real-Data / Benchmark Prevalence", (TC.peer_real_data_prevalence !== null && TC.peer_real_data_prevalence !== undefined ? Math.round(TC.peer_real_data_prevalence * 100) + "% of peers" : "n/a"), cf.has_real_data_signal ? "Detected" : "Not detected"],
    ["Formal Theory / Theorem Prevalence", (TC.peer_theory_prevalence !== null && TC.peer_theory_prevalence !== undefined ? Math.round(TC.peer_theory_prevalence * 100) + "% of peers" : "n/a"), (cf.theorem_family_count || 0) + " theorem-family envs"],
    ["Reproducibility / Code Mention", (TC.peer_repro_mention_prevalence !== null && TC.peer_repro_mention_prevalence !== undefined ? Math.round(TC.peer_repro_mention_prevalence * 100) + "% of peers" : "n/a"), cf.has_reproducibility_signal ? "Detected" : "Not detected"]
  ];
  tRows.forEach(function(r) {
    const tr = el("tr");
    tr.appendChild(el("td", "", r[0]));
    tr.appendChild(el("td", "", r[1]));
    tr.appendChild(el("td", "meta", r[2]));
    tTbl.appendChild(tr);
  });
  tCard.appendChild(tTbl);

  // 6. Matched Peers Table
  const pc = document.getElementById("peers-card");
  pc.appendChild(el("h2", "", "6. Matched Published / Funded Anchor Cohort"));
  const pTbl = el("table");
  const pHdr = el("tr");
  ["#", "Title", "Year", "Similarity", "Source / Pre-Revision Anchor"].forEach(function(h) { pHdr.appendChild(el("th", "", h)); });
  pTbl.appendChild(pHdr);
  (COHORT.peers || []).forEach(function(p, idx) {
    const tr = el("tr");
    tr.appendChild(el("td", "meta", String(idx + 1)));
    tr.appendChild(el("td", "", p.title || ""));
    tr.appendChild(el("td", "meta", String(p.year || "")));
    tr.appendChild(el("td", "meta", p.similarity_score !== undefined ? Number(p.similarity_score).toFixed(3) : ""));
    tr.appendChild(el("td", "meta", (p.source_api || "") + (p.arxiv_v1_pdf_url ? " · arXiv v1 available" : "")));
    pTbl.appendChild(tr);
  });
  pc.appendChild(pTbl);

  document.getElementById("btn-export-wb").addEventListener("click", function() {
    const wb = POS.workbench_export || {};
    const blob = new Blob([JSON.stringify(wb, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "bottlenecks.review.json";
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  });
})();
</script>
</body>
</html>
"""


def _sanitize_positioning_for_html(positioning: dict) -> dict:
    """Allowlist cohort & peer fields so raw full_text, abstracts, or host paths never leak into dashboard.html."""
    raw_coh = positioning.get("cohort") or {}
    allowed_peer_keys = (
        "id",
        "title",
        "year",
        "similarity_score",
        "source_api",
        "verified_status",
        "arxiv_v1_pdf_url",
        "oa_url",
        "doi",
    )
    clean_peers = [
        {k: p[k] for k in allowed_peer_keys if k in p}
        for p in (raw_coh.get("peers") or [])
        if isinstance(p, dict)
    ]
    cand_name = str(raw_coh.get("candidate_path") or "main.tex").replace("\\", "/").split("/")[-1]
    clean_coh = {
        "venue_code": raw_coh.get("venue_code"),
        "venue_name": raw_coh.get("venue_name"),
        "venue_kind": raw_coh.get("venue_kind"),
        "tier_mode": raw_coh.get("tier_mode"),
        "candidate_path": cand_name,
        "candidate_sha256": raw_coh.get("candidate_sha256", ""),
        "cohort_sha256": raw_coh.get("cohort_sha256", ""),
        "candidate_title": raw_coh.get("candidate_title"),
        "year_window": raw_coh.get("year_window"),
        "selected_k": raw_coh.get("selected_k"),
        "peers": clean_peers,
    }
    return {
        "schema_version": positioning.get("schema_version", "pa.positioning/1"),
        "tool_version": positioning.get("tool_version", "0.1.0"),
        "cohort": clean_coh,
        "taste_card": positioning.get("taste_card") or {},
        "veto_flags": positioning.get("veto_flags") or [],
        "standing": positioning.get("standing") or {},
        "workbench_export": export_bottlenecks_to_workbench(positioning),
    }


def build_dashboard_html(positioning: dict) -> str:
    enriched = _sanitize_positioning_for_html(positioning)
    cohort = enriched.get("cohort") or {}
    title = f"peer-anchor Positioning Dashboard — {cohort.get('venue_code', 'Venue')}"
    safe_title = title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    return DASHBOARD_HTML_TEMPLATE.replace("__DASH_TITLE__", safe_title).replace(
        "__SAFE_POS_JSON__", safe_json_embed(enriched)
    )


def validate_dashboard_html(html: str) -> list[str]:
    errs: list[str] = []
    if not html.lstrip().startswith("<!DOCTYPE html>"):
        errs.append("Missing <!DOCTYPE html>.")
    if 'http-equiv="Content-Security-Policy"' not in html:
        errs.append("Missing CSP meta header.")
    if "innerHTML" in html:
        errs.append("Forbidden innerHTML usage.")
    script_cnt = html.lower().count("<script")
    if script_cnt != 2:
        errs.append(f"Unexpected <script> tag count: expected 2, found {script_cnt}.")
    st_idx = html.find('<script id="pa-positioning-data" type="application/json">')
    if st_idx < 0:
        errs.append("Missing embedded JSON block.")
    else:
        en_idx = html.find("</script>", st_idx)
        blob = html[st_idx + len('<script id="pa-positioning-data" type="application/json">') : en_idx]
        if "<" in blob or ">" in blob:
            errs.append("Unescaped '<' or '>' in JSON payload.")
        parsed = json.loads(blob)
        for p in (parsed.get("cohort") or {}).get("peers") or []:
            if "full_text" in p or "comparison_text" in p or "local_path" in p:
                errs.append("Unredacted peer full_text or local_path leaked into dashboard HTML.")
    return errs
