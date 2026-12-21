"""Golden-vector round-trip and no-look-ahead tests for engine v0 (S6)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st

from brooks_lab.engine import Bar, Engine, EngineConfig, output_to_dict
from brooks_lab.engine.golden import bars_from_closes, build_golden_bundle
from brooks_lab.infrastructure.engine_config import load_engine_config

REPO = Path(__file__).resolve().parents[1]
GOLDEN_PATH = REPO / "tests" / "golden" / "engine_v0.json"


@pytest.fixture(scope="module")
def config() -> EngineConfig:
    return load_engine_config()


@pytest.fixture(scope="module")
def bundle() -> dict[str, object]:
    return json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))


def test_golden_file_matches_current_engine(
    config: EngineConfig, bundle: dict[str, object]
) -> None:
    assert bundle == build_golden_bundle(config)
    assert bundle["engine_version"] == "S6-engine-v0"
    assert bundle["taxonomy_version"] == "1.3"
    vectors = bundle["vectors"]
    assert isinstance(vectors, list)
    assert len(vectors) >= 12
    names = [vector["name"] for vector in vectors]
    assert len(set(names)) == len(names)


def test_golden_vectors_replay_from_serialized_bars(
    config: EngineConfig, bundle: dict[str, object]
) -> None:
    vectors = bundle["vectors"]
    assert isinstance(vectors, list)
    for vector in vectors:
        bars = [Bar.from_mapping(item) for item in vector["bars"]]
        engine = Engine(config, session_length=len(bars))
        outputs = [output_to_dict(output) for output in engine.run(bars)]
        assert outputs == vector["expected_outputs"], vector["name"]


def test_golden_labels_use_taxonomy_v13_ids(bundle: dict[str, object]) -> None:
    taxonomy = yaml.safe_load((REPO / "config" / "taxonomy.yaml").read_text(encoding="utf-8"))
    day_types = set(taxonomy["day_types"])
    events = set(taxonomy["events"])
    assert taxonomy["taxonomy_version"] == "1.3"
    vectors = bundle["vectors"]
    assert isinstance(vectors, list)
    for vector in vectors:
        for output in vector["expected_outputs"]:
            if output["type"] == "day_type":
                assert output["day_type"] in day_types
                assert set(output["scores"]) == day_types
            else:
                assert output["kind"] in events
                assert output["status"] in {"PROVISIONAL", "CONFIRMED", "INVALIDATED"}
                assert output["direction"] in {"bull", "bear", "neutral"}


def _cumulative_outputs(config: EngineConfig, bars: list[Bar]) -> list[list[dict[str, object]]]:
    engine = Engine(config, session_length=len(bars))
    per_bar: list[list[dict[str, object]]] = []
    for bar in bars:
        per_bar.append([output_to_dict(output) for output in engine.on_bar(bar)])
    return per_bar


def test_no_look_ahead_exhaustive_prefixes(config: EngineConfig, bundle: dict[str, object]) -> None:
    vectors = bundle["vectors"]
    assert isinstance(vectors, list)
    for vector in vectors:
        bars = [Bar.from_mapping(item) for item in vector["bars"]]
        expected_per_bar = _cumulative_outputs(config, bars)
        assert [output for bar_outputs in expected_per_bar for output in bar_outputs] == vector[
            "expected_outputs"
        ], vector["name"]
        for prefix_len in range(1, len(bars) + 1):
            prefix = bars[:prefix_len]
            engine = Engine(config, session_length=len(bars))
            got: list[dict[str, object]] = []
            for bar in prefix:
                got.extend(output_to_dict(output) for output in engine.on_bar(bar))
            expected = [
                output for bar_outputs in expected_per_bar[:prefix_len] for output in bar_outputs
            ]
            assert got == expected, f"{vector['name']} prefix={prefix_len}"


def _bars_from_deltas(deltas: list[int]) -> list[Bar]:
    closes = [100.0]
    for delta in deltas:
        closes.append(closes[-1] + delta / 10.0)
    return bars_from_closes(closes, wick=0.08)


@settings(max_examples=25, deadline=None, derandomize=True)
@given(
    deltas=st.lists(st.integers(min_value=-25, max_value=25), min_size=1, max_size=30),
    cut=st.integers(min_value=0, max_value=30),
)
def test_no_look_ahead_property_random_walk(deltas: list[int], cut: int) -> None:
    config = load_engine_config()
    bars = _bars_from_deltas(deltas)
    expected_per_bar = _cumulative_outputs(config, bars)
    prefix_len = min(cut, len(bars))
    engine = Engine(config, session_length=len(bars))
    got: list[dict[str, object]] = []
    for bar in bars[:prefix_len]:
        got.extend(output_to_dict(output) for output in engine.on_bar(bar))
    expected = [output for bar_outputs in expected_per_bar[:prefix_len] for output in bar_outputs]
    assert got == expected
