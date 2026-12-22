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

from paper_arsenal.gates import GateResult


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


_GENERIC_MATH_STOPWORDS = {
    "theorem",
    "lemma",
    "proposition",
    "corollary",
    "assumption",
    "condition",
    "under",
    "holds",
    "hold",
    "with",
    "that",
    "this",
    "from",
    "into",
    "over",
    "for",
    "all",
    "any",
    "some",
    "there",
    "exists",
    "forall",
    "real",
    "nat",
    "int",
    "prop",
    "type",
    "true",
    "false",
    "fun",
    "let",
    "have",
    "show",
    "exact",
    "trivial",
    "then",
    "when",
    "where",
    "such",
}


def _extract_claim_semantic_tokens(text: str) -> set[str]:
    norm = text.lower()
    norm = re.sub(r"\\([A-Za-z]+)", r" \1 ", norm)
    raw_toks = re.findall(r"[a-z][a-z0-9_]{2,}", norm)
    expanded: set[str] = set()
    for t in raw_toks:
        if t in _GENERIC_MATH_STOPWORDS:
            continue
        expanded.add(t)
        for sub in t.split("_"):
            if len(sub) >= 3 and sub not in _GENERIC_MATH_STOPWORDS:
                expanded.add(sub)
        if "uniform" in t:
            expanded.add("uniform")
        if "martingale" in t:
            expanded.add("martingale")
        if "minimax" in t:
            expanded.add("minimax")
        if "concentrat" in t:
            expanded.add("concentrat")
        if "converg" in t:
            expanded.add("converg")
    # Also include subscripted math identifiers like `M_n`, `R_n`, `X_t`, `theta`
    for m_sub in re.findall(r"\b([A-Za-z]_[A-Za-z0-9]+)\b", text):
        expanded.add(m_sub.lower())
    return expanded


def _split_lean_binders_and_conclusion(lean_sig: str) -> tuple[str, str]:
    """Split a Lean `theorem`/`lemma` header at its top-level declaration colon (ignoring `:` inside `(...)`, `[...]`, `{...}`, `⦃...⦄`)."""
    body = re.sub(r"^\s*(?:@\[[^\]]*\]\s*)*(?:(?:private|protected|noncomputable|unsafe|partial)\s+)*(?:theorem|lemma)\s+[A-Za-z0-9_'.]+\s*", "", lean_sig)
    depth = 0
    openers = {"(", "[", "{", "⦃"}
    closers = {")", "]", "}", "⦄"}
    n = len(body)
    for i, ch in enumerate(body):
        if ch in openers:
            depth += 1
        elif ch in closers:
            depth = max(0, depth - 1)
        elif ch == ":" and depth == 0:
            if i + 1 < n and body[i + 1] == "=":
                continue
            if i > 0 and body[i - 1] == ":":
                continue
            return body[:i].strip(), body[i + 1 :].strip()
    return "", body.strip()


def _strip_balanced_outer_parens(expr: str) -> str:
    """Repeatedly strip balanced outer parentheses `(Risk <= Risk)` -> `Risk <= Risk`."""
    s = expr.strip()
    while len(s) >= 2 and s[0] == "(" and s[-1] == ")":
        depth = 0
        outer_wraps_all = True
        for idx, ch in enumerate(s):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0 and idx < len(s) - 1:
                    outer_wraps_all = False
                    break
                if depth < 0:
                    outer_wraps_all = False
                    break
        if outer_wraps_all and depth == 0:
            s = s[1:-1].strip()
        else:
            break
    return s


