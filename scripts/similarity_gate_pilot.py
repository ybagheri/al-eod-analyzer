"""Similarity Gate pilot (S3, Phase 5b, item 6).

Bounded pilot on S2 labels with bar-index hints inside US500 M5 CSV coverage.
Evaluates under BOTH timezone scenarios (A: fixed UTC+2, B: seasonal UTC+2/3).
Does NOT write either scenario to config/broker_time.yaml. Exploratory only.
"""

from __future__ import annotations

import csv
import glob
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, timezone
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
RAW_CSV = Path("data/market/raw/rates_US500_M5.csv")
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
CSV_START = date(2020, 7, 22)
CSV_END = date(2026, 10, 23)
SESSION_START_ET = {
    "pt_0630_1300": time(9, 30),
    "et_style_0900_1500": time(9, 0),
}


def _nth_weekday(year, month, weekday, n):
    first = date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + timedelta(days=offset + 7 * (n - 1))


def _last_sunday(year, month):
    if month == 3:
        return _nth_weekday(year, 3, 6, -1)
    return _nth_weekday(year, 10, 6, -1)


def is_us_dst(day):
    if day.month < 3 or day.month > 11:
        return False
    if 3 < day.month < 11:
        return True
    if day.month == 3:
        first_sun = _nth_weekday(day.year, 3, 6, 1)
        return day >= first_sun + timedelta(days=7)
    return day < _nth_weekday(day.year, 11, 6, 1)


def is_eu_dst(day):
    if day.month < 3 or day.month > 10:
        return False
    if 3 < day.month < 10:
        return True
    transition = _last_sunday(day.year, day.month)
    return day >= transition if day.month == 3 else day < transition


def et_to_utc(et_naive, day):
    us_off = timedelta(hours=-4) if is_us_dst(day) else timedelta(hours=-5)
    return et_naive.replace(tzinfo=timezone(us_off)).astimezone(UTC)


def utc_to_server_a(utc_naive):
    return (utc_naive.replace(tzinfo=UTC) + timedelta(hours=2)).replace(tzinfo=None)


def utc_to_server_b(utc_naive, day):
    off = timedelta(hours=3) if is_eu_dst(day) else timedelta(hours=2)
    return (utc_naive.replace(tzinfo=UTC) + off).replace(tzinfo=None)


def et_to_server_a(et_naive, day):
    return utc_to_server_a(et_to_utc(et_naive, day))


def et_to_server_b(et_naive, day):
    return utc_to_server_b(et_to_utc(et_naive, day), day)


@dataclass(frozen=True)
class Bar:
    timestamp_server: datetime
    open: float
    high: float
    low: float
    close: float


def load_bars(path):
    bars = []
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


def group_by_server_day(bars):
    days = {}
    for b in bars:
        days.setdefault(b.timestamp_server.date(), []).append(b)
    return days


def _session_bounds_et(day, style):
    start = SESSION_START_ET.get(style, time(9, 30))
    close = time(15, 0) if style == "et_style_0900_1500" else time(16, 0)
    return (datetime.combine(day, start), datetime.combine(day, close))


def rth_bars_under_scenario(day_bars, day, style, to_server):
    open_et, close_et = _session_bounds_et(day, style)
    open_server = to_server(open_et, day)
    close_server = to_server(close_et, day)
    session = [b for b in day_bars if open_server <= b.timestamp_server < close_server]
    session.sort(key=lambda b: b.timestamp_server)
    return session


def actual_high_low_indices(session):
    if not session:
        return None, None
    high_bar = max(session, key=lambda b: b.high)
    low_bar = min(session, key=lambda b: b.low)
    return session.index(high_bar), session.index(low_bar)


def first_hour_direction(session):
    if len(session) < 2:
        return "flat"
    first_open = session[0].open
    last_close = session[:12][-1].close
    if last_close > first_open:
        return "up"
    if last_close < first_open:
        return "down"
    return "flat"


