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


# =====================================================================
# Regression tests for the S4 +114-bar offset defect (CHECKPOINT_E1 §8.4.1)
# =====================================================================

ET = timezone(timedelta(hours=-5))  # EST (standard time, Jan 2024)
SESSION_DATE = date(2024, 1, 3)  # Wednesday, regular session


def _full_day_bars(et_open: datetime) -> list[Bar]:
    """Generate ~276 M5 bars for one ET date, including overnight CFD bars."""
    bars: list[Bar] = []
    overnight_start = et_open - timedelta(hours=16, minutes=30)  # 17:00 ET prev day
    for i in range(95):
        ts_server = overnight_start + ET_OFFSET + timedelta(minutes=5 * i)
        bars.append(_make_bar(ts_server, 90.0 + 0.01 * i))
    for i in range(78):
        ts_server = et_open + ET_OFFSET + timedelta(minutes=5 * i)
        bars.append(_make_bar(ts_server, 100.0 + 0.01 * i))
    after_start = et_open + timedelta(hours=6, minutes=30)  # 16:00 ET
    for i in range(12):
        ts_server = after_start + ET_OFFSET + timedelta(minutes=5 * i)
        bars.append(_make_bar(ts_server, 108.0 + 0.01 * i))
    return bars


def test_bars_for_et_date_filters_to_rth_session(tmp_path: Path) -> None:
    """Test A: _bars_for_et_date returns exactly the 78-bar RTH window."""
    et_open = datetime(2024, 1, 3, 9, 30, tzinfo=ET)
    bars = _full_day_bars(et_open)
    repo = _make_repository(tmp_path, bars)
    cal = _make_calendar()
    attacher = LabelAttacher(cal, repo)

    result = attacher._bars_for_et_date(SESSION_DATE)

    assert len(result) == 78, f"expected 78 RTH bars, got {len(result)}"
    et0 = result[0].timestamp_server - ET_OFFSET
    assert et0 == datetime(2024, 1, 3, 9, 30)
    last_et = result[-1].timestamp_server - ET_OFFSET
    assert last_et == datetime(2024, 1, 3, 15, 55)
    for bar in result:
        et_dt = bar.timestamp_server - ET_OFFSET
        assert et_dt >= datetime(2024, 1, 3, 9, 30), f"overnight bar at {et_dt}"
        assert et_dt <= datetime(2024, 1, 3, 15, 55), f"after-hours bar at {et_dt}"
    et_times = [(b.timestamp_server - ET_OFFSET) for b in result]
    assert et_times == sorted(et_times)


def test_barref_correctness_rth_indices(tmp_path: Path) -> None:
    """Test B: BarRef at index 0/1/77 maps to correct ET timestamps and OHLC."""
    et_open = datetime(2024, 1, 3, 9, 30, tzinfo=ET)
    bars = _full_day_bars(et_open)
    repo = _make_repository(tmp_path, bars)
    cal = _make_calendar()
    attacher = LabelAttacher(cal, repo)

    rth_bars = attacher._bars_for_et_date(SESSION_DATE)

    bar_ref_0 = attacher._bar_ref_for_index(rth_bars, 0, SESSION_DATE)
    assert bar_ref_0 is not None
    assert bar_ref_0["timestamp_et"] == "2024-01-03 09:30:00"
    assert bar_ref_0["bar_index_et"] == 0
    assert bar_ref_0["close"] == 100.0
    assert bar_ref_0["open"] == 99.5

    bar_ref_1 = attacher._bar_ref_for_index(rth_bars, 1, SESSION_DATE)
    assert bar_ref_1 is not None
    assert bar_ref_1["timestamp_et"] == "2024-01-03 09:35:00"
    assert bar_ref_1["bar_index_et"] == 1
    assert bar_ref_1["close"] == 100.01
    assert bar_ref_1["open"] == 99.51

    bar_ref_77 = attacher._bar_ref_for_index(rth_bars, 77, SESSION_DATE)
    assert bar_ref_77 is not None
    assert bar_ref_77["timestamp_et"] == "2024-01-03 15:55:00"
    assert bar_ref_77["bar_index_et"] == 77
    assert bar_ref_77["close"] == 100.77
    assert bar_ref_77["open"] == 100.27


