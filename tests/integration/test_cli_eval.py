"""Integration tests: S7 evaluate/tune CLI guards and plumbing (synthetic data)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

import brooks_lab.application.evaluation as ev
from brooks_lab.application.evaluation import LoadedSplit
from brooks_lab.domain.evaluation import EvalSession, HumanEvent
from brooks_lab.engine import ENGINE_VERSION
from brooks_lab.engine.golden import bars_from_closes, flat_closes
from brooks_lab.infrastructure.eval_store import (
    append_eval_run,
    ensure_test_run_allowed,
    read_jsonl,
)
from brooks_lab.interfaces.cli import app


def _sessions(count: int = 4, split: str = "dev") -> list[EvalSession]:
    sessions: list[EvalSession] = []
    for index in range(count):
        bars = tuple(bars_from_closes(flat_closes(78, 100.0 + index, 0.2)))
        sessions.append(
            EvalSession(
                image_id=f"{split}-{index}",
                date=f"2026-01-{index + 2:02d}",
                split=split,
                day_type="trading_range",
                bars=bars,
                human_events=(HumanEvent(kind="spike", direction="bull", bar=10),),
                title_day_type="trading_range",
                source="test",
            )
        )
    return sessions


def test_eval_store_guards_one_test_run_per_engine_version(tmp_path: Path) -> None:
    runs = tmp_path / "runs.jsonl"
    ensure_test_run_allowed(runs, ENGINE_VERSION)
    append_eval_run(
        runs,
        split="dev",
        engine_version=ENGINE_VERSION,
        config_hash="dev-hash",
        taxonomy_version="1.3",
        artifact_path="artifacts/eval_dev.json",
        summary={"n_sessions": 1},
    )
    ensure_test_run_allowed(runs, ENGINE_VERSION)
    append_eval_run(
        runs,
        split="test",
        engine_version=ENGINE_VERSION,
        config_hash="test-hash",
        taxonomy_version="1.3",
        artifact_path="artifacts/eval_test.json",
        summary={"n_sessions": 1},
    )
    with pytest.raises(RuntimeError, match="already evaluated"):
        ensure_test_run_allowed(runs, ENGINE_VERSION)
    # A different engine version is a new candidate and still allowed.
    ensure_test_run_allowed(runs, "S7-engine-v1")
    records = read_jsonl(runs)
    assert len(records) == 2
    assert records[1]["split"] == "test"


def test_cli_evaluate_refuses_second_test_run_before_reading_data(tmp_path: Path) -> None:
    runs = tmp_path / "runs.jsonl"
    append_eval_run(
        runs,
        split="test",
        engine_version=ENGINE_VERSION,
        config_hash="h",
        taxonomy_version="1.3",
        artifact_path="artifacts/eval_test.json",
        summary={},
    )
    output = tmp_path / "should_not_exist.json"
    result = CliRunner().invoke(
        app,
        [
            "evaluate",
            "--split",
            "test",
            "--runs",
            str(runs),
            "--labels-dir",
            str(tmp_path / "missing_labels"),
            "--inventory",
            str(tmp_path / "missing_inventory.json"),
            "--output",
            str(output),
        ],
    )
    assert result.exit_code != 0
    assert "Refusing test run" in result.output
    assert "already evaluated" in result.output
    assert not output.exists()
    # The guard must fire before config/data loading errors.
    assert "No such file" not in result.output


def test_cli_evaluate_rejects_unknown_split() -> None:
    result = CliRunner().invoke(app, ["evaluate", "--split", "holdout"])
    assert result.exit_code != 0
    assert "split must be" in result.output


def test_cli_evaluate_dev_and_test_plumbing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    loaded_calls: list[str] = []

    def fake_loader(paths: Any, split: str, **kwargs: Any) -> LoadedSplit:
        del paths, kwargs
        loaded_calls.append(split)
        sessions = tuple(_sessions(2, split))
        return LoadedSplit(
            split=split,
            sessions=sessions,
            n_split_ids=len(sessions),
            n_labeled_resolved=len(sessions),
            excluded={},
            date_range=(sessions[0].date, sessions[-1].date),
            n_gold_sample_ids=8 if split == "test" else 0,
        )

    monkeypatch.setattr(ev, "load_eval_sessions", fake_loader)
    runs = tmp_path / "runs.jsonl"
    dev_artifact = tmp_path / "eval_dev.json"
    test_artifact = tmp_path / "eval_test.json"
    report = tmp_path / "EVAL_REPORT.md"
    common = [
        "--runs",
        str(runs),
        "--dev-artifact",
        str(dev_artifact),
        "--test-artifact",
        str(test_artifact),
        "--report",
        str(report),
        "--raw-dir",
        str(tmp_path),
        "--labels-dir",
        str(tmp_path),
        "--inventory",
        str(tmp_path / "inventory.json"),
        "--gold-sample",
        str(tmp_path / "gold.json"),
        "--title-map",
        str(tmp_path / "title.json"),
    ]

    dev_result = CliRunner().invoke(
        app,
        ["evaluate", "--split", "dev", "--output", str(dev_artifact), *common],
    )
    assert dev_result.exit_code == 0, dev_result.output
    assert "split=dev sessions=2" in dev_result.output
    assert dev_artifact.is_file()
    dev_payload = json.loads(dev_artifact.read_text(encoding="utf-8"))
    assert dev_payload["load"]["split"] == "dev"
    assert dev_payload["data"]["n_sessions"] == 2
    assert dev_payload["load"]["majority_day_type_source"] == "this split"
    assert "Not run yet" in report.read_text(encoding="utf-8")

    test_result = CliRunner().invoke(
        app,
        ["evaluate", "--split", "test", "--output", str(test_artifact), *common],
    )
    assert test_result.exit_code == 0, test_result.output
    assert "test split run consumed" in test_result.output
    assert test_artifact.is_file()
    test_payload = json.loads(test_artifact.read_text(encoding="utf-8"))
    assert test_payload["load"]["split"] == "test"
    assert test_payload["load"]["n_gold_sample_ids"] == 8
    assert test_payload["load"]["majority_day_type_source"] == "dev artifact"
    assert test_payload["events"]["baseline_majority_day_type"] == "trading_range"
    report_text = report.read_text(encoding="utf-8")
    assert "Test split (frozen Gold-Test sample)" in report_text
    assert "Logged test runs" in report_text
    records = read_jsonl(runs)
    assert [record["split"] for record in records] == ["dev", "test"]
    assert all(record["engine_version"] == ENGINE_VERSION for record in records)

    second = CliRunner().invoke(
        app,
        ["evaluate", "--split", "test", "--output", str(test_artifact), *common],
    )
    assert second.exit_code != 0
    assert "Refusing test run" in second.output
    assert loaded_calls == ["dev", "test"]


def test_cli_tune_has_no_split_option_and_runs_dev_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rejected = CliRunner().invoke(app, ["tune", "--split", "test"])
    assert rejected.exit_code != 0
    assert "--split" in rejected.output

    loaded_calls: list[str] = []

    def fake_loader(paths: Any, split: str, **kwargs: Any) -> LoadedSplit:
        del paths, kwargs
        loaded_calls.append(split)
        sessions = tuple(_sessions(4, "dev"))
        return LoadedSplit(
            split=split,
            sessions=sessions,
            n_split_ids=len(sessions),
            n_labeled_resolved=len(sessions),
            excluded={},
            date_range=(sessions[0].date, sessions[-1].date),
        )

    monkeypatch.setattr(ev, "load_eval_sessions", fake_loader)
    out_dir = tmp_path / "tuning"
    result = CliRunner().invoke(
        app,
        [
            "tune",
            "--output-dir",
            str(out_dir),
            "--max-trials",
            "1",
            "--folds",
            "2",
            "--labels-dir",
            str(tmp_path),
            "--inventory",
            str(tmp_path / "inventory.json"),
            "--gold-sample",
            str(tmp_path / "gold.json"),
            "--title-map",
            str(tmp_path / "title.json"),
            "--raw-dir",
            str(tmp_path),
        ],
    )
    assert result.exit_code == 0, result.output
    assert "trials=1" in result.output
    assert loaded_calls == ["dev"]
    assert (out_dir / "tune_trials.jsonl").is_file()
    assert (out_dir / "tune_best.json").is_file()
    assert not (tmp_path / "eval_test.json").exists()
