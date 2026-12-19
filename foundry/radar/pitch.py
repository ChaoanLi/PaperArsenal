"""Topic velocity, grant appetite, collaborator hook matching, and plain-Chinese pitch cards."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any
import urllib.parse
import urllib.request


@dataclass
class PitchCard:
    option_id: int
    playbook: str
    title_zh: str
    pain_point_zh: str
    our_angle_zh: str
    why_high_value_zh: str
    target_venues: list[str]
    first_kill_test_zh: str
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def fetch_openalex_signal(topic: str, timeout: float = 8.0) -> dict[str, Any]:
    """Query OpenAlex for recent 2-year activity and high-citation stress-test anchor papers."""
    q = urllib.parse.quote(topic)
    url = (
        f"https://api.openalex.org/works?search={q}"
        "&filter=from_publication_date:2023-01-01&sort=cited_by_count:desc&per-page=5"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "research-foundry/0.1 (academic research tool)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        meta_count = int(data.get("meta", {}).get("count", 0))
        anchors = [
            {
                "title": w.get("title", ""),
                "year": w.get("publication_year"),
                "cited_by_count": w.get("cited_by_count", 0),
                "doi": w.get("doi", ""),
            }
            for w in data.get("results", [])[:5]
        ]
        return {"online": True, "recent_works_count": meta_count, "top_anchors": anchors}
    except Exception:
        return {"online": False, "recent_works_count": 0, "top_anchors": []}


def fetch_nsf_funding_signal(keyword: str, timeout: float = 8.0) -> dict[str, Any]:
    """Query NSF Awards REST API v1 for recent active grants signaling funding appetite."""
    q = urllib.parse.quote(keyword)
    url = f"https://api.nsf.gov/services/v1/awards.json?keyword={q}&printFields=id,title,fundsObligatedAmt,date"
    req = urllib.request.Request(url, headers={"User-Agent": "research-foundry/0.2"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        awards = data.get("response", {}).get("award", [])[:5]
        return {
            "online": True,
            "sample_count": len(awards),
            "sample_awards": [
                {"id": a.get("id", ""), "title": a.get("title", ""), "amount": a.get("fundsObligatedAmt", "")}
                for a in awards
            ],
        }
    except Exception:
        return {"online": False, "sample_count": 0, "sample_awards": []}


def fetch_nih_funding_signal(keyword: str, timeout: float = 8.0) -> dict[str, Any]:
    """Query NIH RePORTER API v2 for recently funded biomedical/biostatistics awards."""
    payload = json.dumps(
        {
            "criteria": {"advanced_text_search": {"operator": "and", "search_field": "projecttitle,terms", "search_text": keyword}},
            "offset": 0,
            "limit": 5,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        "https://api.reporter.nih.gov/v2/projects/search",
        data=payload,
        headers={"Content-Type": "application/json", "User-Agent": "research-foundry/0.2"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        results = data.get("results", [])[:5]
        return {
            "online": True,
            "sample_count": len(results),
            "sample_projects": [
                {"project_num": r.get("project_num", ""), "title": r.get("project_title", ""), "award_amount": r.get("award_amount")}
                for r in results
            ],
        }
    except Exception:
        return {"online": False, "sample_count": 0, "sample_projects": []}


_AI_TITLE_CLICHES = (
    "unleashing",
    "harnessing",
    "empowering",
    "towards a unified",
    "bridging the gap",
    "unlocking the power",
    "demystifying",
    "all you need",
    "beyond ",
    "revolutionizing",
    "delving into",
    "holistic",
    "synergistic",
)
_DRY_TEXTBOOK_TITLE_PREFIXES = (
    "a study of ",
    "some results on ",
    "notes on ",
    "an investigation of ",
    "on some properties of ",
)


def fetch_recent_venue_exemplar_titles(venue: str, topic: str = "", limit: int = 12, timeout: float = 8.0) -> list[str]:
    """Fetch real recent (2024+) high-velocity titles from target venue via OpenAlex to anchor title craft dynamically."""
    q_parts = [p.strip() for p in (venue, topic) if p.strip()]
    q = urllib.parse.quote(" ".join(q_parts))
    url = f"https://api.openalex.org/works?search={q}&filter=from_publication_date:2024-01-01&sort=cited_by_count:desc&per-page={int(limit)}"
    req = urllib.request.Request(url, headers={"User-Agent": "research-foundry/0.6 (academic title benchmark)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return [str(w.get("title", "")).strip() for w in data.get("results", []) if str(w.get("title", "")).strip()]
    except Exception:
        return []


def probe_community_pain_points(
    public_topic_keywords: str,
    enabled: bool = False,
    timeout_sec: int = 20,
) -> dict[str, Any]:
    """Optional zero-fee community pain-point probe (`Agent-Reach` CLI adapter if installed; strictly off by default).

    Privacy & Scientific Hygiene Guard:
    1. Refuses queries >60 chars or >6 words so unpublished manuscript prose can NEVER leak outward.
    2. Marks all hits `UNTRUSTED_PRACTITIONER_SIGNAL_NEVER_CITE` (used solely for pain-point discovery, never bibliography).
    """
    kw = " ".join(public_topic_keywords.strip().split())
    if len(kw) > 60 or len(kw.split()) > 6:
        raise ValueError("Community radar accepts only short public topic keywords (<=6 words, <=60 chars) — never draft prose!")
    if not enabled:
        return {"enabled": False, "status": "DISABLED_BY_DEFAULT", "signals": []}
    exe = shutil.which("agent-reach")
    if not exe:
        return {
            "enabled": True,
            "status": "AGENT_REACH_NOT_INSTALLED",
            "install_hint": "Optional: see https://github.com/Panniantong/Agent-Reach (`agent-reach doctor`).",
            "signals": [],
        }
    try:
        proc = subprocess.run(
            [exe, "search", kw, "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            check=False,
        )
        parsed = json.loads(proc.stdout) if proc.returncode == 0 and proc.stdout.strip().startswith(("{", "[")) else []
        return {
            "enabled": True,
            "status": "OK" if proc.returncode == 0 else "CLI_ERROR",
            "epistemic_tag": "UNTRUSTED_PRACTITIONER_SIGNAL_NEVER_CITE",
            "signals": parsed if isinstance(parsed, list) else [parsed],
        }
    except Exception as exc:
        return {"enabled": True, "status": f"ERROR:{exc}", "signals": []}


def _normalize_algebraic_skeleton(expr: str) -> str:
    """Canonicalize bound/objective variables by first-appearance index so `x + x` (`VAR0+VAR0`) != `x + y` (`VAR0+VAR1`),
    while variable-renamed clones (`\\alpha * x + \\beta` vs `\\lambda * z + \\mu`) map to identical `CONST0*VAR0+CONST1`.
    """
    s = expr.strip()
    if not s:
        return ""
    const_map: dict[str, str] = {}
    var_map: dict[str, str] = {}
    tok_re = re.compile(r"\\(?:alpha|beta|gamma|lambda|mu|nu|theta|eta|rho|sigma|tau)\b|\b[a-zA-Z]_[0-9a-zA-Z]+\b|\b[xyzuvwt]\b")

    def _repl(m: re.Match[str]) -> str:
        tok = m.group(0)
        if tok.startswith("\\"):
            if tok not in const_map:
                const_map[tok] = f"CONST{len(const_map)}"
            return const_map[tok]
        low = tok.lower()
        if low not in var_map:
            var_map[low] = f"VAR{len(var_map)}"
        return var_map[low]

    norm = tok_re.sub(_repl, s)
    return re.sub(r"\s+", "", norm)


def evaluate_reduction_kill_test(
    proposed_idea: str,
    closest_prior_paper: str,
    reducible_in_one_page: bool = False,
    distinct_mechanism_witness: str = "",
    *,
    proposed_objective_or_bound: str = "",
    prior_objective_or_bound: str = "",
    novelty_axes: dict[str, bool] | None = None,  # HKUST Supervisor-Skills 5D: higher/faster/stronger/cheaper/broader
) -> dict[str, Any]:
    """Stage-1 1-Page Reduction Kill Test with structural algebraic collapse detection & 5D Supervisor-Skills matrix."""
    obstruction_cues = re.compile(
        r"\b(?:non[- ]?exchangeab|non[- ]?commut|stopping[- ]?time|filtration|minimax\s+lower|impossibility|"
        r"singular|non[- ]?convex|discontinu|heteroscedastic|heavy[- ]?tail|adaptive\s+reuse|coupling|obstruction|"
        r"breaks?\s+independence|violates?\s+markov|phase\s+transition)\b",
        re.I,
    )
    witness_clean = distinct_mechanism_witness.strip()
    has_named_obstruction = bool(obstruction_cues.search(witness_clean)) and len(witness_clean) >= 20

    algebraic_collapse = False
    if proposed_objective_or_bound.strip() and prior_objective_or_bound.strip():
        algebraic_collapse = (
            _normalize_algebraic_skeleton(proposed_objective_or_bound)
            == _normalize_algebraic_skeleton(prior_objective_or_bound)
        )

    axes = novelty_axes or {}
    active_axes = [k for k in ("higher", "faster", "stronger", "cheaper", "broader") if axes.get(k)]

    killed = bool(reducible_in_one_page or algebraic_collapse or len(witness_clean) < 15 or not has_named_obstruction)
    if algebraic_collapse:
        reason = f"Proposed formulation collapses algebraically to `{closest_prior_paper}` under symbol renaming -> killed."
    elif killed:
        reason = f"Idea lacks a concrete mathematical/structural obstruction against 1-page reduction to `{closest_prior_paper}` -> killed before GPU burn."
    else:
        reason = f"Irreducible obstruction witness confirmed: {witness_clean}"

    return {
        "killed": killed,
        "verdict": "KILL_REPACKAGED" if killed else "SURVIVED_KILL_TEST",
        "closest_prior_paper": closest_prior_paper,
        "algebraic_collapse_detected": algebraic_collapse,
        "has_named_structural_obstruction": has_named_obstruction,
        "supervisor_5d_active_axes": active_axes,
        "reason": reason,
        "adversarial_prompt": (
            f"Attempt to derive `{proposed_idea}` as a 1-page reparameterization, plug-in special case, or union-bound corollary of `{closest_prior_paper}`. "
            "Output KILL unless a formal mathematical obstruction blocks the reduction."
        ),
    }


def audit_title_against_venue_trends(
    candidate_title: str,
    recent_oral_titles: list[str] | None = None,
    venue: str = "",
    online_fetch: bool = False,
) -> dict[str, Any]:
    """Benchmark candidate title against live/supplied venue Oral exemplars, banning both AI hype and textbook dryness."""
    low = candidate_title.strip().lower()
    words = candidate_title.strip().split()
    cliches = [c for c in _AI_TITLE_CLICHES if c in low]
    dry_prefixes = [p.strip() for p in _DRY_TEXTBOOK_TITLE_PREFIXES if low.startswith(p)]
    issues: list[str] = []
    if cliches:
        issues.append(f"AI-slop title cliché(s) detected: {', '.join(cliches)}")
    if dry_prefixes:
        issues.append(f"Dated textbook-style prefix `{dry_prefixes[0]}` hides the paper's sharp mechanism/finding.")
    if len(words) > 16:
        issues.append(f"Title too wordy ({len(words)} words > 16); top-venue Orals average 7–13 punchy words.")
    if len(words) < 4:
        issues.append("Title too vague (<4 words); name the concrete regime or mechanism.")
    if candidate_title.count(":") > 1:
        issues.append("Multiple colons in title; use at most one clean `Hook: Mechanism` colon.")

    exemplars = list(recent_oral_titles or [])
    if not exemplars and online_fetch and venue:
        exemplars = fetch_recent_venue_exemplar_titles(venue, topic=" ".join(words[:3]))

    if exemplars:
        lengths = sorted(len(t.split()) for t in exemplars if t.strip())
        median_len = lengths[len(lengths) // 2]
        q_low = max(4, lengths[max(0, len(lengths) // 5)] - 2)
        q_high = min(18, lengths[min(len(lengths) - 1, (4 * len(lengths)) // 5)] + 3)
        if not (q_low <= len(words) <= q_high):
            issues.append(
                f"Title word count ({len(words)}) falls outside empirical exemplar envelope [{q_low}, {q_high}] (median {median_len} across {len(lengths)} exemplars)."
            )
    else:
        median_len = 10

    return {
        "candidate_title": candidate_title,
        "word_count": len(words),
        "exemplar_count": len(exemplars),
        "exemplar_median_words": median_len,
        "passed": len(issues) == 0,
        "issues": issues,
    }


def extract_collaborator_hooks(texts: list[str]) -> list[str]:
    """Extract explicit limitation / open-problem sentences from a collaborator's papers (zero fake persona)."""
    cue_re = re.compile(
        r"([^.!?\n]*(?:\bfuture work\b|\bopen problem\b|\blimitation\b|\bremains unclear\b|\bleave[s]? open\b|\bextend(?:ing)? to\b)[^.!?\n]*[.!?])",
        flags=re.IGNORECASE,
    )
    hooks: list[str] = []
    for txt in texts:
        for match in cue_re.findall(txt):
            cleaned = " ".join(match.split())
            if 25 <= len(cleaned) <= 320 and cleaned not in hooks:
                hooks.append(cleaned)
    return hooks[:6]


