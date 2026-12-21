"""Confirmed swing highs/lows with an explicit confirmation lag (no look-ahead).

A pivot at bar ``p`` is only reported once ``confirm_bars`` bars to its right
have closed. The engine therefore never learns a swing before the market could
have known it, which is required by the no-look-ahead property test.
"""

from __future__ import annotations

from dataclasses import dataclass

from brooks_lab.engine.bar import Bar


@dataclass(frozen=True, slots=True)
class Swing:
    """A confirmed pivot high or low."""

    index: int
    price: float
    kind: str  # "high" | "low"
    high: float
    low: float

    def to_dict(self) -> dict[str, float | int | str]:
        return {
            "index": self.index,
            "price": self.price,
            "kind": self.kind,
            "high": self.high,
            "low": self.low,
        }


class SwingDetector:
    """Streaming pivot detector with a symmetric confirmation window."""

    def __init__(self, confirm_bars: int) -> None:
        if confirm_bars <= 0:
            raise ValueError("swing confirm_bars must be > 0")
        self.confirm_bars = confirm_bars
        self._bars: list[Bar] = []
        self.swings: list[Swing] = []

    def update(self, bar: Bar) -> Swing | None:
        """Append a bar and return the newly confirmed swing, if any."""
        if self._bars and bar.index != self._bars[-1].index + 1:
            raise ValueError("swing bars must be contiguous and 0-based")
        self._bars.append(bar)
        pivot_index = bar.index - self.confirm_bars
        if pivot_index - self.confirm_bars < 0:
            return None
        pivot = self._bars[pivot_index]
        left = self._bars[pivot_index - self.confirm_bars : pivot_index]
        right = self._bars[pivot_index + 1 : pivot_index + self.confirm_bars + 1]
        if all(pivot.high >= item.high for item in left) and all(
            pivot.high > item.high for item in right
        ):
            swing = Swing(
                index=pivot.index,
                price=pivot.high,
                kind="high",
                high=pivot.high,
                low=pivot.low,
            )
            self.swings.append(swing)
            return swing
        if all(pivot.low <= item.low for item in left) and all(
            pivot.low < item.low for item in right
        ):
            swing = Swing(
                index=pivot.index,
                price=pivot.low,
                kind="low",
                high=pivot.high,
                low=pivot.low,
            )
            self.swings.append(swing)
            return swing
        return None

    def last(self, kind: str, count: int = 1) -> list[Swing]:
        """Most recent ``count`` swings of ``kind`` (oldest first)."""
        matches = [swing for swing in self.swings if swing.kind == kind]
        if count <= 0:
            return []
        return matches[-count:]

    def latest(self, kind: str) -> Swing | None:
        matches = self.last(kind, 1)
        return matches[0] if matches else None
