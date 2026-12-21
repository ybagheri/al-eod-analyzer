"""Unit tests for the S6 streaming engine core (stdlib-only package)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from brooks_lab.engine import (
    DAY_TYPES,
    Atr,
    Bar,
    DayTypeClassifier,
    DayTypeContext,
    DayTypeFeatures,
    Ema,
    Engine,
    EngineConfig,
    LabelTracker,
    LifecycleStatus,
    SwingDetector,
    build_features,
    output_to_dict,
    run_session,
    score_day_types,
)
from brooks_lab.engine.golden import (
    SCENARIOS,
    _scenario_bull_spike_channel,
    _scenario_double_top,
    _scenario_failed_breakout_bull,
    _scenario_range_breakout_bull,
    _scenario_surprise_bull,
    bars_from_closes,
    flat_closes,
    path_closes,
)
from brooks_lab.engine.util import bar_overlap_pct, clamp_unit, ranges_overlap, safe_ratio
from brooks_lab.infrastructure.engine_config import load_engine_config

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def config() -> EngineConfig:
    return load_engine_config()


def test_bar_validation_and_properties() -> None:
    bar = Bar(index=0, open=100.0, high=101.0, low=99.0, close=100.5, tick_volume=7)
    assert bar.span == 2.0
    assert bar.body == 0.5
    assert bar.body_ratio == 0.25
    assert bar.is_bull and not bar.is_bear
    assert bar.midpoint == 100.0
    flat = Bar(index=1, open=100.0, high=100.0, low=100.0, close=100.0)
    assert flat.body_ratio == 0.0
    assert not flat.is_bull and not flat.is_bear
    assert Bar.from_mapping(bar.to_dict()) == bar

    with pytest.raises(ValueError):
        Bar(index=-1, open=1.0, high=1.0, low=1.0, close=1.0)
    with pytest.raises(ValueError):
        Bar(index=0, open=float("nan"), high=1.0, low=1.0, close=1.0)
    with pytest.raises(ValueError):
        Bar(index=0, open=1.0, high=0.5, low=1.0, close=1.0)
    with pytest.raises(ValueError):
        Bar(index=0, open=1.0, high=1.0, low=1.0, close=1.5)
    with pytest.raises(ValueError):
        Bar(index=0, open=1.0, high=1.0, low=1.0, close=0.5)
    with pytest.raises(ValueError):
        Bar(index=0, open=1.0, high=1.0, low=1.0, close=1.0, tick_volume=-1)


def test_bar_from_mapping_errors() -> None:
    with pytest.raises(ValueError):
        Bar.from_mapping({"i": 0})
    with pytest.raises(ValueError):
        Bar.from_mapping({"i": "x", "o": 1, "h": 1, "l": 1, "c": 1})
    with pytest.raises(ValueError):
        Bar.from_mapping({"i": 1.5, "o": 1, "h": 1, "l": 1, "c": 1})
    with pytest.raises(ValueError):
        Bar.from_mapping({"i": 0, "o": True, "h": 1, "l": 1, "c": 1})
    rebuilt = Bar.from_mapping({"i": 0, "o": 1, "h": 2, "l": 0.5, "c": 1.5})
    assert rebuilt.tick_volume == 0


def test_util_helpers() -> None:
    assert clamp_unit(-1.0) == 0.0
    assert clamp_unit(0.5) == 0.5
    assert clamp_unit(2.0) == 1.0
    assert safe_ratio(1.0, 0.0) == 0.0
    assert safe_ratio(3.0, 2.0) == 1.5

    a = Bar(index=0, open=100.0, high=102.0, low=98.0, close=101.0)
    b = Bar(index=1, open=101.0, high=103.0, low=99.0, close=102.0)
    c = Bar(index=2, open=103.0, high=104.0, low=103.0, close=103.5)
    assert bar_overlap_pct(a, b) == 75.0
    assert bar_overlap_pct(a, c) == 0.0
    assert ranges_overlap(a, b)
    assert not ranges_overlap(a, c)
    zero = Bar(index=3, open=100.0, high=100.0, low=100.0, close=100.0)
    assert bar_overlap_pct(zero, a) == 100.0
    far = Bar(index=4, open=105.0, high=105.0, low=105.0, close=105.0)
    assert bar_overlap_pct(zero, far) == 0.0


def test_ema_and_atr_streaming() -> None:
    with pytest.raises(ValueError):
        Ema(0)
    ema = Ema(3)
    assert ema.update(10.0) is None
    assert ema.update(11.0) is None
    assert ema.value is None
    assert ema.update(12.0) == 11.0
    assert ema.update(15.0) == pytest.approx(13.0)
    assert ema.value == pytest.approx(13.0)
    assert ema.value_at(1) == pytest.approx(11.0)
    assert ema.value_at(10) is None
    assert ema.slope(1) == pytest.approx(2.0)
    assert ema.slope(10) is None
    with pytest.raises(ValueError):
        ema.value_at(-1)

    with pytest.raises(ValueError):
        Atr(0)
    atr = Atr(3)
    bars = [
        Bar(index=0, open=10.0, high=11.0, low=9.0, close=10.5),
        Bar(index=1, open=10.5, high=12.0, low=10.0, close=11.5),
        Bar(index=2, open=11.5, high=12.5, low=11.0, close=12.0),
        Bar(index=3, open=12.0, high=13.0, low=11.5, close=12.5),
    ]
    assert atr.update(bars[0], None) is None
    assert atr.effective == 2.0
    assert atr.update(bars[1], bars[0].close) is None
    assert atr.update(bars[2], bars[1].close) == pytest.approx((2.0 + 2.0 + 1.5) / 3.0)
    assert atr.value is not None
    assert atr.update(bars[3], bars[2].close) is not None
    assert Atr.true_range(bars[0], None) == 2.0


def test_swing_detector_confirmation_lag() -> None:
    with pytest.raises(ValueError):
        SwingDetector(0)
    detector = SwingDetector(1)
    prices = [10.0, 12.0, 11.0, 9.0, 10.0]
    swings = []
    for index, price in enumerate(prices):
        bar = Bar(index=index, open=price, high=price + 0.5, low=price - 0.5, close=price)
        swing = detector.update(bar)
        if swing is not None:
            swings.append(swing)
    assert [(s.index, s.kind) for s in swings] == [(1, "high"), (3, "low")]
    assert detector.latest("high") is not None
    assert detector.latest("low") is not None
    assert detector.last("high", 0) == []
    assert len(detector.last("high", 5)) == 1
    assert swings[0].to_dict()["kind"] == "high"
    with pytest.raises(ValueError):
        detector.update(Bar(index=10, open=1.0, high=1.0, low=1.0, close=1.0))


def test_label_tracker_lifecycle_and_flips() -> None:
    tracker = LabelTracker()
    opened = tracker.open("wedge", "bear", 5, 1.0, detail={"a": 1})
    assert opened.status == LifecycleStatus.PROVISIONAL.value
    assert opened.first_seen_bar == 5
    assert tracker.pending_ids() == ["wedge-1"]
    revised = tracker.revise("wedge-1", 6, direction="bull", score=0.5, detail={"b": 2})
    assert revised is not None
    assert revised.flip_count == 1
    assert revised.direction == "bull"
    assert revised.score == 0.5
    assert revised.detail["last_revision_bar"] == 6
    confirmed = tracker.confirm("wedge-1", 7)
    assert confirmed is not None
    assert confirmed.status == LifecycleStatus.CONFIRMED.value
    assert confirmed.confirmed_bar == 7
    assert confirmed.end_bar == 7
    assert tracker.pending_ids() == []
    assert tracker.confirm("wedge-1", 8) is None
    assert tracker.invalidate("wedge-1", 8, "late") is None
    assert tracker.revise("wedge-1", 8, direction="bear") is None

    tracker.open("wedge", "bull", 9, 1.0)
    invalidated = tracker.invalidate("wedge-2", 10, "timeout")
    assert invalidated is not None
    assert invalidated.status == LifecycleStatus.INVALIDATED.value
    assert invalidated.invalidated_bar == 10
    assert invalidated.detail["invalidation_reason"] == "timeout"
    assert tracker.get("wedge-2") is not None
    assert tracker.get("missing") is None
    assert tracker.invalidate("missing", 1, "x") is None
    assert tracker.revise("missing", 1) is None
    assert tracker.confirm("missing", 1) is None
    assert len(tracker.all_states()) == 2
    assert output_to_dict(opened)["type"] == "label"


def test_engine_config_validation_and_adapter(tmp_path: Path) -> None:
    config = load_engine_config()
    snapshot = config.as_dict()
    assert snapshot["session_bars"] == 78
    assert snapshot["checkpoint_bars"] == [6, 12, 24, 36]
    assert (
        EngineConfig.from_mapping(
            {**snapshot, "checkpoint_bars": tuple(snapshot["checkpoint_bars"])}
        )
        == config
    )

    raw = yaml.safe_load((REPO / "config" / "default.yaml").read_text(encoding="utf-8"))
    section = raw["engine"]

    with pytest.raises(ValueError):
        EngineConfig.from_mapping([])  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        EngineConfig.from_mapping({k: v for k, v in section.items() if k != "ema_period"})
    with pytest.raises(ValueError):
        EngineConfig.from_mapping({**section, "ema_period": True})
    with pytest.raises(ValueError):
        EngineConfig.from_mapping({**section, "ema_period": 1.5})
    with pytest.raises(ValueError):
        EngineConfig.from_mapping({**section, "atr_floor": "x"})
    with pytest.raises(ValueError):
        EngineConfig.from_mapping({**section, "checkpoint_bars": "x"})
    with pytest.raises(ValueError):
        EngineConfig.from_mapping({**section, "checkpoint_bars": [6, True]})
    with pytest.raises(ValueError):
        EngineConfig.from_mapping({**section, "ema_period": 0})
    with pytest.raises(ValueError):
        EngineConfig.from_mapping({**section, "fail_window_bars": -1})
    with pytest.raises(ValueError):
        EngineConfig.from_mapping({**section, "checkpoint_bars": []})
    with pytest.raises(ValueError):
        EngineConfig.from_mapping({**section, "checkpoint_bars": [0]})
    with pytest.raises(ValueError):
        EngineConfig.from_mapping({**section, "atr_floor": 0.0})
    with pytest.raises(ValueError):
        EngineConfig.from_mapping({**section, "stall_range_max_atr": 0.0})
    with pytest.raises(ValueError):
        EngineConfig.from_mapping({**section, "strong_body_ratio": -0.1})
    with pytest.raises(ValueError):
        EngineConfig.from_mapping({**section, "strong_body_ratio": 1.1})
    with pytest.raises(ValueError):
        EngineConfig.from_mapping({**section, "range_overlap_pct": 101.0})

    bad_path = tmp_path / "bad.yaml"
    bad_path.write_text("- 1\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_engine_config(bad_path)
    bad_path.write_text("engine: 1\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_engine_config(bad_path)


def test_day_type_features_and_scores(config: EngineConfig) -> None:
    assert len(DAY_TYPES) == 17
    assert len(set(DAY_TYPES)) == 17
    bars = bars_from_closes(flat_closes(12, 100.0, 0.2), wick=0.05)
    ema = Ema(config.ema_period)
    atr = Atr(config.atr_period)
    previous = None
    for bar in bars:
        ema.update(bar.close)
        atr.update(bar, previous)
        previous = bar.close
    context = DayTypeContext()
    features = build_features(bars, config, ema, atr.effective, context)
    assert features.n_bars == 12
    scores = score_day_types(features, config)
    assert list(scores) == list(DAY_TYPES)
    assert sum(scores.values()) == pytest.approx(1.0)
    assert max(scores.values()) <= 1.0
    with pytest.raises(ValueError):
        build_features([], config, ema, atr.effective, context)

    zero_bar = Bar(index=0, open=100.0, high=100.0, low=100.0, close=100.0)
    zero_ema = Ema(config.ema_period)
    zero_ema.update(100.0)
    zero_features = build_features(
        [zero_bar], replace(config, first_hour_bars=1), zero_ema, 1.0, context
    )
    assert zero_features.close_pos == 0.5
    assert zero_features.efficiency == 0.0
    assert zero_features.first_hour_change_norm == 0.0
    assert zero_features.first_hour_pos == 0.5
    assert zero_features.pullback_pct == 0.0

    all_zero = DayTypeFeatures(
        n_bars=1,
        net_change_atr=0.0,
        close_pos=0.5,
        efficiency=0.0,
        ema_slope_atr=0.0,
        first_hour_change_norm=0.0,
        first_hour_pos=0.5,
        range_atr=0.0,
        pullback_pct=0.0,
        reversal_retrace_bull_pct=0.0,
        reversal_retrace_bear_pct=0.0,
        context=context,
    )
    zero_scores = score_day_types(all_zero, replace(config, other_day_type_score=0.0))
    assert sum(zero_scores.values()) == pytest.approx(1.0)
    assert zero_scores["trading_range"] > 0.0
    zero_zone = score_day_types(all_zero, replace(config, trend_close_zone_pct=0.0))
    assert sum(zero_zone.values()) == pytest.approx(1.0)


def test_day_type_classifier_checkpoints_and_flips(config: EngineConfig) -> None:
    classifier = DayTypeClassifier(config)
    bars = bars_from_closes([100.0, 100.5, 101.0, 101.5])
    classifier.add_bar(bars[0])
    with pytest.raises(ValueError):
        classifier.add_bar(Bar(index=3, open=1.0, high=1.0, low=1.0, close=1.0))
    ema = Ema(config.ema_period)
    for bar in bars:
        ema.update(bar.close)
    first = classifier.forecast("bar_6", "provisional", 3, ema, 1.0, DayTypeContext())
    assert first.bar_index == 3
    assert first.flip_count == 0
    assert first.to_dict()["type"] == "day_type"
    second = classifier.forecast("bar_12", "provisional", 3, ema, 1.0, DayTypeContext())
    assert second.flip_count in (0, 1)


def test_engine_input_guards_and_checkpoint_rules(config: EngineConfig) -> None:
    bars = bars_from_closes([100.0, 101.0, 102.0])
    with pytest.raises(ValueError):
        Engine(config, session_length=0)
    engine = Engine(config, session_length=2)
    engine.on_bar(bars[0])
    with pytest.raises(ValueError):
        engine.on_bar(bars[2])
    with pytest.raises(ValueError):
        engine.on_bar(Bar(index=2, open=100.0, high=100.0, low=100.0, close=100.0))
    engine.on_bar(bars[1])
    with pytest.raises(RuntimeError):
        engine.on_bar(bars[2])

    # session_length equal to a checkpoint emits only the EOD forecast on that bar
    short = Engine(config, session_length=6)
    outputs = short.run(bars_from_closes(flat_closes(6, 100.0, 0.1)))
    forecasts = [o for o in outputs if hasattr(o, "checkpoint")]
    assert [(f.checkpoint, f.status, f.bar_index) for f in forecasts] == [("eod", "final", 5)]

    # run_session convenience helper
    direct = run_session(config, bars, session_length=3)
    assert next(o for o in direct if hasattr(o, "checkpoint")).checkpoint == "eod"
    assert run_session(config, bars)[-1].checkpoint == "eod"


def test_scenario_core_patterns(config: EngineConfig) -> None:
    def run(bars):
        engine = Engine(config, session_length=len(bars))
        outputs = engine.run(bars)
        return outputs, engine

    outputs, engine = run(_scenario_bull_spike_channel())
    by_kind: dict[str, set[str]] = {}
    for output in outputs:
        if hasattr(output, "label_id"):
            by_kind.setdefault(output.kind, set()).add(output.status)
    for kind in ("spike", "channel", "major_bull_surprise", "h1", "trend_line_break"):
        assert "CONFIRMED" in by_kind[kind]
    assert "PROVISIONAL" in by_kind["failed_breakout"]
    assert "INVALIDATED" in by_kind["failed_breakout"]
    forecasts = [o for o in outputs if hasattr(o, "checkpoint")]
    assert forecasts[-1].day_type == "spike_and_channel_bull"
    assert engine.patterns.context.spike_bull
    assert engine.patterns.context.channel_bull

    outputs, _ = run(_scenario_range_breakout_bull())
    kinds = {o.kind for o in outputs if hasattr(o, "label_id") and o.status == "CONFIRMED"}
    assert {"trading_range_begin", "trading_range_end"} <= kinds

    outputs, _ = run(_scenario_failed_breakout_bull())
    failed = [o for o in outputs if getattr(o, "kind", "") == "failed_breakout"]
    assert failed and failed[0].direction == "bull"
    assert failed[0].detail["breakout_bar"] < failed[0].first_seen_bar

    outputs, _ = run(_scenario_double_top())
    assert any(
        o.kind == "double_top" and o.status == "CONFIRMED" for o in outputs if hasattr(o, "kind")
    )

    outputs, _ = run(_scenario_surprise_bull())
    surprise = [o for o in outputs if getattr(o, "kind", "") == "major_bull_surprise"]
    assert [o.status for o in surprise][:2] == ["PROVISIONAL", "CONFIRMED"]

    # every golden scenario runs cleanly and stays deterministic
    for name, _description, factory in SCENARIOS:
        bars = factory()
        first = [output_to_dict(o) for o in run(bars)[0]]
        second = [output_to_dict(o) for o in run(bars)[0]]
        assert first == second, name


def test_golden_helpers_validation() -> None:
    with pytest.raises(ValueError):
        bars_from_closes([])
    with pytest.raises(ValueError):
        path_closes([])
    with pytest.raises(ValueError):
        path_closes([(1, 100.0)])
    with pytest.raises(ValueError):
        path_closes([(0, 100.0), (0, 101.0)])
    closes = path_closes([(0, 100.0), (2, 102.0)])
    assert closes == [100.0, 101.0, 102.0]
