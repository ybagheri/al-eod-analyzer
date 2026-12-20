"""Deterministic Silver-Dev sample selection (plan S5.1, Case A).

The Silver-Dev sample is built from older covered charts (canonical date
before ``splits.test_start_date``), excluding Gold-Test charts and any chart
sharing a Gold-Test date, ``scope_ok=false`` labels, unresolved bronze-flagged
charts, and existing labels whose date or review state is unresolved.

Selection is deterministic and seeded: each day-type family receives a quota
proportional to the eligible older covered population (Hamilton largest
remainder, with a lower bound equal to the eligible existing labels already in
that family), and the remaining slots are filled by the lowest
``SHA-256(seed | image_id)`` rank among unlabeled candidates.
"""

from __future__ import annotations

import calendar as calendar_module
import hashlib
import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

#: Canonical taxonomy v1.3 day_type -> Silver-Dev family (same families as
#: the frozen Gold-Test sample).  Anything unknown/None maps to unmapped/other.
FAMILY_BY_DAY_TYPE: dict[str, str] = {
    "bull_trend_from_open": "trend_from_open",
    "bear_trend_from_open": "trend_from_open",
    "spike_and_channel_bull": "spike_and_channel",
    "spike_and_channel_bear": "spike_and_channel",
    "small_pullback_bull_trend": "small_pullback_trend",
    "small_pullback_bear_trend": "small_pullback_trend",
    "trading_range": "trading_range",
    "bull_trending_trading_range": "trending_trading_range",
    "bear_trending_trading_range": "trending_trading_range",
    "broad_bull_channel": "broad_channel",
    "broad_bear_channel": "broad_channel",
    "trend_reversal_to_bull": "trend_reversal",
    "trend_reversal_to_bear": "trend_reversal",
    "bull_trend_resumption": "trend_resumption",
    "trading_range_bull_breakout": "tr_breakout",
    "trading_range_bear_breakout": "tr_breakout",
    "other": "unmapped/other",
}
UNMAPPED_FAMILY = "unmapped/other"


@dataclass(frozen=True)
class SampleCandidate:
    """One eligible chart for Silver-Dev selection."""

    image_id: str
    date: date
    day_type: str | None
    filename: str
    existing_label: bool


def family_for(day_type: str | None) -> str:
    if day_type is None:
        return UNMAPPED_FAMILY
    return FAMILY_BY_DAY_TYPE.get(day_type, UNMAPPED_FAMILY)


def add_months(day: date, months: int) -> date:
    """Calendar-month arithmetic with end-of-month clamping."""
    month_index = day.month - 1 + months
    year = day.year + month_index // 12
    month = month_index % 12 + 1
    last_day = calendar_module.monthrange(year, month)[1]
    return date(year, month, min(day.day, last_day))


def block_bounds(test_start: date, block_index: int) -> tuple[date, date]:
    """Inclusive bounds of a 3-month block anchored at the test boundary.

    Block 1 is the newest dev block ending the day before ``test_start``.
    """
    if block_index < 1:
        raise ValueError("block_index must be >= 1")
    end = add_months(test_start, -3 * (block_index - 1)) - timedelta(days=1)
    start = add_months(test_start, -3 * block_index)
    return start, end


def block_for_date(day: date, test_start: date) -> int:
    """1-based newest-first 3-month block index for a dev date."""
    if day >= test_start:
        raise ValueError(f"{day.isoformat()} is not before test_start_date {test_start}")
    block_index = 1
    while day < block_bounds(test_start, block_index)[0]:
        block_index += 1
    start, end = block_bounds(test_start, block_index)
    if not (start <= day <= end):
        raise ValueError(f"{day.isoformat()} fell outside block {block_index}")
    return block_index


def sha_rank(seed: str, image_id: str) -> str:
    """Deterministic seeded rank key: SHA-256 of ``seed|image_id``."""
    return hashlib.sha256(f"{seed}|{image_id}".encode()).hexdigest()


