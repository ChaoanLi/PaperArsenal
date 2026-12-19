"""Safe AST non-vacuous bound evaluator, Lean 4 `@[megatheorem]` / `#print axioms` auditor, and mathiness diagnostics."""

from __future__ import annotations

import ast
import json
import math
import operator
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any

from foundry.gates import GateResult


_SAFE_MATH_FUNCS = {
    "sqrt": math.sqrt,
    "log": math.log,
    "log2": math.log2,
    "log10": math.log10,
    "exp": math.exp,
    "abs": abs,
    "min": min,
    "max": max,
}

_SAFE_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
}

_SAFE_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

# Strictly standard foundational Lean 4 axioms (excludes `Lean.trustCompiler` / `ofReduceBool` `native_decide` bypasses!)
_STANDARD_LEAN4_AXIOMS = {
    "propext",
    "Classical.choice",
    "Quot.sound",
}


def _eval_safe_math_ast(node: ast.AST, env: dict[str, float]) -> float:
    """Evaluate a mathematical formula AST safely with ZERO `eval()` and user-parameter precedence."""
    if isinstance(node, ast.Expression):
        return _eval_safe_math_ast(node.body, env)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.Name):
        if node.id in env:
            return float(env[node.id])
        if node.id == "pi":
            return math.pi
        if node.id == "e":
            return math.e
        raise ValueError(f"Unbound parameter `{node.id}` in bound expression.")
    if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_UNARY_OPS:
        return float(_SAFE_UNARY_OPS[type(node.op)](_eval_safe_math_ast(node.operand, env)))
    if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_BIN_OPS:
        left = _eval_safe_math_ast(node.left, env)
        right = _eval_safe_math_ast(node.right, env)
        if isinstance(node.op, ast.Pow) and abs(right) > 64:
            raise ValueError(f"Exponent magnitude {right} exceeds safety limit.")
        return float(_SAFE_BIN_OPS[type(node.op)](left, right))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _SAFE_MATH_FUNCS:
        if node.keywords:
            raise ValueError("Keyword arguments forbidden in math bound AST.")
        args = [_eval_safe_math_ast(a, env) for a in node.args]
        return float(_SAFE_MATH_FUNCS[node.func.id](*args))
    raise ValueError(f"Disallowed AST construct in bound expression: {type(node).__name__}")


def evaluate_bound_non_vacuous(
    bound_expr: str,
    experimental_params: dict[str, float],
    trivial_baseline: float = 1.0,
    theorem_label: str = "Theorem 1",
) -> GateResult:
    """Hard Integrity Gate: plug finite experimental `(n, p, delta, ...)` into explicit upper bound and verify `< trivial_baseline`."""
    if not math.isfinite(trivial_baseline) or trivial_baseline <= 0.0:
        return GateResult(
            gate_name="non_vacuous_bound",
            status="FAIL",
            summary=f"Invalid `trivial_baseline` ({trivial_baseline}); must be finite and > 0.",
        )
    if not experimental_params or not all(math.isfinite(float(v)) for v in experimental_params.values()):
        return GateResult(
            gate_name="non_vacuous_bound",
            status="FAIL",
            summary="Non-finite or empty `experimental_params` rejected.",
        )

    try:
        parsed = ast.parse(bound_expr.strip(), mode="eval")
        val = _eval_safe_math_ast(parsed, experimental_params)
    except Exception as exc:
        return GateResult(
            gate_name="non_vacuous_bound",
            status="FAIL",
            summary=f"{theorem_label} bound evaluation error: {exc}",
            evidence={"bound_expr": bound_expr, "params": experimental_params},
        )

    if not math.isfinite(val) or val < 0.0:
        return GateResult(
            gate_name="non_vacuous_bound",
            status="FAIL",
            summary=f"{theorem_label} evaluated to invalid value {val} at experimental parameters.",
            evidence={"evaluated_bound": val, "trivial_baseline": trivial_baseline},
        )

    if val >= trivial_baseline:
        return GateResult(
            gate_name="non_vacuous_bound",
            status="FAIL",
            summary=(
                f"Vacuous bound caught on {theorem_label}: plugging in experimental regime yields "
                f"{val:.4g} >= trivial baseline {trivial_baseline:.4g}!"
            ),
            evidence={"evaluated_bound": round(val, 6), "trivial_baseline": trivial_baseline, "params": experimental_params},
            remediation="Tighten constants/rates or report the exact sample-size threshold `n_0` where the bound becomes non-trivial.",
        )

    return GateResult(
        gate_name="non_vacuous_bound",
        status="PASS",
        summary=f"{theorem_label} is non-vacuous at experimental regime ({val:.4g} < {trivial_baseline:.4g}).",
        evidence={"evaluated_bound": round(val, 6), "trivial_baseline": trivial_baseline, "params": experimental_params},
    )


