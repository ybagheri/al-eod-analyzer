"""Streaming indicators for the engine (EMA and Wilder ATR, stdlib only).

Every value is computed from bars already closed; there is no access to future
bars. Before the ATR warmup completes the cumulative mean true range is exposed
through :meth:`Atr.effective`, which keeps early-session pattern tests meaningful
without inventing a hidden constant.
"""

from __future__ import annotations

from brooks_lab.engine.bar import Bar


class Ema:
    """Exponential moving average of closes with an SMA seed."""

    def __init__(self, period: int) -> None:
        if period <= 0:
            raise ValueError("EMA period must be > 0")
        self.period = period
        self._alpha = 2.0 / (period + 1.0)
        self._history: list[float | None] = []
        self._seed_sum = 0.0

    def update(self, close: float) -> float | None:
        """Feed one close and return the EMA when it is defined."""
        self._history.append(None)
        if len(self._history) < self.period:
            self._seed_sum += close
            return None
        if len(self._history) == self.period:
            self._seed_sum += close
            value = self._seed_sum / self.period
            self._history[-1] = value
            return value
        previous = self._history[-2]
        assert previous is not None
        value = previous + self._alpha * (close - previous)
        self._history[-1] = value
        return value

    @property
    def value(self) -> float | None:
        if not self._history:
            return None
        return self._history[-1]

    def value_at(self, bars_back: int) -> float | None:
        """EMA value ``bars_back`` bars ago (None when unavailable)."""
        if bars_back < 0:
            raise ValueError("bars_back must be >= 0")
        if bars_back >= len(self._history):
            return None
        return self._history[-1 - bars_back]

    def slope(self, bars_back: int) -> float | None:
        """Current EMA minus the EMA ``bars_back`` bars ago."""
        current = self.value
        past = self.value_at(bars_back)
        if current is None or past is None:
            return None
        return current - past


class Atr:
    """Wilder average true range with a cumulative-mean warmup fallback."""

    def __init__(self, period: int) -> None:
        if period <= 0:
            raise ValueError("ATR period must be > 0")
        self.period = period
        self._true_ranges: list[float] = []
        self._value: float | None = None

    @staticmethod
    def true_range(bar: Bar, previous_close: float | None) -> float:
        if previous_close is None:
            return bar.span
        return max(bar.span, abs(bar.high - previous_close), abs(bar.low - previous_close))

    def update(self, bar: Bar, previous_close: float | None) -> float | None:
        """Feed one bar and return the ATR when the warmup is complete."""
        self._true_ranges.append(self.true_range(bar, previous_close))
        if len(self._true_ranges) < self.period:
            return None
        if len(self._true_ranges) == self.period:
            self._value = sum(self._true_ranges) / self.period
            return self._value
        assert self._value is not None
        self._value = (self._value * (self.period - 1) + self._true_ranges[-1]) / self.period
        return self._value

    @property
    def value(self) -> float | None:
        return self._value

    @property
    def average(self) -> float:
        """Cumulative mean true range (used before the ATR warmup)."""
        if not self._true_ranges:
            return 0.0
        return sum(self._true_ranges) / len(self._true_ranges)

    @property
    def effective(self) -> float:
        """ATR when ready, otherwise the cumulative mean true range."""
        return self._value if self._value is not None else self.average
