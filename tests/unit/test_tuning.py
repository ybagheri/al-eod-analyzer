"""Unit tests for the S7 dev-only tuning harness."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from brooks_lab.application.evaluation import EvalConfig
from brooks_lab.application.tuning import (
    candidate_configs,
    date_blocks,
    load_trial_counts,
    run_tuning,
    score_engine_config,
)
from brooks_lab.domain.evaluation import EvalSession, HumanEvent
from brooks_lab.engine.golden import bars_from_closes, flat_closes
from brooks_lab.infrastructure.engine_config import load_engine_config


def _sessions(count: int = 9) -> list[EvalSession]:
    sessions: list[EvalSession] = []
    for index in range(count):
        day = 1 + index % 3  # 3 dates, 3 sessions per date
        bars = tuple(bars_from_closes(flat_closes(78, 100.0 + index, 0.2)))
        sessions.append(
            EvalSession(
                image_id=f"tune-{index}",
                date=f"2026-02-{day:02d}",
                split="dev",
                day_type="trading_range",
                bars=bars,
                human_events=(HumanEvent(kind="spike", direction="bull", bar=12),),
                source="test",
            )
        )
    return sessions


def test_date_blocks_keep_same_date_together_and_are_contiguous() -> None:
    sessions = _sessions(9)
    blocks = date_blocks(sessions, 3)
    assert len(blocks) == 3
    assert all(blocks)
    seen_dates: dict[str, int] = {}
    for index, block in enumerate(blocks):
        for session in block:
            previous = seen_dates.setdefault(session.date, index)
            assert previous == index
    # Date blocks must be contiguous (no interleaving dates across folds).
    ordered_dates = [min(item.date for item in block) for block in blocks]
    assert ordered_dates == sorted(ordered_dates)
    assert date_blocks([], 2) == [[], []]


def test_candidate_configs_deduplicates_and_skips_invalid() -> None:
    base = load_engine_config()
    grid = [
        {"swing_confirm_bars": 1},
        {},
        {"swing_confirm_bars": 1},
        {"swing_confirm_bars": -3},
        {"channel_min_overlap_pct": 150.0},
    ]
    candidates = candidate_configs(base, grid, max_trials=10)
    assert len(candidates) == 2
    assert candidates[0][0] == {"swing_confirm_bars": 1}
    assert candidates[1][0] == {}
    assert len(candidate_configs(base, grid, max_trials=1)) == 1
    assert candidate_configs(base, [], max_trials=2)[0][0] == {}


def test_run_tuning_logs_all_trials_and_writes_best(tmp_path: Path) -> None:
    base = load_engine_config()
    eval_config = EvalConfig(
        tolerance_bars=5,
        tolerances=(1, 3, 5),
        min_n=15,
        bootstrap_iterations=5,
        seed=11,
        checkpoints=("bar_12", "eod"),
        core_event_kinds=("spike",),
        tune_folds=2,
        tune_max_trials=2,
        tune_grid=({"swing_confirm_bars": 1}, {"swing_confirm_bars": 3}),
    )
    sessions = _sessions(9)
    payload = run_tuning(base, eval_config, sessions, out_dir=tmp_path)
    assert payload["n_trials"] == 2
    assert payload["folds"] == 2
    best = payload["best"]
    assert isinstance(best, dict)
    assert best["overrides"] in ({"swing_confirm_bars": 1}, {"swing_confirm_bars": 3})

    trials_path = tmp_path / "tune_trials.jsonl"
    lines = [line for line in trials_path.read_text(encoding="utf-8").splitlines() if line]
    assert len(lines) == 2
    records = [json.loads(line) for line in lines]
    for record in records:
        assert record["run_id"] == payload["run_id"]
        assert len(record["folds"]) == 2
        assert record["full_dev"]["n_sessions"] == 9
        assert record["objective"] == "cv_mean_event_f1 (dev only)"
    counts = load_trial_counts(trials_path)
    assert counts == {payload["run_id"]: 2}

    best_path = tmp_path / "tune_best.json"
    saved = json.loads(best_path.read_text(encoding="utf-8"))
    assert saved["run_id"] == payload["run_id"]
    assert saved["base_config_hash"] == payload["base_config_hash"]
    assert "not modified automatically" in saved["note"]
    assert "Test split was not read" in saved["note"]
    assert load_trial_counts(tmp_path / "missing.jsonl") == {}


def test_run_tuning_rejects_bad_inputs(tmp_path: Path) -> None:
    base = load_engine_config()
    eval_config = EvalConfig(
        tune_folds=1,
        tune_grid=({"swing_confirm_bars": 1},),
    )
    with pytest.raises(ValueError):
        run_tuning(base, eval_config, [], out_dir=tmp_path)
    with pytest.raises(ValueError):
        run_tuning(base, eval_config, _sessions(3), out_dir=tmp_path)
    with pytest.raises(ValueError):
        run_tuning(base, eval_config, _sessions(3), out_dir=tmp_path, folds=1)
    with pytest.raises(ValueError):
        run_tuning(base, eval_config, _sessions(3), out_dir=tmp_path, max_trials=0)
    empty_grid = EvalConfig(tune_folds=2, tune_grid=())
    payload = run_tuning(base, empty_grid, _sessions(3), out_dir=tmp_path)
    assert payload["n_trials"] == 1
    assert payload["best"]["overrides"] == {}


def test_score_engine_config_returns_trial_score() -> None:
    base = load_engine_config()
    eval_config = EvalConfig(
        min_n=15,
        bootstrap_iterations=5,
        checkpoints=("eod",),
        core_event_kinds=("spike",),
    )
    score = score_engine_config(base, _sessions(9), eval_config)
    payload = score.to_dict()
    assert payload["n_sessions"] == 9
    assert 0.0 <= payload["event_precision"] <= 1.0
    assert 0.0 <= payload["event_recall"] <= 1.0
    assert 0.0 <= payload["day_type_accuracy_eod"] <= 1.0
