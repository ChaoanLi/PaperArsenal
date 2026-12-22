from __future__ import annotations

import json
from pathlib import Path
import re

from paper_arsenal import __version__
from paper_arsenal.config import parse_toml_text


REPO_ROOT = Path(__file__).resolve().parents[1]


def test_manifest_versions_are_synchronized() -> None:
    toml_raw = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    pyproject = parse_toml_text(toml_raw)
    pyproject_py310 = parse_toml_text(toml_raw, force_fallback=True)
    assert pyproject["project"]["version"] == __version__
    assert pyproject_py310["project"]["version"] == __version__

    for rel in ("plugin.json", ".claude-plugin/plugin.json", ".codex-plugin/plugin.json"):
        manifest = json.loads((REPO_ROOT / rel).read_text(encoding="utf-8"))
        assert manifest["version"] == __version__, f"Version drift in {rel}"

    cff = (REPO_ROOT / "CITATION.cff").read_text(encoding="utf-8")
    assert f"version: {__version__}" in cff


def test_zero_personal_or_institutional_identifiers_in_repo() -> None:
    # Construct forbidden tokens dynamically so this test file itself stays 100% clean!
    forbidden_patterns = [
        re.compile("dong" + "b", re.IGNORECASE),
        re.compile("ta" + "mus", re.IGNORECASE),
        re.compile(r"\b" + "ta" + "mu" + r"\b", re.IGNORECASE),
        re.compile("ru" + "i" + r"\s+" + "tu" + "o", re.IGNORECASE),
        re.compile("xian" + "yang" + r"\s+" + "zha" + "ng", re.IGNORECASE),
    ]
    checked_files = 0
    for path in REPO_ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in {".git", ".pytest_cache", "__pycache__", "research_foundry.egg-info"} for part in path.parts):
            continue
        txt = path.read_text(encoding="utf-8", errors="ignore")
        checked_files += 1
        for pat in forbidden_patterns:
            assert not pat.search(txt), f"Privacy violation ({pat.pattern}) found in {path.relative_to(REPO_ROOT)}"
        q_run = "?" * 4
        assert q_run not in txt and "\ufffd" not in txt, f"Encoding corruption in {path.relative_to(REPO_ROOT)}"
    assert checked_files >= 20


def test_capabilities_registry_matches_live_code_and_tests() -> None:
    import importlib
    import importlib.util

    cap_path = REPO_ROOT / "CAPABILITIES.md"
    assert cap_path.is_file()
    rows = [
        line
        for line in cap_path.read_text(encoding="utf-8").splitlines()
        if line.strip().startswith("| P-")
    ]
    assert len(rows) >= 25
    for row in rows:
        cols = [c.strip().strip("`") for c in row.strip().strip("|").split("|")]
        assert len(cols) == 5, f"Malformed row: {row}"
        _pid, _desc, mod_name, sym_name, test_ref = cols
        mod = importlib.import_module(mod_name)
        assert hasattr(mod, sym_name), f"Missing symbol {mod_name}.{sym_name} declared in CAPABILITIES.md"
        t_mod_name, t_fn_name = test_ref.split("::")
        test_file = REPO_ROOT.joinpath(*t_mod_name.split(".")).with_suffix(".py")
        assert test_file.is_file(), f"Missing test file {test_file} declared in CAPABILITIES.md"
        spec = importlib.util.spec_from_file_location(t_mod_name, str(test_file))
        assert spec is not None and spec.loader is not None
        t_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(t_mod)
        assert hasattr(t_mod, t_fn_name), f"Missing test {test_ref} declared in CAPABILITIES.md"


def test_python_310_fstring_and_ast_compatibility() -> None:
    import ast
    import io
    import tokenize

    fstring_start = getattr(tokenize, "FSTRING_START", None)
    fstring_end = getattr(tokenize, "FSTRING_END", None)

    for py_fp in sorted(REPO_ROOT.rglob("*.py")):
        if any(p in {".git", "__pycache__", ".pytest_cache"} for p in py_fp.parts):
            continue
        src = py_fp.read_text(encoding="utf-8")
        ast.parse(src, filename=str(py_fp), feature_version=(3, 10))
        if fstring_start is not None and fstring_end is not None:
            quote_stack: list[str] = []
            for tok in tokenize.generate_tokens(io.StringIO(src).readline):
                if tok.type == fstring_start:
                    q = tok.string.lstrip("fFrRbBuU")
                    assert not (quote_stack and q == quote_stack[-1]), (
                        f"Python 3.10 incompatible nested same-quote f-string in {py_fp}:{tok.start[0]}"
                    )
                    quote_stack.append(q)
                elif tok.type == fstring_end and quote_stack:
                    quote_stack.pop()
                elif tok.type == tokenize.STRING and quote_stack:
                    inner_q = tok.string.lstrip("rRbBuU")[:3]
                    outer_q = quote_stack[-1]
                    if len(outer_q) == 1 and inner_q.startswith(outer_q):
                        raise AssertionError(
                            f"Python 3.10 incompatible inner quote `{tok.string}` inside `{outer_q}` f-string at {py_fp}:{tok.start[0]}"
                        )


def test_host_marketplaces_resolve_the_bundled_skills() -> None:
    def load(rel):
        return json.loads((REPO_ROOT / rel).read_text(encoding="utf-8"))

    portable = load("plugin.json")
    assert portable["$schema"] == "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
    claude = load(".claude-plugin/marketplace.json")
    codex = load(".agents/plugins/marketplace.json")
    assert claude["owner"]["name"] == portable["author"]["name"]
    assert claude["plugins"][0]["version"] == __version__
    for host, market in (("claude", claude), ("codex", codex)):
        manifest = load(f".{host}-plugin/plugin.json")
        entry, = market["plugins"]
        assert manifest["name"] == entry["name"] == market["name"] == portable["name"] == "paper-arsenal"
        assert entry["source"] == ("./" if host == "claude" else {"source": "local", "path": "./"})
    assert load(".codex-plugin/plugin.json")["skills"] == "./skills/"
    skills = {path.parent.name for path in REPO_ROOT.glob("skills/*/SKILL.md")}
    assert skills == set(load("skills/bundle_manifest.json")["skills"])
    for skill in skills:
        header = (REPO_ROOT / "skills" / skill / "SKILL.md").read_text(encoding="utf-8").split("---")[1]
        assert f"name: {skill}" in header and "description:" in header
