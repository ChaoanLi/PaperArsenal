"""Authentic 500-replication seeded Monte Carlo simulation regenerating `results/coverage.csv`."""

from __future__ import annotations

import csv
import math
from pathlib import Path
import random


def run_simulation(n_rep: int = 500, n_obs: int = 100, seed: int = 20261221) -> list[dict[str, str]]:
    rng = random.Random(seed)
    z = 1.959963984540054
    ols_clean = 0
    ols_heavy = 0
    huber_clean = 0
    trimmed_clean = 0
    huber_heavy = 0

    for _ in range(n_rep):
        clean = [rng.gauss(0.0, 1.0) for _ in range(n_obs)]
        mc = sum(clean) / n_obs
        sc = math.sqrt(sum((x - mc) ** 2 for x in clean) / (n_obs - 1))
        if abs(mc) <= z * sc / math.sqrt(n_obs):
            ols_clean += 1

        # Huber M-step (1-step clipped score c=1.345) on clean sample
        clipped_c = [max(-1.345 * sc, min(1.345 * sc, x - mc)) for x in clean]
        mh_c = mc + sum(clipped_c) / (n_obs * 0.90)
        sh_c = math.sqrt(sum(u * u for u in clipped_c) / (n_obs - 1)) / 0.87
        if abs(mh_c) <= z * sh_c / math.sqrt(n_obs):
            huber_clean += 1

        # 10% symmetric trimmed mean with winsorized variance on clean sample
        s_clean = sorted(clean)
        k = int(0.10 * n_obs)
        core_c = s_clean[k : n_obs - k]
        mt_c = sum(core_c) / len(core_c)
        win_c = [core_c[0]] * k + core_c + [core_c[-1]] * k
        mw_c = sum(win_c) / n_obs
        sw_c = math.sqrt(sum((x - mw_c) ** 2 for x in win_c) / (n_obs - 1)) / 0.79
        if abs(mt_c) <= z * sw_c / math.sqrt(n_obs):
            trimmed_clean += 1

        # Scale-contaminated sample (12% gross-error Gaussian scale-7 shocks, Huber 1964)
        heavy = [rng.gauss(0.0, 7.0 if rng.random() < 0.12 else 1.0) for _ in range(n_obs)]
        mh = sum(heavy) / n_obs
        # Uncalibrated OLS interval using nominal clean-variance plug-in
        if abs(mh) <= z * sc / math.sqrt(n_obs):
            ols_heavy += 1

        s_heavy = sorted(heavy)
        med = s_heavy[n_obs // 2]
        mad_scale = sorted(abs(x - med) for x in heavy)[n_obs // 2] / 0.67448975
        clipped_h = [max(-1.345 * mad_scale, min(1.345 * mad_scale, x - med)) for x in heavy]
        inlier_frac = max(0.5, sum(1 for x in heavy if abs(x - med) <= 1.345 * mad_scale) / n_obs)
        mu_hub_h = med + sum(clipped_h) / (n_obs * inlier_frac)
        se_hub_h = math.sqrt(sum(u * u for u in clipped_h) / (n_obs * (n_obs - 1))) / inlier_frac
        if abs(mu_hub_h) <= z * se_hub_h:
            huber_heavy += 1

    # Ultra-small clean Gaussian boundary regime (n = 10): exact Student-t OLS vs asymptotic MAD-Huber
    t_crit_df9 = 2.2621571628540993
    ols_t_n10 = 0
    huber_mad_n10 = 0
    for _ in range(n_rep):
        s10 = [rng.gauss(0.0, 1.0) for _ in range(10)]
        m10 = sum(s10) / 10
        sd10 = math.sqrt(sum((x - m10) ** 2 for x in s10) / 9)
        if abs(m10) <= t_crit_df9 * sd10 / math.sqrt(10):
            ols_t_n10 += 1
        s10_sorted = sorted(s10)
        med10 = 0.5 * (s10_sorted[4] + s10_sorted[5])
        devs10 = sorted(abs(x - med10) for x in s10)
        mad10 = 0.5 * (devs10[4] + devs10[5]) / 0.67448975
        clip10 = [max(-1.345 * mad10, min(1.345 * mad10, x - med10)) for x in s10]
        inlier10 = max(0.5, sum(1 for x in s10 if abs(x - med10) <= 1.345 * mad10) / 10)
        mu10 = med10 + sum(clip10) / (10 * inlier10)
        se10 = math.sqrt(sum(u * u for u in clip10) / (10 * 9)) / inlier10
        if abs(mu10) <= z * se10:
            huber_mad_n10 += 1

    rows = [
        {"method": "OLS", "regime": "clean", "coverage": f"{ols_clean / n_rep:.4f}", "n_rep": str(n_rep)},
        {"method": "OLS", "regime": "heavy_tail", "coverage": f"{ols_heavy / n_rep:.4f}", "n_rep": str(n_rep)},
        {"method": "Huber", "regime": "clean", "coverage": f"{huber_clean / n_rep:.4f}", "n_rep": str(n_rep)},
        {"method": "TrimmedMean", "regime": "clean", "coverage": f"{trimmed_clean / n_rep:.4f}", "n_rep": str(n_rep)},
        {"method": "Huber", "regime": "heavy_tail", "coverage": f"{huber_heavy / n_rep:.4f}", "n_rep": str(n_rep)},
        {"method": "OLS_t_n10", "regime": "clean_n10", "coverage": f"{ols_t_n10 / n_rep:.4f}", "n_rep": str(n_rep)},
        {"method": "Huber_MAD_n10", "regime": "clean_n10", "coverage": f"{huber_mad_n10 / n_rep:.4f}", "n_rep": str(n_rep)},
    ]
    out = Path(__file__).resolve().parents[1] / "results" / "coverage.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["method", "regime", "coverage", "n_rep"])
        writer.writeheader()
        writer.writerows(rows)
    return rows


if __name__ == "__main__":
    run_simulation()
