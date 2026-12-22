"""Persistence helpers for S7 evaluation artifacts and run logs."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def write_json_artifact(path: Path, payload: Mapping[str, object]) -> None:
    """Write deterministic LF JSON (sorted keys, trailing newline)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    """Read a JSONL file, returning an empty list when it does not exist."""
    if not path.is_file():
        return []
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict):
            records.append(item)
    return records


def append_jsonl(path: Path, record: Mapping[str, object]) -> None:
    """Append one compact JSON record with LF newline."""
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, sort_keys=True, ensure_ascii=False) + "\n"
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(line)


def ensure_test_run_allowed(runs_path: Path, engine_version: str) -> None:
    """Enforce the plan rule: at most one logged test run per engine version."""
    for record in read_jsonl(runs_path):
        if record.get("split") == "test" and record.get("engine_version") == engine_version:
            raise RuntimeError(
                f"test split already evaluated for engine version {engine_version!r} "
                f"(run at {record.get('timestamp')}); bump engine version for a new candidate"
            )


def append_eval_run(
    runs_path: Path,
    *,
    split: str,
    engine_version: str,
    config_hash: str,
    taxonomy_version: str,
    artifact_path: str,
    summary: Mapping[str, object],
) -> dict[str, object]:
    """Append one evaluation run record (plan S7 run-log schema)."""
    record: dict[str, object] = {
        "timestamp": datetime.now(UTC).isoformat(timespec="seconds"),
        "split": split,
        "engine_version": engine_version,
        "config_hash": config_hash,
        "taxonomy_version": taxonomy_version,
        "artifact_path": artifact_path,
        "summary": dict(summary),
    }
    append_jsonl(runs_path, record)
    return record
