# Reproducibility Profiles: JASA ACS & NeurIPS Checklists

`release_audit.py` maps static and structural checks directly to the official **JASA Applications & Case Studies / Theory & Methods Reproducibility Guide (ACS)** and the **NeurIPS Paper Checklist**.

| Rule ID | Severity | Check Description | Venue Standard Mapped |
| :--- | :--- | :--- | :--- |
| **`CR101`** | `ERROR` | Hardcoded absolute filesystem paths (`/Users/`, `/home/`, `C:\Users\`) or R `setwd()` | JASA ACS Relative-Path Requirement |
| **`CR102`** | `REVIEW` | Non-English (CJK) characters in comments or identifiers (mathematical Unicode `θ, σ, ≤` allowed in docstrings) | International Reviewer Readability |
| **`CR103`** | `WARNING` | Missing dependency manifest or unpinned package versions (`requirements.txt`, `pyproject.toml`, `environment.yml`, `renv.lock`) | JASA ACS Software Environment / NeurIPS Reproducibility |
| **`CR104`** | `REVIEW` | Stochastic/RNG calls (`np.random`, `torch.rand`, `random`, R `rnorm`/`sample`) without visible seed control in codebase | JASA Exact Simulation Reproduction / NeurIPS Experimental Details |
| **`CR105`** | `REVIEW` | Debug leftovers (`breakpoint()`, `pdb`, R `browser()`, or `print`/`tqdm` inside library modules) | Codebase Hygiene |
| **`CR106`** | `ERROR` | Credential, token, or `.env` secret pattern detected in repository | Security & Credential Safety |
| **`CR107`** | `REVIEW` | Jupyter `.ipynb` notebooks with uncleaned cell outputs or non-sequential execution counts | Clean Execution Provenance |
| **`CR201`** | `ERROR` / `WARNING` | `README.md` / `reproduction-map.csv` missing explicit coverage of paper `Figure` and `Table` items | JASA ACS Workflow & Artifact Traceability |
| **`CR202`** | `WARNING` | Missing expected runtime / hardware compute note in `README.md` | JASA AE Compute Estimate / NeurIPS Compute Disclosure |
| **`CR203`** | `WARNING` | Missing `LICENSE` file (required for public release; omit copyright holder name in double-blind mode!) | Open-Science Licensing |
| **`CR204`** | `INFO` | Missing `CITATION.cff` (recommended for camera-ready public release; omit in double-blind mode!) | Software Citation |
