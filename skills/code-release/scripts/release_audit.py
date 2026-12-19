#!/usr/bin/env python3
"""Audit a Python/R research code repository against JASA ACS and NeurIPS reproducibility rules."""
from __future__ import annotations

import argparse
import ast
import io
import json
import pathlib
import re
import sys
import tokenize
from dataclasses import asdict, dataclass

ABS_PATH_RE = re.compile(
    r"(?:[A-Za-z]:[\\/]+(?:Users|home|Documents|Desktop)[\\/]+|/(?:Users|home)/[A-Za-z0-9._-]+/|/scratch/(?:user/)?[A-Za-z0-9._-]+/)",
    re.I,
)
CJK_RE = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")
SECRET_RE = re.compile(
    r"\b(?:sk-[A-Za-z0-9]{20,}|gh[pousr]_[A-Za-z0-9]{24,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z\-_]{35})\b"
)
SCRATCH_VERSION_FILE_RE = re.compile(
    r"(?:_v\d+_final|_final_fixed|_final_v\d+|_backup\b|_copy\b|^old_[A-Za-z0-9_]+|^tmp_[A-Za-z0-9_]+)\.(?:py|r|sh)$",
    re.I,
)
FILLER_COMMENT_RE = re.compile(
    r"^#\s*(?:initialize|init\b|import\s+(?:necessary|required)?\s*(?:libraries|modules|packages)|"
    r"set\s+variable|define\s+function|return\s+(?:the\s+)?result|loop\s+(?:over|through)|create\s+a\s+list)\b",
    re.I,
)
SYNTHETIC_FALLBACK_RE = re.compile(r"\b(?:dummy_data|synthetic_fallback|fake_data)\b", re.I)
README_EMOJI_SPAM_RE = re.compile(r"[\U0001F680\U0001F525\U00002728\U0001F4A5]")
DEAD_BADGE_RE = re.compile(
    r"!\[[^\]]*\]\((?:https?://[^)]*(?:example\.com|your-username|USERNAME/REPO|placeholder|todo)[^)]*|#\))",
    re.I,
)
ENTRYPOINT_NAMES = {"main.py", "run.py", "run_all.py", "reproduce.py", "train.py", "evaluate.py", "cli.py"}
SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "env", "node_modules", ".pytest_cache", "build", "dist", ".foundry"}
LEGACY_TOP_DIRS = {"archive", "archived", "legacy", "deprecated", "old", "old_scripts", "history", "reviews", "candidates"}

HYPERPARAM_SPECS: tuple[tuple[str, re.Pattern[str], re.Pattern[str]], ...] = (
    (
        "learning_rate",
        re.compile(r"\b(?:learning\s+rate|step\s+size)\s*(?:=|is|of|set\s+to)?\s*\$?([0-9]+(?:\.[0-9]+)?e-[0-9]+|0\.[0-9]+)\$?", re.I),
        re.compile(r"[\"']?(?:lr|learning_rate)[\"']?\s*[:=]\s*([0-9]+(?:\.[0-9]+)?e-[0-9]+|0\.[0-9]+)", re.I),
    ),
    (
        "batch_size",
        re.compile(r"\bbatch\s+size\s*(?:=|is|of|set\s+to)?\s*\$?(\d{2,5})\$?", re.I),
        re.compile(r"[\"']?batch_size[\"']?\s*[:=]\s*(\d{2,5})", re.I),
    ),
    (
        "weight_decay",
        re.compile(r"\bweight\s+decay\s*(?:=|is|of|set\s+to)?\s*\$?([0-9]+(?:\.[0-9]+)?e-[0-9]+|0\.[0-9]+)\$?", re.I),
        re.compile(r"[\"']?weight_decay[\"']?\s*[:=]\s*([0-9]+(?:\.[0-9]+)?e-[0-9]+|0\.[0-9]+)", re.I),
    ),
    (
        "epochs",
        re.compile(r"\b(?:for|over)\s+(\d{1,4})\s+epochs\b|\bepochs\s*=\s*(\d{1,4})\b", re.I),
        re.compile(r"[\"']?(?:epochs|num_epochs|max_epochs)[\"']?\s*[:=]\s*(\d{1,4})\b", re.I),
    ),
    (
        "num_seeds",
        re.compile(r"\b(?:over|across)\s+(\d{1,3})\s+(?:random\s+)?seeds\b", re.I),
        re.compile(r"[\"']?(?:num_seeds|n_seeds)[\"']?\s*[:=]\s*(\d{1,3})\b", re.I),
    ),
    (
        "significance_alpha",
        re.compile(r"\\alpha\s*=\s*(0\.[0-9]+)\b|\bsignificance\s+level\s+(0\.[0-9]+)\b", re.I),
        re.compile(r"[\"']?(?:significance_alpha|alpha_level|sig_alpha)[\"']?\s*[:=]\s*(0\.[0-9]+)\b", re.I),
    ),
)


