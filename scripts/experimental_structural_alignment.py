"""Experimental Structural Alignment track (S3, Phase 5b).

SEPARATE from the official Similarity Gate. Does NOT modify or weaken any
official acceptance threshold (GO-FINE / GO-STRUCTURAL / STOP). The 7-chart
pilot in similarity_gate_pilot.py remains an exploratory STOP result under
both broker-time scenarios.

Purpose: determine whether the system can reconstruct chart structure and
align market bars with chart coordinates, even while broker-time and
directional agreement remain unresolved.

Evaluates separately (no combined score that hides individual failures):
  * Horizontal bar-position alignment (hi/lo bar-index error)
  * Direction agreement (first-hour direction)
  * High/low anchor accuracy
  * Session and date alignment
  * Sensitivity to broker-time assumptions (scenarios A and B)

A provisional median position-error tolerance of 6 bars is used for research
only. It does NOT replace any official acceptance threshold.

Usage:
    $env:PATH = ".venv\\Scripts;$env:PATH"
    python scripts\\experimental_structural_alignment.py
"""

from __future__ import annotations

import csv
import glob
import json
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta, timezone
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
RAW_CSV = Path("data/market/raw/rates_US500_M5.csv")
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
CSV_START = date(2020, 7, 22)
CSV_END = date(2026, 10, 23)
RESEARCH_MEDIAN_TOLERANCE_BARS = 6  # research only, not an official threshold