def _check_single_claim_pair_alignment(
    claim_label: str,
    claim_tex: str,
    lean_sig: str,
    issues: list[str],
) -> None:
    c_low = claim_tex.lower()
    binders_part, concl_part_raw = _split_lean_binders_and_conclusion(lean_sig)
    concl_part = _strip_balanced_outer_parens(concl_part_raw)
    if re.search(r"^\s*(?:True|False|Prop)\s*$", concl_part) or re.search(r":\s*(?:True|False|Prop)\s*$", lean_sig):
        issues.append(
            f"`{claim_label}`: Lean declaration `{lean_sig[:56]}` concludes trivial/vacuous `: True`/`: False`/`: Prop` stub!"
        )

    # Catch reflexive syntactic tautologies (`k = k`, `(Risk <= Risk)`, `P <-> P`) and scaffold placeholder (`0 <= n`)
    m_refl = re.match(r"^\s*([^:=<>≤≥↔]+?)\s*(?:=|<=|≤|>=|≥|<->|↔)\s*([^:=<>≤≥↔]+?)\s*$", concl_part)
    if m_refl and _strip_balanced_outer_parens(" ".join(m_refl.group(1).split())) == _strip_balanced_outer_parens(
        " ".join(m_refl.group(2).split())
    ):
        issues.append(
            f"`{claim_label}`: Lean conclusion `{concl_part_raw[:56]}` is a trivial reflexive tautology (`X = X` / `X <= X`)!"
        )
    if re.match(r"^\s*0\s*(?:<=|≤)\s*[A-Za-z0-9_']+\s*$", concl_part) and not re.search(r"\bnon-?negative\b|0\s*\\le", claim_tex, re.I):
        issues.append(
            f"`{claim_label}`: Lean conclusion `{concl_part_raw[:56]}` retains scaffold placeholder `0 <= n`!"
        )

    tex_has_ineq = bool(
        re.search(r"(?:\\le|\\ge|\\leq|\\geq|<|>|\blower\s+bound\b|\bupper\s+bound\b|\bat\s+most\b|\bat\s+least\b)", claim_tex, re.I)
    )
    tex_has_bound_or_eq = tex_has_ineq or bool(re.search(r"(?:=|\\Pr|\bProb\b)", claim_tex, re.I))
    lean_has_ineq_or_limit = bool(
        re.search(
            r"(?:<=|>=|≤|≥|<|>|\bTendsto\b|\bUniformContinuous\b|\bTendstoUniformly\b|\bsSup\b|\biSup\b|\bsInf\b|\biInf\b|\bIsBigO\b|\bIsTheta\b)",
            concl_part,
        )
    )
    lean_has_bound_or_eq = lean_has_ineq_or_limit or bool(re.search(r"(?:=|↔|\bIff\b|\bProb\b)", concl_part))
    if tex_has_bound_or_eq and not lean_has_bound_or_eq:
        issues.append(
            f"`{claim_label}`: LaTeX theorem asserts a bound/equation, whereas Lean conclusion `{concl_part[:56]}` lacks any relational/limit predicate!"
        )
    elif tex_has_ineq and not lean_has_ineq_or_limit:
        issues.append(
            f"`{claim_label}`: LaTeX theorem states an inequality/bound, whereas Lean conclusion `{concl_part[:56]}` states only an equality without any inequality or limit operator!"
        )

    # 1. Uniform vs. Pointwise quantifier ordering check
    claims_uniform_in_tex = bool(
        re.search(r"\buniformly\s+(?:over|in|for)\b|\\sup_\{?[A-Za-z\\]", claim_tex, re.I)
    )
    if claims_uniform_in_tex:
        m_x_before_eps = re.search(
            r"(?:∀|forall|\()\s*[xθwf]\b[^:]*:.*?(?:∀|forall)\s*(?:ε|eps)\b.*?(?:∃|Exists)\s*[Nn]\b",
            lean_sig,
        )
        has_sup_in_lean = bool(re.search(r"\b(?:sSup|iSup|Metric\.ball|UniformContinuous|TendstoUniformly)\b|⨆", concl_part))
        has_eps_before_x = bool(
            re.search(r"(?:∀|forall)\s*(?:ε|eps)\b.*?(?:∃|Exists)\s*[Nn]\b.*?(?:∀|forall)\s*[xθwf]\b", concl_part)
        )
        if m_x_before_eps and not has_sup_in_lean:
            issues.append(
                f"`{claim_label}`: LaTeX claims UNIFORM guarantee (`uniformly / \\sup`), "
                "but Lean quantifies target point BEFORE `ε, ∃ N` (pointwise weakening)!"
            )
        elif not has_sup_in_lean and not has_eps_before_x:
            issues.append(
                f"`{claim_label}`: LaTeX claims UNIFORM guarantee (`uniformly / \\sup`), "
                "but Lean declaration exhibits neither `sSup`/`iSup`/`TendstoUniformly` nor uniform `∀ ε, ∃ N, ∀ x` quantifier structure!"
            )

    # 2. Silent hypothesis strengthening check
    tex_assump_refs = set(
        re.findall(r"\b(?:Assumption|Condition)s?\s*(?:\(?[A-Z]?\d+\)?(?:\s*(?:--|to|and|,)\s*\(?[A-Z]?\d+\)?)?)", claim_tex, re.I)
    )
    tex_if_clauses = len(re.findall(r"\b(?:if|suppose|assume|under|whenever|provided)\b", c_low))
    tex_hyp_budget = max(1, len(tex_assump_refs) * 2 + tex_if_clauses)

    lean_hyp_binders = re.findall(r"\(\s*(h[A-Za-z0-9_']*)\s*:", lean_sig)
    if len(lean_hyp_binders) > tex_hyp_budget + 1:
        issues.append(
            f"`{claim_label}`: Lean signature introduces {len(lean_hyp_binders)} explicit hypotheses {lean_hyp_binders} "
            f"exceeding LaTeX theorem's stated condition budget ({tex_hyp_budget}) — check for silent assumption strengthening!"
        )
    suspicious_hyps = [h for h in lean_hyp_binders if re.search(r"(?:extra|cheat|trivial|stronger|oracle|assumed_bound)", h, re.I)]
    if suspicious_hyps:
        issues.append(f"`{claim_label}`: Suspicious extra Lean hypothesis binder(s) detected: {suspicious_hyps}.")

    # 3. Minimax / two-sided `\Theta` / lower-bound directionality check (strictly on `concl_part`, never binder hypotheses!)
    if re.search(r"\\Theta\s*\(|\bminimax\s+optimal\b|\bif\s+and\s+only\s+if\b", claim_tex, re.I):
        if "↔" not in concl_part and "Iff" not in concl_part and not (
            ("≤" in concl_part or "<=" in concl_part) and ("≥" in concl_part or ">=" in concl_part or "∃" in concl_part)
        ):
            issues.append(
                f"`{claim_label}`: LaTeX claims two-sided equivalence / minimax `\\Theta` optimality, "
                "but Lean conclusion states only a one-sided bound without matching lower-bound / `↔` witness."
            )
    elif re.search(r"\bminimax\s+lower\s+bound\b|\blower\s+bound\b|\\ge\b|\\geq\b", claim_tex, re.I) and not re.search(
        r"\bupper\s+bound\b|\\le\b|\\leq\b", claim_tex, re.I
    ):
        if not any(op in concl_part for op in ("≥", ">=", ">", "sInf", "iInf", "⨅")) and not re.search(
            r"\b(?:minimax|lower|risk|regret|inf)\b", concl_part, re.I
        ):
            issues.append(
                f"`{claim_label}`: LaTeX states a lower bound (`minimax / lower bound / \\ge`), "
                f"whereas Lean conclusion `{concl_part[:56]}` lacks any lower-bound inequality or infimum predicate!"
            )