def parse_lean_print_axioms_output(
    print_axioms_stdout: str,
    requested_theorems: list[str] | None = None,
    approved_megatheorems: set[str] | None = None,
) -> GateResult:
    """Multiline-safe `#print axioms` parser ensuring every requested theorem was verified free of `sorryAx`."""
    allowed = set(_STANDARD_LEAN4_AXIOMS) | set(approved_megatheorems or set())
    found_axioms: dict[str, list[str]] = {}

    for m_none in re.finditer(r"'([^']+)'\s+does not depend on any axioms", print_axioms_stdout):
        found_axioms[m_none.group(1)] = []
    for m_dep in re.finditer(r"'([^']+)'\s+depends on axioms:\s*\[([^\]]*)\]", print_axioms_stdout, flags=re.DOTALL):
        thm = m_dep.group(1)
        axs = [a.strip() for a in re.split(r"[,\s]+", m_dep.group(2)) if a.strip()]
        found_axioms[thm] = axs

    if not found_axioms:
        return GateResult(
            gate_name="lean4_axioms",
            status="FAIL",
            summary="No `#print axioms` declarations found in Lean compiler output.",
            remediation="Append `#print axioms <TheoremName>` for every principal paper lemma/theorem.",
        )

    missing_req = [t for t in (requested_theorems or []) if t not in found_axioms]
    if missing_req:
        return GateResult(
            gate_name="lean4_axioms",
            status="FAIL",
            summary=f"Requested theorem(s) missing from `#print axioms` output: {missing_req}",
            evidence={"missing_theorems": missing_req, "parsed_theorems": list(found_axioms.keys())},
        )

    sorry_theorems: list[str] = []
    unauthorized: dict[str, list[str]] = {}
    for thm, axs in found_axioms.items():
        if "sorryAx" in axs:
            sorry_theorems.append(thm)
        bad = [a for a in axs if a != "sorryAx" and a not in allowed]
        if bad:
            unauthorized[thm] = bad

    if sorry_theorems or unauthorized:
        return GateResult(
            gate_name="lean4_axioms",
            status="FAIL",
            summary=(
                f"Lean 4 formal verification failed: sorryAx in {sorry_theorems or 'none'}; "
                f"unregistered axioms in {list(unauthorized.keys()) or 'none'}."
            ),
            evidence={"sorry_theorems": sorry_theorems, "unauthorized_axioms": unauthorized, "all_axioms": found_axioms},
            remediation="Eliminate all transitive `sorry` placeholders or register classical textbook results explicitly in `approved_megatheorems`.",
        )

    return GateResult(
        gate_name="lean4_axioms",
        status="PASS",
        summary=f"Verified {len(found_axioms)} Lean 4 theorem(s) free of `sorryAx` and unauthorized axioms.",
        evidence={"verified_theorems": found_axioms, "approved_megatheorems": sorted(approved_megatheorems or [])},
    )


def _find_lake_project_root(start_dir: Path) -> Path | None:
    for cur in [start_dir.resolve(), *start_dir.resolve().parents]:
        if (cur / "lakefile.toml").is_file() or (cur / "lakefile.lean").is_file():
            return cur
    return None


def _strip_lean_comments(lean_source: str) -> str:
    no_block = re.sub(r"/-.*?-/", " ", lean_source, flags=re.S)
    return re.sub(r"--[^\n]*", "", no_block)