@dataclass(frozen=True)
class AuditIssue:
    rule_id: str
    severity: str
    path: str
    line: int
    message: str


def _is_entrypoint_py(path: pathlib.Path, source: str) -> bool:
    if path.name.lower() in ENTRYPOINT_NAMES or path.name.lower().startswith(("run_", "exp_", "script_")):
        return True
    return "__main__" in source


def _call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _call_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    return ""


def _scan_python_file(fp: pathlib.Path, rel: str, issues: list[AuditIssue]) -> tuple[set[str], set[str]]:
    """Return `(used_rng_libraries, seeded_rng_libraries)` tracked per library (`random`, `numpy`, `torch`)."""
    src = fp.read_text(encoding="utf-8", errors="replace")
    used_libs: set[str] = set()
    seeded_libs: set[str] = set()

    lines = src.splitlines()
    code_line_cnt = 0
    filler_comment_cnt = 0
    for line_no, line in enumerate(lines, start=1):
        if SECRET_RE.search(line):
            issues.append(AuditIssue("CR106", "ERROR", rel, line_no, "Potential hardcoded API key or secret token."))
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            code_line_cnt += 1
        elif FILLER_COMMENT_RE.match(stripped):
            filler_comment_cnt += 1

    if code_line_cnt >= 8 and filler_comment_cnt >= 4 and (filler_comment_cnt / max(1, code_line_cnt)) >= 0.30:
        issues.append(
            AuditIssue(
                "CR111",
                "REVIEW",
                rel,
                1,
                f"Excessive AI-style trivial restatement comments ({filler_comment_cnt} filler comments across {code_line_cnt} code lines); retain only non-obvious invariant/why comments.",
            )
        )

    # Tokenize for comments & identifiers (CR102) without penalizing math Unicode in docstrings
    try:
        tok_stream = list(tokenize.generate_tokens(io.StringIO(src).readline))
        for tok in tok_stream:
            if tok.type == tokenize.COMMENT and CJK_RE.search(tok.string):
                issues.append(AuditIssue("CR102", "REVIEW", rel, tok.start[0], "Non-English (CJK) characters in comment; translate to English for international review."))
            elif tok.type == tokenize.NAME and CJK_RE.search(tok.string):
                issues.append(AuditIssue("CR102", "REVIEW", rel, tok.start[0], f"Non-English identifier {tok.string!r}; rename to ASCII identifier."))
    except (tokenize.TokenError, IndentationError):
        pass

    is_entry = _is_entrypoint_py(fp, src)
    try:
        tree = ast.parse(src, filename=rel)
    except SyntaxError as exc:
        issues.append(AuditIssue("CR100", "ERROR", rel, exc.lineno or 1, f"Python syntax error: {exc.msg}"))
        return used_libs, seeded_libs

    is_test_or_sim = any(p.startswith("test") for p in pathlib.PurePosixPath(rel).parts) or fp.name.lower().startswith(("test_", "sim_", "dgp_"))
    if not is_test_or_sim:
        for node_id in ast.walk(tree):
            if isinstance(node_id, ast.Name) and SYNTHETIC_FALLBACK_RE.fullmatch(node_id.id):
                issues.append(
                    AuditIssue(
                        "CR109",
                        "ERROR",
                        rel,
                        getattr(node_id, "lineno", 1),
                        f"Synthetic/dummy fallback symbol `{node_id.id}` used in executable code; fail loudly when benchmark data is missing.",
                    )
                )
                break

    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if ABS_PATH_RE.search(node.value):
                issues.append(AuditIssue("CR101", "ERROR", rel, getattr(node, "lineno", 1), f"Hardcoded machine path {node.value[:60]!r}; use relative paths."))
        elif isinstance(node, ast.ExceptHandler):
            ln_ex = getattr(node, "lineno", 1)
            if len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                issues.append(AuditIssue("CR109", "WARNING", rel, ln_ex, "Silent `except ...: pass` swallows runtime failures; handle specific exceptions or fail loudly."))
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call) and any(
                    _call_name(sub.func).startswith(p) for p in ("np.random.", "numpy.random.", "torch.rand", "random.random")
                ):
                    issues.append(
                        AuditIssue(
                            "CR109",
                            "ERROR",
                            rel,
                            getattr(sub, "lineno", ln_ex),
                            "Exception handler silently falls back to random synthetic data generation inside `except` block!",
                        )
                    )
                    break
        elif isinstance(node, ast.Call):
            fn_name = _call_name(node.func)
            ln = getattr(node, "lineno", 1)
            if fn_name in {"breakpoint", "pdb.set_trace", "ipdb.set_trace"}:
                issues.append(AuditIssue("CR105", "REVIEW", rel, ln, f"Debug call {fn_name}() left in source."))
            if not is_entry and fn_name == "print":
                issues.append(AuditIssue("CR105", "REVIEW", rel, ln, "print() inside library module; move progress logging to top-level runner or logging module."))

            # Per-library RNG usage vs seeding tracking (`random`, `numpy_global`, `numpy_gen`, `torch`)
            has_non_none_pos = bool(node.args) and not (isinstance(node.args[0], ast.Constant) and node.args[0].value is None)
            has_non_none_kw = any(
                kw.arg in {"seed", "entropy"} and not (isinstance(kw.value, ast.Constant) and kw.value.value is None)
                for kw in node.keywords
            )
            has_non_none_arg = has_non_none_pos or has_non_none_kw
            if (fn_name.endswith("seed_everything") or fn_name.endswith("set_all_seeds")) and has_non_none_arg:
                seeded_libs.update({"random", "numpy_global", "numpy_gen", "torch"})

            if fn_name.startswith(("random.random", "random.gauss", "random.normalvariate", "random.choice", "random.choices", "random.shuffle", "random.sample", "random.uniform", "random.randint")):
                used_libs.add("random")
            elif fn_name == "random.seed" and has_non_none_arg:
                seeded_libs.add("random")

            if fn_name.startswith(("np.random.", "numpy.random.")):
                if fn_name.endswith("seed"):
                    if has_non_none_arg:
                        seeded_libs.add("numpy_global")
                elif fn_name.endswith(("SeedSequence", "RandomState", "default_rng")):
                    if has_non_none_arg:
                        seeded_libs.add("numpy_gen")
                    else:
                        used_libs.add("numpy_gen")
                else:
                    used_libs.add("numpy_global")
            elif fn_name in {"default_rng", "RandomState"}:
                if has_non_none_arg:
                    seeded_libs.add("numpy_gen")
                else:
                    used_libs.add("numpy_gen")

            if fn_name.startswith(("torch.rand", "torch.normal", "torch.bernoulli", "torch.multinomial", "torch.poisson")):
                used_libs.add("torch")
            elif fn_name in {"torch.manual_seed", "torch.cuda.manual_seed", "torch.cuda.manual_seed_all"} and has_non_none_arg:
                seeded_libs.add("torch")

    return used_libs, seeded_libs


