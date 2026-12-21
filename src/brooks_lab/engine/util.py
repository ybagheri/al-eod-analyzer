"""Small numeric helpers shared by the engine (stdlib only).

Only normalization bounds (0/1) and percentage conversion (100) live here; every
tunable threshold comes from :class:`brooks_lab.engine.config.EngineConfig`.
"""

from __future__ import annotations

from brooks_lab.engine.bar import Bar


def clamp_unit(value: float) -> float:
    """Clamp ``value`` to the probability/normalized interval [0, 1]."""
    if value <= 0.0:
        return 0.0
    if value >= 1.0:
        return 1.0
    return value


def safe_ratio(numerator: float, denominator: float) -> float:
    """Return ``numerator / denominator`` or 0 when the denominator is zero."""
    if denominator == 0.0:
        return 0.0
    return numerator / denominator


def bar_overlap_pct(previous: Bar, current: Bar) -> float:
    """Percentage of the smaller bar range shared by two consecutive bars.

    Two zero-range bars at the same price are treated as fully overlapping; a
    zero-range bar inside the other bar is also fully overlapping.
    """
    smaller = min(previous.span, current.span)
    overlap = min(previous.high, current.high) - max(previous.low, current.low)
    if smaller == 0.0:
        if overlap >= 0.0:
            return 100.0
        return 0.0
    if overlap <= 0.0:
        return 0.0
    return clamp_unit(overlap / smaller) * 100.0


def ranges_overlap(previous: Bar, current: Bar) -> bool:
    """Whether two bars' high/low ranges touch or overlap."""
    return min(previous.high, current.high) >= max(previous.low, current.low)
