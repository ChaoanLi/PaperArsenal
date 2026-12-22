"""Zero-dependency TOML loader and cluster profile configuration."""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 fallback
    tomllib = None  # type: ignore[assignment]


def _parse_toml_value(val_str: str) -> Any:
    s = val_str.strip()
    if s in ("true", "false"):
        return s == "true"
    if s.startswith("{") and s.endswith("}"):
        inner = s[1:-1].strip()
        if not inner:
            return {}
        out: dict[str, Any] = {}
        for part in _split_top_level(inner, ","):
            if "=" in part:
                k, v = part.split("=", 1)
                out[k.strip().strip('"').strip("'")] = _parse_toml_value(v)
        return out
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip()
        if not inner:
            return []
        return [_parse_toml_value(p) for p in _split_top_level(inner, ",") if p.strip()]
    if s.startswith('"') or s.startswith("'"):
        return ast.literal_eval(s)
    try:
        return int(s)
    except ValueError:
        try:
            return float(s)
        except ValueError:
            return s


def _split_top_level(text: str, sep: str) -> list[str]:
    parts: list[str] = []
    cur: list[str] = []
    depth = 0
    in_quote: str | None = None
    escape = False
    for ch in text:
        if escape:
            cur.append(ch)
            escape = False
            continue
        if ch == "\\" and in_quote == '"':
            cur.append(ch)
            escape = True
            continue
        if ch in ('"', "'"):
            if in_quote is None:
                in_quote = ch
            elif in_quote == ch:
                in_quote = None
            cur.append(ch)
            continue
        if in_quote is None:
            if ch in ("[", "{"):
                depth += 1
            elif ch in ("]", "}"):
                depth -= 1
            elif ch == sep and depth == 0:
                parts.append("".join(cur))
                cur = []
                continue
        cur.append(ch)
    if cur:
        parts.append("".join(cur))
    return parts


def parse_toml_text(text: str, force_fallback: bool = False) -> dict[str, Any]:
    """Parse standard flat/sectioned/inline-table TOML using stdlib tomllib or a clean 3.10 fallback."""
    if tomllib is not None and not force_fallback:
        return tomllib.loads(text)

    root: dict[str, Any] = {}
    current = root
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        in_str = False
        cleaned_chars: list[str] = []
        for ch in line:
            if ch == '"':
                in_str = not in_str
            if ch == "#" and not in_str:
                break
            cleaned_chars.append(ch)
        line = "".join(cleaned_chars).strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            sec_path = line[1:-1].strip().split(".")
            current = root
            for part in sec_path:
                current = current.setdefault(part.strip(), {})
            continue
        if "=" in line:
            key, val_raw = line.split("=", 1)
            current[key.strip()] = _parse_toml_value(val_raw)
    return root


def dump_toml_simple(data: dict[str, Any]) -> str:
    """Serialize a two-level configuration dictionary into clean TOML."""
    lines: list[str] = []
    scalars = {k: v for k, v in data.items() if not isinstance(v, dict)}
    sections = {k: v for k, v in data.items() if isinstance(v, dict)}

    def _fmt(v: Any) -> str:
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, (int, float)):
            return repr(v)
        if isinstance(v, str):
            escaped = v.replace("\\", "\\\\").replace('"', '\\"')
            return f'"{escaped}"'
        if isinstance(v, list):
            return "[" + ", ".join(_fmt(x) for x in v) + "]"
        return f'"{v}"'

    for k, v in scalars.items():
        lines.append(f"{k} = {_fmt(v)}")
    for sec, mapping in sections.items():
        if lines:
            lines.append("")
        lines.append(f"[{sec}]")
        for k, v in mapping.items():
            lines.append(f"{k} = {_fmt(v)}")
    lines.append("")
    return "\n".join(lines)


@dataclass
class StoragePolicy:
    home_env: str = "HOME"
    scratch_env: str = "SCRATCH"
    project_scratch_root: str = "/scratch/project"
    tmpdir_env: str = "TMPDIR"
    home_quota_gb: float = 10.0
    home_inode_limit: int = 10000
    home_budget_gb: float = 1.5
    home_budget_inodes: int = 2500
    scratch_quota_gb: float = 1024.0
    scratch_inode_limit: int = 5000000
    scratch_backed_up: bool = False
    quota_warn_pct: float = 70.0
    quota_soft_stop_pct: float = 85.0
    quota_hard_stop_pct: float = 90.0
    quarantine_days: int = 14
    quota_cmd: str = "showquota"
    lustre_find_cmd: str = "lfs"


@dataclass
class ContainerPolicy:
    runtime: str = "enroot-pyxis"
    cache_relpath: str = "enroot/cache"
    data_relpath: str = "enroot/data"
    images_relpath: str = "containers"
    use_node_tmpdir_runtime: bool = True


@dataclass
class SlurmPolicy:
    login_host_regex: str = "^(login|head|gateway|front|vis-login)"
    helper_qos: str = "low"
    exploratory_qos: str = "low"
    standard_qos: str = "standard"
    deadline_qos: str = "high"
    startup_qos: str = "startup"
    max_walltime_hours: float = 48.0
    default_job_hours: float = 47.5
    pre_timeout_signal_seconds: int = 600
    max_submit_jobs_default: int = 200
    submit_headroom_pct: float = 20.0
    startup_max_gpus: int = 40
    startup_gpu_hour_cap: float = 970.0
    tier2_max_gpus_per_job: int = 240
    tier3_max_gpus_per_job: int = 720


@dataclass
class ClusterProfile:
    profile_name: str = "hpc-lustre-enroot"
    description: str = ""
    storage: StoragePolicy = field(default_factory=StoragePolicy)
    containers: ContainerPolicy = field(default_factory=ContainerPolicy)
    slurm: SlurmPolicy = field(default_factory=SlurmPolicy)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ClusterProfile":
        st = raw.get("storage", {})
        ct = raw.get("containers", {})
        sl = raw.get("slurm", {})
        return cls(
            profile_name=str(raw.get("profile_name", "hpc-lustre-enroot")),
            description=str(raw.get("description", "")),
            storage=StoragePolicy(**{k: v for k, v in st.items() if k in StoragePolicy.__dataclass_fields__}),
            containers=ContainerPolicy(**{k: v for k, v in ct.items() if k in ContainerPolicy.__dataclass_fields__}),
            slurm=SlurmPolicy(**{k: v for k, v in sl.items() if k in SlurmPolicy.__dataclass_fields__}),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "profile_name": self.profile_name,
            "description": self.description,
            "storage": dict(self.storage.__dict__),
            "containers": dict(self.containers.__dict__),
            "slurm": dict(self.slurm.__dict__),
        }


def builtin_profiles_dir() -> Path:
    return Path(__file__).resolve().parent / "profiles"


def load_cluster_profile(name_or_path: str = "hpc-lustre-enroot") -> ClusterProfile:
    candidate = Path(name_or_path)
    if candidate.is_file():
        return ClusterProfile.from_dict(parse_toml_text(candidate.read_text(encoding="utf-8")))
    builtin = builtin_profiles_dir() / f"{name_or_path}.toml"
    if builtin.is_file():
        return ClusterProfile.from_dict(parse_toml_text(builtin.read_text(encoding="utf-8")))
    raise FileNotFoundError(f"Cluster profile not found: {name_or_path}")
