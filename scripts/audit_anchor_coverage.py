"""Anchor Coverage Audit (S3, Phase 5b, Task 1).

Inspects all 244 S2 labels in artifacts/labels/ and categorizes them by
bar-index hint availability and US500 M5 CSV coverage.

Provenance categories for missing/invalid hints:
  A. Never annotated            -> key absent or null in anchors
  B. Lost in extraction/convert -> key present but null after schema migrate
  C. Present elsewhere          -> hint recoverable from another artifact
  D. Not recoverable            -> no existing artifact carries the value

This script does NOT invent or infer ground-truth anchors.
"""

from __future__ import annotations

import glob
import json
from collections import Counter
from datetime import date
from pathlib import Path

LABELS_DIR = Path("artifacts/labels")
CSV_START = date(2020, 7, 22)
CSV_END = date(2026, 10, 23)


def _parse_label_date(raw) -> date | None:
    if raw is None:
        return None
    try:
        return date.fromisoformat(str(raw))
    except (ValueError, TypeError):
        return None


def _in_coverage(d: date | None) -> bool:
    return d is not None and CSV_START <= d <= CSV_END


def _hint_status(value, key_present: bool) -> str:
    if key_present and value is not None:
        return "present"
    if key_present and value is None:
        return "key_present_null"
    return "key_absent"


def _overall_category(hi_status, lo_status, hi_key_present, lo_key_present, in_cov):
    if not in_cov:
        return "outside_coverage"
    if hi_status == "present" or lo_status == "present":
        if hi_status == "present" and lo_status == "present":
            return "both_hints"
        return "one_hint"
    if not hi_key_present and not lo_key_present:
        return "neither_key_never_annotated"
    if hi_key_present and lo_key_present:
        return "both_keys_null_lost"
    return "one_key_null_lost"


def audit() -> list[dict]:
    results: list[dict] = []
    for p in sorted(glob.glob(str(LABELS_DIR / "*.json"))):
        path = Path(p)
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        image_id = d.get("image_id")
        anchors = d.get("anchors") or {}
        label_date = _parse_label_date(d.get("date"))
        in_cov = _in_coverage(label_date)

        hi = anchors.get("high_of_day_bar_index_hint")
        lo = anchors.get("low_of_day_bar_index_hint")
        hi_key_present = "high_of_day_bar_index_hint" in anchors
        lo_key_present = "low_of_day_bar_index_hint" in anchors
        hi_status = _hint_status(hi, hi_key_present)
        lo_status = _hint_status(lo, lo_key_present)

        results.append(
            {
                "file": path.name,
                "image_id": image_id,
                "date": label_date.isoformat() if label_date else None,
                "in_coverage": in_cov,
                "axis_style": (d.get("axis") or {}).get("style"),
                "hi_hint": hi,
                "lo_hint": lo,
                "hi_key_present": hi_key_present,
                "lo_key_present": lo_key_present,
                "hi_status": hi_status,
                "lo_status": lo_status,
                "n_bars_visible": anchors.get("n_bars_visible"),
                "open_dir_first_hour": anchors.get("open_dir_first_hour"),
                "extraction_meta": d.get("extraction_meta") or {},
                "category": _overall_category(
                    hi_status, lo_status, hi_key_present, lo_key_present, in_cov
                ),
            }
        )
    return results


def summarize(rows: list[dict]) -> None:
    cats = Counter(r["category"] for r in rows)
    print(f"Total labels: {len(rows)}")
    print()
    for cat, count in sorted(cats.items(), key=lambda kv: (-kv[1], kv[0])):
        print(f"{cat}: {count}")
    print()

    print("--- Labels with both hints (eligible) ---")
    both = [r for r in rows if r["category"] == "both_hints"]
    for r in both:
        print(
            f"  {r['image_id']} {r['date']} hi={r['hi_hint']} lo={r['lo_hint']} "
            f"n={r['n_bars_visible']} dir={r['open_dir_first_hour']} style={r['axis_style']}"
        )
    print(f"Count: {len(both)}")
    print()

    print("--- Labels with exactly one hint ---")
    one = [r for r in rows if r["category"] == "one_hint"]
    for r in one:
        print(
            f"  {r['image_id']} {r['date']} hi={r['hi_hint']} lo={r['lo_hint']} "
            f"hi_key={r['hi_key_present']} lo_key={r['lo_key_present']} "
            f"n={r['n_bars_visible']} style={r['axis_style']}"
        )
    print(f"Count: {len(one)}")
    print()

    print("--- Labels outside coverage ---")
    out = [r for r in rows if r["category"] == "outside_coverage"]
    for r in out:
        print(f"  {r['image_id']} date={r['date']} style={r['axis_style']}")
    print(f"Count: {len(out)}")
    print()

    print("--- Labels with neither key ever annotated ---")
    never = [r for r in rows if r["category"] == "neither_key_never_annotated"]
    for r in never[:30]:
        print(f"  {r['image_id']} {r['date']} style={r['axis_style']}")
    print(f"Count: {len(never)} (showing first 30)")
    print()

    print("--- Labels with key present but null (lost in extract/convert) ---")
    lost = [r for r in rows if r["category"] in ("both_keys_null_lost", "one_key_null_lost")]
    for r in lost[:30]:
        print(
            f"  {r['image_id']} {r['date']} hi_key={r['hi_key_present']} "
            f"lo_key={r['lo_key_present']} style={r['axis_style']}"
        )
    print(f"Count: {len(lost)} (showing first 30)")
    print()

    print("--- extraction_meta sample for never-annotated labels ---")
    for r in never[:5]:
        print(f"  {r['image_id']}: {r['extraction_meta']}")


def main() -> None:
    rows = audit()
    summarize(rows)


if __name__ == "__main__":
    main()
