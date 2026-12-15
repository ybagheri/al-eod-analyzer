"""Application layer: S4.1 date alignment for chart labels.

Normalizes the ``date`` field of every stored label against the documented
S4.1 rules:

1. Parse ISO 8601 (``YYYY-MM-DD``); preserve the original value verbatim.
2. Validate calendar validity.
3. Classify weekend / holiday dates as AMBIGUOUS (Checkpoint D).
4. Classify dates outside the broker market-data window as OUT_OF_COVERAGE.
5. Record full normalization provenance on every result.

Never guesses ambiguous dates -- ambiguous records are surfaced for
Checkpoint D user decision and left untouched in the label files.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from brooks_lab.domain.date_alignment import (
    DateAlignmentResult,
    DateClassification,
    NormalizationStep,
    NormalizedDate,
)
from brooks_lab.domain.session_calendar import SessionCalendar
from brooks_lab.infrastructure.label_store import load_labels_dir

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class DateAlignerConfig:
    coverage_start: date
    coverage_end: date
    calendar: SessionCalendar
    calendar_source: str = "config/calendar_us.yaml"
    date_overrides: dict[str, str] = field(default_factory=dict)


class DateAligner:
    """Aligns label dates to the market-data coverage window and calendar."""

    def __init__(self, config: DateAlignerConfig) -> None:
        self.config = config

    # -- public API -------------------------------------------------------

    def align_labels_dir(self, labels_dir: Path) -> DateAlignmentResult:
        """Normalize every label in ``labels_dir`` and return the full result."""
        labels = load_labels_dir(labels_dir)
        results: list[NormalizedDate] = []
        for label in labels:
            results.append(self.align_one(label))
        return DateAlignmentResult(
            results=tuple(results),
            coverage_start=self.config.coverage_start,
            coverage_end=self.config.coverage_end,
            calendar_source=self.config.calendar_source,
        )

    def align_one(self, label: Any) -> NormalizedDate:
        """Normalize the date field of a single loaded ``DayLabel``.

        The original date value is always preserved; provenance records every
        validation step.  Ambiguous dates are never guessed.
        """
        image_id = str(getattr(label, "image_id", ""))
        raw_date = getattr(label, "date", None)
        provenance: list[NormalizationStep] = []

        # Step 1: presence
        if raw_date is None:
            provenance.append(
                NormalizationStep(
                    step="presence",
                    detail="label has no date field",
                    ok=False,
                )
            )
            return NormalizedDate(
                image_id=image_id,
                original=None,
                normalized=None,
                classification=DateClassification.MISSING,
                provenance=tuple(provenance),
                coverage_start=self.config.coverage_start,
                coverage_end=self.config.coverage_end,
            )

        original = raw_date
        provenance.append(
            NormalizationStep(
                step="presence",
                detail=f"date field present: {raw_date!r}",
                ok=True,
            )
        )

        # Step 2: parse ISO 8601 (or accept already-parsed date objects)
        parsed: date | None = None
        if isinstance(raw_date, date):
            parsed = raw_date
            provenance.append(
                NormalizationStep(
                    step="parse",
                    detail=f"date already parsed: {raw_date.isoformat()}",
                    ok=True,
                )
            )
        elif isinstance(raw_date, str):
            try:
                parsed = date.fromisoformat(raw_date)
                provenance.append(
                    NormalizationStep(
                        step="parse",
                        detail=f"parsed ISO date {raw_date}",
                        ok=True,
                    )
                )
            except ValueError:
                provenance.append(
                    NormalizationStep(
                        step="parse",
                        detail=f"unparseable date string: {raw_date!r}",
                        ok=False,
                    )
                )
                return NormalizedDate(
                    image_id=image_id,
                    original=original,
                    normalized=None,
                    classification=DateClassification.INVALID,
                    provenance=tuple(provenance),
                    coverage_start=self.config.coverage_start,
                    coverage_end=self.config.coverage_end,
                )
        else:
            provenance.append(
                NormalizationStep(
                    step="parse",
                    detail=f"date is not a string or date: {type(raw_date).__name__}",
                    ok=False,
                )
            )
            return NormalizedDate(
                image_id=image_id,
                original=original,
                normalized=None,
                classification=DateClassification.INVALID,
                provenance=tuple(provenance),
                coverage_start=self.config.coverage_start,
                coverage_end=self.config.coverage_end,
            )

        # Step 3: coverage window
        cov_start = self.config.coverage_start
        cov_end = self.config.coverage_end
        if parsed < cov_start or parsed > cov_end:
            provenance.append(
                NormalizationStep(
                    step="coverage",
                    detail=f"{parsed.isoformat()} outside coverage "
                    f"{cov_start.isoformat()}..{cov_end.isoformat()}",
                    ok=False,
                )
            )
            return NormalizedDate(
                image_id=image_id,
                original=original,
                normalized=parsed,
                classification=DateClassification.OUT_OF_COVERAGE,
                provenance=tuple(provenance),
                coverage_start=cov_start,
                coverage_end=cov_end,
            )

        provenance.append(
            NormalizationStep(
                step="coverage",
                detail=f"{parsed.isoformat()} inside coverage window",
                ok=True,
            )
        )

        # Step 4: trading day (weekend/holiday check)
        kind = self.config.calendar.session_kind(parsed)
        if kind == "closed":
            provenance.append(
                NormalizationStep(
                    step="trading_day",
                    detail=f"{parsed.isoformat()} is {kind} (weekend/holiday)",
                    ok=False,
                )
            )
            return NormalizedDate(
                image_id=image_id,
                original=original,
                normalized=parsed,
                classification=DateClassification.AMBIGUOUS,
                provenance=tuple(provenance),
                coverage_start=cov_start,
                coverage_end=cov_end,
            )

        provenance.append(
            NormalizationStep(
                step="trading_day",
                detail=f"{parsed.isoformat()} is {kind} trading session",
                ok=True,
            )
        )

        # Step 5: human-confirmed date override (Option A, CHECKPOINT_E1 آ§8.5)
        override_date_str = self.config.date_overrides.get(image_id)
        if override_date_str is not None:
            try:
                override_date = date.fromisoformat(override_date_str)
            except ValueError:
                provenance.append(
                    NormalizationStep(
                        step="human_override",
                        detail=(
                            f"{image_id}: override date "
                            f"{override_date_str!r} is not a valid ISO date"
                        ),
                        ok=False,
                    )
                )
                return NormalizedDate(
                    image_id=image_id,
                    original=original,
                    normalized=None,
                    classification=DateClassification.INVALID,
                    provenance=tuple(provenance),
                    coverage_start=cov_start,
                    coverage_end=cov_end,
                )
            provenance.append(
                NormalizationStep(
                    step="human_override",
                    detail=f"{image_id}: {original} -> {override_date.isoformat()}",
                    ok=True,
                )
            )
            if override_date < cov_start or override_date > cov_end:
                provenance.append(
                    NormalizationStep(
                        step="coverage",
                        detail=f"{override_date.isoformat()} outside coverage window",
                        ok=False,
                    )
                )
                return NormalizedDate(
                    image_id=image_id,
                    original=original,
                    normalized=override_date,
                    classification=DateClassification.OUT_OF_COVERAGE,
                    provenance=tuple(provenance),
                    coverage_start=cov_start,
                    coverage_end=cov_end,
                )
            override_kind = self.config.calendar.session_kind(override_date)
            if override_kind == "closed":
                provenance.append(
                    NormalizationStep(
                        step="trading_day",
                        detail=f"{override_date.isoformat()} is {override_kind} (weekend/holiday)",
                        ok=False,
                    )
                )
                return NormalizedDate(
                    image_id=image_id,
                    original=original,
                    normalized=override_date,
                    classification=DateClassification.AMBIGUOUS,
                    provenance=tuple(provenance),
                    coverage_start=cov_start,
                    coverage_end=cov_end,
                )
            parsed = override_date
            kind = override_kind

        return NormalizedDate(
            image_id=image_id,
            original=original,
            normalized=parsed,
            classification=DateClassification.RESOLVED,
            provenance=tuple(provenance),
            session=kind,
            coverage_start=cov_start,
            coverage_end=cov_end,
        )

    # -- artifact writers --------------------------------------------------

    @staticmethod
    def write_inventory(result: DateAlignmentResult, out_path: Path) -> None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(result.to_dict(), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    @staticmethod
    def write_overrides(result: DateAlignmentResult, out_path: Path) -> None:
        """Write date_overrides.json: resolved dates mapped to normalized dates.

        Format: image_id -> normalized date (ISO).  This file is the append-only
        record of applied date overrides; Checkpoint D decisions populate it
        later.  Never renames files, never mutates labels.
        """
        overrides: dict[str, str] = {}
        for r in result.resolved:
            overrides[r.image_id] = r.normalized.isoformat()  # type: ignore[union-attr]
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(overrides, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    @staticmethod
    def write_review(
        result: DateAlignmentResult,
        out_path: Path,
        decisions: dict[str, str] | None = None,
    ) -> None:
        """Write date_review.json: items needing Checkpoint D user decision.

        ``decisions`` maps ``image_id`` -> decision string (e.g.
        ``"non_attachable"``).  Decisions are recorded alongside each item so
        the review artifact remains auditable even after a user decides.
        """
        decisions = decisions or {}
        ambiguous_items = []
        for r in result.ambiguous:
            item = r.to_dict()
            item["decision"] = decisions.get(r.image_id, "pending")
            ambiguous_items.append(item)
        missing_items = []
        for r in result.missing:
            item = r.to_dict()
            item["decision"] = decisions.get(r.image_id, "pending")
            missing_items.append(item)
        review: dict[str, object] = {
            "schema_version": 1,
            "checkpoint": "D",
            "note": "Ambiguous and missing dates require user decision before attachment. "
            "Do not guess; record the decision here.  Never create an artificial "
            "date override mapping for a non_attachable decision.",
            "ambiguous": ambiguous_items,
            "missing": missing_items,
        }
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(review, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