def load_hinted_labels():
    hinted = []
    for p in sorted(glob.glob("artifacts/labels/*.json")):
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        a = d.get("anchors") or {}
        hi = a.get("high_of_day_bar_index_hint")
        lo = a.get("low_of_day_bar_index_hint")
        if hi is None and lo is None:
            continue
        label_date = date.fromisoformat(d.get("date"))
        if not (CSV_START <= label_date <= CSV_END):
            continue
        hinted.append(
            {
                "id": d["image_id"],
                "date": label_date,
                "style": (d.get("axis") or {}).get("style"),
                "hi": hi,
                "lo": lo,
                "open_dir": a.get("open_dir_first_hour"),
            }
        )
    return hinted


def run_pilot(bars_by_day):
    labels = load_hinted_labels()
    print(f"Pilot labels (in coverage, with hints): {len(labels)}")
    results = {"A": [], "B": []}
    for label in labels:
        day = label["date"]
        style = label["style"]
        day_bars = bars_by_day.get(day, [])
        if not day_bars:
            print(f"  {label['id']} ({day}): NO CSV bars — skipped")
            continue
        for sname, to_server in (("A", et_to_server_a), ("B", et_to_server_b)):
            session = rth_bars_under_scenario(day_bars, day, style, to_server)
            if not session:
                results[sname].append({"id": label["id"], "day": day.isoformat(), "skipped": True})
                continue
            hi_a, lo_a = actual_high_low_indices(session)
            dir_act = first_hour_direction(session)
            hi_e = None if label["hi"] is None or hi_a is None else abs(label["hi"] - hi_a)
            lo_e = None if label["lo"] is None or lo_a is None else abs(label["lo"] - lo_a)
            dm = label["open_dir"] == dir_act if label["open_dir"] else None
            results[sname].append(
                {
                    "id": label["id"],
                    "day": day.isoformat(),
                    "n_bars": len(session),
                    "hi_h": label["hi"],
                    "hi_a": hi_a,
                    "hi_e": hi_e,
                    "lo_h": label["lo"],
                    "lo_a": lo_a,
                    "lo_e": lo_e,
                    "dir_h": label["open_dir"],
                    "dir_a": dir_act,
                    "dir_match": dm,
                }
            )
    return labels, results


def summarize(labels, results):
    for sname in ("A", "B"):
        res = results[sname]
        valid = [r for r in res if not r.get("skipped")]
        n = len(valid)
        if n == 0:
            print(f"\nScenario {sname}: no valid results")
            continue
        dm_list = [r for r in valid if r["dir_match"] is not None]
        dir_ag = sum(1 for r in dm_list if r["dir_match"]) / len(dm_list) if dm_list else 0
        errs = [r["hi_e"] for r in valid if r["hi_e"] is not None] + [
            r["lo_e"] for r in valid if r["lo_e"] is not None
        ]
        med = median(errs) if errs else None
        print(f"\n=== Scenario {sname} ===")
        print(f"  Valid charts: {n}")
        dir_match_count = sum(1 for r in dm_list if r["dir_match"])
        print(f"  Direction agreement: {dir_ag:.1%} ({dir_match_count}/{len(dm_list)})")
        print(f"  Median |bar-index error|: {med}")
        gf = dir_ag >= 0.90 and (med is not None and med <= 3)
        gs = (0.75 <= dir_ag < 0.90) or (med is not None and 3 <= med <= 6)
        st = dir_ag < 0.75
        print(f"  GO-FINE: {gf}  GO-STRUCTURAL: {gs}  STOP: {st}")
        for r in valid:
            line = (
                f"  {r['id']} {r['day']}: hi_h={r['hi_h']} hi_a={r['hi_a']} hi_e={r['hi_e']} | "
                f"lo_h={r['lo_h']} lo_a={r['lo_a']} lo_e={r['lo_e']} | "
                f"dir_h={r['dir_h']} dir_a={r['dir_a']} match={r['dir_match']} | n={r['n_bars']}"
            )
            print(line)


def main():
    bars = load_bars(RAW_CSV)
    bars_by_day = group_by_server_day(bars)
    print(f"Loaded {len(bars)} bars across {len(bars_by_day)} server days")
    labels, results = run_pilot(bars_by_day)
    summarize(labels, results)
    print("\nNOTE: Exploratory pilot only (n=7). NOT a formal GO/STOP decision.")


if __name__ == "__main__":
    main()
