"""S4.3/S5 bronze sanity checks against real US500 M5 bars.

Plan S4.3: for every covered dated chart with a title-map day_type compute
from real bars: open-to-close direction, first-hour direction, range vs ATR,
trend-ness (fraction of bars closing in trend direction) and pullback depth.
Flag contradictions, report mismatch rates by day type, and exclude flagged
charts from bronze statistics until reviewed.

ADR-015 (instrument mismatch): the exported CSV is the US500 CFD, not the
charted ES futures contract.  Every comparison in this report is therefore
``not_comparable``: a flag is a contextual, unresolved sanity note and never
rejects, corrects or re-rates a chart-derived label.  Plan S5.1 still excludes
unresolved bronze-flagged charts from the Silver-Dev sample.

IMPORTANT: this module only emits derived normalized metrics (directions,
fractions, range/ATR ratios), never raw OHLC prices.
"""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any

from brooks_lab.domain.session_calendar import SessionCalendar
from brooks_lab.infrastructure.market_bars import Bar

# Day-type sets used for the directional / trend-ness / pullback checks.
BULL_DIRECTION_TYPES: frozenset[str] = frozenset(
    {
        "bull_trend_from_open",
        "spike_and_channel_bull",
        "small_pullback_bull_trend",
        "bull_trending_trading_range",
        "broad_bull_channel",
        "bull_trend_resumption",
        "trading_range_bull_breakout",
        "trend_reversal_to_bull",
    }
)
BEAR_DIRECTION_TYPES: frozenset[str] = frozenset(
    {
        "bear_trend_from_open",
        "spike_and_channel_bear",
        "small_pullback_bear_trend",
        "bear_trending_trading_range",
        "broad_bear_channel",
        "trading_range_bear_breakout",
        "trend_reversal_to_bear",
    }
)
# Trend-ness applies to trend/channel days, not to range breakouts or reversals.
BULL_TREND_TYPES: frozenset[str] = BULL_DIRECTION_TYPES - {
    "trading_range_bull_breakout",
    "trend_reversal_to_bull",
}
BEAR_TREND_TYPES: frozenset[str] = BEAR_DIRECTION_TYPES - {
    "trading_range_bear_breakout",
    "trend_reversal_to_bear",
}
FIRST_HOUR_BULL_TYPES: frozenset[str] = frozenset(
    {"bull_trend_from_open", "spike_and_channel_bull"}
)
FIRST_HOUR_BEAR_TYPES: frozenset[str] = frozenset(
    {"bear_trend_from_open", "spike_and_channel_bear"}
)
SMALL_PULLBACK_BULL_TYPES: frozenset[str] = frozenset({"small_pullback_bull_trend"})
SMALL_PULLBACK_BEAR_TYPES: frozenset[str] = frozenset({"small_pullback_bear_trend"})

MISMATCH_METRICS: tuple[str, ...] = (
    "close_direction",
    "first_hour_direction",
    "range_too_large_vs_atr",
    "range_too_small_vs_atr",
    "low_trend_fraction",
    "deep_pullback",
)

REASON_TO_METRIC: dict[str, str] = {
    "close_direction_mismatch": "close_direction",
    "first_hour_direction_mismatch": "first_hour_direction",
    "range_too_large_vs_atr": "range_too_large_vs_atr",
    "range_too_small_vs_atr": "range_too_small_vs_atr",
    "low_trend_fraction": "low_trend_fraction",
    "deep_pullback": "deep_pullback",
}


@dataclass(frozen=True)
class BronzeThresholds:
    """Thresholds loaded from ``config/default.yaml`` (``bronze`` section)."""

    atr_period: int = 14
    first_hour_bars: int = 12
    range_to_atr_high: float = 2.0
    range_to_atr_low: float = 0.5
    min_trend_fraction: float = 0.45
    max_pullback_depth: float = 0.75


@dataclass(frozen=True)
class SessionStats:
    """Derived session metrics for one ET RTH session (no raw prices)."""

    n_bars: int
    expected_bars: int
    session_complete: bool
    close_direction: str
    first_hour_direction: str
    session_range: float
    bull_fraction: float
    bear_fraction: float
    bull_pullback_depth: float
    bear_pullback_depth: float


def _direction(open_price: float, close_price: float) -> str:
    if close_price > open_price:
        return "up"
    if close_price < open_price:
        return "down"
    return "flat"