def verify_latex_to_lean_statement_alignment(
    latex_theorem: str,
    lean_declaration: str,
    theorem_name: str = "MainTheorem",
) -> GateResult:
    """Verify structural equivalence between EVERY LaTeX theorem/lemma/proposition and its matched Lean 4 declaration."""
    issues: list[str] = []
    tex_clean = re.sub(r"(?<!\\)%.*", "", latex_theorem)

    lean_no_comments = _strip_lean_comments(lean_declaration)
    if re.search(r"\b(?:sorry|admit)\b", lean_no_comments):
        issues.append(f"`{theorem_name}`: Lean source contains unproved `sorry` / `admit` placeholder(s).")

    decl_matches = list(
        re.finditer(
            r"(?:^|\n)\s*(?:@\[[^\]]*\]\s*)*(?:private\s+|protected\s+)?(?P<kw>theorem|lemma)\s+(?P<nm>[A-Za-z0-9_'.]+)(?P<sig>.*?)(?::=|\bwhere\b|$)",
            lean_no_comments,
            flags=re.DOTALL,
        )
    )
    lean_decls: list[dict[str, str]] = []
    for m in decl_matches:
        nm = m.group("nm")
        head = " ".join(f"{m.group('kw')} {nm} {m.group('sig')}".split())
        lean_decls.append({"name": nm, "name_norm": re.sub(r"[^a-z0-9]+", "_", nm.lower()).strip("_"), "head": head})

    if not lean_decls:
        raw_head = " ".join(lean_no_comments.split(":=", 1)[0].split())
        if not re.search(r"\b(?:theorem|lemma)\s+[A-Za-z0-9_'.]+", raw_head):
            issues.append(f"`{theorem_name}`: No `theorem` or `lemma` declaration found in Lean source.")
        else:
            lean_decls.append({"name": theorem_name, "name_norm": theorem_name.lower(), "head": raw_head})

    for d in lean_decls:
        if re.search(r":\s*(?:True|False|Prop)\s*$", d["head"]):
            issues.append(
                f"`{d['name']}`: Lean declaration `{d['head'][:56]}` concludes trivial/vacuous `: True`/`: False`/`: Prop` stub!"
            )

    tex_env_re = re.compile(
        r"\\begin\{(?P<env>theorem|proposition|lemma)\*?\}(?:\s*\[(?P<title>[^\]]*)\])?(?P<body>.*?)\\end\{(?P=env)\*?\}",
        flags=re.DOTALL | re.IGNORECASE,
    )
    tex_claims: list[dict[str, str]] = []
    for idx, tm in enumerate(tex_env_re.finditer(tex_clean), start=1):
        body = tm.group("body") or ""
        title = (tm.group("title") or "").strip()
        lbl_m = re.search(r"\\label\s*\{\s*([^{}\s]+)\s*\}", body)
        raw_lbl = lbl_m.group(1).strip() if lbl_m else ""
        expected_nm = re.sub(r"[^a-z0-9]+", "_", (raw_lbl or title or f"{tm.group('env')}_{idx}").lower()).strip("_")
        tex_claims.append(
            {
                "display": raw_lbl or title or f"{tm.group('env').title()}_{idx}",
                "has_explicit_label": "1" if raw_lbl else "",
                "expected_norm": expected_nm,
                "title_norm": re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_") if title else "",
                "full_tex": tm.group(0),
            }
        )
    if not tex_claims:
        tex_claims.append(
            {
                "display": theorem_name,
                "has_explicit_label": "",
                "expected_norm": re.sub(r"[^a-z0-9]+", "_", theorem_name.lower()).strip("_"),
                "title_norm": "",
                "full_tex": tex_clean,
            }
        )

    if len(tex_claims) > len(lean_decls):
        issues.append(
            f"`{theorem_name}`: Manuscript contains {len(tex_claims)} theorem/lemma environment(s), "
            f"but Lean source declares only {len(lean_decls)} formal theorem/lemma statement(s)."
        )

    used_lean_idxs: set[int] = set()
    multi_mode = len(tex_claims) >= 2
    for c_idx, tc in enumerate(tex_claims):
        matched_idx: int | None = None
        exp_n = tc["expected_norm"]
        tit_n = tc["title_norm"]
        for l_idx, ld in enumerate(lean_decls):
            if l_idx in used_lean_idxs:
                continue
            ln_n = ld["name_norm"]
            if (exp_n and (ln_n == exp_n or exp_n in ln_n or ln_n in exp_n)) or (
                tit_n and len(tit_n) >= 4 and (ln_n == tit_n or tit_n in ln_n)
            ):
                matched_idx = l_idx
                break

        name_matched = matched_idx is not None
        if matched_idx is None:
            for l_idx in range(len(lean_decls)):
                if l_idx not in used_lean_idxs:
                    matched_idx = l_idx
                    break

        if matched_idx is None:
            issues.append(f"`{tc['display']}`: Missing corresponding Lean 4 `theorem`/`lemma` declaration.")
            continue

        used_lean_idxs.add(matched_idx)
        ld = lean_decls[matched_idx]

        # Validate semantic mathematical correspondence strictly on the top-level conclusion (never trusting unused binder names)!
        tex_body_only = re.sub(r"\\label\s*\{[^{}]*\}", " ", tc["full_tex"])
        _binders_only, concl_only = _split_lean_binders_and_conclusion(ld["head"])
        tex_toks = _extract_claim_semantic_tokens(tex_body_only)
        concl_toks = _extract_claim_semantic_tokens(concl_only)
        if tex_toks and not (tex_toks & concl_toks):
            issues.append(
                f"`{tc['display']}`: Paired Lean declaration `{ld['name']}` conclusion `{concl_only[:56]}` shares zero mathematical identifiers or concepts with the LaTeX theorem statement!"
            )

        _check_single_claim_pair_alignment(f"{tc['display']} <-> {ld['name']}", tc["full_tex"], ld["head"], issues)

    # Deduplicate while preserving order
    dedup_issues = list(dict.fromkeys(issues))
    if dedup_issues:
        return GateResult(
            gate_name="latex_to_lean_alignment",
            status="FAIL",
            summary=f"LaTeX-to-Lean statement mismatch on `{theorem_name}` ({len(dedup_issues)} issue(s)).",
            evidence={"theorem": theorem_name, "issues": dedup_issues},
            remediation="Align every LaTeX theorem/lemma individually with its corresponding Lean declaration (name, quantifiers, bounds, and hypotheses).",
        )
    return GateResult(
        gate_name="latex_to_lean_alignment",
        status="PASS",
        summary=f"Verified {len(tex_claims)} LaTeX theorem(s) individually aligned with Lean 4 declarations.",
        evidence={
            "theorem": theorem_name,
            "matched_theorems": [d["name"] for d in lean_decls],
            "lean_hypotheses": re.findall(r"\(\s*(h[A-Za-z0-9_']*)\s*:", "\n".join(d["head"] for d in lean_decls)),
        },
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


def extract_lean_theorem_names(lean_source: str) -> list[str]:
    """Extract all non-comment `theorem` and `lemma` identifier names declared in `lean_source` (including `@[simp]` / attributed declarations)."""
    cleaned = _strip_lean_comments(lean_source)
    names: list[str] = []
    decl_re = re.compile(
        r"(?:^|\n)\s*(?:@\[[^\]]*\]\s*)*(?:(?:private|protected|noncomputable|unsafe|partial)\s+)*(?:theorem|lemma)\s+([A-Za-z0-9_'.]+)",
        flags=re.DOTALL,
    )
    for m in decl_re.finditer(cleaned):
        nm = m.group(1).strip()
        if nm and nm not in names:
            names.append(nm)
    return names


_CLASSICAL_TEXTBOOK_RE = re.compile(
    r"\b(?:hoeffding|bernstein|azuma|mcdiarmid|markov|chebyshev|jensen|cauchy[- ]schwarz|"
    r"slutsky|central\s+limit|pinsker|weyl|davis[- ]kahan|fano|le\s+cam|assouad|borel[- ]cantelli)\b",
    re.IGNORECASE,
)


def scaffold_lean4_blueprint_from_latex(
    tex_source: str,
    out_dir: Path,
    module_name: str = "PaperProofs",
) -> dict[str, Any]:
    r"""Extract LaTeX assumptions, lemmas, propositions, and theorems into a Lean 4 `leanblueprint` + `@[megatheorem]` project.

    Implements the DeepMind `formal-papers` + Patrick Massot `leanblueprint` workflow:
    - Classical textbook results referenced in statements/proofs become `@[megatheorem]` prerequisites (zero wasted effort re-proving 1960s textbook inequalities);
    - Each novel paper lemma/theorem gets a deterministic Lean 4 identifier, `\uses{...}` dependency list, LaTeX source comment block for quantifier-alignment auditing, and `#print axioms` verification probe.
    """
    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_mod = re.sub(r"[^A-Za-z0-9_]", "", module_name) or "PaperProofs"

    clean_tex = re.sub(r"(?<!\\)%.*", "", tex_source)
    env_re = re.compile(
        r"\\begin\{(?P<env>assumption|condition|definition|lemma|proposition|theorem|corollary)\*?\}"
        r"(?:\s*\[(?P<title>[^\]]*)\])?(?P<body>.*?)\\end\{(?P=env)\*?\}",
        flags=re.IGNORECASE | re.DOTALL,
    )

    nodes: list[dict[str, Any]] = []
    assumptions: list[dict[str, str]] = []
    classical_megatheorems: list[str] = []
    novel_claims: list[dict[str, Any]] = []

    counters: dict[str, int] = {}
    label_to_lean: dict[str, str] = {}

    for m in env_re.finditer(clean_tex):
        env = m.group("env").lower()
        title = " ".join((m.group("title") or "").split())
        body = m.group("body").strip()
        counters[env] = counters.get(env, 0) + 1
        idx = counters[env]

        lbl_m = re.search(r"\\label\s*\{\s*([^{}\s]+)\s*\}", body)
        latex_label = lbl_m.group(1) if lbl_m else f"{env}:{idx}"
        body_no_lbl = re.sub(r"\\label\s*\{[^{}]*\}", "", body).strip()
        body_compact = " ".join(body_no_lbl.split())

        raw_slug = re.sub(r"[^A-Za-z0-9_]+", "_", latex_label.replace(":", "_").replace("-", "_")).strip("_")
        lean_ident = raw_slug if raw_slug and raw_slug[0].isalpha() else f"{env}_{idx}"
        label_to_lean[latex_label] = lean_ident

        uses_labels = sorted(
            {
                ref_k.strip()
                for ref_m in re.finditer(r"\\(?:Cref|cref|ref|eqref)\s*\{([^{}]+)\}", body)
                for ref_k in ref_m.group(1).split(",")
                if ref_k.strip() and ref_k.strip() != latex_label
            }
        )

        is_classical = env in {"lemma", "proposition", "theorem"} and bool(
            _CLASSICAL_TEXTBOOK_RE.search(title + " " + body_compact[:180])
            and not re.search(r"\b(?:our|proposed)\b", title + " " + body_compact[:120], re.I)
        )

        if env in {"assumption", "condition", "definition"}:
            assumptions.append(
                {
                    "env": env,
                    "index": str(idx),
                    "latex_label": latex_label,
                    "lean_name": lean_ident,
                    "title": title,
                    "statement": body_compact[:420],
                }
            )
            role = "assumption_or_def"
        elif is_classical:
            classical_megatheorems.append(lean_ident)
            role = "megatheorem_prerequisite"
        else:
            novel_claims.append(
                {
                    "env": env,
                    "index": idx,
                    "latex_label": latex_label,
                    "lean_name": lean_ident,
                    "title": title,
                    "statement": body_compact[:520],
                    "uses_labels": uses_labels,
                }
            )
            role = "novel_claim"

        nodes.append(
            {
                "latex_env": env,
                "latex_label": latex_label,
                "lean_declaration": lean_ident,
                "role": role,
                "title": title,
                "uses_latex_labels": uses_labels,
                "status": "AXIOM_PREREQUISITE" if is_classical else ("DEFINITION" if role == "assumption_or_def" else "TODO_PROVE"),
            }
        )

    #Also scan `\begin{proof}` blocks for classical textbook inequalities invoked so they are pre-registered as `@[megatheorem]`
    for pm in re.finditer(r"\\begin\{proof\}(.*?)\\end\{proof\}", clean_tex, flags=re.I | re.S):
        for cm in _CLASSICAL_TEXTBOOK_RE.finditer(pm.group(1)):
            cname = "classical_" + re.sub(r"[^a-z0-9]+", "_", cm.group(0).lower()).strip("_")
            if cname not in classical_megatheorems:
                classical_megatheorems.append(cname)

    lean_lines: list[str] = [
        f"/-!",
        f"# {safe_mod}: Lean 4 Paper Verification Blueprint (Generated by PaperArsenal)",
        f"",
        f"Workflow modeled on Patrick Massot's `leanblueprint` and Google DeepMind's `formal-papers`:",
        f"1. Classical textbook prerequisites are isolated as `@[megatheorem]` axioms.",
        f"2. Every novel lemma/theorem of the manuscript must compile with ZERO `sorryAx` under `#print axioms`.",
        f"3. Run `arsenal formal check-lean {safe_mod}.lean --theorems ...` and `arsenal formal check-alignment <paper.tex> {safe_mod}.lean`.",
        f"-/",
        "",
        "register_simp_attr megatheorem",
        "",
    ]

    if assumptions:
        lean_lines.append("-- Section 1: Manuscript Assumptions & Definitions")
        for a in assumptions:
            hdr = f" ({a['title']})" if a["title"] else ""
            lean_lines.append(f"/-- LaTeX `{a['latex_label']}`{hdr}: {a['statement']} -/")
            lean_lines.append(f"opaque {a['lean_name']} : Prop")
            lean_lines.append("")

    if classical_megatheorems:
        lean_lines.append("-- Section 2: Classical Textbook Prerequisites (`@[megatheorem]` per DeepMind `formal-papers`)")
        lean_lines.append("-- NOTE: Approve audited textbook axioms strictly in `<project_root>/.arsenal/approved_megatheorems.json`.")
        for c_ident in classical_megatheorems:
            lean_lines.append(f"opaque {c_ident}_stmt : Prop")
            lean_lines.append("@[megatheorem]")
            lean_lines.append(f"axiom {c_ident} : {c_ident}_stmt = True")
            lean_lines.append("")

    lean_lines.append("-- Section 3: Novel Manuscript Lemmas, Propositions & Theorems")
    novel_names: list[str] = []
    if not novel_claims:
        lean_lines.append("/-- Placeholder when no `\\begin{theorem}` block was found in LaTeX input. -/")
        lean_lines.append("theorem manuscript_placeholder (n : Nat) : n = n := rfl")
        novel_names.append("manuscript_placeholder")
    else:
        assump_binders = " ".join(f"(h_{a['lean_name']} : {a['lean_name']})" for a in assumptions[:4])
        binder_str = f" {assump_binders}" if assump_binders else ""
        for cl in novel_claims:
            novel_names.append(cl["lean_name"])
            hdr = f" [{cl['title']}]" if cl["title"] else ""
            uses_str = ", ".join(label_to_lean.get(u, u) for u in cl["uses_labels"]) or "none"
            lean_lines.extend(
                [
                    f"/-- LaTeX `{cl['latex_label']}` ({cl['env'].title()} {cl['index']}{hdr})",
                    f"    Uses: {uses_str}",
                    f"    Statement: {cl['statement']}",
                    f"    TODO: Replace conclusion `0 <= n` with the exact formal Lean 4 statement and discharge `sorry`.",
                    f"-/",
                    f"theorem {cl['lean_name']} (n : Nat){binder_str} : 0 <= n := by",
                    f"  sorry",
                    "",
                ]
            )

    lean_lines.append("-- Section 4: Mechanical Axiom Verification Probes (`#print axioms`)")
    for nm in novel_names:
        lean_lines.append(f"#print axioms {nm}")

    lean_fp = out_dir / f"{safe_mod}.lean"
    lean_fp.write_text("\n".join(lean_lines) + "\n", encoding="utf-8")

    lakefile_fp = out_dir / "lakefile.toml"
    if not lakefile_fp.is_file():
        lakefile_fp.write_text(
            "\n".join(
                [
                    f'name = "{safe_mod.lower()}"',
                    'version = "0.1.0"',
                    f'defaultTargets = ["{safe_mod}"]',
                    "",
                    "[[lean_lib]]",
                    f'name = "{safe_mod}"',
                    "",
                ]
            ),
            encoding="utf-8",
        )

    bp_fp = out_dir / "leanblueprint.json"
    export_leanblueprint_manifest(nodes, bp_fp)
    arsenal_cfg_dir = out_dir.parent / ".arsenal"
    arsenal_cfg_dir.mkdir(parents=True, exist_ok=True)
    mega_reg_fp = arsenal_cfg_dir / "approved_megatheorems.json"
    if not mega_reg_fp.is_file():
        mega_reg_fp.write_text(
            json.dumps(
                {
                    "approved_megatheorems": [],
                    "pending_pi_review": classical_megatheorems,
                    "note": "PI-only registry (outside candidate worktrees): move verified classical textbook prerequisites from pending_pi_review to approved_megatheorems.",
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    return {
        "lean_file": str(lean_fp),
        "lakefile": str(lakefile_fp),
        "blueprint_json": str(bp_fp),
        "assumptions_count": len(assumptions),
        "classical_megatheorems": classical_megatheorems,
        "novel_theorems": novel_names,
        "nodes_count": len(nodes),
    }


def extract_novel_latex_claim_identifiers(tex_source: str) -> list[dict[str, str]]:
    """Return deterministic Lean identifiers and statements for all non-classical theorems/lemmas/propositions/corollaries."""
    clean_tex = re.sub(r"(?<!\\)%.*", "", tex_source)
    env_re = re.compile(
        r"\\begin\{(?P<env>lemma|proposition|theorem|corollary)\*?\}"
        r"(?:\s*\[(?P<title>[^\]]*)\])?(?P<body>.*?)\\end\{(?P=env)\*?\}",
        flags=re.IGNORECASE | re.DOTALL,
    )
    counters: dict[str, int] = {}
    claims: list[dict[str, str]] = []
    for m in env_re.finditer(clean_tex):
        env = m.group("env").lower()
        title = " ".join((m.group("title") or "").split())
        body = m.group("body").strip()
        counters[env] = counters.get(env, 0) + 1
        idx = counters[env]
        lbl_m = re.search(r"\\label\s*\{\s*([^{}\s]+)\s*\}", body)
        latex_label = lbl_m.group(1) if lbl_m else f"{env}:{idx}"
        body_compact = " ".join(re.sub(r"\\label\s*\{[^{}]*\}", "", body).split())
        is_classical = bool(
            _CLASSICAL_TEXTBOOK_RE.search(title + " " + body_compact[:180])
            and not re.search(r"\b(?:our|proposed)\b", title + " " + body_compact[:120], re.I)
        )
        if is_classical:
            continue
        raw_slug = re.sub(r"[^A-Za-z0-9_]+", "_", latex_label.replace(":", "_").replace("-", "_")).strip("_")
        lean_ident = raw_slug if raw_slug and raw_slug[0].isalpha() else f"{env}_{idx}"
        claims.append({"env": env, "latex_label": latex_label, "lean_name": lean_ident, "statement": body_compact[:520]})
    return claims


def sync_lean4_project_for_manuscript(
    worktree_dir: Path,
    tex_source: str,
    *,
    out_subdir: str = "formal",
    module_name: str = "PaperProofs",
) -> dict[str, Any]:
    """Ensure every novel LaTeX theorem/lemma in `tex_source` is tracked inside `<worktree_dir>/formal/*.lean`."""
    claims = extract_novel_latex_claim_identifiers(tex_source)
    if not claims:
        return {"has_formal_claims": False, "scaffolded": False, "added_stubs": [], "lean_files": []}

    wt = worktree_dir.resolve()
    existing_lean = sorted(
        lf for lf in wt.rglob("*.lean") if not any(p in {".git", ".lake", ".foundry", ".arsenal"} for p in lf.relative_to(wt).parts)
    )
    if not existing_lean:
        sc = scaffold_lean4_blueprint_from_latex(tex_source, wt / out_subdir, module_name=module_name)
        return {
            "has_formal_claims": True,
            "scaffolded": True,
            "added_stubs": list(sc["novel_theorems"]),
            "lean_files": [sc["lean_file"]],
        }

    declared: set[str] = set()
    for lf in existing_lean:
        declared.update(extract_lean_theorem_names(lf.read_text(encoding="utf-8", errors="ignore")))

    missing = [c for c in claims if c["lean_name"] not in declared]
    added_names: list[str] = []
    if missing:
        primary_lf = existing_lean[0]
        cur_txt = primary_lf.read_text(encoding="utf-8", errors="ignore").rstrip() + "\n\n"
        stub_lines: list[str] = ["-- Auto-appended by PaperArsenal for newly introduced manuscript claims:"]
        for cl in missing:
            added_names.append(cl["lean_name"])
            stub_lines.extend(
                [
                    f"/-- LaTeX `{cl['latex_label']}` ({cl['env'].title()}): {cl['statement']} -/",
                    f"theorem {cl['lean_name']} (n : Nat) : 0 <= n := by",
                    "  sorry",
                    f"#print axioms {cl['lean_name']}",
                    "",
                ]
            )
        primary_lf.write_text(cur_txt + "\n".join(stub_lines), encoding="utf-8")

    return {
        "has_formal_claims": True,
        "scaffolded": False,
        "added_stubs": added_names,
        "lean_files": [str(lf) for lf in existing_lean],
    }
