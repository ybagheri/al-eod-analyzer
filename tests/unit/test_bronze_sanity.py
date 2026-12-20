"""Unit tests: S4.3/S5 bronze sanity checks on synthetic bars."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from brooks_lab.application.bronze_sanity import (
    BronzeThresholds,
    build_bronze_report,
    compute_atr_by_date,
    compute_session_stats,
    evaluate_flags,
)
from brooks_lab.domain.session_calendar import SessionCalendar
from brooks_lab.infrastructure.market_bars import Bar

DAY = date(2026, 1, 5)  # Monday
CALENDAR = SessionCalendar()
EXPECTED = CALENDAR.bar_count(DAY)


def _bars(
    day: date,
    *,
    n: int = 78,
    start: float = 100.0,
    step: float = 0.1,
    direction: int = 1,
) -> list[Bar]:
    base = datetime(day.year, day.month, day.day, 9, 30)
    bars: list[Bar] = []
    for i in range(n):
        open_price = start + direction * step * i
        close_price = open_price + direction * step
        high = max(open_price, close_price) + 0.05
        low = min(open_price, close_price) - 0.05
        bars.append(
            Bar(
                symbol="US500",
                timestamp_server=base + timedelta(minutes=5 * i),
                open=open_price,
                high=high,
                low=low,
                close=close_price,
                tick_volume=100,
                real_volume=100,
                spread=1,
            )
        )
    return bars


def test_complete_bull_trend_passes() -> None:
    bars = _bars(DAY, direction=1)
    stats = compute_session_stats(bars, EXPECTED, 12)
    assert stats is not None
    assert stats.session_complete
    flags = evaluate_flags("bull_trend_from_open", stats, None, BronzeThresholds())
    assert flags == []


def test_close_and_first_hour_direction_mismatch() -> None:
    bars = _bars(DAY, direction=-1)
    stats = compute_session_stats(bars, EXPECTED, 12)
    assert stats is not None
    flags = evaluate_flags("bull_trend_from_open", stats, None, BronzeThresholds())
    assert "close_direction_mismatch" in flags
    assert "first_hour_direction_mismatch" in flags
    assert "low_trend_fraction" in flags


def test_first_hour_only_mismatch() -> None:
    bars = _bars(DAY, direction=1)
    # Reverse the first 12 bars' direction while keeping the day's close above open.
    for i in range(12):
        b = bars[i]
        bars[i] = Bar(
            symbol=b.symbol,
            timestamp_server=b.timestamp_server,
            open=b.open,
            high=b.high,
            low=b.low,
            close=b.open - 0.05,
            tick_volume=b.tick_volume,
            real_volume=b.real_volume,
            spread=b.spread,
        )
    # First hour closes below its open but the day still closes well above it.
    for index in (0, 11):
        b = bars[index]
        bars[index] = Bar(
            symbol=b.symbol,
            timestamp_server=b.timestamp_server,
            open=b.open,
            high=b.high,
            low=b.low,
            close=99.0 if index == 0 else 98.0,
            tick_volume=b.tick_volume,
            real_volume=b.real_volume,
            spread=b.spread,
        )
    stats = compute_session_stats(bars, EXPECTED, 12)
    assert stats is not None
    assert stats.close_direction == "up"
    assert stats.first_hour_direction == "down"
    flags = evaluate_flags("bull_trend_from_open", stats, None, BronzeThresholds())
    assert "first_hour_direction_mismatch" in flags
    assert "close_direction_mismatch" not in flags


def test_incomplete_session_is_flagged_alone() -> None:
    bars = _bars(DAY, n=EXPECTED - 1, direction=1)
    stats = compute_session_stats(bars, EXPECTED, 12)
    assert stats is not None
    assert not stats.session_complete
    assert evaluate_flags("bull_trend_from_open", stats, None, BronzeThresholds()) == [
        "session_incomplete"
    ]
    assert evaluate_flags("bull_trend_from_open", None, None, BronzeThresholds()) == [
        "session_incomplete"
    ]


def test_range_vs_atr_flags() -> None:
    stats = compute_session_stats(_bars(DAY, direction=1), EXPECTED, 12)
    assert stats is not None
    thresholds = BronzeThresholds()
    assert evaluate_flags("trading_range", stats, None, thresholds) == []
    atr = stats.session_range / 10  # ratio 10 -> too large
    assert "range_too_large_vs_atr" in evaluate_flags("trading_range", stats, atr, thresholds)
    atr = stats.session_range * 10  # ratio 0.1 -> too small
    assert "range_too_small_vs_atr" in evaluate_flags("trading_range", stats, atr, thresholds)


def test_deep_pullback_flags_small_pullback_day() -> None:
    bars = _bars(DAY, direction=1)
    # Crash mid-session then recover to a new close high: deep bull pullback.
    mid = 40
    for i in range(mid, mid + 10):
        b = bars[i]
        bars[i] = Bar(
            symbol=b.symbol,
            timestamp_server=b.timestamp_server,
            open=b.open,
            high=b.open,
            low=b.open - 12.0,
            close=b.open - 12.0,
            tick_volume=b.tick_volume,
            real_volume=b.real_volume,
            spread=b.spread,
        )
    stats = compute_session_stats(bars, EXPECTED, 12)
    assert stats is not None
    assert stats.bull_pullback_depth > 0.75
    flags = evaluate_flags("small_pullback_bull_trend", stats, None, BronzeThresholds())
    assert "deep_pullback" in flags


def test_atr_uses_only_prior_complete_sessions_and_excludes_self() -> None:
    day1 = date(2026, 1, 5)
    day2 = date(2026, 1, 6)
    day3 = date(2026, 1, 7)
    bars_by_date = {
        day1: _bars(day1, step=1.0),  # session range ~77.8
        day2: _bars(day2, step=2.0),  # session range ~155.6
        day3: _bars(day3, step=0.1),
    }
    atr = compute_atr_by_date(bars_by_date, CALENDAR, period=2)
    assert day1 not in atr
    assert day2 not in atr
    expected = (
        max(b.high for b in bars_by_date[day1])
        - min(b.low for b in bars_by_date[day1])
        + max(b.high for b in bars_by_date[day2])
        - min(b.low for b in bars_by_date[day2])
    ) / 2
    assert abs(atr[day3] - expected) < 1e-9


def test_build_report_separates_detection_and_clean_statistics() -> None:
    good_day = date(2026, 1, 5)
    bad_day = date(2026, 1, 6)
    incomplete_day = date(2026, 1, 7)
    canonical = {
        "good": good_day,
        "bad": bad_day,
        "short": incomplete_day,
        "outside": date(2020, 1, 1),
        "undated": None,
    }
    day_types = {
        "good": "bull_trend_from_open",
        "bad": "bull_trend_from_open",
        "short": "trading_range",
        "outside": "trading_range",
    }
    bars_by_date = {
        good_day: _bars(good_day, direction=1),
        bad_day: _bars(bad_day, direction=-1),
        incomplete_day: _bars(incomplete_day, n=EXPECTED - 1),
    }
    report = build_bronze_report(
        canonical_dates=canonical,
        day_types=day_types,
        bars_by_date=bars_by_date,
        calendar=CALENDAR,
        thresholds=BronzeThresholds(),
        coverage_start=date(2025, 1, 1),
        coverage_end=date(2026, 12, 31),
    )
    assert report["comparison_status"] == "not_comparable"
    assert report["adr_reference"] == "ADR-015"
    assert report["summary"]["n_charts"] == 3
    assert report["summary"]["n_flagged"] == 2
    assert report["summary"]["n_unflagged"] == 1
    assert report["summary"]["n_flagged_data_quality"] == 1
    assert report["summary"]["n_flagged_contradiction"] == 1
    assert report["summary"]["n_unflagged_complete_sessions"] == 1
    assert all(flag["review_status"] == "unresolved" for flag in report["flags"])
    assert all(flag["comparison_status"] == "not_comparable" for flag in report["flags"])

    group = report["mismatch_rates_by_day_type"]["bull_trend_from_open"]
    assert group["n_charts"] == 2
    assert group["n_flagged"] == 1
    assert group["n_unflagged_complete_sessions"] == 1
    detection = group["detection_pass"]["close_direction"]
    assert detection == {"n_evaluable": 2, "n_mismatch": 1, "mismatch_rate": 0.5}
    clean = group["clean_statistics_excluding_unresolved_flags"]
    assert clean["close_direction"] == {
        "n_evaluable": 1,
        "n_mismatch": 0,
        "mismatch_rate": 0.0,
    }
