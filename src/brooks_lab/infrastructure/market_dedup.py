"""S4.2: Deterministic deduplication and sanity checks for M5 market bars.

Operates strictly in the derived processing layer. Raw CSV files are never
modified. Duplicate bars are detected by (symbol, timestamp_server); when two
bars share the same key, they are compared field-by-field:

* Identical duplicates -> consolidated (one kept, others recorded as removed)
* Conflicting duplicates (any OHLC/volume/spread differs) -> both kept,
  flagged as conflicting; never silently resolved

Deduplication keeps the first occurrence by file order (deterministic).
A full audit record of every removed or flagged row is written to artifacts.
"""

from __future__ import annotations

import csv
import json
import logging
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from brooks_lab.domain.session_calendar import SessionCalendar
from brooks_lab.infrastructure.market_bars import (
    TIME_FORMAT,
    Bar,
    CsvMarketBarsRepository,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class DuplicateRecord:
    """One duplicate bar found during deduplication."""

    line_number: int
    symbol: str
    timestamp_server: datetime
    open: float
    high: float
    low: float
    close: float
    tick_volume: int
    real_volume: int
    spread: int
    is_identical: bool
    kept_line: int


@dataclass(frozen=True, slots=True)
class SanityReport:
    """Result of market data sanity validation."""

    symbol: str
    file: str
    sha256: str
    raw_n_rows: int
    deduped_n_rows: int
    n_duplicates_removed: int
    n_conflicting_kept: int
    duplicates: list[DuplicateRecord]
    n_complete_sessions: int
    n_missing_bars: int
    n_holidays: int
    n_half_days: int
    gaps_over_3_days: list[dict[str, object]]
    missing_weekdays: list[str]
    first_ts: datetime | None
    last_ts: datetime | None
    raw_preserved: bool
    session_validation_authoritative: bool = False
    session_validation_reason: str = (
        "broker-time conversion from S3 not applied; "
        "raw broker-server timestamps compared directly against US RTH calendar"
    )

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": 1,
            "symbol": self.symbol,
            "file": self.file,
            "sha256": self.sha256,
            "raw_n_rows": self.raw_n_rows,
            "deduped_n_rows": self.deduped_n_rows,
            "n_duplicates_removed": self.n_duplicates_removed,
            "n_conflicting_kept": self.n_conflicting_kept,
            "duplicates": [
                {
                    "line_number": d.line_number,
                    "symbol": d.symbol,
                    "timestamp_server": d.timestamp_server.isoformat(sep=" "),
                    "open": d.open,
                    "high": d.high,
                    "low": d.low,
                    "close": d.close,
                    "tick_volume": d.tick_volume,
                    "real_volume": d.real_volume,
                    "spread": d.spread,
                    "is_identical": d.is_identical,
                    "kept_line": d.kept_line,
                }
                for d in self.duplicates
            ],
            "n_complete_sessions": self.n_complete_sessions,
            "n_missing_bars": self.n_missing_bars,
            "n_holidays": self.n_holidays,
            "n_half_days": self.n_half_days,
            "gaps_over_3_days": self.gaps_over_3_days,
            "missing_weekdays": self.missing_weekdays,
            "first_ts": self.first_ts.isoformat(sep=" ") if self.first_ts else None,
            "last_ts": self.last_ts.isoformat(sep=" ") if self.last_ts else None,
            "raw_preserved": self.raw_preserved,
            "session_validation_authoritative": self.session_validation_authoritative,
            "session_validation_reason": self.session_validation_reason,
        }


