#!/usr/bin/env python3
"""CLI entry point: sync a Notion workspace into a Git Markdown wiki.

Head-less by design — run from cron / n8n / GitHub Actions:

    python scripts/sync.py --auto

Flags: --config PATH, --no-llm (pure code, no claude), --dry-run.
"""

import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from vaultweaver.config import ConfigError, load_config  # noqa: E402
from vaultweaver.sync import run  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Sync Notion (SSOT) into a Git Markdown wiki.")
    ap.add_argument("--config", "-c", default=None, help="path to vaultweaver.yaml")
    ap.add_argument("--auto", action="store_true", help="head-less mode (default behaviour)")
    ap.add_argument("--no-llm", action="store_true", help="disable all claude -p steps")
    ap.add_argument("--dry-run", action="store_true", help="report changes without writing/committing")
    args = ap.parse_args(argv)

    try:
        cfg = load_config(args.config)
    except ConfigError as e:
        print(f"config error: {e}", file=sys.stderr)
        return 2

    try:
        run(cfg, use_llm=not args.no_llm, dry_run=args.dry_run)
    except Exception as e:  # surface a clean message for unattended runs
        print(f"sync failed: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