SESSION_START_ET = {
    "pt_0630_1300": time(9, 30),  # 09:30-16:00 ET, 78 bars
    "et_style_0900_1500": time(9, 0),  # 09:00-15:00 ET, 60 bars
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
    """Server DST assumption: EU rules (last Sunday March -> last Sunday October)."""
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
    """Scenario A: server fixed UTC+2 all year."""
    return (utc_naive.replace(tzinfo=UTC) + timedelta(hours=2)).replace(tzinfo=None)


def utc_to_server_b(utc_naive: datetime, day: date) -> datetime:
    """Scenario B: server UTC+2 standard / UTC+3 daylight (EU DST rules)."""
    off = timedelta(hours=3) if is_eu_dst(day) else timedelta(hours=2)
    return (utc_naive.replace(tzinfo=UTC) + off).replace(tzinfo=None)


def et_to_server_a(et_naive: datetime, day: date) -> datetime:
    return utc_to_server_a(et_to_utc(et_naive, day))


def et_to_server_b(et_naive: datetime, day: date) -> datetime:
    return utc_to_server_b(et_to_utc(et_naive, day), day)


DEFAULT_STYLE = "pt_0630_1300"

CAUSE_BROKER_TIME = "A_broker_time_session_mapping"
CAUSE_AXIS_RESOLUTION = "B_horizontal_axis_resolution"
CAUSE_ANCHOR_INFO = "C_insufficient_s2_anchor_info"
CAUSE_DIRECTION = "D_direction_classification"
CAUSE_DATA_QUALITY = "E_data_quality_missing_bars"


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
    start = SESSION_START_ET.get(style, SESSION_START_ET[DEFAULT_STYLE])
    close = SESSION_CLOSE_ET.get(style, SESSION_CLOSE_ET[DEFAULT_STYLE])
    return (datetime.combine(day, start), datetime.combine(day, close))


def rth_bars_under_scenario(day_bars: list[Bar], day: date, style: str, to_server) -> list[Bar]:
    open_et, close_et = _session_bounds_et(day, style)
    open_server = to_server(open_et, day)
    close_server = to_server(close_et, day)
    session = [b for b in day_bars if open_server <= b.timestamp_server < close_server]
    session.sort(key=lambda b: b.timestamp_server)
    return session


def actual_high_low_indices(session: list[Bar]) -> tuple[int | None, int | None]:
    if not session:
        return None, None
    hi_idx = max(range(len(session)), key=lambda i: session[i].high)
    lo_idx = min(range(len(session)), key=lambda i: session[i].low)
    return hi_idx, lo_idx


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


@dataclass
class ChartResult:
    id: str
    date: date | None
    style: str | None
    n_bars_visible: int | None
    hi_hint: int | None
    lo_hint: int | None
    open_dir: str | None
    in_coverage: bool
    scenario_results: dict[str, dict] = field(default_factory=dict)
    exclusions: list[str] = field(default_factory=list)
    failure_cause: str | None = None
    failure_reason: str | None = None


def load_all_labels() -> list[ChartResult]:
    """Scan every label in artifacts/labels/ and build ChartResult inventory.

    Eligibility: label has at least one of hi/lo bar-index hints AND its
    date falls inside US500 CSV coverage.
    """
    results: list[ChartResult] = []
    for p in sorted(glob.glob("artifacts/labels/*.json")):
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        image_id = d.get("image_id")
        anchors = d.get("anchors") or {}
        hi = anchors.get("high_of_day_bar_index_hint")
        lo = anchors.get("low_of_day_bar_index_hint")
        n_bars = anchors.get("n_bars_visible")
        open_dir = anchors.get("open_dir_first_hour")
        label_date_raw = d.get("date")
        try:
            label_date = date.fromisoformat(label_date_raw) if label_date_raw else None
        except (ValueError, TypeError):
            label_date = None
        in_coverage = label_date is not None and CSV_START <= label_date <= CSV_END
        eligible = in_coverage and (hi is not None or lo is not None)
        cr = ChartResult(
            id=image_id,
            date=label_date,
            style=(d.get("axis") or {}).get("style") if d.get("axis") else None,
            n_bars_visible=n_bars,
            hi_hint=hi,
            lo_hint=lo,
            open_dir=open_dir,
            in_coverage=in_coverage,
        )
        if not eligible:
            reasons: list[str] = []
            if label_date is None:
                reasons.append("no_date")
            elif not in_coverage:
                reasons.append("date_outside_csv_coverage")
            if hi is None and lo is None:
                reasons.append("no_bar_index_hints")
            cr.exclusions = reasons
        results.append(cr)
    return results


def evaluate_chart(cr: ChartResult, bars_by_day: dict[date, list[Bar]]) -> dict[str, dict]:
    """Run both broker-time scenarios for one chart."""
    out: dict[str, dict] = {}
    day_bars = bars_by_day.get(cr.date, []) if cr.date else []
    for sname, to_server in (("A", et_to_server_a), ("B", et_to_server_b)):
        entry: dict = {"skipped": False}
        if not cr.in_coverage or not day_bars:
            entry["skipped"] = True
            entry["skip_reason"] = "no_csv_bars_for_day"
            out[sname] = entry
            continue
        style = cr.style or DEFAULT_STYLE
        session = rth_bars_under_scenario(day_bars, cr.date, style, to_server)
        if not session:
            entry["skipped"] = True
            entry["skip_reason"] = "empty_session_under_scenario"
            out[sname] = entry
            continue
        hi_a, lo_a = actual_high_low_indices(session)
        dir_act = first_hour_direction(session)
        hi_e = None if cr.hi_hint is None or hi_a is None else abs(cr.hi_hint - hi_a)
        lo_e = None if cr.lo_hint is None or lo_a is None else abs(cr.lo_hint - lo_a)
        dm = None if cr.open_dir is None else (cr.open_dir == dir_act)
        n_expected = cr.n_bars_visible if cr.n_bars_visible is not None else len(session)
        entry.update(
            {
                "n_bars": len(session),
                "n_bars_visible": cr.n_bars_visible,
                "hi_h": cr.hi_hint,
                "hi_a": hi_a,
                "hi_e": hi_e,
                "lo_h": cr.lo_hint,
                "lo_a": lo_a,
                "lo_e": lo_e,
                "dir_h": cr.open_dir,
                "dir_a": dir_act,
                "dir_match": dm,
                "bar_count_diff": len(session) - n_expected,
            }
        )
        out[sname] = entry
    return out


def classify_failure(cr: ChartResult) -> tuple[str | None, str | None]:
    """Classify the likely primary cause of failure for one chart.

    Returns (cause_code, reason_string). Returns (None, None) when the chart
    passes both horizontal alignment (median error <= research tolerance) and
    direction agreement under at least one scenario.
    """
    if not cr.in_coverage:
        return CAUSE_DATA_QUALITY, "No CSV bars for chart date (outside coverage or missing)."

    results = cr.scenario_results
    valid = {s: r for s, r in results.items() if not r.get("skipped")}
    if not valid:
        return CAUSE_BROKER_TIME, "Session empty under both broker-time scenarios."

    errs_by_scenario: dict[str, list[int]] = {}
    for sname, r in valid.items():
        e_list: list[int] = []
        if r.get("hi_e") is not None:
            e_list.append(r["hi_e"])
        if r.get("lo_e") is not None:
            e_list.append(r["lo_e"])
        errs_by_scenario[sname] = e_list

    best_med: int | None = None
    best_scenario: str | None = None
    for sname, e_list in errs_by_scenario.items():
        if e_list:
            m = median(e_list)
            if best_med is None or m < best_med:
                best_med = m
                best_scenario = sname

    dir_ag_by_scenario: dict[str, float | None] = {}
    for sname, r in valid.items():
        dm = r.get("dir_match")
        if dm is not None:
            dir_ag_by_scenario[sname] = 1.0 if dm else 0.0

    passes_horizontal = best_med is not None and best_med <= RESEARCH_MEDIAN_TOLERANCE_BARS
    passes_direction = any(v for v in dir_ag_by_scenario.values())

    if passes_horizontal and passes_direction:
        return None, None

    if best_med is not None and best_med > RESEARCH_MEDIAN_TOLERANCE_BARS:
        return CAUSE_AXIS_RESOLUTION, (
            f"Median |bar-index error| {best_med} > research tolerance "
            f"{RESEARCH_MEDIAN_TOLERANCE_BARS} (scenario {best_scenario})."
        )
    if not passes_direction and dir_ag_by_scenario:
        return CAUSE_DIRECTION, "First-hour direction mismatch under all evaluated scenarios."
    if any(
        r.get("bar_count_diff", 0) != 0 and abs(r.get("bar_count_diff", 0)) > 5
        for r in valid.values()
    ):
        return CAUSE_BROKER_TIME, (
            "Session bar count deviates materially from chart's n_bars_visible."
        )
    return CAUSE_DATA_QUALITY, (
        "No clear alignment/direction match; data quality or missing bars suspected."
    )


def summarize(results: list[ChartResult]) -> None:
    eligible = [c for c in results if not c.exclusions]
    print(f"Total labels scanned: {len(results)}")
    print(f"Eligible (hints + in coverage): {len(eligible)}")
    excluded = [c for c in results if c.exclusions]
    print(f"Excluded: {len(excluded)}")
    for c in excluded[:20]:
        print(f"  {c.id} ({c.date}): {', '.join(c.exclusions)}")
    if len(excluded) > 20:
        print(f"  ... and {len(excluded) - 20} more")

    for sname in ("A", "B"):
        valid = [c for c in eligible if not c.scenario_results.get(sname, {}).get("skipped", True)]
        n = len(valid)
        if n == 0:
            print(f"\n=== Scenario {sname}: no valid results ===")
            continue
        dir_matches = [
            c
            for c in valid
            if c.scenario_results[sname].get("dir_match") is not None
            and c.scenario_results[sname].get("dir_match")
        ]
        dir_total = [c for c in valid if c.scenario_results[sname].get("dir_match") is not None]
        dir_ag = len(dir_matches) / len(dir_total) if dir_total else 0.0
        errs: list[int] = []
        for c in valid:
            r = c.scenario_results[sname]
            if r.get("hi_e") is not None:
                errs.append(r["hi_e"])
            if r.get("lo_e") is not None:
                errs.append(r["lo_e"])
        med = median(errs) if errs else None
        print(f"\n=== Scenario {sname} ===")
        print(f"  Valid charts: {n}")
        print(f"  Direction agreement: {dir_ag:.1%} ({len(dir_matches)}/{len(dir_total)})")
        print(f"  Median |bar-index error|: {med}")
        ok = med is not None and med <= RESEARCH_MEDIAN_TOLERANCE_BARS
        print(
            f"  Research tolerance (<= {RESEARCH_MEDIAN_TOLERANCE_BARS} bars): "
            f"{'PASS' if ok else 'FAIL/NA'}"
        )

    print("\n--- Per-chart failure classification (best scenario) ---")
    cause_counts: dict[str, int] = {}
    passed = 0
    for c in eligible:
        cause, reason = classify_failure(c)
        if cause is None:
            passed += 1
        else:
            cause_counts[cause] = cause_counts.get(cause, 0) + 1
            print(f"  {c.id} ({c.date}): cause={cause} | {reason}")
    print(f"\nPassed (horizontal + direction): {passed}/{len(eligible)}")
    print("Failure cause distribution:")
    for cause, count in sorted(cause_counts.items()):
        print(f"  {cause}: {count}")

    print("\n--- Horizontal alignment vs direction agreement ---")
    both_pass = 0
    horizontal_only = 0
    direction_only = 0
    neither = 0
    for c in eligible:
        cause, _ = classify_failure(c)
        if cause is None:
            both_pass += 1
        elif cause == CAUSE_DIRECTION:
            horizontal_only += 1
        elif cause == CAUSE_AXIS_RESOLUTION:
            direction_only += 1
        else:
            neither += 1
    print(f"  Both pass:           {both_pass}")
    print(f"  Horizontal only:     {horizontal_only} (direction fails)")
    print(f"  Direction only:      {direction_only} (horizontal fails)")
    print(f"  Neither:             {neither}")


def write_report(results: list[ChartResult], out_path: Path) -> None:
    serializable: list[dict] = []
    for c in results:
        serializable.append(
            {
                "id": c.id,
                "date": c.date.isoformat() if c.date else None,
                "style": c.style,
                "n_bars_visible": c.n_bars_visible,
                "hi_hint": c.hi_hint,
                "lo_hint": c.lo_hint,
                "open_dir": c.open_dir,
                "in_coverage": c.in_coverage,
                "exclusions": c.exclusions,
                "scenario_results": c.scenario_results,
                "failure_cause": c.failure_cause,
                "failure_reason": c.failure_reason,
            }
        )
    report = {
        "track": "Experimental Structural Alignment",
        "note": "Research only. Does not modify official Similarity Gate thresholds.",
        "research_median_tolerance_bars": RESEARCH_MEDIAN_TOLERANCE_BARS,
        "csv_source": str(RAW_CSV),
        "csv_start": CSV_START.isoformat(),
        "csv_end": CSV_END.isoformat(),
        "total_labels_scanned": len(results),
        "eligible_count": sum(1 for c in results if not c.exclusions),
        "excluded_count": sum(1 for c in results if c.exclusions),
        "charts": serializable,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"\nReport written to {out_path}")


def main() -> None:
    bars = load_bars(RAW_CSV)
    bars_by_day = group_by_server_day(bars)
    print(f"Loaded {len(bars)} bars across {len(bars_by_day)} server days")

    results = load_all_labels()
    for c in results:
        c.scenario_results = evaluate_chart(c, bars_by_day)
        cause, reason = classify_failure(c)
        c.failure_cause = cause
        c.failure_reason = reason

    summarize(results)
    write_report(results, Path("artifacts/experimental_structural_alignment.json"))


if __name__ == "__main__":
    main()
