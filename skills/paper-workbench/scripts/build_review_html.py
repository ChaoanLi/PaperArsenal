#!/usr/bin/env python3
"""Compile a review.json (aw.review/1) payload into a single-file interactive HTML workbench.

Security & Engineering Guarantees:
- Manuscripts and reviewer comments are treated as untrusted text: JSON is embedded inside
  <script id="aw-review-data" type="application/json"> with '<', '>', '&', U+2028, and U+2029
  escaped to Unicode sequences, and all DOM text is rendered via textContent (never innerHTML).
- Math atoms ($...$, \\[...\\], \\(...\\), \\begin{align}...\\end{align}) are kept intact during
  token diffing so partial TeX is never passed to KaTeX; KaTeX runs with trust:false and
  falls back automatically to clean raw LaTeX monospace rendering when offline.
- Auto-scans project source files to attach deterministic downstream repeat-number and
  cross-reference warnings to each proposal's consequences list.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import pathlib
import re
import sys

MATH_ATOM_RE = re.compile(
    r"\\begin\{(?:equation|align|alignat|gather|multline|flalign|eqnarray|displaymath)\*?\}.*?\\end\{(?:equation|align|alignat|gather|multline|flalign|eqnarray|displaymath)\*?\}"
    r"|\\\[.*?\\\]"
    r"|\$\$.*?\$\$"
    r"|\\\(.*?\\\)"
    r"|\$(?:\\\$|[^$\n])+\$",
    flags=re.S,
)
WORD_SPLIT_RE = re.compile(r"(\s+|[.,;:!?()\[\]{}])")
DECIMAL_FIND_RE = re.compile(r"(?<![A-Za-z0-9_\\])(?:\d+\.\d+|\d+%)(?![A-Za-z0-9_])")
LABEL_FIND_RE = re.compile(r"\\label\s*\{([^}]+)\}")
MACRO_PREAMBLE_RE = re.compile(
    r"\\(?:newcommand|renewcommand|providecommand|DeclareMathOperator)\*?\s*\{\s*(\\[A-Za-z@]+)\s*\}(?:\s*\[(\d+)\])?\s*\{([^{}\n]*(?:\{[^{}\n]*\}[^{}\n]*)*)\}"
)


def canonical_review_sha256(review_obj: dict) -> str:
    payload = json.dumps(review_obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def safe_json_for_html_script(obj: object) -> str:
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return (
        raw.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _tokenize_latex_preserving_math(text: str) -> list[dict]:
    """Split text into prose word/whitespace/punct tokens and intact math atoms."""
    tokens: list[dict] = []
    pos = 0
    for m in MATH_ATOM_RE.finditer(text):
        if m.start() > pos:
            prose_chunk = text[pos : m.start()]
            for part in WORD_SPLIT_RE.split(prose_chunk):
                if part:
                    tokens.append({"t": "p", "v": part})
        raw_math = m.group(0)
        is_disp = raw_math.startswith(("$$", "\\[", "\\begin"))
        tokens.append({"t": "d" if is_disp else "m", "v": raw_math})
        pos = m.end()
    if pos < len(text):
        for part in WORD_SPLIT_RE.split(text[pos:]):
            if part:
                tokens.append({"t": "p", "v": part})
    return tokens


def compute_structured_diff(original: str, replacement: str) -> dict:
    a_toks = _tokenize_latex_preserving_math(original)
    b_toks = _tokenize_latex_preserving_math(replacement)
    a_keys = [f"{x['t']}:{x['v']}" for x in a_toks]
    b_keys = [f"{x['t']}:{x['v']}" for x in b_toks]

    sm = difflib.SequenceMatcher(a=a_keys, b=b_keys, autojunk=False)
    left_ops: list[dict] = []
    right_ops: list[dict] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for tok in a_toks[i1:i2]:
                left_ops.append({"op": "eq", **tok})
            for tok in b_toks[j1:j2]:
                right_ops.append({"op": "eq", **tok})
        elif tag in ("delete", "replace"):
            for tok in a_toks[i1:i2]:
                left_ops.append({"op": "del", **tok})
            if tag == "replace":
                for tok in b_toks[j1:j2]:
                    right_ops.append({"op": "add", **tok})
        elif tag == "insert":
            for tok in b_toks[j1:j2]:
                right_ops.append({"op": "add", **tok})
    return {"left": left_ops, "right": right_ops}


def _scan_project_context(project_root: pathlib.Path | None) -> tuple[dict[str, str], dict[str, list[str]], dict[str, list[str]]]:
    """Extract simple zero-arg preamble macros and index repeat decimals & label references across project files."""
    macros: dict[str, str] = {}
    num_sites: dict[str, list[str]] = {}
    ref_sites: dict[str, list[str]] = {}
    if project_root is None or not project_root.is_dir():
        return macros, num_sites, ref_sites

    skip_dirs = {".git", "__pycache__", "node_modules", ".venv", "venv", "reviews", "revision"}
    for fp in sorted(project_root.rglob("*")):
        if not fp.is_file() or any(part in skip_dirs for part in fp.parts):
            continue
        if fp.suffix.lower() not in {".tex", ".ltx", ".md", ".qmd", ".rmd"}:
            continue
        rel = fp.relative_to(project_root).as_posix()
        txt = fp.read_text(encoding="utf-8", errors="ignore")
        for mm in MACRO_PREAMBLE_RE.finditer(txt):
            m_name, m_arity, m_body = mm.group(1), mm.group(2), mm.group(3).strip()
            if not m_arity or m_arity == "0":
                if "DeclareMathOperator" in mm.group(0):
                    macros[m_name] = f"\\operatorname{{{m_body}}}"
                else:
                    macros[m_name] = m_body
        for line_no, line in enumerate(txt.splitlines(), start=1):
            if line.lstrip().startswith("%"):
                continue
            loc = f"{rel}:{line_no}"
            for nm in DECIMAL_FIND_RE.findall(line):
                sites = num_sites.setdefault(nm, [])
                if len(sites) < 8 and loc not in sites:
                    sites.append(loc)
            for mr in re.finditer(r"\\(?:ref|eqref|cref|Cref|autoref)\*?\s*\{([^}]+)\}", line):
                for rk in mr.group(1).split(","):
                    r_clean = rk.strip()
                    if r_clean:
                        rs = ref_sites.setdefault(r_clean, [])
                        if len(rs) < 8 and loc not in rs:
                            rs.append(loc)
    return macros, num_sites, ref_sites


def enrich_review_for_ui(review_obj: dict, project_root: pathlib.Path | None = None) -> tuple[dict, str]:
    """Compute canonical digest BEFORE UI enrichment so decisions.json binds strictly to raw review.json!"""
    review_sha = canonical_review_sha256(review_obj)
    proj_macros, num_sites, ref_sites = _scan_project_context(project_root)

    merged_macros = dict(proj_macros)
    merged_macros.update(review_obj.get("macros") or {})

    ui_proposals: list[dict] = []
    for prop in review_obj.get("proposals", []):
        p_copy = json.loads(json.dumps(prop))
        auto_conseq = list(p_copy.get("consequences") or [])
        ui_edits: list[dict] = []
        for ed in p_copy.get("edits") or []:
            tgt = ed["anchor"]["target"]
            rep = ed["replacement"]
            ed_copy = dict(ed)
            ed_copy["diff"] = compute_structured_diff(tgt, rep)
            ui_edits.append(ed_copy)

            old_nums = set(DECIMAL_FIND_RE.findall(tgt)) - set(DECIMAL_FIND_RE.findall(rep))
            for onum in sorted(old_nums):
                other_locs = [lc for lc in num_sites.get(onum, []) if not lc.startswith(ed["path"] + ":")]
                if other_locs:
                    note = f"[Auto-Scan] Numeric literal {onum} also appears in {', '.join(other_locs[:4])}; check consistency."
                    if note not in auto_conseq:
                        auto_conseq.append(note)

            touched_labels = set(LABEL_FIND_RE.findall(tgt))
            for lbl in sorted(touched_labels):
                locs = ref_sites.get(lbl, [])
                if locs:
                    note = f"[Auto-Scan] Label '{lbl}' is referenced at {', '.join(locs[:4])}."
                    if note not in auto_conseq:
                        auto_conseq.append(note)

        p_copy["edits"] = ui_edits
        p_copy["consequences"] = auto_conseq
        ui_proposals.append(p_copy)

    ui_payload = {
        "schema_version": review_obj.get("schema_version", "aw.review/1"),
        "review_id": review_obj["review_id"],
        "review_sha256": review_sha,
        "project_id": review_obj.get("project_id", ""),
        "archive_id": review_obj.get("archive_id", ""),
        "title": review_obj.get("title", f"Manuscript Review Workbench — {review_obj['review_id']}"),
        "created_at": review_obj.get("created_at", ""),
        "mode": review_obj.get("mode", "draft_review"),
        "macros": merged_macros,
        "crosswalk": review_obj.get("crosswalk") or {},
        "sources": review_obj.get("sources", []),
        "comments": review_obj.get("comments", []),
        "proposals": ui_proposals,
    }
    return ui_payload, review_sha


HTML_SHELL = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline' https://cdn.jsdelivr.net; style-src 'unsafe-inline' https://cdn.jsdelivr.net; font-src https://cdn.jsdelivr.net data:; img-src data:;">
<title>__PAGE_TITLE__</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css" crossorigin="anonymous">
<script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js" crossorigin="anonymous"></script>
<style>
:root {
  --bg: #f7f6f2;
  --panel: #ffffff;
  --ink: #181816;
  --muted: #5a574f;
  --border: #dedbd2;
  --accent: #1f5c4b;
  --accent-soft: #e6f1ed;
  --del-bg: #fde8e8;
  --del-ink: #8a1c1c;
  --add-bg: #e3f5ea;
  --add-ink: #125430;
  --warn-bg: #fef4e2;
  --warn-ink: #7d4e07;
  --code-bg: #f1efe9;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #131514;
    --panel: #1c1f1e;
    --ink: #ecebe6;
    --muted: #a3a097;
    --border: #2f3432;
    --accent: #47a78a;
    --accent-soft: #1c332c;
    --del-bg: #3b1c1c;
    --del-ink: #f9a8a8;
    --add-bg: #173625;
    --add-ink: #9be7b9;
    --warn-bg: #362912;
    --warn-ink: #f5cd84;
    --code-bg: #242826;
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
header.topbar {
  position: sticky;
  top: 0;
  z-index: 30;
  background: var(--panel);
  border-bottom: 1px solid var(--border);
  padding: 14px 24px;
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  align-items: center;
  justify-content: space-between;
}
.brand-title { font-size: 1.15rem; font-weight: 700; letter-spacing: -0.01em; }
.prov-meta { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 0.78rem; color: var(--muted); }
.toolbar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
button, .btn-label {
  cursor: pointer;
  border: 1px solid var(--border);
  background: var(--panel);
  color: var(--ink);
  border-radius: 7px;
  padding: 6px 12px;
  font-size: 0.84rem;
  font-weight: 600;
  transition: background 0.12s, border-color 0.12s;
}
button:hover, .btn-label:hover { border-color: var(--accent); }
button.primary { background: var(--accent); color: #ffffff; border-color: var(--accent); }
.layout {
  max-width: 1380px;
  margin: 0 auto;
  padding: 20px 24px 60px;
  display: grid;
  grid-template-columns: 270px 1fr;
  gap: 22px;
}
@media (max-width: 960px) { .layout { grid-template-columns: 1fr; } }
aside.sidebar {
  position: sticky;
  top: 76px;
  align-self: start;
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 14px;
}
.side-heading { font-size: 0.74rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.08em; color: var(--muted); margin: 10px 0 6px; }
.side-heading:first-child { margin-top: 0; }
.filter-btn {
  width: 100%;
  display: flex;
  justify-content: space-between;
  align-items: center;
  text-align: left;
  margin-bottom: 4px;
  padding: 7px 10px;
  border-radius: 7px;
  border: 1px solid transparent;
  background: transparent;
  font-weight: 500;
}
.filter-btn.active { background: var(--accent-soft); border-color: var(--accent); font-weight: 700; }
.pill-cnt { font-family: ui-monospace, monospace; font-size: 0.76rem; padding: 1px 7px; border-radius: 99px; background: var(--code-bg); }
.summary-bar {
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 14px 18px;
  margin-bottom: 16px;
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  justify-content: space-between;
  align-items: center;
}
.stat-group { display: flex; gap: 16px; flex-wrap: wrap; font-size: 0.88rem; }
.card {
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 18px 20px;
  margin-bottom: 16px;
}
.card.decided-accept { border-left: 5px solid #1f7a4c; }
.card.decided-reject { border-left: 5px solid #b5382a; opacity: 0.86; }
.card.decided-defer { border-left: 5px solid #b87a14; }
.card-head { display: flex; flex-wrap: wrap; gap: 8px; justify-content: space-between; align-items: flex-start; margin-bottom: 12px; }
.card-title-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.prop-id { font-family: ui-monospace, monospace; font-weight: 700; font-size: 0.85rem; padding: 2px 8px; border-radius: 6px; background: var(--code-bg); }
.badge { font-size: 0.74rem; font-weight: 700; text-transform: uppercase; padding: 2px 8px; border-radius: 6px; }
.sev-blocker, .sev-major { background: var(--del-bg); color: var(--del-ink); }
.sev-minor { background: var(--warn-bg); color: var(--warn-ink); }
.sev-polish { background: var(--accent-soft); color: var(--accent); }
.diff-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
  margin: 12px 0;
}
@media (max-width: 780px) { .diff-grid { grid-template-columns: 1fr; } }
.diff-pane {
  border: 1px solid var(--border);
  border-radius: 9px;
  overflow: hidden;
  background: var(--bg);
}
.diff-pane-hdr {
  font-size: 0.75rem;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  padding: 6px 12px;
  border-bottom: 1px solid var(--border);
  color: var(--muted);
  display: flex;
  justify-content: space-between;
}
.diff-body {
  padding: 12px 14px;
  font-family: Georgia, "Times New Roman", serif;
  font-size: 0.97rem;
  white-space: pre-wrap;
  word-break: break-word;
}
.diff-body.raw-mode {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.84rem;
}
.tok-del { background: var(--del-bg); color: var(--del-ink); text-decoration: line-through; padding: 1px 2px; border-radius: 3px; }
.tok-add { background: var(--add-bg); color: var(--add-ink); padding: 1px 2px; border-radius: 3px; }
.math-chip { display: inline-block; padding: 1px 4px; border-radius: 4px; margin: 0 1px; }
.math-chip.disp { display: block; margin: 8px 0; padding: 8px; overflow-x: auto; background: var(--code-bg); }
.math-chip.del { background: var(--del-bg); border: 1px solid var(--del-ink); }
.math-chip.add { background: var(--add-bg); border: 1px solid var(--add-ink); }
.rationale-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(230px, 1fr));
  gap: 10px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px dashed var(--border);
  font-size: 0.88rem;
}
.rat-box { background: var(--code-bg); border-radius: 8px; padding: 10px 12px; }
.rat-lbl { font-size: 0.73rem; font-weight: 700; text-transform: uppercase; color: var(--muted); margin-bottom: 4px; }
.decision-bar {
  margin-top: 12px;
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
}
.verdict-btns { display: flex; gap: 6px; flex-wrap: wrap; }
.verdict-btns button.active-accept { background: #1f7a4c; color: #fff; border-color: #1f7a4c; }
.verdict-btns button.active-reject { background: #b5382a; color: #fff; border-color: #b5382a; }
.verdict-btns button.active-defer { background: #b87a14; color: #fff; border-color: #b87a14; }
.note-input {
  flex: 1;
  min-width: 220px;
  padding: 6px 10px;
  border: 1px solid var(--border);
  border-radius: 7px;
  background: var(--bg);
  color: var(--ink);
  font-size: 0.84rem;
}
.rev-quote {
  background: var(--warn-bg);
  color: var(--warn-ink);
  border-radius: 8px;
  padding: 8px 12px;
  font-size: 0.85rem;
  margin-bottom: 10px;
}
.banner-note {
  font-size: 0.8rem;
  color: var(--muted);
  padding: 4px 10px;
  background: var(--code-bg);
  border-radius: 6px;
}
</style>
</head>
<body>
<script id="aw-review-data" type="application/json">__SAFE_REVIEW_JSON__</script>
<header class="topbar">
  <div>
    <div class="brand-title" id="hdr-title"></div>
    <div class="prov-meta" id="hdr-prov"></div>
  </div>
  <div class="toolbar">
    <button type="button" id="btn-toggle-math">View: Rendered Math</button>
    <button type="button" id="btn-accept-polish">Accept Low-Risk Prose Polish</button>
    <label class="btn-label" for="file-import">Import Decisions<input id="file-import" type="file" accept="application/json" style="display:none"></label>
    <button type="button" class="primary" id="btn-export">Export decisions.json</button>
  </div>
</header>
<div class="layout">
  <aside class="sidebar">
    <div class="side-heading">Categories</div>
    <div id="cat-filters"></div>
    <div class="side-heading" id="rev-heading" style="display:none">Reviewer Comments</div>
    <div id="rev-filters"></div>
  </aside>
  <main>
    <div class="summary-bar">
      <div class="stat-group" id="summary-stats"></div>
      <div class="banner-note" id="storage-status"></div>
    </div>
    <div id="cards-root"></div>
  </main>
</div>
<script>
(function() {
  "use strict";
  const rawJson = document.getElementById("aw-review-data").textContent;
  const REVIEW = JSON.parse(rawJson);
  const STORAGE_KEY = "aw-workbench:" + REVIEW.review_id + ":" + REVIEW.review_sha256;

  const CAT_LABELS = {
    all: "All Proposals",
    evidence_claims: "Evidence & Claims",
    math_proofs: "Math & Proofs",
    structure: "Structure",
    figures_tables: "Figures & Tables",
    citations: "Citations",
    prose: "Prose Polish"
  };

  let state = {
    rawMode: false,
    activeCategory: "all",
    activeComment: null,
    decisions: {}
  };
  let storageAvailable = false;

  try {
    const probe = "__aw_probe__";
    window.localStorage.setItem(probe, "1");
    window.localStorage.removeItem(probe);
    storageAvailable = true;
    const saved = window.localStorage.getItem(STORAGE_KEY);
    if (saved) {
      const parsed = JSON.parse(saved);
      if (parsed && typeof parsed.decisions === "object") {
        state.decisions = parsed.decisions;
      }
    }
  } catch (_e) {
    storageAvailable = false;
  }

  function persist() {
    if (storageAvailable) {
      try {
        window.localStorage.setItem(STORAGE_KEY, JSON.stringify({ decisions: state.decisions }));
      } catch (_e) {}
    }
    updateHeaderStats();
  }

  function el(tag, cls, txt) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (txt !== undefined && txt !== null) node.textContent = String(txt);
    return node;
  }

  function stripOuterMathDelims(tex, isDisp) {
    let s = tex.trim();
    if (s.startsWith("$$") && s.endsWith("$$") && s.length >= 4) return s.slice(2, -2);
    if (s.startsWith("\\[") && s.endsWith("\\]")) return s.slice(2, -2);
    if (s.startsWith("\\(") && s.endsWith("\\)")) return s.slice(2, -2);
    if (!isDisp && s.startsWith("$") && s.endsWith("$") && s.length >= 2) return s.slice(1, -1);
    s = s.replace(/\\label\s*\{[^}]*\}/g, "");
    return s;
  }

  function renderTokensInto(container, ops) {
    container.textContent = "";
    if (state.rawMode) {
      container.classList.add("raw-mode");
    } else {
      container.classList.remove("raw-mode");
    }
    const canKatex = !state.rawMode && typeof window.katex !== "undefined";
    for (let i = 0; i < ops.length; i++) {
      const item = ops[i];
      if (item.t === "p" || !canKatex) {
        const sp = el("span", item.op === "del" ? "tok-del" : (item.op === "add" ? "tok-add" : ""), item.v);
        container.appendChild(sp);
      } else {
        const isDisp = item.t === "d";
        const cls = "math-chip" + (isDisp ? " disp" : "") + (item.op === "del" ? " del" : (item.op === "add" ? " add" : ""));
        const box = el(isDisp ? "div" : "span", cls);
        const innerTex = stripOuterMathDelims(item.v, isDisp);
        try {
          window.katex.render(innerTex, box, {
            displayMode: isDisp,
            throwOnError: true,
            trust: false,
            strict: "ignore",
            maxExpand: 1000,
            macros: Object.assign({}, REVIEW.macros || {})
          });
        } catch (_err) {
          box.textContent = item.v;
        }
        container.appendChild(box);
      }
    }
  }

  function isLowRiskPolish(prop) {
    const r = prop.risk || {};
    return (
      prop.kind === "edit" &&
      prop.category === "prose" &&
      !r.touches_math &&
      !r.touches_numbers &&
      !r.touches_protected &&
      !prop.declared_deltas
    );
  }

  function normCustom(val) {
    return (val === undefined || val === null) ? null : String(val);
  }

  function getDecision(propId) {
    return state.decisions[propId] || { verdict: "pending", note: "", custom_replacement: null };
  }

  function setVerdict(prop, verdict) {
    const cur = getDecision(prop.id);
    state.decisions[prop.id] = {
      verdict: cur.verdict === verdict ? "pending" : verdict,
      note: cur.note || "",
      custom_replacement: normCustom(cur.custom_replacement),
      proposal_revision: prop.revision || 1
    };
    persist();
    renderAll();
  }

  function updateHeaderStats() {
    const total = REVIEW.proposals.length;
    let acc = 0, rej = 0, def = 0;
    REVIEW.proposals.forEach(function(p) {
      const v = getDecision(p.id).verdict;
      if (v === "accept") acc++;
      else if (v === "reject") rej++;
      else if (v === "defer") def++;
    });
    const pend = total - acc - rej - def;
    const stats = document.getElementById("summary-stats");
    stats.textContent = "";
    stats.appendChild(el("span", "", "Total: " + total));
    stats.appendChild(el("span", "", "Accepted: " + acc));
    stats.appendChild(el("span", "", "Rejected: " + rej));
    stats.appendChild(el("span", "", "Deferred: " + def));
    stats.appendChild(el("span", "", "Pending: " + pend));

    const stNode = document.getElementById("storage-status");
    stNode.textContent = storageAvailable
      ? "Auto-cached in browser · Export decisions.json to apply"
      : "Direct file:// memory mode · Export decisions.json before closing tab";
  }

  function renderSidebar() {
    const catRoot = document.getElementById("cat-filters");
    catRoot.textContent = "";
    const counts = { all: REVIEW.proposals.length };
    REVIEW.proposals.forEach(function(p) {
      counts[p.category] = (counts[p.category] || 0) + 1;
    });
    Object.keys(CAT_LABELS).forEach(function(catKey) {
      if (catKey !== "all" && !counts[catKey]) return;
      const btn = el("button", "filter-btn" + (state.activeCategory === catKey && !state.activeComment ? " active" : ""));
      btn.type = "button";
      btn.appendChild(el("span", "", CAT_LABELS[catKey]));
      btn.appendChild(el("span", "pill-cnt", counts[catKey] || 0));
      btn.addEventListener("click", function() {
        state.activeCategory = catKey;
        state.activeComment = null;
        renderAll();
      });
      catRoot.appendChild(btn);
    });

    const revHead = document.getElementById("rev-heading");
    const revRoot = document.getElementById("rev-filters");
    revRoot.textContent = "";
    const comments = REVIEW.comments || [];
    if (!comments.length) {
      revHead.style.display = "none";
      return;
    }
    revHead.style.display = "block";
    comments.forEach(function(cm) {
      const linked = REVIEW.proposals.filter(function(p) {
        return (p.addresses || []).indexOf(cm.id) >= 0;
      });
      const addressed = linked.some(function(p) {
        const d = getDecision(p.id);
        return d.verdict === "accept" || (d.verdict === "reject" && d.note.trim().length > 0);
      });
      const btn = el("button", "filter-btn" + (state.activeComment === cm.id ? " active" : ""));
      btn.type = "button";
      btn.appendChild(el("span", "", cm.id + (addressed ? " [covered]" : "")));
      btn.appendChild(el("span", "pill-cnt", linked.length));
      btn.addEventListener("click", function() {
        state.activeComment = cm.id;
        renderAll();
      });
      revRoot.appendChild(btn);
    });
  }

  function renderCards() {
    const root = document.getElementById("cards-root");
    root.textContent = "";
    const commentMap = {};
    (REVIEW.comments || []).forEach(function(c) { commentMap[c.id] = c; });

    const visible = REVIEW.proposals.filter(function(p) {
      if (state.activeComment) {
        return (p.addresses || []).indexOf(state.activeComment) >= 0;
      }
      if (state.activeCategory !== "all") {
        return p.category === state.activeCategory;
      }
      return true;
    });

    if (!visible.length) {
      root.appendChild(el("div", "card", "No proposals match the current filter."));
      return;
    }

    visible.forEach(function(prop) {
      const dec = getDecision(prop.id);
      const card = el("section", "card" + (dec.verdict !== "pending" ? " decided-" + dec.verdict : ""));

      const head = el("div", "card-head");
      const titleRow = el("div", "card-title-row");
      titleRow.appendChild(el("span", "prop-id", prop.id));
      titleRow.appendChild(el("span", "badge sev-" + prop.severity, prop.severity));
      titleRow.appendChild(el("span", "badge", CAT_LABELS[prop.category] || prop.category));
      if (prop.kind === "triage") {
        titleRow.appendChild(el("span", "badge sev-minor", "Diagnostic Triage"));
      } else if (prop.kind === "packaging_alternatives") {
        titleRow.appendChild(el("span", "badge sev-major", "Packaging / Title-Abstract Options"));
      } else if (prop.kind === "structural_overhaul") {
        titleRow.appendChild(el("span", "badge sev-major", "Reverse-Outline Structural Surgery"));
      } else if (prop.kind === "experiment_redo") {
        titleRow.appendChild(el("span", "badge sev-blocker", "High-ROI Experiment Redo"));
      }
      (prop.addresses || []).forEach(function(cid) {
        titleRow.appendChild(el("span", "prop-id", cid));
      });
      (prop.rule_ids || []).forEach(function(rid) {
        titleRow.appendChild(el("span", "prov-meta", rid));
      });
      titleRow.appendChild(el("strong", "", prop.title));
      head.appendChild(titleRow);
      card.appendChild(head);

      (prop.addresses || []).forEach(function(cid) {
        if (commentMap[cid]) {
          card.appendChild(el("div", "rev-quote", "[" + cid + " · " + commentMap[cid].reviewer + "] " + commentMap[cid].verbatim));
        }
      });

      (prop.edits || []).forEach(function(ed) {
        const grid = el("div", "diff-grid");
        const locLabel = ed.path + (ed.line_hint ? ":" + ed.line_hint : "") + (ed.section_hint ? " (" + ed.section_hint + ")" : "");

        const leftPane = el("div", "diff-pane");
        const leftHdr = el("div", "diff-pane-hdr");
        leftHdr.appendChild(el("span", "", "Original"));
        leftHdr.appendChild(el("span", "", locLabel));
        leftPane.appendChild(leftHdr);
        const leftBody = el("div", "diff-body");
        renderTokensInto(leftBody, ed.diff ? ed.diff.left : [{ op: "eq", t: "p", v: ed.anchor.target }]);
        leftPane.appendChild(leftBody);

        const hasCustom = (prop.edits || []).length === 1 && normCustom(dec.custom_replacement) !== null;
        const rightPane = el("div", "diff-pane");
        const rightHdr = el("div", "diff-pane-hdr");
        rightHdr.appendChild(el("span", "", hasCustom ? "Proposed (Custom Override)" : "Proposed"));
        rightHdr.appendChild(el("span", "", hasCustom ? "Custom text · Evidence-checked on apply" : (prop.declared_deltas ? "Declares evidence delta" : "Evidence-locked")));
        rightPane.appendChild(rightHdr);
        const rightBody = el("div", "diff-body");
        if (hasCustom) {
          renderTokensInto(rightBody, [{ op: "add", t: "p", v: normCustom(dec.custom_replacement) }]);
        } else {
          renderTokensInto(rightBody, ed.diff ? ed.diff.right : [{ op: "eq", t: "p", v: ed.replacement }]);
        }
        rightPane.appendChild(rightBody);

        grid.appendChild(leftPane);
        grid.appendChild(rightPane);
        card.appendChild(grid);
      });

      if (Array.isArray(prop.alternatives) && prop.alternatives.length > 0) {
        const altWrap = el("div", "rat-box");
        altWrap.style.marginBottom = "10px";
        altWrap.appendChild(el("div", "rat-lbl", "Select Packaging / Framing Option"));
        prop.alternatives.forEach(function(alt) {
          const row = el("div", "");
          row.style.marginTop = "6px";
          const chooseBtn = el("button", dec.selected_alternative === alt.id ? "active-accept" : "", "[" + alt.id + "] " + alt.label);
          chooseBtn.type = "button";
          chooseBtn.style.marginRight = "8px";
          chooseBtn.addEventListener("click", function() {
            const cur = getDecision(prop.id);
            state.decisions[prop.id] = {
              verdict: "accept",
              selected_alternative: alt.id,
              note: cur.note || ("Selected alternative " + alt.id),
              custom_replacement: normCustom(cur.custom_replacement),
              proposal_revision: prop.revision || 1
            };
            persist();
            renderAll();
          });
          row.appendChild(chooseBtn);
          row.appendChild(el("span", "", (alt.angle ? "(" + alt.angle + ") " : "") + alt.replacement));
          altWrap.appendChild(row);
        });
        card.appendChild(altWrap);
      }

      if (prop.structural_plan) {
        const stBox = el("div", "rat-box");
        stBox.style.marginBottom = "10px";
        stBox.appendChild(el("div", "rat-lbl", "Reverse-Outline Structural Operation"));
        stBox.appendChild(el("div", "", JSON.stringify(prop.structural_plan)));
        card.appendChild(stBox);
      }

      if (prop.experiment_plan) {
        const exBox = el("div", "rat-box");
        exBox.style.marginBottom = "10px";
        exBox.appendChild(el("div", "rat-lbl", "Experiment Redo / Upgrade Plan"));
        exBox.appendChild(el("div", "", JSON.stringify(prop.experiment_plan)));
        card.appendChild(exBox);
      }

      const ratGrid = el("div", "rationale-grid");
      const whyBox = el("div", "rat-box");
      whyBox.appendChild(el("div", "rat-lbl", "1. Why Change"));
      whyBox.appendChild(el("div", "", prop.why));
      ratGrid.appendChild(whyBox);

      const evBox = el("div", "rat-box");
      evBox.appendChild(el("div", "rat-lbl", "2. Evidence Basis"));
      evBox.appendChild(el("div", "", prop.evidence_basis || "Editorial exposition / local mathematical scope"));
      ratGrid.appendChild(evBox);

      const conBox = el("div", "rat-box");
      conBox.appendChild(el("div", "rat-lbl", "3. Downstream Consequences"));
      const conList = prop.consequences && prop.consequences.length ? prop.consequences.join(" | ") : "Local span only; zero cross-section side effects detected.";
      conBox.appendChild(el("div", "", conList));
      ratGrid.appendChild(conBox);
      card.appendChild(ratGrid);

      if (prop.reply_draft) {
        const repBox = el("div", "rat-box");
        repBox.style.marginTop = "10px";
        repBox.appendChild(el("div", "rat-lbl", "Draft Response Letter Entry"));
        repBox.appendChild(el("div", "", prop.reply_draft));
        card.appendChild(repBox);
      }

      const dBar = el("div", "decision-bar");
      const vBtns = el("div", "verdict-btns");
      ["accept", "reject", "defer"].forEach(function(v) {
        const b = el("button", dec.verdict === v ? "active-" + v : "", v.charAt(0).toUpperCase() + v.slice(1));
        b.type = "button";
        b.addEventListener("click", function() { setVerdict(prop, v); });
        vBtns.appendChild(b);
      });
      dBar.appendChild(vBtns);

      const noteIn = document.createElement("input");
      noteIn.type = "text";
      noteIn.className = "note-input";
      noteIn.placeholder = "Optional author note or decline rationale...";
      noteIn.value = dec.note || "";
      noteIn.addEventListener("change", function() {
        const cur = getDecision(prop.id);
        state.decisions[prop.id] = {
          verdict: cur.verdict,
          note: noteIn.value,
          custom_replacement: normCustom(cur.custom_replacement),
          proposal_revision: prop.revision || 1
        };
        persist();
      });
      dBar.appendChild(noteIn);
      card.appendChild(dBar);
      root.appendChild(card);
    });
  }

  function renderAll() {
    renderSidebar();
    updateHeaderStats();
    renderCards();
  }

  document.getElementById("hdr-title").textContent = REVIEW.title;
  const srcCount = (REVIEW.sources || []).length;
  document.getElementById("hdr-prov").textContent =
    "ID: " + REVIEW.review_id +
    " · Mode: " + REVIEW.mode +
    " · Files: " + srcCount +
    " · SHA256: " + REVIEW.review_sha256.slice(0, 16) + "…";

  document.getElementById("btn-toggle-math").addEventListener("click", function(ev) {
    state.rawMode = !state.rawMode;
    ev.currentTarget.textContent = state.rawMode ? "View: Raw LaTeX Diff" : "View: Rendered Math";
    renderCards();
  });

  document.getElementById("btn-accept-polish").addEventListener("click", function() {
    REVIEW.proposals.forEach(function(p) {
      if (isLowRiskPolish(p) && getDecision(p.id).verdict === "pending") {
        state.decisions[p.id] = {
          verdict: "accept",
          note: "Bulk-approved low-risk prose polish",
          custom_replacement: null,
          proposal_revision: p.revision || 1
        };
      }
    });
    persist();
    renderAll();
  });

  document.getElementById("btn-export").addEventListener("click", function() {
    const out = {
      schema_version: "aw.decisions/1",
      review_id: REVIEW.review_id,
      review_sha256: REVIEW.review_sha256,
      exported_at: new Date().toISOString(),
      decisions: REVIEW.proposals.map(function(p) {
        const d = getDecision(p.id);
        return {
          proposal_id: p.id,
          proposal_revision: p.revision || 1,
          verdict: d.verdict,
          selected_alternative: d.selected_alternative || null,
          custom_replacement: normCustom(d.custom_replacement),
          note: d.note || ""
        };
      })
    };
    const blob = new Blob([JSON.stringify(out, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "decisions-" + REVIEW.review_id + ".json";
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  });

  document.getElementById("file-import").addEventListener("change", function(ev) {
    const file = ev.target.files && ev.target.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = function() {
      try {
        const imp = JSON.parse(String(reader.result));
        if (!imp || imp.schema_version !== "aw.decisions/1") {
          alert("Rejected: imported file must have schema_version 'aw.decisions/1'.");
          return;
        }
        if (imp.review_id !== REVIEW.review_id) {
          alert("Rejected: imported decisions.json belongs to a different review_id.");
          return;
        }
        if (typeof imp.review_sha256 !== "string" || imp.review_sha256 !== REVIEW.review_sha256) {
          alert("Rejected: imported decisions.json is missing or has a mismatched review_sha256.");
          return;
        }
        const propMap = {};
        REVIEW.proposals.forEach(function(p) { propMap[p.id] = p; });
        const allowedVerdicts = { pending: true, accept: true, reject: true, defer: true };
        const nextDecisions = Object.assign({}, state.decisions);
        const list = Array.isArray(imp.decisions) ? imp.decisions : [];
        for (let i = 0; i < list.length; i++) {
          const d = list[i] || {};
          const prop = propMap[d.proposal_id];
          if (!prop) {
            alert("Rejected: unknown proposal_id '" + d.proposal_id + "' in imported decisions.");
            return;
          }
          const rev = d.proposal_revision || 1;
          if (rev !== (prop.revision || 1)) {
            alert("Rejected: stale proposal_revision for '" + d.proposal_id + "'.");
            return;
          }
          const v = d.verdict || "pending";
          if (!allowedVerdicts[v]) {
            alert("Rejected: invalid verdict '" + v + "' for '" + d.proposal_id + "'.");
            return;
          }
          nextDecisions[d.proposal_id] = {
            verdict: v,
            note: d.note ? String(d.note) : "",
            custom_replacement: normCustom(d.custom_replacement),
            proposal_revision: rev
          };
        }
        state.decisions = nextDecisions;
        persist();
        renderAll();
      } catch (err) {
        alert("Invalid JSON file: " + err);
      } finally {
        ev.target.value = "";
      }
    };
    reader.readAsText(file);
  });

  window.addEventListener("load", renderAll);
  renderAll();
})();
</script>
</body>
</html>
"""


