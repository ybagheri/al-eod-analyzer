"""S4.2 CLI: Market data sanity and deduplication for US500 M5.

Usage:
    python scripts/market_sanity.py [--raw-dir data/market/raw] [--out artifacts]

Produces:
    artifacts/data_sanity.json     - per-symbol sanity report
    artifacts/duplicate_audit.json - auditable dedup record

Raw CSV files are never modified.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from brooks_lab.domain.session_calendar import SessionCalendar
from brooks_lab.infrastructure.market_dedup import MarketDataSanity

REPO = Path(__file__).resolve().parents[1]

COVERAGE_START = date(2020, 7, 22)
COVERAGE_END = date(2026, 10, 23)


def load_calendar() -> SessionCalendar:
    import yaml

    path = REPO / "config" / "calendar_us.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    holidays_full = {date.fromisoformat(d) for d in raw.get("holidays_full", [])}
    holidays_half = {date.fromisoformat(d) for d in raw.get("holidays_half", [])}
    return SessionCalendar(holidays_full=holidays_full, holidays_half=holidays_half)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="S4.2 market data sanity")
    parser.add_argument(
        "--raw-dir",
        default=str(REPO / "data" / "market" / "raw"),
        help="Directory containing raw rates CSVs",
    )
    parser.add_argument(
        "--out",
        default=str(REPO / "artifacts"),
        help="Output directory for artifacts",
    )
    args = parser.parse_args(argv)

    raw_dir = Path(args.raw_dir)
    out_dir = Path(args.out)

    if not raw_dir.is_dir():
        print(f"raw dir not found: {raw_dir}", file=sys.stderr)
        return 1

    calendar = load_calendar()
    sanity = MarketDataSanity(raw_dir, calendar)

    symbols = ["US500"]  # S4 scope: US500 only
    all_reports = []

    for symbol in symbols:
        report = sanity.validate_symbol(symbol)
        all_reports.append(report)

        sanity.write_report(report, out_dir / f"data_sanity_{symbol}.json")
        sanity.write_duplicate_audit(report, out_dir / f"duplicate_audit_{symbol}.json")

        print(f"S4.2 market data sanity: {symbol}")
        print(f"  raw rows:           {report.raw_n_rows}")
        print(f"  deduped rows:       {report.deduped_n_rows}")
        print(f"  duplicates removed: {report.n_duplicates_removed}")
        print(f"  conflicting kept:   {report.n_conflicting_kept}")
        print(f"  complete sessions:  {report.n_complete_sessions}  (not_authoritative)")
        print(f"  missing bars:       {report.n_missing_bars}")
        print(f"  holidays:           {report.n_holidays}")
        print(f"  half days:          {report.n_half_days}")
        print(f"  missing weekdays:   {len(report.missing_weekdays)}")
        print(f"  session validation authoritative: {report.session_validation_authoritative}")
        print(f"  session validation reason:        {report.session_validation_reason}")
        print("  S3 coverage reference:            1,209 complete US500 sessions")
        print("  (artifacts/coverage.json, not reproduced by S4.2)")
        print(f"  raw preserved:      {report.raw_preserved}")
        print(f"  first ts:           {report.first_ts}")
        print(f"  last ts:            {report.last_ts}")
        print(f"  gaps > 3 days:      {len(report.gaps_over_3_days)}")
        print(f"  sanity   -> {out_dir / f'data_sanity_{symbol}.json'}")
        print(f"  duplicate audit -> {out_dir / f'duplicate_audit_{symbol}.json'}")
        print()

        for dup in report.duplicates:
            disposition = "REMOVED (identical)" if dup.is_identical else "KEPT (conflicting)"
            print(
                f"  DUP line {dup.line_number}: {dup.timestamp_server} "
                f"-> {disposition} (kept line {dup.kept_line})"
            )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
