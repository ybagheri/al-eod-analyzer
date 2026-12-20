"""Application layer: S4.3 label-to-bar attachment for US500.

Attaches resolved labels to actual M5 market bars using:

* the S4.1 date-alignment output (resolved dates only),
* the S3 broker-time conversion rule (server = ET + 7 h, fixed, all year),
* the S3 session calendar (US, DST-aware, 78-bar regular RTH sessions),
* the S4.2 derived deduplicated market data.

No timestamps, bar indices, OHLC values, or chart anchors are invented.
Labels that cannot be attached reliably are retained as UNRESOLVED with an
explicit reason; partial evidence yields CANDIDATE status.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from brooks_lab.domain.date_alignment import NormalizedDate
from brooks_lab.domain.label_attachment import (
    AttachmentStatus,
    BarRef,
    EventAttachment,
    LabelAttachmentResult,
    UnresolvedReason,
)
from brooks_lab.domain.labels import DayLabel
from brooks_lab.domain.session_calendar import SessionCalendar
from brooks_lab.infrastructure.label_store import load_labels_dir
from brooks_lab.infrastructure.market_bars import Bar, CsvMarketBarsRepository

logger = logging.getLogger(__name__)

#: Broker rule from config/broker_time.yaml (S3, CHECKPOINT B): ET = server - 7 h.
SERVER_TO_ET_HOURS = -7

#: Similarity gate tolerance from config/default.yaml (S3, GO-STRUCTURAL).
TOLERANCE_BARS = 5

#: PT regular session from config/default.yaml.
REGULAR_START_PT = time(6, 30)
REGULAR_END_PT = time(13, 0)


class LabelAttacher:
    """Attaches resolved labels to actual market bars."""

    def __init__(
        self,
        calendar: SessionCalendar,
        repository: CsvMarketBarsRepository,
    ) -> None:
        self.calendar = calendar
        self.repository = repository

    # -- public API ---------------------------------------------------------

    def attach_labels_dir(
        self,
        labels_dir: Path,
        resolved_results: list[NormalizedDate],
    ) -> list[LabelAttachmentResult]:
        """Attach every eligible (resolved) label in ``labels_dir``.

        ``resolved_results`` are the S4.1 NormalizedDate records classified
        RESOLVED.  Only these 226 labels enter the attachment workflow.
        """
        resolved_by_id: dict[str, NormalizedDate] = {
            r.image_id: r for r in resolved_results if r.is_resolved
        }

        labels = load_labels_dir(labels_dir)
        results: list[LabelAttachmentResult] = []

        for label in labels:
            image_id = str(label.image_id)
            nd = resolved_by_id.get(image_id)
            if nd is None:
                continue
            results.append(self._attach_one(label, nd))

        return results

    # -- per-label attachment ----------------------------------------------

    def _attach_one(
        self,
        label: DayLabel,
        nd: NormalizedDate,
    ) -> LabelAttachmentResult:
        """Attach one resolved label to market bars."""
        image_id = str(label.image_id)
        session_date = nd.normalized  # ET trading date from S4.1
        assert session_date is not None, f"{image_id}: resolved label has no normalized date"
        session_kind = nd.session  # "regular" or "half"
        provenance: list[dict[str, object]] = [
            {"step": "s4_1_date", "detail": f"resolved date {session_date}", "ok": True},
            {"step": "session_kind", "detail": f"session={session_kind}", "ok": True},
        ]

        # Step 1: get real bars for this ET session date.
        bars = self._bars_for_et_date(session_date)
        bar_count_available = len(bars)
        provenance.append(
            {
                "step": "market_data",
                "detail": f"bars_available={bar_count_available} for ET {session_date}",
                "ok": bar_count_available > 0,
            }
        )

        if bar_count_available == 0:
            return LabelAttachmentResult(
                image_id=image_id,
                source_date=session_date,
                session_kind=session_kind,
                status=AttachmentStatus.UNRESOLVED,
                reason=str(UnresolvedReason.NO_MARKET_DATA),
                event_attachments=[],
                provenance=provenance,
                bar_count_available=0,
            )

        # Step 2: determine expected bar count for this session kind.
        expected_bar_count = self.calendar.bar_count(session_date)
        provenance.append(
            {
                "step": "session_bar_count",
                "detail": f"expected={expected_bar_count} actual={bar_count_available}",
                "ok": expected_bar_count > 0,
            }
        )

        # Step 3: attach each event.
        events = list(label.events or [])
        event_attachments: list[EventAttachment] = []
        any_attached = False
        any_candidate = False

        for idx, event in enumerate(events):
            ea = self._attach_event(event, idx, bars, session_date, provenance)
            event_attachments.append(ea)
            if ea["status"] == AttachmentStatus.ATTACHED:
                any_attached = True
            elif ea["status"] == AttachmentStatus.CANDIDATE:
                any_candidate = True

        # Step 4: determine overall label status.
        reason: str
        if not events:
            status = AttachmentStatus.UNRESOLVED
            reason = str(UnresolvedReason.NO_EVENT_TIME)
        elif any_attached and not any_candidate:
            status = AttachmentStatus.ATTACHED
            reason = "all events attached to real bars"
        elif any_attached:
            status = AttachmentStatus.CANDIDATE
            reason = "some events attached, others need validation"
        else:
            status = AttachmentStatus.CANDIDATE if any_candidate else AttachmentStatus.UNRESOLVED
            reason = (
                "partial event evidence, needs validation"
                if any_candidate
                else "no event could be mapped to a real bar"
            )

        provenance.append(
            {
                "step": "broker_time_conversion",
                "detail": "server = ET + 7 h (config/broker_time.yaml)",
                "ok": True,
            }
        )

        return LabelAttachmentResult(
            image_id=image_id,
            source_date=session_date,
            session_kind=session_kind,
            status=status,
            reason=reason,
            event_attachments=event_attachments,
            provenance=provenance,
            bar_count_available=bar_count_available,
        )

    def _attach_event(
        self,
        event: Any,
        event_index: int,
        bars: list[Bar],
        session_date: date,
        provenance: list[dict[str, object]],
    ) -> EventAttachment:
        """Attach one event to bar(s).  Returns an EventAttachment dict."""
        raw_label = str(getattr(event, "raw_label", "") or "")
        bar_index_hint = getattr(event, "bar_index_hint", None)
        start_time = getattr(event, "start_time", None)

        # Try time-based mapping first (most reliable evidence).
        if start_time is not None:
            bar_index = self._time_to_bar_index(start_time, session_date)
            if bar_index is not None:
                bar_ref = self._bar_ref_for_index(bars, bar_index, session_date)
                if bar_ref is not None:
                    # Validate bar_index_hint if present.
                    if bar_index_hint is not None and bar_index_hint != bar_index:
                        provenance.append(
                            {
                                "step": f"event_{event_index}",
                                "detail": (
                                    f"hint={bar_index_hint} conflicts "
                                    f"with computed bar_index={bar_index}"
                                ),
                                "ok": False,
                            }
                        )
                        return EventAttachment(
                            event_index=event_index,
                            raw_label=raw_label,
                            status=AttachmentStatus.CANDIDATE,
                            reason="bar_index_hint conflicts with event time",
                            bar_refs=[bar_ref],
                        )
                    provenance.append(
                        {
                            "step": f"event_{event_index}",
                            "detail": (
                                f"attached via time {start_time.time} -> bar_index {bar_index}"
                            ),
                            "ok": True,
                        }
                    )
                    return EventAttachment(
                        event_index=event_index,
                        raw_label=raw_label,
                        status=AttachmentStatus.ATTACHED,
                        reason="attached via event time",
                        bar_refs=[bar_ref],
                    )

        # Fall back to bar_index_hint only (weaker evidence).
        if bar_index_hint is not None:
            expected_count = self.calendar.bar_count(session_date)
            if 0 <= bar_index_hint < expected_count:
                bar_ref = self._bar_ref_for_index(bars, bar_index_hint, session_date)
                if bar_ref is not None:
                    provenance.append(
                        {
                            "step": f"event_{event_index}",
                            "detail": (
                                f"attached via bar_index_hint={bar_index_hint} (no time validation)"
                            ),
                            "ok": True,
                        }
                    )
                    return EventAttachment(
                        event_index=event_index,
                        raw_label=raw_label,
                        status=AttachmentStatus.CANDIDATE,
                        reason="attached via bar_index_hint only (unvalidated)",
                        bar_refs=[bar_ref],
                    )
            else:
                provenance.append(
                    {
                        "step": f"event_{event_index}",
                        "detail": (
                            f"bar_index_hint={bar_index_hint} out of range [0,{expected_count})"
                        ),
                        "ok": False,
                    }
                )
                return EventAttachment(
                    event_index=event_index,
                    raw_label=raw_label,
                    status=AttachmentStatus.UNRESOLVED,
                    reason="bar_index_hint outside valid session range",
                )

        # No usable evidence.
        provenance.append(
            {
                "step": f"event_{event_index}",
                "detail": "no start_time and no bar_index_hint",
                "ok": False,
            }
        )
        return EventAttachment(
            event_index=event_index,
            raw_label=raw_label,
            status=AttachmentStatus.UNRESOLVED,
            reason="no event time or bar_index_hint",
        )

    # -- helpers ------------------------------------------------------------

    def rth_bars_by_et_date(self) -> dict[date, list[Bar]]:
        """Return every US500 RTH session as ``ET date -> sorted bars``.

        Bulk equivalent of :meth:`_bars_for_et_date` (same broker-time rule
        ``ET = server - 7 h`` and same ``SessionCalendar`` RTH window).  Used
        by the S4.3/S5 bronze sanity report to avoid re-scanning the CSV per
        session date.
        """
        self.repository._load()
        all_bars = self.repository._by_symbol.get("US500", [])
        offset = timedelta(hours=7)  # server = ET + 7 h
        by_date: dict[date, list[Bar]] = {}
        for bar in all_bars:
            et_dt = bar.timestamp_server - offset
            day = et_dt.date()
            if self.calendar.session_kind(day) == "closed":
                continue
            open_time = self.calendar.session_open_et(day).time()
            close_time = self.calendar.session_close_et(day).time()
            et_time = et_dt.time()
            if et_time < open_time or et_time >= close_time:
                continue
            by_date.setdefault(day, []).append(bar)
        for bars in by_date.values():
            bars.sort(key=lambda b: b.timestamp_server)
        return by_date

    def _bars_for_et_date(self, session_date: date) -> list[Bar]:
        """Return real M5 bars whose ET timestamp falls on ``session_date``.

        The repository stores bars in broker server time.  Using the S3 rule
        ET = server - 7 h, we select bars whose converted ET date matches.
        """
        self.repository._load()
        all_bars = self.repository._by_symbol.get("US500", [])
        offset = timedelta(hours=7)  # server = ET + 7 h
        kind = self.calendar.session_kind(session_date)
        if kind == "closed":
            return []
        open_et = self.calendar.session_open_et(session_date)
        close_et = self.calendar.session_close_et(session_date)
        result: list[Bar] = []
        for bar in all_bars:
            et_dt = bar.timestamp_server - offset
            if et_dt.date() != session_date:
                continue
            et_time = et_dt.time()
            if et_time < open_et.time() or et_time >= close_et.time():
                continue
            result.append(bar)
        return result

    def _time_to_bar_index(
        self,
        chart_time: Any,
        session_date: date,
    ) -> int | None:
        """Convert a PT ChartTime to a 0-based bar index within the ET session.

        PT wall-clock time + 3 h = ET wall-clock time (both observe US DST
        together, so the offset is constant year-round).  No timezone
        arithmetic is needed -- just compare wall clocks against the ET
        session bounds.
        """
        try:
            pt_time = datetime.strptime(str(chart_time.time), "%H:%M").time()
        except (ValueError, TypeError, AttributeError):
            return None

        # PT -> ET wall clock: add 3 hours.
        pt_dt = datetime(1, 1, 1, hour=pt_time.hour, minute=pt_time.minute)
        et_dt_naive = pt_dt + timedelta(hours=3)

        et_date = session_date  # label date is the ET trading date
        kind = self.calendar.session_kind(et_date)
        if kind == "closed":
            return None

        open_et = self.calendar.session_open_et(et_date)
        close_et = self.calendar.session_close_et(et_date)

        # Compare wall clocks (naive) against ET session bounds.
        et_time = et_dt_naive.time()
        if et_time < open_et.time() or et_time >= close_et.time():
            return None

        # Bar index: minutes from session open / 5.
        minutes_from_open = (et_dt_naive.hour - open_et.hour) * 60 + (
            et_dt_naive.minute - open_et.minute
        )
        bar_index = minutes_from_open // 5
        expected_count = self.calendar.bar_count(et_date)
        if 0 <= bar_index < expected_count:
            return bar_index
        return None

    def _bar_ref_for_index(
        self,
        bars: list[Bar],
        bar_index: int,
        session_date: date,
    ) -> BarRef | None:
        """Build a BarRef for the bar at ``bar_index`` (0-based within session).

        The ``bars`` list is already filtered to this ET session date and
        sorted by server time, so bar_index corresponds to position in the
        list.
        """
        if 0 <= bar_index < len(bars):
            bar = bars[bar_index]
            offset = timedelta(hours=7)
            et_dt = bar.timestamp_server - offset
            return BarRef(
                bar_index_et=bar_index,
                timestamp_server=bar.timestamp_server,
                timestamp_et=et_dt,
                open=bar.open,
                high=bar.high,
                low=bar.low,
                close=bar.close,
            )
        return None

    # -- summary ------------------------------------------------------------

    @staticmethod
    def summarize(results: list[LabelAttachmentResult]) -> dict[str, object]:
        """Aggregate attachment statistics."""
        attached = sum(1 for r in results if r["status"] == AttachmentStatus.ATTACHED)
        candidate = sum(1 for r in results if r["status"] == AttachmentStatus.CANDIDATE)
        unresolved = sum(1 for r in results if r["status"] == AttachmentStatus.UNRESOLVED)

        by_reason: dict[str, int] = {}
        for r in results:
            if r["status"] == AttachmentStatus.UNRESOLVED:
                reason = str(r["reason"])
                by_reason[reason] = by_reason.get(reason, 0) + 1

        return {
            "total_eligible": len(results),
            "attached": attached,
            "candidate": candidate,
            "unresolved": unresolved,
            "unresolved_by_reason": by_reason,
        }


def write_attachment_report(
    results: list[LabelAttachmentResult],
    out_path: Path,
) -> None:
    """Write the attachment report as JSON."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    report: dict[str, object] = {
        "schema_version": 1,
        "symbol": "US500",
        "broker_rule": "server = ET + 7 h (config/broker_time.yaml)",
        "tolerance_bars": TOLERANCE_BARS,
        "summary": LabelAttacher.summarize(results),
        "results": [dict(r) for r in results],
    }
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
