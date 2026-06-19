#!/usr/bin/env python3
"""CLI entry point: print a fresh-session status summary (wiki + git + state files).

    python scripts/bootstrap.py

Deterministic, no LLM. Point an agent at this at session start to grasp current state.
"""

import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from vaultweaver.bootstrap import summarize  # noqa: E402
from vaultweaver.config import ConfigError, load_config  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Print a fresh-session status summary.")
    ap.add_argument("--config", "-c", default=None, help="path to vaultweaver.yaml")
    args = ap.parse_args(argv)

    try:
        cfg = load_config(args.config)
    except ConfigError as e:
        print(f"config error: {e}", file=sys.stderr)
        return 2

    print(summarize(cfg))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