def _scan_r_file(fp: pathlib.Path, rel: str, issues: list[AuditIssue]) -> tuple[bool, bool]:
    src = fp.read_text(encoding="utf-8", errors="replace")
    uses_rng = False
    sets_seed = False
    for ln, line in enumerate(src.splitlines(), start=1):
        if SECRET_RE.search(line):
            issues.append(AuditIssue("CR106", "ERROR", rel, ln, "Potential hardcoded API key or secret token."))
        code_part, _, comment_part = line.partition("#")
        if comment_part and CJK_RE.search(comment_part):
            issues.append(AuditIssue("CR102", "REVIEW", rel, ln, "Non-English (CJK) characters in R comment."))
        if re.search(r"\bsetwd\s*\(", code_part) or ABS_PATH_RE.search(code_part):
            issues.append(AuditIssue("CR101", "ERROR", rel, ln, "setwd() or hardcoded machine path in R script; use project-relative paths."))
        if re.search(r"\bbrowser\s*\(", code_part):
            issues.append(AuditIssue("CR105", "REVIEW", rel, ln, "Debug browser() call left in R script."))
        if re.search(r"\b(?:rnorm|runif|rbinom|rpois|rexp|rt|sample)\s*\(", code_part):
            uses_rng = True
        if re.search(r"\bset\.seed\s*\(", code_part):
            sets_seed = True
    return uses_rng, sets_seed


