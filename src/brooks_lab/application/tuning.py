"""S7 tuning harness: dev-only grid search with date-blocked CV and full logging.

The harness never reads the test split.  Every trial is logged to
``artifacts/tune_trials.jsonl`` (no unreported trials), and the best candidate
is written to ``artifacts/tune_best.json`` for a human decision.  The current
``config/default.yaml`` is never modified automatically.
"""

from __future__ import annotations

import json
import statistics
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from brooks_lab.application.evaluation import (
    EvalConfig,
    SessionEvaluation,
    engine_config_hash,
    evaluate_session,
    match_events,
)
from brooks_lab.domain.evaluation import (
    EngineEvent,
    EvalSession,
    HumanEvent,
    MatchCounts,
    accuracy_score,
    macro_f1,
    precision_recall_f1,
)
from brooks_lab.engine import EngineConfig
from brooks_lab.infrastructure.eval_store import append_jsonl, write_json_artifact


@dataclass(frozen=True, slots=True)
class TrialScore:
    """Compact dev-only score for one configuration."""

    n_sessions: int
    day_type_accuracy_eod: float
    day_type_macro_f1_eod: float
    event_precision: float
    event_recall: float
    event_f1: float
    tp: int
    fp: int
    fn: int

    def to_dict(self) -> dict[str, object]:
        return {
            "n_sessions": self.n_sessions,
            "day_type_accuracy_eod": round(self.day_type_accuracy_eod, 6),
            "day_type_macro_f1_eod": round(self.day_type_macro_f1_eod, 6),
            "event_precision": round(self.event_precision, 6),
            "event_recall": round(self.event_recall, 6),
            "event_f1": round(self.event_f1, 6),
            "tp": self.tp,
            "fp": self.fp,
            "fn": self.fn,
        }


def _score_evaluations(
    evaluations: Sequence[SessionEvaluation],
    eval_config: EvalConfig,
) -> TrialScore:
    truths: list[str] = []
    preds: list[str] = []
    overall = MatchCounts()
    kinds = set(eval_config.core_event_kinds)
    for evaluation in evaluations:
        predicted = evaluation.day_types.get("eod")
        if predicted is not None:
            truths.append(evaluation.session.day_type)
            preds.append(predicted)
        human_by_kind: dict[str, list[HumanEvent]] = defaultdict(list)
        for event in evaluation.session.human_events:
            if event.kind in kinds:
                human_by_kind[event.kind].append(event)
        engine_by_kind: dict[str, list[EngineEvent]] = defaultdict(list)
        for state in evaluation.states:
            if state.kind in kinds and state.status == "CONFIRMED":
                engine_by_kind[state.kind].append(state)
        for kind in sorted(kinds):
            counts = match_events(
                human_by_kind.get(kind, []),
                engine_by_kind.get(kind, []),
                eval_config.tolerance_bars,
            )
            overall = MatchCounts(
                tp=overall.tp + counts.tp,
                fp=overall.fp + counts.fp,
                fn=overall.fn + counts.fn,
            )
    precision, recall, f1 = precision_recall_f1(overall.tp, overall.fp, overall.fn)
    return TrialScore(
        n_sessions=len(evaluations),
        day_type_accuracy_eod=accuracy_score(truths, preds),
        day_type_macro_f1_eod=macro_f1(truths, preds),
        event_precision=precision,
        event_recall=recall,
        event_f1=f1,
        tp=overall.tp,
        fp=overall.fp,
        fn=overall.fn,
    )


def score_engine_config(
    engine_config: EngineConfig,
    sessions: Sequence[EvalSession],
    eval_config: EvalConfig,
) -> TrialScore:
    """Evaluate one config on dev sessions (no bootstrap; fast tuning score)."""
    evaluations = [evaluate_session(engine_config, session) for session in sessions]
    return _score_evaluations(evaluations, eval_config)


