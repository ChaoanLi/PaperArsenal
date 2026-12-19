---
name: code-release
description: Audit, clean up, verify, and package a Python or R research codebase for academic reproducibility (JASA ACS Reproducibility Checklist and NeurIPS Paper Checklist) or double-blind peer review. Scans for hardcoded paths, unseeded RNGs, unpinned dependencies, debug artifacts, secret leaks, missing figure-to-script mappings, and builds leak-checked anonymous .zip supplements.
disable-model-invocation: true
---

# Academic Code Release & Reproducibility Suite

Use `code-release` when preparing a research codebase (Python and/or R) to accompany a journal submission, a double-blind conference supplement, or a camera-ready public GitHub + Zenodo archive.

> **Safety Gate**: Never push a repository publicly during double-blind review! Always verify the target venue's anonymity policy first:
> - **Double-blind review** (*NeurIPS*, *ICML*, *ICLR*, *Biometrika*, *JASA* blinded track): produce a leak-checked anonymous `.zip` via `anonymize_code.py`.
> - **Single-blind / Camera-ready / arXiv release**: include `LICENSE`, `CITATION.cff`, pinned environment files, and public GitHub + Zenodo DOI metadata.

---

## Five-Phase Reproducibility Workflow

### Phase 1 — Automated Reproducibility & Hygiene Audit (`release_audit.py`)
Scan the code repository (and optionally cross-check every `fig:` and `tab:` label in the manuscript):
```bash
python "<skill>/scripts/release_audit.py" ../code-repo \
  --paper main.tex \
  --profile jasa-acs
```
See [references/reproducibility-profiles.md](references/reproducibility-profiles.md) for rule definitions (`CR101`–`CR204`).

### Phase 2 — Surgical Cleanup (Preserving Mathematical Unicode & Results)
1. **Before touching code**, record baseline output hashes (CSVs/tables) or run a fast smoke configuration so you can verify cleanup did not alter numerical behavior.
2. Translate non-English comments/identifiers to clear English (`CR102`), **preserving mathematical Unicode symbols** (`θ, σ, λ, ≤, ≥`) in docstrings.
3. Replace hardcoded machine paths (`/Users/...`, `C:\Users\...`, `setwd(...)`) with repository-relative paths (`CR101`).
4. Remove dead code, `breakpoint()` / `pdb` / `browser()`, and non-entrypoint debug `print()` or `tqdm` noise (`CR105`), keeping concise progress logging in top-level runner scripts.
5. Make random number generation deterministic and documented (`np.random.default_rng(seed)`, `SeedSequence.spawn` for parallel workers, `torch.manual_seed`, `set.seed`; `CR104`).

### Phase 3 — Figure/Table Traceability & Master Runner
Every figure and table in the manuscript must map explicitly to a generating script, config, output file, and expected runtime (`smoke` vs. `full` compute budget) in `README.md` (and/or `reproduction-map.csv` for JASA ACS):

| Paper Artifact | Generating Command | Output File | Approx. Runtime |
| :--- | :--- | :--- | :--- |
| Figure 1, Section 4 | `python scripts/run_sim1.py --seed 42` | `results/fig1_coverage.pdf` | 2 min (CPU) |
| Table 2, Section 5 | `python scripts/run_real_data.py` | `results/tab2_summary.csv` | 8 min (CPU) |

### Phase 4 — Post-Cleanup Parity Check
Re-run the smoke test (or full fast experiments) and verify that generated CSVs match pre-cleanup outputs and `paper-rigor` (`number_trace.py`).

### Phase 5 — Package Anonymous `.zip` OR Public Archive
- **Anonymous Supplement (`--mode anonymous`)**:
  ```bash
  python "<skill>/scripts/anonymize_code.py" ../code-repo reviews/code_supplement.zip \
    --forbid "MyUniversity" "Grant-12345" "AuthorSurname"
  ```
  `anonymize_code.py` packs **git-tracked files only** by default, refuses symlinks, auto-blocks your OS username and `git config user.name`/`user.email`, inspects `.ipynb`, Office XML, image chunks, and PDF Info/XMP metadata, and refuses to write the `.zip` if any leak or unapproved binary remains.
- **Public Release (`--mode public`)**: only after explicit user confirmation that the submission is non-blinded or camera-ready, verify `LICENSE` + `CITATION.cff` and push to GitHub.
