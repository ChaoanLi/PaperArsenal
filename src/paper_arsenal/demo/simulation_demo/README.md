# Simulation Demonstration Project

Reproduces Table 1 (`n = 100` clean Gaussian vs. `12%` scale-`7` Gaussian gross-error contamination across `500` seeded replications), the ultra-small clean-Gaussian boundary comparison (`n = 10`: `88.8%` asymptotic MAD-studentized Huber coverage vs. `95.2%` exact Student-$t$ OLS coverage) in `results/coverage.csv`, and the Figure 1 mechanism schematic in under 1 second on CPU:

```sh
python code/run_sim.py
```

Run `arsenal check --demo` (or `arsenal check . --venue JASA`) to see PaperArsenal catch:
1. A stale table cell (`64.2%` in `Table 1` for `OLS (scale-contaminated)` vs. `0.5800` / `58.0%` in `results/coverage.csv`, even though `58.0%` appears in the abstract).
2. Swapped table rows (`Huber` `95.2%` and `Trimmed mean` `94.8%` reversed relative to `0.9480` and `0.9520` in `results/coverage.csv`).
3. An undefined LaTeX cross-reference (`Figure~\ref{fig:missing_diagnostics}`).
