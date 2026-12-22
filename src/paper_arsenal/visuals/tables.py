"""Programmatic Kaiming-He benchmark & ablation LaTeX table compiler with statistically valid co-bolding."""

from __future__ import annotations

import math
import random
from typing import Any

from paper_arsenal.visuals.fig_lint import get_venue_visual_spec


def _escape_latex_text(s: str) -> str:
    # Escape plain text labels (preserving explicit intentional math `$...$`)
    if "$" in s or "\\" in s:
        return s
    out = s
    for ch, rep in (("&", r"\&"), ("%", r"\%"), ("_", r"\_"), ("#", r"\#")):
        out = out.replace(ch, rep)
    return out


def compute_paired_bootstrap_winners(
    method_seed_scores: dict[str, list[float]],
    higher_is_better: bool = True,
    n_boot: int = 1000,
    alpha: float = 0.05,
    rng_seed: int = 20261219,
) -> set[str]:
    """Identify statistically indistinguishable top-tier methods from genuine paired seed runs (`n >= 5`)."""
    if not method_seed_scores:
        return set()
    for m, vals in method_seed_scores.items():
        if not vals or not all(math.isfinite(float(x)) for x in vals):
            raise ValueError(f"Method `{m}` has empty or non-finite seed scores.")

    lengths = {len(v) for v in method_seed_scores.values()}
    n = min(lengths)
    means = {m: sum(vals) / len(vals) for m, vals in method_seed_scores.items()}
    best_method = max(means, key=lambda k: means[k] if higher_is_better else -means[k])

    # Require genuine equal-length paired seed vectors with n >= 5 for paired bootstrap;
    # otherwise fall back to conservative Welch 1.96-SE overlap rule.
    if n < 5 or len(lengths) > 1:
        ses: dict[str, float] = {}
        for m, vals in method_seed_scores.items():
            if len(vals) < 2:
                ses[m] = 0.0
            else:
                mu = means[m]
                var = sum((x - mu) ** 2 for x in vals) / (len(vals) - 1)
                ses[m] = math.sqrt(var / len(vals))
        return compute_summary_se_winners({m: (means[m], ses[m]) for m in method_seed_scores}, higher_is_better)

    rng = random.Random(rng_seed)
    best_vals = method_seed_scores[best_method]
    winners = {best_method}
    lo_idx = max(0, int(math.floor((alpha / 2.0) * n_boot)))

    for m, vals in method_seed_scores.items():
        if m == best_method:
            continue
        diffs: list[float] = []
        for _ in range(n_boot):
            idxs = [rng.randrange(n) for _ in range(n)]
            if higher_is_better:
                d = sum(best_vals[i] - vals[i] for i in idxs) / n
            else:
                d = sum(vals[i] - best_vals[i] for i in idxs) / n
            diffs.append(d)
        diffs.sort()
        if diffs[lo_idx] <= 1e-12:
            winners.add(m)
    return winners


def compute_summary_se_winners(
    method_mean_se: dict[str, tuple[float, float | None]],
    higher_is_better: bool = True,
    z_crit: float = 1.96,
) -> set[str]:
    """Conservative Welch SE overlap rule for summary `(mean, se)` rows (never fabricates pseudo-seeds!)."""
    if not method_mean_se:
        return set()
    best_method = max(
        method_mean_se,
        key=lambda k: method_mean_se[k][0] if higher_is_better else -method_mean_se[k][0],
    )
    b_mu, b_se = method_mean_se[best_method]
    if b_se is None:
        return {best_method}
    winners = {best_method}
    for m, (mu, se) in method_mean_se.items():
        if m == best_method:
            continue
        comb_se = math.hypot(b_se, se or 0.0)
        if comb_se > 0 and abs(b_mu - mu) <= z_crit * comb_se:
            winners.add(m)
    return winners


def _format_cell(mean: float, se: float | None, style: str, decimals: int, bold: bool) -> str:
    """Format LaTeX cell ensuring `\\pm` ALWAYS stays inside math mode `$...$`."""
    m_str = f"{mean:.{decimals}f}"
    if se is None:
        return f"\\textbf{{{m_str}}}" if bold else m_str
    s_str = f"{se:.{decimals}f}"
    if style == "paren_se":
        txt = f"{m_str} ({s_str})"
        return f"\\textbf{{{txt}}}" if bold else txt
    # `plus_minus` style: keep `\pm` strictly inside `$...$`!
    if bold:
        return f"$\\mathbf{{{m_str} \\pm {s_str}}}$"
    return f"${m_str} \\pm {s_str}$"


