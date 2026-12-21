"""Load the S6 engine section from ``config/default.yaml``.

This adapter lives in infrastructure so the engine package stays stdlib-only
(no PyYAML import inside ``brooks_lab.engine``).
"""

from __future__ import annotations

from pathlib import Path
from typing import cast

import yaml

from brooks_lab.engine.config import EngineConfig

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG_PATH = REPO_ROOT / "config" / "default.yaml"


def load_engine_config(path: Path | None = None) -> EngineConfig:
    """Read and validate the engine thresholds from a YAML file."""
    config_path = path or DEFAULT_CONFIG_PATH
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{config_path} must contain a mapping")
    section = raw.get("engine")
    if not isinstance(section, dict):
        raise ValueError(f"{config_path} has no engine mapping")
    return EngineConfig.from_mapping(cast(dict[str, object], section))
