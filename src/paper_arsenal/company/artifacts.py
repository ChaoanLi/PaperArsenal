"""Shared project-relative paths and content fingerprints."""

import hashlib
import json
from fnmatch import fnmatchcase
from pathlib import Path
import re

_WIN_RESERVED_RE = re.compile(r"(?i)^(?:CON|PRN|AUX|NUL|COM[1-9\xb9\xb2\xb3]|LPT[1-9\xb9\xb2\xb3])(?:\..*)?$")


def digest(value) -> str:
    raw = value if isinstance(value, bytes) else json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def relative(name: str) -> str:
    parts = name.replace("\\", "/").split("/")
    if any(
        p in ("", ".", "..") or p.endswith((" ", ".")) or ":" in p or bool(_WIN_RESERVED_RE.match(p))
        for p in parts
    ):
        raise ValueError("Expected a project-relative artifact path")
    return "/".join(parts)


def artifact(root: Path, name: str) -> Path:
    path = root.resolve()
    for part in relative(name).split("/"):
        path /= part
        if path.is_symlink() or path.resolve() != path:
            raise ValueError(f"Linked artifact forbidden: {name}")
    if path.is_file() and path.stat().st_nlink > 1:
        raise ValueError(f"Hard-linked artifact forbidden: {name}")
    return path


def matches(name: str, patterns: tuple[str, ...]) -> bool:
    """Match path segments, including zero directories for **/."""

    def match(parts, glob):
        if not glob:
            return not parts
        if glob[0] == "**":
            return any(match(parts[i:], glob[1:]) for i in range(len(parts) + 1))
        return bool(parts) and fnmatchcase(parts[0], glob[0]) and match(parts[1:], glob[1:])

    parts = relative(name).casefold().split("/")
    return any(g == "*" or match(parts, g.casefold().split("/")) for g in patterns)