class MarketDataSanity:
    """Validates and deduplicates M5 market data in the derived layer.

    Raw CSV files are never written to. Deduplication produces a derived
    bar sequence and an auditable record of removed/flagged rows.
    """

    def __init__(
        self,
        raw_dir: Path,
        calendar: SessionCalendar,
    ) -> None:
        self.raw_dir = raw_dir
        self.calendar = calendar
        self._repository = CsvMarketBarsRepository(raw_dir)

    # -- public API -------------------------------------------------------

    def validate_symbol(self, symbol: str) -> SanityReport:
        """Run full sanity validation on one symbol's market data."""
        self._repository._load()
        bars = self._repository._by_symbol.get(symbol, [])

        if not bars:
            return self._empty_report(symbol)

        seen: dict[datetime, tuple[int, Bar]] = {}
        duplicates: list[DuplicateRecord] = []
        deduped_bars: list[Bar] = []
        conflicting_kept = 0

        csv_path = self.raw_dir / f"rates_{symbol}_M5.csv"
        line_to_bar: dict[int, Bar] = {}
        with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            line_no = 1
            for row in reader:
                line_no += 1
                try:
                    bar = Bar(
                        symbol=symbol,
                        timestamp_server=datetime.strptime(row["time_server"].strip(), TIME_FORMAT),
                        open=float(row["open"]),
                        high=float(row["high"]),
                        low=float(row["low"]),
                        close=float(row["close"]),
                        tick_volume=int(row["tick_volume"]),
                        real_volume=int(row["real_volume"]),
                        spread=int(row["spread"]),
                    )
                except (KeyError, ValueError, TypeError):
                    continue
                line_to_bar[line_no] = bar

        for line_no in sorted(line_to_bar):
            bar = line_to_bar[line_no]
            if bar.timestamp_server in seen:
                prev_line, prev_bar = seen[bar.timestamp_server]
                if self._bars_identical(bar, prev_bar):
                    duplicates.append(
                        DuplicateRecord(
                            line_number=line_no,
                            symbol=bar.symbol,
                            timestamp_server=bar.timestamp_server,
                            open=bar.open,
                            high=bar.high,
                            low=bar.low,
                            close=bar.close,
                            tick_volume=bar.tick_volume,
                            real_volume=bar.real_volume,
                            spread=bar.spread,
                            is_identical=True,
                            kept_line=prev_line,
                        )
                    )
                else:
                    conflicting_kept += 1
                    duplicates.append(
                        DuplicateRecord(
                            line_number=line_no,
                            symbol=bar.symbol,
                            timestamp_server=bar.timestamp_server,
                            open=bar.open,
                            high=bar.high,
                            low=bar.low,
                            close=bar.close,
                            tick_volume=bar.tick_volume,
                            real_volume=bar.real_volume,
                            spread=bar.spread,
                            is_identical=False,
                            kept_line=prev_line,
                        )
                    )
                    deduped_bars.append(bar)
            else:
                seen[bar.timestamp_server] = (line_no, bar)
                deduped_bars.append(bar)

        days: dict[date, list[Bar]] = {}
        for bar in deduped_bars:
            days.setdefault(bar.timestamp_server.date(), []).append(bar)

        n_complete_sessions = 0
        n_missing_bars = 0
        n_holidays = 0
        n_half_days = 0
        sorted_days = sorted(days)

        for day in sorted_days:
            kind = self.calendar.session_kind(day)
            if kind == "closed":
                n_holidays += 1
                continue
            expected = self.calendar.bar_count(day)
            actual = len(days[day])
            if kind == "half":
                n_half_days += 1
            if actual == expected:
                n_complete_sessions += 1
            else:
                n_missing_bars += abs(expected - actual)

        cov = self._repository.coverage(symbol)

        import hashlib

        sha = ""
        if csv_path.exists():
            sha = hashlib.sha256(csv_path.read_bytes()).hexdigest()

        return SanityReport(
            symbol=symbol,
            file=f"rates_{symbol}_M5.csv",
            sha256=sha,
            raw_n_rows=len(line_to_bar),
            deduped_n_rows=len(deduped_bars),
            n_duplicates_removed=len([d for d in duplicates if d.is_identical]),
            n_conflicting_kept=conflicting_kept,
            duplicates=duplicates,
            n_complete_sessions=n_complete_sessions,
            n_missing_bars=n_missing_bars,
            n_holidays=n_holidays,
            n_half_days=n_half_days,
            gaps_over_3_days=cov.gaps_over_3_days if cov else [],
            missing_weekdays=cov.missing_weekdays if cov else [],
            first_ts=bars[0].timestamp_server,
            last_ts=bars[-1].timestamp_server,
            raw_preserved=True,
        )

    def _empty_report(self, symbol: str) -> SanityReport:
        return SanityReport(
            symbol=symbol,
            file=f"rates_{symbol}_M5.csv",
            sha256="",
            raw_n_rows=0,
            deduped_n_rows=0,
            n_duplicates_removed=0,
            n_conflicting_kept=0,
            duplicates=[],
            n_complete_sessions=0,
            n_missing_bars=0,
            n_holidays=0,
            n_half_days=0,
            gaps_over_3_days=[],
            missing_weekdays=[],
            first_ts=None,
            last_ts=None,
            raw_preserved=True,
        )

    @staticmethod
    def _bars_identical(a: Bar, b: Bar) -> bool:
        return (
            a.open == b.open
            and a.high == b.high
            and a.low == b.low
            and a.close == b.close
            and a.tick_volume == b.tick_volume
            and a.real_volume == b.real_volume
            and a.spread == b.spread
        )

    def write_report(self, report: SanityReport, out_path: Path) -> None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    def write_duplicate_audit(self, report: SanityReport, out_path: Path) -> None:
        """Write an auditable record of every removed/flagged duplicate row."""
        audit: dict[str, object] = {
            "schema_version": 1,
            "symbol": report.symbol,
            "note": "Deterministic deduplication audit. Raw CSV files are unchanged. "
            "Identical duplicates are consolidated (first occurrence kept). "
            "Conflicting duplicates are both kept and flagged.",
            "raw_preserved": report.raw_preserved,
            "n_duplicates_removed": report.n_duplicates_removed,
            "n_conflicting_kept": report.n_conflicting_kept,
            "duplicates": [
                {
                    "line_number": d.line_number,
                    "timestamp_server": d.timestamp_server.isoformat(sep=" "),
                    "is_identical": d.is_identical,
                    "kept_line": d.kept_line,
                    "disposition": (
                        "removed_identical_duplicate" if d.is_identical else "conflicting_both_kept"
                    ),
                }
                for d in report.duplicates
            ],
        }
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(audit, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
