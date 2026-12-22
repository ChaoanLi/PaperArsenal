"""Wheel-bundled miniature Monte Carlo manuscript fixture for `arsenal check --demo`."""

from __future__ import annotations

from pathlib import Path
import shutil
import tempfile


DEMO_SOURCE_DIR = Path(__file__).resolve().parent / "simulation_demo"


def materialize_simulation_demo(parent_dir: Path, *, fixed: bool = False) -> Path:
    """Materialize the bundled simulation project into a fresh disposable directory (never runs rmtree on existing user paths)."""
    parent = parent_dir.expanduser().resolve()
    parent.mkdir(parents=True, exist_ok=True)
    prefix = "arsenal_demo_fixed_" if fixed else "arsenal_demo_"
    fresh_root = Path(tempfile.mkdtemp(prefix=prefix, dir=str(parent)))
    target = fresh_root / "project"
    shutil.copytree(
        DEMO_SOURCE_DIR,
        target,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
    )
    fixed_tex = target / "paper" / "main_fixed.tex"
    if fixed and fixed_tex.is_file():
        shutil.copyfile(fixed_tex, target / "paper" / "main.tex")
    if fixed_tex.exists():
        fixed_tex.unlink()
    return target