def date_blocks(sessions: Sequence[EvalSession], folds: int) -> list[list[EvalSession]]:
    """Partition sessions into contiguous date blocks (same date stays in one block)."""
    dates = sorted({session.date for session in sessions})
    if not dates:
        return [[] for _ in range(folds)]
    blocks: list[list[EvalSession]] = [[] for _ in range(folds)]
    date_to_fold = {
        day: min(folds - 1, index * folds // len(dates)) for index, day in enumerate(dates)
    }
    for session in sessions:
        blocks[date_to_fold[session.date]].append(session)
    return blocks


def candidate_configs(
    base: EngineConfig,
    grid: Sequence[Mapping[str, object]],
    *,
    max_trials: int,
) -> list[tuple[dict[str, object], EngineConfig]]:
    """Build validated candidate configs from the grid (deterministic order)."""
    entries: list[Mapping[str, object]] = list(grid) if grid else [{}]
    base_dict = base.as_dict()
    candidates: list[tuple[dict[str, object], EngineConfig]] = []
    seen: set[str] = set()
    for overrides in entries:
        if len(candidates) >= max_trials:
            break
        merged: dict[str, object] = dict(base_dict)
        merged.update(overrides)
        try:
            config = EngineConfig.from_mapping(merged)
        except ValueError:
            continue
        config_hash = engine_config_hash(config)
        if config_hash in seen:
            continue
        seen.add(config_hash)
        candidates.append((dict(overrides), config))
    return candidates


def run_tuning(
    base_config: EngineConfig,
    eval_config: EvalConfig,
    dev_sessions: Sequence[EvalSession],
    *,
    out_dir: Path,
    max_trials: int | None = None,
    folds: int | None = None,
) -> dict[str, object]:
    """Run dev-only date-blocked CV tuning and log every trial."""
    limit = eval_config.tune_max_trials if max_trials is None else max_trials
    n_folds = eval_config.tune_folds if folds is None else folds
    if limit < 1:
        raise ValueError("max_trials must be >= 1")
    if n_folds < 2:
        raise ValueError("folds must be >= 2")
    if not dev_sessions:
        raise ValueError("no dev sessions loaded; run dev evaluation first")
    blocks = date_blocks(dev_sessions, n_folds)
    candidates = candidate_configs(base_config, eval_config.tune_grid, max_trials=limit)
    if not candidates:
        raise ValueError("no valid candidate configs in eval.tune_grid")
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    trials_path = out_dir / "tune_trials.jsonl"
    records: list[dict[str, object]] = []
    for index, (overrides, config) in enumerate(candidates):
        fold_scores = [
            score_engine_config(config, block, eval_config).to_dict() for block in blocks
        ]
        fold_f1 = [
            cast(float, cast_score["event_f1"])
            for cast_score in fold_scores
            if cast_score["n_sessions"]
        ]
        fold_day = [
            cast(float, cast_score["day_type_accuracy_eod"])
            for cast_score in fold_scores
            if cast_score["n_sessions"]
        ]
        full = score_engine_config(config, dev_sessions, eval_config)
        mean_f1 = statistics.mean(fold_f1) if fold_f1 else 0.0
        mean_day = statistics.mean(fold_day) if fold_day else 0.0
        record: dict[str, object] = {
            "run_id": run_id,
            "trial": index,
            "overrides": overrides,
            "config_hash": engine_config_hash(config),
            "folds": fold_scores,
            "cv_mean_event_f1": round(mean_f1, 6),
            "cv_mean_day_type_accuracy_eod": round(mean_day, 6),
            "full_dev": full.to_dict(),
            "objective": "cv_mean_event_f1 (dev only)",
        }
        append_jsonl(trials_path, record)
        records.append(record)
    best = sorted(
        records,
        key=lambda item: (
            -float(cast_any(item["cv_mean_event_f1"])),
            -float(cast_any(item["cv_mean_day_type_accuracy_eod"])),
            int(cast_any(item["trial"])),
        ),
    )[0]
    best_payload: dict[str, object] = {
        "schema_version": 1,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "run_id": run_id,
        "base_config_hash": engine_config_hash(base_config),
        "objective": "dev-only date-blocked CV mean event F1 at primary tolerance",
        "n_trials": len(records),
        "folds": n_folds,
        "best": best,
        "note": (
            "Best candidate is advisory only; config/default.yaml is not modified automatically. "
            "Test split was not read."
        ),
    }
    write_json_artifact(out_dir / "tune_best.json", best_payload)
    return best_payload


def cast_any(value: object) -> Any:
    return value


def cast_score(value: object) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def load_trial_counts(path: Path) -> dict[str, int]:
    """Small helper: count logged trials per run id (for tests/CLI summary)."""
    if not path.is_file():
        return {}
    counts: Counter[str] = Counter()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict) and record.get("run_id"):
            counts[str(record["run_id"])] += 1
    return dict(counts)
