"""S4.1 CLI: align label dates to market-data coverage and calendar.

Usage:
    python scripts/date_align.py [--labels-dir artifacts/labels]
        [--out artifacts] [--decisions artifacts/date_decisions.json]

Produces:
    artifacts/date_inventory.json   - full normalization inventory
    artifacts/date_overrides.json   - resolved image_id -> date mapping
    artifacts/date_review.json      - Checkpoint D items (ambiguous/missing) with decisions
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from brooks_lab.application.date_alignment import DateAligner, DateAlignerConfig
from brooks_lab.domain.session_calendar import SessionCalendar

REPO = Path(__file__).resolve().parents[1]

# Market-data coverage from S3 / ADR-014: US500 M5 CSV spans
# 2020-07-22 .. 2026-10-23 (server days).
COVERAGE_START = date(2020, 7, 22)
COVERAGE_END = date(2026, 10, 23)


def load_calendar() -> SessionCalendar:
    """Load the US cash-session calendar from config/calendar_us.yaml."""
    import yaml

    path = REPO / "config" / "calendar_us.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    holidays_full = {date.fromisoformat(d) for d in raw.get("holidays_full", [])}
    holidays_half = {date.fromisoformat(d) for d in raw.get("holidays_half", [])}
    return SessionCalendar(holidays_full=holidays_full, holidays_half=holidays_half)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="S4.1 date alignment for labels")
    parser.add_argument(
        "--labels-dir",
        default=str(REPO / "artifacts" / "labels"),
        help="Directory containing label JSON files",
    )
    parser.add_argument(
        "--out",
        default=str(REPO / "artifacts"),
        help="Output directory for artifacts",
    )
    parser.add_argument(
        "--decisions",
        default=None,
        help="JSON file mapping image_id -> Checkpoint D decision (e.g. non_attachable)",
    )
    parser.add_argument(
        "--date-overrides",
        default=None,
        help="JSON file mapping image_id -> human-confirmed override date (ISO format). "
        "Applied in DateAligner.align_one() without mutating label files.",
    )
    args = parser.parse_args(argv)

    labels_dir = Path(args.labels_dir)
    out_dir = Path(args.out)

    if not labels_dir.is_dir():
        print(f"labels dir not found: {labels_dir}", file=sys.stderr)
        return 1

    calendar = load_calendar()
    # Load optional human-confirmed date overrides (Option A, CHECKPOINT_E1 آ§8.5)
    date_overrides: dict[str, str] = {}
    if args.date_overrides:
        overrides_path = Path(args.date_overrides)
        if overrides_path.is_file():
            raw_overrides = json.loads(overrides_path.read_text(encoding="utf-8"))
            # Support both flat {image_id: date} and nested {"overrides": {...}} formats
            date_overrides = (
                raw_overrides.get("overrides", raw_overrides)
                if isinstance(raw_overrides, dict)
                else raw_overrides
            )
        else:
            print(f"date-overrides file not found: {overrides_path}", file=sys.stderr)
            return 1
    config = DateAlignerConfig(
        coverage_start=COVERAGE_START,
        coverage_end=COVERAGE_END,
        calendar=calendar,
        calendar_source="config/calendar_us.yaml",
        date_overrides=date_overrides,
    )
    aligner = DateAligner(config)

    result = aligner.align_labels_dir(labels_dir)

    # Load Checkpoint D decisions if provided
    decisions: dict[str, str] = {}
    if args.decisions:
        decisions_path = Path(args.decisions)
        if decisions_path.is_file():
            raw = json.loads(decisions_path.read_text(encoding="utf-8"))
            # Support both flat {image_id: decision} and nested {"decisions": {...}} formats
            decisions = raw.get("decisions", raw) if isinstance(raw, dict) else {}
        else:
            print(f"decisions file not found: {decisions_path}", file=sys.stderr)
            return 1

    # Write artifacts
    aligner.write_inventory(result, out_dir / "date_inventory.json")
    aligner.write_overrides(result, out_dir / "date_overrides.json")
    aligner.write_review(result, out_dir / "date_review.json", decisions=decisions)

    counts = result.counts()
    print("S4.1 date alignment complete")
    print(f"  total labels:        {counts['total']}")
    print(f"  resolved:            {counts['resolved']}")
    print(f"  ambiguous:           {counts['ambiguous']}  (Checkpoint D)")
    print(f"  invalid:             {counts['invalid']}")
    print(f"  out of coverage:     {counts['out_of_coverage']}")
    print(f"  missing date:        {counts['missing']}")
    print(f"  needs review:        {counts['needs_review']}")
    print(f"  coverage window:     {COVERAGE_START} .. {COVERAGE_END}")
    print()
    print(f"  inventory  -> {out_dir / 'date_inventory.json'}")
    print(f"  overrides  -> {out_dir / 'date_overrides.json'}")
    print(f"  review     -> {out_dir / 'date_review.json'}")

    if result.ambiguous:
        print()
        print("CHECKPOINT D ambiguous dates:")
        for r in result.ambiguous:
            decision = decisions.get(r.image_id, "pending")
            print(f"  {r.image_id}: {r.original} -> decision={decision}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
