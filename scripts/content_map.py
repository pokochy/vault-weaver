#!/usr/bin/env python3
"""CLI entry point: rebuild the content-map index in the wiki README.

    python scripts/content_map.py            # refresh (LLM summaries for changed docs)
    python scripts/content_map.py --all      # force re-summarise every document
    python scripts/content_map.py --no-llm   # pure-code summaries (first line)
"""

import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from vaultweaver.cache import Cache  # noqa: E402
from vaultweaver.config import ConfigError, load_config  # noqa: E402
from vaultweaver.content_map import build_content_map  # noqa: E402
from vaultweaver.gitio import WikiTarget  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Rebuild the wiki content-map index.")
    ap.add_argument("--config", "-c", default=None, help="path to vaultweaver.yaml")
    ap.add_argument("--all", action="store_true", help="re-summarise every document")
    ap.add_argument("--no-llm", action="store_true", help="disable claude -p summaries")
    args = ap.parse_args(argv)

    try:
        cfg = load_config(args.config)
    except ConfigError as e:
        print(f"config error: {e}", file=sys.stderr)
        return 2

    target = WikiTarget(cfg.wiki, cfg.git, cfg.base_dir)
    wiki = target.ensure()
    cache = Cache.load(target.cache_path())
    if args.all:
        cache.invalidate_prefix("summary::")

    n = build_content_map(wiki, cfg.llm, cache, cfg.wiki.assets_subdir, use_llm=not args.no_llm)
    cache.save()
    print(f"indexed {n} document(s) -> {wiki / 'README.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
