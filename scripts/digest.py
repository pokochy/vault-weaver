#!/usr/bin/env python3
"""CLI entry point: print a one-line change digest for the wiki.

    python scripts/digest.py                 # digest of uncommitted wiki changes
    python scripts/digest.py --since HEAD~5   # digest of a commit range
    python scripts/digest.py --no-llm         # deterministic template digest

Useful as a notification line or to preview the commit subject sync would use.
"""

import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from vaultweaver.config import ConfigError, load_config  # noqa: E402
from vaultweaver.digest import make_digest  # noqa: E402
from vaultweaver.gitio import WikiTarget  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Print a one-line change digest for the wiki.")
    ap.add_argument("--config", "-c", default=None, help="path to vaultweaver.yaml")
    ap.add_argument("--since", default=None, help="git ref; digest the range <since>..HEAD")
    ap.add_argument("--no-llm", action="store_true", help="disable claude -p summary")
    args = ap.parse_args(argv)

    try:
        cfg = load_config(args.config)
    except ConfigError as e:
        print(f"config error: {e}", file=sys.stderr)
        return 2

    target = WikiTarget(cfg.wiki, cfg.git, cfg.base_dir)
    wiki = target.ensure()
    msg = make_digest(
        target.repo(), cfg.llm, since=args.since, pathspec=[str(wiki)], use_llm=not args.no_llm
    )
    print(msg or "(no changes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
