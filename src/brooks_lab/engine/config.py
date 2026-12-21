"""Configuration for the pure-Python streaming engine (S6 v0).

All tunable thresholds are read from ``config/default.yaml`` under ``engine.*``;
the engine package stays stdlib-only and receives this immutable object. Numeric
literals 0/1 are normalization bounds and 0.5 is an explicitly documented
neutral ratio, never a tunable threshold.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass


def _mapping(mapping: Mapping[str, object]) -> Mapping[str, object]:
    if not isinstance(mapping, Mapping):
        raise ValueError("engine config must be a mapping")
    return mapping


def _int(mapping: Mapping[str, object], key: str) -> int:
    value = mapping.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"engine.{key} must be an integer")
    return value


def _float(mapping: Mapping[str, object], key: str) -> float:
    value = mapping.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"engine.{key} must be a number")
    return float(value)


def _ints(mapping: Mapping[str, object], key: str) -> tuple[int, ...]:
    value = mapping.get(key)
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"engine.{key} must be a list of integers")
    result: list[int] = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, int):
            raise ValueError(f"engine.{key} must be a list of integers")
        result.append(int(item))
    return tuple(result)


@dataclass(frozen=True, slots=True)
class EngineConfig:
    """Immutable engine thresholds (all values loaded from config)."""

    ema_period: int
    atr_period: int
    atr_floor: float
    swing_confirm_bars: int
    trend_slope_bars: int
    checkpoint_bars: tuple[int, ...]
    session_bars: int
    first_hour_bars: int
    spike_min_bars: int
    strong_body_ratio: float
    spike_range_mult: float
    channel_min_bars: int
    channel_min_overlap_pct: float
    channel_pullback_max_bars: int
    channel_cooldown_bars: int
    range_lookback_bars: int
    range_overlap_pct: float
    range_max_atr: float
    ema_flat_slope_atr: float
    range_cooldown_bars: int
    breakout_lookback_bars: int
    breakout_buffer_atr: float
    breakout_follow_bars: int
    fail_window_bars: int
    breakout_cooldown_bars: int
    wedge_push_retrace_pct: float
    trunc_push_pct: float
    pattern_timeout_bars: int
    double_top_tolerance_atr: float
    double_top_max_span_bars: int
    double_reverse_min_atr: float
    measured_move_min_leg_atr: float
    measured_move_max_bars: int
    mm_tolerance_pct: float
    line_break_atr: float
    surprise_range_mult: float
    stall_range_max_atr: float
    surprise_invalidate_retrace_pct: float
    mtr_min_leg_atr: float
    min_trend_fraction: float
    trend_close_zone_pct: float
    small_pullback_depth_pct: float
    broad_pullback_depth_pct: float
    reversal_leg_min_atr: float
    reversal_retrace_pct: float
    other_day_type_score: float

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, object]) -> EngineConfig:
        """Parse and validate the ``engine`` section of config/default.yaml."""
        data = _mapping(mapping)
        config = cls(
            ema_period=_int(data, "ema_period"),
            atr_period=_int(data, "atr_period"),
            atr_floor=_float(data, "atr_floor"),
            swing_confirm_bars=_int(data, "swing_confirm_bars"),
            trend_slope_bars=_int(data, "trend_slope_bars"),
            checkpoint_bars=_ints(data, "checkpoint_bars"),
            session_bars=_int(data, "session_bars"),
            first_hour_bars=_int(data, "first_hour_bars"),
            spike_min_bars=_int(data, "spike_min_bars"),
            strong_body_ratio=_float(data, "strong_body_ratio"),
            spike_range_mult=_float(data, "spike_range_mult"),
            channel_min_bars=_int(data, "channel_min_bars"),
            channel_min_overlap_pct=_float(data, "channel_min_overlap_pct"),
            channel_pullback_max_bars=_int(data, "channel_pullback_max_bars"),
            channel_cooldown_bars=_int(data, "channel_cooldown_bars"),
            range_lookback_bars=_int(data, "range_lookback_bars"),
            range_overlap_pct=_float(data, "range_overlap_pct"),
            range_max_atr=_float(data, "range_max_atr"),
            ema_flat_slope_atr=_float(data, "ema_flat_slope_atr"),
            range_cooldown_bars=_int(data, "range_cooldown_bars"),
            breakout_lookback_bars=_int(data, "breakout_lookback_bars"),
            breakout_buffer_atr=_float(data, "breakout_buffer_atr"),
            breakout_follow_bars=_int(data, "breakout_follow_bars"),
            fail_window_bars=_int(data, "fail_window_bars"),
            breakout_cooldown_bars=_int(data, "breakout_cooldown_bars"),
            wedge_push_retrace_pct=_float(data, "wedge_push_retrace_pct"),
            trunc_push_pct=_float(data, "trunc_push_pct"),
            pattern_timeout_bars=_int(data, "pattern_timeout_bars"),
            double_top_tolerance_atr=_float(data, "double_top_tolerance_atr"),
            double_top_max_span_bars=_int(data, "double_top_max_span_bars"),
            double_reverse_min_atr=_float(data, "double_reverse_min_atr"),
            measured_move_min_leg_atr=_float(data, "measured_move_min_leg_atr"),
            measured_move_max_bars=_int(data, "measured_move_max_bars"),
            mm_tolerance_pct=_float(data, "mm_tolerance_pct"),
            line_break_atr=_float(data, "line_break_atr"),
            surprise_range_mult=_float(data, "surprise_range_mult"),
            stall_range_max_atr=_float(data, "stall_range_max_atr"),
            surprise_invalidate_retrace_pct=_float(data, "surprise_invalidate_retrace_pct"),
            mtr_min_leg_atr=_float(data, "mtr_min_leg_atr"),
            min_trend_fraction=_float(data, "min_trend_fraction"),
            trend_close_zone_pct=_float(data, "trend_close_zone_pct"),
            small_pullback_depth_pct=_float(data, "small_pullback_depth_pct"),
            broad_pullback_depth_pct=_float(data, "broad_pullback_depth_pct"),
            reversal_leg_min_atr=_float(data, "reversal_leg_min_atr"),
            reversal_retrace_pct=_float(data, "reversal_retrace_pct"),
            other_day_type_score=_float(data, "other_day_type_score"),
        )
        config._validate()
        return config

    def _validate(self) -> None:
        positive_ints = (
            "ema_period",
            "atr_period",
            "swing_confirm_bars",
            "trend_slope_bars",
            "session_bars",
            "first_hour_bars",
            "spike_min_bars",
            "channel_min_bars",
            "range_lookback_bars",
            "breakout_lookback_bars",
            "pattern_timeout_bars",
            "double_top_max_span_bars",
            "measured_move_max_bars",
        )
        for name in positive_ints:
            if getattr(self, name) <= 0:
                raise ValueError(f"engine.{name} must be > 0")
        non_negative_ints = (
            "channel_pullback_max_bars",
            "channel_cooldown_bars",
            "range_cooldown_bars",
            "breakout_follow_bars",
            "fail_window_bars",
            "breakout_cooldown_bars",
        )
        for name in non_negative_ints:
            if getattr(self, name) < 0:
                raise ValueError(f"engine.{name} must be >= 0")
        if not self.checkpoint_bars or any(b <= 0 for b in self.checkpoint_bars):
            raise ValueError("engine.checkpoint_bars must contain positive values")
        if self.atr_floor <= 0:
            raise ValueError("engine.atr_floor must be > 0")
        if self.stall_range_max_atr <= 0:
            raise ValueError("engine.stall_range_max_atr must be > 0")

        non_negative_floats = (
            "strong_body_ratio",
            "spike_range_mult",
            "channel_min_overlap_pct",
            "range_overlap_pct",
            "range_max_atr",
            "ema_flat_slope_atr",
            "breakout_buffer_atr",
            "wedge_push_retrace_pct",
            "trunc_push_pct",
            "double_top_tolerance_atr",
            "double_reverse_min_atr",
            "measured_move_min_leg_atr",
            "mm_tolerance_pct",
            "line_break_atr",
            "surprise_range_mult",
            "surprise_invalidate_retrace_pct",
            "mtr_min_leg_atr",
            "min_trend_fraction",
            "trend_close_zone_pct",
            "small_pullback_depth_pct",
            "broad_pullback_depth_pct",
            "reversal_leg_min_atr",
            "reversal_retrace_pct",
            "other_day_type_score",
        )
        for name in non_negative_floats:
            if getattr(self, name) < 0:
                raise ValueError(f"engine.{name} must be >= 0")

        bounded_unit = (
            "strong_body_ratio",
            "min_trend_fraction",
            "other_day_type_score",
        )
        for name in bounded_unit:
            if getattr(self, name) > 1.0:
                raise ValueError(f"engine.{name} must be <= 1")
        percent_fields = (
            "channel_min_overlap_pct",
            "range_overlap_pct",
            "wedge_push_retrace_pct",
            "trunc_push_pct",
            "mm_tolerance_pct",
            "surprise_invalidate_retrace_pct",
            "trend_close_zone_pct",
            "small_pullback_depth_pct",
            "broad_pullback_depth_pct",
            "reversal_retrace_pct",
        )
        for name in percent_fields:
            if getattr(self, name) > 100.0:
                raise ValueError(f"engine.{name} must be <= 100")

    def as_dict(self) -> dict[str, object]:
        """JSON-friendly config snapshot used by golden vectors."""
        raw = asdict(self)
        raw["checkpoint_bars"] = list(self.checkpoint_bars)
        return raw
