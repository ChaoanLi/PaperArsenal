"""`arxiv-latex-cleaner`-compatible scrubber, polyglot wrappers, clean-room allowlist export, and Nerfies project page."""

from __future__ import annotations

from datetime import datetime, timezone
import html
import os
from pathlib import Path
import re
import shutil
from typing import Any

from paper_arsenal.config import parse_toml_text
from paper_arsenal.gates import GateResult


_VERBATIM_ENV_RE = re.compile(
    r"(\\begin\{(?:verbatim|lstlisting|minted)\}.*?\\end\{(?:verbatim|lstlisting|minted)\})",
    flags=re.DOTALL,
)
_URL_MACRO_RE = re.compile(r"(\\(?:url|href)\{[^}]*\})")
_SECRET_PATTERNS = (
    re.compile(r"\b(?:ghp|gho|github_pat)_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"/scratch/(?:user|group|project)/[A-Za-z0-9._\-]+"),
    re.compile(r"/home/[A-Za-z0-9._\-]+/"),
    re.compile(r"[A-Za-z]:\\Users\\[A-Za-z0-9._\-]+\\"),
)
_DENIED_RELEASE_PARTS = {".git", ".foundry", "vault", "quarantine", "rf-inbox"}


def _find_unescaped_percent(line: str) -> int | None:
    """Locate the first unescaped `%` checking backslash-run parity (`\\\\%` is line-break `\\\\` + real comment `%`!) and skipping `\\url{...}`."""
    protected_spans = [m.span() for m in _URL_MACRO_RE.finditer(line)]
    for idx, ch in enumerate(line):
        if ch != "%":
            continue
        if any(s <= idx < e for s, e in protected_spans):
            continue
        bs_count = 0
        k = idx - 1
        while k >= 0 and line[k] == "\\":
            bs_count += 1
            k -= 1
        if bs_count % 2 == 0:
            return idx
    return None


def _strip_iffalse_blocks(text: str) -> str:
    """Balanced `\\iffalse ... \\fi` stripper handling nested `\\if...\\fi` conditionals safely."""
    token_re = re.compile(r"\\(iffalse|if[A-Za-z]+|fi)\b")
    out: list[str] = []
    pos = 0
    suppress_depth = 0
    nested_if_inside_suppress = 0

    for m in token_re.finditer(text):
        tok = m.group(1)
        if suppress_depth == 0:
            if tok == "iffalse":
                out.append(text[pos : m.start()])
                suppress_depth = 1
                nested_if_inside_suppress = 0
            else:
                out.append(text[pos : m.end()])
        else:
            if tok.startswith("if"):
                nested_if_inside_suppress += 1
            elif tok == "fi":
                if nested_if_inside_suppress > 0:
                    nested_if_inside_suppress -= 1
                else:
                    suppress_depth = 0
        pos = m.end()

    if suppress_depth == 0:
        out.append(text[pos:])
    return "".join(out)


def scrub_latex_comments_for_arxiv(tex_source: str) -> str:
    """Strip `%` comments and balanced `\\iffalse ... \\fi` blocks while preserving `verbatim`, `\\url{%20}`, `\\%`, and `%!TEX`."""
    chunks = _VERBATIM_ENV_RE.split(tex_source)
    cleaned_chunks: list[str] = []

    for idx, chunk in enumerate(chunks):
        if idx % 2 == 1:
            cleaned_chunks.append(chunk)
            continue

        sub = _strip_iffalse_blocks(chunk)
        out_lines: list[str] = []
        for raw_line in sub.splitlines():
            stripped_lead = raw_line.lstrip()
            if stripped_lead.startswith("%!TEX") or stripped_lead.startswith("%!BIB"):
                out_lines.append(raw_line)
                continue
            pct_idx = _find_unescaped_percent(raw_line)
            if pct_idx is None:
                out_lines.append(raw_line)
            else:
                prefix = raw_line[:pct_idx]
                if prefix.strip():
                    # Keep a blank `%` at end of line if original comment directly touched a macro/brace `{...%` to prevent spurious TeX whitespace!
                    keep_eol_pct = pct_idx > 0 and not raw_line[pct_idx - 1].isspace()
                    out_lines.append(prefix + ("%" if keep_eol_pct else ""))
        cleaned_chunks.append("\n".join(out_lines))

    return "\n".join(cleaned_chunks) + ("\n" if tex_source.endswith("\n") else "")


def scan_bundle_for_anonymity_and_secret_leaks(
    bundle_dir: Path,
    forbidden_tokens: list[str] | None = None,
) -> GateResult:
    """Hard Integrity Gate: scan all files, symlinks, nested `.git`, and PDF metadata/text for path, secret, or author leaks."""
    hits: list[str] = []
    extra_pats = [re.compile(re.escape(tok), re.IGNORECASE) for tok in (forbidden_tokens or []) if tok.strip()]

    for root_s, dirs, files in os.walk(bundle_dir, followlinks=False):
        rp = Path(root_s)
        for d in list(dirs):
            dp = rp / d
            rel_d = dp.relative_to(bundle_dir).as_posix()
            if dp.is_symlink():
                hits.append(f"{rel_d}: symlink directory forbidden in clean-room bundle!")
            if d in _DENIED_RELEASE_PARTS:
                hits.append(f"{rel_d}: internal/git directory `{d}` present inside release bundle!")
                dirs.remove(d)

        for fn in files:
            p = rp / fn
            rel = p.relative_to(bundle_dir).as_posix()
            if p.is_symlink():
                hits.append(f"{rel}: symlink file forbidden in clean-room bundle!")
                continue
            raw = p.read_bytes()
            if p.suffix.lower() == ".pdf":
                txt_views = [raw.decode("latin-1", errors="ignore")]
                # Also decode UTF-16BE PDF strings if present
                try:
                    import fitz  # type: ignore[import-not-found]

                    doc = fitz.open(stream=raw, filetype="pdf")
                    txt_views.append(str(doc.metadata or ""))
                    for pg in doc:
                        txt_views.append(pg.get_text("text"))
                    doc.close()
                except ImportError:
                    pass
                combined_pdf = "\n".join(txt_views)
                for ep in extra_pats:
                    if ep.search(combined_pdf):
                        hits.append(f"{rel}: PDF metadata or rendered text contains forbidden identity token!")
                for sp in _SECRET_PATTERNS:
                    if sp.search(combined_pdf):
                        hits.append(f"{rel}: PDF embeds local/cluster user path or secret matching `{sp.pattern}`")
            else:
                txt = raw.decode("utf-8", errors="ignore")
                for sp in _SECRET_PATTERNS:
                    if sp.search(txt):
                        hits.append(f"{rel}: secret or local/cluster path leak matching `{sp.pattern}`")
                for ep in extra_pats:
                    if ep.search(txt):
                        hits.append(f"{rel}: forbidden author/identity token matched")

    if hits:
        return GateResult(
            gate_name="anonymity_and_secrets",
            status="FAIL",
            summary=f"Detected {len(hits)} anonymity/secret/path leak(s) in bundle.",
            evidence={"leaks": hits[:25]},
            remediation="Strip PDF metadata, remove user/scratch paths and symlinks, and export via `release.toml`.",
        )
    return GateResult(
        gate_name="anonymity_and_secrets",
        status="PASS",
        summary="Bundle is free of `.git/`, symlinks, API secrets, user/cluster paths, and forbidden author tokens.",
    )


def _utc_to_us_eastern_fallback(ts_utc: datetime) -> datetime:
    """Pure-stdlib US Eastern (EST/EDT) conversion for minimal Windows Python installs lacking IANA `tzdata`."""
    from datetime import timedelta

    utc_dt = ts_utc.astimezone(timezone.utc)
    yr = utc_dt.year
    # 2nd Sunday in March at 07:00 UTC (02:00 EST -> 03:00 EDT)
    mar1_wday = datetime(yr, 3, 1, tzinfo=timezone.utc).weekday()  # Mon=0..Sun=6
    first_sun_mar = 1 + ((6 - mar1_wday) % 7)
    second_sun_mar = first_sun_mar + 7
    dst_start_utc = datetime(yr, 3, second_sun_mar, 7, 0, tzinfo=timezone.utc)
    # 1st Sunday in November at 06:00 UTC (02:00 EDT -> 01:00 EST)
    nov1_wday = datetime(yr, 11, 1, tzinfo=timezone.utc).weekday()
    first_sun_nov = 1 + ((6 - nov1_wday) % 7)
    dst_end_utc = datetime(yr, 11, first_sun_nov, 6, 0, tzinfo=timezone.utc)

    offset_hours = -4 if (dst_start_utc <= utc_dt < dst_end_utc) else -5
    return utc_dt.astimezone(timezone(timedelta(hours=offset_hours)))


def build_arxiv_1401_et_checklist(
    arxiv_title: str,
    camera_ready_title: str = "",
    submission_utc: datetime | None = None,
) -> dict[str, Any]:
    """Verify arXiv `14:01 ET` Mon–Thu top-slot timing window and strict Google Scholar title-parity lock."""
    title_match = (not camera_ready_title) or (" ".join(arxiv_title.split()).lower() == " ".join(camera_ready_title.split()).lower())
    ts_utc = submission_utc or datetime.now(timezone.utc)
    if ts_utc.tzinfo is None:
        ts_utc = ts_utc.replace(tzinfo=timezone.utc)

    tz_engine = "zoneinfo"
    try:
        from zoneinfo import ZoneInfo

        et_dt = ts_utc.astimezone(ZoneInfo("America/New_York"))
    except Exception:
        tz_engine = "us_eastern_dst_fallback"
        et_dt = _utc_to_us_eastern_fallback(ts_utc)

    et_clock_str = et_dt.strftime("%a %H:%M ET")
    in_golden_window = (et_dt.weekday() in {0, 1, 2, 3}) and (et_dt.hour == 14) and (1 <= et_dt.minute <= 20)

    return {
        "checked_at_utc": ts_utc.isoformat(),
        "eastern_clock": et_clock_str,
        "timezone_engine": tz_engine,
        "in_1401_et_golden_window": in_golden_window,
        "recommended_window": "Submit Mon–Thu between 14:01 and 14:15 America/New_York (right after daily 14:00 ET cutoff for top-of-mailing placement; Haque & Ginsparg).",
        "title_parity_ok": title_match,
        "passed": title_match,
        "title_warning": "" if title_match else "BLOCKED: Title differs between arXiv and proceedings — splits Google Scholar citation graph!",
    }


def scaffold_polyglot_trust_wrapper(
    out_dir: Path,
    pkg_name: str,
    target_venue: str,
    core_entrypoint: str = "core_engine.py",
) -> dict[str, str]:
    """Generate executable thin venue trust wrappers calling ONE authoritative reference core (zero duplicated algorithm code)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_mod = re.sub(r"[^a-zA-Z0-9_]", "_", pkg_name)
    core_py = out_dir / core_entrypoint
    if not core_py.is_file():
        core_py.write_text(
            "\n".join(
                [
                    '"""Single-source-of-truth authoritative algorithm core."""',
                    "from __future__ import annotations",
                    "import json, sys",
                    "",
                    "def run_estimator(values: list[float], alpha: float = 0.05) -> dict[str, float]:",
                    "    n = max(1, len(values))",
                    "    mean_v = sum(values) / float(n)",
                    "    return {'estimate': round(mean_v, 6), 'alpha': float(alpha), 'n': float(n)}",
                    "",
                    "if __name__ == '__main__':",
                    "    payload = json.loads(sys.argv[1]) if len(sys.argv) > 1 else {'values': [1.0, 2.0, 3.0], 'alpha': 0.05}",
                    "    print(json.dumps(run_estimator(payload['values'], payload.get('alpha', 0.05))))",
                    "",
                ]
            ),
            encoding="utf-8",
        )

    v_low = target_venue.lower()
    if any(k in v_low for k in ("jasa", "biometrika", "jrss", "aoas", "technometrics")):
        r_dir = out_dir / "r_package"
        (r_dir / "R").mkdir(parents=True, exist_ok=True)
        (r_dir / "vignettes").mkdir(parents=True, exist_ok=True)
        desc = r_dir / "DESCRIPTION"
        desc.write_text(
            f"Package: {pkg_name.replace('_', '')}\nTitle: Thin R Wrapper Around Reference Core\nVersion: 0.1.0\nLicense: MIT + file LICENSE\nSystemRequirements: Python (>= 3.10)\n",
            encoding="utf-8",
        )
        r_bridge = r_dir / "R" / "bridge.R"
        r_bridge.write_text(
            "\n".join(
                [
                    "# Thin R bridge calling the single authoritative Python core (zero duplicate math implementation)",
                    f"run_{safe_mod} <- function(values, alpha = 0.05, python_bin = 'python') {{",
                    "  arg <- sprintf('{\"values\": [%s], \"alpha\": %f}', paste(values, collapse=','), alpha)",
                    f"  out <- system2(python_bin, args = c( shQuote(normalizePath('../../{core_entrypoint}')), shQuote(arg) ), stdout = TRUE)",
                    "  return(out)",
                    "}",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        vig = r_dir / "vignettes" / "reproduce_main_tables.Rmd"
        vig.write_text(
            "---\ntitle: \"Reproducing Main Tables via Single-Core Bridge\"\noutput: html_document\n---\n\n"
            f"```r\nsource('../R/bridge.R')\nrun_{safe_mod}(c(1.0, 2.0, 3.0), alpha = 0.05)\n```\n",
            encoding="utf-8",
        )
        return {"ecosystem": "R_CRAN_JASA_AER", "core": str(core_py), "description": str(desc), "r_bridge": str(r_bridge), "vignette": str(vig)}

    if any(k in v_low for k in ("management", "operations", "informs", "juq")):
        jl_dir = out_dir / "julia_benchmark"
        jl_dir.mkdir(parents=True, exist_ok=True)
        proj = jl_dir / "Project.toml"
        proj.write_text(f'name = "{pkg_name}"\nversion = "0.1.0"\n', encoding="utf-8")
        bench = jl_dir / "run_equal_budget_solver.jl"
        bench.write_text(
            "\n".join(
                [
                    "# Equal-thread, equal-walltime solver gap harness invoking authoritative core",
                    "const THREAD_CAP = 1",
                    "const WALLTIME_SEC = 60.0",
                    f'function invoke_reference_core(json_payload::String)',
                    f'    return read(`python ../{core_entrypoint} $json_payload`, String)',
                    "end",
                    'println(invoke_reference_core("{\\"values\\": [1.0, 2.0, 3.0], \\"alpha\\": 0.05}"))',
                    "",
                ]
            ),
            encoding="utf-8",
        )
        return {"ecosystem": "Julia_JuMP_OR", "core": str(core_py), "project_toml": str(proj), "harness": str(bench)}

    demo_dir = out_dir / "demo"
    demo_dir.mkdir(parents=True, exist_ok=True)
    app_py = demo_dir / "app.py"
    app_py.write_text(
        "\n".join(
            [
                '"""Thin interactive Gradio / CLI demo importing authoritative core with zero duplicate logic."""',
                "import pathlib, sys",
                "sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))",
                f"from {Path(core_entrypoint).stem} import run_estimator",
                "",
                "def predict_csv_numbers(csv_numbers: str, alpha: float = 0.05) -> dict:",
                "    vals = [float(x.strip()) for x in csv_numbers.split(',') if x.strip()]",
                "    return run_estimator(vals, alpha=alpha)",
                "",
                "if __name__ == '__main__':",
                "    print(predict_csv_numbers('1.0, 2.0, 3.0'))",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return {"ecosystem": "Python_pip_Gradio", "core": str(core_py), "demo_app": str(app_py)}


def verify_single_core_and_five_year_reuse_surface(
    repo_dir: Path,
    tex_text: str = "",
) -> GateResult:
    """Verify single-source-of-truth wrapper discipline AND the 30s / 3m / 30m 5-Year Citation-Reuse Surface."""
    readme_fp = next((repo_dir / nm for nm in ("README.md", "readme.md") if (repo_dir / nm).is_file()), None)
    readme_txt = readme_fp.read_text(encoding="utf-8", errors="ignore") if readme_fp else ""

    # 1. Single-core parity: wrapper files (`bridge.R`, `app.py`, `run_equal_budget_solver.jl`) must invoke/import core, not reimplement loops!
    duplicate_core_warnings: list[str] = []
    py_core_defs: list[str] = []
    for wf in sorted(repo_dir.rglob("*")):
        if not wf.is_file():
            continue
        if wf.suffix.lower() == ".py":
            ptxt = wf.read_text(encoding="utf-8", errors="ignore")
            if re.search(r"^\s*def\s+run_estimator\s*\(", ptxt, re.M):
                py_core_defs.append(wf.relative_to(repo_dir).as_posix())
            continue
        if wf.suffix.lower() not in {".r", ".jl"}:
            continue
        wtxt = wf.read_text(encoding="utf-8", errors="ignore")
        calls_core = ("system2" in wtxt) or ("reticulate" in wtxt) or ("python" in wtxt) or ("ccall" in wtxt)
        if not calls_core and len(re.findall(r"\b(?:for|while)\b", wtxt)) >= 3:
            duplicate_core_warnings.append(f"`{wf.relative_to(repo_dir).as_posix()}` reimplements multi-loop logic instead of wrapping the single authoritative core!")
    if len(py_core_defs) == 0:
        duplicate_core_warnings.append("Zero identifiable authoritative core definitions (`def run_estimator(`) found in repository!")
    elif len(py_core_defs) > 1:
        duplicate_core_warnings.append(f"Multiple independent `run_estimator` core definitions detected across Python files: {py_core_defs}")

    # 2. 30s / 3m / 30m Reuse Surface:
    has_exec_script = any(
        wf.is_file() and wf.suffix.lower() in {".py", ".r", ".jl"} and wf.stat().st_size > 20
        for wf in repo_dir.rglob("*")
    )
    # - 30s: Named theorem/estimator in `.tex` (`\begin{theorem}[Name]`) OR punchy takeaway header in README
    has_30s_hook = bool(
        re.search(r"\\begin\{(?:theorem|algorithm)\}\s*\[[^\]]{3,}\]", tex_text, re.I)
        or re.search(r"(?:##\s*(?:Quick\s*Summary|30[- ]Second|TL;DR|Core\s+Takeaway)|named\s+estimator)", readme_txt, re.I)
    )
    # - 3m: Runnable quickstart code block in README + actual executable script present on disk!
    has_3m_toy = has_exec_script and bool(
        re.search(r"```(?:bash|sh|python|r|julia)?\s*\n.*?(?:python|pip|import|run_|source\()", readme_txt, re.I | re.S)
    )
    # - 30m: Plug-your-own-data entrypoint (`--data`, `--input`, `.csv`, `run_estimator(`, `fit(`)
    code_blob = "\n".join(
        p.read_text(encoding="utf-8", errors="ignore")
        for p in sorted(repo_dir.rglob("*.py"))[:20]
        if p.is_file()
    )
    has_30m_byod = bool(
        re.search(r"(?:--data|--input|read_csv|def\s+(?:fit|predict|run_estimator|evaluate)\s*\()", readme_txt + "\n" + code_blob, re.I)
    )

    missing_tiers = [
        t for t, ok in (("30s_named_hook", has_30s_hook), ("3m_toy_quickstart", has_3m_toy), ("30m_plug_your_own_data_api", has_30m_byod)) if not ok
    ]
    if duplicate_core_warnings or missing_tiers:
        return GateResult(
            "reuse_and_single_core_surface",
            "FAIL",
            summary=f"Reuse/Single-Core check failed: duplicate_core={len(duplicate_core_warnings)}, missing_tiers={missing_tiers}.",
            evidence={"duplicate_core_warnings": duplicate_core_warnings, "missing_reuse_tiers": missing_tiers},
            remediation="Keep algorithm math in one core module and provide 30s named hook + 3m runnable example + 30m external-data API in README.",
        )
    return GateResult(
        "reuse_and_single_core_surface",
        "PASS",
        summary="Verified single-source-of-truth wrapper discipline and 30s / 3m / 30m citation-reuse surface.",
    )


def export_clean_room_release(
    project_dir: Path,
    release_toml_path: Path,
    export_dir: Path,
    forbidden_tokens: list[str] | None = None,
) -> GateResult:
    """Export ONLY resolved allowlisted paths into a disjoint clean directory (blocks `.`, `..`, symlinks, and `.foundry/`)."""
    proj_resolved = project_dir.resolve()
    exp_resolved = export_dir.resolve()
    if exp_resolved == proj_resolved or proj_resolved in exp_resolved.parents or exp_resolved in proj_resolved.parents:
        return GateResult(
            "clean_room_export",
            "FAIL",
            summary="`export_dir` must be strictly disjoint from `project_dir`!",
        )

    cfg = parse_toml_text(release_toml_path.read_text(encoding="utf-8"))
    allowlist: list[str] = list(cfg.get("allowlist", []))
    if not allowlist:
        return GateResult("clean_room_export", "FAIL", summary="`release.toml` contains an empty `allowlist`.")

    validated_pairs: list[tuple[Path, Path, str]] = []
    for rel_pat in allowlist:
        raw_p = Path(rel_pat)
        if raw_p.is_absolute():
            return GateResult("clean_room_export", "FAIL", summary=f"Absolute path forbidden in allowlist: {rel_pat}")
        src = (proj_resolved / raw_p).resolve()
        if src == proj_resolved or proj_resolved not in src.parents:
            return GateResult("clean_room_export", "FAIL", summary=f"Allowlist entry `{rel_pat}` resolves to root or escapes project!")
        rel_clean = src.relative_to(proj_resolved)
        if set(rel_clean.parts) & _DENIED_RELEASE_PARTS:
            return GateResult("clean_room_export", "FAIL", summary=f"Allowlist entry `{rel_pat}` touches restricted internal path!")
        if not src.exists() or (proj_resolved / raw_p).is_symlink():
            return GateResult("clean_room_export", "FAIL", summary=f"Allowlisted artifact missing or is a symlink: {rel_pat}")
        validated_pairs.append((src, exp_resolved / rel_clean, rel_clean.as_posix()))

    import json as _json

    if exp_resolved.exists():
        has_entries = any(exp_resolved.iterdir())
        marker = exp_resolved / ".arsenal_export_manifest.json"
        if has_entries:
            if not marker.is_file() or marker.is_symlink():
                return GateResult(
                    "clean_room_export",
                    "FAIL",
                    summary=f"Refusing to overwrite non-empty directory `{exp_resolved}` that was not created by PaperArsenal export.",
                )
            try:
                m_obj = _json.loads(marker.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                m_obj = {}
            owned_files = set(m_obj.get("files") or []) if m_obj.get("exported_by") == "PaperArsenal" else set()
            if not owned_files and m_obj.get("exported_by") != "PaperArsenal":
                return GateResult(
                    "clean_room_export",
                    "FAIL",
                    summary=f"Invalid `.arsenal_export_manifest.json` ownership in `{exp_resolved}`; refusing destructive delete.",
                )
            unmanaged: list[str] = []
            for ex_p in exp_resolved.rglob("*"):
                if ex_p == marker:
                    continue
                if ex_p.is_symlink():
                    unmanaged.append(ex_p.relative_to(exp_resolved).as_posix())
                elif ex_p.is_file():
                    rel_ex = ex_p.relative_to(exp_resolved).as_posix()
                    if rel_ex not in owned_files:
                        unmanaged.append(rel_ex)
            if unmanaged:
                return GateResult(
                    "clean_room_export",
                    "FAIL",
                    summary=f"Refusing to overwrite `{exp_resolved}` because unmanaged file(s) exist: {unmanaged[:5]}",
                )
        shutil.rmtree(exp_resolved)
    exp_resolved.mkdir(parents=True, exist_ok=True)

    copied: list[str] = []
    for src, dst, rel_label in validated_pairs:
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(
                src,
                dst,
                symlinks=True,
                ignore=shutil.ignore_patterns(".git", ".foundry", "vault", "quarantine", "__pycache__"),
                dirs_exist_ok=True,
            )
        else:
            shutil.copy2(src, dst, follow_symlinks=False)
        copied.append(rel_label)

    leak_gate = scan_bundle_for_anonymity_and_secret_leaks(exp_resolved, forbidden_tokens=forbidden_tokens)
    if leak_gate.status != "PASS":
        return leak_gate

    all_exported_files = sorted(
        p.relative_to(exp_resolved).as_posix()
        for p in exp_resolved.rglob("*")
        if p.is_file() and p.name != ".arsenal_export_manifest.json"
    )
    (exp_resolved / ".arsenal_export_manifest.json").write_text(
        _json.dumps({"exported_by": "PaperArsenal", "copied": copied, "files": all_exported_files}, indent=2) + "\n",
        encoding="utf-8",
    )
    return GateResult(
        gate_name="clean_room_export",
        status="PASS",
        summary=f"Exported {len(copied)} allowlisted path(s) cleanly to `{exp_resolved}`.",
        evidence={"export_dir": str(exp_resolved), "copied": copied},
    )


def build_nerfies_project_page_and_outreach(
    out_dir: Path,
    title: str,
    authors_line: str,
    venue: str,
    one_line_takeaway: str,
    bibtex_entry: str,
) -> dict[str, str]:
    """Generate a clean Nerfies/Academic-Project-Page-inspired `index.html` + 5-post outreach thread draft."""
    out_dir.mkdir(parents=True, exist_ok=True)
    e_title = html.escape(title)
    e_auth = html.escape(authors_line)
    e_venue = html.escape(venue)
    e_take = html.escape(one_line_takeaway)
    e_bib = html.escape(bibtex_entry.strip())

    page_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{e_title}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; color: #1e293b; max-width: 880px; margin: 0 auto; padding: 42px 20px; line-height: 1.65; }}
  .hero {{ text-align: center; margin-bottom: 36px; }}
  h1 {{ font-size: 30px; line-height: 1.25; margin-bottom: 10px; }}
  .venue {{ display: inline-block; background: #e0f2fe; color: #0369a1; font-weight: 600; padding: 4px 12px; border-radius: 999px; font-size: 14px; }}
  pre {{ background: #f8fafc; border: 1px solid #e2e8f0; padding: 16px; border-radius: 8px; overflow-x: auto; font-size: 13px; }}
  footer {{ margin-top: 48px; font-size: 12px; color: #64748b; border-top: 1px solid #e2e8f0; padding-top: 16px; }}
</style>
</head>
<body>
  <div class="hero">
    <span class="venue">{e_venue}</span>
    <h1>{e_title}</h1>
    <p>{e_auth}</p>
    <p><strong>TL;DR:</strong> {e_take}</p>
  </div>
  <h2>Citation</h2>
  <pre><code>{e_bib}</code></pre>
  <footer>Website layout inspired by the Nerfies / Academic Project Page template (CC BY-SA 4.0; zero tracking scripts).</footer>
</body>
</html>
"""
    idx_path = out_dir / "index.html"
    idx_path.write_text(page_html, encoding="utf-8")

    thread_md = "\n".join(
        [
            f"# Launch Thread & Poster Core ({venue})",
            f"1/5 **{title}** ({venue}): {one_line_takeaway} [Attach Figure 1 Hero]",
            "2/5 **Why standard methods break:** Show the exact stress regime / conceptual bottleneck.",
            "3/5 **Key mechanism:** One clean insight + Theorem/Figure anchor.",
            "4/5 **Honest benchmarks & scope:** Matched-budget gains + exact boundary where assumptions degrade.",
            "5/5 **3-minute quickstart:** Paper, clean reproducible code, and drop-in example.",
            "",
        ]
    )
    thread_path = out_dir / "outreach_thread_and_poster.md"
    thread_path.write_text(thread_md, encoding="utf-8")
    return {"project_page_html": str(idx_path), "outreach_md": str(thread_path)}
