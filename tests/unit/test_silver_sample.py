"""Unit tests: deterministic Silver-Dev sample selection helpers."""

from __future__ import annotations

from datetime import date

import pytest

from brooks_lab.application.silver_sample import (
    SampleCandidate,
    add_months,
    allocate_family_quotas,
    block_bounds,
    block_for_date,
    canonical_sha256,
    family_for,
    order_candidates,
    select_candidates,
    sha_rank,
)


def test_family_mapping() -> None:
    assert family_for("bull_trend_from_open") == "trend_from_open"
    assert family_for("bear_trend_from_open") == "trend_from_open"
    assert family_for("trading_range_bull_breakout") == "tr_breakout"
    assert family_for("other") == "unmapped/other"
    assert family_for(None) == "unmapped/other"
    assert family_for("legacy_unknown") == "unmapped/other"


def test_add_months_clamps_end_of_month() -> None:
    assert add_months(date(2026, 3, 5), -3) == date(2025, 12, 5)
    assert add_months(date(2026, 5, 31), -3) == date(2026, 2, 28)
    assert add_months(date(2024, 5, 31), -3) == date(2024, 2, 29)


def test_block_bounds_and_lookup_are_newest_first() -> None:
    test_start = date(2026, 3, 5)
    assert block_bounds(test_start, 1) == (date(2025, 12, 5), date(2026, 3, 4))
    assert block_bounds(test_start, 2) == (date(2025, 9, 5), date(2025, 12, 4))
    assert block_bounds(test_start, 3) == (date(2025, 6, 5), date(2025, 9, 4))
    assert block_for_date(date(2026, 3, 4), test_start) == 1
    assert block_for_date(date(2025, 12, 5), test_start) == 1
    assert block_for_date(date(2025, 12, 4), test_start) == 2
    with pytest.raises(ValueError):
        block_for_date(date(2026, 3, 5), test_start)
    with pytest.raises(ValueError):
        block_bounds(test_start, 0)


def test_allocate_quotas_proportional_with_existing_floor() -> None:
    eligible = {"a": 40, "b": 30, "c": 20, "d": 10}
    existing = {"a": 0, "b": 0, "c": 0, "d": 5}
    quotas = allocate_family_quotas(eligible, existing, 50)
    assert sum(quotas.values()) == 50
    assert quotas["d"] >= 5
    assert quotas["d"] <= 10
    # Proportional target for "a" is 20, b is 15, c is 10.
    assert quotas["a"] <= 40 and quotas["b"] <= 30 and quotas["c"] <= 20
    assert quotas["a"] >= quotas["b"] >= quotas["c"] >= quotas["d"]


def test_allocate_quotas_respects_target_cap_and_rejects_invalid() -> None:
    eligible = {"a": 3, "b": 2}
    existing = {"a": 1, "b": 0}
    assert allocate_family_quotas(eligible, existing, 100) == {"a": 3, "b": 2}
    with pytest.raises(ValueError):
        allocate_family_quotas(eligible, existing, 0)  # target < existing
    with pytest.raises(ValueError):
        allocate_family_quotas({"a": 1}, {"a": 2}, 2)


def test_select_candidates_locks_existing_and_uses_seeded_rank() -> None:
    candidates = [
        SampleCandidate("new1", date(2025, 1, 2), "trading_range", "f1", False),
        SampleCandidate("new2", date(2025, 1, 3), "trading_range", "f2", False),
        SampleCandidate("new3", date(2025, 1, 4), "trading_range", "f3", False),
        SampleCandidate("old", date(2025, 1, 5), "trading_range", "f4", True),
        SampleCandidate("other", date(2025, 1, 6), "other", "f5", False),
    ]
    quotas = {"trading_range": 2, "unmapped/other": 0}
    selected = select_candidates(candidates, quotas, "seed")
    assert {c.image_id for c in selected if c.existing_label} == {"old"}
    new_ids = {c.image_id for c in selected if not c.existing_label}
    ranked = sorted(["new1", "new2", "new3"], key=lambda i: sha_rank("seed", i))
    assert new_ids == set(ranked[:1])

    # Deterministic and order-independent.
    again = select_candidates(list(reversed(candidates)), quotas, "seed")
    assert {c.image_id for c in again} == {c.image_id for c in selected}

    # Seeded tie-break: changing the seed can change only the new pick.
    other_seed_new = {
        c.image_id
        for c in select_candidates(candidates, quotas, "different-seed")
        if not c.existing_label
    }
    assert len(other_seed_new) == 1


def test_select_candidates_rejects_impossible_quota() -> None:
    candidates = [SampleCandidate("only", date(2025, 1, 2), "trading_range", "f", True)]
    with pytest.raises(ValueError):
        select_candidates(candidates, {"trading_range": 2}, "seed")
    with pytest.raises(ValueError):
        select_candidates(candidates, {"trading_range": 0}, "seed")


def test_order_candidates_newest_first_deterministic() -> None:
    candidates = [
        SampleCandidate("a", date(2025, 1, 2), None, "fa", False),
        SampleCandidate("b", date(2025, 3, 1), None, "fb", False),
        SampleCandidate("c", date(2025, 3, 1), None, "fc", False),
        SampleCandidate("d", date(2025, 2, 1), None, "fd", False),
    ]
    ordered = order_candidates(candidates, "20261220")
    assert [c.date for c in ordered] == [
        date(2025, 3, 1),
        date(2025, 3, 1),
        date(2025, 2, 1),
        date(2025, 1, 2),
    ]
    same_day = [c.image_id for c in ordered[:2]]
    assert same_day == sorted(["b", "c"], key=lambda i: sha_rank("20261220", i))
    assert [c.image_id for c in order_candidates(list(reversed(candidates)), "20261220")] == [
        c.image_id for c in ordered
    ]


def test_canonical_sha256_ignores_sha_field_and_is_stable() -> None:
    payload = {"b": [1, 2], "a": {"x": "y"}}
    digest = canonical_sha256(payload)
    assert canonical_sha256({"a": {"x": "y"}, "b": [1, 2], "sha256": "ignored"}) == digest
    assert len(digest) == 64
    assert canonical_sha256({"a": {"x": "y"}, "b": [1, 2]}) != canonical_sha256(
        {"a": {"x": "z"}, "b": [1, 2]}
    )
