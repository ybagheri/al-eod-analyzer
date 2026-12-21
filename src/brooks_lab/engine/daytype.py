"""Rule-based day-type classifier with provisional/final checkpoints (S6 v0).

The classifier only uses bars that have already closed. At each checkpoint it
turns a small set of session features into a normalized score over the frozen
taxonomy v1.3 day types. The score is a heuristic probability, not a calibrated
statistical estimate; it exists so live (provisional) and hindsight (final)
behavior can be evaluated separately.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from brooks_lab.engine.bar import Bar
from brooks_lab.engine.config import EngineConfig
from brooks_lab.engine.indicators import Ema
from brooks_lab.engine.util import clamp_unit, safe_ratio

#: Canonical taxonomy v1.3 day types, in the order used for deterministic ties.
DAY_TYPES: tuple[str, ...] = (
    "bull_trend_from_open",
    "bear_trend_from_open",
    "spike_and_channel_bull",
    "spike_and_channel_bear",
    "small_pullback_bull_trend",
    "small_pullback_bear_trend",
    "trading_range",
    "bull_trending_trading_range",
    "bear_trending_trading_range",
    "broad_bull_channel",
    "broad_bear_channel",
    "trend_reversal_to_bull",
    "trend_reversal_to_bear",
    "bull_trend_resumption",
    "trading_range_bull_breakout",
    "trading_range_bear_breakout",
    "other",
)


@dataclass(frozen=True, slots=True)
class DayTypeContext:
    """Pattern evidence available to the day-type classifier."""

    spike_bull: bool = False
    spike_bear: bool = False
    channel_bull: bool = False
    channel_bear: bool = False
    range_seen: bool = False
    range_bull_breakout: bool = False
    range_bear_breakout: bool = False


@dataclass(frozen=True, slots=True)
class DayTypeFeatures:
    """Session features computed from bars 0..current (no future data)."""

    n_bars: int
    net_change_atr: float
    close_pos: float
    efficiency: float
    ema_slope_atr: float
    first_hour_change_norm: float
    first_hour_pos: float
    range_atr: float
    pullback_pct: float
    reversal_retrace_bull_pct: float
    reversal_retrace_bear_pct: float
    context: DayTypeContext


@dataclass(frozen=True, slots=True)
class DayTypeForecast:
    """One checkpoint forecast."""

    checkpoint: str
    bar_index: int
    day_type: str
    score: float
    scores: Mapping[str, float]
    status: str
    flip_count: int

    def to_dict(self) -> dict[str, object]:
        return {
            "type": "day_type",
            "checkpoint": self.checkpoint,
            "bar_index": self.bar_index,
            "day_type": self.day_type,
            "score": self.score,
            "scores": dict(self.scores),
            "status": self.status,
            "flip_count": self.flip_count,
        }


def build_features(
    bars: list[Bar],
    config: EngineConfig,
    ema: Ema,
    atr_eff: float,
    context: DayTypeContext,
) -> DayTypeFeatures:
    """Compute the day-type features from bars 0..current."""
    if not bars:
        raise ValueError("day-type features need at least one bar")
    first = bars[0]
    last = bars[-1]
    high = max(bar.high for bar in bars)
    low = min(bar.low for bar in bars)
    span = high - low
    close_pos = safe_ratio(last.close - low, span) if span > 0.0 else 0.5
    path = sum(abs(bars[i].close - bars[i - 1].close) for i in range(1, len(bars)))
    efficiency = clamp_unit(safe_ratio(abs(last.close - first.open), path))
    ema_slope = ema.slope(config.trend_slope_bars)
    ema_slope_atr = safe_ratio(ema_slope, atr_eff) if ema_slope is not None else 0.0

    first_hour_count = min(config.first_hour_bars, len(bars))
    first_hour = bars[:first_hour_count]
    first_hour_high = max(bar.high for bar in first_hour)
    first_hour_low = min(bar.low for bar in first_hour)
    first_hour_close = first_hour[-1].close
    first_hour_span = first_hour_high - first_hour_low
    first_hour_change = first_hour_close - first.open
    if first_hour_span > 0.0:
        first_hour_change_norm = max(-1.0, min(1.0, first_hour_change / first_hour_span))
        first_hour_pos = (first_hour_close - first_hour_low) / first_hour_span
    else:
        first_hour_change_norm = 0.0
        first_hour_pos = 0.5

    if last.close >= first.open:
        peak = first.high
        max_retrace = 0.0
        for bar in bars:
            peak = max(peak, bar.high)
            max_retrace = max(max_retrace, peak - bar.low)
    else:
        trough = first.low
        max_retrace = 0.0
        for bar in bars:
            trough = min(trough, bar.low)
            max_retrace = max(max_retrace, bar.high - trough)
    pullback_pct = clamp_unit(safe_ratio(max_retrace, span)) * 100.0 if span > 0.0 else 0.0

    early_drop = first.open - first_hour_low
    early_rally = first_hour_high - first.open
    reversal_bull = (
        safe_ratio(last.close - first_hour_low, early_drop) * 100.0 if early_drop > 0.0 else 0.0
    )
    reversal_bear = (
        safe_ratio(first_hour_high - last.close, early_rally) * 100.0 if early_rally > 0.0 else 0.0
    )

    return DayTypeFeatures(
        n_bars=len(bars),
        net_change_atr=safe_ratio(last.close - first.open, atr_eff),
        close_pos=close_pos,
        efficiency=efficiency,
        ema_slope_atr=ema_slope_atr,
        first_hour_change_norm=first_hour_change_norm,
        first_hour_pos=first_hour_pos,
        range_atr=safe_ratio(span, atr_eff),
        pullback_pct=pullback_pct,
        reversal_retrace_bull_pct=reversal_bull,
        reversal_retrace_bear_pct=reversal_bear,
        context=context,
    )


def _mean(*values: float) -> float:
    if not values:
        return 0.0
    return sum(values) / len(values)


def _threshold_score(value: float, threshold: float) -> float:
    if threshold <= 0.0:
        return 0.0
    return clamp_unit(value / threshold)


def _range_band_score(value: float, low: float, high: float) -> float:
    if high <= low:
        return 0.0
    return clamp_unit((value - low) / (high - low))


def score_day_types(features: DayTypeFeatures, config: EngineConfig) -> dict[str, float]:
    """Return normalized day-type scores (sum 1.0) for one checkpoint."""
    zone = config.trend_close_zone_pct / 100.0
    flat = config.ema_flat_slope_atr
    bull_dir = _threshold_score(features.net_change_atr, config.range_max_atr)
    bear_dir = _threshold_score(-features.net_change_atr, config.range_max_atr)
    bull_ema = _threshold_score(features.ema_slope_atr, flat)
    bear_ema = _threshold_score(-features.ema_slope_atr, flat)
    flat_ema = clamp_unit(1.0 - _threshold_score(abs(features.ema_slope_atr), flat))
    trend_eff = _threshold_score(features.efficiency, config.min_trend_fraction)
    range_low = 1.0 - trend_eff
    bull_close = clamp_unit((features.close_pos - (1.0 - zone)) / zone) if zone > 0.0 else 0.0
    bear_close = clamp_unit((zone - features.close_pos) / zone) if zone > 0.0 else 0.0
    range_within = 1.0 if features.range_atr <= config.range_max_atr else 0.0
    small_pb = clamp_unit(
        1.0 - _threshold_score(features.pullback_pct, config.small_pullback_depth_pct)
    )
    broad_pb = _range_band_score(
        features.pullback_pct,
        config.small_pullback_depth_pct,
        config.broad_pullback_depth_pct,
    )
    retrace_bull = _threshold_score(features.reversal_retrace_bull_pct, config.reversal_retrace_pct)
    retrace_bear = _threshold_score(features.reversal_retrace_bear_pct, config.reversal_retrace_pct)
    early_up = clamp_unit(features.first_hour_change_norm)
    early_down = clamp_unit(-features.first_hour_change_norm)
    fh_bull = clamp_unit((features.first_hour_pos - (1.0 - zone)) / zone) if zone > 0.0 else 0.0
    fh_bear = clamp_unit((zone - features.first_hour_pos) / zone) if zone > 0.0 else 0.0
    context = features.context

    specific: dict[str, float] = {
        "bull_trend_from_open": _mean(early_up, fh_bull, bull_ema, bull_close, trend_eff, bull_dir),
        "bear_trend_from_open": _mean(
            early_down, fh_bear, bear_ema, bear_close, trend_eff, bear_dir
        ),
        "spike_and_channel_bull": _mean(
            float(context.spike_bull), float(context.channel_bull), bull_dir
        ),
        "spike_and_channel_bear": _mean(
            float(context.spike_bear), float(context.channel_bear), bear_dir
        ),
        "small_pullback_bull_trend": _mean(bull_ema, bull_dir, bull_close, trend_eff, small_pb),
        "small_pullback_bear_trend": _mean(bear_ema, bear_dir, bear_close, trend_eff, small_pb),
        "trading_range": _mean(flat_ema, range_low, range_within, 1.0 - max(bull_dir, bear_dir)),
        "bull_trending_trading_range": _mean(float(context.range_seen), bull_dir, bull_ema),
        "bear_trending_trading_range": _mean(float(context.range_seen), bear_dir, bear_ema),
        "broad_bull_channel": _mean(bull_ema, bull_dir, broad_pb),
        "broad_bear_channel": _mean(bear_ema, bear_dir, broad_pb),
        "trend_reversal_to_bull": _mean(early_down, bull_dir, bull_close, retrace_bull),
        "trend_reversal_to_bear": _mean(early_up, bear_dir, bear_close, retrace_bear),
        "bull_trend_resumption": _mean(bull_ema, bull_dir, bull_close, float(context.range_seen)),
        "trading_range_bull_breakout": _mean(
            float(context.range_seen),
            float(context.range_bull_breakout),
            bull_dir,
            bull_close,
        ),
        "trading_range_bear_breakout": _mean(
            float(context.range_seen),
            float(context.range_bear_breakout),
            bear_dir,
            bear_close,
        ),
    }
    specific["other"] = clamp_unit(1.0 - max(specific.values()))
    floor = config.other_day_type_score
    raw = {kind: specific[kind] + floor for kind in DAY_TYPES}
    total = sum(raw.values())
    if total <= 0.0:
        return {kind: (1.0 if kind == "other" else 0.0) for kind in DAY_TYPES}
    return {kind: raw[kind] / total for kind in DAY_TYPES}


class DayTypeClassifier:
    """Accumulates session bars and emits checkpoint forecasts."""

    def __init__(self, config: EngineConfig) -> None:
        self.config = config
        self._bars: list[Bar] = []
        self._last_day_type: str | None = None
        self._flip_count = 0

    def add_bar(self, bar: Bar) -> None:
        if self._bars and bar.index != self._bars[-1].index + 1:
            raise ValueError("day-type bars must be contiguous and 0-based")
        self._bars.append(bar)

    def forecast(
        self,
        checkpoint: str,
        status: str,
        bar_index: int,
        ema: Ema,
        atr_eff: float,
        context: DayTypeContext,
    ) -> DayTypeForecast:
        features = build_features(self._bars, self.config, ema, atr_eff, context)
        scores = score_day_types(features, self.config)
        best = DAY_TYPES[0]
        best_score = scores[best]
        for kind in DAY_TYPES[1:]:
            if scores[kind] > best_score:
                best = kind
                best_score = scores[kind]
        if self._last_day_type is not None and best != self._last_day_type:
            self._flip_count += 1
        self._last_day_type = best
        return DayTypeForecast(
            checkpoint=checkpoint,
            bar_index=bar_index,
            day_type=best,
            score=best_score,
            scores=scores,
            status=status,
            flip_count=self._flip_count,
        )
