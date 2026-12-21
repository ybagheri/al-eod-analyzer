"""Deterministic streaming engine v0 (S6).

The engine consumes one closed M5 bar at a time and returns lifecycle updates plus
day-type checkpoint forecasts. It has no file or network access, no randomness,
and no access to future bars; golden vectors and the no-look-ahead test exercise
this contract.
"""

from __future__ import annotations

from collections.abc import Iterable

from brooks_lab.engine.bar import Bar
from brooks_lab.engine.config import EngineConfig
from brooks_lab.engine.daytype import DayTypeClassifier, DayTypeForecast
from brooks_lab.engine.indicators import Atr, Ema
from brooks_lab.engine.lifecycle import LabelTracker, LabelUpdate
from brooks_lab.engine.patterns import PatternEngine

ENGINE_VERSION = "S6-engine-v0"

EngineOutput = DayTypeForecast | LabelUpdate


def output_to_dict(output: EngineOutput) -> dict[str, object]:
    """Serialize one engine output for golden vectors or logs."""
    return output.to_dict()


class Engine:
    """One-session streaming engine (call :meth:`on_bar` in bar order)."""

    def __init__(self, config: EngineConfig, session_length: int | None = None) -> None:
        self.config = config
        self.session_length = config.session_bars if session_length is None else session_length
        if self.session_length <= 0:
            raise ValueError("session_length must be > 0")
        self.ema = Ema(config.ema_period)
        self.atr = Atr(config.atr_period)
        self.tracker = LabelTracker()
        self.patterns = PatternEngine(config, self.tracker)
        self.daytype = DayTypeClassifier(config)
        self._next_index = 0
        self._previous_close: float | None = None
        self._finished = False

    def on_bar(self, bar: Bar) -> list[EngineOutput]:
        """Feed one closed bar and return updates triggered at this bar."""
        if self._finished:
            raise RuntimeError("engine session already finished")
        if bar.index != self._next_index:
            raise ValueError(
                f"expected bar index {self._next_index}, got {bar.index}; "
                "bars must be contiguous and 0-based"
            )
        if bar.index >= self.session_length:
            raise ValueError("bar index is outside the configured session length")

        ema_value = self.ema.update(bar.close)
        self.atr.update(bar, self._previous_close)
        atr_eff = max(self.atr.effective, self.config.atr_floor)
        ema_slope_atr = 0.0
        if ema_value is not None:
            ema_slope = self.ema.slope(self.config.trend_slope_bars)
            if ema_slope is not None:
                ema_slope_atr = ema_slope / atr_eff
        self._previous_close = bar.close
        self.daytype.add_bar(bar)

        outputs: list[EngineOutput] = []
        outputs.extend(self.patterns.on_bar(bar, atr_eff, ema_slope_atr))
        bars_seen = bar.index + 1
        if bars_seen == self.session_length:
            outputs.append(
                self.daytype.forecast(
                    "eod",
                    "final",
                    bar.index,
                    self.ema,
                    atr_eff,
                    self.patterns.context,
                )
            )
            self._finished = True
        elif bars_seen in self.config.checkpoint_bars:
            outputs.append(
                self.daytype.forecast(
                    f"bar_{bars_seen}",
                    "provisional",
                    bar.index,
                    self.ema,
                    atr_eff,
                    self.patterns.context,
                )
            )
        self._next_index += 1
        return outputs

    def run(self, bars: Iterable[Bar]) -> list[EngineOutput]:
        """Feed an iterable of bars and return all outputs in order."""
        outputs: list[EngineOutput] = []
        for bar in bars:
            outputs.extend(self.on_bar(bar))
        return outputs


def run_session(
    config: EngineConfig, bars: Iterable[Bar], session_length: int | None = None
) -> list[EngineOutput]:
    """Convenience helper: run a complete session of bars."""
    bar_list = list(bars)
    length = len(bar_list) if session_length is None else session_length
    return Engine(config, session_length=length).run(bar_list)
