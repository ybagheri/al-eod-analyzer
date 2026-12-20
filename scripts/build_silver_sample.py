"""S5.1 CLI: build the deterministic Silver-Dev sample.

Usage:
    python scripts/build_silver_sample.py [--target 300] [--seed 20261220]

Inputs (read-only):
    artifacts/manifest_batch1.json
    artifacts/title_map_batch1.json
    artifacts/labels/
    artifacts/sample_gold_test.json   (frozen Gold-Test ids + coverage window)
    artifacts/bronze_sanity.json      (unresolved bronze flags to exclude)
    config/default.yaml               (splits.test_start_date)
    config/calendar_us.yaml

Outputs:
    artifacts/sample_silver_dev.json  (deterministic sample + metadata + SHA)
    artifacts/samples/silver-dev.json (CLI index for brooks extract-batch)

Rules (plan S5.1, Case A): older covered charts only (canonical date before
splits.test_start_date), excluding Gold-Test ids and Gold-Test date groups,
scope_ok=false labels, unresolved bronze-flagged charts, and existing labels
with an unresolved date conflict or needs_review=true.  Existing valid older
labels are locked into the sample and counted toward family quotas; remaining
slots are filled deterministically by seeded SHA-256 rank.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from brooks_lab.application.extraction import resolve_manifest_dates
from brooks_lab.application.silver_sample import (
    SampleCandidate,
    allocate_family_quotas,
    block_bounds,
    block_for_date,
    canonical_sha256,
    family_for,
    order_candidates,
    select_candidates,
)
from brooks_lab.domain.imaging import Manifest
from brooks_lab.domain.session_calendar import SessionCalendar

REPO = Path(__file__).resolve().parents[1]
DEFAULT_SEED = "20261220"
DEFAULT_TARGET = 300


def load_calendar(path: Path) -> SessionCalendar:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    holidays_full = {date.fromisoformat(d) for d in raw.get("holidays_full", [])}
    holidays_half = {date.fromisoformat(d) for d in raw.get("holidays_half", [])}
    return SessionCalendar(holidays_full=holidays_full, holidays_half=holidays_half)


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_existing_labels(labels_dir: Path) -> dict[str, dict[str, Any]]:
    labels: dict[str, dict[str, Any]] = {}
    for path in sorted(labels_dir.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError(f"label file is not a JSON object: {path.name}")
        labels[path.stem] = payload
    return labels


def load_title_day_types(path: Path) -> dict[str, str | None]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    day_types: dict[str, str | None] = {}
    for record in payload.get("records", []):
        image_id = str(record["image_id"])
        day_type = record.get("day_type")
        value = str(day_type) if day_type is not None else None
        if image_id not in day_types or (day_types[image_id] is None and value is not None):
            day_types[image_id] = value
    return day_types


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="S5.1 build Silver-Dev sample")
    parser.add_argument(
        "--manifest",
        default=str(REPO / "artifacts" / "manifest_batch1.json"),
        help="batch-1 manifest",
    )
    parser.add_argument(
        "--title-map",
        default=str(REPO / "artifacts" / "title_map_batch1.json"),
        help="batch-1 title map (day_type source)",
    )
    parser.add_argument(
        "--labels-dir",
        default=str(REPO / "artifacts" / "labels"),
        help="existing labels directory",
    )
    parser.add_argument(
        "--gold-sample",
        default=str(REPO / "artifacts" / "sample_gold_test.json"),
        help="frozen Gold-Test sample (ids + coverage window)",
    )
    parser.add_argument(
        "--bronze",
        default=str(REPO / "artifacts" / "bronze_sanity.json"),
        help="bronze sanity report (unresolved flags to exclude)",
    )
    parser.add_argument(
        "--config",
        default=str(REPO / "config" / "default.yaml"),
        help="config containing splits.test_start_date",
    )
    parser.add_argument(
        "--calendar",
        default=str(REPO / "config" / "calendar_us.yaml"),
        help="US session calendar",
    )
    parser.add_argument(
        "--out",
        default=str(REPO / "artifacts" / "sample_silver_dev.json"),
        help="output Silver-Dev sample path",
    )
    parser.add_argument(
        "--index-out",
        default=str(REPO / "artifacts" / "samples" / "silver-dev.json"),
        help="output CLI index path",
    )
    parser.add_argument(
        "--target",
        type=int,
        default=DEFAULT_TARGET,
        help="target sample size (Case A: up to 300 older covered charts)",
    )
    parser.add_argument(
        "--seed",
        default=DEFAULT_SEED,
        help="deterministic selection seed",
    )
    args = parser.parse_args(argv)

    input_paths = {
        "manifest": Path(args.manifest),
        "title_map": Path(args.title_map),
        "labels_dir": Path(args.labels_dir),
        "gold_sample": Path(args.gold_sample),
        "bronze": Path(args.bronze),
        "config": Path(args.config),
        "calendar": Path(args.calendar),
    }
    for label, path in input_paths.items():
        if not path.exists():
            print(f"{label} not found: {path}", file=sys.stderr)
            return 1

    config_raw = yaml.safe_load(input_paths["config"].read_text(encoding="utf-8")) or {}
    splits = config_raw.get("splits", {}) if isinstance(config_raw, dict) else {}
    if "test_start_date" not in splits:
        print("config/default.yaml missing splits.test_start_date", file=sys.stderr)
        return 1
    test_start = date.fromisoformat(str(splits["test_start_date"]))

    gold_sample = json.loads(input_paths["gold_sample"].read_text(encoding="utf-8"))
    gold_items = list(gold_sample.get("items", []))
    gold_ids = {str(item["image_id"]) for item in gold_items}
    try:
        gold_start = date.fromisoformat(str(gold_sample["date_range"]["start"]))
        coverage_start = date.fromisoformat(str(gold_sample["coverage_window"]["start"]))
        coverage_end = date.fromisoformat(str(gold_sample["coverage_window"]["end"]))
    except (KeyError, TypeError, ValueError) as exc:
        print(f"gold sample missing required metadata: {exc}", file=sys.stderr)
        return 1
    if gold_start != test_start:
        print(
            "splits.test_start_date "
            f"({test_start.isoformat()}) != frozen gold sample start ({gold_start.isoformat()})",
            file=sys.stderr,
        )
        return 1

    calendar = load_calendar(input_paths["calendar"])
    manifest = Manifest.model_validate(
        json.loads(input_paths["manifest"].read_text(encoding="utf-8"))
    )
    canonical_dates, ties, _warnings = resolve_manifest_dates(list(manifest.records), calendar)
    records_by_id: dict[str, list[Any]] = defaultdict(list)
    for record in manifest.records:
        records_by_id[record.image_id].append(record)

    def filename_for(image_id: str) -> str | None:
        records = records_by_id.get(image_id, [])
        if not records:
            return None
        canonical = canonical_dates.get(image_id)
        for record in records:
            if record.date == canonical:
                return str(record.filename)
        return str(records[0].filename)

    title_day_types = load_title_day_types(input_paths["title_map"])
    labels = load_existing_labels(input_paths["labels_dir"])
    bronze = json.loads(input_paths["bronze"].read_text(encoding="utf-8"))
    if bronze.get("comparison_status") != "not_comparable":
        print(
            "bronze report is missing comparison_status=not_comparable (ADR-015)",
            file=sys.stderr,
        )
        return 1
    unresolved_bronze = {
        str(flag["image_id"])
        for flag in bronze.get("flags", [])
        if flag.get("review_status", "unresolved") == "unresolved"
    }

    gold_dates = {
        canonical_dates[image_id]
        for image_id in gold_ids
        if canonical_dates.get(image_id) is not None
    }
    covered_ids = sorted(
        image_id
        for image_id, day in canonical_dates.items()
        if day is not None and coverage_start <= day <= coverage_end
    )
    dev_window_ids = sorted(
        image_id
        for image_id in covered_ids
        if image_id not in gold_ids
        and canonical_dates[image_id] is not None
        and canonical_dates[image_id] < test_start  # type: ignore[operator]
    )

    exclusion_counts: Counter[str] = Counter()
    exclusion_ids: dict[str, list[str]] = defaultdict(list)
    eligible_ids: list[str] = []
    for image_id in dev_window_ids:
        day = canonical_dates[image_id]
        assert day is not None
        label = labels.get(image_id)
        reason: str | None = None
        if day in gold_dates:
            reason = "gold_test_date_group"
        elif label is not None and str(label.get("date")) != day.isoformat():
            reason = "existing_label_date_conflict"
        elif label is not None and label.get("scope_ok") is False:
            reason = "scope_ok_false"
        elif label is not None and label.get("needs_review") is True:
            reason = "existing_label_needs_review"
        elif image_id in unresolved_bronze:
            reason = "bronze_flagged_unresolved"
        if reason is None:
            eligible_ids.append(image_id)
        else:
            exclusion_counts[reason] += 1
            exclusion_ids[reason].append(image_id)

    candidates: list[SampleCandidate] = []
    for image_id in eligible_ids:
        day = canonical_dates[image_id]
        assert day is not None
        filename = filename_for(image_id)
        if filename is None:
            print(f"manifest has no filename for {image_id}", file=sys.stderr)
            return 1
        candidates.append(
            SampleCandidate(
                image_id=image_id,
                date=day,
                day_type=title_day_types.get(image_id),
                filename=filename,
                existing_label=image_id in labels,
            )
        )

    eligible_counts = Counter(family_for(c.day_type) for c in candidates)
    existing_counts = Counter(family_for(c.day_type) for c in candidates if c.existing_label)
    quotas = allocate_family_quotas(eligible_counts, existing_counts, args.target)
    selected = order_candidates(select_candidates(candidates, quotas, args.seed), args.seed)
    existing_selected = sum(1 for c in selected if c.existing_label)
    if existing_selected != sum(existing_counts.values()):
        print("existing valid labels were not all selected", file=sys.stderr)
        return 1

    items: list[dict[str, Any]] = []
    block_counts: dict[int, dict[str, int]] = defaultdict(
        lambda: {"n_charts": 0, "n_existing": 0, "n_new": 0}
    )
    for candidate in selected:
        block_index = block_for_date(candidate.date, test_start)
        block_id = f"B{block_index:02d}"
        items.append(
            {
                "block_id": block_id,
                "date": candidate.date.isoformat(),
                "day_type": candidate.day_type,
                "existing_label": candidate.existing_label,
                "family": family_for(candidate.day_type),
                "filename": candidate.filename,
                "image_id": candidate.image_id,
            }
        )
        stats = block_counts[block_index]
        stats["n_charts"] += 1
        if candidate.existing_label:
            stats["n_existing"] += 1
        else:
            stats["n_new"] += 1

    blocks: list[dict[str, Any]] = []
    for block_index in sorted(block_counts):
        start, end = block_bounds(test_start, block_index)
        stats = block_counts[block_index]
        blocks.append(
            {
                "block_id": f"B{block_index:02d}",
                "start": start.isoformat(),
                "end": end.isoformat(),
                "n_charts": stats["n_charts"],
                "n_existing": stats["n_existing"],
                "n_new": stats["n_new"],
            }
        )

    day_type_breakdown = Counter(
        item["day_type"] if item["day_type"] is not None else "unmapped" for item in items
    )
    family_breakdown = Counter(item["family"] for item in items)
    quotas_meta = {
        family: {
            "eligible": eligible_counts.get(family, 0),
            "existing": existing_counts.get(family, 0),
            "quota": quota,
            "new_selected": quota - existing_counts.get(family, 0),
        }
        for family, quota in sorted(quotas.items())
    }
    selected_dates = [item["date"] for item in items]
    payload: dict[str, Any] = {
        "schema_version": 1,
        "tier": "silver-dev",
        "frozen": False,
        "selection_method": "family_stratified_seeded_rank",
        "stratification": "day_type_family",
        "seed": args.seed,
        "target_n": args.target,
        "n_charts": len(items),
        "n_dates": len(set(selected_dates)),
        "shortfall": max(0, args.target - len(items)),
        "existing_labels_in_sample": existing_selected,
        "new_charts_in_sample": len(items) - existing_selected,
        "test_start_date": test_start.isoformat(),
        "coverage_window": {
            "start": coverage_start.isoformat(),
            "end": coverage_end.isoformat(),
        },
        "date_range": {
            "start": min(selected_dates) if selected_dates else None,
            "end": max(selected_dates) if selected_dates else None,
        },
        "block_rule": (
            "3-calendar-month blocks anchored at splits.test_start_date, newest block "
            "first (B01 = newest dev block); items are ordered newest-first"
        ),
        "blocks": blocks,
        "day_type_breakdown": {key: day_type_breakdown[key] for key in sorted(day_type_breakdown)},
        "family_breakdown": {key: family_breakdown[key] for key in sorted(family_breakdown)},
        "quotas": quotas_meta,
        "exclusions": {
            "covered_charts_total": len(covered_ids),
            "gold_test_members_excluded": len(gold_ids & set(covered_ids)),
            "gold_test_dates": sorted(day.isoformat() for day in gold_dates),
            "dev_window_charts_total": len(dev_window_ids),
            "eligible_charts_total": len(eligible_ids),
            "counts": {key: exclusion_counts[key] for key in sorted(exclusion_counts)},
            "image_ids": {key: sorted(exclusion_ids[key]) for key in sorted(exclusion_ids)},
        },
        "provenance": {
            "case": "A (N_cov=1209 >= 400; Silver-Dev up to 300 older covered charts)",
            "source": (
                "artifacts/manifest_batch1.json + artifacts/title_map_batch1.json + "
                "artifacts/labels"
            ),
            "gold_sample": "artifacts/sample_gold_test.json",
            "bronze_report": "artifacts/bronze_sanity.json",
            "bronze_report_sha256": file_sha256(input_paths["bronze"]),
            "date_resolution": "resolve_manifest_dates (option (a), 2026-12-19)",
            "coverage_source": "artifacts/coverage.json (n_cov=1209, US500 DST-aware)",
            "coverage_definition": (
                "covered = canonical manifest date inside coverage_window; bronze flags "
                "are contextual not_comparable checks under ADR-015"
            ),
            "family_map": (
                "config/taxonomy.yaml v1.3 day_type -> 10 families (same as gold sample); "
                "unknown/None -> unmapped/other"
            ),
            "rank_method": (
                "ascending lowercase hex of SHA-256(f'{seed}|{image_id}') among unlabeled "
                "candidates per family"
            ),
            "quota_method": (
                "family quotas proportional to eligible older covered population, "
                "existing valid labels locked as floor, Hamilton largest remainder, "
                "family-name tie-break"
            ),
            "sha256_method": (
                "SHA-256 of canonical JSON (sorted keys, 2-space indent, UTF-8, LF, "
                "excluding sha256 field)"
            ),
            "two_valid_day_ties": len(ties),
            "exclusion_rules": (
                "exclude Gold-Test ids, Gold-Test canonical date groups, scope_ok=false, "
                "existing label date conflict, existing label needs_review=true, "
                "unresolved bronze flags (plan S5.1)"
            ),
        },
        "items": items,
    }
    payload["sha256"] = canonical_sha256(payload)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(
        (json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    )

    index_payload = {
        "description": (
            f"Index view over the Silver-Dev sample ({len(items)} image_ids, "
            "newest-first). Not a modification of the frozen Gold-Test sample."
        ),
        "items": [
            {
                "date": item["date"],
                "day_type": item["day_type"],
                "filename": item["filename"],
                "image_id": item["image_id"],
            }
            for item in items
        ],
        "n_items": len(items),
        "schema_version": 1,
        "source": "artifacts/sample_silver_dev.json",
        "tier": "silver-dev",
    }
    index_path = Path(args.index_out)
    index_path.parent.mkdir(parents=True, exist_ok=True)
    index_path.write_bytes(
        (json.dumps(index_payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode(
            "utf-8"
        )
    )

    print("S5.1 Silver-Dev sample built")
    print(f"  covered charts:        {len(covered_ids)}")
    print(f"  gold-test excluded:    {len(gold_ids & set(covered_ids))} ids")
    print(f"  dev window charts:     {len(dev_window_ids)}")
    print("  exclusions:")
    for reason in sorted(exclusion_counts):
        print(f"    {reason}: {exclusion_counts[reason]}")
    print(f"  eligible pool:         {len(eligible_ids)}")
    print(
        f"  selected:              {len(items)} "
        f"({existing_selected} existing, {len(items) - existing_selected} new)"
    )
    print(
        f"  date range:            {payload['date_range']['start']} .. "
        f"{payload['date_range']['end']}"
    )
    print(f"  blocks:                {len(blocks)}")
    for block in blocks:
        print(
            f"    {block['block_id']} {block['start']}..{block['end']}: "
            f"{block['n_charts']} ({block['n_existing']} existing, {block['n_new']} new)"
        )
    print("  families:")
    for family, meta in quotas_meta.items():
        print(
            f"    {family}: eligible={meta['eligible']} existing={meta['existing']} "
            f"quota={meta['quota']} new={meta['new_selected']}"
        )
    print(f"  sha256:                {payload['sha256']}")
    print(f"  sample -> {out_path}")
    print(f"  index  -> {index_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