def compute_session_stats(
    bars: Sequence[Bar],
    expected_bars: int,
    first_hour_bars: int,
) -> SessionStats | None:
    """Compute derived metrics for one session; None when no bars exist."""
    if not bars:
        return None
    first = bars[0]
    last = bars[-1]
    close_direction = _direction(first.open, last.close)

    hour_slice = bars[: min(first_hour_bars, len(bars))]
    first_hour_direction = _direction(hour_slice[0].open, hour_slice[-1].close)

    high = max(b.high for b in bars)
    low = min(b.low for b in bars)
    session_range = high - low

    n = len(bars)
    bull_fraction = sum(1 for b in bars if b.close > b.open) / n
    bear_fraction = sum(1 for b in bars if b.close < b.open) / n

    running_high = float("-inf")
    max_drawdown = 0.0
    running_low = float("inf")
    max_rally = 0.0
    for b in bars:
        running_high = max(running_high, b.high)
        max_drawdown = max(max_drawdown, running_high - b.low)
        running_low = min(running_low, b.low)
        max_rally = max(max_rally, b.high - running_low)
    if session_range > 0:
        bull_pullback_depth = max_drawdown / session_range
        bear_pullback_depth = max_rally / session_range
    else:
        bull_pullback_depth = 0.0
        bear_pullback_depth = 0.0

    return SessionStats(
        n_bars=n,
        expected_bars=expected_bars,
        session_complete=n == expected_bars and expected_bars > 0,
        close_direction=close_direction,
        first_hour_direction=first_hour_direction,
        session_range=session_range,
        bull_fraction=bull_fraction,
        bear_fraction=bear_fraction,
        bull_pullback_depth=bull_pullback_depth,
        bear_pullback_depth=bear_pullback_depth,
    )


def compute_atr_by_date(
    bars_by_date: Mapping[date, Sequence[Bar]],
    calendar: SessionCalendar,
    period: int,
) -> dict[date, float]:
    """Simple ATR of prior ``period`` complete RTH sessions per date.

    Only complete sessions (actual bars == ``calendar.bar_count(date)``)
    contribute; the current session is excluded from its own ATR.
    """
    if period <= 0:
        return {}
    complete_ranges: list[tuple[date, float]] = []
    for day in sorted(bars_by_date):
        bars = bars_by_date[day]
        expected = calendar.bar_count(day)
        if expected <= 0 or len(bars) != expected:
            continue
        session_range = max(b.high for b in bars) - min(b.low for b in bars)
        complete_ranges.append((day, session_range))
    atr: dict[date, float] = {}
    window: deque[float] = deque(maxlen=period)
    for day, session_range in complete_ranges:
        if len(window) == period:
            atr[day] = sum(window) / period
        window.append(session_range)
    return atr


def _applicable_metrics(
    day_type: str | None,
    stats: SessionStats,
    atr: float | None,
) -> set[str]:
    applicable: set[str] = set()
    if day_type in BULL_DIRECTION_TYPES or day_type in BEAR_DIRECTION_TYPES:
        applicable.add("close_direction")
    if day_type in FIRST_HOUR_BULL_TYPES or day_type in FIRST_HOUR_BEAR_TYPES:
        applicable.add("first_hour_direction")
    if day_type in BULL_TREND_TYPES or day_type in BEAR_TREND_TYPES:
        applicable.add("low_trend_fraction")
    if day_type in SMALL_PULLBACK_BULL_TYPES or day_type in SMALL_PULLBACK_BEAR_TYPES:
        applicable.add("deep_pullback")
    if atr is not None and atr > 0:
        applicable.add("range_too_large_vs_atr")
        applicable.add("range_too_small_vs_atr")
    return applicable


def evaluate_flags(
    day_type: str | None,
    stats: SessionStats | None,
    atr: float | None,
    thresholds: BronzeThresholds,
) -> list[str]:
    """Return deterministic mismatch reasons for one chart/session."""
    if stats is None or not stats.session_complete:
        return ["session_incomplete"]
    reasons: list[str] = []
    applicable = _applicable_metrics(day_type, stats, atr)

    if "close_direction" in applicable:
        expected = "up" if day_type in BULL_DIRECTION_TYPES else "down"
        if stats.close_direction != expected:
            reasons.append("close_direction_mismatch")

    if "first_hour_direction" in applicable:
        expected = "up" if day_type in FIRST_HOUR_BULL_TYPES else "down"
        if stats.first_hour_direction != expected:
            reasons.append("first_hour_direction_mismatch")

    if "low_trend_fraction" in applicable:
        fraction = stats.bull_fraction if day_type in BULL_TREND_TYPES else stats.bear_fraction
        if fraction < thresholds.min_trend_fraction:
            reasons.append("low_trend_fraction")

    if "deep_pullback" in applicable:
        depth = (
            stats.bull_pullback_depth
            if day_type in SMALL_PULLBACK_BULL_TYPES
            else stats.bear_pullback_depth
        )
        if depth > thresholds.max_pullback_depth:
            reasons.append("deep_pullback")

    if atr is not None and atr > 0:
        ratio = stats.session_range / atr
        if ratio > thresholds.range_to_atr_high:
            reasons.append("range_too_large_vs_atr")
        elif ratio < thresholds.range_to_atr_low:
            reasons.append("range_too_small_vs_atr")

    return reasons


