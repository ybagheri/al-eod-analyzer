"""Domain models for S4.1 date alignment and label-to-bar date resolution.

A ``NormalizedDate`` is the result of applying the documented date
normalization rules to a label's ``date`` field.  Original values are always
preserved and every normalization step is recorded in ``provenance`` so the
classification is fully auditable.

Classification outcomes:

* ``RESOLVED``   - valid weekday trading-day date inside market coverage
* ``AMBIGUOUS``  - valid date but not a trading day (weekend/holiday); needs
                   Checkpoint D user decision before attachment
* ``INVALID``    - unparseable or non-calendar date
* ``OUT_OF_COVERAGE`` - valid date but outside the broker market-data window
* ``MISSING``    - label carries no date at all
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum


class DateClassification(StrEnum):
    RESOLVED = "resolved"
    AMBIGUOUS = "ambiguous"
    INVALID = "invalid"
    OUT_OF_COVERAGE = "out_of_coverage"
    MISSING = "missing"


@dataclass(frozen=True, slots=True)
class NormalizationStep:
    """One recorded step in the normalization provenance chain."""

    step: str
    detail: str
    ok: bool


@dataclass(frozen=True, slots=True)
class NormalizedDate:
    """Result of normalizing one label's date field.

    ``original`` is the raw value exactly as stored in the label (may be a
    string, ``None``, or any JSON type).  ``normalized`` is the parsed
    ``date`` when parsing succeeded, otherwise ``None``.
    """

    image_id: str
    original: object
    normalized: date | None
    classification: DateClassification
    provenance: tuple[NormalizationStep, ...]
    session: str | None = None  # resolved trading session when classification is RESOLVED
    coverage_start: date | None = None
    coverage_end: date | None = None

    @property
    def is_resolved(self) -> bool:
        return self.classification == DateClassification.RESOLVED

    @property
    def needs_review(self) -> bool:
        return self.classification in {
            DateClassification.AMBIGUOUS,
            DateClassification.INVALID,
        }

    def to_dict(self) -> dict[str, object]:
        original: object = self.original
        if isinstance(original, date):
            original = original.isoformat()
        return {
            "image_id": self.image_id,
            "original_date": original,
            "normalized_date": self.normalized.isoformat() if self.normalized else None,
            "classification": self.classification.value,
            "session": self.session,
            "coverage_start": self.coverage_start.isoformat() if self.coverage_start else None,
            "coverage_end": self.coverage_end.isoformat() if self.coverage_end else None,
            "provenance": [
                {"step": s.step, "detail": s.detail, "ok": s.ok} for s in self.provenance
            ],
            "needs_review": self.needs_review,
        }


@dataclass(frozen=True, slots=True)
class DateAlignmentResult:
    """Outcome of aligning all labels to dates."""

    results: tuple[NormalizedDate, ...]
    coverage_start: date
    coverage_end: date
    calendar_source: str

    @property
    def resolved(self) -> tuple[NormalizedDate, ...]:
        return tuple(r for r in self.results if r.is_resolved)

    @property
    def ambiguous(self) -> tuple[NormalizedDate, ...]:
        return tuple(r for r in self.results if r.classification == DateClassification.AMBIGUOUS)

    @property
    def invalid(self) -> tuple[NormalizedDate, ...]:
        return tuple(r for r in self.results if r.classification == DateClassification.INVALID)

    @property
    def out_of_coverage(self) -> tuple[NormalizedDate, ...]:
        return tuple(
            r for r in self.results if r.classification == DateClassification.OUT_OF_COVERAGE
        )

    @property
    def missing(self) -> tuple[NormalizedDate, ...]:
        return tuple(r for r in self.results if r.classification == DateClassification.MISSING)

    @property
    def needs_review(self) -> tuple[NormalizedDate, ...]:
        return tuple(r for r in self.results if r.needs_review)

    def counts(self) -> dict[str, int]:
        return {
            "total": len(self.results),
            "resolved": len(self.resolved),
            "ambiguous": len(self.ambiguous),
            "invalid": len(self.invalid),
            "out_of_coverage": len(self.out_of_coverage),
            "missing": len(self.missing),
            "needs_review": len(self.needs_review),
        }

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": 1,
            "coverage_start": self.coverage_start.isoformat(),
            "coverage_end": self.coverage_end.isoformat(),
            "calendar_source": self.calendar_source,
            "counts": self.counts(),
            "results": [r.to_dict() for r in self.results],
        }
