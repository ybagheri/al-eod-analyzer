"""Diagnose direction mismatches (S3, Phase 5b, Task 2).

Inspects the five charts that showed direction mismatches in the
pre-fix experimental pilot. Reports per-chart:
  * Chart ID and date
  * S2 ground-truth direction (open_dir_first_hour from anchors)
  * Model/system predicted direction under Scenarios A and B
  * Market-bar evidence (session bar count, first-hour open/close)
  * Whether timezone/session alignment explains the discrepancy
  * Whether chart-date or marker mapping explains it
  * Whether it appears to be an actual direction-classification failure
  * Whether evidence is sufficient to classify the cause

Does NOT change the direction algorithm.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
RAW_CSV = Path("data/market/raw/rates_US500_M5.csv")
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"

TARGET_IDS = [
    "09bb32c388fa",
    "0c3c16440e61",
    "1482a480053f",
    "225420eb92a0",
    "3fe93407e2d4",
]

SESSION_START_ET = {
    "pt_0630_1300": time(9, 30),
    "et_style_0900_1500": time(9, 0),
}
SESSION_CLOSE_ET = {
    "pt_0630_1300": time(16, 0),
    "et_style_0900_1500": time(15, 0),
}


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
        return day >= first_sun + timedelta(days=7)
    return day < _nth_weekday(day.year, 11, 6, 1)


def is_eu_dst(day: date) -> bool:
    if day.month < 3 or day.month > 10:
        return False
    if 3 < day.month < 10:
        return True
    transition = _last_sunday(day.year, day.month)
    if day.month == 3:
        return day >= transition
    return day < transition


def et_to_utc(et_naive: datetime, day: date) -> datetime:
    us_off = timedelta(hours=-4) if is_us_dst(day) else timedelta(hours=-5)
    return et_naive.replace(tzinfo=timezone(us_off)).astimezone(UTC)


def utc_to_server_a(utc_naive: datetime) -> datetime:
    return (utc_naive.replace(tzinfo=UTC) + timedelta(hours=2)).replace(tzinfo=None)


def utc_to_server_b(utc_naive: datetime, day: date) -> datetime:
    off = timedelta(hours=3) if is_eu_dst(day) else timedelta(hours=2)
    return (utc_naive.replace(tzinfo=UTC) + off).replace(tzinfo=None)


def et_to_server_a(et_naive: datetime, day: date) -> datetime:
    return utc_to_server_a(et_to_utc(et_naive, day))


def et_to_server_b(et_naive: datetime, day: date) -> datetime:
    return utc_to_server_b(et_to_utc(et_naive, day), day)


@dataclass(frozen=True)
class Bar:
    timestamp_server: datetime
    open: float
    high: float
    low: float
    close: float


def load_bars(path: Path) -> list[Bar]:
    bars: list[Bar] = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            ts = datetime.strptime(row["time_server"].strip(), TIME_FORMAT)
            bars.append(
                Bar(
                    ts,
                    float(row["open"]),
                    float(row["high"]),
                    float(row["low"]),
                    float(row["close"]),
                )
            )
    return bars


def group_by_server_day(bars: list[Bar]) -> dict[date, list[Bar]]:
    days: dict[date, list[Bar]] = {}
    for b in bars:
        days.setdefault(b.timestamp_server.date(), []).append(b)
    return days


def _session_bounds_et(day: date, style: str) -> tuple[datetime, datetime]:
    start = SESSION_START_ET.get(style, time(9, 30))
    close = SESSION_CLOSE_ET.get(style, time(16, 0))
    return (datetime.combine(day, start), datetime.combine(day, close))


def rth_bars_under_scenario(day_bars: list[Bar], day: date, style: str, to_server) -> list[Bar]:
    open_et, close_et = _session_bounds_et(day, style)
    open_server = to_server(open_et, day)
    close_server = to_server(close_et, day)
    session = [b for b in day_bars if open_server <= b.timestamp_server < close_server]
    session.sort(key=lambda b: b.timestamp_server)
    return session


def first_hour_direction(session: list[Bar]) -> str:
    if len(session) < 2:
        return "flat"
    first_open = session[0].open
    last_close = session[:12][-1].close
    if last_close > first_open:
        return "up"
    if last_close < first_open:
        return "down"
    return "flat"


def load_label(image_id: str) -> dict:
    path = Path(f"artifacts/labels/{image_id}.json")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def main() -> None:
    bars = load_bars(RAW_CSV)
    bars_by_day = group_by_server_day(bars)
    print(f"Loaded {len(bars)} bars across {len(bars_by_day)} server days\n")

    for image_id in TARGET_IDS:
        label = load_label(image_id)
        anchors = label.get("anchors") or {}
        label_date = date.fromisoformat(label["date"])
        s2_dir = anchors.get("open_dir_first_hour")
        style = (label.get("axis") or {}).get("style") or "pt_0630_1300"

        print(f"=== {image_id} ({label_date}) ===")
        print(f"  S2 ground-truth direction: {s2_dir}")
        print(f"  Day type: {label.get('day_type')}")
        print(f"  Axis style: {style}")
        print(
            f"  Anchors: hi={anchors.get('high_of_day_bar_index_hint')} "
            f"lo={anchors.get('low_of_day_bar_index_hint')} "
            f"n_bars={anchors.get('n_bars_visible')}"
        )

        day_bars = bars_by_day.get(label_date, [])
        if not day_bars:
            print("  NO CSV bars for this date — cannot evaluate market direction\n")
            continue

        results = {}
        for sname, to_server in (("A", et_to_server_a), ("B", et_to_server_b)):
            session = rth_bars_under_scenario(day_bars, label_date, style, to_server)
            if not session:
                print(f"  Scenario {sname}: empty session")
                results[sname] = None
                continue
            dir_a = first_hour_direction(session)
            hi_idx = max(range(len(session)), key=lambda i: session[i].high)
            lo_idx = min(range(len(session)), key=lambda i: session[i].low)
            match = s2_dir == dir_a if s2_dir else None
            results[sname] = dir_a
            print(
                f"  Scenario {sname}: n_bars={len(session)} "
                f"first_open={session[0].open:.2f} "
                f"bar12_close={session[:12][-1].close:.2f} "
                f"dir_a={dir_a} "
                f"match={match} "
                f"(hi_bar_idx={hi_idx}, lo_bar_idx={lo_idx})"
            )
        print()

        print("  --- Diagnosis ---")
        CSV_START = date(2020, 7, 22)
        CSV_END = date(2026, 10, 23)
        if label_date < CSV_START or label_date > CSV_END:
            print("  Cause: date outside US500 CSV coverage.")
        elif s2_dir is None:
            print("  Cause: no S2 direction ground truth (open_dir_first_hour missing).")
        elif all(v == s2_dir for v in results.values() if v is not None):
            print("  Cause: none — direction matches in both scenarios.")
        elif any(v == s2_dir for v in results.values() if v is not None):
            print("  Cause: timezone/session alignment — one scenario matches.")
        else:
            print("  Cause: direction-classification failure (both scenarios mismatch).")
        print()


if __name__ == "__main__":
    main()
