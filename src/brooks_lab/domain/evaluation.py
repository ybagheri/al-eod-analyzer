"""Domain types and pure metric helpers for S7 evaluation.

The evaluation layer compares engine v0 outputs with chart-derived labels and
with cheap baselines.  Nothing in this module reads files, market data or the
engine; it only defines the data shapes and statistical helpers so they can be
unit-tested against hand-computed examples.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

#: Minimum support before a per-split metric is reported as anything more than
#: "insufficient data" (plan S7: n < 15).
MIN_N = 15


@dataclass(frozen=True, slots=True)
class HumanEvent:
    """One chart-derived event mapped to a 0-based session bar index."""

    kind: str
    direction: str
    bar: int
    outcome: str = "unclear"
    confidence: float = 0.5
    approximate: bool = False


@dataclass(frozen=True, slots=True)
class EngineEvent:
    """One engine label state in the evaluation vocabulary."""

    label_id: str
    kind: str
    direction: str
    status: str
    detection_bar: int
    confirmed_bar: int | None
    flip_count: int


@dataclass(frozen=True, slots=True)
class EvalSession:
    """One complete RTH session with its human label and engine-ready bars."""

    image_id: str
    date: str
    split: str
    day_type: str
    bars: tuple[Any, ...]
    human_events: tuple[HumanEvent, ...]
    unmapped_events: int = 0
    title_day_type: str | None = None
    source: str = "vision"
    event_notes: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class MatchCounts:
    """One-to-one event matching counts for one kind or aggregate."""

    tp: int = 0
    fp: int = 0
    fn: int = 0
    direction_agree: int = 0
    direction_compared: int = 0
    latencies: tuple[int, ...] = ()

    @property
    def support(self) -> int:
        return self.tp + self.fn

    @property
    def predicted(self) -> int:
        return self.tp + self.fp


def safe_div(numerator: float, denominator: float) -> float:
    """Return numerator / denominator, or 0.0 when denominator is zero."""
    if denominator == 0:
        return 0.0
    return numerator / denominator


def precision_recall_f1(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    """Precision, recall and F1 from confusion counts (zero-safe)."""
    precision = safe_div(tp, tp + fp)
    recall = safe_div(tp, tp + fn)
    f1 = safe_div(2.0 * precision * recall, precision + recall)
    return precision, recall, f1


def wilson_interval(successes: int, total: int, z: float = 1.96) -> tuple[float, float] | None:
    """Wilson score interval for a binomial proportion; None for total == 0."""
    if total <= 0:
        return None
    p = successes / total
    z2 = z * z
    denominator = 1.0 + z2 / total
    centre = (p + z2 / (2.0 * total)) / denominator
    half = (z / denominator) * ((p * (1.0 - p) / total + z2 / (4.0 * total * total)) ** 0.5)
    return max(0.0, centre - half), min(1.0, centre + half)


def accuracy_score(truth: Sequence[str], predicted: Sequence[str]) -> float:
    """Exact-match accuracy; zero when there are no examples."""
    if not truth or len(truth) != len(predicted):
        return 0.0
    return sum(t == p for t, p in zip(truth, predicted, strict=True)) / len(truth)


def per_class_counts(truth: Sequence[str], predicted: Sequence[str]) -> dict[str, dict[str, int]]:
    """TP/FP/FN/support per class over the union of observed and predicted labels."""
    labels = sorted(set(truth) | set(predicted))
    counts: dict[str, dict[str, int]] = {
        label: {"tp": 0, "fp": 0, "fn": 0, "support": 0} for label in labels
    }
    for actual, pred in zip(truth, predicted, strict=True):
        if actual == pred:
            counts[actual]["tp"] += 1
        else:
            counts[actual]["fn"] += 1
            counts[pred]["fp"] += 1
        counts[actual]["support"] += 1
    return counts


def macro_f1(truth: Sequence[str], predicted: Sequence[str]) -> float:
    """Macro-averaged F1 over classes present in truth (zero-safe)."""
    if not truth or len(truth) != len(predicted):
        return 0.0
    counts = per_class_counts(truth, predicted)
    present = [label for label in counts if counts[label]["support"] > 0]
    if not present:
        return 0.0
    scores = []
    for label in present:
        c = counts[label]
        _, _, f1 = precision_recall_f1(c["tp"], c["fp"], c["fn"])
        scores.append(f1)
    return sum(scores) / len(scores)


def percentile(values: Sequence[float], q: float) -> float:
    """Linear-interpolation percentile (q in [0, 1]); 0.0 for empty input."""
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = q * (len(ordered) - 1)
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    fraction = position - low
    return ordered[low] + (ordered[high] - ordered[low]) * fraction


def metric_dict(
    value: float,
    n: int,
    *,
    successes: int | None = None,
    min_n: int = MIN_N,
    ci: tuple[float, float] | None = None,
) -> dict[str, object]:
    """Serialize a scalar metric with Wilson or supplied CI and n-check."""
    if ci is None and successes is not None:
        ci = wilson_interval(successes, n)
    return {
        "value": round(value, 6),
        "n": n,
        "insufficient": n < min_n,
        "ci95": [round(ci[0], 6), round(ci[1], 6)] if ci else None,
    }


def event_counts_dict(counts: Mapping[str, MatchCounts], min_n: int = MIN_N) -> dict[str, object]:
    """Serialize per-kind event confusion counts and metrics."""
    out: dict[str, object] = {}
    for kind in sorted(counts):
        c = counts[kind]
        precision, recall, f1 = precision_recall_f1(c.tp, c.fp, c.fn)
        out[kind] = {
            "tp": c.tp,
            "fp": c.fp,
            "fn": c.fn,
            "support": c.support,
            "predicted": c.predicted,
            "precision": metric_dict(
                precision,
                c.predicted,
                successes=c.tp,
                min_n=min_n,
            ),
            "recall": metric_dict(recall, c.support, successes=c.tp, min_n=min_n),
            "f1": round(f1, 6),
            "insufficient": c.support < min_n and c.predicted < min_n,
        }
    return out
