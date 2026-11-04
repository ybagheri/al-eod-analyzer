"""S4.3 CLI: Label-to-bar attachment for US500.

Usage:
    python scripts/attach_labels.py [--labels-dir artifacts/labels]
        [--inventory artifacts/date_inventory.json]
        [--raw-dir data/market/raw] [--out artifacts]

Produces:
    artifacts/label_attachment.json   - attachment report (attached / candidate / unresolved)

Raw CSV files are never modified.  Only the 226 resolved labels from S4.1
enter the attachment workflow.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from brooks_lab.application.label_attachment import (
    LabelAttacher,
    write_attachment_report,
)
from brooks_lab.domain.date_alignment import DateClassification
from brooks_lab.domain.session_calendar import SessionCalendar
from brooks_lab.infrastructure.market_bars import CsvMarketBarsRepository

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
    parser = argparse.ArgumentParser(description="S4.3 label-to-bar attachment")
    parser.add_argument(
        "--labels-dir",
        default=str(REPO / "artifacts" / "labels"),
        help="Directory containing label JSON files",
    )
    parser.add_argument(
        "--inventory",
        default=str(REPO / "artifacts" / "date_inventory.json"),
        help="S4.1 date alignment inventory",
    )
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

    labels_dir = Path(args.labels_dir)
    inventory_path = Path(args.inventory)
    raw_dir = Path(args.raw_dir)
    out_dir = Path(args.out)

    if not labels_dir.is_dir():
        print(f"labels dir not found: {labels_dir}", file=sys.stderr)
        return 1
    if not inventory_path.is_file():
        print(f"inventory not found: {inventory_path}", file=sys.stderr)
        return 1
    if not raw_dir.is_dir():
        print(f"raw dir not found: {raw_dir}", file=sys.stderr)
        return 1

    # Load S4.1 inventory and extract resolved results.
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    resolved_results: list = []
    for item in inventory.get("results", []):
        if item.get("classification") == DateClassification.RESOLVED.value:
            resolved_results.append(item)

    # Build NormalizedDate-like objects from inventory records.
    from brooks_lab.domain.date_alignment import NormalizationStep, NormalizedDate

    normalized_dates: list = []
    for item in resolved_results:
        provenance = tuple(
            NormalizationStep(step=s["step"], detail=s["detail"], ok=s["ok"])
            for s in item.get("provenance", [])
        )
        nd = NormalizedDate(
            image_id=item["image_id"],
            original=item.get("original_date"),
            normalized=date.fromisoformat(item["normalized_date"]),
            classification=DateClassification.RESOLVED,
            provenance=provenance,
            session=item.get("session"),
            coverage_start=date.fromisoformat(item["coverage_start"]),
            coverage_end=date.fromisoformat(item["coverage_end"]),
        )
        normalized_dates.append(nd)

    print(f"Eligible resolved labels: {len(normalized_dates)}")

    # Set up market data repository (S4.2 derived, read-only).
    calendar = load_calendar()
    repository = CsvMarketBarsRepository(raw_dir)
    attacher = LabelAttacher(calendar, repository)

    results = attacher.attach_labels_dir(labels_dir, normalized_dates)

    summary = LabelAttacher.summarize(results)
    print("Attachment summary:")
    print(f"  total eligible: {summary['total_eligible']}")
    print(f"  attached:       {summary['attached']}")
    print(f"  candidate:      {summary['candidate']}")
    print(f"  unresolved:     {summary['unresolved']}")
    for reason, count in summary["unresolved_by_reason"].items():
        print(f"    unresolved ({reason}): {count}")

    out_path = out_dir / "label_attachment.json"
    write_attachment_report(results, out_path)
    print(f"  report -> {out_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
