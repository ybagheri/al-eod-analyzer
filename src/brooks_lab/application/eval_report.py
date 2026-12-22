"""Render the auto-generated S7 evaluation report (``docs/EVAL_REPORT.md``)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast


def _mapping(value: object) -> Mapping[str, Any]:
    return cast(Mapping[str, Any], value) if isinstance(value, Mapping) else {}


def _fmt(value: object, digits: int = 3) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    if value is None:
        return "-"
    return str(value)


def _ci(metric: Mapping[str, Any]) -> str:
    value = metric.get("value")
    ci = metric.get("ci95")
    n = metric.get("n")
    if metric.get("insufficient"):
        if isinstance(value, (int, float)):
            return f"{value:.3f} (n={n}, insufficient)"
        return f"insufficient data (n={n})"
    if isinstance(ci, list) and len(ci) == 2:
        return f"{_fmt(value)} [{_fmt(ci[0])}, {_fmt(ci[1])}]"
    return f"{_fmt(value)}"


def _pct(value: object) -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f"{value * 100:.1f}%"
    return "-"


def _split_section(name: str, result: Mapping[str, Any]) -> list[str]:
    lines: list[str] = []
    data = _mapping(result.get("data"))
    load = _mapping(result.get("load"))
    lines.append(f"### {name}")
    lines.append("")
    lines.append(
        f"- Engine: `{result.get('engine_version')}` | config hash "
        f"`{str(result.get('engine_config_hash', ''))[:16]}...` | taxonomy "
        f"`{result.get('taxonomy_version')}` | generated `{result.get('generated_at')}`"
    )
    lines.append(
        f"- Sessions evaluated: **{_fmt(data.get('n_sessions'))}** complete RTH sessions "
        f"(bars {_fmt(data.get('n_bars_min'))}..{_fmt(data.get('n_bars_max'))}); "
        f"date range `{_fmt(load.get('date_range_start'))}` .. `{_fmt(load.get('date_range_end'))}`"
    )
    lines.append(
        f"- Split ids: {_fmt(load.get('n_split_ids'))}; excluded: `{load.get('excluded', {})}`; "
        f"gold sample size: {_fmt(load.get('n_gold_sample_ids'))}; "
        f"majority baseline from: {_fmt(load.get('majority_day_type_source'))}"
    )
    lines.append(
        f"- Human core events mapped: {_fmt(data.get('human_core_events'))} "
        f"(approximate bar-hint: {_fmt(data.get('human_events_approximate_bar_hint'))}, "
        f"unmapped: {_fmt(data.get('human_events_unmapped'))})"
    )
    lines.append("")

    # Day type
    day_type = _mapping(result.get("day_type"))
    lines.append("#### Day type (vs chart label)")
    lines.append("")
    lines.append(
        "| checkpoint | n | accuracy [95% CI] | macro-F1 [bootstrap CI] | majority acc | "
        "title-prior acc | lift vs majority | lift vs title-prior |"
    )
    lines.append("|---|---:|---|---|---:|---:|---:|---:|")
    checkpoints = _mapping(day_type.get("checkpoints"))
    majority = _mapping(_mapping(day_type.get("baseline_majority")).get("checkpoints"))
    bronze = _mapping(day_type.get("bronze_title_prior"))
    title_cp = _mapping(bronze.get("checkpoints"))
    for cp in checkpoints:
        row = _mapping(checkpoints[cp])
        mrow = _mapping(majority.get(cp))
        trow = _mapping(title_cp.get(cp))
        macro_ci = row.get("macro_f1_ci95")
        macro_text = _fmt(row.get("macro_f1"))
        if isinstance(macro_ci, list) and len(macro_ci) == 2:
            macro_text += f" [{_fmt(macro_ci[0])}, {_fmt(macro_ci[1])}]"
        lines.append(
            f"| `{cp}` | {_fmt(row.get('n'))} | {_ci(_mapping(row.get('accuracy')))} | "
            f"{macro_text} | "
            f"{_fmt(_mapping(mrow.get('accuracy')).get('value'))} | "
            f"{_fmt(_mapping(trow.get('accuracy')).get('value'))} | "
            f"{_fmt(row.get('lift_vs_majority'))} | "
            f"{_fmt(row.get('lift_vs_title_prior'))} |"
        )
    lines.append("")
    flip = _mapping(day_type.get("flip_rate"))
    lines.append(
        f"- Top-class changes across checkpoints: mean {_fmt(flip.get('mean_class_changes'))} "
        f"per session; changed at least once {_pct(flip.get('changed_at_least_once'))} "
        f"(n={_fmt(flip.get('n_sessions'))}); engine forecast flip fraction "
        f"{_pct(flip.get('fraction_engine_flips'))}."
    )
    lines.append(
        f"- Bronze title-prior: EOD title-vs-label accuracy "
        f"{_ci(_mapping(bronze.get('eod_title_vs_label_accuracy')))}; "
        f"engine-vs-title agreement {_ci(_mapping(bronze.get('eod_engine_vs_title_agreement')))}. "
        f"Noise ceiling: {_fmt(bronze.get('note'))}."
    )
    lines.append("")

    # Events
    events = _mapping(result.get("events"))
    primary = _mapping(events.get("primary"))
    overall = _mapping(primary.get("overall"))
    lines.append(f"#### Events (primary tolerance +/-{_fmt(events.get('primary_tolerance'))} bars)")
    lines.append("")
    lines.append(
        f"- Overall: precision {_ci(_mapping(overall.get('precision')))}, "
        f"recall {_ci(_mapping(overall.get('recall')))}, F1 **{_fmt(overall.get('f1'))}** "
        f"(bootstrap CI {overall.get('f1_ci95')}), "
        f"direction agreement {_ci(_mapping(overall.get('direction_agreement')))}."
    )
    latency = _mapping(overall.get("latency"))
    lines.append(
        f"- Detection latency (first-seen bar minus label bar): mean "
        f"{_fmt(latency.get('mean'), 2)}, median {_fmt(latency.get('median'), 2)}, "
        f"n={_fmt(latency.get('n'))}, insufficient={_fmt(latency.get('insufficient'))}."
    )
    fp = _mapping(primary.get("false_positives_per_day"))
    lines.append(
        f"- False positives/day: {_fmt(fp.get('fp_per_day'), 2)} "
        f"({_fmt(fp.get('total_fp'))} on {_fmt(fp.get('n_sessions'))} sessions; "
        f"{_pct(fp.get('fraction_days_with_fp'))} of days have >=1)."
    )
    lc = _mapping(events.get("flip_rate"))
    lines.append(
        f"- Lifecycle: {_fmt(lc.get('n_labels'))} labels, confirmed {_fmt(lc.get('n_confirmed'))}, "
        f"invalidated {_fmt(lc.get('n_invalidated'))}, "
        f"provisional {_fmt(lc.get('n_provisional'))}; "
        f"provisional-to-confirmed rate {_pct(lc.get('provisional_to_confirmed_rate'))}, "
        f"flip rate {_pct(lc.get('flip_rate'))}, confirmed flip rate "
        f"{_pct(lc.get('confirmed_flip_rate'))}."
    )
    random_base = _mapping(_mapping(events.get("random_timing_baseline")).get("tolerances"))
    lines.append(
        "- Random-timing baseline F1: "
        + ", ".join(
            f"+/-{tol} {_fmt(_mapping(random_base.get(tol)).get('f1'))}"
            for tol in sorted(random_base)
        )
        + f". Lift over random at primary tolerance: "
        f"{_fmt(primary.get('lift_over_random_timing_f1'))}."
    )
    lines.append("")
    lines.append(
        "| kind | support | predicted | TP | FP | FN | precision [CI] | recall [CI] | F1 | "
        "dir. agree |"
    )
    lines.append("|---|---:|---:|---:|---:|---:|---|---|---:|---|")
    per_kind = _mapping(primary.get("per_kind"))
    for kind in sorted(per_kind):
        row = _mapping(per_kind[kind])
        direction = _mapping(row.get("direction_agreement"))
        lines.append(
            f"| `{kind}` | {_fmt(row.get('support'))} | {_fmt(row.get('predicted'))} | "
            f"{_fmt(row.get('tp'))} | {_fmt(row.get('fp'))} | {_fmt(row.get('fn'))} | "
            f"{_ci(_mapping(row.get('precision')))} | {_ci(_mapping(row.get('recall')))} | "
            f"{_fmt(row.get('f1'))} | "
            f"{_ci(direction)} |"
        )
    lines.append("")
    tolerances = _mapping(events.get("tolerances"))
    lines.append("| tolerance | overall precision | overall recall | overall F1 [bootstrap CI] |")
    lines.append("|---:|---:|---:|---|")
    for tol in sorted(tolerances, key=lambda value: int(value)):
        row = _mapping(_mapping(tolerances[tol]).get("overall"))
        lines.append(
            f"| +/-{tol} | {_fmt(_mapping(row.get('precision')).get('value'))} | "
            f"{_fmt(_mapping(row.get('recall')).get('value'))} | "
            f"{_fmt(row.get('f1'))} {row.get('f1_ci95')} |"
        )
    lines.append("")
    return lines


def render_eval_report(
    dev: Mapping[str, object] | None,
    test: Mapping[str, object] | None,
    *,
    runs: list[dict[str, Any]] | None = None,
) -> str:
    """Render a deterministic Markdown report from the split artifacts."""
    lines = [
        "# Engine evaluation report (S7, auto-generated)",
        "",
        "This file is generated by `brooks evaluate`; do not edit by hand. It reports real",
        "numbers on the dev split and the single logged test run. It makes no profitability",
        "claims. Small samples (n < 15) are marked insufficient data.",
        "",
    ]
    if dev is None:
        lines.append("Dev split: **not run yet**.")
        lines.append("")
    else:
        lines.extend(_split_section("Dev split (older covered labels)", dev))
    if test is None:
        lines.append("### Test split (frozen Gold-Test sample)")
        lines.append("")
        lines.append(
            "**Not run yet** (only `brooks evaluate --split test` may read it, "
            "once per engine version)."
        )
        lines.append("")
    else:
        lines.extend(_split_section("Test split (frozen Gold-Test sample)", test))
    if runs:
        lines.append("### Logged test runs")
        lines.append("")
        lines.append("| timestamp | engine version | config hash | taxonomy | artifact |")
        lines.append("|---|---|---|---|---|")
        for run in runs:
            lines.append(
                f"| `{run.get('timestamp')}` | `{run.get('engine_version')}` | "
                f"`{str(run.get('config_hash', ''))[:16]}...` | `{run.get('taxonomy_version')}` | "
                f"`{run.get('artifact_path')}` |"
            )
        lines.append("")
    lines.extend(
        [
            "### Scope and caveats",
            "",
            "- Dev labels are Silver-Dev vision labels (older covered sessions, still pending",
            "  the plan's random/low-confidence human review); test labels are the frozen,",
            "  human-approved Gold-Test sample. Gold-Test was not used for tuning.",
            "- Human event bar positions use the chart start time when present; otherwise a",
            "  bar-index hint is used (reported as approximate) and unmapped events are counted",
            "  above. Incomplete sessions are excluded from all metrics.",
            "- Engine day-type scores are heuristic and uncalibrated. Pattern thresholds are",
            "  first-pass spec values; low precision/recall is an honest v0 baseline for S8.",
            "- Bronze/title prior is contextual only (ADR-015); its agreement with chart labels",
            "  is bounded by the stated noise ceiling and is not ground truth.",
            "- The test split is read only via the logged `brooks evaluate --split test` path;",
            "  every test run is appended to `artifacts/eval_runs.jsonl` and limited to one per",
            "  engine version.",
            "",
        ]
    )
    return "\n".join(lines) + "\n"


def summarize_for_log(result: Mapping[str, object]) -> dict[str, object]:
    """Small summary stored in the run log (no raw data/prices)."""
    data = _mapping(result.get("data"))
    day_type = _mapping(result.get("day_type"))
    events = _mapping(result.get("events"))
    eod = _mapping(_mapping(day_type.get("checkpoints")).get("eod"))
    overall = _mapping(_mapping(events.get("primary")).get("overall"))
    return {
        "n_sessions": data.get("n_sessions"),
        "day_type_eod_accuracy": _mapping(eod.get("accuracy")).get("value"),
        "day_type_eod_macro_f1": eod.get("macro_f1"),
        "event_precision": _mapping(overall.get("precision")).get("value"),
        "event_recall": _mapping(overall.get("recall")).get("value"),
        "event_f1": overall.get("f1"),
    }
