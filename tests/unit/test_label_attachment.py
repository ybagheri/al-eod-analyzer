"""Unit tests for S4.3 label-to-bar attachment.

Uses synthetic fixtures; the real ``data/market/raw/rates_US500_M5.csv``
is never touched.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from brooks_lab.application.label_attachment import (
    SERVER_TO_ET_HOURS,
    TOLERANCE_BARS,
    LabelAttacher,
    write_attachment_report,
)
from brooks_lab.domain.date_alignment import (
    DateClassification,
    NormalizationStep,
    NormalizedDate,
)
from brooks_lab.domain.label_attachment import (
    AttachmentStatus,
    UnresolvedReason,
)
from brooks_lab.domain.session_calendar import SessionCalendar
from brooks_lab.infrastructure.market_bars import Bar, CsvMarketBarsRepository

ET_OFFSET = timedelta(hours=7)  # server = ET + 7 h


def _make_bar(ts_server: datetime, close: float) -> Bar:
    return Bar(
        symbol="US500",
        timestamp_server=ts_server,
        open=close - 0.5,
        high=close + 0.5,
        low=close - 1.0,
        close=close,
        tick_volume=100,
        real_volume=100,
        spread=1,
    )


def _regular_session_bars(et_open: datetime) -> list[Bar]:
    """Generate 78 M5 bars for a regular ET session starting at et_open."""
    bars: list[Bar] = []
    for i in range(78):
        ts_server = et_open + ET_OFFSET + timedelta(minutes=5 * i)
        bars.append(_make_bar(ts_server, 100.0 + 0.01 * i))
    return bars


def _make_calendar() -> SessionCalendar:
    return SessionCalendar()


def _make_repository(tmp_path: Path, bars: list[Bar]) -> CsvMarketBarsRepository:
    """Write bars to a temp CSV and return a repository pointing at it."""
    csv_path = tmp_path / "rates_US500_M5.csv"
    lines = ["time_server,open,high,low,close,tick_volume,real_volume,spread"]
    for b in bars:
        lines.append(
            f"{b.timestamp_server.strftime('%Y-%m-%d %H:%M:%S')},"
            f"{b.open},{b.high},{b.low},{b.close},{b.tick_volume},{b.real_volume},{b.spread}"
        )
    csv_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return CsvMarketBarsRepository(tmp_path)


def _make_label(
    image_id: str,
    label_date: date,
    events: list[SimpleNamespace] | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        image_id=image_id,
        date=label_date,
        events=events or [],
        day_type="bull_trend_from_open",
        day_type_confidence=0.7,
    )


def _make_event(
    raw_label: str,
    start_time: str | None = None,
    end_time: str | None = None,
    bar_index_hint: int | None = None,
    tz: str = "America/Los_Angeles",
) -> SimpleNamespace:
    return SimpleNamespace(
        raw_label=raw_label,
        start_time=SimpleNamespace(time=start_time, tz=tz) if start_time else None,
        end_time=SimpleNamespace(time=end_time, tz=tz) if end_time else None,
        bar_index_hint=bar_index_hint,
        direction="bull",
        confidence=0.7,
    )


def _make_normalized_date(
    image_id: str,
    label_date: date,
    session: str = "regular",
) -> NormalizedDate:
    return NormalizedDate(
        image_id=image_id,
        original=label_date.isoformat(),
        normalized=label_date,
        classification=DateClassification.RESOLVED,
        provenance=(NormalizationStep(step="trading_day", detail="regular session", ok=True),),
        session=session,
        coverage_start=date(2020, 7, 22),
        coverage_end=date(2026, 10, 23),
    )


def test_server_to_et_offset_constant() -> None:
    assert SERVER_TO_ET_HOURS == -7


def test_similarity_gate_tolerance_unchanged() -> None:
    assert TOLERANCE_BARS == 5


def test_attach_event_via_time(tmp_path: Path) -> None:
    """An event with a PT start time maps to a real bar index."""
    et_open = datetime(2024, 1, 3, 9, 30, tzinfo=timezone(timedelta(hours=-5)))
    bars = _regular_session_bars(et_open)
    repo = _make_repository(tmp_path, bars)
    cal = _make_calendar()
    attacher = LabelAttacher(cal, repo)

    session_date = date(2024, 1, 3)
    event = _make_event("Open reversal", start_time="06:35")
    ea = attacher._attach_event(event, 0, bars, session_date, [])

    assert ea["status"] == AttachmentStatus.ATTACHED
    assert ea["reason"] == "attached via event time"
    assert len(ea["bar_refs"]) == 1
    assert ea["bar_refs"][0]["bar_index_et"] == 1


def test_attach_event_via_bar_index_hint_only(tmp_path: Path) -> None:
    """A bar_index_hint without time yields CANDIDATE (weaker evidence)."""
    et_open = datetime(2024, 1, 3, 9, 30, tzinfo=timezone(timedelta(hours=-5)))
    bars = _regular_session_bars(et_open)
    repo = _make_repository(tmp_path, bars)
    cal = _make_calendar()
    attacher = LabelAttacher(cal, repo)

    session_date = date(2024, 1, 3)
    event = _make_event("Hint only", bar_index_hint=10)
    ea = attacher._attach_event(event, 0, bars, session_date, [])

    assert ea["status"] == AttachmentStatus.CANDIDATE
    assert ea["reason"] == "attached via bar_index_hint only (unvalidated)"
    assert ea["bar_refs"][0]["bar_index_et"] == 10


def test_attach_event_hint_out_of_range(tmp_path: Path) -> None:
    """A bar_index_hint outside the session yields UNRESOLVED."""
    et_open = datetime(2024, 1, 3, 9, 30, tzinfo=timezone(timedelta(hours=-5)))
    bars = _regular_session_bars(et_open)
    repo = _make_repository(tmp_path, bars)
    cal = _make_calendar()
    attacher = LabelAttacher(cal, repo)

    session_date = date(2024, 1, 3)
    event = _make_event("Bad hint", bar_index_hint=999)
    ea = attacher._attach_event(event, 0, bars, session_date, [])

    assert ea["status"] == AttachmentStatus.UNRESOLVED
    assert "outside valid session range" in ea["reason"]


def test_attach_event_no_evidence(tmp_path: Path) -> None:
    """An event with no time and no hint yields UNRESOLVED."""
    et_open = datetime(2024, 1, 3, 9, 30, tzinfo=timezone(timedelta(hours=-5)))
    bars = _regular_session_bars(et_open)
    repo = _make_repository(tmp_path, bars)
    cal = _make_calendar()
    attacher = LabelAttacher(cal, repo)

    session_date = date(2024, 1, 3)
    event = _make_event("No evidence")
    ea = attacher._attach_event(event, 0, bars, session_date, [])

    assert ea["status"] == AttachmentStatus.UNRESOLVED
    assert ea["reason"] == "no event time or bar_index_hint"


def test_attach_event_time_outside_session(tmp_path: Path) -> None:
    """A PT time outside the ET session yields UNRESOLVED."""
    et_open = datetime(2024, 1, 3, 9, 30, tzinfo=timezone(timedelta(hours=-5)))
    bars = _regular_session_bars(et_open)
    repo = _make_repository(tmp_path, bars)
    cal = _make_calendar()
    attacher = LabelAttacher(cal, repo)

    session_date = date(2024, 1, 3)
    event = _make_event("After hours", start_time="04:00")
    ea = attacher._attach_event(event, 0, bars, session_date, [])

    assert ea["status"] == AttachmentStatus.UNRESOLVED


def test_attach_label_all_attached(tmp_path: Path) -> None:
    """A label where all events attach yields ATTACHED status."""
    et_open = datetime(2024, 1, 3, 9, 30, tzinfo=timezone(timedelta(hours=-5)))
    bars = _regular_session_bars(et_open)
    repo = _make_repository(tmp_path, bars)
    cal = _make_calendar()
    attacher = LabelAttacher(cal, repo)

    session_date = date(2024, 1, 3)
    nd = _make_normalized_date("img1", session_date)
    label = _make_label(
        "img1",
        session_date,
        events=[_make_event("Event 1", start_time="06:35")],
    )
    result = attacher._attach_one(label, nd)

    assert result["status"] == AttachmentStatus.ATTACHED
    assert result["bar_count_available"] == 78
    assert result["source_date"] == session_date.isoformat()


def test_attach_label_no_market_data(tmp_path: Path) -> None:
    """A label with no bars for its date yields UNRESOLVED (no_market_data)."""
    repo = _make_repository(tmp_path, [])
    cal = _make_calendar()
    attacher = LabelAttacher(cal, repo)

    session_date = date(2024, 1, 3)
    nd = _make_normalized_date("img1", session_date)
    label = _make_label("img1", session_date)
    result = attacher._attach_one(label, nd)

    assert result["status"] == AttachmentStatus.UNRESOLVED
    assert result["reason"] == UnresolvedReason.NO_MARKET_DATA
    assert result["bar_count_available"] == 0


def test_attach_label_no_events(tmp_path: Path) -> None:
    """A label with no events yields UNRESOLVED (no_event_time)."""
    et_open = datetime(2024, 1, 3, 9, 30, tzinfo=timezone(timedelta(hours=-5)))
    bars = _regular_session_bars(et_open)
    repo = _make_repository(tmp_path, bars)
    cal = _make_calendar()
    attacher = LabelAttacher(cal, repo)

    session_date = date(2024, 1, 3)
    nd = _make_normalized_date("img1", session_date)
    label = _make_label("img1", session_date, events=[])
    result = attacher._attach_one(label, nd)

    assert result["status"] == AttachmentStatus.UNRESOLVED
    assert result["reason"] == UnresolvedReason.NO_EVENT_TIME


def test_attach_labels_dir_excludes_ineligible(tmp_path: Path) -> None:
    """Only resolved labels enter the attachment workflow."""
    et_open = datetime(2024, 1, 3, 9, 30, tzinfo=timezone(timedelta(hours=-5)))
    bars = _regular_session_bars(et_open)
    repo = _make_repository(tmp_path, bars)
    cal = _make_calendar()
    attacher = LabelAttacher(cal, repo)

    session_date = date(2024, 1, 3)

    resolved = [
        _make_normalized_date("img_resolved", session_date),
    ]

    labels_dir = tmp_path / "labels"
    labels_dir.mkdir()
    extraction_meta = (
        '{"provider":"file","model_id":"test","prompt_version":"test","taxonomy_version":"1.3"}'
    )
    (labels_dir / "img_resolved.json").write_text(
        '{"image_id":"img_resolved","date":"2024-01-03","events":[],'
        f'"extraction_meta":{extraction_meta}}}',
        encoding="utf-8",
    )
    (labels_dir / "img_ambiguous.json").write_text(
        '{"image_id":"img_ambiguous","date":"2026-03-22","events":[],'
        f'"extraction_meta":{extraction_meta}}}',
        encoding="utf-8",
    )

    results = attacher.attach_labels_dir(labels_dir, resolved)
    assert len(results) == 1
    assert results[0]["image_id"] == "img_resolved"


def test_write_attachment_report(tmp_path: Path) -> None:
    """write_attachment_report produces valid JSON with summary."""
    from brooks_lab.domain.label_attachment import LabelAttachmentResult

    session_date = date(2024, 1, 3)
    result = LabelAttachmentResult(
        image_id="img1",
        source_date=session_date,
        session_kind="regular",
        status=AttachmentStatus.ATTACHED,
        reason="all events attached to real bars",
        event_attachments=[],
        provenance=[],
        bar_count_available=78,
    )

    out_path = tmp_path / "label_attachment.json"
    write_attachment_report([result], out_path)

    import json

    data = json.loads(out_path.read_text(encoding="utf-8"))
    assert data["schema_version"] == 1
    assert data["symbol"] == "US500"
    assert data["broker_rule"] == "server = ET + 7 h (config/broker_time.yaml)"
    assert data["tolerance_bars"] == 5
    assert data["summary"]["total_eligible"] == 1
    assert data["summary"]["attached"] == 1
    assert data["summary"]["candidate"] == 0
    assert data["summary"]["unresolved"] == 0
    assert len(data["results"]) == 1
    assert data["results"][0]["image_id"] == "img1"