def compile_kaiming_benchmark_table(
    caption: str,
    label: str,
    metrics: list[dict[str, Any]],
    fair_rows: list[dict[str, Any]],
    oracle_rows: list[dict[str, Any]] | None = None,
    venue: str = "icml",
    note_text: str = "",
    seed_ids: list[int] | None = None,
    require_honest_boundary_col: bool = False,
) -> str:
    """Compile a Kaiming-He style LaTeX benchmark table (`booktabs`, zero `\\resizebox`, `black!65` Oracle panel).

    Supports:
    - Exact `seed_ids` pairing verification across raw-seed rows;
    - Optional `reported_values` per row (`Reported / Re-run` transparency);
    - Optional `require_honest_boundary_col` enforcing >=1 honest boundary metric where `is_ours` is not sole winner.
    """
    spec = get_venue_visual_spec(venue)
    col_spec = "l" + ("c" * len(metrics))

    inferred_seed_ids = seed_ids
    if inferred_seed_ids is None:
        for row in fair_rows:
            if row.get("seed_ids") is not None:
                inferred_seed_ids = list(row["seed_ids"])
                break
    if inferred_seed_ids is not None:
        if len(set(inferred_seed_ids)) != len(inferred_seed_ids):
            raise ValueError(f"Duplicate seed IDs in `seed_ids`: {inferred_seed_ids} (each paired seed must be unique).")
        for row in fair_rows:
            has_raw_list = any(isinstance(v, list) for v in (row.get("values") or {}).values())
            r_seeds = row.get("seed_ids")
            if has_raw_list and r_seeds is None:
                raise ValueError(
                    f"Missing `seed_ids` on paired raw-seed row `{row.get('name')}` while sibling rows declare `seed_ids`."
                )
            if r_seeds is not None:
                if len(set(r_seeds)) != len(r_seeds):
                    raise ValueError(f"Duplicate `seed_ids` on `{row.get('name')}`: {r_seeds}.")
                if list(r_seeds) != list(inferred_seed_ids):
                    raise ValueError(
                        f"Paired-bootstrap seed identity mismatch (`seed_ids`) on `{row.get('name')}`: {r_seeds} != {inferred_seed_ids}."
                    )
                for m_k, raw_val in (row.get("values") or {}).items():
                    if isinstance(raw_val, list) and len(raw_val) != len(r_seeds):
                        raise ValueError(
                            f"Observation count ({len(raw_val)}) != `seed_ids` length ({len(r_seeds)}) on `{row.get('name')}` metric `{m_k}`."
                        )

    winners_by_metric: dict[str, set[str]] = {}
    fair_means: dict[str, dict[str, float]] = {}
    fair_ses: dict[str, dict[str, float | None]] = {}

    for m in metrics:
        m_key = str(m["key"])
        hib = bool(m.get("higher_is_better", True))
        seed_map: dict[str, list[float]] = {}
        summary_map: dict[str, tuple[float, float | None]] = {}
        all_have_raw_seeds = True

        for row in fair_rows:
            rname = str(row["name"])
            if m_key not in row["values"] or row["values"][m_key] is None:
                raise ValueError(f"Missing required metric `{m_key}` for fair row `{rname}`.")
            raw_v = row["values"][m_key]
            if isinstance(raw_v, list):
                if not raw_v or not all(math.isfinite(float(x)) for x in raw_v):
                    raise ValueError(f"Invalid seed list for `{rname}` metric `{m_key}`.")
                vals = [float(x) for x in raw_v]
                mu = sum(vals) / len(vals)
                se: float | None = (
                    math.sqrt(sum((x - mu) ** 2 for x in vals) / (len(vals) - 1) / len(vals))
                    if len(vals) >= 2
                    else None
                )
                seed_map[rname] = vals
                summary_map[rname] = (mu, se)
            elif isinstance(raw_v, tuple) and len(raw_v) == 2:
                all_have_raw_seeds = False
                mu, se = float(raw_v[0]), float(raw_v[1])
                if not (math.isfinite(mu) and math.isfinite(se) and se >= 0.0):
                    raise ValueError(f"Non-finite `(mean, se)` tuple for `{rname}` metric `{m_key}`.")
                summary_map[rname] = (mu, se)
            else:
                all_have_raw_seeds = False
                mu = float(raw_v)
                if not math.isfinite(mu):
                    raise ValueError(f"Non-finite scalar for `{rname}` metric `{m_key}`.")
                se = None
                summary_map[rname] = (mu, None)

            fair_means.setdefault(rname, {})[m_key] = mu
            fair_ses.setdefault(rname, {})[m_key] = se

        if all_have_raw_seeds and seed_map:
            winners_by_metric[m_key] = compute_paired_bootstrap_winners(seed_map, higher_is_better=hib)
        else:
            winners_by_metric[m_key] = compute_summary_se_winners(summary_map, higher_is_better=hib)

    # Python 3.10-safe arrow construction (zero backslashes inside f-string `{...}`!)
    headers = ["Method"]
    for m in metrics:
        arrow = r"$\uparrow$" if m.get("higher_is_better", True) else r"$\downarrow$"
        headers.append(f"{_escape_latex_text(str(m['header']))} {arrow}")

    lines: list[str] = []
    if spec.venue == "operations-research":
        lines.append("% INFORMS Operations Research: place tables after References in manuscript submission.")
    lines.extend(
        [
            "\\begin{table}[t]",
            "\\centering",
            f"\\caption{{{_escape_latex_text(caption)}}}",
            f"\\label{{{label}}}",
            "\\small",
            "\\setlength{\\tabcolsep}{4.5pt}",
            "\\renewcommand{\\arraystretch}{1.12}",
            f"\\begin{{tabular}}{{{col_spec}}}",
            "\\toprule",
            " & ".join(headers) + " \\\\",
            "\\midrule",
        ]
    )

    ours_row = next((r for r in fair_rows if r.get("is_ours")), None)
    competitor_rows = [r for r in fair_rows if not r.get("is_ours")]

    if require_honest_boundary_col and ours_row and competitor_rows:
        ours_n = str(ours_row["name"])
        has_boundary = any(
            (ours_n not in winners_by_metric[str(m["key"])]) or (len(winners_by_metric[str(m["key"])]) > 1)
            for m in metrics
        )
        if not has_boundary:
            raise ValueError(
                "Table lacks an honest boundary regime column (`require_honest_boundary_col=True`): "
                "`is_ours` is bolded as sole winner across every single column!"
            )

    for row in competitor_rows + ([ours_row] if ours_row else []):
        rname = str(row["name"])
        esc_rname = _escape_latex_text(rname)
        if row.get("is_ours") and competitor_rows:
            lines.append("\\addlinespace[3pt]")
        cells = [f"\\textbf{{{esc_rname}}}" if row.get("is_ours") else esc_rname]
        rep_map = row.get("reported_values") or {}
        for m in metrics:
            mk = str(m["key"])
            dec = int(m.get("decimals", 2))
            is_win = rname in winners_by_metric[mk]
            formatted = _format_cell(fair_means[rname][mk], fair_ses[rname][mk], spec.uncertainty_style, dec, is_win)
            if mk in rep_map and rep_map[mk] is not None:
                rep_v = float(rep_map[mk])
                formatted = f"{formatted} {{\\scriptsize[rep.\\ {rep_v:.{dec}f}]}}"
            cells.append(formatted)
        lines.append(" & ".join(cells) + " \\\\")

    if ours_row and competitor_rows:
        ours_name = str(ours_row["name"])
        delta_cells = ["\\textit{$\\Delta$ vs.\\ strongest fair}"]
        for m in metrics:
            mk = str(m["key"])
            dec = int(m.get("decimals", 2))
            hib = bool(m.get("higher_is_better", True))
            comp_vals = [fair_means[str(c["name"])][mk] for c in competitor_rows]
            best_comp = max(comp_vals) if hib else min(comp_vals)
            diff = (fair_means[ours_name][mk] - best_comp) if hib else (best_comp - fair_means[ours_name][mk])
            sign = "+" if diff >= 0 else ""
            delta_cells.append(f"\\footnotesize{{({sign}{diff:.{dec}f})}}")
        lines.append(" & ".join(delta_cells) + " \\\\")

    if oracle_rows:
        lines.append("\\midrule")
        for orow in oracle_rows:
            oname = _escape_latex_text(str(orow["name"]))
            ocells = [f"\\textcolor{{black!65}}{{{oname}}}"]
            for m in metrics:
                mk = str(m["key"])
                dec = int(m.get("decimals", 2))
                if mk not in orow["values"] or orow["values"][mk] is None:
                    raise ValueError(f"Missing metric `{mk}` in oracle row `{oname}`.")
                rv = orow["values"][mk]
                mu = sum(rv) / len(rv) if isinstance(rv, list) and rv else float(rv[0] if isinstance(rv, tuple) else rv)
                ocells.append(f"\\textcolor{{black!65}}{{{mu:.{dec}f}}}")
            lines.append(" & ".join(ocells) + " \\\\")

    lines.extend(["\\bottomrule", "\\end{tabular}"])
    if note_text or spec.requires_informs_note_footer:
        n_body = note_text or "Matched tuning budgets in upper panel; gray lower rows denote extra-resource/oracle references."
        lines.append(f"\\par\\smallskip\\footnotesize\\textit{{Note.}} {n_body}")
    lines.append("\\end{table}\n")
    return "\n".join(lines)


def compile_kaiming_ablation_table(
    caption: str,
    label: str,
    headers: list[str],
    rows: list[dict[str, Any]],
) -> str:
    """Compile a Kaiming-He MAE-style ablation table highlighting ONLY the default configuration with `gray!12`."""
    col_spec = "l" + ("c" * max(1, len(headers) - 1))
    lines = [
        "% Requires \\usepackage[table]{xcolor} and \\usepackage{booktabs}",
        "\\begin{table}[t]",
        "\\centering",
        f"\\caption{{{_escape_latex_text(caption)}}}",
        f"\\label{{{label}}}",
        "\\small",
        "\\setlength{\\tabcolsep}{4.5pt}",
        "\\renewcommand{\\arraystretch}{1.12}",
        f"\\begin{{tabular}}{{{col_spec}}}",
        "\\toprule",
        " & ".join(headers) + " \\\\",
        "\\midrule",
    ]
    for r in rows:
        prefix = "\\rowcolor{gray!12} " if r.get("is_default") else ""
        lines.append(prefix + " & ".join(str(c) for c in r["cells"]) + " \\\\")
    lines.extend(["\\bottomrule", "\\end{tabular}", "\\end{table}\n"])
    return "\n".join(lines)
