"""Backward-compatibility import alias mapping `foundry.*` to `paper_arsenal.*` singletons."""

from __future__ import annotations

import importlib
import importlib.abc
import importlib.machinery
import importlib.util
import sys

import paper_arsenal as _pa


class _FoundryAliasLoader(importlib.abc.Loader):
    def create_module(self, spec: importlib.machinery.ModuleSpec):
        target = "paper_arsenal" + spec.name[len("foundry") :]
        mod = importlib.import_module(target)
        sys.modules[spec.name] = mod
        return mod

    def exec_module(self, module) -> None:
        return None


class _FoundryAliasFinder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname: str, path=None, target=None):
        if fullname == "foundry" or fullname.startswith("foundry."):
            pa_name = "paper_arsenal" + fullname[len("foundry") :]
            pa_spec = importlib.util.find_spec(pa_name)
            if pa_spec is not None:
                return importlib.machinery.ModuleSpec(
                    fullname,
                    _FoundryAliasLoader(),
                    is_package=pa_spec.submodule_search_locations is not None,
                )
        return None


if not any(type(f).__name__ == "_FoundryAliasFinder" for f in sys.meta_path):
    sys.meta_path.insert(0, _FoundryAliasFinder())

globals().update({k: v for k, v in _pa.__dict__.items() if not k.startswith("__") or k in {"__version__", "__all__"}})
__path__ = list(_pa.__path__)
