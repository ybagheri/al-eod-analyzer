"""Integration tests for S4.1 date alignment end-to-end pipeline.

The pipeline runs over the real ``artifacts/labels`` directory, which grows with
every labelling block. Assertions are therefore written as INVARIANTS (the
classification buckets must partition the scanned labels, overrides must cover
exactly the resolved ones) instead of pinned snapshot counts.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from brooks_lab.application.date_alignment import DateAligner, DateAlignerConfig
from brooks_lab.domain.session_calendar import SessionCalendar

REPO = Path(__file__).resolve().parents[2]
LABELS_DIR = REPO / "artifacts" / "labels"
ARTIFACTS_DIR = REPO / "artifacts"


def _aligner() -> DateAligner:
    return DateAligner(
        DateAlignerConfig(
            coverage_start=date(2020, 7, 22),
            coverage_end=date(2026, 10, 23),
            calendar=SessionCalendar(),
        )
    )


def _label_file_count() -> int:
    return len(list(LABELS_DIR.glob("*.json")))


def test_align_all_labels_end_to_end() -> None:
    """Every label file is classified into exactly one bucket."""
    result = _aligner().align_labels_dir(LABELS_DIR)

    counts = result.counts()
    assert counts["total"] == _label_file_count()
    buckets = (
        counts["resolved"]
        + counts["ambiguous"]
        + counts["invalid"]
        + counts["out_of_coverage"]
        + counts["missing"]
    )
    assert buckets == counts["total"]
    assert counts["total"] >= 263  # never fewer labels than the S5 block-2 baseline
    assert counts["invalid"] == 0

    # Ambiguous dates are the two weekend dates found in reconnaissance
    ambiguous_ids = {r.image_id for r in result.ambiguous}
    assert ambiguous_ids == {"74b07ffbe6c9", "eb744a59b92e"}

    # Out-of-coverage dates are all before market-data start
    for r in result.out_of_coverage:
        assert r.normalized < date(2020, 7, 22)  # type: ignore[operator]

    # Missing dates have no normalized value
    for r in result.missing:
        assert r.normalized is None
        assert r.original is None


def test_artifacts_written(tmp_path: Path) -> None:
    """write_inventory / write_overrides / write_review produce valid JSON."""
    result = _aligner().align_labels_dir(LABELS_DIR)

    DateAligner.write_inventory(result, tmp_path / "date_inventory.json")
    DateAligner.write_overrides(result, tmp_path / "date_overrides.json")
    DateAligner.write_review(result, tmp_path / "date_review.json")

    counts = result.counts()
    inventory = json.loads((tmp_path / "date_inventory.json").read_text(encoding="utf-8"))
    assert inventory["counts"]["total"] == counts["total"]
    assert len(inventory["results"]) == counts["total"]

    overrides = json.loads((tmp_path / "date_overrides.json").read_text(encoding="utf-8"))
    assert len(overrides) == counts["resolved"]  # one per resolved label

    review = json.loads((tmp_path / "date_review.json").read_text(encoding="utf-8"))
    assert review["checkpoint"] == "D"
    assert len(review["ambiguous"]) == counts["ambiguous"]
    assert len(review["missing"]) == counts["missing"]


def test_write_review_records_decisions(tmp_path: Path) -> None:
    """write_review records Checkpoint D decisions alongside ambiguous/missing items."""
    result = _aligner().align_labels_dir(LABELS_DIR)

    decisions = {"74b07ffbe6c9": "non_attachable", "eb744a59b92e": "non_attachable"}
    DateAligner.write_review(result, tmp_path / "date_review.json", decisions=decisions)

    review = json.loads((tmp_path / "date_review.json").read_text(encoding="utf-8"))
    assert review["checkpoint"] == "D"
    assert len(review["ambiguous"]) == 2
    for item in review["ambiguous"]:
        assert item["decision"] == "non_attachable"
        assert item["image_id"] in {"74b07ffbe6c9", "eb744a59b92e"}

    # Missing items should have no decision (pending)
    for item in review["missing"]:
        assert item.get("decision") == "pending" or item.get("decision") is None


def test_overrides_exclude_non_attachable(tmp_path: Path) -> None:
    """date_overrides.json must not contain non_attachable ambiguous dates."""
    result = _aligner().align_labels_dir(LABELS_DIR)

    DateAligner.write_overrides(result, tmp_path / "date_overrides.json")

    overrides = json.loads((tmp_path / "date_overrides.json").read_text(encoding="utf-8"))
    assert "74b07ffbe6c9" not in overrides
    assert "eb744a59b92e" not in overrides
    assert len(overrides) == result.counts()["resolved"]
