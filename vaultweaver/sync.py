"""The sync orchestrator: Notion -> Markdown wiki -> Git commit/push.

Pure-code path: fetch every root, render pages, download assets, write only *changed*
files (content-hash cache), rebuild the content-map tree, commit the wiki, push.
LLM path (optional, changed docs only): tag suggestions, content-map summaries, and the
commit-message digest. With ``use_llm=False`` or no ``claude`` CLI, sync still completes.
"""

from __future__ import annotations

from typing import Callable, Dict, List

from . import convert, frontmatter, tagging
from .cache import Cache, digest_text
from .config import Config
from .content_map import build_content_map
from .digest import make_digest
from .gitio import WikiTarget
from .notion import NotionClient


def run(
    cfg: Config,
    *,
    use_llm: bool = True,
    dry_run: bool = False,
    log: Callable[[str], None] = print,
) -> Dict:
    cfg.require_notion_token()
    if not cfg.notion.roots:
        log("[warn] notion.roots is empty — nothing to sync (check vaultweaver.yaml)")
    target = WikiTarget(cfg.wiki, cfg.git, cfg.base_dir)
    wiki_path = target.ensure()
    cache = Cache.load(target.cache_path())  # cache lives OUTSIDE the wiki tree
    client = NotionClient(cfg.notion.token, assets_subdir=cfg.wiki.assets_subdir)

    written = 0
    skipped = 0
    changed: List[str] = []

    for root in cfg.notion.roots:
        log(f"[notion] fetching root '{root.name}' ({root.id})")
        pages = client.fetch_root(root.id, root.name, cfg.notion.exclude_titles)
        for page in pages:
            md_path = wiki_path.joinpath(*page.path[:-1], page.path[-1] + ".md")
            rel = md_path.relative_to(wiki_path).as_posix()
            content_digest = digest_text(page.markdown)
            key = "page::" + page.id

            if not cache.changed(key, content_digest) and md_path.exists():
                skipped += 1
                continue

            # page renamed in Notion -> remove the stale file so it isn't duplicated/orphaned
            prev_rel = cache.get("path::" + page.id)
            if prev_rel and prev_rel != rel and not dry_run:
                old = wiki_path / prev_rel
                if old.exists() and old.resolve() != md_path.resolve():
                    old.unlink()
                    cache.update("summary::" + prev_rel, None)
                    log(f"[rename] {prev_rel} -> {rel}")

            assets_root = (md_path.parent / cfg.wiki.assets_subdir).resolve()
            for asset in page.assets:
                dest = (assets_root / asset["name"]).resolve()
                if dest.parent != assets_root:  # defence in depth against path traversal
                    log(f"[warn] skip unsafe asset path: {asset['name']}")
                    continue
                if not convert.download(asset["url"], dest):
                    log(f"[warn] asset download failed: {asset['name']}")

            existing_tags: List[str] = []
            if md_path.exists():
                old_fm, _ = frontmatter.split(md_path.read_text(encoding="utf-8"))
                existing_tags = old_fm.get("tags") or []
            tags = tagging.suggest_tags(
                page.title, page.markdown, cfg.llm, existing_tags, use_llm=use_llm
            )
            fm = frontmatter.build(title=page.title, notion_url=page.url, tags=tags)

            if dry_run:
                log(f"[dry-run] would write {rel}")
            else:
                frontmatter.write(md_path, fm, page.markdown)
            cache.update(key, content_digest)
            cache.update("path::" + page.id, rel)  # track location for rename detection
            cache.update("summary::" + rel, None)  # invalidate content-map summary
            changed.append(rel)
            written += 1
            log(f"[write] {rel}" + (f"  tags={tags}" if tags else ""))

    result: Dict = {
        "written": written,
        "skipped": skipped,
        "indexed": 0,
        "changed": changed,
        "committed": False,
        "pushed": False,
        "message": "",
    }

    if dry_run:
        log(f"[dry-run] {written} page(s) would change, {skipped} unchanged")
        return result

    result["indexed"] = build_content_map(
        wiki_path, cfg.llm, cache, cfg.wiki.assets_subdir, use_llm=use_llm
    )
    cache.save()

    repo_dir = target.repo()
    body = make_digest(
        repo_dir, cfg.llm, pathspec=[str(wiki_path)], use_llm=use_llm
    ) or "no textual changes"
    message = cfg.git.commit_prefix + body
    if target.commit(message):
        result["committed"] = True
        result["message"] = message
        log(f"[git] committed: {message}")
        if target.push():
            result["pushed"] = True
            log("[git] pushed")
    else:
        log("[git] nothing to commit")

    log(
        f"[done] {written} written, {skipped} unchanged, {result['indexed']} indexed"
    )
    return result