def extract_lean_megatheorems(lean_source: str) -> set[str]:
    """Parse `@[megatheorem]` annotated declarations from comment-stripped Lean 4 source."""
    cleaned = _strip_lean_comments(lean_source)
    pattern = re.compile(
        r"@\[\s*megatheorem[^\]]*\]\s*(?:axiom|theorem|lemma|opaque)\s+([A-Za-z0-9_'.]+)",
        re.M,
    )
    return {m.group(1) for m in pattern.finditer(cleaned)}


def verify_latex_to_lean_statement_alignment(
    latex_theorem: str,
    lean_declaration: str,
    theorem_name: str = "MainTheorem",
) -> GateResult:
    """Verify structural equivalence between a LaTeX theorem and its Lean 4 signature.

    Catches the classic formalization-cheating failure modes:
    1. Uniform-vs-Pointwise quantifier swap (LaTeX claims uniform/supremum over x, Lean puts `x` outside `ε`/`N`).
    2. Silent hypothesis strengthening (Lean adds extra `(h_extra : ...)` assumptions absent from LaTeX).
    3. Rate/direction weakening (LaTeX claims minimax `\\Theta(...)` / two-sided bound, Lean proves one-sided upper bound only).
    """
    issues: list[str] = []
    tex_clean = re.sub(r"(?<!\\)%.*", "", latex_theorem)
    tex_low = tex_clean.lower()

    lean_head = lean_declaration.split(":=", 1)[0]
    lean_norm = " ".join(lean_head.split())
    if not re.search(r"\b(?:theorem|lemma)\s+[A-Za-z0-9_'.]+", lean_norm):
        issues.append(f"`{theorem_name}`: No `theorem` or `lemma` declaration found in Lean source.")
    if re.search(r":\s*(?:True|Prop)\s*$", lean_norm):
        issues.append(f"`{theorem_name}`: Lean declaration concludes trivial stub `: True` / `: Prop` instead of formalizing the theorem claim!")

    tex_has_bound_or_eq = bool(re.search(r"(?:\\le|\\ge|\\leq|\\geq|<|>|=|\\Pr|\bProb\b)", tex_clean))
    lean_has_bound_or_eq = bool(re.search(r"(?:<=|>=|≤|≥|<|>|=|↔|\bIff\b|\bTendsto\b|\bProb\b)", lean_norm.split(":", 1)[-1] if ":" in lean_norm else lean_norm))
    if tex_has_bound_or_eq and not lean_has_bound_or_eq:
        issues.append(f"`{theorem_name}`: LaTeX theorem asserts a bound/equation, whereas Lean conclusion lacks any relational/limit predicate!")

    # 1. Uniform vs. Pointwise quantifier ordering check
    claims_uniform_in_tex = bool(
        re.search(r"\buniformly\s+(?:over|in|for)\b|\\sup_\{?[A-Za-z\\]", tex_clean, re.I)
    )
    if claims_uniform_in_tex:
        m_x_before_eps = re.search(
            r"(?:∀|forall|\()\s*[xθwf]\b[^:]*:.*?(?:∀|forall)\s*(?:ε|eps)\b.*?(?:∃|Exists)\s*[Nn]\b",
            lean_norm,
        )
        has_sup_in_lean = bool(re.search(r"\b(?:sSup|iSup|Metric\.ball|UniformContinuous|TendstoUniformly)\b|⨆", lean_norm))
        has_eps_before_x = bool(re.search(r"(?:∀|forall)\s*(?:ε|eps)\b.*?(?:∃|Exists)\s*[Nn]\b.*?(?:∀|forall)\s*[xθwf]\b", lean_norm))
        if m_x_before_eps and not has_sup_in_lean:
            issues.append(
                f"`{theorem_name}`: LaTeX claims UNIFORM guarantee (`uniformly / \\sup`), "
                "but Lean quantifies target point BEFORE `ε, ∃ N` (pointwise weakening)!"
            )
        elif not has_sup_in_lean and not has_eps_before_x:
            issues.append(
                f"`{theorem_name}`: LaTeX claims UNIFORM guarantee (`uniformly / \\sup`), "
                "but Lean declaration exhibits neither `sSup`/`iSup`/`TendstoUniformly` nor uniform `∀ ε, ∃ N, ∀ x` quantifier structure!"
            )

    # 2. Silent hypothesis strengthening check
    tex_assump_refs = set(re.findall(r"\b(?:Assumption|Condition)s?\s*(?:\(?[A-Z]?\d+\)?(?:\s*(?:--|to|and|,)\s*\(?[A-Z]?\d+\)?)?)", tex_clean, re.I))
    tex_if_clauses = len(re.findall(r"\b(?:if|suppose|assume|under|whenever|provided)\b", tex_low))
    tex_hyp_budget = max(1, len(tex_assump_refs) * 2 + tex_if_clauses)

    lean_hyp_binders = re.findall(r"\(\s*(h[A-Za-z0-9_']*)\s*:", lean_head)
    if len(lean_hyp_binders) > tex_hyp_budget + 1:
        issues.append(
            f"`{theorem_name}`: Lean signature introduces {len(lean_hyp_binders)} explicit hypotheses {lean_hyp_binders} "
            f"exceeding LaTeX theorem's stated condition budget ({tex_hyp_budget}) — check for silent assumption strengthening!"
        )
    # Also flag explicit cheating hypothesis names (`h_bounded_extra`, `h_strong`, `h_trivial`, `h_cheat`)
    suspicious_hyps = [h for h in lean_hyp_binders if re.search(r"(?:extra|cheat|trivial|stronger|oracle|assumed_bound)", h, re.I)]
    if suspicious_hyps:
        issues.append(f"`{theorem_name}`: Suspicious extra Lean hypothesis binder(s) detected: {suspicious_hyps}.")

    # 3. Minimax / two-sided `\Theta` claim vs one-sided Lean inequality
    if re.search(r"\\Theta\s*\(|\bminimax\s+optimal\b|\bif\s+and\s+only\s+if\b", tex_clean, re.I):
        if "↔" not in lean_head and "Iff" not in lean_head and not (
            ("≤" in lean_head or "<=" in lean_head) and ("≥" in lean_head or ">=" in lean_head or "∃" in lean_head)
        ):
            issues.append(
                f"`{theorem_name}`: LaTeX claims two-sided equivalence / minimax `\\Theta` optimality, "
                "but Lean declaration states only a one-sided bound without matching lower-bound / `↔` witness."
            )

    if issues:
        return GateResult(
            gate_name="latex_to_lean_alignment",
            status="FAIL",
            summary=f"LaTeX-to-Lean statement mismatch on `{theorem_name}` ({len(issues)} issue(s)).",
            evidence={"theorem": theorem_name, "issues": issues},
            remediation="Align Lean quantifiers and hypotheses exactly with the prose Theorem statement (or weaken the prose Theorem honestly).",
        )
    return GateResult(
        gate_name="latex_to_lean_alignment",
        status="PASS",
        summary=f"LaTeX theorem and Lean declaration `{theorem_name}` pass structural quantifier & hypothesis alignment.",
        evidence={"theorem": theorem_name, "lean_hypotheses": lean_hyp_binders},
    )


