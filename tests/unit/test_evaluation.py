"""Unit tests for the S7 evaluation framework (synthetic, no market data)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import brooks_lab.application.evaluation as ev
from brooks_lab.application.eval_report import render_eval_report, summarize_for_log
from brooks_lab.application.evaluation import (
    EvalConfig,
    EvalPaths,
    _load_title_map,
    _map_human_event,
    _pt_time_to_bar_index,
    evaluate_sessions,
    load_eval_sessions,
    match_events,
)
from brooks_lab.domain.evaluation import (
    EngineEvent,
    EvalSession,
    HumanEvent,
    MatchCounts,
    accuracy_score,
    macro_f1,
    metric_dict,
    per_class_counts,
    percentile,
    precision_recall_f1,
    safe_div,
    wilson_interval,
)
from brooks_lab.domain.session_calendar import SessionCalendar
from brooks_lab.engine import Bar
from brooks_lab.engine.golden import bars_from_closes, flat_closes
from brooks_lab.infrastructure.engine_config import load_engine_config


def test_domain_metric_helpers_hand_computed() -> None:
    assert safe_div(3.0, 0.0) == 0.0
    assert precision_recall_f1(2, 1, 2) == pytest.approx((2 / 3, 1 / 2, 4 / 7))
    assert accuracy_score(["a", "b", "a"], ["a", "a", "a"]) == pytest.approx(2 / 3)
    assert accuracy_score([], []) == 0.0
    counts = per_class_counts(["a", "a", "b"], ["a", "b", "b"])
    assert counts["a"] == {"tp": 1, "fp": 0, "fn": 1, "support": 2}
    assert counts["b"] == {"tp": 1, "fp": 1, "fn": 0, "support": 1}
    # macro F1 = mean(F1_a=0.6667, F1_b=0.6667)
    assert macro_f1(["a", "a", "b"], ["a", "b", "b"]) == pytest.approx(2 / 3)
    assert percentile([1.0, 2.0, 3.0], 0.5) == pytest.approx(2.0)
    assert percentile([], 0.5) == 0.0

    low, high = wilson_interval(5, 10)  # type: ignore[misc]
    assert 0.0 <= low < 0.5 < high <= 1.0
    assert wilson_interval(0, 0) is None

    score = metric_dict(0.5, 5, successes=2, min_n=15)
    assert score["insufficient"] is True
    assert score["n"] == 5
    assert isinstance(score["ci95"], list)
    ok = metric_dict(0.8, 20, successes=16, min_n=15)
    assert ok["insufficient"] is False


def test_match_events_kind_tolerance_one_to_one_and_latency() -> None:
    human = [
        HumanEvent(kind="spike", direction="bull", bar=10),
        HumanEvent(kind="spike", direction="bear", bar=12),
        HumanEvent(kind="wedge", direction="bear", bar=30),
    ]
    engine = [
        EngineEvent("e1", "spike", "bull", "CONFIRMED", 11, 11, 0),
        EngineEvent("e2", "spike", "bear", "CONFIRMED", 20, 20, 0),
        EngineEvent("e3", "wedge", "bear", "CONFIRMED", 31, 31, 0),
        EngineEvent("e4", "channel", "bull", "CONFIRMED", 10, 10, 0),
    ]
    counts = match_events(human, engine, tolerance=5)
    # e1 matches spike@10 (distance 1, bull agrees); spike@12 has no match
    # within 5 (e2 is 8 away); wedge@30 matches e3 (latency +1); channel@10
    # is an extra prediction (wrong kind, not matched to spike).
    assert counts.tp == 2
    assert counts.fp == 2  # e2 and e4 unmatched
    assert counts.fn == 1  # spike@12
    assert counts.direction_agree == 2
    assert counts.direction_compared == 2
    assert counts.latencies == (1, 1)
    assert counts.support == 3
    assert counts.predicted == 4

    strict = match_events(human, engine, tolerance=0)
    assert strict.tp == 0


def test_time_axis_and_event_mapping() -> None:
    assert _pt_time_to_bar_index("06:30", 78) == 0
    assert _pt_time_to_bar_index("06:35", 78) == 1
    assert _pt_time_to_bar_index("12:55", 78) == 77
    assert _pt_time_to_bar_index("13:00", 78) is None
    assert _pt_time_to_bar_index("06:25", 78) is None
    assert _pt_time_to_bar_index("bad", 78) is None
    assert _pt_time_to_bar_index(None, 78) is None

    timed = SimpleNamespace(start_time=SimpleNamespace(time="06:30"), bar_index_hint=20)
    assert _map_human_event(timed, 78) == (0, False)
    hinted = SimpleNamespace(start_time=None, bar_index_hint=20)
    assert _map_human_event(hinted, 78) == (20, True)
    unmapped = SimpleNamespace(start_time=None, bar_index_hint=None)
    assert _map_human_event(unmapped, 78) == (None, False)
    bad_hint = SimpleNamespace(start_time=None, bar_index_hint=99)
    assert _map_human_event(bad_hint, 78) == (None, False)


def test_title_map_loader_prefers_non_null(tmp_path: Path) -> None:
    path = tmp_path / "title_map.json"
    path.write_text(
        json.dumps(
            {
                "records": [
                    {"image_id": "a", "day_type": None},
                    {"image_id": "a", "day_type": "trading_range"},
                    {"image_id": "b", "day_type": "broad_bull_channel"},
                    {"image_id": "", "day_type": "trading_range"},
                ]
            }
        ),
        encoding="utf-8",
    )
    assert _load_title_map(path) == {
        "a": "trading_range",
        "b": "broad_bull_channel",
    }
    assert _load_title_map(tmp_path / "missing.json") == {}


def _label(day_type: str, events: list[Any] | None = None) -> Any:
    return SimpleNamespace(
        day_type=SimpleNamespace(value=day_type),
        events=events or [],
        extraction_meta=SimpleNamespace(provider="test"),
    )


def _event(
    label: str = "spike",
    direction: str = "bull",
    *,
    start_time: str | None = None,
    hint: int | None = 10,
) -> Any:
    return SimpleNamespace(
        label=SimpleNamespace(value=label),
        direction=SimpleNamespace(value=direction),
        outcome=SimpleNamespace(value="success"),
        confidence=0.8,
        start_time=SimpleNamespace(time=start_time) if start_time is not None else None,
        bar_index_hint=hint,
    )


def _fake_bars(count: int = 78) -> list[Any]:
    return [
        SimpleNamespace(open=100.0, high=101.0, low=99.0, close=100.0, tick_volume=10)
        for _ in range(count)
    ]


def test_load_eval_sessions_split_separation_and_accounting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    labels_dir = tmp_path / "labels"
    labels_dir.mkdir()
    labels: dict[str, Any] = {
        "d1": _label("trading_range", [_event(hint=10), _event(start_time="06:30", hint=20)]),
        "d2": _label("broad_bull_channel"),
        "d3": _label("broad_bear_channel"),  # dated on/after test_start_date: not dev
        "d4": _label("trading_range"),
        "d5": _label("trading_range"),  # no market data
        "t1": _label("trading_range", [_event()]),
        "t2": _label("broad_bull_channel"),
        "t3": _label("trading_range"),  # gold label with unresolved date
        "t4": _label("trading_range"),  # unlabeled gold sample chart? not in labels
    }
    labels.pop("t4")
    for image_id in labels:
        (labels_dir / f"{image_id}.json").write_text("{}", encoding="utf-8")
    inventory = {
        "results": [
            {"image_id": "d1", "classification": "resolved", "normalized_date": "2026-01-05"},
            {"image_id": "d2", "classification": "resolved", "normalized_date": "2026-01-06"},
            {"image_id": "d3", "classification": "resolved", "normalized_date": "2026-01-09"},
            {"image_id": "d4", "classification": "resolved", "normalized_date": "2026-01-07"},
            {"image_id": "d5", "classification": "resolved", "normalized_date": "2026-01-02"},
            {"image_id": "t1", "classification": "resolved", "normalized_date": "2026-01-08"},
            {"image_id": "t2", "classification": "resolved", "normalized_date": "2026-01-09"},
            {"image_id": "t3", "classification": "unresolved", "normalized_date": None},
        ]
    }
    gold = {"items": [{"image_id": image_id} for image_id in ("t1", "t2", "t3", "t4")]}
    title_map = {
        "records": [
            {"image_id": "t1", "day_type": "trading_range"},
            {"image_id": "d1", "day_type": "trading_range"},
        ]
    }
    (tmp_path / "inventory.json").write_text(json.dumps(inventory), encoding="utf-8")
    (tmp_path / "gold.json").write_text(json.dumps(gold), encoding="utf-8")
    (tmp_path / "title.json").write_text(json.dumps(title_map), encoding="utf-8")

    calendar = SessionCalendar()
    # 2026-01-02 is a Friday; 2026-01-08/09 are Thu/Fri regular sessions.
    bars_by_day = {
        "2026-01-05": _fake_bars(78),
        "2026-01-06": _fake_bars(77),  # incomplete session
        "2026-01-07": _fake_bars(78),
        "2026-01-08": _fake_bars(78),
        "2026-01-09": _fake_bars(77),  # incomplete session
    }
    bars_by_key = {
        __import__("datetime").date.fromisoformat(key): value for key, value in bars_by_day.items()
    }

    loaded_ids: list[str] = []

    def fake_load_label(path: Path, migrations: object) -> Any:
        del migrations
        loaded_ids.append(path.stem)
        return labels[path.stem]

    class FakeRepo:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

    class FakeAttacher:
        def __init__(self, calendar_arg: object, repo: object) -> None:
            pass

        def rth_bars_by_et_date(self) -> dict[Any, list[Any]]:
            return bars_by_key

    monkeypatch.setattr(ev, "load_day_label", fake_load_label)
    monkeypatch.setattr(ev, "CsvMarketBarsRepository", FakeRepo)
    monkeypatch.setattr(ev, "LabelAttacher", FakeAttacher)

    paths = EvalPaths(
        labels_dir=labels_dir,
        inventory_path=tmp_path / "inventory.json",
        gold_sample_path=tmp_path / "gold.json",
        title_map_path=tmp_path / "title.json",
        raw_dir=tmp_path,
        migrations_path=tmp_path / "missing_migrations.yaml",
    )
    loaded_test = load_eval_sessions(
        paths,
        "test",
        test_start_date="2026-01-07",
        calendar=calendar,
        core_event_kinds=("spike",),
    )
    # Only gold-labeled ids are opened for test; t4 is unlabeled and t3 unresolved.
    assert sorted(loaded_ids) == ["t1", "t2", "t3"]
    assert loaded_test.n_gold_sample_ids == 4
    assert loaded_test.n_split_ids == 3
    assert loaded_test.n_labeled_resolved == 2
    assert loaded_test.excluded["unresolved_date"] == 1
    assert loaded_test.excluded["incomplete_session"] == 1
    assert [session.image_id for session in loaded_test.sessions] == ["t1"]
    session = loaded_test.sessions[0]
    assert session.split == "test"
    assert session.title_day_type == "trading_range"
    assert len(session.human_events) == 1
    assert session.human_events[0].kind == "spike"
    assert session.human_events[0].bar == 10
    assert session.human_events[0].approximate is True

    loaded_ids.clear()
    loaded_dev = load_eval_sessions(
        paths,
        "dev",
        test_start_date="2026-01-07",
        calendar=calendar,
        core_event_kinds=("spike",),
    )
    assert sorted(loaded_ids) == ["d1", "d2", "d5"]
    assert loaded_dev.n_split_ids == 3
    assert loaded_dev.n_labeled_resolved == 3
    assert loaded_dev.excluded["incomplete_session"] == 1
    assert loaded_dev.excluded["no_market_data"] == 1
    assert [item.image_id for item in loaded_dev.sessions] == ["d1"]
    dev_session = loaded_dev.sessions[0]
    assert dev_session.date == "2026-01-05"
    assert dev_session.day_type == "trading_range"
    # Event with start_time is exact; event with only hint is approximate and mapped.
    assert [(e.bar, e.approximate) for e in dev_session.human_events] == [
        (10, True),
        (0, False),
    ]

    with pytest.raises(ValueError):
        load_eval_sessions(
            paths,
            "other",
            test_start_date="2026-01-07",
            calendar=calendar,
        )


def _synthetic_sessions(count: int) -> list[EvalSession]:
    sessions: list[EvalSession] = []
    for index in range(count):
        start_day = 1 + (index % 20)
        closes = flat_closes(78, 100.0 + index, 0.2)
        bars = tuple(bars_from_closes(closes))
        sessions.append(
            EvalSession(
                image_id=f"id-{index}",
                date=f"2026-01-{start_day:02d}",
                split="dev",
                day_type="trading_range",
                bars=bars,
                human_events=(HumanEvent(kind="spike", direction="bull", bar=10 + index),),
                title_day_type="trading_range" if index % 2 == 0 else None,
                source="test",
            )
        )
    return sessions


def test_evaluate_sessions_reports_structure_cis_baselines_lifts() -> None:
    engine_config = load_engine_config()
    eval_config = EvalConfig(
        tolerance_bars=5,
        tolerances=(1, 3, 5),
        min_n=15,
        bootstrap_iterations=20,
        seed=7,
        checkpoints=("bar_12", "eod"),
        core_event_kinds=("spike",),
    )
    sessions = _synthetic_sessions(16)
    result = evaluate_sessions(
        engine_config,
        eval_config,
        sessions,
        split="dev",
        taxonomy_version_value="1.3",
    )
    assert result["split"] == "dev"
    assert result["engine_version"] == "S6-engine-v0"
    assert result["taxonomy_version"] == "1.3"
    data = result["data"]
    assert isinstance(data, dict)
    assert data["n_sessions"] == 16
    assert data["n_bars_min"] == 78
    assert data["human_core_events"] == 16

    day_type = result["day_type"]
    assert isinstance(day_type, dict)
    checkpoints = day_type["checkpoints"]
    assert isinstance(checkpoints, dict)
    for cp in ("bar_12", "eod"):
        row = checkpoints[cp]
        assert row["n"] == 16
        assert row["accuracy"]["insufficient"] is False
        assert row["accuracy"]["ci95"] is not None
        assert isinstance(row["macro_f1_ci95"], list)
        assert "lift_vs_majority" in row
        assert "lift_vs_title_prior" in row
    assert day_type["baseline_majority"]["majority_day_type"] == "trading_range"
    bronze = day_type["bronze_title_prior"]
    assert bronze["eod_title_vs_label_accuracy"]["n"] == 8
    assert bronze["note"].startswith("~0.7-0.8")

    events = result["events"]
    assert isinstance(events, dict)
    primary = events["primary"]
    tol = events["tolerances"]
    assert set(tol) == {"1", "3", "5"}
    assert primary["overall"]["f1_ci95"] is not None
    assert "lift_over_random_timing_f1" in primary
    assert primary["false_positives_per_day"]["n_sessions"] == 16
    assert events["flip_rate"]["n_labels"] >= 0
    assert "spike" in primary["per_kind"]
    random_base = events["random_timing_baseline"]["tolerances"]
    assert {"1", "3", "5"} == set(random_base)

    summary = summarize_for_log(result)
    assert summary["n_sessions"] == 16
    assert summary["event_f1"] is not None

    rendered = render_eval_report(result, None, runs=[])
    assert "Dev split" in rendered
    assert "Test split" in rendered
    assert "Not run yet" in rendered
    assert "macro-F1" in rendered
    assert "Lift over random" in rendered


def test_evaluate_sessions_marks_small_samples_insufficient() -> None:
    engine_config = load_engine_config()
    eval_config = EvalConfig(
        min_n=15,
        bootstrap_iterations=5,
        checkpoints=("eod",),
        core_event_kinds=("spike",),
    )
    result = evaluate_sessions(
        engine_config,
        eval_config,
        _synthetic_sessions(2),
        split="dev",
    )
    day_type = result["day_type"]
    assert day_type["checkpoints"]["eod"]["accuracy"]["insufficient"] is True
    assert day_type["checkpoints"]["eod"]["macro_f1_insufficient"] is True
    assert day_type["baseline_majority"]["checkpoints"]["eod"]["accuracy"]["insufficient"] is True


def test_evaluation_config_validation_and_hash() -> None:
    config = EvalConfig.from_mapping(
        {
            "tolerance_bars": 3,
            "tolerances": [1, 3],
            "min_n": 15,
            "bootstrap_iterations": 10,
            "seed": 1,
            "checkpoints": ["eod"],
            "core_event_kinds": ["spike"],
            "tune_folds": 2,
            "tune_max_trials": 2,
            "tune_grid": [{"swing_confirm_bars": 2}],
        }
    )
    assert config.tolerance_bars == 3
    assert config.tolerances == (1, 3)
    assert config.as_dict()["core_event_kinds"] == ["spike"]
    with pytest.raises(ValueError):
        EvalConfig.from_mapping({"min_n": 0})
    with pytest.raises(ValueError):
        EvalConfig.from_mapping({"checkpoints": []})
    with pytest.raises(ValueError):
        EvalConfig.from_mapping({"tolerances": [0]})
    with pytest.raises(ValueError):
        EvalConfig.from_mapping({"tune_grid": ["bad"]})


def test_synthetic_bars_helper_type() -> None:
    # Guard helper sanity: engine Bar tuple is used by evaluate_session.
    bar = bars_from_closes(flat_closes(2))[0]
    assert isinstance(bar, Bar)
    assert MatchCounts().support == 0