def _extract_paper_floats(paper_tex: pathlib.Path) -> tuple[int, int]:
    if not paper_tex.is_file():
        return 0, 0
    txt = paper_tex.read_text(encoding="utf-8", errors="ignore")
    figs = len(re.findall(r"\\begin\s*\{\s*figure\*?\s*\}", txt))
    tabs = len(re.findall(r"\\begin\s*\{\s*table\*?\s*\}", txt))
    return figs, tabs


def _reconcile_paper_vs_code_hyperparams(
    paper_tex: pathlib.Path,
    code_blobs: list[tuple[str, str]],
    issues: list[AuditIssue],
) -> None:
    """Reconcile 6 canonical hyperparameters between manuscript prose and repository code/configs (`CR108`)."""
    if not paper_tex.is_file() or not code_blobs:
        return
    tex_clean = re.sub(r"(?<!\\)%.*", "", paper_tex.read_text(encoding="utf-8", errors="ignore"))
    for hp_name, tex_pat, code_pat in HYPERPARAM_SPECS:
        paper_vals: set[float] = set()
        for m in tex_pat.finditer(tex_clean):
            raw = next((g for g in m.groups() if g is not None), None)
            if raw is not None:
                try:
                    paper_vals.add(float(raw))
                except ValueError:
                    pass
        if not (1 <= len(paper_vals) <= 3):
            continue
        sorted_p = sorted(paper_vals)
        for rel, blob in code_blobs:
            if any(part.startswith("test") for part in pathlib.PurePosixPath(rel).parts):
                continue
            for cm in code_pat.finditer(blob):
                try:
                    cv = float(cm.group(1))
                except ValueError:
                    continue
                if not any(abs(cv - pv) <= max(1e-9, 1e-4 * abs(pv)) for pv in sorted_p):
                    p_disp = ", ".join(f"{pv:g}" for pv in sorted_p)
                    issues.append(
                        AuditIssue(
                            "CR108",
                            "WARNING",
                            rel,
                            1,
                            f"Paper-vs-code `{hp_name}` drift: manuscript states `{p_disp}`, whereas `{rel}` configures `{cv:g}`.",
                        )
                    )
                    break


def _discover_referenced_top_dirs(root: pathlib.Path) -> set[str]:
    """Check README / Makefile / top-level runner scripts so actively referenced directories are never skipped as legacy."""
    referenced: set[str] = set()
    probe_names = ("README.md", "README.rst", "readme.md", "Makefile", "run_all.sh", "reproduce.sh", "reproduction-map.csv")
    blob_parts: list[str] = []
    for nm in probe_names:
        fp = root / nm
        if fp.is_file() and fp.stat().st_size <= 256_000:
            blob_parts.append(fp.read_text(encoding="utf-8", errors="ignore"))
    blob = "\n".join(blob_parts)
    if not blob:
        return referenced
    for cand in LEGACY_TOP_DIRS:
        if re.search(rf"(?<![A-Za-z0-9_-]){re.escape(cand)}/", blob, re.I):
            referenced.add(cand.lower())
    return referenced


