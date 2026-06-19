# Architecture

Notion is the single source of truth. vault-weaver performs a one-way sync:

```
Notion  ->  Git Markdown wiki  ->  opened as an Obsidian vault
```

The whole sync is deterministic Python. An optional LLM layer (`claude -p`) runs
head-lessly on **changed documents only**, for three cosmetic enrichments. Every LLM
step degrades to pure code if the CLI is missing or disabled, so a run never depends on
it.

## Module map (`vaultweaver/*.py`)

| Module | Responsibility |
|---|---|
| `config.py` | Load and validate `vaultweaver.yaml`; interpolate `${ENV}`; expose typed dataclasses (`Config`, `NotionConfig`, `WikiConfig`, `LLMConfig`, `GitConfig`, `BootstrapConfig`). |
| `notion.py` | Notion API client + block→Markdown converter. Walks a root page or database recursively, renders each page to Obsidian-flavoured Markdown, records assets to download. Pure code, no LLM. |
| `convert.py` | Attachment/asset conversion and download (images, PDFs via pdfminer, other files via markitdown). Pure code. |
| `frontmatter.py` | Split / build / write YAML frontmatter (`title`, `source`, `notion_url`, `last_synced`, `tags`) around Markdown bodies. |
| `cache.py` | SHA-256 content hashing and a tiny JSON cache (`.vaultweaver/cache/<hash>.json`, outside the wiki tree): per-page digests and per-document summaries, so unchanged pages are skipped. |
| `tagging.py` | Suggest Obsidian frontmatter tags for a changed doc (LLM when enabled, else pure-code fallback; preserves existing tags). |
| `content_map.py` | Rebuild the README content-map index (file tree + links + one-line summaries) between marker comments in `<wiki>/README.md`. |
| `digest.py` | Produce the one-line commit-message body from the staged diff (LLM when enabled, else pure-code fallback). |
| `llm.py` | Thin wrapper around the `claude -p` CLI: availability check, content truncation, run (text) and run_json. Returns `None` on any failure for graceful degradation. |
| `gitio.py` | Resolve where the wiki is written (in-repo folder vs cloned separate repo) and stage/commit/push only the right pathspec. |
| `bootstrap.py` | Session-startup status summary (state files + recent git log) for `scripts/bootstrap.py`. |
| `sync.py` | The orchestrator that ties all of the above together end to end. |

CLI entry points in `scripts/` (`sync.py`, `content_map.py`, `digest.py`,
`bootstrap.py`) are thin wrappers that load the config and call into these modules.

## End-to-end data flow

`sync.run()` (in `sync.py`) is the spine:

1. **Validate.** `cfg.require_notion_token()` aborts early if the token is empty.
2. **Resolve target.** `WikiTarget(cfg.wiki, cfg.git, cfg.base_dir).ensure()` either
   resolves `wiki.dir` inside the current repo, or clones/pulls `wiki.repo` into
   `.vaultweaver/clones/` and points at `repo.subdir`. Returns the wiki path.
3. **Load cache.** `Cache.load(target.cache_path())` (resolves to `.vaultweaver/cache/<hash>.json`, outside the wiki tree).
4. **Fetch + render.** For each `notion.roots` entry, `NotionClient.fetch_root()`
   walks the page/database tree and returns `NotionPage` objects, each carrying its
   folder `path`, rendered `markdown`, `assets`, and source `url`. Rendering is pure
   deterministic block→Markdown (`NotionClient._render`).
5. **Change detection.** For each page, `digest_text(page.markdown)` is compared with
   the cached digest under key `page::<id>`. If unchanged **and** the `.md` already
   exists, the page is skipped entirely — no asset download, no write, no LLM.
6. **Write changed pages.** For a changed page: download its assets into
   `<page-dir>/<assets_subdir>/`; compute tags via `tagging.suggest_tags(...)` (LLM
   gated by `llm.tags` + `use_llm` + CLI availability, else fallback, existing tags
   preserved); build frontmatter; write the file (unless `--dry-run`). The cache is
   updated (`page::<id>` → new digest) and the per-document summary key
   `summary::<rel>` is invalidated so the content map will refresh it.
7. **Content map.** `build_content_map(...)` walks every `*.md` (skipping the root
   README and the assets subdir), renders the tree/links, and fills each one-line
   summary from cache, LLM (gated by `llm.content_map`), or the first-line fallback.
   The block is injected between marker comments in `<wiki>/README.md`.
8. **Persist cache.** `cache.save()`.
9. **Commit + push.** `make_digest(...)` builds the commit body (LLM gated by
   `llm.digest`, else fallback `"no textual changes"`); the message is
   `git.commit_prefix + body`. `target.commit(message)` stages the correct pathspec
   and commits (empty diff → no commit). If `git.push` is set and a remote exists,
   `target.push()` pushes.

A `--dry-run` short-circuits after step 6 (logging what would change) and writes
nothing.

## Pure code vs `claude -p`

**Pure deterministic Python (zero LLM tokens).** Everything load-bearing:

