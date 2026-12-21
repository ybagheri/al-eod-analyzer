"""Immutable OHLC bar used by the streaming engine (stdlib only)."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Bar:
    """One M5 bar; ``index`` is 0-based from the session open."""

    index: int
    open: float
    high: float
    low: float
    close: float
    tick_volume: int = 0

    def __post_init__(self) -> None:
        if self.index < 0:
            raise ValueError("bar.index must be >= 0")
        prices = (self.open, self.high, self.low, self.close)
        if any(not math.isfinite(value) for value in prices):
            raise ValueError("bar prices must be finite")
        if self.high < self.low:
            raise ValueError("bar.high must be >= bar.low")
        if self.high < max(self.open, self.close):
            raise ValueError("bar.high must be >= open and close")
        if self.low > min(self.open, self.close):
            raise ValueError("bar.low must be <= open and close")
        if self.tick_volume < 0:
            raise ValueError("bar.tick_volume must be >= 0")

    @property
    def span(self) -> float:
        """High minus low."""
        return self.high - self.low

    @property
    def body(self) -> float:
        """Absolute close minus open."""
        return abs(self.close - self.open)

    @property
    def body_ratio(self) -> float:
        """Body size as a fraction of the bar range (0 when the range is zero)."""
        if self.span == 0.0:
            return 0.0
        return self.body / self.span

    @property
    def is_bull(self) -> bool:
        return self.close > self.open

    @property
    def is_bear(self) -> bool:
        return self.close < self.open

    @property
    def midpoint(self) -> float:
        return (self.high + self.low) / 2.0

    def to_dict(self) -> dict[str, float | int]:
        """JSON-friendly representation used by golden vectors."""
        return {
            "i": self.index,
            "o": self.open,
            "h": self.high,
            "l": self.low,
            "c": self.close,
            "v": self.tick_volume,
        }

    @classmethod
    def from_mapping(cls, raw: Mapping[str, object]) -> Bar:
        """Rebuild a bar from a golden-vector mapping."""
        try:
            index = _as_int(raw["i"])
            open_price = _as_float(raw["o"])
            high = _as_float(raw["h"])
            low = _as_float(raw["l"])
            close = _as_float(raw["c"])
            tick_volume = _as_int(raw.get("v", 0))
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"invalid golden bar: {exc}") from exc
        return cls(
            index=index,
            open=open_price,
            high=high,
            low=low,
            close=close,
            tick_volume=tick_volume,
        )


def _as_int(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("expected an integer")
    if isinstance(value, float) and not value.is_integer():
        raise ValueError("expected an integer")
    return int(value)


def _as_float(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("expected a number")
    return float(value)