def test_bar_index_hint_rejected_outside_rth_session(tmp_path: Path) -> None:
    """Test C: bar_index_hint=100 is rejected for a normal RTH session."""
    et_open = datetime(2024, 1, 3, 9, 30, tzinfo=ET)
    bars = _full_day_bars(et_open)
    repo = _make_repository(tmp_path, bars)
    cal = _make_calendar()
    attacher = LabelAttacher(cal, repo)

    full_count = len(bars)
    assert full_count > 100, f"full-day fixture has {full_count} bars"

    rth_bars = attacher._bars_for_et_date(SESSION_DATE)
    assert len(rth_bars) == 78

    nd = _make_normalized_date("img1", SESSION_DATE)
    label = _make_label(
        "img1",
        SESSION_DATE,
        events=[
            _make_event("test event", bar_index_hint=100),
        ],
    )
    result = attacher._attach_one(label, nd)

    assert result["status"] == AttachmentStatus.UNRESOLVED
    ea = result["event_attachments"][0]
    assert ea["status"] == AttachmentStatus.UNRESOLVED
    assert ea["bar_refs"] == []
    assert result["bar_count_available"] == 78


def test_end_to_end_attachment_0935_rth(tmp_path: Path) -> None:
    """Test D: End-to-end attachment for an event at 09:35 ET (PT 06:35)."""
    et_open = datetime(2024, 1, 3, 9, 30, tzinfo=ET)
    bars = _full_day_bars(et_open)
    repo = _make_repository(tmp_path, bars)
    cal = _make_calendar()
    attacher = LabelAttacher(cal, repo)

    session_date = SESSION_DATE
    nd = _make_normalized_date("img_d", session_date)
    label = _make_label(
        "img_d",
        session_date,
        events=[
            _make_event("Open reversal", start_time="06:35"),  # PT 06:35 = ET 09:35
        ],
    )
    result = attacher._attach_one(label, nd)

    assert result["status"] == AttachmentStatus.ATTACHED
    assert result["bar_count_available"] == 78
    ea = result["event_attachments"][0]
    assert ea["status"] == AttachmentStatus.ATTACHED
    br = ea["bar_refs"][0]
    assert br["timestamp_et"] == "2024-01-03 09:35:00"
    assert br["bar_index_et"] == 1
    assert br["close"] == 100.01
    assert br["open"] == 99.51


def test_early_close_session_bar_count(tmp_path: Path) -> None:
    """Test E: Early-close (half-day) session uses calendar's actual close time.

    2026-11-27 is a half day (day after Thanksgiving) closing at 13:00 ET.
    Session length = (13:00 - 09:30) / 5min = 42 bars.
    First bar 09:30 ET, last bar 12:55 ET.
    """
    import datetime as dt_module

    early_close_date = date(2026, 11, 27)
    cal = SessionCalendar(holidays_half={early_close_date})
    assert cal.is_half_day(early_close_date), "2026-11-27 should be a half day"

    kind = cal.session_kind(early_close_date)
    assert kind == "half"
    expected_count = cal.bar_count(early_close_date)
    assert expected_count == 42, f"expected 42 bars for half day, got {expected_count}"

    open_et = cal.session_open_et(early_close_date)
    close_et = cal.session_close_et(early_close_date)
    assert open_et.time() == dt_module.time(9, 30)
    assert close_et.time() == dt_module.time(13, 0)

    bars: list[Bar] = []
    for i in range(expected_count):
        ts_server = open_et + timedelta(hours=7) + timedelta(minutes=5 * i)
        bars.append(_make_bar(ts_server, 100.0 + 0.01 * i))

    repo = _make_repository(tmp_path, bars)
    attacher = LabelAttacher(cal, repo)
    rth_bars = attacher._bars_for_et_date(early_close_date)

    assert len(rth_bars) == expected_count
    first_et = rth_bars[0].timestamp_server - timedelta(hours=7)
    assert first_et.time() == dt_module.time(9, 30)
    last_et = rth_bars[-1].timestamp_server - timedelta(hours=7)
    assert last_et.time() == dt_module.time(12, 55)