- Notion API fetch and pagination (`notion.py` `_fetch_children`, `_query_db`).
- Block→Markdown conversion (`notion.py` `_render`, `_rt`, `_media`, `_table`).
- Asset download / conversion (`convert.py`).
- Content hashing and the skip-unchanged cache (`cache.py`).
- Frontmatter build/write (`frontmatter.py`).
- Content-map tree, links, and injection (`content_map.py`).
- Git stage / commit / push (`gitio.py`).

**Optional LLM (`claude -p`), changed documents only, three uses:**

1. **Content-map summaries** — one sentence per changed doc in the README index
   (`content_map.py` `_summary_for`, gated by `llm.content_map`).
2. **Commit-message digest** — a one-line description of the change set
   (`digest.py`, gated by `llm.digest`).
3. **Frontmatter tags** — Obsidian tag suggestions for changed docs
   (`tagging.py`, gated by `llm.tags`).

The boundary is enforced in `llm.py`: `available()` checks `shutil.which(command)`;
`run()` / `run_json()` return `None` on a missing CLI, non-zero exit, timeout, or
exception. Callers truncate content with `truncate(text, max_chars)` first and treat
`None` as "use the pure-code fallback". The global `use_llm` flag (inverted by
`--no-llm`) and each `llm.*` boolean provide additional opt-out points. Net effect: the
LLM only ever sees changed documents, always truncated, and never blocks a sync.

## Content-hash cache

`.vaultweaver/cache/<hash>.json` (outside the wiki tree, never committed) is a flat JSON map of key → value:

- `page::<notion_page_id>` → SHA-256 of the rendered Markdown. `Cache.changed(key,
  digest)` is `True` when the stored value differs (or is absent). Combined with the
  `md_path.exists()` check, an unchanged page is skipped with no I/O and no LLM.
- `summary::<rel_posix_path>` → the cached one-line content-map summary for that file.
  Writing a changed page sets this to `None` (invalidate); `content_map._summary_for`
  recomputes only when the cached value is falsy.

`digest_text` is `hashlib.sha256(text.encode("utf-8")).hexdigest()`. The cache is loaded
once at the start of a run and saved once near the end (after the content map is built).

## Folder model

Governed by each `NotionPage.path` (a list of folder segments; the last element is the
file stem) produced in `notion.py`:

- **Root page** `R` → `R.md` (root content) plus a `R/` folder for its children.
- **Child page** `C` under root `R` → `R/C.md`, plus `R/C/` for its grandchildren.
  Recursion is depth-capped at `_MAX_DEPTH = 8`.
- **Database root** `R` → one file per row, `R/<RowTitle>.md`; a row may itself have
  child pages, which nest under `R/<RowTitle>/`.

Titles are sanitised with `safe_name` (illegal filename characters → `-`); asset
filenames with `safe_filename`, de-duplicated within a page. Each file gets YAML
frontmatter (`title`, `source: notion`, `notion_url`, `last_synced`, `tags`). In the
written path, `sync.py` joins the path segments and appends `.md`:
`wiki_path.joinpath(*page.path[:-1], page.path[-1] + ".md")`.

Write targets differ by mode (`gitio.py`):

- **In-repo** (`wiki.dir`): the wiki path is resolved inside the current repo; only
  that folder is staged (`-- <wiki_path>` pathspec).
- **Separate repo** (`wiki.repo`): cloned/pulled into `.vaultweaver/clones/<repo>`,
  written under `repo.subdir`, and the whole tree is staged (`-A`).

## Extension points

### Add a Notion block type

Block rendering lives in `NotionClient._render` (`notion.py`). Each block has a `type`
`t` and a payload `b[t]`. To support a new block type, add an `elif t == "<type>":`
branch that calls `push(<markdown>, blocklevel=...)`. Use `blocklevel=True` for
standalone blocks (a blank line is appended after) and `False` for list items. Inline
formatting (bold/italic/code/links/equations) is handled by `_rt`; reuse it for
rich-text payloads (`data.get("rich_text", [])`). For media, follow `_media`, which
appends to `assets` so the file is downloaded and referenced under `assets_subdir`.
Nested children are auto-rendered by the recursion at the bottom of `_render`; if your
new type owns its children (like `table` or `child_page`), add it to the exclusion tuple
there and handle them yourself. Unknown block types are silently ignored except for
their children (column_list/column/synced_block fall through to the recursion).

### Swap the LLM command

The model interface is `vaultweaver/llm.py`, invoked as
`echo "<content>" | <command> -p "<instruction>"` (instruction as `-p`, document piped
on stdin, optional `--model`). To use a different CLI, set `llm.command` (and optionally
`llm.model`) in the config to any executable that accepts the same `-p <instruction>` /
stdin contract and prints its answer to stdout. For `run_json` callers the reply may be
fenced in a ```` ```json ```` block — `_strip_code_fence` removes it before parsing. To
disable the LLM entirely, set the three `llm.*` booleans to `false`, pass `--no-llm`, or
simply leave `claude` (or your `llm.command`) off `PATH`; every step then uses its
pure-code fallback.
