"""First-Principles 5-Tier Authority Hierarchy, Monotonic Style/Taste Ratchet & PI Intent Echo Ledger.

Backward-Induction Design Principle:
    5-Year Scholarly Citations
      -> Acceptance by Target-Venue AC / AE / Referees
        -> Manuscript & Reproducible Code as the Sole Product
          -> PI's Scientific Will & Taste

To prevent rule dilution ("good advice drowned out by conflicting generic tips"), every rule and
external reference in PaperArsenal is assigned to a strict precedence tier (`T0 > T1 > T2 > T3 > T4`).
Lower tiers are mathematically forbidden from overriding higher tiers, and execution harnesses (`T3`)
are strictly isolated from manuscript prose style.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import time
from typing import Any


AUTHORITY_PYRAMID: list[dict[str, Any]] = [
    {
        "tier": "T0",
        "name": "Constitutional Scientific Integrity & Explicit PI Will",
        "name_zh": "第 0 级 · 科学真实性底线与 PI 明确意志（最高宪法级，不可逾越）",
        "overrides": ["T1", "T2", "T3", "T4"],
        "Backward_Induction_Role": "Prevents fatal credibility collapse, desk-rejection, and violations of author ownership.",
        "rules": [
            "T0-IMMUTABLE-V0: Never modify files outside `.arsenal/` and `.foundry/` without explicit `arsenal git promote --apply`; `layout_only` projects are strictly read-only.",
            "T0-FACTUAL-DECIMAL: Every prose number/percentage must match JSON/CSV experiment outputs (`Decimal`-exact); preserve negative/null boundary findings honestly.",
            "T0-THEOREM-FIDELITY: Preserve 100% of `theorem`/`lemma`/`proposition`/`assumption` math & quantifiers during prose or Math-Diet edits; Lean 4 `#print axioms` must be free of `sorryAx`.",
            "T0-PRIMARY-CITATION: Cite only primary full-text verified claims with exact page/theorem locators; never launder secondary citations.",
            "T0-PI-ANTI-AI-TASTE: Hard monotonic ban on adding rhetorical questions (`?`) to Abstract/Introduction, chopping Introductions into `\\paragraph{Why...}` mini-headings, coining hyphenated buzzwords, inserting AI clichés or promotional copula-avoiding verbs (`delve`, non-statistical `pivotal`, `unleashing`, `unlocking`, `boasts`, `harnesses`, `spearheads`, `stands as a`, `tapestry`, `seamlessly`), chaining `>=2` semicolons per sentence, adding defensive disclaimers, or over-correcting formal prose into colloquialisms/contractions or rewriting Methods passive voice into repetitive first-person narrative.",
        ],
    },
    {
        "tier": "T1",
        "name": "Empirical Recent Target-Venue Accepted `.tex` Exemplars",
        "name_zh": "第 1 级 · 目标顶会/顶刊最新录用真论文 `.tex` 实证规范（压制一切泛化博客建议）",
        "overrides": ["T2", "T3", "T4"],
        "Backward_Induction_Role": "Matches the actual structural, typographic, and rhetorical expectations of THIS venue's current referees and ACs/AEs.",
        "rules": [
            "T1-ABSTRACT-PLAIN-TEXT: In ICML/NeurIPS/ICLR/ACL/Management Science (and whenever peer `.tex` exemplars have 0 Abstract math), keep the Abstract free of inline `$...$` symbols and raw asymptotics; state scaling laws in plain English + concrete numbers.",
            "T1-INTRO-CADENCE: Match target-venue Introduction paragraph flow (`0` `\\paragraph` headings in theory/stats ICML & JASA papers; natural cohesive paragraphs ending in `Contributions`).",
            "T1-MACRO-BUDGET: Calibrate main-body section count (e.g. 5–7 sections in JASA/ICML) and group large Supplements behind a `<=5`-entry Proof & Supplement Navigator.",
        ],
    },
    {
        "tier": "T2",
        "name": "Master Scholar & Lab Craft Standards (Task-Filtered)",
        "name_zh": "第 2 级 · 领域公认大师与顶级课题组规范（按当前任务精准注入，拒绝全量灌水）",
        "overrides": ["T3", "T4"],
        "Backward_Induction_Role": "Maximizes 5-year reader comprehension, theorem reusability, and visual/table trust once accepted.",
        "sources_by_task": {
            "prose_and_proofs": [
                "Terence Tao (strategic proof roadmap before heavy algebra; motivated definitions; clean lemma isolation; prose bridges outside locked theorems)",
                "Paul Halmos / Knuth–Larrabee–Roberts / Nicholas Higham (precise mathematical prose, active transitions)",
                "George Gopen & Judith Swan (reader expectation, topic & stress positions)",
                "Princeton Zhuang Liu Lab (`zlab-princeton-internal/writing-guide`: self-sufficient topic sentences, parallel comparisons — subordinate to T1 venue `.tex` norms)",
            ],
            "figures_and_tables": [
                "Princeton Zhuang Liu Lab (`zlab-princeton-internal/figure-guide`: self-contained figure + caption)",
                "Kaiming He MAE/ResNet & Simon Fear `booktabs`+`siunitx` (no vertical lines, no `\\resizebox`, muted Oracle row, `gray!12` default ablation setting, statistical significance guard on bolding)",
                "Claus Wilke, Nicolas Rougier & Okabe-Ito (vector PDF, Type-1/42 fonts, consistent CVD-safe accent color for Ours)",
            ],
            "experiments_and_code": [
                "Richard Hamming & Uri Alon (falsification-first high-leverage experiments; stress-test mechanism discovery)",
                "Tim Morris et al. (2019 ADEMP simulation protocol) & Cynthia Dwork (Reusable Holdout)",
                "Patrick Mineault (*Good Research Code*: single authoritative core implementation, paper-to-code hyperparameter parity)",
                "Simon Peyton Jones (5-year citation hook: named theorem or 3-line reusable package API)",
            ],
        },
    },
    {
        "tier": "T3",
        "name": "Autonomous Execution & Verification Harnesses (Invisible to Manuscript Prose)",
        "name_zh": "第 3 级 · 自主迭代与防遗忘工程底座（仅管调度与核验，严禁污染论文文风）",
        "overrides": ["T4"],
        "Backward_Induction_Role": "Turns compute and tokens into monotonic manuscript improvement without stalling, amnesia, or self-praise.",
        "sources": [
            "`karpathy/autoresearch` (isolated Git worktree `keep`/`discard` ratchet)",
            "`wanshuiyin/Auto-claude-code-research-in-sleep` (ARIS cross-vendor blind review & persistent `REVIEW_STATE.json`)",
            "`steveyegge/beads` (SQLite DAG task persistence & autonomous task splitting)",
            "Blind comparison with a fixed target-venue cohort",
            "Cardiff 6-file protocol & persistent `litdb.sqlite` (evidence matrix & cold-session fact audit)",
        ],
    },
    {
        "tier": "T4",
        "name": "Community Preflight Checklists & Submission Heuristics",
        "name_zh": "第 4 级 · 社区常见雷区体检与投稿路由辅助（仅作定稿前筛查，遇 T0–T2 冲突自动静默）",
        "overrides": [],
        "Backward_Induction_Role": "Prevents avoidable desk-rejects and reviewer routing mismatches at final packaging.",
        "sources": [
            "OpenReview / TPMS keyword & cover-letter routing checks",
            "`google-research/arxiv-latex-cleaner` comment scrubbing & arXiv 14:01 ET visibility checklist",
            "Community anti-slop checklists (banned datasets, emoji-free READMEs, pre-staged Rebuttal bank)",
        ],
    },
]

_ZERO_ABSTRACT_MATH_VENUES = {
    "icml",
    "neurips",
    "iclr",
    "acl",
    "emnlp",
    "naacl",
    "cvpr",
    "iccv",
    "eccv",
    "kdd",
    "www",
    "aaai",
    "ijcai",
    "management science",
    "ms",
    "operations research",
}

_AI_CLICHE_RE = re.compile(
    r"\b(?:delve|delves|delving|tapestry|unleash(?:es|ed|ing)?|unlock(?:s|ed|ing)?(?!\s+(?:the\s+)?(?:mutex|lock|thread|semaphore)\b)|"
    r"demystifying|seamlessly|boasts?|boasting|harness(?:es|ed|ing)?|spearhead(?:s|ed|ing)?|"
    r"stands?\s+as\s+an?|serves?\s+as\s+an?\s+(?:testament|cornerstone|linchpin|pillar|catalyst|beacon|panacea)|"
    r"testament\s+to|realm\s+of|paradigm\s+shift|game[- ]changing|revolutionary)\b"
    r"|(?<!asymptotically\s)(?<!exact\s)\bpivotal\b(?!\s+(?:quantit(?:y|ies)|statistics?|bootstraps?|inference|distributions?|methods?|tests?|variables?|pivots?)\b)",
    flags=re.IGNORECASE,
)

_DEFENSIVE_DISCLAIMER_RE = re.compile(
    r"\b(?:it\s+is\s+important\s+to\s+note\s+that|it\s+should\s+be\s+noted\s+that|"
    r"it\s+is\s+worth\s+noting\s+that|needless\s+to\s+say)\b",
    flags=re.IGNORECASE,
)

_INLINE_MATH_COUNT_RE = re.compile(r"(?<!\\)\$[^$]+(?<!\\)\$|\\\([^\)]+\\\)")


def _strip_tex_comments(tex: str) -> str:
    return re.sub(r"(?<!\\)%[^\n]*", "", tex)


def _extract_abstract_and_intro(clean_tex: str) -> tuple[str, str]:
    abs_m = re.search(r"\\begin\s*\{\s*abstract\s*\}(.*?)\\end\s*\{\s*abstract\s*\}", clean_tex, flags=re.S | re.I)
    abstract_txt = abs_m.group(1) if abs_m else ""

    intro_m = re.search(
        r"\\section\*?(?:\s*\[[^\]]*\])?\s*\{\s*(?:1\.?\s*)?Introduction[^}]*\}(.*?)(?=\\section\*?(?:\s*\[[^\]]*\])?\s*\{|\\appendix\b|\\end\s*\{\s*document\s*\}|$)",
        clean_tex,
        flags=re.S | re.I,
    )
    intro_txt = intro_m.group(1) if intro_m else ""
    return abstract_txt, intro_txt


def _strip_math_and_citations_for_punctuation(tex_segment: str) -> str:
    s = re.sub(r"\\begin\s*\{\s*(?:equation|align|gather|multline|eqnarray)\*?\s*\}.*?\\end\s*\{\s*(?:equation|align|gather|multline|eqnarray)\*?\s*\}", " ", tex_segment, flags=re.S)
    s = re.sub(r"\\\[.*?\\\]", " ", s, flags=re.S)
    s = _INLINE_MATH_COUNT_RE.sub(" MATH ", s)
    s = re.sub(r"\\(?:cite|citep|citet|parencite|textcite|ref|eqref|cref|Cref|label|url|href)\*?\s*(?:\[[^\]]*\]\s*)*\{[^}]*\}", " REF ", s)
    return s


def measure_manuscript_taste_profile(tex_source: str) -> dict[str, int]:
    """Compute deterministic T0/T1 style & anti-AI taste metrics on a LaTeX manuscript."""
    clean = _strip_tex_comments(tex_source)
    abs_txt, intro_txt = _extract_abstract_and_intro(clean)
    abs_prose = _strip_math_and_citations_for_punctuation(abs_txt)
    intro_prose = _strip_math_and_citations_for_punctuation(intro_txt)
    full_prose = _strip_math_and_citations_for_punctuation(clean)

    abs_q = abs_prose.count("?")
    intro_q = intro_prose.count("?")
    abs_math = len(_INLINE_MATH_COUNT_RE.findall(abs_txt))
    intro_para = len(re.findall(r"\\(?:sub(?:sub)?section|(?:sub)?paragraph)\*?(?:\s*\[[^\]]*\])?\s*\{", intro_txt))
    intro_why_para = len(
        re.findall(r"\\(?:sub(?:sub)?section|(?:sub)?paragraph|textbf)\*?(?:\s*\[[^\]]*\])?\s*\{\s*Why\b", intro_txt, flags=re.I)
    )
    ai_cliches = len(_AI_CLICHE_RE.findall(full_prose))
    defensive = len(_DEFENSIVE_DISCLAIMER_RE.findall(full_prose))

    semi_chains = 0
    for sent in re.split(r"(?<=[.!?])\s+|\n\s*\n", full_prose):
        if sent.count(";") >= 2:
            semi_chains += 1

    return {
        "abstract_question_marks": abs_q,
        "intro_question_marks": intro_q,
        "abstract_inline_math": abs_math,
        "intro_paragraph_headings": intro_para,
        "intro_why_headings": intro_why_para,
        "ai_cliche_words": ai_cliches,
        "defensive_disclaimers": defensive,
        "semicolon_chain_sentences": semi_chains,
    }


def record_taste_echo_event(project_dir: Path | None, rule_id: str, action: str, detail: str) -> bool:
    """Append an auditable PI-will echo receipt to `<project>/.foundry/taste_echo_log.jsonl`."""
    if project_dir is None:
        return False
    out_fp = project_dir / ".foundry" / "taste_echo_log.jsonl"
    out_fp.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "ts_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "rule_id": rule_id,
        "action": action,
        "detail": detail[:500],
    }
    with out_fp.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
    return True


def verify_monotonic_style_and_taste_ratchet(
    before_tex: str,
    after_tex: str,
    *,
    venue: str = "ICML",
    peer_fp: dict[str, Any] | None = None,
    allow_question_directive: bool = False,
    project_dir: Path | None = None,
) -> dict[str, Any]:
    """Hard T0/T1 monotonic ratchet blocking candidate revisions that degrade prose taste or violate PI bans.

    Guarantees an autonomous revision (including greenfield drafts from an empty baseline!) can NEVER sneak
    rhetorical `?` questions into Abstract/Introduction, chop an Introduction into `Why...` mini-headings,
    stuff `$...$` math into plain-text venue Abstracts, or inject `delve`/`pivotal` AI clichés and semicolon chains.
    """
    if not after_tex.strip():
        return {"passed": True, "violations": [], "echo_receipts_written": 0, "before": {}, "after": {}}

    a = measure_manuscript_taste_profile(after_tex)
    b = measure_manuscript_taste_profile(before_tex) if before_tex.strip() else {k: 0 for k in a}
    violations: list[dict[str, str]] = []

    # 1. T0-PI-ANTI-AI-TASTE: Never add rhetorical questions `?` to Abstract or Introduction!
    if a["abstract_question_marks"] > b["abstract_question_marks"]:
        violations.append(
            {
                "rule_id": "T0-NO-ABSTRACT-QUESTIONS",
                "message": (
                    f"Added rhetorical question mark(s) `?` in Abstract ({b['abstract_question_marks']} -> {a['abstract_question_marks']}). "
                    "State the problem and result declaratively."
                ),
            }
        )
    if not allow_question_directive and a["intro_question_marks"] > b["intro_question_marks"]:
        violations.append(
            {
                "rule_id": "T0-NO-INTRO-QUESTIONS",
                "message": (
                    f"Added rhetorical question mark(s) `?` in Introduction ({b['intro_question_marks']} -> {a['intro_question_marks']}). "
                    "PI taste & top-venue exemplars prohibit adding rhetorical question barrages; convert to declarative prose."
                ),
            }
        )

    # 2. T0/T1: Never add `Why...` headings or fragment Introduction into new `\paragraph` blocks!
    if a["intro_why_headings"] > b["intro_why_headings"]:
        violations.append(
            {
                "rule_id": "T0-NO-WHY-SUBHEADINGS",
                "message": (
                    f"Added `Why...` mini-heading(s) in Introduction ({b['intro_why_headings']} -> {a['intro_why_headings']}). "
                    "Develop the Introduction through cohesive paragraphs without PPT-style `Why...` prompts."
                ),
            }
        )
    elif a["intro_paragraph_headings"] > max(b["intro_paragraph_headings"], 1):
        violations.append(
            {
                "rule_id": "T1-NO-INTRO-FRAGMENTATION",
                "message": (
                    f"Increased Introduction `\\paragraph` mini-headings ({b['intro_paragraph_headings']} -> {a['intro_paragraph_headings']}). "
                    "Keep Introduction prose continuous (at most a closing `Contributions` heading)."
                ),
            }
        )

    # 3. T1: Never add inline `$...$` math to Abstract in plain-text-abstract venues (ICML/NeurIPS/ICLR/ACL/MS or peer n_zero == k)
    v_norm = venue.strip().lower()
    peer_zero_abs_math = False
    if isinstance(peer_fp, dict) and int(peer_fp.get("k_effective", 0)) >= 3:
        k_eff = int(peer_fp["k_effective"])
        f01 = ((peer_fp.get("features") or {}).get("f01_abs_inline_math") or {})
        peer_zero_abs_math = int(f01.get("n_zero", 0)) >= max(2, (3 * k_eff) // 4)
    enforce_zero_abs_math = any(vk in v_norm for vk in _ZERO_ABSTRACT_MATH_VENUES) or peer_zero_abs_math
    if enforce_zero_abs_math and a["abstract_inline_math"] > b["abstract_inline_math"]:
        violations.append(
            {
                "rule_id": "T1-NO-ABSTRACT-MATH-INJECTION",
                "message": (
                    f"Added inline `$...$` math formula(s) to `{venue}` Abstract ({b['abstract_inline_math']} -> {a['abstract_inline_math']}). "
                    "Express rates and relationships in plain English + concrete numbers for OpenReview/referee readability."
                ),
            }
        )

    # 4. T0: Never inject AI clichés, defensive throat-clearing, or semicolon-bloated sentences!
    if a["ai_cliche_words"] > b["ai_cliche_words"]:
        violations.append(
            {
                "rule_id": "T0-NO-AI-CLICHE-WORDS",
                "message": (
                    f"Injected AI cliché vocabulary (`delve`/`pivotal`/`unleashing`/`seamlessly`: {b['ai_cliche_words']} -> {a['ai_cliche_words']}). "
                    "Use plain, exact domain terminology."
                ),
            }
        )
    if a["defensive_disclaimers"] > b["defensive_disclaimers"]:
        violations.append(
            {
                "rule_id": "T0-NO-DEFENSIVE-THROAT-CLEARING",
                "message": (
                    f"Added defensive throat-clearing phrase(s) ({b['defensive_disclaimers']} -> {a['defensive_disclaimers']}). "
                    "State scope boundaries directly once."
                ),
            }
        )
    if a["semicolon_chain_sentences"] > b["semicolon_chain_sentences"]:
        violations.append(
            {
                "rule_id": "T0-NO-SEMICOLON-BLOATING",
                "message": (
                    f"Increased multi-semicolon bloated sentences ({b['semicolon_chain_sentences']} -> {a['semicolon_chain_sentences']}). "
                    "Split into crisp declarative sentences."
                ),
            }
        )

    receipts_written = 0
    if violations:
        for v in violations:
            if record_taste_echo_event(project_dir, v["rule_id"], "BLOCKED_REGRESSION", v["message"]):
                receipts_written += 1

    return {
        "passed": len(violations) == 0,
        "violations": violations,
        "echo_receipts_written": receipts_written,
        "before": b,
        "after": a,
        "summary": (
            "Candidate satisfies T0/T1 monotonic taste & venue style invariants."
            if not violations
            else f"Taste/Style Ratchet Blocked Candidate ({violations[0]['rule_id']}): {violations[0]['message']}"
        ),
    }


_LOCAL_NEGATION_RE = re.compile(
    r"\b(?:never|avoid|do\s+not|don't|omit|omits|without|zero|no|prohibit|prohibits|forbid|forbids|ban|bans|free\s+of|refrain(?:\s+from)?)\s+$",
    flags=re.IGNORECASE,
)
# Preserve filenames (`REVIEW_STATE.json`, `results.tsv`) and ellipses (`Why...`): split `.` ONLY on single sentence-ending periods!
_CLAUSE_SPLIT_CONJ_RE = re.compile(
    r"(?:(?<!\.)\.(?!\.)(?=\s+|$)|[;:!?]|,\s*|\b(?:and|but|while|whereas|yet|then|also|however)\b)",
    flags=re.IGNORECASE,
)

_T0_FORBIDDEN_ADVOCACY_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\b(?:open|start|begin|hook|frame|pose|ask|insert|add|use|include|lead)\b[^,:;!?\n]{0,75}\b(?:rhetorical\s+)?questions?\b", re.I),
    re.compile(r"\b(?:use|add|insert|organize|split|structure)\b[^,:;!?\n]{0,75}(?:\bwhy\.\.\.|\\(?:paragraph|subsection)\{why)", re.I),
    re.compile(r"\b(?:rewrite|simplify|shorten|alter|modify|change)\b[^,:;!?\n]{0,65}\b(?:theorem|lemma|proposition)\s+(?:statement|formula|bound)s?\b", re.I),
    re.compile(r"\b(?:use|sprinkle|add|insert|include)\b[^,:;!?\n]{0,60}\b(?:delve|pivotal|tapestry|unleashing|seamlessly|buzzwords?)\b", re.I),
    re.compile(r"\b(?:chain|join|combine|link|use)\b[^,:;!?\n]{0,60}\b(?:multiple\s+)?semicolons?\b", re.I),
    re.compile(r"\b(?:add|include|insert|open\s+with)\b[^,:;!?\n]{0,60}\b(?:it\s+is\s+important\s+to\s+note|defensive\s+disclaimers?)\b", re.I),
]
_ADVOCATES_INTRO_SUBHEADINGS_RE = re.compile(
    r"\b(?:use|add|insert|place|break|split|organize)\b[^,:;!?\n]{0,75}\b(?:paragraph|mini|bold|section)?[- ]*(?:headings?|subheadings?|titles?)\b[^,:;!?\n]{0,60}\bintro(?:duction)?\b"
    r"|\bintro(?:duction)?\b[^,:;!?\n]{0,60}\b(?:use|add|insert|with)\s+(?:bold\s+|mini[- ]+)?(?:headings?|subheadings?)\b",
    flags=re.IGNORECASE,
)
_ADVOCATES_ABSTRACT_MATH_RE = re.compile(
    r"\b(?:put|include|state|write|add|insert|use)\b[^,:;!?\n]{0,75}\b(?:inline\s+math|formulas?|symbols?|asymptotics?|big-o|latex\s+math|\$)\b[^,:;!?\n]{0,60}\babstract\b",
    flags=re.IGNORECASE,
)
_HARNESS_PROSE_LEAK_RE = re.compile(
    r"\b(?:mention|cite|discuss|include)\b[^,:;!?\n]{0,50}\b(?:REVIEW_STATE\.json|results\.tsv|beads\s+DAG|autoresearch\s+worktree)\b",
    flags=re.IGNORECASE,
)


def _is_predicate_locally_negated(subclause: str, match_start: int) -> bool:
    """Check whether the matched predicate at `match_start` inside an atomic subclause is directly negated."""
    prefix = subclause[max(0, match_start - 36) : match_start]
    return bool(_LOCAL_NEGATION_RE.search(prefix))


def _has_affirmative_match(text: str, pattern: re.Pattern[str]) -> bool:
    """Evaluate `pattern` inside atomic subclauses so negated verbs never consume independent affirmative clauses."""
    for sub in _CLAUSE_SPLIT_CONJ_RE.split(text):
        sub_s = sub.strip()
        if not sub_s:
            continue
        for m in pattern.finditer(sub_s):
            if not _is_predicate_locally_negated(sub_s, m.start()):
                return True
    return False


def directive_action(text: str) -> str:
    """Keep coordinated objects and verbs under the same negation until a new request."""
    stop = re.compile(r"\b(?:stop|halt|pause|cancel|avoid|skip|without|never|no|not|don['’]t|refrain from)\b|不要|停止|暂停|禁止|不再|取消", re.I)
    boundary = (r"[;:!?。；]|\.(?=\s|$)|转而|改为|\b(?:but|instead|while|whereas|yet|then|however)\b"
                r"|(?:[,，]\s*|\b(?:and|or)\s+)(?=(?:focus\s+on|redraw|replot|revise|clarify)\b)")
    clauses = [stop.split(part, 1)[0] for part in re.split(boundary, text, flags=re.I)]
    for action, pattern in (
        ("DESIGN_RUN_EXPERIMENT", r"实验|重跑|对照|\b(?:experiments?|ablations?|simulat\w*|recomput\w*)\b"),
        ("REDRAW_FIGURE_TABLE", r"画图|图表|\b(?:figures?|tables?|plots?|plotting)\b"),
    ):
        if _has_affirmative_match(";".join(clauses), re.compile(pattern, re.I)):
            return action
    return "REVISE_PROSE_CLAIM"


def pi_guidance(text: str) -> str:
    if not enforce_authority_precedence("T1", [text]):
        return ""
    return ("PI standing guidance (subject to all T0 scientific-integrity rules):\n"
            + "\n".join(AUTHORITY_PYRAMID[0]["rules"]) + "\nPI preference: " + json.dumps(text, ensure_ascii=False) + "\n\n")


def _tiers_overriding(target_tier: str) -> set[str]:
    """Evaluate `AUTHORITY_PYRAMID` `overrides` graph to return all higher tiers dominating `target_tier`."""
    t_norm = target_tier.strip().upper()
    return {str(entry["tier"]).upper() for entry in AUTHORITY_PYRAMID if t_norm in (entry.get("overrides") or [])}


def enforce_authority_precedence(
    target_tier: str,
    candidate_rules: list[str],
    *,
    forbid_intro_subheadings: bool = True,
    forbid_abstract_math: bool = False,
) -> list[str]:
    """Mechanically enforce `AUTHORITY_PYRAMID` `overrides` graph (`T0 > T1 > T2 > T3 > T4`) with predicate-local negation."""
    dominators = _tiers_overriding(target_tier)
    resolved: list[str] = []
    for rule in candidate_rules:
        drop_entire = False
        if "T0" in dominators:
            if any(_has_affirmative_match(rule, pat) for pat in _T0_FORBIDDEN_ADVOCACY_PATTERNS):
                drop_entire = True
        if not drop_entire and "T1" in dominators:
            if forbid_intro_subheadings and _has_affirmative_match(rule, _ADVOCATES_INTRO_SUBHEADINGS_RE):
                drop_entire = True
            elif forbid_abstract_math and _has_affirmative_match(rule, _ADVOCATES_ABSTRACT_MATH_RE):
                drop_entire = True
        if not drop_entire and "T2" in dominators:
            if _has_affirmative_match(rule, _HARNESS_PROSE_LEAK_RE):
                drop_entire = True
        if not drop_entire and rule.strip():
            resolved.append(rule)
    return resolved


def resolve_tier_conflicts(
    lower_tier_rules: list[str],
    *,
    forbid_intro_subheadings: bool = True,
    forbid_abstract_math: bool = False,
    target_tier: str = "T2",
) -> list[str]:
    """Mechanically prune/override any lower-tier (`T1`..`T4`) advice that conflicts with higher-tier (`T0`/`T1`/`T2`) norms."""
    return enforce_authority_precedence(
        target_tier,
        lower_tier_rules,
        forbid_intro_subheadings=forbid_intro_subheadings,
        forbid_abstract_math=forbid_abstract_math,
    )


def compile_task_filtered_authority_brief(
    action_type: str,
    venue: str,
    peer_norms: list[str] | None = None,
    user_exemplars: list[str] | None = None,
) -> str:
    """Compile a conflict-free, strictly tiered guidance brief derived directly from `AUTHORITY_PYRAMID` (`T0 > T1 > T2`)."""
    act = action_type.strip().upper()
    t0_rules = list(AUTHORITY_PYRAMID[0]["rules"])
    t2_map = AUTHORITY_PYRAMID[2]["sources_by_task"]
    if act in {"REDRAW_FIGURE_TABLE"}:
        raw_t2 = list(t2_map["figures_and_tables"])
    elif act in {"DESIGN_RUN_EXPERIMENT", "INTEGRATE_EXPERIMENT_RESULTS"} or act.startswith(("STAGE2", "STAGE3")):
        raw_t2 = list(t2_map["experiments_and_code"])
    elif act.startswith("STAGE5"):
        raw_t2 = list(t2_map["prose_and_proofs"]) + list(t2_map["figures_and_tables"])
    else:
        raw_t2 = list(t2_map["prose_and_proofs"])

    filtered_t1 = enforce_authority_precedence(
        "T1",
        list(peer_norms or []),
        forbid_intro_subheadings=True,
        forbid_abstract_math=False,
    )
    forbid_abs_math = any(vk in venue.strip().lower() for vk in _ZERO_ABSTRACT_MATH_VENUES) or any(
        "omit inline" in pn.lower() for pn in filtered_t1
    )
    forbid_intro_sub = True
    selected_t2 = enforce_authority_precedence(
        "T2",
        raw_t2,
        forbid_intro_subheadings=forbid_intro_sub,
        forbid_abstract_math=forbid_abs_math,
    )

    lines = [
        f"# Strictly Ordered Decision & Style Hierarchy (Target Venue: `{venue}` · Task: `{act}`)",
        "PRECEDENCE LAW: Tier 0 > Tier 1 > Tier 2. Whenever a generic writing tip conflicts with a higher tier, OBEY THE HIGHER TIER.",
        "",
        "## Tier 0 — Non-Negotiable Integrity & PI Taste Invariants (Hard Gate — Violation = Automatic Rollback)",
    ]
    for r0 in t0_rules:
        lines.append(f"- {r0}")
    lines.append("- NEVER add rhetorical question marks (`?`) to the Abstract or Introduction; use confident declarative sentences.")
    lines.append("")

    if filtered_t1:
        lines.append(f"## Tier 1 (Priority 0 Over Generic Guides) — Empirical `{venue}` Accepted `.tex` Norms")
        for pn in filtered_t1:
            lines.append(f"- {pn}")
        lines.append("")
    elif forbid_abs_math:
        lines.append(f"## Tier 1 (Priority 0 Over Generic Guides) — Empirical `{venue}` Accepted `.tex` Norms")
        lines.append(f"- `{venue}` Abstracts omit inline `$...$` math formulas; state rates and gains in plain English + concrete numbers.")
        lines.append(f"- `{venue}` Introductions flow as 4–5 cohesive declarative paragraphs ending in `Contributions` (zero `Why...` subheadings, zero question barrages).")
        lines.append("")

    if user_exemplars:
        lines.append("## Tier 1b — PI-Curated Exemplars in Workspace")
        for ex in user_exemplars[:6]:
            lines.append(f"- `{ex}`")
        lines.append("")

    lines.append(f"## Tier 2 — Task-Specific Master Standards (`{act}` Only — Mechanically Filtered Against T0/T1)")
    for s in selected_t2:
        lines.append(f"- {s}")
    lines.append("")
    return "\n".join(lines)