def verify_lean4_file(
    lean_file: Path,
    theorem_names: list[str],
    approved_megatheorems: set[str] | None = None,
    timeout_sec: int = 180,
) -> GateResult:
    """Invoke `lake env lean` (searching upward for `lakefile.toml`/`lakefile.lean`) with `#print axioms` probes."""
    lean_exe = shutil.which("lean")
    lake_exe = shutil.which("lake")
    if not lean_exe and not lake_exe:
        return GateResult(
            gate_name="lean4_compiler",
            status="UNAVAILABLE",
            summary="Lean 4 (`lean` / `lake`) is not installed on this machine.",
            remediation="Install `elan` + Lean 4 or run formal verification on a compute node with Lean 4.",
        )

    lean_src = lean_file.read_text(encoding="utf-8")
    clean_lean = _strip_lean_comments(lean_src)
    declared_axioms = set(re.findall(r"^\s*axiom\s+([A-Za-z0-9_'.]+)", clean_lean, flags=re.M))
    self_axioms = sorted(set(theorem_names) & declared_axioms)
    if self_axioms:
        return GateResult(
            gate_name="lean4_axioms",
            status="FAIL",
            summary=f"Requested theorem(s) {self_axioms} are declared as `axiom` rather than proved `theorem`/`lemma`!",
            evidence={"axiom_masquerading_as_theorem": self_axioms},
        )
    auto_mega = extract_lean_megatheorems(clean_lean)
    effective_mega = set(approved_megatheorems or set())
    pending_pi_mega = sorted(auto_mega - effective_mega)
    probe_lines = [lean_src] + [f"#print axioms {t}" for t in theorem_names]
    probe_file = lean_file.with_name(f".foundry_probe_{lean_file.name}")
    probe_file.write_text("\n".join(probe_lines) + "\n", encoding="utf-8")
    lake_root = _find_lake_project_root(lean_file.parent)

    try:
        cmd = [lake_exe, "env", "lean", str(probe_file)] if (lake_exe and lake_root is not None) else [lean_exe or "lean", str(probe_file)]
        proc = subprocess.run(
            cmd,
            cwd=str(lake_root or lean_file.parent),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return GateResult("lean4_compiler", "BLOCKED", summary=f"Lean invocation failed/timed out: {exc}")
    finally:
        if probe_file.exists():
            try:
                probe_file.unlink()
            except OSError:
                pass

    if proc.returncode != 0:
        return GateResult(
            gate_name="lean4_compiler",
            status="FAIL",
            summary=f"Lean 4 compiler rejected `{lean_file.name}` (exit {proc.returncode}).",
            evidence={"stdout": proc.stdout[-1200:], "stderr": proc.stderr[-1200:]},
        )
    res_gate = parse_lean_print_axioms_output(
        proc.stdout,
        requested_theorems=theorem_names,
        approved_megatheorems=effective_mega,
    )
    if pending_pi_mega:
        res_gate.evidence["pending_pi_megatheorems"] = pending_pi_mega
    return res_gate


def audit_anti_mathiness_suite(tex_text: str) -> dict[str, Any]:
    """Comprehensive Anti-Mathiness verifier catching all 6 top-venue mathematical pseudo-rigor traps."""
    clean = re.sub(r"(?<!\\)%.*", "", tex_text)
    app_m = re.search(r"\\appendix\b|\\begin\s*\{\s*appendix\s*\}", clean, re.I)
    main_body = clean[: app_m.start()] if app_m else clean

    # 1. Unused `(A1)` and `\label{ass:...}` assumptions + proof handwaving
    declared_assumptions = sorted(set(re.findall(r"\(A\d+\)", clean)))
    labeled_assumptions = sorted(set(re.findall(r"\\label\s*\{\s*(ass(?:ump)?[:_][^{}\s]+)\s*\}", clean, re.I)))
    proof_blocks = "\n".join(re.findall(r"\\begin\{proof\}.*?\\end\{proof\}", clean, flags=re.DOTALL))
    unused_assumptions = [a for a in declared_assumptions if proof_blocks and a not in proof_blocks]
    for la in labeled_assumptions:
        if not re.search(r"\\(?:Cref|cref|ref|eqref)\s*\{[^{}]*\b" + re.escape(la) + r"\b[^{}]*\}", clean):
            unused_assumptions.append(la)

    handwave_hits = re.findall(
        r"([^.\n]*\b(?:clearly|obviously|trivially|it is easy to see that)\b[^.\n]*\.)",
        proof_blocks,
        flags=re.IGNORECASE,
    )

    # 2. Theory-vs-Experiment Disconnect (e.g., linear/convex theorem + deep neural experiment with zero bridge)
    thm_blocks = "\n".join(re.findall(r"\\begin\{(?:theorem|proposition|assumption)\*?\}.*?\\end\{(?:theorem|proposition|assumption)\*?\}", main_body, re.I | re.S))
    exp_m = re.search(r"\\section\*?\s*\{[^{}]*(?:experiment|empiric|evaluat)[^{}]*\}(.*)", main_body, re.I | re.S)
    exp_body = exp_m.group(1) if exp_m else ""
    assumes_linear_or_convex = bool(re.search(r"\b(?:strongly\s+convex|convex\s+loss|linear\s+model|linear\s+regression|gaussian\s+i\.i\.d)\b", thm_blocks, re.I))
    runs_deep_nonconvex = bool(re.search(r"\b(?:resnet|transformer|llama|bert|gpt|vit|deep\s+neural|convolutional\s+network)\b", exp_body, re.I))
    has_bridge_remark = bool(
        re.search(
            r"\b(?:non[- ]?convex|deep\s+network|feature\s+representation|linearized\s+regime|ntk|local\s+convex|bridge\s+the\s+gap|beyond\s+the\s+convex)\b",
            main_body,
            re.I,
        )
        and re.search(r"\b(?:remark|discussion|extension|approximation|heuristic)\b", main_body, re.I)
    )
    theory_experiment_disconnect = bool(assumes_linear_or_convex and runs_deep_nonconvex and not has_bridge_remark)

    # 3. Textbook Inequality Repackaging as Theorem 1 (never false-match "Markov chain" / "Markov decision process"!)
    first_thm_m = re.search(r"\\begin\{theorem\*?\}(?:\[[^\]]*\])?(.*?)\\end\{theorem\*?\}", main_body, re.I | re.S)
    textbook_repackaged = False
    if first_thm_m:
        t1_body = first_thm_m.group(1)
        mentions_textbook_ineq = bool(
            re.search(
                r"\b(?:hoeffding|markov|chebyshev|azuma|bernstein|jensen)(?:'s)?\s+(?:inequality|bound|lemma)\b",
                t1_body,
                re.I,
            )
        )
        has_project_estimator = bool(re.search(r"\\(?:hat|widehat|tilde|widetilde)\b|_[nTk]\b", t1_body))
        if mentions_textbook_ineq and not has_project_estimator:
            textbook_repackaged = True

    # 4. Unindexed Expectation `\mathbb{E}[` without subscript or probability-space/distribution context
    bare_expectations = re.findall(r"\\(?:mathbb|mathrm)\{E\}\s*(?!_)\[", main_body)
    mentions_measure = bool(
        re.search(
            r"(?:expectation\s+(?:is\s+)?(?:taken\s+)?(?:over|with\s+respect\s+to)|probability\s+space|\\mathcal\{P\}|\bdistribution\s+P\b|\bi\.i\.d\.\s+from\b)",
            main_body,
            re.I,
        )
    )
    unindexed_expectation_count = len(bare_expectations) if (bare_expectations and not mentions_measure) else 0

    # 5. Bare `"with high probability"` inside theorems without explicit failure rate
    bare_whp_theorems: list[str] = []
    for idx_t, tm in enumerate(re.finditer(r"\\begin\{(?:theorem|proposition|lemma)\*?\}(.*?)\\end\{(?:theorem|proposition|lemma)\*?\}", main_body, re.I | re.S), start=1):
        tb = tm.group(1)
        if re.search(r"\bwith\s+high\s+probability\b", tb, re.I) and not re.search(
            r"(?:1\s*-\s*(?:o\s*\(\s*1\s*\)|\d*\s*\\?(?:delta|eta|epsilon|varepsilon|alpha))|"
            r"[nTkp]\^\{?-|\bO\s*\(\s*[nTkp]\^\{?-|\\exp\s*\(|e\^\{?-|\\(?:delta|epsilon|eta)\s*\\in)",
            tb,
            re.I,
        ):
            bare_whp_theorems.append(f"Theorem/Lemma #{idx_t}")

    # 6. Population-vs-Sample Symbol Drift (same bare Greek symbol introduced as true/population and later called empirical/estimator)
    true_syms = set(re.findall(r"(?:true|population)\s+(?:parameter|mean|covariance|vector)\s+\$([\\A-Za-z]+)\$", main_body, re.I))
    est_syms = set(re.findall(r"(?:empirical|sample|estimated)\s+(?:estimator|estimate|mean|covariance)\s+\$([\\A-Za-z]+)\$", main_body, re.I))
    drifted_symbols = sorted(true_syms & est_syms)

    issues: list[str] = []
    advisory_warnings: list[str] = []
    if theory_experiment_disconnect:
        issues.append("Theory-vs-Experiment disconnect: theorems assume linear/convex setting while Experiments run deep neural models with zero bridging remark.")
    if textbook_repackaged:
        issues.append("Theorem 1 appears to repackage a textbook concentration inequality without project-specific estimator structure.")
    if unindexed_expectation_count > 0:
        advisory_warnings.append(f"{unindexed_expectation_count} unindexed `\\mathbb{{E}}[...]` occurrence(s); consider adding distribution subscript where multiple measures interact.")
    if bare_whp_theorems:
        issues.append(f"Bare 'with high probability' without explicit failure rate (`1-\\delta` / `1-o(1)` / `n^{{-c}}`) in: {', '.join(bare_whp_theorems)}.")
    if drifted_symbols:
        issues.append(f"Population-vs-sample symbol drift (same bare symbol used for true parameter and sample estimator): {drifted_symbols}.")
    if unused_assumptions:
        issues.append(f"Declared assumption(s) unused in proofs/cross-refs: {unused_assumptions}.")

    return {
        "passed": len(issues) == 0,
        "issues": issues,
        "advisory_warnings": advisory_warnings,
        "theory_experiment_disconnect": theory_experiment_disconnect,
        "textbook_repackaged_theorem1": textbook_repackaged,
        "unindexed_expectation_count": unindexed_expectation_count,
        "bare_whp_theorems": bare_whp_theorems,
        "population_vs_sample_symbol_drift": drifted_symbols,
        "unused_assumptions": unused_assumptions,
        "proof_handwaving_sentences": [" ".join(h.split()) for h in handwave_hits[:10]],
    }


def audit_math_hygiene_diagnostics(tex_text: str) -> dict[str, Any]:
    """Diagnostic-only math check: unused labeled assumptions, proof-skip adverbs, and advisory pre-theorem notation density."""
    declared_assumptions = sorted(set(re.findall(r"\(A\d+\)", tex_text)))
    proof_blocks = "\n".join(re.findall(r"\\begin\{proof\}.*?\\end\{proof\}", tex_text, flags=re.DOTALL))
    unused_assumptions = [a for a in declared_assumptions if proof_blocks and a not in proof_blocks]

    handwave_hits = re.findall(
        r"([^.\n]*\b(?:clearly|obviously|trivially|it is easy to see that)\b[^.\n]*\.)",
        proof_blocks,
        flags=re.IGNORECASE,
    )

    pre_thm = re.split(r"\\begin\{theorem\}", tex_text, maxsplit=1)[0]
    distinct_math_macros = set(re.findall(r"\\(?:mathcal|mathbb|hat|tilde|bar)\{[A-Za-z]\}", pre_thm))

    return {
        "declared_assumptions": declared_assumptions,
        "unused_assumptions_in_proofs": unused_assumptions,
        "proof_handwaving_sentences": [" ".join(h.split()) for h in handwave_hits[:10]],
        "pre_theorem_distinct_decorated_symbols_advisory": len(distinct_math_macros),
        "advisory_only_for_critics_and_pi": True,
    }


def export_leanblueprint_manifest(
    nodes: list[dict[str, Any]],
    output_json: Path,
) -> dict[str, Any]:
    """Export Terence-Tao-style `leanblueprint` theorem-to-Lean correspondence & dependency manifest."""
    output_json.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema": "foundry.leanblueprint/1",
        "advisory_statement_equivalence_note": (
            "Compiler axiom verification is mechanical; LaTeX-to-Lean semantic statement correspondence "
            "requires advisory cross-model + human sign-off to prevent weakened-hypothesis formalization."
        ),
        "nodes": nodes,
    }
    output_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return payload
