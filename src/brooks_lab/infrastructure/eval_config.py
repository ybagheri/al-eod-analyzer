"""Load S7 evaluation settings and the US session calendar from config files."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any, cast

import yaml

from brooks_lab.application.evaluation import (
    DEFAULT_CHECKPOINTS,
    DEFAULT_CORE_EVENT_KINDS,
    EvalConfig,
)
from brooks_lab.domain.session_calendar import SessionCalendar

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG_PATH = REPO_ROOT / "config" / "default.yaml"
DEFAULT_CALENDAR_PATH = REPO_ROOT / "config" / "calendar_us.yaml"


def load_eval_config(path: Path | None = None) -> EvalConfig:
    """Read and validate the ``eval`` section of ``config/default.yaml``."""
    config_path = path or DEFAULT_CONFIG_PATH
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{config_path} must contain a mapping")
    section = raw.get("eval")
    if not isinstance(section, dict):
        raise ValueError(f"{config_path} has no eval mapping")
    return EvalConfig.from_mapping(cast(dict[str, object], section))


def load_calendar(path: Path | None = None) -> SessionCalendar:
    """Load the US cash-session calendar (holidays / half days)."""
    calendar_path = path or DEFAULT_CALENDAR_PATH
    raw = yaml.safe_load(calendar_path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"{calendar_path} must contain a mapping")
    holidays_full = {date.fromisoformat(str(d)) for d in raw.get("holidays_full", [])}
    holidays_half = {date.fromisoformat(str(d)) for d in raw.get("holidays_half", [])}
    return SessionCalendar(holidays_full=holidays_full, holidays_half=holidays_half)


def load_splits(path: Path | None = None) -> dict[str, Any]:
    """Return the raw ``splits`` mapping (test_start_date etc.)."""
    config_path = path or DEFAULT_CONFIG_PATH
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{config_path} must contain a mapping")
    section = raw.get("splits")
    if not isinstance(section, dict):
        raise ValueError(f"{config_path} has no splits mapping")
    return cast(dict[str, Any], section)


# Re-exported defaults to keep call sites explicit.
__all__ = [
    "DEFAULT_CALENDAR_PATH",
    "DEFAULT_CHECKPOINTS",
    "DEFAULT_CONFIG_PATH",
    "DEFAULT_CORE_EVENT_KINDS",
    "load_calendar",
    "load_eval_config",
    "load_splits",
]
