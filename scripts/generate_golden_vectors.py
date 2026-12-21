"""Generate the engine v0 golden vectors (S6).

Usage::

    python scripts/generate_golden_vectors.py [--check]

``--check`` fails when ``tests/golden/engine_v0.json`` differs from the current
engine output (useful after an intentional spec/config change).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "src") not in sys.path:
    sys.path.insert(0, str(REPO / "src"))

from brooks_lab.engine.golden import build_golden_bundle, dump_golden_bundle  # noqa: E402
from brooks_lab.infrastructure.engine_config import load_engine_config  # noqa: E402

GOLDEN_PATH = REPO / "tests" / "golden" / "engine_v0.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify the file is up to date")
    args = parser.parse_args(argv)
    config = load_engine_config()
    if args.check:
        if not GOLDEN_PATH.exists():
            print(f"missing golden file: {GOLDEN_PATH}")
            return 1
        expected = json.dumps(build_golden_bundle(config), indent=2, sort_keys=True) + "\n"
        actual = GOLDEN_PATH.read_text(encoding="utf-8")
        if actual != expected:
            print("golden vectors are stale; regenerate with scripts/generate_golden_vectors.py")
            return 1
        print(f"golden vectors up to date: {GOLDEN_PATH.relative_to(REPO)}")
        return 0
    dump_golden_bundle(config, GOLDEN_PATH)
    print(f"wrote {GOLDEN_PATH.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
