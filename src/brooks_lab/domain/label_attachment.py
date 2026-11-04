"""Domain models for S4.3 label-to-bar attachment.

A ``LabelAttachmentResult`` records whether one resolved label was attached
to actual market bars, remained a candidate needing further validation, or
was left unresolved with an explicit reason.  No timestamps, bar indices,
OHLC values, or chart anchors are ever invented -- every attachment is
derived from real S3/S4 artifacts only.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum


class AttachmentStatus(StrEnum):
    """Outcome of attempting to attach one label to market bars."""

    ATTACHED = "attached"  # sufficient evidence, attached to real bars
    CANDIDATE = "candidate"  # partial evidence, needs further validation
    UNRESOLVED = "unresolved"  # insufficient evidence, not attached


class UnresolvedReason(StrEnum):
    """Why a label could not be attached."""

    NO_MARKET_DATA = "no_market_data"  # no bars for the resolved ET session date
    NO_EVENT_TIME = "no_event_time"  # no start/end time and no usable bar_index_hint
    TIME_OUTSIDE_SESSION = "time_outside_session"  # event time falls outside the ET session
    HINT_OUT_OF_RANGE = "hint_out_of_range"  # bar_index_hint outside valid session range
    HINT_TIME_MISMATCH = "hint_time_mismatch"  # bar_index_hint conflicts with event time
    NO_RESOLVED_DATE = "no_resolved_date"  # label date not resolved (ineligible)


class BarRef(dict[str, object]):
    """Reference to one real market bar that a label event maps to.

    All fields come from the actual CSV row / session calendar -- nothing
    is fabricated.
    """

    def __init__(
        self,
        bar_index_et: int,
        timestamp_server: datetime,
        timestamp_et: datetime,
        open: float,
        high: float,
        low: float,
        close: float,
    ) -> None:
        super().__init__(
            {
                "bar_index_et": bar_index_et,
                "timestamp_server": timestamp_server.isoformat(sep=" "),
                "timestamp_et": timestamp_et.isoformat(sep=" "),
                "open": open,
                "high": high,
                "low": low,
                "close": close,
            }
        )


class EventAttachment(dict[str, object]):
    """Attachment result for one event within a label."""

    def __init__(
        self,
        event_index: int,
        raw_label: str,
        status: AttachmentStatus,
        reason: str,
        bar_refs: list[BarRef] | None = None,
    ) -> None:
        super().__init__(
            {
                "event_index": event_index,
                "raw_label": raw_label,
                "status": status.value,
                "reason": reason,
                "bar_refs": [dict(b) for b in (bar_refs or [])],
            }
        )


class LabelAttachmentResult(dict[str, object]):
    """Attachment result for one resolved label.

    ``provenance`` records every conversion step so the result is fully
    auditable.  ``source_date`` is the S4.1 resolved date (never modified).
    """

    def __init__(
        self,
        image_id: str,
        source_date: date,
        session_kind: str | None,
        status: AttachmentStatus,
        reason: str,
        event_attachments: list[EventAttachment],
        provenance: list[dict[str, object]],
        bar_count_available: int = 0,
    ) -> None:
        super().__init__(
            {
                "image_id": image_id,
                "source_date": source_date.isoformat(),
                "session_kind": session_kind,
                "status": status.value,
                "reason": reason,
                "event_attachments": [dict(e) for e in event_attachments],
                "bar_count_available": bar_count_available,
                "provenance": provenance,
            }
        )

    def to_dict(self) -> dict[str, object]:
        return dict(self)


class AttachmentSummary(dict[str, object]):
    """Aggregate attachment statistics across all labels."""

    def __init__(
        self,
        total_eligible: int,
        attached: int,
        candidate: int,
        unresolved: int,
        unresolved_by_reason: dict[str, int],
    ) -> None:
        super().__init__(
            {
                "total_eligible": total_eligible,
                "attached": attached,
                "candidate": candidate,
                "unresolved": unresolved,
                "unresolved_by_reason": unresolved_by_reason,
            }
        )
