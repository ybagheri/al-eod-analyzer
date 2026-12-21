"""Label lifecycle for provisional pattern detections (S6 v0).

Every detected pattern is emitted first as ``PROVISIONAL`` with a stable
``label_id``. A later bar may ``CONFIRM`` or ``INVALIDATE`` it. ``flip_count``
increments when a provisional label's direction is revised, so downstream
metrics can measure how often live evidence changed its mind.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum


class LifecycleStatus(StrEnum):
    """Lifecycle states used by engine labels."""

    PROVISIONAL = "PROVISIONAL"
    CONFIRMED = "CONFIRMED"
    INVALIDATED = "INVALIDATED"


@dataclass(frozen=True, slots=True)
class LabelUpdate:
    """One immutable lifecycle update for an engine label."""

    label_id: str
    kind: str
    direction: str
    status: str
    start_bar: int
    end_bar: int | None
    first_seen_bar: int
    confirmed_bar: int | None
    invalidated_bar: int | None
    score: float
    flip_count: int
    detail: Mapping[str, object] = field(default_factory=dict)

    def to_dict(self) -> dict[str, object]:
        return {
            "type": "label",
            "label_id": self.label_id,
            "kind": self.kind,
            "direction": self.direction,
            "status": self.status,
            "start_bar": self.start_bar,
            "end_bar": self.end_bar,
            "first_seen_bar": self.first_seen_bar,
            "confirmed_bar": self.confirmed_bar,
            "invalidated_bar": self.invalidated_bar,
            "score": self.score,
            "flip_count": self.flip_count,
            "detail": dict(self.detail),
        }


@dataclass(slots=True)
class LabelState:
    """Mutable internal state behind a :class:`LabelUpdate`."""

    label_id: str
    kind: str
    direction: str
    status: str
    start_bar: int
    end_bar: int | None
    first_seen_bar: int
    confirmed_bar: int | None
    invalidated_bar: int | None
    score: float
    flip_count: int
    detail: dict[str, object]

    def snapshot(self) -> LabelUpdate:
        return LabelUpdate(
            label_id=self.label_id,
            kind=self.kind,
            direction=self.direction,
            status=self.status,
            start_bar=self.start_bar,
            end_bar=self.end_bar,
            first_seen_bar=self.first_seen_bar,
            confirmed_bar=self.confirmed_bar,
            invalidated_bar=self.invalidated_bar,
            score=self.score,
            flip_count=self.flip_count,
            detail=dict(self.detail),
        )


class LabelTracker:
    """Registry that owns provisional/confirmed/invalidated labels."""

    def __init__(self) -> None:
        self._states: dict[str, LabelState] = {}
        self._sequence: dict[str, int] = {}

    def open(
        self,
        kind: str,
        direction: str,
        bar_index: int,
        score: float,
        *,
        start_bar: int | None = None,
        detail: Mapping[str, object] | None = None,
    ) -> LabelUpdate:
        """Create a new PROVISIONAL label and return its first update."""
        sequence = self._sequence.get(kind, 0) + 1
        self._sequence[kind] = sequence
        label_id = f"{kind}-{sequence}"
        state = LabelState(
            label_id=label_id,
            kind=kind,
            direction=direction,
            status=LifecycleStatus.PROVISIONAL.value,
            start_bar=bar_index if start_bar is None else start_bar,
            end_bar=None,
            first_seen_bar=bar_index,
            confirmed_bar=None,
            invalidated_bar=None,
            score=score,
            flip_count=0,
            detail=dict(detail or {}),
        )
        self._states[label_id] = state
        return state.snapshot()

    def confirm(self, label_id: str, bar_index: int) -> LabelUpdate | None:
        """Move a PROVISIONAL label to CONFIRMED (no-op for terminal states)."""
        state = self._states.get(label_id)
        if state is None or state.status != LifecycleStatus.PROVISIONAL.value:
            return None
        state.status = LifecycleStatus.CONFIRMED.value
        state.confirmed_bar = bar_index
        state.end_bar = bar_index
        return state.snapshot()

    def invalidate(self, label_id: str, bar_index: int, reason: str) -> LabelUpdate | None:
        """Move a PROVISIONAL label to INVALIDATED (no-op for terminal states)."""
        state = self._states.get(label_id)
        if state is None or state.status != LifecycleStatus.PROVISIONAL.value:
            return None
        state.status = LifecycleStatus.INVALIDATED.value
        state.invalidated_bar = bar_index
        state.end_bar = bar_index
        state.detail["invalidation_reason"] = reason
        return state.snapshot()

    def revise(
        self,
        label_id: str,
        bar_index: int,
        *,
        direction: str | None = None,
        score: float | None = None,
        detail: Mapping[str, object] | None = None,
    ) -> LabelUpdate | None:
        """Revise provisional evidence; direction changes bump ``flip_count``."""
        state = self._states.get(label_id)
        if state is None or state.status != LifecycleStatus.PROVISIONAL.value:
            return None
        if direction is not None and direction != state.direction:
            state.direction = direction
            state.flip_count += 1
        if score is not None:
            state.score = score
        if detail is not None:
            state.detail.update(detail)
        state.detail["last_revision_bar"] = bar_index
        return state.snapshot()

    def get(self, label_id: str) -> LabelState | None:
        return self._states.get(label_id)

    def pending_ids(self) -> list[str]:
        return [
            label_id
            for label_id, state in self._states.items()
            if state.status == LifecycleStatus.PROVISIONAL.value
        ]

    def all_states(self) -> list[LabelState]:
        return list(self._states.values())
