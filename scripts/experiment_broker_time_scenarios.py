"""Two-scenario broker-time experiment (S3, Phase 5b).

Evaluates two candidate server->ET mappings against the existing US500 M5 CSV
WITHOUT writing either as a confirmed rule to config/broker_time.yaml.

Scenario A — Fixed UTC+2:
  Server timestamps are UTC+2 all year. ET = server - 2h, then apply US DST
  (UTC-5 standard / UTC-4 daylight). Server->ET offset: -7h standard, -6h daylight.

Scenario B — Seasonal UTC+2/UTC+3:
  Server is UTC+2 in server-standard time and UTC+3 in server-daylight time.
  Server DST follows EU rules (last Sunday March -> last Sunday October).
  ET follows US rules. Offsets vary by period.

Both scenarios preserve raw time_server strings unchanged.

Usage: python scripts/experiment_broker_time_scenarios.py
"""

from __future__ import annotations

import csv
from datetime import UTC, date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
UTC = UTC

RAW_CSV = Path("data/market/raw/rates_US500_M5.csv")
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"

REGULAR_BAR_COUNT = 78  # 09:30-16:00 = 390 min / 5
BAR_INTERVAL_MINUTES = 5

# ---------------------------------------------------------------------------
# DST rules
# ---------------------------------------------------------------------------


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + timedelta(days=offset + 7 * (n - 1))


def _last_sunday(year: int, month: int) -> date:
    if month == 3:
        return _nth_weekday(year, 3, 6, -1)
    return _nth_weekday(year, 10, 6, -1)


def is_us_dst(day: date) -> bool:
    if day.month < 3 or day.month > 11:
        return False
    if 3 < day.month < 11:
        return True
    if day.month == 3:
        first_sun = _nth_weekday(day.year, 3, 6, 1)
        transition = first_sun + timedelta(days=7)
        return day >= transition
    return day < _nth_weekday(day.year, 11, 6, 1)


def is_eu_dst(day: date) -> bool:
    """Server DST assumption: EU rules (last Sunday March -> last Sunday October)."""
    if day.month < 3 or day.month > 10:
        return False
    if 3 < day.month < 10:
        return True
    transition = _last_sunday(day.year, day.month)
    if day.month == 3:
        return day >= transition
    return day < transition


# ---------------------------------------------------------------------------
# Conversion functions
# ---------------------------------------------------------------------------


def server_to_et_scenario_a(server_naive: datetime) -> datetime:
    """Scenario A: server fixed UTC+2. ET = (server - 2h) in UTC, then to ET."""
    utc = server_naive.replace(tzinfo=timezone(timedelta(hours=2))) - timedelta(hours=2)
    return utc.astimezone(ET)


def server_to_et_scenario_b(server_naive: datetime) -> datetime:
    """Scenario B: server UTC+2 standard / UTC+3 daylight (EU rules)."""
    day = server_naive.date()
    if is_eu_dst(day):
        utc = server_naive.replace(tzinfo=timezone(timedelta(hours=3))) - timedelta(hours=3)
    else:
        utc = server_naive.replace(tzinfo=timezone(timedelta(hours=2))) - timedelta(hours=2)
    return utc.astimezone(ET)


def _et_tz_for_day(day: date) -> timezone:
    return timezone(timedelta(hours=-4)) if is_us_dst(day) else timezone(timedelta(hours=-5))


# ---------------------------------------------------------------------------
# Session analysis
# ---------------------------------------------------------------------------


def _session_kind(day: date, holidays_full: set[date], holidays_half: set[date]) -> str:
    if day.weekday() >= 5:
        return "closed"
    if day in holidays_full:
        return "closed"
    if day in holidays_half:
        return "half"
    return "regular"


def _expected_bar_count(kind: str) -> int:
    if kind == "closed":
        return 0
    close_min = 30 if kind == "half" else 0
    close_hour = 13 if kind == "half" else 16
    minutes = (close_hour - 9) * 60 + (close_min - 30)
    return minutes // BAR_INTERVAL_MINUTES


def _count_in_session(bars: list[datetime], day: date, kind: str, to_et) -> int:
    close_hour = 13 if kind == "half" else 16
    close_min = 30 if kind == "half" else 0
    et_tz = _et_tz_for_day(day)
    open_aware = datetime.combine(day, time(9, 30), tzinfo=et_tz)
    close_aware = datetime.combine(day, time(close_hour, close_min), tzinfo=et_tz)
    count = 0
    for ts in bars:
        et = to_et(ts)
        if open_aware <= et < close_aware:
            count += 1
    return count


def load_bars(path: Path) -> list[datetime]:
    """Load server timestamps from CSV, preserving raw strings (not modified)."""
    timestamps: list[datetime] = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            ts = datetime.strptime(row["time_server"].strip(), TIME_FORMAT)
            timestamps.append(ts)
    return timestamps


