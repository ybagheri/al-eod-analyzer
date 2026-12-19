"""Unit tests: duplicate manifest dates resolved by the trading calendar.

Decision 2026-12-19 (option (a) of `docs/CHECKPOINT_E2.md` §4.1): when the same
image content is listed under several filename dates, non-trading candidates
are dropped; remaining ties keep record order and are reported.
"""

from __future__ import annotations

import datetime
import json
from pathlib import Path

from brooks_lab.application.extraction import (
    BatchService,
    ExtractionPromptBuilder,
    resolve_manifest_dates,
)
from brooks_lab.domain.imaging import ImageRecord, Manifest
from brooks_lab.infrastructure.taxonomy import load_taxonomy

REPO = Path(__file__).resolve().parents[2]
TAXONOMY = load_taxonomy(REPO / "config" / "taxonomy.yaml")
BUILDER = ExtractionPromptBuilder(REPO / "config" / "prompts" / "extract_v3.md", TAXONOMY)


def _rec(image_id: str, filename: str, date: str | None) -> ImageRecord:
    return ImageRecord(
        image_id=image_id,
        filename=filename,
        sha256="0" * 64,
        date=datetime.date.fromisoformat(date) if date else None,
    )


def test_single_date_is_unchanged() -> None:
    records = [_rec("aaa", "x_2026-06-05.jpg", "2026-06-05")]
    canonical, ties, warnings = resolve_manifest_dates(records)
    assert canonical == {"aaa": datetime.date(2026, 6, 5)}
    assert ties == {}
    assert warnings == []


def test_weekend_candidate_is_dropped() -> None:
    # 2026-06-07 is a Sunday; 2026-06-05 is a Friday session.
    records = [
        _rec("bbb", "chart_2026-06-07.jpg", "2026-06-07"),
        _rec("bbb", "chart_2026-06-05.jpg", "2026-06-05"),
    ]
    canonical, ties, warnings = resolve_manifest_dates(records)
    assert canonical["bbb"] == datetime.date(2026, 6, 5)
    assert ties == {}
    assert any("dropped non-trading manifest date" in w for w in warnings)


def test_two_trading_candidates_tie_is_reported_first_kept() -> None:
    records = [
        _rec("ccc", "chart_2026-06-10.jpg", "2026-06-10"),
        _rec("ccc", "chart_2026-06-11.jpg", "2026-06-11"),
    ]
    canonical, ties, warnings = resolve_manifest_dates(records)
    assert canonical["ccc"] == datetime.date(2026, 6, 10)
    assert ties == {
        "ccc": [datetime.date(2026, 6, 10), datetime.date(2026, 6, 11)],
    }
    assert warnings == []


def test_missing_date_stays_none() -> None:
    canonical, ties, _ = resolve_manifest_dates([_rec("ddd", "chart_unknown.jpg", None)])
    assert canonical == {"ddd": None}
    assert ties == {}


def test_batch_candidates_use_canonical_date(tmp_path: Path) -> None:
    manifest = Manifest(
        records=[
            _rec("eee", "a_2026-06-07.jpg", "2026-06-07"),
            _rec("eee", "b_2026-06-05.jpg", "2026-06-05"),
        ]
    )
    service = BatchService(
        manifest=manifest,
        labels_dir=tmp_path / "labels",
        queue_dir=tmp_path / "queue",
        history_dir=tmp_path / "history",
        prompt_builder=BUILDER,
        provider="file",
        model_id="manual",
    )
    requests = service.candidates()
    assert len(requests) == 1
    assert requests[0].date_iso == "2026-06-05"
    prompt = requests[0].prompt
    assert "2026-06-05" in prompt and "2026-06-07" not in prompt


def test_batch_candidates_no_duplicate_prompt(tmp_path: Path) -> None:
    manifest = Manifest(
        records=[
            _rec("fff", "a_2026-06-10.jpg", "2026-06-10"),
            _rec("fff", "b_2026-06-11.jpg", "2026-06-11"),
        ]
    )
    service = BatchService(
        manifest=manifest,
        labels_dir=tmp_path / "labels",
        queue_dir=tmp_path / "queue",
        history_dir=tmp_path / "history",
        prompt_builder=BUILDER,
        provider="file",
        model_id="manual",
    )
    requests = service.candidates()
    assert len(requests) == 1
    assert json.dumps(requests[0].date_iso) == '"2026-06-10"'