def audit_repository_detailed(
    repo_dir: pathlib.Path,
    profile: str = "jasa-acs",
    paper_tex: pathlib.Path | None = None,
    include_legacy: bool = False,
) -> tuple[list[AuditIssue], dict[str, object]]:
    issues: list[AuditIssue] = []
    root = repo_dir.resolve()
    used_rng_by_lib: dict[str, str] = {}
    seeded_rng_libs: set[str] = set()
    code_and_config_blobs: list[tuple[str, str]] = []
    referenced_top_dirs = _discover_referenced_top_dirs(root)
    skipped_legacy_dirs: set[str] = set()
    skipped_legacy_non_security_issues = 0

    for fp in sorted(root.rglob("*")):
        if not fp.is_file():
            continue
        rel_path = fp.relative_to(root)
        rel_dir_parts = rel_path.parts[:-1]
        if any(p in SKIP_DIRS for p in rel_dir_parts):
            continue
        rel = rel_path.as_posix()
        is_unreferenced_legacy = (
            not include_legacy
            and profile != "double-blind"
            and bool(rel_dir_parts)
            and rel_dir_parts[0].lower() in LEGACY_TOP_DIRS
            and rel_dir_parts[0].lower() not in referenced_top_dirs
        )
        if is_unreferenced_legacy:
            skipped_legacy_dirs.add(rel_dir_parts[0])
            # Security checks (`CR106`: leaked secrets or `.env`) ALWAYS run even in legacy folders!
            if fp.name == ".env":
                issues.append(AuditIssue("CR106", "ERROR", rel, 1, ".env file present inside legacy directory; remove before archiving or release."))
            elif fp.stat().st_size <= 512_000 and fp.suffix.lower() in {".py", ".r", ".sh", ".yaml", ".yml", ".toml", ".json", ".txt", ".md"}:
                txt_leg = fp.read_text(encoding="utf-8", errors="ignore")
                for ln_no, ln_str in enumerate(txt_leg.splitlines(), start=1):
                    if SECRET_RE.search(ln_str):
                        issues.append(AuditIssue("CR106", "ERROR", rel, ln_no, "Potential hardcoded API key or secret token in legacy file."))
                if ABS_PATH_RE.search(txt_leg) or SCRATCH_VERSION_FILE_RE.search(fp.name):
                    skipped_legacy_non_security_issues += 1
            continue
        if SCRATCH_VERSION_FILE_RE.search(fp.name):
            issues.append(
                AuditIssue(
                    "CR110",
                    "WARNING",
                    rel,
                    1,
                    f"Leftover scratch version filename `{fp.name}` in repository; archive old iterations in Git history rather than shipping `*_v2_final*` files.",
                )
            )
        if fp.name == ".env":
            issues.append(AuditIssue("CR106", "ERROR", rel, 1, ".env file present inside repository; exclude from release."))
        elif fp.suffix.lower() == ".py":
            u_libs, s_libs = _scan_python_file(fp, rel, issues)
            for lib in u_libs:
                used_rng_by_lib.setdefault(lib, rel)
            seeded_rng_libs.update(s_libs)
            code_and_config_blobs.append((rel, fp.read_text(encoding="utf-8", errors="ignore")))
        elif fp.suffix.lower() == ".r":
            u_rng, s_seed = _scan_r_file(fp, rel, issues)
            if u_rng:
                used_rng_by_lib.setdefault("r", rel)
            if s_seed:
                seeded_rng_libs.add("r")
        elif fp.suffix.lower() in {".yaml", ".yml", ".toml", ".json"} and fp.stat().st_size <= 256_000:
            code_and_config_blobs.append((rel, fp.read_text(encoding="utf-8", errors="ignore")))
        elif fp.suffix.lower() == ".ipynb":
            try:
                nb = json.loads(fp.read_text(encoding="utf-8"))
                cells = nb.get("cells", [])
                has_outputs = any(bool(c.get("outputs")) for c in cells if c.get("cell_type") == "code")
                exec_nums = [c.get("execution_count") for c in cells if c.get("cell_type") == "code" and c.get("execution_count") is not None]
                if has_outputs or (exec_nums and exec_nums != list(range(1, len(exec_nums) + 1))):
                    issues.append(AuditIssue("CR107", "REVIEW", rel, 1, "Notebook contains saved cell outputs or out-of-order execution counts; verify clean restart-and-run-all."))
            except Exception:
                pass

    unseeded_libs = sorted(set(used_rng_by_lib) - seeded_rng_libs)
    for ulib in unseeded_libs:
        first_rel = used_rng_by_lib[ulib]
        issues.append(
            AuditIssue(
                "CR104",
                "REVIEW",
                first_rel,
                1,
                f"Stochastic `{ulib}` RNG calls detected without matching `{ulib}` seed initialization (seeding PyTorch alone does not seed NumPy/Python `random`).",
            )
        )

    if paper_tex is not None:
        _reconcile_paper_vs_code_hyperparams(paper_tex, code_and_config_blobs, issues)

    # Dependency manifest check (CR103)
    req_txt = root / "requirements.txt"
    has_lock = any((root / fn).is_file() for fn in ("uv.lock", "poetry.lock", "Pipfile.lock", "renv.lock", "environment.yml", "pyproject.toml"))
    if req_txt.is_file():
        lines = [ln.strip() for ln in req_txt.read_text(encoding="utf-8", errors="ignore").splitlines() if ln.strip() and not ln.strip().startswith("#")]
        unpinned = [ln for ln in lines if not any(op in ln for op in ("==", ">=", "~=", "@"))]
        if unpinned:
            issues.append(AuditIssue("CR103", "WARNING", "requirements.txt", 1, f"{len(unpinned)} dependency line(s) lack version pins (e.g. {unpinned[0]!r})."))
    elif not has_lock:
        issues.append(AuditIssue("CR103", "WARNING", ".", 1, "No dependency manifest found (requirements.txt, pyproject.toml, environment.yml, or renv.lock)."))

    # README, reproduction mapping, runtime disclosure, emoji/dead-badge check, LICENSE, CITATION.cff
    readme_fp = next((root / nm for nm in ("README.md", "README.rst", "readme.md") if (root / nm).is_file()), None)
    repro_csv = root / "reproduction-map.csv"
    if readme_fp is None:
        issues.append(AuditIssue("CR201", "ERROR", "README.md", 1, "Missing README.md with installation and figure/table reproduction instructions."))
    else:
        r_txt = readme_fp.read_text(encoding="utf-8", errors="ignore")
        has_fig_tab_map = repro_csv.is_file() or bool(re.search(r"\b(?:Figure|Fig\.|Table)\s*1\b", r_txt, re.I))
        if not has_fig_tab_map:
            sev = "ERROR" if profile == "jasa-acs" else "WARNING"
            issues.append(AuditIssue("CR201", sev, readme_fp.name, 1, "README lacks an explicit Figure/Table -> script reproduction mapping (and no reproduction-map.csv found)."))
        if paper_tex is not None and paper_tex.is_file():
            n_figs, n_tabs = _extract_paper_floats(paper_tex)
            for k in range(1, n_figs + 1):
                if not re.search(rf"\b(?:Figure|Fig\.?)\s*{k}\b", r_txt, re.I) and not repro_csv.is_file():
                    issues.append(AuditIssue("CR201", "WARNING", readme_fp.name, 1, f"Paper contains Figure {k}, which is not mentioned in {readme_fp.name}."))
            for k in range(1, n_tabs + 1):
                if not re.search(rf"\bTable\s*{k}\b", r_txt, re.I) and not repro_csv.is_file():
                    issues.append(AuditIssue("CR201", "WARNING", readme_fp.name, 1, f"Paper contains Table {k}, which is not mentioned in {readme_fp.name}."))
        if not re.search(r"\b(?:runtime|minutes?|hours?|seconds?|CPU|GPU|RAM|compute)\b", r_txt, re.I):
            issues.append(AuditIssue("CR202", "WARNING", readme_fp.name, 1, "README does not state expected compute hardware or approximate runtime."))
        if README_EMOJI_SPAM_RE.search(r_txt) or DEAD_BADGE_RE.search(r_txt):
            issues.append(
                AuditIssue(
                    "CR205",
                    "REVIEW",
                    readme_fp.name,
                    1,
                    "README contains AI-toy emoji spam (`🚀`/`🔥`/`✨`) or placeholder/dead badge URLs (`example.com` / `USERNAME/REPO`).",
                )
            )

    if profile != "double-blind":
        if not any((root / nm).is_file() for nm in ("LICENSE", "LICENSE.txt", "LICENSE.md")):
            issues.append(AuditIssue("CR203", "WARNING", "LICENSE", 1, "Missing LICENSE file for public/archival release."))
        if not (root / "CITATION.cff").is_file():
            issues.append(AuditIssue("CR204", "INFO", "CITATION.cff", 1, "Consider adding CITATION.cff for GitHub & Zenodo software citation."))

    meta: dict[str, object] = {
        "skipped_legacy_dirs": sorted(skipped_legacy_dirs),
        "skipped_legacy_non_security_issues": skipped_legacy_non_security_issues,
        "include_legacy": include_legacy or (profile == "double-blind"),
    }
    return issues, meta


