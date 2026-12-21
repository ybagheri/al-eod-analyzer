"""Core streaming pattern detectors for engine v0 (S6).

Definitions are numeric and bar-based, mirroring ``docs/PATTERN_SPEC.md``. Each
detector emits a PROVISIONAL label first; a later bar confirms or invalidates it
through :class:`brooks_lab.engine.lifecycle.LabelTracker`. No detector reads a
future bar, and every threshold comes from ``EngineConfig``.
"""

from __future__ import annotations

from dataclasses import dataclass

from brooks_lab.engine.bar import Bar
from brooks_lab.engine.config import EngineConfig
from brooks_lab.engine.daytype import DayTypeContext
from brooks_lab.engine.lifecycle import LabelTracker, LabelUpdate
from brooks_lab.engine.swings import Swing, SwingDetector
from brooks_lab.engine.util import bar_overlap_pct, ranges_overlap, safe_ratio


@dataclass(frozen=True, slots=True)
class RangeMetrics:
    """Rolling-window range statistics."""

    high: float
    low: float
    span_atr: float
    overlap_ok: bool
    flat: bool


@dataclass(slots=True)
class RangeState:
    """Confirmed trading range boundaries."""

    label_id: str
    start_bar: int
    high: float
    low: float


@dataclass(slots=True)
class BreakoutCandidate:
    """A close beyond the prior lookback range, waiting to fail or expire."""

    direction: str
    breakout_bar: int
    range_high: float
    range_low: float
    expires_bar: int


@dataclass(slots=True)
class MeasuredMoveSetup:
    """A measured-move projection waiting for its target zone."""

    direction: str
    start_bar: int
    anchor_index: int
    target: float
    deadline_bar: int


@dataclass(slots=True)
class PendingPattern:
    """A provisional label plus the numeric levels needed to resolve it."""

    label_id: str
    kind: str
    direction: str
    first_seen_bar: int
    deadline_bar: int
    meta: dict[str, float]


