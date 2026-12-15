"""Unit tests for src/brooks_lab/application/date_alignment.py (S4.1)."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import date
from types import SimpleNamespace

import pytest

from brooks_lab.application.date_alignment import DateAligner, DateAlignerConfig
from brooks_lab.domain.date_alignment import (
    DateAlignmentResult,
    DateClassification,
    NormalizedDate,
)
from brooks_lab.domain.session_calendar import SessionCalendar


def make_calendar() -> SessionCalendar:
    return SessionCalendar(
        holidays_full={date(2026, 1, 1), date(2026, 11, 26)},
        holidays_half={date(2026, 11, 27)},
    )


def make_label(date_value: object, image_id: str = "img") -> SimpleNamespace:
    return SimpleNamespace(image_id=image_id, date=date_value)


def test_normalized_date_is_frozen() -> None:
    n = NormalizedDate(
        image_id="img",
        original="2025-01-01",
        normalized=date(2025, 1, 1),
        classification=DateClassification.RESOLVED,
        provenance=(),
        coverage_start=date(2020, 1, 1),
        coverage_end=date(2026, 12, 31),
    )
    with pytest.raises(FrozenInstanceError):
        n.classification = DateClassification.INVALID  # type: ignore[misc]


def test_normalized_date_to_dict_serializes_date_original() -> None:
    n = NormalizedDate(
        image_id="img",
        original=date(2025, 1, 1),
        normalized=date(2025, 1, 1),
        classification=DateClassification.RESOLVED,
        provenance=(),
        coverage_start=date(2020, 1, 1),
        coverage_end=date(2026, 12, 31),
    )
    d = n.to_dict()
    assert d["original_date"] == "2025-01-01"
    assert d["normalized_date"] == "2025-01-01"
    assert d["classification"] == "resolved"
    assert d["needs_review"] is False


def test_normalized_date_needs_review_ambiguous() -> None:
    n = NormalizedDate(
        image_id="img",
        original=date(2026, 3, 22),
        normalized=date(2026, 3, 22),
        classification=DateClassification.AMBIGUOUS,
        provenance=(),
        coverage_start=date(2020, 1, 1),
        coverage_end=date(2026, 12, 31),
    )
    assert n.needs_review is True


def test_normalized_date_needs_review_missing_false() -> None:
    n = NormalizedDate(
        image_id="img",
        original=None,
        normalized=None,
        classification=DateClassification.MISSING,
        provenance=(),
        coverage_start=date(2020, 1, 1),
        coverage_end=date(2026, 12, 31),
    )
    assert n.needs_review is False


def test_aligner_resolves_weekday_in_coverage() -> None:
    cal = make_calendar()
    aligner = DateAligner(
        DateAlignerConfig(
            coverage_start=date(2020, 7, 22),
            coverage_end=date(2026, 10, 23),
            calendar=cal,
        )
    )
    # 2025-09-24 is a Wednesday
    result = aligner.align_one(make_label(date(2025, 9, 24)))
    assert result.classification == DateClassification.RESOLVED
    assert result.session == "regular"
    assert result.normalized == date(2025, 9, 24)
    assert result.original == date(2025, 9, 24)
    assert all(s.ok for s in result.provenance)


def test_aligner_flags_weekend_as_ambiguous() -> None:
    cal = make_calendar()
    aligner = DateAligner(
        DateAlignerConfig(
            coverage_start=date(2020, 7, 22),
            coverage_end=date(2026, 10, 23),
            calendar=cal,
        )
    )
    # 2026-03-22 is a Sunday
    result = aligner.align_one(make_label(date(2026, 3, 22)))
    assert result.classification == DateClassification.AMBIGUOUS
    assert result.normalized == date(2026, 3, 22)
    assert result.session is None
    assert not result.provenance[-1].ok
    assert result.provenance[-1].step == "trading_day"
    assert result.needs_review is True


def test_aligner_flags_out_of_coverage() -> None:
    cal = make_calendar()
    aligner = DateAligner(
        DateAlignerConfig(
            coverage_start=date(2020, 7, 22),
            coverage_end=date(2026, 10, 23),
            calendar=cal,
        )
    )
    result = aligner.align_one(make_label(date(2019, 6, 19)))
    assert result.classification == DateClassification.OUT_OF_COVERAGE
    assert result.normalized == date(2019, 6, 19)
    assert not result.provenance[-1].ok
    assert result.provenance[-1].step == "coverage"


def test_aligner_flags_missing_date() -> None:
    cal = make_calendar()
    aligner = DateAligner(
        DateAlignerConfig(
            coverage_start=date(2020, 7, 22),
            coverage_end=date(2026, 10, 23),
            calendar=cal,
        )
    )
    result = aligner.align_one(make_label(None))
    assert result.classification == DateClassification.MISSING
    assert result.normalized is None
    assert result.original is None
    assert not result.provenance[-1].ok


def test_aligner_flags_invalid_string_date() -> None:
    cal = make_calendar()
    aligner = DateAligner(
        DateAlignerConfig(
            coverage_start=date(2020, 7, 22),
            coverage_end=date(2026, 10, 23),
            calendar=cal,
        )
    )
    result = aligner.align_one(make_label("not-a-date"))
    assert result.classification == DateClassification.INVALID
    assert result.normalized is None
    assert result.original == "not-a-date"


def test_aligner_preserves_original_value() -> None:
    cal = make_calendar()
    aligner = DateAligner(
        DateAlignerConfig(
            coverage_start=date(2020, 7, 22),
            coverage_end=date(2026, 10, 23),
            calendar=cal,
        )
    )
    result = aligner.align_one(make_label("2025-09-24"))
    assert result.original == "2025-09-24"
    assert result.normalized == date(2025, 9, 24)


def test_result_counts() -> None:
    results = (
        NormalizedDate(
            image_id="a",
            original=date(2025, 1, 1),
            normalized=date(2025, 1, 1),
            classification=DateClassification.RESOLVED,
            provenance=(),
            coverage_start=date(2020, 1, 1),
            coverage_end=date(2026, 12, 31),
        ),
        NormalizedDate(
            image_id="b",
            original=date(2026, 3, 22),
            normalized=date(2026, 3, 22),
            classification=DateClassification.AMBIGUOUS,
            provenance=(),
            coverage_start=date(2020, 1, 1),
            coverage_end=date(2026, 12, 31),
        ),
        NormalizedDate(
            image_id="c",
            original=None,
            normalized=None,
            classification=DateClassification.MISSING,
            provenance=(),
            coverage_start=date(2020, 1, 1),
            coverage_end=date(2026, 12, 31),
        ),
    )
    result = DateAlignmentResult(
        results=results,
        coverage_start=date(2020, 1, 1),
        coverage_end=date(2026, 12, 31),
        calendar_source="test",
    )
    counts = result.counts()
    assert counts["total"] == 3
    assert counts["resolved"] == 1
    assert counts["ambiguous"] == 1
    assert counts["missing"] == 1
    assert counts["invalid"] == 0
    assert counts["out_of_coverage"] == 0
    assert counts["needs_review"] == 1


# Test F: Date override for 181fcdcbaae8 -> 2026-07-06


def test_date_override_resolves_to_confirmed_date() -> None:
    """Test F: 181fcdcbaae8 resolves to 2026-07-06 via human override.

    The label's own date field (2026-07-02) is preserved as `original`.
    The override date (2026-07-06) becomes `normalized`. A provenance step
    records the human_override. No label file is mutated.
    """
    cal = SessionCalendar(
        holidays_full={date(2026, 1, 1), date(2026, 11, 26)},
        holidays_half={date(2026, 11, 27)},
    )
    aligner = DateAligner(
        DateAlignerConfig(
            coverage_start=date(2020, 7, 22),
            coverage_end=date(2026, 10, 23),
            calendar=cal,
            date_overrides={"181fcdcbaae8": "2026-07-06"},
        )
    )

    label = SimpleNamespace(image_id="181fcdcbaae8", date=date(2026, 7, 2))
    result = aligner.align_one(label)

    # Label's original date is preserved untouched
    assert result.original == date(2026, 7, 2)
    # Normalized date is the human-confirmed override
    assert result.normalized == date(2026, 7, 6)
    assert result.classification == DateClassification.RESOLVED
    assert result.session == "regular"

    # Provenance records the human override
    override_steps = [s for s in result.provenance if s.step == "human_override"]
    assert len(override_steps) == 1
    assert override_steps[0].ok is True
    assert "181fcdcbaae8: 2026-07-02 -> 2026-07-06" in override_steps[0].detail

    # Label file is not mutated: original still has the pre-override value
    assert label.date == date(2026, 7, 2)