def audit_repository(
    repo_dir: pathlib.Path,
    profile: str = "jasa-acs",
    paper_tex: pathlib.Path | None = None,
    include_legacy: bool = False,
) -> list[AuditIssue]:
    issues, _ = audit_repository_detailed(
        repo_dir,
        profile=profile,
        paper_tex=paper_tex,
        include_legacy=include_legacy,
    )
    return issues


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Audit a research code repository for JASA ACS / NeurIPS reproducibility.")
    parser.add_argument("repo_dir", help="Path to research code repository")
    parser.add_argument("--profile", default="jasa-acs", choices=["jasa-acs", "neurips", "double-blind"])
    parser.add_argument("--paper", help="Optional path to main .tex manuscript for Figure/Table & hyperparameter reconciliation")
    parser.add_argument("--include-legacy", action="store_true", help="Audit historical/archive top-level directories for all rules instead of security-only")
    parser.add_argument("--strict", action="store_true", help="Exit 1 if any ERROR or WARNING finding is present")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    r_dir = pathlib.Path(args.repo_dir)
    if not r_dir.is_dir():
        print(f"Error: directory not found: {r_dir}", file=sys.stderr)
        return 3
    p_tex = pathlib.Path(args.paper) if args.paper else None
    issues, meta = audit_repository_detailed(
        r_dir,
        profile=args.profile,
        paper_tex=p_tex,
        include_legacy=args.include_legacy,
    )

    if args.json:
        print(
            json.dumps(
                {
                    "schema_version": "1.2",
                    "profile": args.profile,
                    "skipped_legacy_dirs": meta["skipped_legacy_dirs"],
                    "skipped_legacy_non_security_issues": meta["skipped_legacy_non_security_issues"],
                    "include_legacy": meta["include_legacy"],
                    "issues": [asdict(i) for i in issues],
                },
                indent=2,
                ensure_ascii=False,
            )
        )
    else:
        if meta["skipped_legacy_dirs"]:
            print(
                f"[INFO] Skipped non-security checks in unreferenced legacy dir(s) {meta['skipped_legacy_dirs']} "
                f"({meta['skipped_legacy_non_security_issues']} historical path/scratch note(s); pass --include-legacy to include)."
            )
        if not issues:
            print(f"[PASS] {r_dir}: 0 reproducibility issues under profile {args.profile!r}.")
        for iss in issues:
            print(f"[{iss.severity:<7s}] {iss.rule_id} {iss.path}:{iss.line} — {iss.message}")

    if args.strict and any(i.severity in {"ERROR", "WARNING"} for i in issues):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
