"""Out-of-the-box canonical guidance distilled from authoritative blogs, guides, and GitHub exemplars.

IMPORTANT ANTI-GOODHART RULE:
Writer prompts receive POSITIVE comparative principles and real structural templates from
Terence Tao, Scott Aaronson, Princeton Z-Lab (`writing-guide` & `figure-guide`), Kaiming He (MAE),
Claus Wilke, Nicolas Rougier, Bang Wong, Simon Fear (`booktabs`), and Patrick Winston — NEVER raw
numeric proxy targets (like `JSD <= 0.22` or `symbols <= 8`), preventing robotic rubric-gaming.
"""

from __future__ import annotations

from pathlib import Path
import json
from typing import Any

from foundry.canon.tex_fingerprint import build_peer_tex_fingerprint


CANONICAL_AUTHORITIES: dict[str, list[dict[str, str]]] = {
    "exposition_and_proofs": [
        {
            "source": "Terence Tao — On Writing & Mathematical Exposition",
            "core_rules": (
                "Give the reader a high-level strategic roadmap before entering heavy algebra; motivate definitions "
                "at the exact point they become necessary; isolate technical lemmas so the main proof reads as a clean "
                "3–4 step conceptual arc; keep local scratch variables local and reserve global notation strictly."
            ),
        },
        {
            "source": "Scott Aaronson — Scientific & Theoretical CS Exposition",
            "core_rules": (
                "State the honest conceptual obstruction up front ('why does the naive textbook approach fail here?'); "
                "explain the single load-bearing insight in plain lucid prose before formalizing; never hide a simple "
                "idea behind intimidating notation or pompous coined buzzwords."
            ),
        },
        {
            "source": "Princeton Zhuang Liu Lab — `zlab-princeton-internal/writing-guide` (Section-Scoped)",
            "core_rules": (
                "Open every paragraph with a self-sufficient topic sentence; maintain parallel grammar across comparisons; "
                "never over-steer generic skimmability tricks: keep the Abstract free of undefined `$...$` formulas/asymptotics "
                "(state scaling laws in plain English + numbers for OpenReview plain-text safety), write the Introduction as "
                "4–5 continuous cohesive paragraphs (never line-1 subheadings, `Why... / Why...` tofu blocks, or `(Q1)/(Q2)` "
                "question barrages), reserve `\\paragraph{Datasets.}` locators for Experiments/Related Work, and avoid "
                "mid-sentence `\\textbf{...}` phrase bolding, semicolon chains, and throat-clearing transitions."
            ),
        },
        {
            "source": "Calibrated Statistical Preprint Corpus (13 arXiv First-Author Exemplars, Anonymized)",
            "core_rules": (
                "Direct active mathematical transitions ('By Lemma 2 and the triangle inequality,...'); crisp Remark "
                "environments connecting assumptions to observable regimes; zero invented hyphenated marketing nouns; "
                "confident scope statements in place of defensive disclaimers."
            ),
        },
    ],
    "figures_and_tables": [
        {
            "source": "Princeton Zhuang Liu Lab — `zlab-princeton-internal/figure-guide` & Jean-luc Doumont",
            "core_rules": (
                "Every figure + caption must be 100% self-contained so a skimming reviewer understands the setup, "
                "axes, visual encoding, and takeaway sentence without hunting through body text."
            ),
        },
        {
            "source": "Foundry Table Defaults (inspired by Kaiming He MAE/ResNet & Simon Fear `booktabs`/`siunitx`)",
            "core_rules": (
                "Separate matched-budget fair baselines (upper panel, ending with Ours and restrained delta) from "
                "extra-resource/Oracle references (lower panel de-emphasized in `black!65` gray); highlight only the default "
                "setting in ablation tables (`gray!12`); never use `\\resizebox` or vertical rules; align decimals via `siunitx`."
            ),
        },
        {
            "source": "Foundry Visual Defaults (inspired by Claus Wilke, Nicolas Rougier, Bang Wong & `tueplots`)",
            "core_rules": (
                "Render vector PDFs at exact 1:1 LaTeX column width (`pdf.fonttype = 42`); lock one colorblind-safe "
                "Okabe-Ito primary hue (`#0072B2` or `#D55E00`, 1.65 pt) for Ours across EVERY figure in the paper while "
                "muting baselines + adding dash/marker dual encoding for grayscale; drop top/right spines; never use "
                "0-baseline bar charts for accuracy or coverage."
            ),
        },
    ],
    "discovery_and_positioning": [
        {
            "source": "Richard Hamming, Uri Alon, John Schulman, Jacob Steinhardt & Imre Lakatos",
            "core_rules": (
                "Prioritize high-information-gain experiments capable of falsifying the working conjecture quickly; "
                "turn stress-test breakdowns into theoretical mechanism explanations rather than bolting on arbitrary modules."
            ),
        },
        {
            "source": "Andrej Karpathy (`autoresearch` / Recipe), Morris et al. (2019 ADEMP) & Dwork Reusable Holdout",
            "core_rules": (
                "Verify analytic limits, single-batch overfit, synthetic recovery, and fixed-input parity before claiming "
                "any baseline weakness; pre-register DGP/estimands/metrics; unseal the held-out split at most once."
            ),
        },
        {
            "source": "`mikutyan4/P-Accept` & `ChaoanLi/peer-anchor` + Patrick Winston (*How to Speak*)",
            "core_rules": (
                "Anchor quality through blind side-by-side comparison against real recent venue papers separating Value "
                "from Credibility; brief the PI via empowerment promise, near-miss contrast, and honest vulnerability disclosure."
            ),
        },
    ],
}


