"""Streaming pattern engine (pure, deterministic, zero look-ahead)."""

from brooks_lab.engine.bar import Bar
from brooks_lab.engine.config import EngineConfig
from brooks_lab.engine.daytype import (
    DAY_TYPES,
    DayTypeClassifier,
    DayTypeContext,
    DayTypeFeatures,
    DayTypeForecast,
    build_features,
    score_day_types,
)
from brooks_lab.engine.engine import (
    ENGINE_VERSION,
    Engine,
    EngineOutput,
    output_to_dict,
    run_session,
)
from brooks_lab.engine.indicators import Atr, Ema
from brooks_lab.engine.lifecycle import (
    LabelTracker,
    LabelUpdate,
    LifecycleStatus,
)
from brooks_lab.engine.patterns import PatternEngine
from brooks_lab.engine.swings import Swing, SwingDetector

__all__ = [
    "DAY_TYPES",
    "ENGINE_VERSION",
    "Atr",
    "Bar",
    "DayTypeClassifier",
    "DayTypeContext",
    "DayTypeFeatures",
    "DayTypeForecast",
    "Ema",
    "Engine",
    "EngineConfig",
    "EngineOutput",
    "LabelTracker",
    "LabelUpdate",
    "LifecycleStatus",
    "PatternEngine",
    "Swing",
    "SwingDetector",
    "build_features",
    "output_to_dict",
    "run_session",
    "score_day_types",
]