def _day_type_key(day_type: str | None) -> str:
    return day_type if day_type else "unmapped"


def _round_optional(value: float | None, digits: int = 4) -> float | None:
    return None if value is None else round(value, digits)


def build_bronze_report(
    canonical_dates: Mapping[str, date | None],
    day_types: Mapping[str, str | None],
    bars_by_date: Mapping[date, Sequence[Bar]],
    calendar: SessionCalendar,
    thresholds: BronzeThresholds,
    coverage_start: date,
    coverage_end: date,
) -> dict[str, Any]:
    """Build the deterministic bronze-sanity report body.

    Includes all covered dated charts in ``[coverage_start, coverage_end]``.
    ``mismatch_rates_by_day_type`` is the detection pass over all charts;
    flagged charts carry ``review_status: "unresolved"`` and are excluded from
    downstream bronze statistics until reviewed (plan S4.3).
    """
    atr_by_date = compute_atr_by_date(bars_by_date, calendar, thresholds.atr_period)

    groups: dict[str, dict[str, Any]] = {}

    def _group(day_type: str | None) -> dict[str, Any]:
        key = _day_type_key(day_type)
        if key not in groups:
            groups[key] = {
                "n_charts": 0,
                "n_complete_sessions": 0,
                "n_incomplete_sessions": 0,
                "n_flagged": 0,
                "evaluable": dict.fromkeys(MISMATCH_METRICS, 0),
                "mismatch": dict.fromkeys(MISMATCH_METRICS, 0),
                "clean_evaluable": dict.fromkeys(MISMATCH_METRICS, 0),
                "clean_mismatch": dict.fromkeys(MISMATCH_METRICS, 0),
                "unflagged_complete_sessions": 0,
            }
        return groups[key]

    flags: list[dict[str, Any]] = []
    reason_counts: dict[str, int] = defaultdict(int)
    contradiction_flags = 0
    data_quality_flags = 0

    chart_ids = sorted(
        image_id
        for image_id, day in canonical_dates.items()
        if day is not None and coverage_start <= day <= coverage_end
    )
    for image_id in chart_ids:
        session_date = canonical_dates[image_id]
        assert session_date is not None
        day_type = day_types.get(image_id)
        expected = calendar.bar_count(session_date)
        bars = bars_by_date.get(session_date, [])
        stats = compute_session_stats(bars, expected, thresholds.first_hour_bars)
        atr = atr_by_date.get(session_date)
        range_to_atr = (
            stats.session_range / atr if stats is not None and atr is not None and atr > 0 else None
        )
        reasons = evaluate_flags(day_type, stats, atr, thresholds)

        group = _group(day_type)
        group["n_charts"] += 1
        if stats is not None and stats.session_complete:
            group["n_complete_sessions"] += 1
            applicable = _applicable_metrics(day_type, stats, atr)
            for metric in applicable:
                group["evaluable"][metric] += 1
            for reason in reasons:
                metric_key = REASON_TO_METRIC.get(reason)
                if metric_key is not None:
                    group["mismatch"][metric_key] += 1
            if not reasons:
                # Unflagged complete sessions are the only rows allowed into
                # bronze statistics until a review approves the flagged rows.
                group["unflagged_complete_sessions"] += 1
                for metric in applicable:
                    group["clean_evaluable"][metric] += 1
                # clean_mismatch stays 0: rows with any unresolved reason are
                # excluded from bronze statistics until reviewed.
        else:
            group["n_incomplete_sessions"] += 1
        if reasons:
            group["n_flagged"] += 1
            for reason in reasons:
                reason_counts[reason] += 1
            if "session_incomplete" in reasons:
                data_quality_flags += 1
            else:
                contradiction_flags += 1
            flags.append(
                {
                    "image_id": image_id,
                    "date": session_date.isoformat(),
                    "title_map_day_type": day_type,
                    "reasons": reasons,
                    "flag_category": (
                        "data_quality" if "session_incomplete" in reasons else "contradiction"
                    ),
                    "review_status": "unresolved",
                    "comparison_status": "not_comparable",
                    "metrics": {
                        "actual_bars": stats.n_bars if stats is not None else 0,
                        "expected_bars": expected,
                        "close_direction": stats.close_direction if stats is not None else None,
                        "first_hour_direction": (
                            stats.first_hour_direction if stats is not None else None
                        ),
                        "bull_fraction": (
                            _round_optional(stats.bull_fraction) if stats is not None else None
                        ),
                        "bear_fraction": (
                            _round_optional(stats.bear_fraction) if stats is not None else None
                        ),
                        "bull_pullback_depth": (
                            _round_optional(stats.bull_pullback_depth)
                            if stats is not None
                            else None
                        ),
                        "bear_pullback_depth": (
                            _round_optional(stats.bear_pullback_depth)
                            if stats is not None
                            else None
                        ),
                        "range_to_atr": _round_optional(range_to_atr),
                    },
                }
            )

    mismatch_rates: dict[str, Any] = {}
    for key in sorted(groups):
        group = groups[key]
        metrics_out: dict[str, Any] = {}
        for metric in MISMATCH_METRICS:
            evaluable = group["evaluable"][metric]
            mismatch = group["mismatch"][metric]
            metrics_out[metric] = {
                "n_evaluable": evaluable,
                "n_mismatch": mismatch,
                "mismatch_rate": round(mismatch / evaluable, 4) if evaluable else None,
            }
        clean_metrics_out: dict[str, Any] = {}
        for metric in MISMATCH_METRICS:
            clean_evaluable = group["clean_evaluable"][metric]
            clean_mismatch = group["clean_mismatch"][metric]
            clean_metrics_out[metric] = {
                "n_evaluable": clean_evaluable,
                "n_mismatch": clean_mismatch,
                "mismatch_rate": (
                    round(clean_mismatch / clean_evaluable, 4) if clean_evaluable else None
                ),
            }
        mismatch_rates[key] = {
            "n_charts": group["n_charts"],
            "n_complete_sessions": group["n_complete_sessions"],
            "n_incomplete_sessions": group["n_incomplete_sessions"],
            "n_flagged": group["n_flagged"],
            "n_unflagged_complete_sessions": group["unflagged_complete_sessions"],
            "detection_pass": metrics_out,
            "clean_statistics_excluding_unresolved_flags": clean_metrics_out,
        }

    flags.sort(key=lambda item: (-date.fromisoformat(item["date"]).toordinal(), item["image_id"]))
    summary = {
        "n_charts": len(chart_ids),
        "n_complete_sessions": sum(g["n_complete_sessions"] for g in groups.values()),
        "n_incomplete_sessions": sum(g["n_incomplete_sessions"] for g in groups.values()),
        "n_flagged": len(flags),
        "n_flagged_contradiction": contradiction_flags,
        "n_flagged_data_quality": data_quality_flags,
        "n_unflagged": len(chart_ids) - len(flags),
        "n_unflagged_complete_sessions": sum(
            g["unflagged_complete_sessions"] for g in groups.values()
        ),
        "flag_reason_counts": {reason: reason_counts[reason] for reason in sorted(reason_counts)},
        "flagged_review_status": "unresolved (excluded from bronze statistics until reviewed)",
    }
    return {
        "comparison_status": "not_comparable",
        "adr_reference": "ADR-015",
        "note": (
            "US500 CFD M5 bars vs charted ES futures (ADR-015): all comparisons are "
            "not_comparable / contextual only. A flag is an unresolved sanity note and "
            "never rejects, corrects or re-rates a chart-derived label."
        ),
        "statistics_basis": (
            "mismatch_rates_by_day_type carries (a) detection_pass over all complete "
            "sessions to drive review and (b) clean_statistics_excluding_unresolved_flags, "
            "the only bronze statistics allowed downstream until flags are reviewed "
            "(plan S4.3: exclude flagged charts from bronze statistics until reviewed)."
        ),
        "thresholds": asdict(thresholds),
        "coverage_window": {
            "start": coverage_start.isoformat(),
            "end": coverage_end.isoformat(),
        },
        "summary": summary,
        "mismatch_rates_by_day_type": mismatch_rates,
        "flags": flags,
    }
