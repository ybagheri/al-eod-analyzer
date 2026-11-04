"""Integration tests for S4.3 label-to-bar attachment end-to-end pipeline.

Uses synthetic market data and a small label set to verify the full
attachment workflow (eligibility filtering, broker-time conversion,
session boundaries, determinism).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from brooks_lab.application.label_attachment import (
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
)
from brooks_lab.domain.session_calendar import SessionCalendar
from brooks_lab.infrastructure.market_bars import Bar, CsvMarketBarsRepository

ET_OFFSET = timedelta(hours=7)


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


def _session_bars(et_open: datetime) -> list[Bar]:
    bars: list[Bar] = []
    for i in range(78):
        ts_server = et_open + ET_OFFSET + timedelta(minutes=5 * i)
        bars.append(_make_bar(ts_server, 100.0 + 0.01 * i))
    return bars


def _write_csv(tmp_path: Path, bars: list[Bar]) -> Path:
    csv_path = tmp_path / "rates_US500_M5.csv"
    lines = ["time_server,open,high,low,close,tick_volume,real_volume,spread"]
    for b in bars:
        lines.append(
            f"{b.timestamp_server.strftime('%Y-%m-%d %H:%M:%S')},"
            f"{b.open},{b.high},{b.low},{b.close},{b.tick_volume},{b.real_volume},{b.spread}"
        )
    csv_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return csv_path


def _make_nd(image_id: str, label_date: date) -> NormalizedDate:
    return NormalizedDate(
        image_id=image_id,
        original=label_date.isoformat(),
        normalized=label_date,
        classification=DateClassification.RESOLVED,
        provenance=(NormalizationStep(step="trading_day", detail="ok", ok=True),),
        session="regular",
        coverage_start=date(2020, 7, 22),
        coverage_end=date(2026, 10, 23),
    )


def test_end_to_end_attachment_pipeline(tmp_path: Path) -> None:
    """Full pipeline: eligible labels only, broker-time conversion, statuses."""
    et_open = datetime(2024, 1, 3, 9, 30, tzinfo=timezone(timedelta(hours=-5)))
    bars = _session_bars(et_open)
    _write_csv(tmp_path, bars)

    repo = CsvMarketBarsRepository(tmp_path)
    cal = SessionCalendar()
    attacher = LabelAttacher(cal, repo)

    session_date = date(2024, 1, 3)
    resolved = [
        _make_nd("img_attached", session_date),
        _make_nd("img_unresolved", date(2025, 6, 15)),  # no bars in fixture
    ]

    labels_dir = tmp_path / "labels"
    labels_dir.mkdir()

    extraction_meta = (
        '{"provider":"file","model_id":"test","prompt_version":"test","taxonomy_version":"1.3"}'
    )
    (labels_dir / "img_attached.json").write_text(
        '{"image_id":"img_attached","date":"2024-01-03","events":['
        '{"raw_label":"Open reversal","start_time":{"time":"06:35","tz":"America/Los_Angeles"},'
        '"bar_index_hint":null}],'
        f'"extraction_meta":{extraction_meta}}}',
        encoding="utf-8",
    )
    (labels_dir / "img_unresolved.json").write_text(
        '{"image_id":"img_unresolved","date":"2025-06-15","events":[],'
        f'"extraction_meta":{extraction_meta}}}',
        encoding="utf-8",
    )

    results = attacher.attach_labels_dir(labels_dir, resolved)

    assert len(results) == 2
    statuses = {r["image_id"]: r["status"] for r in results}
    # img_attached has a valid event time -> ATTACHED
    assert statuses["img_attached"] == AttachmentStatus.ATTACHED
    # img_unresolved has no market data for 2025-06-15 -> UNRESOLVED
    assert statuses["img_unresolved"] == AttachmentStatus.UNRESOLVED

    # Provenance recorded on every result; broker_time_conversion step
    # exists for results that reached the market-data check.
    for r in results:
        assert len(r["provenance"]) > 0
    attached_result = next(r for r in results if r["image_id"] == "img_attached")
    assert any(p["step"] == "broker_time_conversion" for p in attached_result["provenance"])

    # Report is written deterministically.
    out_path = tmp_path / "label_attachment.json"
    write_attachment_report(results, out_path)
    data = __import__("json").loads(out_path.read_text(encoding="utf-8"))
    assert data["symbol"] == "US500"
    assert data["broker_rule"] == "server = ET + 7 h (config/broker_time.yaml)"
    assert data["tolerance_bars"] == 5
    assert data["summary"]["total_eligible"] == 2
    assert data["summary"]["attached"] == 1
    assert data["summary"]["unresolved"] == 1
