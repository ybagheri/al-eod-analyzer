"""S4.3/S5 CLI: bronze sanity check against real US500 M5 bars.

Usage:
    python scripts/bronze_sanity.py [--raw-dir data/market/raw]
        [--manifest artifacts/manifest_batch1.json]
        [--title-map artifacts/title_map_batch1.json]
        [--config config/default.yaml] [--calendar config/calendar_us.yaml]
        [--out artifacts/bronze_sanity.json]

Produces:
    artifacts/bronze_sanity.json - mismatch rates by day type + flags

Rules (plan S4.3): open-to-close direction, first-hour direction, range vs
ATR14, trend-ness (fraction of bars closing in trend direction) and pullback
depth.  ADR-015: the CSV is the US500 CFD, not the charted ES futures
contract; every comparison is `not_comparable` and contextual only.  Flags are
unresolved sanity notes and never reject or correct chart-derived labels.
Raw CSV files are never modified and raw OHLC prices are never written.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from brooks_lab.application.bronze_sanity import BronzeThresholds, build_bronze_report
from brooks_lab.application.extraction import resolve_manifest_dates
from brooks_lab.application.label_attachment import LabelAttacher
from brooks_lab.domain.imaging import Manifest
from brooks_lab.domain.session_calendar import SessionCalendar
from brooks_lab.infrastructure.market_bars import CsvMarketBarsRepository

REPO = Path(__file__).resolve().parents[1]

# Market-data coverage from S3 / ADR-014: US500 M5 CSV spans
# 2020-07-22 .. 2026-10-23 (server days); matches the frozen gold sample window.
DEFAULT_COVERAGE_START = date(2020, 7, 22)
DEFAULT_COVERAGE_END = date(2026, 10, 23)


def load_calendar(path: Path) -> SessionCalendar:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    holidays_full = {date.fromisoformat(d) for d in raw.get("holidays_full", [])}
    holidays_half = {date.fromisoformat(d) for d in raw.get("holidays_half", [])}
    return SessionCalendar(holidays_full=holidays_full, holidays_half=holidays_half)


def load_thresholds(path: Path) -> BronzeThresholds:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    section = raw.get("bronze", {}) if isinstance(raw, dict) else {}
    defaults = BronzeThresholds()
    return BronzeThresholds(
        atr_period=int(section.get("atr_period", defaults.atr_period)),
        first_hour_bars=int(section.get("first_hour_bars", defaults.first_hour_bars)),
        range_to_atr_high=float(section.get("range_to_atr_high", defaults.range_to_atr_high)),
        range_to_atr_low=float(section.get("range_to_atr_low", defaults.range_to_atr_low)),
        min_trend_fraction=float(section.get("min_trend_fraction", defaults.min_trend_fraction)),
        max_pullback_depth=float(section.get("max_pullback_depth", defaults.max_pullback_depth)),
    )


def load_day_types(path: Path) -> dict[str, str | None]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    day_types: dict[str, str | None] = {}
    for record in payload.get("records", []):
        image_id = str(record["image_id"])
        day_type = record.get("day_type")
        if image_id not in day_types or day_types[image_id] is None:
            day_types[image_id] = str(day_type) if day_type is not None else None
    return day_types


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="S4.3/S5 bronze sanity check")
    parser.add_argument(
        "--manifest",
        default=str(REPO / "artifacts" / "manifest_batch1.json"),
        help="batch-1 ingestion manifest",
    )
    parser.add_argument(
        "--title-map",
        default=str(REPO / "artifacts" / "title_map_batch1.json"),
        help="batch-1 title-map (day_type source)",
    )
    parser.add_argument(
        "--raw-dir",
        default=str(REPO / "data" / "market" / "raw"),
        help="directory containing rates_<SYMBOL>_M5.csv",
    )
    parser.add_argument(
        "--config",
        default=str(REPO / "config" / "default.yaml"),
        help="config with bronze thresholds",
    )
    parser.add_argument(
        "--calendar",
        default=str(REPO / "config" / "calendar_us.yaml"),
        help="US session calendar",
    )
    parser.add_argument(
        "--coverage-start",
        default=DEFAULT_COVERAGE_START.isoformat(),
        help="coverage window start (inclusive)",
    )
    parser.add_argument(
        "--coverage-end",
        default=DEFAULT_COVERAGE_END.isoformat(),
        help="coverage window end (inclusive)",
    )
    parser.add_argument(
        "--out",
        default=str(REPO / "artifacts" / "bronze_sanity.json"),
        help="output report path",
    )
    args = parser.parse_args(argv)

    raw_dir = Path(args.raw_dir)
    out_path = Path(args.out)
    if not raw_dir.is_dir():
        print(f"raw dir not found: {raw_dir}", file=sys.stderr)
        return 1
    for path_str, label in (
        (args.manifest, "manifest"),
        (args.title_map, "title-map"),
        (args.config, "config"),
        (args.calendar, "calendar"),
    ):
        if not Path(path_str).is_file():
            print(f"{label} not found: {path_str}", file=sys.stderr)
            return 1

    calendar = load_calendar(Path(args.calendar))
    thresholds = load_thresholds(Path(args.config))
    manifest = Manifest.model_validate(json.loads(Path(args.manifest).read_text(encoding="utf-8")))
    canonical_dates, _ties, _warnings = resolve_manifest_dates(list(manifest.records), calendar)
    day_types = load_day_types(Path(args.title_map))

    repository = CsvMarketBarsRepository(raw_dir)
    attacher = LabelAttacher(calendar, repository)
    bars_by_date = attacher.rth_bars_by_et_date()

    report = build_bronze_report(
        canonical_dates=canonical_dates,
        day_types=day_types,
        bars_by_date=bars_by_date,
        calendar=calendar,
        thresholds=thresholds,
        coverage_start=date.fromisoformat(args.coverage_start),
        coverage_end=date.fromisoformat(args.coverage_end),
    )
    payload: dict[str, Any] = {
        "schema_version": 1,
        "method_version": "bronze-v1",
        "symbol": "US500",
        "broker_rule": "server = ET + 7 h (config/broker_time.yaml; ADR-014/016)",
        "sources": {
            "manifest": "artifacts/manifest_batch1.json",
            "title_map": "artifacts/title_map_batch1.json",
            "market_data": "data/market/raw/rates_US500_M5.csv",
            "calendar": "config/calendar_us.yaml",
            "thresholds": "config/default.yaml (bronze section)",
            "date_resolution": "resolve_manifest_dates (option (a), 2026-12-19)",
        },
        **report,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(
        (json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    )

    summary = report["summary"]
    print("S4.3/S5 bronze sanity complete")
    print(f"  comparison_status:      {report['comparison_status']} (ADR-015)")
    print(f"  covered dated charts:   {summary['n_charts']}")
    print(f"  complete sessions:      {summary['n_complete_sessions']}")
    print(f"  incomplete sessions:    {summary['n_incomplete_sessions']}")
    print(f"  flagged (unresolved):   {summary['n_flagged']}")
    print(f"    data quality:         {summary['n_flagged_data_quality']}")
    print(f"    contradictions:       {summary['n_flagged_contradiction']}")
    print(f"  unflagged:              {summary['n_unflagged']}")
    print("  flag reasons:")
    for reason, count in summary["flag_reason_counts"].items():
        print(f"    {reason}: {count}")
    print(f"  report -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