class PatternEngine:
    """Stateful core-pattern detectors for one session."""

    def __init__(self, config: EngineConfig, tracker: LabelTracker) -> None:
        self.config = config
        self.tracker = tracker
        self.history: list[Bar] = []
        self.swings = SwingDetector(config.swing_confirm_bars)
        self._pending: dict[str, PendingPattern] = {}
        self._signatures: dict[str, tuple[int, ...]] = {}
        self._range_active: RangeState | None = None
        self._range_seen = False
        self._range_breakout_direction: str | None = None
        self._range_cooldown_until = 0
        self._spike_run_direction: str | None = None
        self._spike_run_bars: list[Bar] = []
        self._spike_opened_for_run = False
        self._spike_seen_bull = False
        self._spike_seen_bear = False
        self._channel_direction: str | None = None
        self._channel_counter = 0
        self._channel_misses = 0
        self._channel_emitted = False
        self._channel_block_until = 0
        self._channel_seen_bull = False
        self._channel_seen_bear = False
        self._breakout_candidate: BreakoutCandidate | None = None
        self._breakout_cooldown_until = 0
        self._mm_setup: MeasuredMoveSetup | None = None
        self._bull_pullback_count = 0
        self._bear_pullback_count = 0
        self._last_ema_slope_atr = 0.0

    @property
    def context(self) -> DayTypeContext:
        """Current pattern evidence for the day-type classifier."""
        return DayTypeContext(
            spike_bull=self._spike_seen_bull,
            spike_bear=self._spike_seen_bear,
            channel_bull=self._channel_seen_bull,
            channel_bear=self._channel_seen_bear,
            range_seen=self._range_seen,
            range_bull_breakout=self._range_breakout_direction == "bull",
            range_bear_breakout=self._range_breakout_direction == "bear",
        )

    # -- public streaming entry point ------------------------------------

    def on_bar(self, bar: Bar, atr_eff: float, ema_slope_atr: float) -> list[LabelUpdate]:
        """Process one closed bar and return lifecycle updates."""
        if self.history and bar.index != self.history[-1].index + 1:
            raise ValueError("pattern bars must be contiguous and 0-based")
        self.history.append(bar)
        self._last_ema_slope_atr = ema_slope_atr
        updates: list[LabelUpdate] = []
        updates.extend(self._resolve_pending(bar, atr_eff))
        swing = self.swings.update(bar)
        updates.extend(self._update_spike_channel(bar, atr_eff))
        updates.extend(self._update_range(bar, atr_eff, ema_slope_atr))
        updates.extend(self._update_failed_breakout(bar, atr_eff))
        updates.extend(self._update_surprise(bar, atr_eff))
        if swing is not None:
            updates.extend(self._on_swing(swing, bar, atr_eff, ema_slope_atr))
        updates.extend(self._trend_line_break(bar, atr_eff))
        updates.extend(self._update_measured_move(bar))
        return updates

    # -- lifecycle helpers ------------------------------------------------

    def _has_pending(self, kind: str) -> bool:
        return any(pending.kind == kind for pending in self._pending.values())

    def _open(
        self,
        kind: str,
        direction: str,
        bar: Bar,
        *,
        start_bar: int | None = None,
        meta: dict[str, float] | None = None,
    ) -> LabelUpdate:
        detail: dict[str, object] = {"direction": direction}
        if meta:
            detail.update(meta)
        update = self.tracker.open(
            kind,
            direction,
            bar.index,
            score=1.0,
            start_bar=start_bar,
            detail=detail,
        )
        self._pending[update.label_id] = PendingPattern(
            label_id=update.label_id,
            kind=kind,
            direction=direction,
            first_seen_bar=bar.index,
            deadline_bar=bar.index + self.config.pattern_timeout_bars,
            meta=dict(meta or {}),
        )
        return update

    def _resolve_pending(self, bar: Bar, atr_eff: float) -> list[LabelUpdate]:
        updates: list[LabelUpdate] = []
        for label_id, pending in list(self._pending.items()):
            outcome = self._check_pending(pending, bar, atr_eff)
            if outcome == "confirm":
                update = self.tracker.confirm(label_id, bar.index)
                if update is not None:
                    updates.append(update)
                del self._pending[label_id]
                self._post_resolution(pending, "confirm", bar)
            elif outcome == "invalidate":
                update = self.tracker.invalidate(label_id, bar.index, "rule")
                if update is not None:
                    updates.append(update)
                del self._pending[label_id]
                self._post_resolution(pending, "invalidate", bar)
            elif bar.index >= pending.deadline_bar:
                update = self.tracker.invalidate(label_id, bar.index, "timeout")
                if update is not None:
                    updates.append(update)
                del self._pending[label_id]
                self._post_resolution(pending, "invalidate", bar)
        return updates

    def _post_resolution(self, pending: PendingPattern, outcome: str, bar: Bar) -> None:
        kind = pending.kind
        if kind == "spike":
            if outcome == "confirm":
                if pending.direction == "bull":
                    self._spike_seen_bull = True
                else:
                    self._spike_seen_bear = True
                self._channel_direction = pending.direction
                self._channel_counter = 0
                self._channel_misses = 0
                self._channel_emitted = False
                self._channel_block_until = bar.index
        elif kind == "channel":
            if outcome == "confirm":
                if pending.direction == "bull":
                    self._channel_seen_bull = True
                else:
                    self._channel_seen_bear = True
                self._channel_direction = None
            else:
                self._channel_emitted = False
                self._channel_counter = 0
                self._channel_misses = 0
                self._channel_block_until = bar.index + self.config.channel_cooldown_bars
        elif kind == "trading_range_begin":
            if outcome == "confirm":
                self._range_active = RangeState(
                    label_id=pending.label_id,
                    start_bar=int(pending.meta["start_bar"]),
                    high=pending.meta["high"],
                    low=pending.meta["low"],
                )
                self._range_seen = True
            else:
                self._range_cooldown_until = bar.index + self.config.range_cooldown_bars
        elif kind == "trading_range_end":
            if outcome == "confirm":
                self._range_active = None
                self._range_breakout_direction = pending.direction
                self._range_cooldown_until = bar.index + self.config.range_cooldown_bars
            else:
                self._range_cooldown_until = bar.index
        elif kind == "failed_breakout":
            self._breakout_cooldown_until = bar.index + self.config.breakout_cooldown_bars

    def _check_pending(self, pending: PendingPattern, bar: Bar, atr_eff: float) -> str | None:
        kind = pending.kind
        meta = pending.meta
        if kind == "trading_range_begin":
            metrics = self._range_metrics(bar, atr_eff)
            if metrics is None:
                return "invalidate"
            if bar.close < meta["low"] or bar.close > meta["high"]:
                return "invalidate"
            if (
                metrics.overlap_ok
                and metrics.flat
                and metrics.span_atr <= self.config.range_max_atr
            ):
                return "confirm"
            return None
        if kind == "trading_range_end":
            if pending.direction == "bull":
                return "confirm" if bar.close > meta["high"] else "invalidate"
            return "confirm" if bar.close < meta["low"] else "invalidate"
        if kind == "spike":
            if pending.direction == "bull":
                if bar.close > meta["close"]:
                    return "confirm"
                retrace_limit = (
                    meta["high"] - (meta["high"] - meta["low"]) * self.config.trunc_push_pct / 100.0
                )
                return "invalidate" if bar.close < retrace_limit else None
            if bar.close < meta["close"]:
                return "confirm"
            retrace_limit = (
                meta["low"] + (meta["high"] - meta["low"]) * self.config.trunc_push_pct / 100.0
            )
            return "invalidate" if bar.close > retrace_limit else None
        if kind == "channel":
            if len(self.history) < 2:
                return "invalidate"
            overlap = bar_overlap_pct(self.history[-2], bar)
            return "confirm" if overlap >= self.config.channel_min_overlap_pct else "invalidate"
        if kind == "wedge":
            if pending.direction == "bear":
                if bar.close < meta["third_extreme"]:
                    return "confirm"
                if bar.close > meta["third_extreme"]:
                    return "invalidate"
                return None
            if bar.close > meta["third_extreme"]:
                return "confirm"
            if bar.close < meta["third_extreme"]:
                return "invalidate"
            return None
        if kind == "double_top":
            if (
                bar.close < meta["neckline"]
                and (meta["top"] - bar.close) >= self.config.double_reverse_min_atr * atr_eff
            ):
                return "confirm"
            if bar.close > meta["top"] + meta["tolerance_price"]:
                return "invalidate"
            return None
        if kind == "double_bottom":
            if (
                bar.close > meta["neckline"]
                and (bar.close - meta["bottom"]) >= self.config.double_reverse_min_atr * atr_eff
            ):
                return "confirm"
            if bar.close < meta["bottom"] - meta["tolerance_price"]:
                return "invalidate"
            return None
        if kind == "major_trend_reversal":
            if pending.direction == "bear":
                if bar.close < meta["reversal_low"]:
                    return "confirm"
                if bar.close > meta["prior_high"]:
                    return "invalidate"
                return None
            if bar.close > meta["reversal_high"]:
                return "confirm"
            if bar.close < meta["prior_low"]:
                return "invalidate"
            return None
        if kind == "failed_breakout":
            if pending.direction == "bull":
                return "confirm" if bar.close <= meta["range_high"] else "invalidate"
            return "confirm" if bar.close >= meta["range_low"] else "invalidate"
        if kind == "measured_move":
            if pending.direction == "bull":
                return "confirm" if bar.close >= meta["target_low"] else "invalidate"
            return "confirm" if bar.close <= meta["target_high"] else "invalidate"
        if kind == "trend_line_break":
            line_now = meta["anchor_price"] + meta["slope"] * (bar.index - meta["anchor_index"])
            if pending.direction == "bear":
                return "confirm" if bar.close < line_now else "invalidate"
            return "confirm" if bar.close > line_now else "invalidate"
        if kind == "major_bull_surprise":
            if bar.close > meta["close"]:
                return "confirm"
            invalidation = (
                meta["high"]
                - (meta["high"] - meta["low"]) * self.config.surprise_invalidate_retrace_pct / 100.0
            )
            if bar.close < invalidation:
                return "invalidate"
            return None
        if kind == "major_bear_surprise":
            if bar.close < meta["close"]:
                return "confirm"
            invalidation = (
                meta["low"]
                + (meta["high"] - meta["low"]) * self.config.surprise_invalidate_retrace_pct / 100.0
            )
            if bar.close > invalidation:
                return "invalidate"
            return None
        if kind in {"h1", "h2"}:
            if bar.close > meta["pivot_high"]:
                return "confirm"
            if bar.close < meta["pivot_low"]:
                return "invalidate"
            return None
        if kind in {"l1", "l2"}:
            if bar.close < meta["pivot_low"]:
                return "confirm"
            if bar.close > meta["pivot_high"]:
                return "invalidate"
            return None
        raise ValueError(f"unknown pending pattern kind: {kind}")

    # -- trading range ----------------------------------------------------

    def _range_metrics(self, bar: Bar, atr_eff: float) -> RangeMetrics | None:
        if len(self.history) < self.config.range_lookback_bars:
            return None
        window = self.history[-self.config.range_lookback_bars :]
        high = max(item.high for item in window)
        low = min(item.low for item in window)
        pairs = len(window) - 1
        overlaps = sum(
            1 for index in range(1, len(window)) if ranges_overlap(window[index - 1], window[index])
        )
        overlap_ok = safe_ratio(overlaps, pairs) * 100.0 >= self.config.range_overlap_pct
        flat = abs(self._last_ema_slope_atr) <= self.config.ema_flat_slope_atr
        return RangeMetrics(
            high=high,
            low=low,
            span_atr=safe_ratio(high - low, atr_eff),
            overlap_ok=overlap_ok,
            flat=flat,
        )

    def _update_range(self, bar: Bar, atr_eff: float, ema_slope_atr: float) -> list[LabelUpdate]:
        self._last_ema_slope_atr = ema_slope_atr
        updates: list[LabelUpdate] = []
        if self._range_active is not None:
            if self._has_pending("trading_range_end"):
                return updates
            high = self._range_active.high
            low = self._range_active.low
            buffer = self.config.breakout_buffer_atr * atr_eff
            direction = (
                "bull"
                if bar.close > high + buffer
                else "bear"
                if bar.close < low - buffer
                else None
            )
            if direction is not None:
                updates.append(
                    self._open(
                        "trading_range_end",
                        direction,
                        bar,
                        start_bar=self._range_active.start_bar,
                        meta={"high": high, "low": low},
                    )
                )
            return updates
        if self._has_pending("trading_range_begin") or self._has_pending("trading_range_end"):
            return updates
        if bar.index < self._range_cooldown_until:
            return updates
        metrics = self._range_metrics(bar, atr_eff)
        if metrics is None:
            return updates
        if metrics.span_atr <= self.config.range_max_atr and metrics.flat and metrics.overlap_ok:
            self._range_seen = True
            updates.append(
                self._open(
                    "trading_range_begin",
                    "neutral",
                    bar,
                    start_bar=bar.index - self.config.range_lookback_bars + 1,
                    meta={
                        "start_bar": float(bar.index - self.config.range_lookback_bars + 1),
                        "high": metrics.high,
                        "low": metrics.low,
                    },
                )
            )
        return updates

    # -- spike and channel ------------------------------------------------

    def _update_spike_channel(self, bar: Bar, atr_eff: float) -> list[LabelUpdate]:
        updates: list[LabelUpdate] = []
        strong = bar.span > 0.0 and bar.body_ratio >= self.config.strong_body_ratio
        direction = "bull" if bar.is_bull else "bear" if bar.is_bear else None
        if strong and direction is not None:
            if direction != self._spike_run_direction:
                self._spike_run_direction = direction
                self._spike_run_bars = []
                self._spike_opened_for_run = False
            self._spike_run_bars.append(bar)
            if (
                len(self._spike_run_bars) == self.config.spike_min_bars
                and not self._spike_opened_for_run
                and not self._has_pending("spike")
            ):
                average_range = sum(item.span for item in self._spike_run_bars) / len(
                    self._spike_run_bars
                )
                if average_range >= self.config.spike_range_mult * atr_eff:
                    run = self._spike_run_bars
                    high = max(item.high for item in run)
                    low = min(item.low for item in run)
                    updates.append(
                        self._open(
                            "spike",
                            direction,
                            bar,
                            start_bar=run[0].index,
                            meta={
                                "high": high,
                                "low": low,
                                "close": bar.close,
                                "average_range_atr": safe_ratio(average_range, atr_eff),
                            },
                        )
                    )
                    self._spike_opened_for_run = True
        else:
            self._spike_run_direction = None
            self._spike_run_bars = []
            self._spike_opened_for_run = False

        if (
            self._channel_direction is not None
            and not self._has_pending("channel")
            and bar.index >= self._channel_block_until
            and len(self.history) >= 2
        ):
            overlap = bar_overlap_pct(self.history[-2], bar)
            if overlap >= self.config.channel_min_overlap_pct:
                self._channel_counter += 1
                self._channel_misses = 0
            else:
                self._channel_misses += 1
                if self._channel_misses > self.config.channel_pullback_max_bars:
                    self._channel_counter = 0
                    self._channel_misses = 0
            if self._channel_counter >= self.config.channel_min_bars and not self._channel_emitted:
                updates.append(
                    self._open(
                        "channel",
                        self._channel_direction,
                        bar,
                        start_bar=bar.index - self._channel_counter + 1,
                        meta={
                            "overlap_pct": overlap,
                            "bars": float(self._channel_counter),
                        },
                    )
                )
                self._channel_emitted = True
        return updates

    # -- failed breakout --------------------------------------------------

    def _update_failed_breakout(self, bar: Bar, atr_eff: float) -> list[LabelUpdate]:
        if len(self.history) < self.config.breakout_lookback_bars + 1:
            return []
        prior = self.history[-self.config.breakout_lookback_bars - 1 : -1]
        high = max(item.high for item in prior)
        low = min(item.low for item in prior)
        updates: list[LabelUpdate] = []
        candidate = self._breakout_candidate
        if candidate is not None and bar.index > candidate.expires_bar:
            candidate = None
            self._breakout_candidate = None
        if candidate is not None and (
            bar.index - candidate.breakout_bar >= self.config.breakout_follow_bars
        ):
            if candidate.direction == "bull" and bar.close <= candidate.range_high:
                updates.append(
                    self._open(
                        "failed_breakout",
                        "bull",
                        bar,
                        start_bar=candidate.breakout_bar,
                        meta={
                            "range_high": candidate.range_high,
                            "range_low": candidate.range_low,
                            "breakout_bar": float(candidate.breakout_bar),
                        },
                    )
                )
                self._breakout_candidate = None
                candidate = None
            elif candidate.direction == "bear" and bar.close >= candidate.range_low:
                updates.append(
                    self._open(
                        "failed_breakout",
                        "bear",
                        bar,
                        start_bar=candidate.breakout_bar,
                        meta={
                            "range_high": candidate.range_high,
                            "range_low": candidate.range_low,
                            "breakout_bar": float(candidate.breakout_bar),
                        },
                    )
                )
                self._breakout_candidate = None
                candidate = None
        if (
            candidate is None
            and bar.index >= self._breakout_cooldown_until
            and not self._has_pending("failed_breakout")
        ):
            buffer = self.config.breakout_buffer_atr * atr_eff
            direction = (
                "bull"
                if bar.close > high + buffer
                else "bear"
                if bar.close < low - buffer
                else None
            )
            if direction is not None:
                self._breakout_candidate = BreakoutCandidate(
                    direction=direction,
                    breakout_bar=bar.index,
                    range_high=high,
                    range_low=low,
                    expires_bar=bar.index + self.config.fail_window_bars,
                )
        return updates

    # -- surprise bars ----------------------------------------------------

    def _update_surprise(self, bar: Bar, atr_eff: float) -> list[LabelUpdate]:
        if len(self.history) < 2:
            return []
        previous = self.history[-2]
        if previous.span > self.config.stall_range_max_atr * atr_eff:
            return []
        if bar.span < self.config.surprise_range_mult * atr_eff:
            return []
        if bar.body_ratio < self.config.strong_body_ratio:
            return []
        direction = "bull" if bar.is_bull else "bear" if bar.is_bear else None
        if direction is None:
            return []
        kind = "major_bull_surprise" if direction == "bull" else "major_bear_surprise"
        if self._has_pending(kind):
            return []
        return [
            self._open(
                kind,
                direction,
                bar,
                start_bar=bar.index,
                meta={
                    "high": bar.high,
                    "low": bar.low,
                    "close": bar.close,
                    "range_atr": safe_ratio(bar.span, atr_eff),
                },
            )
        ]

    # -- swing-based detectors -------------------------------------------

    def _on_swing(
        self, swing: Swing, bar: Bar, atr_eff: float, ema_slope_atr: float
    ) -> list[LabelUpdate]:
        updates: list[LabelUpdate] = []
        if swing.kind == "high" and self._bull_pullback_count >= 2:
            self._bull_pullback_count = 0
        if swing.kind == "low" and self._bear_pullback_count >= 2:
            self._bear_pullback_count = 0
        updates.extend(self._pullback_counts(swing, bar, ema_slope_atr))
        updates.extend(self._wedge(swing, bar, atr_eff))
        updates.extend(self._double(swing, bar, atr_eff))
        updates.extend(self._major_trend_reversal(swing, bar, atr_eff))
        updates.extend(self._measured_move_setup(swing, bar, atr_eff))
        return updates

    def _pullback_counts(self, swing: Swing, bar: Bar, ema_slope_atr: float) -> list[LabelUpdate]:
        updates: list[LabelUpdate] = []
        if ema_slope_atr <= self.config.ema_flat_slope_atr:
            self._bull_pullback_count = 0
        if ema_slope_atr >= -self.config.ema_flat_slope_atr:
            self._bear_pullback_count = 0
        if swing.kind == "low" and ema_slope_atr > self.config.ema_flat_slope_atr:
            self._bull_pullback_count += 1
            kind = (
                "h1"
                if self._bull_pullback_count == 1
                else "h2"
                if self._bull_pullback_count == 2
                else None
            )
            if kind is not None and not self._has_pending(kind):
                updates.append(
                    self._open(
                        kind,
                        "bull",
                        bar,
                        start_bar=swing.index,
                        meta={"pivot_high": swing.high, "pivot_low": swing.low},
                    )
                )
        if swing.kind == "high" and ema_slope_atr < -self.config.ema_flat_slope_atr:
            self._bear_pullback_count += 1
            kind = (
                "l1"
                if self._bear_pullback_count == 1
                else "l2"
                if self._bear_pullback_count == 2
                else None
            )
            if kind is not None and not self._has_pending(kind):
                updates.append(
                    self._open(
                        kind,
                        "bear",
                        bar,
                        start_bar=swing.index,
                        meta={"pivot_high": swing.high, "pivot_low": swing.low},
                    )
                )
        return updates

    def _wedge(self, swing: Swing, bar: Bar, atr_eff: float) -> list[LabelUpdate]:
        swings = self.swings.swings
        if len(swings) < 6:
            return []
        last = swings[-6:]
        signature = tuple(item.index for item in last)
        if self._signatures.get("wedge") == signature or self._has_pending("wedge"):
            return []
        kinds = [item.kind for item in last]
        if kinds == ["low", "high", "low", "high", "low", "high"]:
            low0, high1, low1, high2, low2, high3 = last
            if not (
                low0.price < low1.price < low2.price and high1.price < high2.price < high3.price
            ):
                self._signatures["wedge"] = signature
                return []
            pull1 = safe_ratio(high1.price - low1.price, high1.price - low0.price)
            pull2 = safe_ratio(high2.price - low2.price, high2.price - low1.price)
            lower_slope = safe_ratio(low2.price - low0.price, low2.index - low0.index)
            upper_slope = safe_ratio(high3.price - high1.price, high3.index - high1.index)
            valid = (
                pull1 <= self.config.wedge_push_retrace_pct / 100.0
                and pull2 <= self.config.wedge_push_retrace_pct / 100.0
                and lower_slope > upper_slope
            )
            self._signatures["wedge"] = signature
            if valid:
                return [
                    self._open(
                        "wedge",
                        "bear",
                        bar,
                        start_bar=low0.index,
                        meta={
                            "third_extreme": high3.price,
                            "second_high": high2.price,
                            "first_high": high1.price,
                        },
                    )
                ]
            return []
        if kinds == ["high", "low", "high", "low", "high", "low"]:
            high0, low1, high1, low2, high2, low3 = last
            if not (
                high0.price > high1.price > high2.price and low1.price > low2.price > low3.price
            ):
                self._signatures["wedge"] = signature
                return []
            pull1 = safe_ratio(high1.price - low1.price, high0.price - low1.price)
            pull2 = safe_ratio(high2.price - low2.price, high1.price - low2.price)
            upper_slope = safe_ratio(high2.price - high0.price, high2.index - high0.index)
            lower_slope = safe_ratio(low3.price - low1.price, low3.index - low1.index)
            valid = (
                pull1 <= self.config.wedge_push_retrace_pct / 100.0
                and pull2 <= self.config.wedge_push_retrace_pct / 100.0
                and upper_slope < lower_slope
            )
            self._signatures["wedge"] = signature
            if valid:
                return [
                    self._open(
                        "wedge",
                        "bull",
                        bar,
                        start_bar=high0.index,
                        meta={
                            "third_extreme": low3.price,
                            "second_low": low2.price,
                            "first_low": low1.price,
                        },
                    )
                ]
        return []

    def _double(self, swing: Swing, bar: Bar, atr_eff: float) -> list[LabelUpdate]:
        swings = self.swings.swings
        if len(swings) < 3:
            return []
        last = swings[-3:]
        signature = tuple(item.index for item in last)
        if self._signatures.get("double") == signature:
            return []
        kinds = [item.kind for item in last]
        tolerance = self.config.double_top_tolerance_atr * atr_eff
        if kinds == ["high", "low", "high"] and not self._has_pending("double_top"):
            first, middle, second = last
            if (
                second.index - first.index <= self.config.double_top_max_span_bars
                and abs(second.price - first.price) <= tolerance
            ):
                self._signatures["double"] = signature
                return [
                    self._open(
                        "double_top",
                        "bear",
                        bar,
                        start_bar=first.index,
                        meta={
                            "neckline": middle.price,
                            "top": max(first.price, second.price),
                            "tolerance_price": tolerance,
                        },
                    )
                ]
        if kinds == ["low", "high", "low"] and not self._has_pending("double_bottom"):
            first, middle, second = last
            if (
                second.index - first.index <= self.config.double_top_max_span_bars
                and abs(second.price - first.price) <= tolerance
            ):
                self._signatures["double"] = signature
                return [
                    self._open(
                        "double_bottom",
                        "bull",
                        bar,
                        start_bar=first.index,
                        meta={
                            "neckline": middle.price,
                            "bottom": min(first.price, second.price),
                            "tolerance_price": tolerance,
                        },
                    )
                ]
        self._signatures["double"] = signature
        return []

    def _major_trend_reversal(self, swing: Swing, bar: Bar, atr_eff: float) -> list[LabelUpdate]:
        swings = self.swings.swings
        if len(swings) < 3:
            return []
        last = swings[-3:]
        signature = tuple(item.index for item in last)
        if self._signatures.get("mtr") == signature or self._has_pending("major_trend_reversal"):
            return []
        kinds = [item.kind for item in last]
        self._signatures["mtr"] = signature
        if kinds == ["high", "low", "high"]:
            high0, low, high2 = last
            leg = high0.price - low.price
            reversal = high2.price - low.price
            if leg < self.config.mtr_min_leg_atr * atr_eff:
                return []
            if reversal < self.config.reversal_leg_min_atr * atr_eff:
                return []
            if safe_ratio(reversal, leg) * 100.0 < self.config.reversal_retrace_pct:
                return []
            return [
                self._open(
                    "major_trend_reversal",
                    "bull",
                    bar,
                    start_bar=low.index,
                    meta={"prior_low": low.price, "reversal_high": high2.price},
                )
            ]
        if kinds == ["low", "high", "low"]:
            low0, high, low2 = last
            leg = high.price - low0.price
            reversal = high.price - low2.price
            if leg < self.config.mtr_min_leg_atr * atr_eff:
                return []
            if reversal < self.config.reversal_leg_min_atr * atr_eff:
                return []
            if safe_ratio(reversal, leg) * 100.0 < self.config.reversal_retrace_pct:
                return []
            return [
                self._open(
                    "major_trend_reversal",
                    "bear",
                    bar,
                    start_bar=low0.index,
                    meta={"prior_high": high.price, "reversal_low": low2.price},
                )
            ]
        return []

    def _trend_line_break(self, bar: Bar, atr_eff: float) -> list[LabelUpdate]:
        if self._has_pending("trend_line_break"):
            return []
        buffer = self.config.line_break_atr * atr_eff
        lows = self.swings.last("low", 2)
        if len(lows) == 2:
            first, second = lows
            signature = (0, first.index, second.index)
            if (
                self._signatures.get("trend_line") != signature
                and second.index > first.index
                and second.price > first.price
            ):
                slope = safe_ratio(second.price - first.price, second.index - first.index)
                line_now = second.price + slope * (bar.index - second.index)
                if bar.close < line_now - buffer:
                    self._signatures["trend_line"] = signature
                    return [
                        self._open(
                            "trend_line_break",
                            "bear",
                            bar,
                            start_bar=first.index,
                            meta={
                                "anchor_price": second.price,
                                "anchor_index": float(second.index),
                                "slope": slope,
                                "break_bar": float(bar.index),
                            },
                        )
                    ]
        highs = self.swings.last("high", 2)
        if len(highs) == 2:
            first, second = highs
            signature = (1, first.index, second.index)
            if (
                self._signatures.get("trend_line") != signature
                and second.index > first.index
                and second.price < first.price
            ):
                slope = safe_ratio(second.price - first.price, second.index - first.index)
                line_now = second.price + slope * (bar.index - second.index)
                if bar.close > line_now + buffer:
                    self._signatures["trend_line"] = signature
                    return [
                        self._open(
                            "trend_line_break",
                            "bull",
                            bar,
                            start_bar=first.index,
                            meta={
                                "anchor_price": second.price,
                                "anchor_index": float(second.index),
                                "slope": slope,
                                "break_bar": float(bar.index),
                            },
                        )
                    ]
        return []

    def _measured_move_setup(self, swing: Swing, bar: Bar, atr_eff: float) -> list[LabelUpdate]:
        swings = self.swings.swings
        if len(swings) < 3 or self._mm_setup is not None:
            return []
        last = swings[-3:]
        kinds = [item.kind for item in last]
        if kinds == ["low", "high", "low"]:
            low0, high1, low1 = last
            leg = high1.price - low0.price
            if leg < self.config.measured_move_min_leg_atr * atr_eff:
                return []
            self._mm_setup = MeasuredMoveSetup(
                direction="bull",
                start_bar=low0.index,
                anchor_index=low1.index,
                target=low1.price + leg,
                deadline_bar=bar.index + self.config.measured_move_max_bars,
            )
        elif kinds == ["high", "low", "high"]:
            high0, low1, high1 = last
            leg = high0.price - low1.price
            if leg < self.config.measured_move_min_leg_atr * atr_eff:
                return []
            self._mm_setup = MeasuredMoveSetup(
                direction="bear",
                start_bar=high0.index,
                anchor_index=high1.index,
                target=high1.price - leg,
                deadline_bar=bar.index + self.config.measured_move_max_bars,
            )
        return []

    def _update_measured_move(self, bar: Bar) -> list[LabelUpdate]:
        setup = self._mm_setup
        if setup is None or self._has_pending("measured_move"):
            return []
        if bar.index > setup.deadline_bar:
            self._mm_setup = None
            return []
        tolerance = self.config.mm_tolerance_pct / 100.0
        target_low = setup.target * (1.0 - tolerance)
        target_high = setup.target * (1.0 + tolerance)
        if setup.direction == "bull" and bar.high >= target_low:
            self._mm_setup = None
            return [
                self._open(
                    "measured_move",
                    "bull",
                    bar,
                    start_bar=setup.start_bar,
                    meta={
                        "target": setup.target,
                        "target_low": target_low,
                        "target_high": target_high,
                    },
                )
            ]
        if setup.direction == "bear" and bar.low <= target_high:
            self._mm_setup = None
            return [
                self._open(
                    "measured_move",
                    "bear",
                    bar,
                    start_bar=setup.start_bar,
                    meta={
                        "target": setup.target,
                        "target_low": target_low,
                        "target_high": target_high,
                    },
                )
            ]
        return []
