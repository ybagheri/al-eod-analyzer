"""Scan all label files to understand the date landscape (S4.1 reconnaissance)."""

from __future__ import annotations

import json
from collections import Counter
from datetime import date
from pathlib import Path

LABELS_DIR = Path("e:/al-eod-analyzer/artifacts/labels")
MARKET_START = date(2020, 7, 22)
MARKET_END = date(2026, 10, 23)


def main() -> None:
    total = 0
    with_dates = 0
    missing = 0
    invalid = 0
    weekend = 0
    out_of_coverage = 0
    dated: list[tuple[str, str, date]] = []
    missing_dates: list[str] = []
    weekend_dates: list[tuple[str, str]] = []
    out_of_coverage_dates: list[tuple[str, str]] = []

    for f in sorted(LABELS_DIR.glob("*.json")):
        total += 1
        try:
            payload = json.loads(f.read_text(encoding="utf-8"))
        except Exception as exc:
            print(f"PARSE ERROR {f.name}: {exc}")
            invalid += 1
            continue
        dt = payload.get("date")
        if dt is None:
            missing += 1
            missing_dates.append(f.stem)
            continue
        try:
            parsed = date.fromisoformat(str(dt))
        except ValueError:
            invalid += 1
            print(f"INVALID DATE {f.name}: {dt!r}")
            continue
        with_dates += 1
        dated.append((f.stem, str(dt), parsed))
        if parsed.isoweekday() >= 6:
            weekend += 1
            weekend_dates.append((f.stem, str(dt)))
        if parsed < MARKET_START or parsed > MARKET_END:
            out_of_coverage += 1
            out_of_coverage_dates.append((f.stem, str(dt)))

    print(f"Total labels: {total}")
    print(f"With dates: {with_dates}")
    print(f"Missing dates: {missing}")
    print(f"Invalid dates: {invalid}")
    print(f"Weekend dates: {weekend}")
    print(f"Out of market coverage: {out_of_coverage}")
    print(f"Unique dates: {len(set(d[1] for d in dated))}")
    if dated:
        print(f"Date range: {min(d[2] for d in dated)} to {max(d[2] for d in dated)}")

    print("\n--- MISSING DATES ---")
    for img in missing_dates:
        print(f"  {img}")

    print("\n--- WEEKEND DATES ---")
    for img, dt in weekend_dates:
        print(f"  {img}: {dt}")

    print("\n--- OUT OF COVERAGE DATES ---")
    for img, dt in out_of_coverage_dates:
        print(f"  {img}: {dt}")

    print("\n--- SAMPLE DATED LABELS (first 25) ---")
    for img, dt, wd in dated[:25]:
        print(f"  {img}: {dt} (weekday={wd.isoweekday()})")

    # Duplicate dates across labels
    counts = Counter(d[1] for d in dated)
    dupes = [(dt, c) for dt, c in counts.items() if c > 1]
    print(f"\nDates shared by multiple labels: {len(dupes)}")
    for dt, c in sorted(dupes)[:20]:
        print(f"  {dt}: {c} labels")


if __name__ == "__main__":
    main()