def group_by_day(timestamps: list[datetime]) -> dict[date, list[datetime]]:
    days: dict[date, list[datetime]] = {}
    for ts in timestamps:
        days.setdefault(ts.date(), []).append(ts)
    return days


def run_experiment(raw_csv: Path, holidays_full: set[date], holidays_half: set[date]) -> dict:
    timestamps = load_bars(raw_csv)
    days = group_by_day(timestamps)
    sorted_days = sorted(days)

    results: list[dict] = []
    divergence_dates: list[date] = []
    n_complete_a = 0
    n_complete_b = 0
    n_partial_a = 0
    n_partial_b = 0
    n_missing_both = 0

    for day in sorted_days:
        kind = _session_kind(day, holidays_full, holidays_half)
        expected = _expected_bar_count(kind)
        bars = days[day]
        cnt_a = _count_in_session(bars, day, kind, server_to_et_scenario_a)
        cnt_b = _count_in_session(bars, day, kind, server_to_et_scenario_b)
        complete_a = cnt_a == expected and expected > 0
        complete_b = cnt_b == expected and expected > 0

        if complete_a:
            n_complete_a += 1
        elif kind != "closed" and expected > 0:
            n_partial_a += 1
        if complete_b:
            n_complete_b += 1
        elif kind != "closed" and expected > 0:
            n_partial_b += 1
        if kind != "closed" and expected > 0 and not complete_a and not complete_b:
            n_missing_both += 1

        if cnt_a != cnt_b:
            divergence_dates.append(day)

        results.append(
            {
                "day": day.isoformat(),
                "kind": kind,
                "expected": expected,
                "count_a": cnt_a,
                "count_b": cnt_b,
                "complete_a": complete_a,
                "complete_b": complete_b,
            }
        )

    return {
        "n_days_total": len(sorted_days),
        "n_trading_days": sum(1 for r in results if r["kind"] != "closed"),
        "n_complete_a": n_complete_a,
        "n_complete_b": n_complete_b,
        "n_partial_a": n_partial_a,
        "n_partial_b": n_partial_b,
        "n_missing_both": n_missing_both,
        "n_divergence_dates": len(divergence_dates),
        "divergence_dates": [d.isoformat() for d in divergence_dates],
        "results": results,
    }


def _load_holidays() -> tuple[set[date], set[date]]:
    import yaml

    cfg = Path("config/calendar_us.yaml")
    full: set[date] = set()
    half: set[date] = set()
    if cfg.exists():
        raw = yaml.safe_load(cfg.read_text(encoding="utf-8")) or {}
        for d in raw.get("holidays_full", []):
            full.add(date.fromisoformat(d))
        for d in raw.get("holidays_half", []):
            half.add(date.fromisoformat(d))
    return full, half


def _summarize_divergence_by_period(divergence_dates: list[date]) -> dict:
    periods: dict[str, list[str]] = {}
    for d in divergence_dates:
        y = d.year
        eu_spring = _last_sunday(y, 3)
        eu_fall = _last_sunday(y, 10)
        key = "eu_daylight_overlap" if eu_spring <= d <= eu_fall else "outside_eu_daylight"
        periods.setdefault(key, []).append(d.isoformat())
    return periods


def main() -> None:
    full, half = _load_holidays()
    report = run_experiment(RAW_CSV, full, half)

    print("=== Two-Scenario Broker-Time Experiment ===")
    print(f"CSV: {RAW_CSV}")
    print(f"Total days in data: {report['n_days_total']}")
    print(f"Trading days (non-closed): {report['n_trading_days']}")
    print()
    print("Scenario A (fixed UTC+2):")
    print(f"  Complete RTH sessions: {report['n_complete_a']}")
    print(f"  Partial sessions:      {report['n_partial_a']}")
    print("Scenario B (seasonal UTC+2/UTC+3, EU server DST):")
    print(f"  Complete RTH sessions: {report['n_complete_b']}")
    print(f"  Partial sessions:      {report['n_partial_b']}")
    print(f"  Missing (both incomplete): {report['n_missing_both']}")
    print()
    print(f"Dates where scenarios differ (n={report['n_divergence_dates']}):")
    periods = _summarize_divergence_by_period(
        [date.fromisoformat(d) for d in report["divergence_dates"]]
    )
    for pname, dlist in periods.items():
        print(f"  {pname}: {len(dlist)} dates -> {dlist[:10]}{'...' if len(dlist) > 10 else ''}")
    if report["divergence_dates"]:
        print(f"  First divergence dates: {report['divergence_dates'][:10]}")
    print()
    print(
        "Complete counts equal across scenarios?", report["n_complete_a"] == report["n_complete_b"]
    )
    print("No divergence dates?", report["n_divergence_dates"] == 0)
    print(
        "Results robust across scenarios?",
        report["n_complete_a"] == report["n_complete_b"] and report["n_divergence_dates"] == 0,
    )


if __name__ == "__main__":
    main()
