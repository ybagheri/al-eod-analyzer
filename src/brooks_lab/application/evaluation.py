"""S7 evaluation framework: honest engine evaluation on dev/test splits.

The test split is the frozen Gold-Test sample (``artifacts/sample_gold_test.json``)
and is read only through :func:`load_eval_sessions` when called with
``split="test"`` from the logged CLI command.  Dev sessions are older covered
labels (date < ``splits.test_start_date``) excluding Gold-Test ids.

Day-type scores are compared at configured checkpoints against the chart's
``day_type`` label.  Events are matched one-to-one per kind within a bar
tolerance; metrics include precision/recall/F1, direction agreement, detection
latency, lifecycle flip rate and false positives per day, with Wilson and
day-bootstrap confidence intervals.  Small samples are flagged ``insufficient``
(n < 15) rather than hidden.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import random
import statistics
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, cast

from brooks_lab.application.label_attachment import LabelAttacher
from brooks_lab.domain.evaluation import (
    MIN_N,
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
)
from brooks_lab.domain.session_calendar import SessionCalendar
from brooks_lab.engine import (
    ENGINE_VERSION,
    Bar,
    DayTypeForecast,
    Engine,
    EngineConfig,
)
from brooks_lab.infrastructure.label_store import (
    TaxonomyMigrations,
    load_day_label,
    load_migrations,
)
from brooks_lab.infrastructure.market_bars import CsvMarketBarsRepository

DEFAULT_CORE_EVENT_KINDS: tuple[str, ...] = (
    "trading_range_begin",
    "trading_range_end",
    "spike",
    "channel",
    "wedge",
    "double_top",
    "double_bottom",
    "major_trend_reversal",
    "failed_breakout",
    "measured_move",
    "trend_line_break",
    "major_bull_surprise",
    "major_bear_surprise",
    "h1",
    "h2",
    "l1",
    "l2",
)
DEFAULT_CHECKPOINTS: tuple[str, ...] = ("bar_12", "bar_24", "bar_36", "eod")
DEFAULT_JUDGMENT: dict[str, object] = {
    "tolerance_bars": 5,
    "tolerances": [1, 3, 5],
    "min_n": MIN_N,
    "bootstrap_iterations": 200,
    "seed": 20261222,
    "checkpoints": list(DEFAULT_CHECKPOINTS),
    "core_event_kinds": list(DEFAULT_CORE_EVENT_KINDS),
    "tune_folds": 3,
    "tune_max_trials": 8,
    "tune_grid": [],
    "bronze_noise_ceiling": "~0.7-0.8 vs on-chart reading (vision-vs-title 0.706 on 34 comparable)",
}


def _int(data: Mapping[str, object], key: str, default: int, *, minimum: int) -> int:
    value = data.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"eval.{key} must be an integer")
    if value < minimum:
        raise ValueError(f"eval.{key} must be >= {minimum}")
    return value


def _ints(data: Mapping[str, object], key: str, default: Sequence[int]) -> tuple[int, ...]:
    raw = data.get(key, list(default))
    if not isinstance(raw, (list, tuple)):
        raise ValueError(f"eval.{key} must be a list of integers")
    values: list[int] = []
    for item in raw:
        if isinstance(item, bool) or not isinstance(item, int) or item <= 0:
            raise ValueError(f"eval.{key} must contain positive integers")
        values.append(item)
    if not values:
        raise ValueError(f"eval.{key} must not be empty")
    return tuple(values)


def _strs(data: Mapping[str, object], key: str, default: Sequence[str]) -> tuple[str, ...]:
    raw = data.get(key, list(default))
    if not isinstance(raw, (list, tuple)) or not all(isinstance(item, str) for item in raw):
        raise ValueError(f"eval.{key} must be a list of strings")
    values = tuple(str(item) for item in raw)
    if not values:
        raise ValueError(f"eval.{key} must not be empty")
    return values


def _grid(data: Mapping[str, object]) -> tuple[dict[str, object], ...]:
    raw = data.get("tune_grid", [])
    if not isinstance(raw, (list, tuple)):
        raise ValueError("eval.tune_grid must be a list of mappings")
    entries: list[dict[str, object]] = []
    for item in raw:
        if not isinstance(item, Mapping):
            raise ValueError("eval.tune_grid entries must be mappings")
        entries.append(dict(item))
    return tuple(entries)


@dataclass(frozen=True, slots=True)
class EvalConfig:
    """Validated evaluation thresholds loaded from ``config/default.yaml``."""

    tolerance_bars: int = 5
    tolerances: tuple[int, ...] = (1, 3, 5)
    min_n: int = MIN_N
    bootstrap_iterations: int = 200
    seed: int = 20261222
    checkpoints: tuple[str, ...] = DEFAULT_CHECKPOINTS
    core_event_kinds: tuple[str, ...] = DEFAULT_CORE_EVENT_KINDS
    tune_folds: int = 3
    tune_max_trials: int = 8
    tune_grid: tuple[dict[str, object], ...] = ()
    bronze_noise_ceiling: str = str(DEFAULT_JUDGMENT["bronze_noise_ceiling"])

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> EvalConfig:
        if not isinstance(data, Mapping):
            raise ValueError("eval config must be a mapping")
        tolerance_bars = _int(data, "tolerance_bars", 5, minimum=1)
        tolerances = _ints(data, "tolerances", (1, 3, 5))
        if tolerance_bars not in tolerances:
            tolerances = tuple(sorted((*tolerances, tolerance_bars)))
        return cls(
            tolerance_bars=tolerance_bars,
            tolerances=tolerances,
            min_n=_int(data, "min_n", MIN_N, minimum=1),
            bootstrap_iterations=_int(data, "bootstrap_iterations", 200, minimum=1),
            seed=_int(data, "seed", 20261222, minimum=0),
            checkpoints=_strs(data, "checkpoints", DEFAULT_CHECKPOINTS),
            core_event_kinds=_strs(data, "core_event_kinds", DEFAULT_CORE_EVENT_KINDS),
            tune_folds=_int(data, "tune_folds", 3, minimum=2),
            tune_max_trials=_int(data, "tune_max_trials", 8, minimum=1),
            tune_grid=_grid(data),
            bronze_noise_ceiling=str(
                data.get("bronze_noise_ceiling", DEFAULT_JUDGMENT["bronze_noise_ceiling"])
            ),
        )

    def as_dict(self) -> dict[str, object]:
        return {
            "tolerance_bars": self.tolerance_bars,
            "tolerances": list(self.tolerances),
            "min_n": self.min_n,
            "bootstrap_iterations": self.bootstrap_iterations,
            "seed": self.seed,
            "checkpoints": list(self.checkpoints),
            "core_event_kinds": list(self.core_event_kinds),
            "tune_folds": self.tune_folds,
            "tune_max_trials": self.tune_max_trials,
            "tune_grid": [dict(entry) for entry in self.tune_grid],
            "bronze_noise_ceiling": self.bronze_noise_ceiling,
        }


@dataclass(frozen=True, slots=True)
class EvalPaths:
    """Filesystem inputs for one evaluation split."""

    labels_dir: Path
    inventory_path: Path
    gold_sample_path: Path
    title_map_path: Path
    raw_dir: Path
    migrations_path: Path


@dataclass(frozen=True, slots=True)
class LoadedSplit:
    """Sessions selected for one split plus transparent load accounting."""

    split: str
    sessions: tuple[EvalSession, ...]
    n_split_ids: int
    n_labeled_resolved: int
    excluded: dict[str, int] = field(default_factory=dict)
    date_range: tuple[str, str] | None = None
    n_gold_sample_ids: int = 0


def engine_config_hash(config: EngineConfig) -> str:
    """Stable SHA-256 of the engine threshold snapshot."""
    payload = json.dumps(config.as_dict(), sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def taxonomy_version(path: Path | None = None) -> str:
    """Read ``taxonomy_version`` from the taxonomy YAML if available."""
    if path is None:
        return "1.3"
    try:
        import yaml

        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if isinstance(raw, dict) and raw.get("taxonomy_version"):
            return str(raw["taxonomy_version"])
    except (OSError, ValueError):
        pass
    return "1.3"


def _load_gold_ids(path: Path) -> set[str]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    items = payload.get("items")
    if not isinstance(items, list):
        raise ValueError(f"{path} has no items list")
    ids: set[str] = set()
    for item in items:
        if isinstance(item, dict) and item.get("image_id"):
            ids.add(str(item["image_id"]))
    return ids


def _load_inventory(path: Path) -> dict[str, dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    results = payload.get("results")
    if not isinstance(results, list):
        raise ValueError(f"{path} has no results list")
    return {str(item["image_id"]): item for item in results if isinstance(item, dict)}


def _load_title_map(path: Path) -> dict[str, str | None]:
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    result: dict[str, str | None] = {}
    for record in payload.get("records", []):
        if not isinstance(record, dict):
            continue
        image_id = str(record.get("image_id", ""))
        if not image_id:
            continue
        day_type = record.get("day_type")
        value = str(day_type) if day_type else None
        if image_id not in result or result[image_id] is None:
            result[image_id] = value
    return result


def _pt_time_to_bar_index(raw_time: object, n_bars: int) -> int | None:
    """Convert a chart PT ``HH:MM`` start time to a 0-based RTH bar index."""
    text = str(raw_time)
    try:
        hour_text, minute_text = text.split(":", maxsplit=1)
        hour = int(hour_text)
        minute = int(minute_text)
    except (ValueError, AttributeError):
        return None
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    et_minutes = hour * 60 + minute + 180  # PT -> ET wall clock (+3 h)
    index = (et_minutes - (9 * 60 + 30)) // 5
    if index < 0 or index >= n_bars:
        return None
    return index


def _map_human_event(event: Any, n_bars: int) -> tuple[int | None, bool]:
    """Return (bar_index, approximate) for one human event, or (None, False)."""
    start_time = getattr(event, "start_time", None)
    if start_time is not None:
        index = _pt_time_to_bar_index(getattr(start_time, "time", None), n_bars)
        if index is not None:
            return index, False
    hint = getattr(event, "bar_index_hint", None)
    if isinstance(hint, int) and not isinstance(hint, bool) and 0 <= hint < n_bars:
        return hint, True
    return None, False


def load_eval_sessions(
    paths: EvalPaths,
    split: str,
    *,
    test_start_date: str,
    calendar: SessionCalendar,
    core_event_kinds: Sequence[str] = DEFAULT_CORE_EVENT_KINDS,
) -> LoadedSplit:
    """Load only the label files belonging to ``split``.

    ``dev`` selects resolved inventory dates strictly before
    ``test_start_date`` that are not Gold-Test ids.  ``test`` selects the
    frozen Gold-Test sample ids only.  No label file outside the selected split
    is opened.
    """
    if split not in {"dev", "test"}:
        raise ValueError(f"unknown split: {split!r}")
    inventory = _load_inventory(paths.inventory_path)
    gold_ids = _load_gold_ids(paths.gold_sample_path)
    title_map = _load_title_map(paths.title_map_path)
    migrations: TaxonomyMigrations | None = None
    if paths.migrations_path.exists():
        migrations = load_migrations(paths.migrations_path)

    resolved: dict[str, str] = {}
    for image_id, item in inventory.items():
        if item.get("classification") == "resolved" and item.get("normalized_date"):
            resolved[image_id] = str(item["normalized_date"])

    if split == "test":
        # Gold-Test split = the frozen sample's labeled charts (ids only; no
        # labels outside the frozen sample are considered).
        labeled_gold = {
            path.stem for path in paths.labels_dir.glob("*.json") if path.stem in gold_ids
        }
        selected = sorted(labeled_gold)
    else:
        selected = sorted(
            image_id
            for image_id, normalized in resolved.items()
            if image_id not in gold_ids and normalized < test_start_date
        )

    core = set(core_event_kinds)
    repository = CsvMarketBarsRepository(paths.raw_dir)
    attacher = LabelAttacher(calendar, repository)
    bars_by_day = attacher.rth_bars_by_et_date()

    excluded: Counter[str] = Counter()
    sessions: list[EvalSession] = []
    dates_seen: list[str] = []
    n_labeled_resolved = 0
    for image_id in selected:
        label_path = paths.labels_dir / f"{image_id}.json"
        if not label_path.is_file():
            excluded["missing_label"] += 1
            continue
        try:
            label = load_day_label(label_path, migrations)
        except Exception:
            excluded["unreadable_label"] += 1
            continue
        normalized = resolved.get(image_id)
        if normalized is None:
            excluded["unresolved_date"] += 1
            continue
        try:
            session_date = date.fromisoformat(normalized)
        except ValueError:
            excluded["invalid_date"] += 1
            continue
        n_labeled_resolved += 1
        expected_bars = calendar.bar_count(session_date)
        bars = bars_by_day.get(session_date, [])
        if expected_bars <= 0 or not bars:
            excluded["no_market_data"] += 1
            continue
        if len(bars) != expected_bars:
            excluded["incomplete_session"] += 1
            continue

        engine_bars = tuple(
            Bar(
                index=index,
                open=bar.open,
                high=bar.high,
                low=bar.low,
                close=bar.close,
                tick_volume=bar.tick_volume,
            )
            for index, bar in enumerate(bars)
        )
        n_bars = len(engine_bars)
        human_events: list[HumanEvent] = []
        unmapped = 0
        for event in label.events:
            if event.label is None:
                continue
            kind = event.label.value
            if kind not in core:
                continue
            bar_index, approximate = _map_human_event(event, n_bars)
            if bar_index is None:
                unmapped += 1
                continue
            human_events.append(
                HumanEvent(
                    kind=kind,
                    direction=event.direction.value,
                    bar=bar_index,
                    outcome=event.outcome.value,
                    confidence=event.confidence,
                    approximate=approximate,
                )
            )
        sessions.append(
            EvalSession(
                image_id=image_id,
                date=normalized,
                split=split,
                day_type=label.day_type.value,
                bars=engine_bars,
                human_events=tuple(human_events),
                unmapped_events=unmapped,
                title_day_type=title_map.get(image_id),
                source=label.extraction_meta.provider,
            )
        )
        dates_seen.append(normalized)

    date_range = (min(dates_seen), max(dates_seen)) if dates_seen else None
    return LoadedSplit(
        split=split,
        sessions=tuple(sessions),
        n_split_ids=len(selected),
        n_labeled_resolved=n_labeled_resolved,
        excluded=dict(sorted(excluded.items())),
        date_range=date_range,
        n_gold_sample_ids=len(gold_ids),
    )


@dataclass(frozen=True, slots=True)
class SessionEvaluation:
    """Engine outputs for one loaded session."""

    session: EvalSession
    day_types: dict[str, str]
    forecasts: dict[str, DayTypeForecast]
    states: tuple[EngineEvent, ...]


def evaluate_session(engine_config: EngineConfig, session: EvalSession) -> SessionEvaluation:
    """Run engine v0 over one session and collect forecasts and label states."""
    bars = [cast(Bar, bar) for bar in session.bars]
    engine = Engine(engine_config, session_length=len(bars))
    outputs = engine.run(bars)
    day_types: dict[str, str] = {}
    forecasts: dict[str, DayTypeForecast] = {}
    for output in outputs:
        if isinstance(output, DayTypeForecast):
            forecasts[output.checkpoint] = output
            day_types[output.checkpoint] = output.day_type
    states = tuple(
        EngineEvent(
            label_id=state.label_id,
            kind=state.kind,
            direction=state.direction,
            status=state.status,
            detection_bar=state.first_seen_bar,
            confirmed_bar=state.confirmed_bar,
            flip_count=state.flip_count,
        )
        for state in engine.tracker.all_states()
    )
    return SessionEvaluation(
        session=session,
        day_types=day_types,
        forecasts=forecasts,
        states=states,
    )


def match_events(
    human: Sequence[HumanEvent],
    engine: Sequence[EngineEvent],
    tolerance: int,
) -> MatchCounts:
    """Deterministic one-to-one matching by kind and bar distance."""
    candidates: list[tuple[int, int, int]] = []
    for h_index, h_event in enumerate(human):
        for e_index, e_event in enumerate(engine):
            if e_event.kind != h_event.kind:
                continue
            distance = abs(e_event.detection_bar - h_event.bar)
            if distance <= tolerance:
                candidates.append((distance, h_index, e_index))
    candidates.sort()
    matched_h: set[int] = set()
    matched_e: set[int] = set()
    tp = 0
    direction_agree = 0
    direction_compared = 0
    latencies: list[int] = []
    for _distance, h_index, e_index in candidates:
        if h_index in matched_h or e_index in matched_e:
            continue
        matched_h.add(h_index)
        matched_e.add(e_index)
        h_event = human[h_index]
        e_event = engine[e_index]
        tp += 1
        direction_compared += 1
        if h_event.direction == e_event.direction:
            direction_agree += 1
        latencies.append(e_event.detection_bar - h_event.bar)
    return MatchCounts(
        tp=tp,
        fp=len(engine) - len(matched_e),
        fn=len(human) - len(matched_h),
        direction_agree=direction_agree,
        direction_compared=direction_compared,
        latencies=tuple(latencies),
    )


def _sum_counts(items: Sequence[MatchCounts]) -> MatchCounts:
    return MatchCounts(
        tp=sum(item.tp for item in items),
        fp=sum(item.fp for item in items),
        fn=sum(item.fn for item in items),
        direction_agree=sum(item.direction_agree for item in items),
        direction_compared=sum(item.direction_compared for item in items),
        latencies=tuple(latency for item in items for latency in item.latencies),
    )


def _bootstrap_f1_ci(
    records: Sequence[tuple[int, int, int, str]],
    *,
    iterations: int,
    seed: int,
) -> list[float] | None:
    """Day-block bootstrap percentile CI for F1 from per-session counts."""
    if not records:
        return None
    by_day: dict[str, list[tuple[int, int, int]]] = defaultdict(list)
    for tp, fp, fn, day in records:
        by_day[day].append((tp, fp, fn))
    days = sorted(by_day)
    if not days:
        return None
    rng = random.Random(seed)
    scores: list[float] = []
    for _ in range(iterations):
        sample = [rng.choice(days) for _ in days]
        tp = sum(item[0] for day in sample for item in by_day[day])
        fp = sum(item[1] for day in sample for item in by_day[day])
        fn = sum(item[2] for day in sample for item in by_day[day])
        _, _, f1 = precision_recall_f1(tp, fp, fn)
        scores.append(f1)
    return [round(percentile(scores, 0.025), 6), round(percentile(scores, 0.975), 6)]


def _bootstrap_macro_f1_ci(
    records: Sequence[tuple[str, str, str]],
    *,
    iterations: int,
    seed: int,
) -> list[float] | None:
    """Day-block bootstrap percentile CI for macro-F1.

    ``records`` is (truth, prediction, day) per evaluated session.  Resampling
    whole days keeps same-day sessions together, matching the event F1 CI.
    """
    if not records:
        return None
    by_day: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for truth, prediction, day in records:
        by_day[day].append((truth, prediction))
    days = sorted(by_day)
    if not days:
        return None
    rng = random.Random(seed)
    scores: list[float] = []
    for _ in range(iterations):
        sample = [rng.choice(days) for _ in days]
        truths = [truth for day in sample for truth, _ in by_day[day]]
        preds = [prediction for day in sample for _, prediction in by_day[day]]
        scores.append(macro_f1(truths, preds))
    return [round(percentile(scores, 0.025), 6), round(percentile(scores, 0.975), 6)]


def _latency_summary(latencies: Sequence[int], min_n: int) -> dict[str, object]:
    if not latencies:
        return {
            "n": 0,
            "insufficient": True,
            "mean": None,
            "median": None,
            "p25": None,
            "p75": None,
        }
    values = list(latencies)
    return {
        "n": len(values),
        "insufficient": len(values) < min_n,
        "mean": round(statistics.mean(values), 4),
        "median": round(statistics.median(values), 4),
        "p25": round(percentile(values, 0.25), 4),
        "p75": round(percentile(values, 0.75), 4),
    }


def _match_record(
    counts: MatchCounts,
    *,
    f1_ci: list[float] | None,
    min_n: int,
) -> dict[str, object]:
    precision, recall, f1 = precision_recall_f1(counts.tp, counts.fp, counts.fn)
    direction_precision = safe_div(counts.direction_agree, counts.direction_compared)
    support = counts.support
    predicted = counts.predicted
    return {
        "tp": counts.tp,
        "fp": counts.fp,
        "fn": counts.fn,
        "support": support,
        "predicted": predicted,
        "precision": metric_dict(
            precision,
            predicted,
            successes=counts.tp,
            min_n=min_n,
        ),
        "recall": metric_dict(recall, support, successes=counts.tp, min_n=min_n),
        "f1": round(f1, 6),
        "f1_ci95": f1_ci,
        "direction_agreement": metric_dict(
            direction_precision,
            counts.direction_compared,
            successes=counts.direction_agree,
            min_n=min_n,
        ),
        "latency": _latency_summary(counts.latencies, min_n),
        "insufficient": support < min_n and predicted < min_n,
    }


def _evaluate_events(
    evaluations: Sequence[SessionEvaluation],
    engine_config: EngineConfig,
    eval_config: EvalConfig,
) -> dict[str, object]:
    del engine_config  # reserved for future tolerance-by-engine-version metadata
    kinds = eval_config.core_event_kinds
    result: dict[str, object] = {
        "primary_tolerance": eval_config.tolerance_bars,
        "tolerances": {},
        "flip_rate": _lifecycle_metrics(evaluations),
    }
    by_tolerance: dict[str, object] = {}
    for tolerance in eval_config.tolerances:
        kind_counts: dict[str, MatchCounts] = {kind: MatchCounts() for kind in kinds}
        kind_records: dict[str, list[tuple[int, int, int, str]]] = {kind: [] for kind in kinds}
        overall_records: list[tuple[int, int, int, str]] = []
        per_session_overall: list[MatchCounts] = []
        for evaluation in evaluations:
            session = evaluation.session
            human_by_kind: dict[str, list[HumanEvent]] = defaultdict(list)
            for event in session.human_events:
                human_by_kind[event.kind].append(event)
            engine_by_kind: dict[str, list[EngineEvent]] = defaultdict(list)
            for state in evaluation.states:
                if state.kind in kinds and state.status == "CONFIRMED":
                    engine_by_kind[state.kind].append(state)
            session_overall: list[MatchCounts] = []
            for kind in kinds:
                counts = match_events(
                    human_by_kind.get(kind, []),
                    engine_by_kind.get(kind, []),
                    tolerance,
                )
                kind_counts[kind] = _sum_counts((kind_counts[kind], counts))
                if counts.tp or counts.fp or counts.fn:
                    kind_records[kind].append((counts.tp, counts.fp, counts.fn, session.date))
                session_overall.append(counts)
            total = _sum_counts(session_overall)
            per_session_overall.append(total)
            overall_records.append((total.tp, total.fp, total.fn, session.date))
        overall = _sum_counts(per_session_overall)
        overall_ci = _bootstrap_f1_ci(
            overall_records,
            iterations=eval_config.bootstrap_iterations,
            seed=eval_config.seed + tolerance,
        )
        kind_out: dict[str, object] = {}
        for kind in kinds:
            ci = _bootstrap_f1_ci(
                kind_records[kind],
                iterations=eval_config.bootstrap_iterations,
                seed=eval_config.seed + tolerance + 1000 + kinds.index(kind),
            )
            kind_out[kind] = _match_record(
                kind_counts[kind],
                f1_ci=ci,
                min_n=eval_config.min_n,
            )
        n_sessions = len(evaluations)
        total_fp = overall.fp
        by_tolerance[str(tolerance)] = {
            "overall": _match_record(overall, f1_ci=overall_ci, min_n=eval_config.min_n),
            "per_kind": kind_out,
            "false_positives_per_day": {
                "total_fp": total_fp,
                "n_sessions": n_sessions,
                "fp_per_day": round(safe_div(total_fp, n_sessions), 4),
                "days_with_fp": sum(1 for item in per_session_overall if item.fp > 0),
                "fraction_days_with_fp": round(
                    safe_div(sum(1 for item in per_session_overall if item.fp > 0), n_sessions),
                    6,
                ),
            },
        }
    result["tolerances"] = by_tolerance
    primary = cast(dict[str, object], by_tolerance[str(eval_config.tolerance_bars)])
    random_baseline = _random_timing_baseline(evaluations, eval_config)
    random_tolerances = cast(dict[str, dict[str, object]], random_baseline["tolerances"])
    primary_random = random_tolerances[str(eval_config.tolerance_bars)]
    primary_overall = cast(dict[str, object], primary["overall"])
    primary["lift_over_random_timing_f1"] = round(
        cast(float, primary_overall["f1"]) - cast(float, primary_random["f1"]), 6
    )
    result["primary"] = primary
    result["per_kind"] = primary["per_kind"]
    result["random_timing_baseline"] = random_baseline
    return result


def _lifecycle_metrics(evaluations: Sequence[SessionEvaluation]) -> dict[str, object]:
    states = [state for evaluation in evaluations for state in evaluation.states]
    n_labels = len(states)
    confirmed = [state for state in states if state.status == "CONFIRMED"]
    invalidated = [state for state in states if state.status == "INVALIDATED"]
    provisional = [state for state in states if state.status == "PROVISIONAL"]
    flipped = [state for state in states if state.flip_count > 0]
    confirmed_flipped = [state for state in confirmed if state.flip_count > 0]
    return {
        "n_labels": n_labels,
        "n_confirmed": len(confirmed),
        "n_invalidated": len(invalidated),
        "n_provisional": len(provisional),
        "flip_rate": round(safe_div(len(flipped), n_labels), 6),
        "confirmed_flip_rate": round(safe_div(len(confirmed_flipped), len(confirmed)), 6),
        "provisional_to_confirmed_rate": round(
            safe_div(len(confirmed), len(confirmed) + len(invalidated)), 6
        ),
        "n_with_flip": len(flipped),
    }


def _random_timing_baseline(
    evaluations: Sequence[SessionEvaluation],
    eval_config: EvalConfig,
) -> dict[str, object]:
    """Oracle-kind random-timing baseline: same human event count, random bar."""
    kinds = set(eval_config.core_event_kinds)
    out: dict[str, object] = {}
    for tolerance in eval_config.tolerances:
        overall = MatchCounts()
        for index, evaluation in enumerate(evaluations):
            session = evaluation.session
            rng = random.Random(eval_config.seed * 1009 + index * 31 + tolerance)
            human_by_kind: dict[str, list[HumanEvent]] = defaultdict(list)
            for event in session.human_events:
                if event.kind in kinds:
                    human_by_kind[event.kind].append(event)
            n_bars = len(session.bars)
            random_states: list[EngineEvent] = []
            for kind in sorted(human_by_kind):
                for n, event in enumerate(human_by_kind[kind]):
                    random_states.append(
                        EngineEvent(
                            label_id=f"random-{index}-{kind}-{n}",
                            kind=kind,
                            direction=event.direction,
                            status="CONFIRMED",
                            detection_bar=rng.randrange(n_bars),
                            confirmed_bar=None,
                            flip_count=0,
                        )
                    )
            by_kind: dict[str, list[EngineEvent]] = defaultdict(list)
            for state in random_states:
                by_kind[state.kind].append(state)
            for kind in human_by_kind:
                overall = _sum_counts(
                    (
                        overall,
                        match_events(human_by_kind[kind], by_kind.get(kind, []), tolerance),
                    )
                )
        precision, recall, f1 = precision_recall_f1(overall.tp, overall.fp, overall.fn)
        out[str(tolerance)] = {
            "name": "oracle-kind-and-direction-random-timing",
            "tp": overall.tp,
            "fp": overall.fp,
            "fn": overall.fn,
            "precision": round(precision, 6),
            "recall": round(recall, 6),
            "f1": round(f1, 6),
            "insufficient": overall.support < eval_config.min_n
            and overall.predicted < eval_config.min_n,
        }
    return {
        "note": (
            "Random-timing baseline keeps each human event's kind and direction but places it "
            "at a uniformly random bar in the same session; it isolates timing skill."
        ),
        "tolerances": out,
    }


def _day_type_metrics(
    evaluations: Sequence[SessionEvaluation],
    eval_config: EvalConfig,
    majority_day_type: str,
) -> dict[str, object]:
    per_checkpoint: dict[str, object] = {}
    majority_cp: dict[str, object] = {}
    title_cp: dict[str, object] = {}
    title_truth: list[str] = []
    title_pred: list[str] = []
    title_engine_agree: list[bool] = []
    for checkpoint in eval_config.checkpoints:
        truths: list[str] = []
        preds: list[str] = []
        records: list[tuple[str, str, str]] = []
        for evaluation in evaluations:
            predicted = evaluation.day_types.get(checkpoint)
            if predicted is None:
                continue
            truths.append(evaluation.session.day_type)
            preds.append(predicted)
            records.append((evaluation.session.day_type, predicted, evaluation.session.date))
        correct = sum(t == p for t, p in zip(truths, preds, strict=True))
        accuracy = accuracy_score(truths, preds)
        macro = macro_f1(truths, preds)
        macro_ci = _bootstrap_macro_f1_ci(
            records,
            iterations=eval_config.bootstrap_iterations,
            seed=eval_config.seed + eval_config.checkpoints.index(checkpoint) * 97,
        )
        counts = per_class_counts(truths, preds)
        confusion: Counter[tuple[str, str]] = Counter()
        for t, p in zip(truths, preds, strict=True):
            if t != p:
                confusion[(t, p)] += 1
        # Baselines on the exact same sessions as this checkpoint.
        majority_correct = sum(t == majority_day_type for t in truths)
        majority_acc = accuracy_score(truths, [majority_day_type] * len(truths))
        majority_cp[checkpoint] = {
            "n": len(truths),
            "accuracy": metric_dict(
                majority_acc,
                len(truths),
                successes=majority_correct,
                min_n=eval_config.min_n,
            ),
            "macro_f1": round(macro_f1(truths, [majority_day_type] * len(truths)), 6),
        }
        title_pairs = [
            (
                evaluation.session.day_type,
                evaluation.session.title_day_type,
                evaluation.day_types[checkpoint],
            )
            for evaluation in evaluations
            if checkpoint in evaluation.day_types and evaluation.session.title_day_type is not None
        ]
        title_truth_cp = [truth for truth, _, _ in title_pairs]
        title_pred_cp = [pred for _, pred, _ in title_pairs]
        title_engine_cp = [engine_pred for _, _, engine_pred in title_pairs]
        title_cp[checkpoint] = {}
        if title_truth_cp:
            title_correct = sum(t == p for t, p in zip(title_truth_cp, title_pred_cp, strict=True))
            engine_on_title_correct = sum(
                t == p for t, p in zip(title_truth_cp, title_engine_cp, strict=True)
            )
            title_acc = accuracy_score(title_truth_cp, title_pred_cp)
            engine_on_title_acc = accuracy_score(title_truth_cp, title_engine_cp)
            title_cp[checkpoint] = {
                "n": len(title_truth_cp),
                "accuracy": metric_dict(
                    title_acc,
                    len(title_truth_cp),
                    successes=title_correct,
                    min_n=eval_config.min_n,
                ),
                "macro_f1": round(macro_f1(title_truth_cp, title_pred_cp), 6),
                "engine_accuracy_on_same_subset": metric_dict(
                    engine_on_title_acc,
                    len(title_truth_cp),
                    successes=engine_on_title_correct,
                    min_n=eval_config.min_n,
                ),
                "lift_vs_title_prior": round(engine_on_title_acc - title_acc, 6),
            }
        if checkpoint == "eod":
            title_truth = title_truth_cp
            title_pred = title_pred_cp
            title_engine_agree = [
                engine_pred == title_pred_value
                for title_pred_value, engine_pred in zip(
                    title_pred_cp, title_engine_cp, strict=True
                )
            ]
        per_checkpoint[checkpoint] = {
            "n": len(truths),
            "n_correct": correct,
            "accuracy": metric_dict(
                accuracy,
                len(truths),
                successes=correct,
                min_n=eval_config.min_n,
            ),
            "macro_f1": round(macro, 6),
            "macro_f1_ci95": macro_ci,
            "macro_f1_insufficient": len(truths) < eval_config.min_n,
            "lift_vs_majority": round(accuracy - majority_acc, 6),
            "lift_vs_title_prior": cast(dict[str, object], title_cp[checkpoint]).get(
                "lift_vs_title_prior"
            ),
            "classes_present": len({label for label in truths if counts[label]["support"] > 0}),
            "most_confused": [
                {"true": t, "predicted": p, "count": count}
                for (t, p), count in sorted(
                    confusion.items(), key=lambda item: (-item[1], item[0][0], item[0][1])
                )[:8]
            ],
        }

    # Top-class flip rate across consecutive available checkpoints.
    flips: list[int] = []
    changed = 0
    for evaluation in evaluations:
        sequence = [
            evaluation.day_types[cp] for cp in eval_config.checkpoints if cp in evaluation.day_types
        ]
        if len(sequence) < 2:
            continue
        n_flips = sum(1 for left, right in itertools.pairwise(sequence) if left != right)
        flips.append(n_flips)
        if n_flips > 0:
            changed += 1
    max_engine_flips = [
        max((f.flip_count for f in evaluation.forecasts.values()), default=0)
        for evaluation in evaluations
    ]

    title_vs_label_accuracy = accuracy_score(title_truth, title_pred)
    title_correct = sum(t == p for t, p in zip(title_truth, title_pred, strict=True))
    engine_vs_title = safe_div(sum(title_engine_agree), len(title_engine_agree))
    return {
        "checkpoints": per_checkpoint,
        "flip_rate": {
            "n_sessions": len(flips),
            "mean_class_changes": round(statistics.mean(flips), 4) if flips else None,
            "changed_at_least_once": round(safe_div(changed, len(flips)), 6),
            "mean_engine_flip_count": round(statistics.mean(max_engine_flips), 4)
            if max_engine_flips
            else None,
            "fraction_engine_flips": round(
                safe_div(sum(1 for value in max_engine_flips if value > 0), len(max_engine_flips)),
                6,
            ),
        },
        "baseline_majority": {
            "majority_day_type": majority_day_type,
            "checkpoints": majority_cp,
        },
        "bronze_title_prior": {
            "note": eval_config.bronze_noise_ceiling,
            "checkpoints": title_cp,
            "eod_title_vs_label_accuracy": metric_dict(
                title_vs_label_accuracy,
                len(title_truth),
                successes=title_correct,
                min_n=eval_config.min_n,
            ),
            "eod_engine_vs_title_agreement": metric_dict(
                engine_vs_title,
                len(title_engine_agree),
                successes=sum(title_engine_agree),
                min_n=eval_config.min_n,
            ),
        },
    }


def _majority_day_type(evaluations: Sequence[SessionEvaluation]) -> str:
    counts = Counter(evaluation.session.day_type for evaluation in evaluations)
    if not counts:
        return "other"
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))[0][0]


def evaluate_sessions(
    engine_config: EngineConfig,
    eval_config: EvalConfig,
    sessions: Sequence[EvalSession],
    *,
    split: str,
    majority_day_type: str | None = None,
    taxonomy_version_value: str = "1.3",
) -> dict[str, object]:
    """Evaluate all loaded sessions for one split and return a JSON-able report."""
    evaluations = [evaluate_session(engine_config, session) for session in sessions]
    effective_majority = majority_day_type or _majority_day_type(evaluations)
    day_type = _day_type_metrics(evaluations, eval_config, effective_majority)
    events = _evaluate_events(evaluations, engine_config, eval_config)
    events["baseline_majority_day_type"] = effective_majority
    events["title_prior_day_type"] = day_type["bronze_title_prior"]
    unmapped_total = sum(evaluation.session.unmapped_events for evaluation in evaluations)
    approximate_total = sum(
        1
        for evaluation in evaluations
        for event in evaluation.session.human_events
        if event.approximate
    )
    n_bars = [len(evaluation.session.bars) for evaluation in evaluations]
    return {
        "schema_version": 1,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "split": split,
        "engine_version": ENGINE_VERSION,
        "engine_config_hash": engine_config_hash(engine_config),
        "taxonomy_version": taxonomy_version_value,
        "eval_config": eval_config.as_dict(),
        "data": {
            "n_sessions": len(evaluations),
            "n_complete_sessions": len(evaluations),
            "n_bars_min": min(n_bars) if n_bars else None,
            "n_bars_max": max(n_bars) if n_bars else None,
            "human_core_events": sum(len(e.session.human_events) for e in evaluations),
            "human_events_approximate_bar_hint": approximate_total,
            "human_events_unmapped": unmapped_total,
            "source_counts": dict(sorted(Counter(e.session.source for e in evaluations).items())),
        },
        "day_type": day_type,
        "events": events,
    }


def load_title_map(path: Path) -> dict[str, str | None]:
    """Public wrapper used by the report renderer/tests."""
    return _load_title_map(path)


def read_eval_artifact(path: Path) -> dict[str, object] | None:
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def json_dumps(payload: Mapping[str, object]) -> str:
    return json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


__all__ = [
    "DEFAULT_CHECKPOINTS",
    "DEFAULT_CORE_EVENT_KINDS",
    "EvalConfig",
    "EvalPaths",
    "LoadedSplit",
    "SessionEvaluation",
    "engine_config_hash",
    "evaluate_session",
    "evaluate_sessions",
    "json_dumps",
    "load_eval_sessions",
    "load_title_map",
    "match_events",
    "read_eval_artifact",
    "taxonomy_version",
]
