"""Adapt native verifier inputs and outcomes without changing their policies."""

from dataclasses import asdict
from pathlib import Path

from paper_arsenal.gates import GateResult
from .artifacts import artifact, digest, matches


def _discover_matching(root: Path, patterns: tuple[str, ...]) -> list[str]:
    base = root.resolve()
    found = []
    for p in sorted(base.rglob("*")):
        if p.is_symlink() or not p.is_file():
            continue
        rel = p.relative_to(base).as_posix()
        if rel.startswith(".git/"):
            continue
        try:
            artifact(base, rel)
        except ValueError:
            continue
        if matches(rel, patterns):
            found.append(rel)
    return found


def check_inputs(card, root: Path, files, candidate):
    name = card.verifier_ref.partition(":")[2]
    selected = (
        [p for p in files if matches(p, card.file_globs)]
        if files is not None
        else _discover_matching(root, card.file_globs)
    )

    def sources(extension, folder="paper"):
        paths = [p for p in selected if p.lower().endswith(extension)]
        if not paths:
            base = artifact(root, folder)
            paths = sorted(
                p.relative_to(root.resolve()).as_posix() for p in base.rglob("*" + extension) if p.is_file()
            )
            if extension == ".tex" and "paper/main.tex" in paths:
                paths.remove("paper/main.tex")
                paths.insert(0, "paper/main.tex")
        return {p: artifact(root, p).read_text(encoding="utf-8") for p in paths}

    if name == "scan_bundle_for_anonymity_and_secret_leaks":
        bundles = {}
        for folder in ("bundle", ".foundry/release", "release"):
            if selected and not any(p.casefold().startswith(folder + "/") for p in selected):
                continue
            base = artifact(root, folder)
            if base.is_dir():
                entries = {}
                for p in sorted(base.rglob("*")):
                    rel = p.relative_to(root.resolve()).as_posix()
                    if p.is_symlink():
                        entries[rel] = "symlink"
                    elif artifact(root, rel).is_file():
                        entries[rel] = digest(p.read_bytes())
                if entries:
                    bundles[folder] = entries
        if not bundles or any(not any(p in entries for entries in bundles.values()) for p in selected):
            raise ValueError("Missing exported bundle or selected release file")
        return {"bundles": bundles}
    if name == "verify_script_ast_sandbox":
        return {"scripts": sources(".py", "experiments")}
    result = {}
    if not candidate:
        tex_map = sources(".tex")
        base_tex = [v for k, v in tex_map.items() if not k.startswith(".foundry/")]
        cand_tex = [v for k, v in tex_map.items() if k.startswith(".foundry/")]
        if base_tex and cand_tex:
            result["discovered_baseline_tex"] = "\n".join(base_tex)
            result["candidate_tex"] = "\n".join(cand_tex)
        else:
            result["candidate_tex"] = "\n".join(tex_map.values())
    if name == "verify_latex_to_lean_statement_alignment":
        result["lean"] = "\n".join(sources(".lean", "formal").values())
    if name == "audit_bibliography_hygiene":
        result["bib"] = "\n".join(sources(".bib").values())
    if card.verifier_kind == "judgment_audit":
        result["artifacts"] = {
            p: digest(artifact(root, p).read_bytes())
            for p in selected
            if artifact(root, p).is_file()
        }
    return result


def execute_check(fn, inputs, root):
    name = fn.__name__
    before, tex, venue = inputs["baseline_tex"], inputs["candidate_tex"], inputs["venue"]
    if name == "scan_bundle_for_anonymity_and_secret_leaks":
        reports = {folder: asdict(fn(artifact(root, folder))) for folder in inputs["bundles"]}
        result = {"passed": all(r["status"] == "PASS" for r in reports.values()), "reports": reports}
    elif name == "verify_script_ast_sandbox":
        if not inputs["scripts"]:
            raise ValueError("Missing experiment script")
        reports = {p: fn(src, [root]) for p, src in inputs["scripts"].items()}
        result = {"passed": all(r["safe"] for r in reports.values()), "reports": reports}
    elif name == "audit_bibliography_hygiene":
        if not inputs["bib"].strip():
            raise ValueError("Missing bibliography")
        result = fn(tex, inputs["bib"], venue)
        result["passed"] = not any(
            result[k] for k in ("duplicate_dois", "truncated_authors", "citation_grammar_errors")
        )
    elif not tex.strip():
        raise ValueError("Missing candidate manuscript")
    elif name == "verify_theorem_math_preservation":
        eff_before = before or inputs.get("discovered_baseline_tex", "")
        stg = str(inputs.get("stage") or "").casefold()
        if not eff_before.strip():
            if stg in {"greenfield", "new", "audit"}:
                eff_before = tex
            else:
                raise ValueError("Missing baseline manuscript for theorem preservation")
        result = fn(eff_before, tex)
    elif name == "verify_monotonic_style_and_taste_ratchet":
        result = fn(before, tex, venue=venue)
    elif name == "verify_latex_to_lean_statement_alignment":
        if not inputs["lean"].strip():
            raise ValueError("Missing Lean declaration")
        result = fn(tex, inputs["lean"])
    elif name == "audit_related_work_laundry_list":
        result = fn(tex)
        result["passed"] = not result["laundry_list_detected"]
    else:
        result = fn(tex, venue=venue)
    if isinstance(result, GateResult):
        return result.status, asdict(result)
    return ("PASS" if result["passed"] else "FAIL"), result
