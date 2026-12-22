"""Wheel packaging hook bundling `skills/*` into `paper_arsenal/_bundled_skills/` at build time without duplicating files in Git."""

from __future__ import annotations

from pathlib import Path
import shutil
from setuptools import setup
from setuptools.command.build_py import build_py

ALL_SIX_SKILLS = (
    "paper-arsenal",
    "academic-writing",
    "paper-workbench",
    "paper-rigor",
    "code-release",
    "peer-anchor",
)
IGNORE_NAMES = {"__pycache__", ".DS_Store", ".pytest_cache"}


class BundledSkillsBuildPy(build_py):
    """Copy single-source `skills/` into wheel `paper_arsenal/_bundled_skills/` during non-editable builds."""

    def run(self) -> None:
        super().run()
        repo_root = Path(__file__).resolve().parent
        src_skills = repo_root / "skills"
        dst_bundled = Path(self.build_lib) / "paper_arsenal" / "_bundled_skills"
        if dst_bundled.exists():
            shutil.rmtree(dst_bundled)
        dst_bundled.mkdir(parents=True, exist_ok=True)
        (dst_bundled / "__init__.py").write_text(
            '"""Self-contained 6-skill bundle packaged into `paper-arsenal` wheels at build time."""\n',
            encoding="utf-8",
            newline="\n",
        )
        manifest = src_skills / "bundle_manifest.json"
        if not manifest.is_file():
            raise FileNotFoundError(f"Missing required skill bundle manifest: {manifest}")
        shutil.copy2(manifest, dst_bundled / "bundle_manifest.json")
        for skill_name in ALL_SIX_SKILLS:
            s_dir = src_skills / skill_name
            if not s_dir.is_dir():
                raise FileNotFoundError(f"Missing required bundled skill directory: {s_dir}")
            for fp in sorted(s_dir.rglob("*")):
                if not fp.is_file():
                    continue
                rel = fp.relative_to(s_dir)
                if any(part in IGNORE_NAMES or part.endswith(".pyc") for part in rel.parts):
                    continue
                target = dst_bundled / skill_name / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(fp, target)


setup(cmdclass={"build_py": BundledSkillsBuildPy})
