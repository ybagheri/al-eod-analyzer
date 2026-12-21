"""Golden-vector generation for engine v0 (S6).

The synthetic bar series are hand-built, deterministic scenarios for the core
pattern set and day-type checkpoints. ``scripts/generate_golden_vectors.py``
writes the bundle to ``tests/golden/engine_v0.json``; the golden test reruns the
engine and compares the serialized outputs byte-for-byte at the JSON level.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

from brooks_lab.engine.bar import Bar
from brooks_lab.engine.config import EngineConfig
from brooks_lab.engine.engine import ENGINE_VERSION, Engine, output_to_dict
from brooks_lab.engine.lifecycle import LifecycleStatus


@dataclass(frozen=True, slots=True)
class GoldenVector:
    """One input series plus the outputs the engine produced for it."""

    name: str
    description: str
    bars: list[Bar]
    outputs: list[dict[str, object]]

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "description": self.description,
            "bars": [bar.to_dict() for bar in self.bars],
            "expected_outputs": self.outputs,
        }


def bars_from_closes(closes: list[float], wick: float = 0.08, volume: int = 100) -> list[Bar]:
    """Build deterministic OHLC bars whose opens follow the previous close."""
    if not closes:
        raise ValueError("closes must not be empty")
    bars: list[Bar] = []
    previous = closes[0]
    for index, close in enumerate(closes):
        open_price = previous
        high = max(open_price, close) + wick
        low = min(open_price, close) - wick
        bars.append(
            Bar(
                index=index,
                open=open_price,
                high=high,
                low=low,
                close=close,
                tick_volume=volume,
            )
        )
        previous = close
    return bars


def path_closes(waypoints: list[tuple[int, float]]) -> list[float]:
    """Linearly interpolate closes through ``(bar_index, price)`` waypoints."""
    if not waypoints or waypoints[0][0] != 0:
        raise ValueError("waypoints must start at bar 0")
    closes: list[float] = []
    for (start_index, start_price), (end_index, end_price) in pairwise(waypoints):
        if end_index <= start_index:
            raise ValueError("waypoint indices must increase")
        for index in range(start_index, end_index):
            fraction = (index - start_index) / (end_index - start_index)
            closes.append(start_price + (end_price - start_price) * fraction)
    closes.append(waypoints[-1][1])
    return closes


def flat_closes(count: int, level: float = 100.0, amplitude: float = 0.25) -> list[float]:
    """Alternating small-range closes used to build trading ranges."""
    values: list[float] = []
    for index in range(count):
        values.append(level + (amplitude if index % 2 == 0 else -amplitude))
    return values


def _scenario_bull_spike_channel() -> list[Bar]:
    closes = flat_closes(5, 100.0, 0.15)
    closes += [101.0, 102.4, 103.8]
    for index in range(5):
        closes.append(103.8 + (0.35 if index % 2 == 0 else -0.15))
    closes += [104.2, 104.6, 105.0, 105.4, 105.8, 106.2, 106.6, 107.0]
    closes += [107.2, 107.0, 107.4, 107.2, 107.6, 107.4, 107.8, 107.6, 108.0, 107.8, 108.2, 108.0]
    closes += [108.4, 108.2, 108.6, 108.4, 108.8, 108.6, 109.0, 108.8, 109.2, 109.0]
    return bars_from_closes(closes, wick=0.05)


def _scenario_bear_spike_channel() -> list[Bar]:
    closes = flat_closes(5, 100.0, 0.15)
    closes += [99.0, 97.6, 96.2]
    for index in range(5):
        closes.append(96.2 + (-0.35 if index % 2 == 0 else 0.15))
    closes += [95.8, 95.4, 95.0, 94.6, 94.2, 93.8, 93.4, 93.0]
    closes += [92.8, 93.0, 92.6, 92.8, 92.4, 92.6, 92.2, 92.4, 92.0, 92.2, 91.8, 92.0]
    closes += [91.6, 91.8, 91.4, 91.6, 91.2, 91.4, 91.0, 91.2, 90.8, 91.0]
    return bars_from_closes(closes, wick=0.05)


def _scenario_range_breakout_bull() -> list[Bar]:
    closes = flat_closes(15, 100.0, 0.3)
    closes += [101.6, 101.8, 102.0]
    return bars_from_closes(closes, wick=0.2)


def _scenario_failed_breakout_bull() -> list[Bar]:
    closes = flat_closes(15, 100.0, 0.3)
    closes += [101.7, 100.1, 99.9, 100.0]
    return bars_from_closes(closes, wick=0.2)


def _scenario_double_top() -> list[Bar]:
    closes = path_closes([(0, 100.0), (4, 104.0), (7, 101.0), (11, 104.1), (15, 99.0), (19, 99.5)])
    return bars_from_closes(closes, wick=0.1)


def _scenario_double_bottom() -> list[Bar]:
    closes = path_closes([(0, 100.0), (4, 96.0), (7, 99.0), (11, 95.9), (15, 101.0), (19, 100.5)])
    return bars_from_closes(closes, wick=0.1)


def _scenario_wedge_bearish() -> list[Bar]:
    closes = path_closes(
        [
            (0, 100.2),
            (3, 99.8),
            (7, 104.0),
            (10, 101.5),
            (14, 105.0),
            (17, 103.0),
            (21, 105.5),
            (24, 103.5),
            (26, 103.2),
        ]
    )
    return bars_from_closes(closes, wick=0.08)


def _scenario_trend_line_break_bear() -> list[Bar]:
    closes = path_closes(
        [
            (0, 100.0),
            (4, 102.0),
            (7, 100.5),
            (11, 103.0),
            (14, 101.5),
            (17, 102.0),
            (21, 98.5),
            (24, 98.0),
        ]
    )
    return bars_from_closes(closes, wick=0.08)


def _scenario_measured_move_bull() -> list[Bar]:
    closes = path_closes([(0, 100.5), (3, 99.5), (7, 103.0), (10, 101.5), (15, 104.8), (19, 104.6)])
    return bars_from_closes(closes, wick=0.08)


def _scenario_h1_h2_bull() -> list[Bar]:
    closes = path_closes(
        [
            (0, 100.0),
            (20, 110.0),
            (24, 108.0),
            (28, 111.0),
            (32, 109.5),
            (36, 113.0),
            (40, 112.6),
        ]
    )
    return bars_from_closes(closes, wick=0.08)


def _scenario_mtr_bear() -> list[Bar]:
    closes = path_closes(
        [
            (0, 100.0),
            (5, 104.0),
            (10, 101.0),
            (14, 102.5),
            (19, 100.0),
            (22, 101.0),
            (26, 99.0),
            (29, 99.2),
        ]
    )
    return bars_from_closes(closes, wick=0.08)


def _scenario_surprise_bull() -> list[Bar]:
    closes = flat_closes(16, 100.0, 0.12)
    closes += [102.0, 102.4, 102.6]
    return bars_from_closes(closes, wick=0.04)


def _scenario_surprise_bear() -> list[Bar]:
    closes = flat_closes(16, 100.0, 0.12)
    closes += [98.0, 97.6, 97.4]
    return bars_from_closes(closes, wick=0.04)


SCENARIOS: tuple[tuple[str, str, Callable[[], list[Bar]]], ...] = (
    (
        "bull_spike_channel",
        "Bull spike followed by an overlapping channel",
        _scenario_bull_spike_channel,
    ),
    (
        "bear_spike_channel",
        "Bear spike followed by an overlapping channel",
        _scenario_bear_spike_channel,
    ),
    (
        "range_breakout_bull",
        "Trading range then confirmed bull breakout",
        _scenario_range_breakout_bull,
    ),
    (
        "failed_breakout_bull",
        "Upside breakout closes back inside the range",
        _scenario_failed_breakout_bull,
    ),
    ("double_top", "Two swing highs within tolerance then a neckline break", _scenario_double_top),
    (
        "double_bottom",
        "Two swing lows within tolerance then a neckline break",
        _scenario_double_bottom,
    ),
    ("wedge_bearish", "Rising three-push wedge resolving down", _scenario_wedge_bearish),
    (
        "trend_line_break_bear",
        "Rising support line broken by a close",
        _scenario_trend_line_break_bear,
    ),
    (
        "measured_move_bull",
        "Bull leg projects a second leg into its target zone",
        _scenario_measured_move_bull,
    ),
    ("h1_h2_bull", "Two bull pullbacks in an EMA uptrend", _scenario_h1_h2_bull),
    ("mtr_bear", "Deep bear reversal leg after a bull leg", _scenario_mtr_bear),
    ("surprise_bull", "Stall then a large strong bull bar", _scenario_surprise_bull),
    ("surprise_bear", "Stall then a large strong bear bar", _scenario_surprise_bear),
)


def build_vector(
    config: EngineConfig, name: str, description: str, bars: list[Bar]
) -> GoldenVector:
    """Run the engine over one scenario and capture all outputs."""
    engine = Engine(config, session_length=len(bars))
    outputs = [output_to_dict(output) for output in engine.run(bars)]
    return GoldenVector(name=name, description=description, bars=bars, outputs=outputs)


def build_golden_bundle(config: EngineConfig) -> dict[str, object]:
    """Build the full golden-vector bundle."""
    vectors = [
        build_vector(config, name, description, factory()).to_dict()
        for name, description, factory in SCENARIOS
    ]
    return {
        "schema_version": 1,
        "engine_version": ENGINE_VERSION,
        "taxonomy_version": "1.3",
        "lifecycle_states": [status.value for status in LifecycleStatus],
        "vectors": vectors,
    }


def dump_golden_bundle(config: EngineConfig, path: Path) -> None:
    """Write the golden bundle as deterministic JSON (LF, sorted keys)."""
    bundle = build_golden_bundle(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(bundle, indent=2, sort_keys=True) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")
