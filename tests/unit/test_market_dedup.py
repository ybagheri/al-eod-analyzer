"""Unit tests for src/brooks_lab/infrastructure/market_dedup.py (S4.2).

All fixtures are synthetic CSVs written into ``tmp_path``; the real
``data/market/raw/rates_US500_M5.csv`` is never touched.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from brooks_lab.domain.session_calendar import SessionCalendar
from brooks_lab.infrastructure.market_dedup import MarketDataSanity

HEADER = "time_server,open,high,low,close,tick_volume,real_volume,spread"
SYMBOL = "US500"
SESSION_BARS = 78  # 09:30-16:00 regular session on M5


def _row(ts: datetime, close: float) -> str:
    return ",".join(
        [
            ts.strftime("%Y-%m-%d %H:%M:%S"),
            "100.00",
            "101.00",
            "99.00",
            f"{close:.2f}",
            "10",
            "10",
            "1",
        ]
    )


def _regular_session_rows(start: datetime) -> list[str]:
    return [_row(start + timedelta(minutes=5 * i), 100.0 + 0.01 * i) for i in range(SESSION_BARS)]


def _write_csv(tmp_path: Path, rows: list[str]) -> Path:
    path = tmp_path / "rates_US500_M5.csv"
    path.write_text("\n".join([HEADER, *rows]) + "\n", encoding="utf-8")
    return path


def test_validate_symbol_dedup_and_session_completeness(tmp_path: Path) -> None:
    base = datetime(2024, 1, 3, 9, 30)  # Wednesday, regular session
    rows = _regular_session_rows(base)
    # Identical duplicate of the 6th bar (first occurrence line 7 -> duplicate line 80).
    rows.append(_row(base + timedelta(minutes=25), 100.05))
    # Saturday bar (closed session) -> holiday bucket; first occurrence line 81.
    rows.append(_row(datetime(2024, 1, 6, 10, 0), 101.00))
    # Conflicting duplicate of the Saturday bar (line 82 -> kept line 81); Saturday is
    # closed so it stays in the holiday bucket and does not inflate any session count.
    rows.append(_row(datetime(2024, 1, 6, 10, 0), 999.00))
    # Thursday partial session (10 bars -> missing bars).
    rows.extend(_regular_session_rows(datetime(2024, 1, 4, 9, 30))[:10])
    # Malformed row -> silently skipped.
    rows.append("bad,row")

    csv_path = _write_csv(tmp_path, rows)
    report = MarketDataSanity(csv_path.parent, SessionCalendar()).validate_symbol(SYMBOL)

    assert report.raw_n_rows == len(rows) - 1  # malformed row skipped
    assert report.n_duplicates_removed == 1
    assert report.n_conflicting_kept == 1
    assert report.deduped_n_rows == report.raw_n_rows - report.n_duplicates_removed
    assert report.n_complete_sessions == 1
    assert report.n_missing_bars == SESSION_BARS - 10
    assert report.n_holidays == 1
    assert report.n_half_days == 0
    assert report.raw_preserved is True
    assert report.first_ts == datetime(2024, 1, 3, 9, 30)
    assert report.last_ts == datetime(2024, 1, 4, 10, 15)
    assert len(report.sha256) == 64
    # Coverage-derived fields (gaps / missing weekdays).
    assert report.gaps_over_3_days == []
    assert report.missing_weekdays == ["2024-01-05"]
    # Session validation is raw diagnostic only; broker-time conversion not applied.
    assert report.session_validation_authoritative is False
    assert "broker-time conversion from S3 not applied" in report.session_validation_reason

    identical = [d for d in report.duplicates if d.is_identical]
    conflicting = [d for d in report.duplicates if not d.is_identical]
    assert len(identical) == 1
    assert identical[0].line_number == 80
    assert identical[0].kept_line == 7
    assert len(conflicting) == 1
    assert conflicting[0].line_number == 82
    assert conflicting[0].kept_line == 81
    assert conflicting[0].close == 999.00


def test_validate_symbol_unknown_symbol_empty_report(tmp_path: Path) -> None:
    _write_csv(tmp_path, [_row(datetime(2024, 1, 3, 9, 30), 100.0)])
    report = MarketDataSanity(tmp_path, SessionCalendar()).validate_symbol("ZZZ")
    assert report.raw_n_rows == 0
    assert report.deduped_n_rows == 0
    assert report.n_duplicates_removed == 0
    assert report.n_conflicting_kept == 0
    assert report.n_complete_sessions == 0
    assert report.first_ts is None
    assert report.last_ts is None
    assert report.sha256 == ""
    assert report.raw_preserved is True
    assert report.session_validation_authoritative is False
    assert "broker-time conversion from S3 not applied" in report.session_validation_reason


def test_write_report_and_duplicate_audit(tmp_path: Path) -> None:
    base = datetime(2024, 1, 3, 9, 30)
    rows = _regular_session_rows(base)
    rows.append(_row(base + timedelta(minutes=25), 100.05))  # identical duplicate
    csv_path = _write_csv(tmp_path, rows)
    sanity = MarketDataSanity(csv_path.parent, SessionCalendar())
    report = sanity.validate_symbol(SYMBOL)

    out_dir = tmp_path / "out"
    sanity.write_report(report, out_dir / "data_sanity_US500.json")
    sanity.write_duplicate_audit(report, out_dir / "duplicate_audit_US500.json")

    assert (out_dir / "data_sanity_US500.json").is_file()
    assert (out_dir / "duplicate_audit_US500.json").is_file()
    audit = out_dir / "duplicate_audit_US500.json"
    text = audit.read_text(encoding="utf-8")
    assert "removed_identical_duplicate" in text
    assert '"line_number": 80' in text
    assert '"kept_line": 7' in text