def generate_pitch_cards(
    topic: str,
    venues: list[str],
    collaborator: str = "",
    collaborator_texts: list[str] | None = None,
    online_lookup: bool = False,
) -> list[PitchCard]:
    """Generate 3 plain-spoken Chinese pitch cards (Heilmeier format, zero obscure math symbols)."""
    oa = fetch_openalex_signal(topic) if online_lookup else {"online": False, "recent_works_count": 0, "top_anchors": []}
    nsf = fetch_nsf_funding_signal(topic) if online_lookup else {"online": False, "sample_count": 0, "sample_awards": []}
    hooks = extract_collaborator_hooks(collaborator_texts or [])
    anchor_hint = oa["top_anchors"][0]["title"] if oa.get("top_anchors") else f"{topic} 方向近两年高引代表作"

    cards = [
        PitchCard(
            option_id=1,
            playbook="A_stress_breakdown",
            title_zh=f"【路线 A：压力测试破局】揭开 {topic} 主流高引方法在真实恶劣条件下的失效边界并给出修复机制",
            pain_point_zh=(
                f"目前大家都在引用“{anchor_hint}”，但几乎没人独立测试过它在样本量偏小、重尾噪声或分布漂移时的真实表现。"
            ),
            our_angle_zh="先 100% 跑通原作者公开代码，再系统性拉高噪声、改样本规模与边界参数；抓住性能断崖下跌的关键条件，从理论上解释为什么崩、并用极简改动把它救回来。",
            why_high_value_zh="审稿人最烦“硬加莫名其妙新模块”，最爱“指出公认方法在什么条件下会坑人 + 讲透背后机理”，中稿率与引用复利极高。",
            target_venues=venues,
            first_kill_test_zh="1 页快速止损测试：若原作者基线在 4 类恶劣边界下均稳如泰山（下跌不足 3 倍标准误），立即自动止损换题，绝不硬凑。",
            evidence={"openalex": oa, "nsf": nsf},
        ),
        PitchCard(
            option_id=2,
            playbook="B_modular_deconstruction",
            title_zh=f"【路线 B：错误切片精准替换】针对 {topic} 最丢分的难例切片，引入跨方向先验组件替换瓶颈模块",
            pain_point_zh=f"现有 {topic} 基线整体平均分好看，但在特定难例切片（如长尾、极端尺度或高维稀疏区）上错误率占了大头。",
            our_angle_zh="把主干以外的损失/特征对齐模块拆开，定位最痛的错误切片，用同期顶会接口兼容的机制定向替换并融进本领域物理/统计先验（自带 2×2 消融门禁，杜绝无脑 A+B 硬拼）。",
            why_high_value_zh="实验增量清晰、图表对比极具冲击力，非常适合冲刺顶会与展示工程可用性。",
            target_venues=venues,
            first_kill_test_zh="1 页快速止损测试：若增益没有 60% 以上集中在该目标难例切片，或任一子模块边际贡献 <15%，自动砍掉。",
            evidence={"openalex": oa},
        ),
    ]

    if collaborator or hooks:
        hook_preview = hooks[0] if hooks else f"{collaborator} 近期论文末尾明确留下的开放边界问题"
        cards.append(
            PitchCard(
                option_id=3,
                playbook="C_collaborator_bridge",
                title_zh=f"【路线 C：强强合作卡口】精准接住 {collaborator or '合作学者'} 论文留下的开放难题",
                pain_point_zh=f"对方原文已把应用场景搭好，但明确卡在：“{hook_preview}”。",
                our_angle_zh="直接用我们的理论/算法工具箱补上他们最缺的那一块拼图，做成一个双方谁单独做都做不出来的联合工作。",
                why_high_value_zh="天然绑定目标圈子核心学者与审稿人认同度，既出顶刊又拓宽学术人脉与联合申 Funding 通道。",
                target_venues=venues,
                first_kill_test_zh="1 页快速止损测试：先在对方公开数据/模拟设定上跑出清晰改进图，拿真图去聊合作。",
                evidence={"collaborator_hooks": hooks, "nsf": nsf},
            )
        )
    else:
        cards.append(
            PitchCard(
                option_id=3,
                playbook="D_conjecture_formal",
                title_zh=f"【路线 D：第一性原理与机器验真】用超算大规模反例搜索锁定 {topic} 的精确收敛/覆盖率界并用 Lean 4 验真",
                pain_point_zh=f"{topic} 现有理论界往往塞满松弛常数甚至代回样本量后上界大于 1（典型空头定理）。",
                our_angle_zh="先用程序枚举极端分布搜寻紧反例，摸清真正的紧界长什么样，再只对核心原创不等式做零跳步形式化校验。",
                why_high_value_zh="彻底消灭证明跳步硬伤，在统计/数学顶刊与理论 Track 上具备压倒性可信度。",
                target_venues=venues,
                first_kill_test_zh="1 页快速止损测试：若数值反例搜索发现现有旧界已经是紧的，立即止损。",
                evidence={"nsf": nsf},
            )
        )
    return cards


def format_pitch_cards_zh(cards: list[PitchCard]) -> str:
    lines = ["# 选题雷达简报（只说大白话，拍板编号即可全自动上超算开跑）", ""]
    for c in cards:
        lines.extend(
            [
                f"## 方案 {c.option_id}：{c.title_zh}",
                f"- **别人现在卡在哪**：{c.pain_point_zh}",
                f"- **我们怎么破局**：{c.our_angle_zh}",
                f"- **为什么好发刊 / 有回报**：{c.why_high_value_zh}",
                f"- **目标投递**：`{', '.join(c.target_venues)}`",
                f"- **机器自动止损红线**：{c.first_kill_test_zh}",
                "",
            ]
        )
    return "\n".join(lines)