def build_html_string(review_obj: dict, project_root: pathlib.Path | None = None) -> tuple[str, str]:
    ui_payload, review_sha = enrich_review_for_ui(review_obj, project_root=project_root)
    safe_title = (
        str(ui_payload["title"])
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
    safe_json = safe_json_for_html_script(ui_payload)
    html = HTML_SHELL.replace("__PAGE_TITLE__", safe_title).replace("__SAFE_REVIEW_JSON__", safe_json)
    return html, review_sha


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compile review.json (aw.review/1) into a standalone HTML workbench.")
    parser.add_argument("review_json", help="Path to review.json")
    parser.add_argument("--project-root", help="Optional manuscript root directory for macro & repeat-number scanning")
    parser.add_argument("--out", required=True, help="Output HTML file path")
    args = parser.parse_args(argv)

    r_path = pathlib.Path(args.review_json)
    if not r_path.is_file():
        print(f"Error: review file not found: {r_path}", file=sys.stderr)
        return 3
    review_obj = json.loads(r_path.read_text(encoding="utf-8"))
    if review_obj.get("schema_version") not in ("aw.review/1", "aw.review/2"):
        print(
            f"Error: expected schema_version 'aw.review/1' or 'aw.review/2', got {review_obj.get('schema_version')!r}",
            file=sys.stderr,
        )
        return 2

    proj_root = pathlib.Path(args.project_root).resolve() if args.project_root else None
    html, sha = build_html_string(review_obj, project_root=proj_root)
    out_path = pathlib.Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8")
    print(f"Wrote {out_path} (review_id={review_obj['review_id']}, review_sha256={sha[:16]}...)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