def discover_project_exemplars(project_dir: Path) -> list[str]:
    """Locate any user-dropped favorite exemplar PDFs/TeX (`exemplars/` or `reviews/peers/`) alongside auto-fetched anchors."""
    found: list[str] = []
    for sub in ("exemplars", "reviews/peers", "reviews/peers/tex_src", ".foundry/exemplars"):
        d = project_dir / sub
        if d.is_dir():
            for fp in sorted(d.iterdir()):
                if fp.is_file() and fp.suffix.lower() in {".pdf", ".tex", ".md", ".gz", ".tgz"}:
                    found.append(str(fp))
    return found


def discover_or_build_project_peer_fingerprint(project_dir: Path, venue: str) -> dict[str, Any] | None:
    """Load `.foundry/peer_tex_fingerprint.json` (matching target venue) or compute it live from `reviews/peers/tex_src/` (`>= 3` distinct peers)."""
    req_v = venue.strip().lower()
    for rel_fp in (
        ".foundry/peers/peer_tex_fingerprint.json",
        ".foundry/peer_tex_fingerprint.json",
        "reviews/pa_run_v1/peer_tex_fingerprint.json",
        "reviews/peer_tex_fingerprint.json",
    ):
        cand = project_dir / rel_fp
        if cand.is_file():
            try:
                data = json.loads(cand.read_text(encoding="utf-8"))
                cached_v = str(data.get("venue") or "").strip().lower()
                if int(data.get("k_effective", 0)) >= 3 and (not cached_v or cached_v in {req_v, "unknown", "target venue"}):
                    return data
            except Exception:
                pass

    for sub in ("reviews/peers/tex_src", "reviews/peers", "exemplars", ".foundry/exemplars"):
        d = project_dir / sub
        if not d.is_dir():
            continue
        children = sorted(d.iterdir())
        sources = (
            [c for c in children if c.is_dir() and not c.name.startswith(".")]
            + [c for c in children if c.is_file() and c.name.lower().endswith((".tar.gz", ".tgz", ".tar", ".gz", ".tex", ".ltx"))]
        )
        if len(sources) >= 3:
            fp = build_peer_tex_fingerprint(sources, venue=venue)
            if int(fp.get("k_effective", 0)) >= 3:
                return fp
    return None