def allocate_family_quotas(
    eligible_counts: Mapping[str, int],
    existing_counts: Mapping[str, int],
    target_n: int,
) -> dict[str, int]:
    """Proportional family quotas with existing labels locked as a floor.

    Uses water-filling to lock any family whose proportional share would fall
    below its eligible existing labels, then Hamilton largest remainder for
    the remaining integer slots.  Deterministic tie-break: family name.
    """
    families = sorted(set(eligible_counts) | set(existing_counts))
    for family in families:
        eligible = eligible_counts.get(family, 0)
        existing = existing_counts.get(family, 0)
        if eligible < 0 or existing < 0 or existing > eligible:
            raise ValueError(
                f"invalid counts for {family}: existing={existing} eligible={eligible}"
            )
    total_eligible = sum(eligible_counts.get(f, 0) for f in families)
    total_existing = sum(existing_counts.get(f, 0) for f in families)
    target = min(max(target_n, 0), total_eligible)
    if target < total_existing:
        raise ValueError(f"target_n {target} is smaller than existing labels {total_existing}")

    lower = {f: existing_counts.get(f, 0) for f in families}
    active = {f for f in families if eligible_counts.get(f, 0) > 0}
    quotas: dict[str, int] = {}
    budget = target

    while active:
        active_total = sum(eligible_counts[f] for f in active)
        if active_total <= 0:
            break
        over = sorted(f for f in active if budget * eligible_counts[f] / active_total < lower[f])
        if not over:
            break
        family = over[0]
        quotas[family] = lower[family]
        budget -= lower[family]
        active.remove(family)

    if active:
        active_total = sum(eligible_counts[f] for f in active)
        shares = {f: budget * eligible_counts[f] / active_total for f in active}
        for family in active:
            quotas[family] = math.floor(shares[family])
        leftover = budget - sum(quotas[f] for f in active)
        order = sorted(
            active,
            key=lambda f: (-(shares[f] - math.floor(shares[f])), f),
        )
        for family in order[:leftover]:
            quotas[family] += 1

    for family in families:
        quota = quotas.get(family, 0)
        if quota < lower[family] or quota > eligible_counts.get(family, 0):
            raise ValueError(f"quota invariant failed for {family}: {quota}")
        quotas[family] = quota
    if sum(quotas.values()) != target:
        raise ValueError(f"quota sum {sum(quotas.values())} != target {target}")
    return {family: quotas[family] for family in families}


def select_candidates(
    candidates: Sequence[SampleCandidate],
    quotas: Mapping[str, int],
    seed: str,
) -> list[SampleCandidate]:
    """Select existing labels + lowest-seeded-rank new charts per family."""
    by_family: dict[str, list[SampleCandidate]] = {}
    for candidate in candidates:
        family = family_for(candidate.day_type)
        if family in quotas:
            by_family.setdefault(family, []).append(candidate)

    selected: list[SampleCandidate] = []
    for family in sorted(quotas):
        quota = quotas[family]
        pool = by_family.get(family, [])
        existing = [c for c in pool if c.existing_label]
        new = [c for c in pool if not c.existing_label]
        if len(existing) > quota:
            raise ValueError(f"family {family}: {len(existing)} existing labels > quota {quota}")
        if len(existing) + len(new) < quota:
            raise ValueError(f"family {family}: pool {len(pool)} < quota {quota}")
        selected.extend(sorted(existing, key=lambda c: (c.date, c.image_id)))
        need = quota - len(existing)
        if need > 0:
            ranked = sorted(new, key=lambda c: (sha_rank(seed, c.image_id), c.image_id))
            selected.extend(ranked[:need])
    return selected


def order_candidates(
    candidates: Sequence[SampleCandidate],
    seed: str,
) -> list[SampleCandidate]:
    """Newest-first, deterministic seeded tie-break inside a date."""
    return sorted(
        candidates,
        key=lambda c: (-c.date.toordinal(), sha_rank(seed, c.image_id), c.image_id),
    )


def canonical_sha256(payload: Mapping[str, Any]) -> str:
    """SHA-256 of the canonical JSON (sorted keys, 2-space indent, LF, no sha)."""
    without_sha = {k: v for k, v in payload.items() if k != "sha256"}
    rendered = json.dumps(without_sha, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    return hashlib.sha256(rendered.encode("utf-8")).hexdigest()
