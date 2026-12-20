"""First-principles project progress (`0..100%`), peer-anchored `P(Accept)` trajectory,
human-readable major version history (`v0 -> v1 -> v2`), and strict `en`/`zh` UI language isolation.

Replaces raw engineering log soup (`ep-003`, `C0_snapshot_immutability`, mixed EN/ZH labels)
with the four answers researchers actually want at a glance:
1. Where does this paper stand right now, and how far is it from submission-ready (`readiness_pct` + `remaining_steps`)?
2. Is its acceptance competitiveness climbing across revisions (`p_accept_pct`: `v0 -> v1 -> v2` + `delta`)?
3. Which major versions (`v0`, `v1`, `v2`...) succeeded, *what* changed, and *how* was each verified (collapsing discarded noise)?
4. Clean language isolation: 100% English in `en`, 100% idiomatic Chinese in `zh`.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any


VENUE_BASE_ACCEPT_RATES: dict[str, float] = {
    "iclr": 0.310,
    "icml": 0.275,
    "neurips": 0.258,
    "aistats": 0.285,
    "acl": 0.235,
    "emnlp": 0.230,
    "naacl": 0.240,
    "cvpr": 0.236,
    "iccv": 0.245,
    "eccv": 0.260,
    "jmlr": 0.210,
    "siam/asa juq": 0.220,
    "siam-juq": 0.220,
    "juq": 0.220,
    "technometrics": 0.165,
    "bernoulli": 0.175,
    "jasa": 0.120,
    "jasa-tm": 0.115,
    "jasa-acs": 0.130,
    "aos": 0.110,
    "annals of statistics": 0.110,
    "biometrika": 0.115,
    "jrssb": 0.110,
    "jrss-b": 0.110,
    "management science": 0.105,
    "ms": 0.105,
    "operations research": 0.115,
    "or": 0.115,
}

# Clean single-language labels for the 10 verification dimensions (never concatenated together!)
GATE_LABELS: dict[str, tuple[str, str]] = {
    # Authoritative `CHECKLIST_SPEC` IDs (`foundry/briefing/dashboard.py`)
    "C0_archive_lock": (
        "Original manuscript SHA-256 lock & v0 archive",
        "原稿已保留并完成 SHA-256 校验 (v0)",
    ),
    "C1_peer_tex_cohort": (
        "Matched target-venue peer .tex calibration",
        "同领域已发表论文 .tex 结构特征校准",
    ),
    "C2_macro_structure_navigator": (
        "Section flow & supplement proof navigator",
        "章节衔接结构与补充材料证明导航",
    ),
    "C3_math_cognitive_load": (
        "Math readability & theorem preservation check",
        "数学符号密度与定理公式保真校验",
    ),
    "C4_experiments_and_recompute": (
        "Empirical design, experiments & independent recompute",
        "研究设计、补充实验与乱序独立复算",
    ),
    "C5_narrative_and_opening": (
        "Title, abstract & section narrative alignment",
        "标题、摘要四环节与正文叙述打磨",
    ),
    "C6_figures_tables_and_layout": (
        "Vector figures, booktabs tables & PDF font/collision check",
        "矢量图表、booktabs 表格与 PDF 字体/重叠检查",
    ),
    "C7_fulltext_citations_and_bib": (
        "Full-text primary citations & bibliography style",
        "引文全文页码核对与 .bib 期刊格式编译",
    ),
    "C8_three_vendor_duel_and_ratchet": (
        "Order-swapped blind review & non-regression ratchet",
        "交换顺序独立评审与 L0-L5 防退化检查",
    ),
    "C9_workbench_and_reading_portal": (
        "Side-by-side HTML diff workbench & briefing",
        "双栏公式对比 workbench.html 与复盘简报",
    ),
    # Legacy aliases
    "C0_snapshot_immutability": (
        "Original manuscript SHA-256 lock",
        "原稿已保留并完成 SHA-256 校验",
    ),
    "C1_empirical_peer_tex": (
        "Target-venue peer .tex structure calibration",
        "同领域已发表论文 .tex 结构特征校准",
    ),
    "C3_math_diet_preservation": (
        "Math readability & formal theorem preservation",
        "数学符号密度与定理公式保真校验",
    ),
    "C4_citation_vault_hygiene": (
        "Primary-source citations & bibliography formatting",
        "引文全文页码核对与 .bib 规范",
    ),
    "C5_anti_mathiness_lean": (
        "Non-vacuous bounds & Lean 4 verification",
        "非平凡数值界与 Lean 4 证明校验",
    ),
    "C6_visuals_tables_pdf": (
        "Vector figures, booktabs tables & PDF fonts",
        "矢量图表、booktabs 表格与 PDF 字体检查",
    ),
    "C7_empirical_rigor_code": (
        "Numerical JSON/CSV parity & code reproducibility",
        "正文数字溯源与代码超参/种子一致性",
    ),
    "C8_blind_positioning_compliance": (
        "Double-blind anonymity & venue preflight",
        "生成双盲投稿包并检查格式合规",
    ),
    "C9_three_agent_synthesis": (
        "Cross-model blind review & technical briefing",
        "交换顺序独立评审与复盘简报",
    ),
}

ACTION_HUMAN_LABELS: dict[str, tuple[str, str]] = {
    "seed_v0_baseline": ("Locked initial baseline (v0)", "锁定初始原稿基线 (v0)"),
    "seed_v0": ("Locked initial baseline (v0)", "锁定初始原稿基线 (v0)"),
    "seed": ("Locked initial baseline (v0)", "锁定初始原稿基线 (v0)"),
    "consolidate_sections": ("Consolidated fragmented sections & proof roadmap", "合并碎片化章节并梳理证明导读"),
    "rewrite_abstract_hook": ("Refined abstract structure & opening hook", "重构摘要四段叙事与开篇切入点"),
    "fix_rounding_and_hook": ("Reconciled numerical rounding & sharpened opening", "修正小数舍入误差并收紧开篇结论"),
    "fix_intro": ("Restored cohesive introduction prose", "消除引言提纲腔并恢复连贯段落"),
    "prereg_tail_sim_grid": ("Added pre-registered stress experiment", "补充预注册边界场景对照实验"),
    "redraw_kaiming_fig2": ("Redrew vector comparison figure & CVD palette", "重绘无 Type-3 字体色盲安全矢量图"),
    "REVISE_PROSE_CLAIM": ("Calibrated manuscript prose & claim scope", "打磨学术叙述并收紧结论适用边界"),
    "CONSOLIDATE_STRUCTURE": ("Reorganized section rhythm & appendix index", "优化章节结构与附录查找路径"),
    "SIMPLIFY_MATH_DIET": ("Reduced notation clutter (theorems preserved)", "精简冗余符号（定理数学式原样保留）"),
    "REDRAW_FIGURE_TABLE": ("Upgraded figure/table typography & uncertainty bars", "升级图表排版与统计误差标注"),
    "DESIGN_RUN_EXPERIMENT": ("Executed & verified supplementary experiment", "运行并通过乱序复算核验补充实验"),
    "FIX_CITATION_HYGIENE": ("Verified primary citations & cleaned .bib", "核验一手文献出处并规范化参考文献"),
}

WORK_STATE_LABELS: dict[str, tuple[str, str]] = {
    "IDLE": ("Ready (idle)", "就绪待命"),
    "ACTIVE_ITERATING": ("Iterating candidate revision", "正在推进候选改稿"),
    "CANDIDATE_READY": ("Candidate revision ready for review", "候选新稿已就绪待审阅"),
    "PROMOTED": ("New milestone version promoted", "新版本已通过盲审晋升"),
    "IN_REVIEW_DUEL": ("In order-swapped blind A/B review", "正反换序双盲评审中"),
    "WAITING_SLURM": ("Waiting on cluster experiment job", "等待超算实验作业完成"),
    "WAITING_AGENTS": ("Waiting on external review model", "等待外部评审模型响应"),
    "WAITING_QUOTA_RECOVERY": ("Waiting for model quota recovery (auto-resumes)", "等待模型额度恢复（恢复后自动继续原任务）"),
    "ADVISE_ONLY": ("Read-only advise tier", "只读体检建议模式"),
    "BUDGET_EXHAUSTED": ("Paused — configured call/GPU budget reached", "已达预设调用或算力上限"),
    "BASELINE_DRIFT_HALTED": ("Paused — unexpected external edit on locked v0", "暂停：检测到原稿外部改动（待确认基线）"),
    "CONVERGED": ("Submission-ready (converged)", "已收敛达标（可准备投稿）"),
    "CONVERGED_READY_FOR_PI": ("Submission-ready (converged)", "已收敛达标（可准备投稿）"),
    "SCOPE_LOCKED": ("Read-only layout monitoring", "仅版面只读监测"),
    "BLOCKED_NEEDS_PI": ("Paused — author decision needed", "暂停：需作者拍板确认"),
    "STALLED_NO_IMPROVEMENT": ("Paused — no further blind-win gain", "已达当前局部最优（暂停空转）"),
    "FAILED": ("Stopped on runtime error", "运行异常中止"),
}


def normalize_lang(raw: str) -> str:
    val = (raw or "").strip().lower()
    if val.startswith("zh") or val in {"cn", "chinese", "中文"}:
        return "zh"
    if val.startswith("en") or val in {"english"}:
        return "en"
    return ""


def resolve_ui_lang(explicit: str = "", home_dir: Path | None = None) -> str:
    """Resolve UI language strictly to `'en'` or `'zh'` (never mixing the two)."""
    picked = normalize_lang(explicit)
    if picked:
        return picked
    env_picked = normalize_lang(os.environ.get("ARSENAL_LANG", ""))
    if env_picked:
        return env_picked
    h_dir = home_dir or Path.home()
    cfg_fp = h_dir / ".foundry" / "config" / "ui.json"
    if cfg_fp.is_file():
        try:
            obj = json.loads(cfg_fp.read_text(encoding="utf-8"))
            saved = normalize_lang(str(obj.get("lang") or ""))
            if saved:
                return saved
        except (OSError, json.JSONDecodeError):
            pass
    return "en"


def save_ui_lang_preference(lang: str, home_dir: Path | None = None) -> str:
    clean = normalize_lang(lang) or "en"
    h_dir = home_dir or Path.home()
    cfg_dir = h_dir / ".foundry" / "config"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / "ui.json").write_text(json.dumps({"lang": clean}, indent=2) + "\n", encoding="utf-8")
    return clean


def format_work_state(raw_state: str, lang: str = "en") -> str:
    pair = WORK_STATE_LABELS.get(str(raw_state or "IDLE").upper())
    if not pair:
        return str(raw_state or "IDLE")
    return pair[1] if lang == "zh" else pair[0]


def format_gate_label(item_id: str, fallback_en: str = "", lang: str = "en") -> str:
    pair = GATE_LABELS.get(item_id)
    if pair:
        return pair[1] if lang == "zh" else pair[0]
    return fallback_en or item_id


def render_progress_bar(pct: int, width: int = 16, ascii_only: bool = False) -> str:
    clamped = max(0, min(100, int(pct)))
    filled = int(round((clamped / 100.0) * width))
    filled = max(0, min(width, filled))
    if ascii_only:
        return "[" + ("#" * filled) + ("." * (width - filled)) + f"] {clamped}%"
    return ("█" * filled) + ("░" * (width - filled)) + f" {clamped}%"


def lookup_venue_base_rate(venue: str) -> float:
    key = (venue or "ICML").strip().lower()
    if key in VENUE_BASE_ACCEPT_RATES:
        return VENUE_BASE_ACCEPT_RATES[key]
    for k, v in VENUE_BASE_ACCEPT_RATES.items():
        if k in key or key in k:
            return v
    return 0.240


def _sigmoid(x: float) -> float:
    if x >= 0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


def _logit(p: float) -> float:
    clamped = max(0.01, min(0.99, p))
    return math.log(clamped / (1.0 - clamped))


def _estimate_single_p_accept(
    base_rate: float,
    review_score: float | None,
    must_fix_count: int,
    passed_gates: int,
    peer_win_share: float | None = None,
) -> float:
    """Compute a prior-anchored `P(Accept)` percentage in `[1.0, 96.0]`.

    Uses `peer-anchor` empirical peer win-share when available, otherwise anchors on the venue's
    historical acceptance base rate `base_rate` adjusted by blind review score, unresolved
    `must_fix` blockers, and verified submission gates.
    """
    z = _logit(base_rate)
    if peer_win_share is not None:
        # Peer win-share 0.50 -> near venue acceptance bar; 0.80 -> strong upper tier; <0.30 -> below bar
        z += 2.6 * (max(0.0, min(1.0, peer_win_share)) - 0.45)
    elif review_score is not None and review_score > 0:
        # Neutral conference/journal borderline score ~6.2; 8.0+ lifts strongly
        z += 0.48 * (float(review_score) - 6.2)
    else:
        # Before blind scoring runs, gently reflect verified checklist readiness around base rate
        z += 0.11 * (passed_gates - 5.0)

    # Hard factual/compliance blockers sharply depress real acceptance odds
    z -= 0.38 * max(0, int(must_fix_count))
    pct = _sigmoid(z) * 100.0
    return round(max(1.0, min(96.0, pct)), 1)


def _discover_peer_positioning(workspace_dir: Path) -> dict[str, Any]:
    candidates = [
        workspace_dir / ".foundry" / "peers" / "positioning.json",
        workspace_dir / "reviews" / "positioning.json",
    ]
    rev_dir = workspace_dir / "reviews"
    if rev_dir.is_dir():
        candidates.extend(sorted(rev_dir.glob("*/positioning.json")))
    for fp in candidates:
        if fp.is_file():
            try:
                data = json.loads(fp.read_text(encoding="utf-8", errors="replace"))
                if isinstance(data, dict):
                    return data
            except (OSError, json.JSONDecodeError):
                pass
    return {}


def _extract_peer_anchor_metrics(pos_data: dict[str, Any]) -> tuple[float | None, float | None]:
    """Extract `(calibrated_p_accept_0_to_1, peer_win_share_0_to_1)` from either `pa.positioning/1` or flat schemas."""
    if not isinstance(pos_data, dict) or not pos_data:
        return None, None
    cal_p: float | None = None
    win_w: float | None = None

    if isinstance(pos_data.get("calibrated_p_accept"), (int, float)):
        cal_p = float(pos_data["calibrated_p_accept"])
    if isinstance(pos_data.get("win_share_harmonic"), (int, float)):
        win_w = float(pos_data["win_share_harmonic"])
    elif isinstance(pos_data.get("empirical_win_share"), (int, float)):
        win_w = float(pos_data["empirical_win_share"])

    standing = pos_data.get("standing")
    if isinstance(standing, dict):
        cal_obj = standing.get("calibrated_conference_probability")
        if cal_p is None and isinstance(cal_obj, dict) and isinstance(cal_obj.get("p_accept"), (int, float)):
            cal_p = float(cal_obj["p_accept"])
        comp_obj = standing.get("composite_standing")
        if win_w is None and isinstance(comp_obj, dict) and isinstance(comp_obj.get("peer_win_fraction"), (int, float)):
            win_w = float(comp_obj["peer_win_fraction"])

    if cal_p is not None and cal_p > 1.0:
        cal_p = cal_p / 100.0
    if win_w is not None and win_w > 1.0:
        win_w = win_w / 100.0
    return cal_p, win_w


def _read_current_must_fix_items(workspace_dir: Path) -> tuple[int, list[str], bool]:
    """Read latest `must_fix` findings across `harmonized_review.json`, `review.json`, and sibling Overleaf report folders."""
    w_res = workspace_dir.resolve()
    candidates = [
        w_res / ".foundry" / "reports" / "harmonized_review.json",
        w_res / ".foundry" / "reports" / "review.json",
        w_res.parent / f".foundry_{w_res.name}" / "reports" / "harmonized_review.json",
        w_res.parent / f".foundry_{w_res.name}" / "reports" / "review.json",
    ]
    existing = [fp for fp in candidates if fp.is_file()]
    if not existing:
        return 0, [], False
    rev_fp = max(existing, key=lambda p: p.stat().st_mtime)
    try:
        data = json.loads(rev_fp.read_text(encoding="utf-8", errors="replace"))
        raw_list = data.get("proposals") if isinstance(data.get("proposals"), list) else (data.get("items") or [])
        items = [it for it in raw_list if isinstance(it, dict) and str(it.get("severity", "")).lower() in {"must_fix", "error", "critical"}]
        titles = [str(it.get("title") or it.get("why") or "Resolve mandatory defect").strip() for it in items[:4]]
        return len(items), titles, True
    except (OSError, json.JSONDecodeError):
        return 0, [], False


def _humanize_action(action_raw: str, desc_raw: str, lang: str) -> str:
    act = (action_raw or "").strip()
    desc = " ".join(str(desc_raw or "").splitlines()).strip()
    pair = ACTION_HUMAN_LABELS.get(act)
    if pair:
        label = pair[1] if lang == "zh" else pair[0]
        if desc and desc.lower() not in {"initial baseline", "immutable v0 baseline"} and lang == "en":
            return f"{label} — {desc}"
        return label
    if desc:
        return desc
    return ("候选版本更新" if lang == "zh" else "Candidate milestone update")


def compute_project_progress_and_history(
    *,
    venue: str,
    workspace_dir: Path,
    checklist: list[dict[str, Any]],
    tsv_rows: list[dict[str, Any]],
    review_state: dict[str, Any],
    open_backlog: list[dict[str, Any]],
    work_state: str = "IDLE",
    lang: str = "en",
) -> dict[str, Any]:
    """Compute first-principles completion `%`, remaining steps, `P(Accept)` curve, and clean `v0..vk` milestones."""
    ui_lang = "zh" if lang == "zh" else "en"
    base_rate = lookup_venue_base_rate(venue)
    base_rate_pct = round(base_rate * 100.0, 1)

    # 1. Readiness / Verified Coverage % (0..100% over applicable requirements — monotonic, never boosted by skipping scope!)
    total_gates = max(1, len(checklist) or 10)
    applicable_gates = 0
    earned_points = 0.0
    passed_gates = 0
    pending_gate_labels: list[str] = []
    for c in checklist:
        st = str(c.get("status") or "PENDING").upper()
        gid = str(c.get("item_id") or "")
        lbl = format_gate_label(gid, str(c.get("label_en") or gid), lang=ui_lang)
        if st == "SKIPPED_BY_SCOPE":
            continue
        applicable_gates += 1
        if st in {"PASS", "EXECUTED"}:
            earned_points += 1.0
            passed_gates += 1
        elif st in {"DRAFTED", "PARTIAL"}:
            earned_points += 0.6
            pending_gate_labels.append(lbl)
        else:
            pending_gate_labels.append(lbl)

    denom_gates = max(1, applicable_gates)
    report_must_fix, must_fix_titles, has_report_file = _read_current_must_fix_items(workspace_dir)
    kept_rows = [r for r in tsv_rows if str(r.get("status") or "").lower() in {"seed", "keep", ""}]
    latest_tsv_must_fix = int(kept_rows[-1].get("must_fix_num", 0)) if kept_rows else report_must_fix
    active_must_fix = report_must_fix if has_report_file else latest_tsv_must_fix

    raw_pct = 100 if applicable_gates == 0 else int(round((earned_points / float(denom_gates)) * 100.0))
    if active_must_fix > 0:
        cap = max(20, 90 - 8 * active_must_fix)
        readiness_pct = min(raw_pct, cap)
    elif str(work_state).upper() == "CONVERGED" and passed_gates >= applicable_gates:
        readiness_pct = 100
    else:
        readiness_pct = min(100, raw_pct)

    # Concrete "What's left before submission-ready?" list (max 4 items, zero log jargon!)
    remaining_steps: list[str] = []
    if active_must_fix > 0:
        if must_fix_titles and ui_lang == "en":
            for t in must_fix_titles[:2]:
                remaining_steps.append(f"Fix blocker: {t}")
        else:
            msg = (
                f"修复当前检出的 {active_must_fix} 处必改硬伤（运行 `arsenal check` 查看具体行号与对照台）"
                if ui_lang == "zh"
                else f"Resolve {active_must_fix} must-fix blocker(s) (run `arsenal check` for exact lines)"
            )
            remaining_steps.append(msg)

    weaknesses = [
        w for w in (review_state.get("weaknesses") or [])
        if str(w.get("status") or "OPEN").upper() not in {"RESOLVED", "FIXED", "CLOSED"}
    ]
    if weaknesses:
        w0 = str(weaknesses[0].get("summary") or weaknesses[0].get("description") or "").strip()
        if ui_lang == "zh":
            remaining_steps.append(f"回应待解决审稿弱点（共 {len(weaknesses)} 项）" + (f"：{w0[:42]}" if w0 and any("\u4e00" <= ch <= "\u9fff" for ch in w0) else ""))
        else:
            remaining_steps.append(f"Address {len(weaknesses)} open review weakness(es)" + (f": {w0[:56]}" if w0 else ""))

    for b in open_backlog[:2]:
        if len(remaining_steps) >= 4:
            break
        act_t = str(b.get("action_type") or "")
        b_lbl = _humanize_action(act_t, str(b.get("title") or "") if ui_lang == "en" else "", ui_lang)
        prefix = "待推进任务：" if ui_lang == "zh" else "Queued improvement: "
        remaining_steps.append(prefix + b_lbl)

    for g_lbl in pending_gate_labels:
        if len(remaining_steps) >= 4:
            break
        prefix = "完成核验项：" if ui_lang == "zh" else "Complete check: "
        remaining_steps.append(prefix + g_lbl)

    if not remaining_steps and readiness_pct >= 95:
        remaining_steps.append(
            "全部核心门禁已通过，可导出净室投稿包。"
            if ui_lang == "zh"
            else "All core gates passed — ready for clean-room submission export."
        )

    # 2. Peer-anchored P(Accept) & Major Version Milestones (v0 -> v1 -> v2 ...)
    pos_data = _discover_peer_positioning(workspace_dir)
    peer_cal_p, peer_win_share = _extract_peer_anchor_metrics(pos_data)

    milestones: list[dict[str, Any]] = []
    p_accept_series: list[float] = []
    discarded_between = 0
    discarded_total = 0
    discarded_reasons: list[str] = []
    ver_idx = 0

    for row in tsv_rows:
        st = str(row.get("status") or "").lower()
        if st in {"discard", "crash", "hold", "rollback"}:
            discarded_between += 1
            discarded_total += 1
            d_txt = str(row.get("description") or "").strip()
            if d_txt:
                discarded_reasons.append(d_txt)
            continue
        if st not in {"seed", "keep", ""}:
            continue

        ver_tag = f"v{ver_idx}"
        sc_num = float(row.get("review_score_num") or 0.0)
        mf_num = int(row.get("must_fix_num") or 0)
        # Estimate gates at earlier milestones proportionally
        est_gates_at_ver = max(1, min(passed_gates, 2 + ver_idx * 2))
        p_est = _estimate_single_p_accept(
            base_rate=base_rate,
            review_score=(sc_num if sc_num > 0 else None),
            must_fix_count=mf_num,
            passed_gates=est_gates_at_ver,
            peer_win_share=(peer_win_share if row is tsv_rows[-1] else None),
        )
        prev_p = p_accept_series[-1] if p_accept_series else p_est
        delta_step = round(p_est - prev_p, 1)
        p_accept_series.append(p_est)

        what_str = _humanize_action(str(row.get("action_type") or ""), str(row.get("description") or ""), ui_lang)
        if ui_lang == "zh":
            if ver_idx == 0:
                how_str = f"锁定原稿 SHA-256 快照 · 待修项 {mf_num} · 初始预估接收率 {p_est:.1f}%"
            else:
                sign = "+" if delta_step >= 0 else ""
                reverted_note = f"（其间自动拦截回滚 {discarded_between} 次退化尝试）" if discarded_between > 0 else ""
                sc_note = f"盲审 {sc_num:.1f}/10 · " if sc_num > 0 else ""
                how_str = f"{sc_note}必改硬伤 {mf_num} · 接收率 {prev_p:.1f}% -> {p_est:.1f}% ({sign}{delta_step:.1f}%){reverted_note}"
        else:
            if ver_idx == 0:
                how_str = f"Locked v0 SHA-256 baseline · {mf_num} blockers · initial Est. P(Accept) {p_est:.1f}%"
            else:
                sign = "+" if delta_step >= 0 else ""
                reverted_note = f" ({discarded_between} regressive trial(s) auto-reverted)" if discarded_between > 0 else ""
                sc_note = f"blind score {sc_num:.1f}/10 · " if sc_num > 0 else ""
                how_str = f"{sc_note}{mf_num} blockers · P(Accept) {prev_p:.1f}% -> {p_est:.1f}% ({sign}{delta_step:.1f}%){reverted_note}"

        milestones.append(
            {
                "version": ver_tag,
                "commit": str(row.get("commit") or "-")[:8],
                "what_changed": what_str,
                "how_verified": how_str,
                "review_score": sc_num,
                "must_fix_count": mf_num,
                "p_accept_pct": p_est,
                "delta_p_accept_pct": delta_step,
                "discarded_before_this": discarded_between,
            }
        )
        discarded_between = 0
        ver_idx += 1

    # If no results.tsv rows exist yet, synthesize clean v0 baseline milestone
    if not milestones:
        rev_scores = review_state.get("scores") or review_state.get("score_history") or []
        latest_sc: float | None = None
        if rev_scores:
            last_s = rev_scores[-1]
            if isinstance(last_s, (int, float)):
                latest_sc = float(last_s)
            elif isinstance(last_s, dict) and isinstance(last_s.get("score"), (int, float)):
                latest_sc = float(last_s["score"])
        p0 = _estimate_single_p_accept(
            base_rate=base_rate,
            review_score=latest_sc,
            must_fix_count=active_must_fix,
            passed_gates=passed_gates,
            peer_win_share=peer_win_share,
        )
        if peer_cal_p is not None:
            p0 = round(peer_cal_p * 100.0, 1)
        p_accept_series = [p0]
        milestones.append(
            {
                "version": "v0",
                "commit": "baseline",
                "what_changed": ("锁定初始原稿基线 (v0)" if ui_lang == "zh" else "Locked initial manuscript baseline (v0)"),
                "how_verified": (
                    f"原稿已保留并完成 SHA-256 校验 · 当前进度 {readiness_pct}% · 录用概率估计 P(Accept) {p0:.1f}%"
                    if ui_lang == "zh"
                    else f"Original files SHA-256 locked · readiness {readiness_pct}% · Est. P(Accept) {p0:.1f}%"
                ),
                "review_score": latest_sc or 0.0,
                "must_fix_count": active_must_fix,
                "p_accept_pct": p0,
                "delta_p_accept_pct": 0.0,
                "discarded_before_this": 0,
            }
        )
    elif peer_cal_p is not None:
        cal_pct = round(peer_cal_p * 100.0, 1)
        p_accept_series[-1] = cal_pct
        milestones[-1]["p_accept_pct"] = cal_pct

    initial_p = p_accept_series[0]
    current_p = p_accept_series[-1]
    total_delta_p = round(current_p - initial_p, 1)
    current_version = milestones[-1]["version"]
    cal_basis = (
        ("peer-anchor 同侪盲审锚定" if ui_lang == "zh" else "peer-anchored cohort")
        if (pos_data or peer_win_share is not None)
        else (f"{venue} 基准录用率 {base_rate_pct}% + 门禁校准" if ui_lang == "zh" else f"{venue} base {base_rate_pct}% + gate/review calibration")
    )

    # 3. Honest, transparent Estimated Time Remaining (ETA)
    pending_gates_cnt = max(0, applicable_gates - passed_gates)
    open_wk_cnt = len(weaknesses)
    open_bl_cnt = len(open_backlog or [])
    st_up = str(work_state or "").upper()
    if readiness_pct >= 98 and active_must_fix == 0 and open_wk_cnt == 0 and open_bl_cnt == 0:
        eta_min = 0
        eta_short = "已就绪" if ui_lang == "zh" else "Ready"
        eta_display = "已达可投稿状态（0 分钟）" if ui_lang == "zh" else "Ready for submission export (0 min)"
    else:
        est_rounds = max(1, active_must_fix + max(open_wk_cnt, open_bl_cnt) + max(0, (pending_gates_cnt + 2) // 3))
        est_rounds = min(18, est_rounds)
        slurm_pad = 15 if st_up == "WAITING_SLURM" else 0
        low_min = max(4, int(round(est_rounds * 3.5)) + slurm_pad)
        high_min = max(low_min + 4, int(round(est_rounds * 5.5)) + slurm_pad)
        eta_min = (low_min + high_min) // 2
        eta_short = f"~{eta_min}m"
        if ui_lang == "zh":
            slurm_note = "（含 Slurm 作业排队）" if slurm_pad else ""
            eta_display = f"约 {low_min}–{high_min} 分钟（预计约 {est_rounds} 轮自动迭代）{slurm_note}"
        else:
            slurm_note = " (incl. Slurm queue)" if slurm_pad else ""
            eta_display = f"~{low_min}-{high_min} min (~{est_rounds} revision round(s)){slurm_note}"

    taste_echoes: list[dict[str, str]] = []
    echo_fp = workspace_dir / ".foundry" / "taste_echo_log.jsonl"
    if echo_fp.is_file():
        for ln in echo_fp.read_text(encoding="utf-8", errors="ignore").splitlines()[-10:]:
            if ln.strip():
                try:
                    taste_echoes.append(json.loads(ln))
                except ValueError:
                    pass

    return {
        "lang": ui_lang,
        "current_version": current_version,
        "work_state_human": format_work_state(work_state, lang=ui_lang),
        "readiness_pct": readiness_pct,
        "passed_gates": passed_gates,
        "total_gates": applicable_gates,
        "configured_gates": total_gates,
        "active_must_fix": active_must_fix,
        "remaining_steps": remaining_steps,
        "eta_minutes": eta_min,
        "eta_short": eta_short,
        "eta_display": eta_display,
        "venue_base_rate_pct": base_rate_pct,
        "initial_p_accept_pct": initial_p,
        "current_p_accept_pct": current_p,
        "delta_p_accept_pct": total_delta_p,
        "p_accept_series": p_accept_series,
        "p_accept_basis": cal_basis,
        "milestones": milestones,
        "discarded_trials_total": discarded_total,
        "discarded_recent_reasons": discarded_reasons[-3:],
        "taste_echo_events": taste_echoes[-3:],
        "taste_echo_total": len(taste_echoes),
    }


def format_progress_report(snapshot: dict[str, Any], project_filter: str = "", lang: str = "en", ascii_only: bool = False) -> str:
    """Render a crisp, zero-jargon executive progress & version history summary (`arsenal progress` / `arsenal history`)."""
    ui_lang = "zh" if lang == "zh" else "en"
    projects = snapshot.get("projects") or []
    if project_filter:
        projects = [p for p in projects if p["project_id"] == project_filter]

    if not projects:
        if ui_lang == "zh":
            return "当前尚无已纳管项目。进入论文目录运行 `arsenal check`（即时体检）或 `arsenal register`（锁定 v0 基线并开启进度追踪）。"
        return "No registered projects yet. Run `arsenal check` inside a paper folder for an instant audit, or `arsenal register` to track versions & P(Accept)."

    blocks: list[str] = []
    for p in projects:
        prog = p["progress"]
        bar = render_progress_bar(prog["readiness_pct"], width=18, ascii_only=ascii_only)
        arrow = "->" if ascii_only else "→"
        sign = "+" if prog["delta_p_accept_pct"] >= 0 else ""
        p_chain = f" {arrow} ".join(f"{v:.1f}%" for v in prog["p_accept_series"][-5:])

        if ui_lang == "zh":
            lines = [
                f"=== {p['title']} (`{p['project_id']}` · {p['target_venue']}) ===",
                f"  当前版本与状态     : {prog['current_version']} · {prog['work_state_human']}",
                f"  投稿完成度         : {bar}  （已过 {prog['passed_gates']}/{prog['total_gates']} 项门禁，待修硬伤 {prog['active_must_fix']} 处）",
                f"  预估接收率 P(Accept): {p_chain}  （累计 {sign}{prog['delta_p_accept_pct']:.1f}% · 依据：{prog['p_accept_basis']}）",
                f"  预估剩余时间 (ETA) : {prog.get('eta_display', '-')}",
                "  距可投稿还需       :",
            ]
            for idx, step in enumerate(prog["remaining_steps"], start=1):
                lines.append(f"    {idx}. {step}")
            lines.append("  大版本演进记录     :")
            for ms in prog["milestones"][-6:]:
                lines.append(f"    [{ms['version']}] {ms['what_changed']}")
                lines.append(f"         验证与提升：{ms['how_verified']}")
            if prog["discarded_trials_total"] > 0:
                lines.append(f"    （另已自动拦截并回滚 {prog['discarded_trials_total']} 次未达标或退化修改，不污染主干）")
            if prog.get("taste_echo_total", 0) > 0:
                last_r = (prog.get("taste_echo_events") or [{}])[-1].get("rule_id", "T0")
                lines.append(f"    （品味门禁回响：已累计拦截 {prog['taste_echo_total']} 次违反作者文风禁令的尝试，最近触发 `{last_r}`）")
        else:
            lines = [
                f"=== {p['title']} (`{p['project_id']}` · {p['target_venue']}) ===",
                f"  Current Version : {prog['current_version']} · {prog['work_state_human']}",
                f"  Readiness       : {bar}  ({prog['passed_gates']}/{prog['total_gates']} gates verified, {prog['active_must_fix']} blockers)",
                f"  Est. P(Accept)  : {p_chain}  ({sign}{prog['delta_p_accept_pct']:.1f}% vs v0 · {prog['p_accept_basis']})",
                f"  Est. Remaining  : {prog.get('eta_display', '-')}",
                "  Remaining to Submission-Ready:",
            ]
            for idx, step in enumerate(prog["remaining_steps"], start=1):
                lines.append(f"    {idx}. {step}")
            lines.append("  Major Version History:")
            for ms in prog["milestones"][-6:]:
                lines.append(f"    [{ms['version']}] {ms['what_changed']}")
                lines.append(f"         Verified: {ms['how_verified']}")
            if prog["discarded_trials_total"] > 0:
                lines.append(f"    ({prog['discarded_trials_total']} regressive trial(s) automatically reverted in background)")
            if prog.get("taste_echo_total", 0) > 0:
                last_r = (prog.get("taste_echo_events") or [{}])[-1].get("rule_id", "T0")
                lines.append(f"    (PI Taste Ratchet intercepted {prog['taste_echo_total']} style regression(s); latest: `{last_r}`)")

        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)