def summarize_peer_fingerprint_for_writer(peer_fp: dict[str, Any], venue: str) -> list[str]:
    """Translate empirical peer `.tex` distributions into pure qualitative section norms (ZERO raw numbers leaked to Writer!)."""
    k = int(peer_fp.get("k_effective", 0))
    if k < 3:
        return []
    feats = peer_fp.get("features") or {}
    bullets: list[str] = []

    abs_m = feats.get("f02_abs_complex_math") or {}
    abs_in = feats.get("f01_abs_inline_math") or {}
    if int(abs_in.get("n_zero", 0)) == k:
        bullets.append(
            f"**Abstract (Overrides symbolic-rate habits)**: Matched `{venue}` `.tex` exemplars omit inline `$...$` math formulas in the Abstract; express scaling laws and guarantees in plain English prose so cold readers and OpenReview plain-text listings read effortlessly."
        )
    elif int(abs_m.get("n_zero", 0)) >= max(2, (3 * k) // 4):
        bullets.append(
            f"**Abstract**: Matched `{venue}` `.tex` exemplars avoid heavy symbolic formulas and asymptotic notation in the Abstract; keep notation next to its formal main-text definitions."
        )

    intro_h = feats.get("f05_intro_paragraph_headings") or {}
    if int(intro_h.get("n_zero", 0)) >= max(2, k // 2):
        bullets.append(
            f"**Introduction Flow (Overrides generic skimmability subheadings)**: Matched `{venue}` `.tex` exemplars develop the Introduction as continuous, naturally connected paragraphs without opening line-1 labels or repeated `Why...` subheadings, ending in a clean `Contributions` summary."
        )

    intro_q = feats.get("f09_intro_question_marks") or {}
    if float(intro_q.get("max", 99)) <= 1.0:
        bullets.append(
            f"**Introduction Tone**: Matched `{venue}` `.tex` exemplars state claims declaratively in the Introduction without rapid-fire rhetorical questions or `(Q1)/(Q2)` prompts."
        )

    mid_b = feats.get("f13_body_mid_sentence_bold") or {}
    boxes = feats.get("f15_body_callout_boxes") or {}
    if int(mid_b.get("n_zero", 0)) >= max(2, (3 * k) // 4) and int(boxes.get("n_zero", 0)) >= max(2, (3 * k) // 4):
        bullets.append(
            f"**Body Typography**: Matched `{venue}` `.tex` exemplars do not bold mid-sentence selling points (`\\textbf{{...}}`) or insert `Takeaway` callout boxes; reserve `\\emph{{...}}` strictly for newly defined technical terms."
        )
    return bullets


def build_writer_canon_brief(stage: str, venue: str, project_dir: Path | None = None) -> str:
    """Compile a positive, non-Goodhartable canon brief for the Writer agent (zero numeric quota leakage!)."""
    user_exemplars = discover_project_exemplars(project_dir) if project_dir is not None else []
    peer_fp = discover_or_build_project_peer_fingerprint(project_dir, venue) if project_dir is not None else None
    peer_norms = summarize_peer_fingerprint_for_writer(peer_fp, venue) if peer_fp is not None else []

    lines = [
        f"# Canonical Craft Guidance (Target Venue: `{venue}` · Stage: `{stage}`)",
        "Write and design like a confident senior scholar in this community. Do NOT optimize for artificial proxy counts;",
        "never insert defensive disclaimers ('It is important to note that we do not claim...'); state scope positively once.",
        "",
    ]
    if peer_norms:
        lines.append(
            f"## Priority 0 — Empirical Matched-Peer `.tex` Section Norms (Real `{venue}` Sources — Overrides Generic Guides!)"
        )
        for pn in peer_norms:
            lines.append(f"- {pn}")
        lines.append("")

    if user_exemplars:
        lines.append("## Priority 1 — PI-Curated & Downloaded Real Venue Exemplars (Study & Match Their Natural Rhythm)")
        for ex in user_exemplars[:10]:
            lines.append(f"- `{ex}`")
        lines.append("")

    lines.append("## Built-In Gold-Standard Authorities")
    for group_key in ("exposition_and_proofs", "figures_and_tables", "discovery_and_positioning"):
        for entry in CANONICAL_AUTHORITIES[group_key]:
            lines.append(f"- **{entry['source']}**: {entry['core_rules']}")
    lines.append("")
    return "\n".join(lines)
