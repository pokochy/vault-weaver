---
name: vault-weaver
description: This skill should be used when setting up or running a Notion-to-Git-to-Obsidian wiki sync, configuring vaultweaver.yaml, scheduling vault-weaver to run head-lessly, or troubleshooting Notion sync (for example an empty wiki or missing LLM summaries).
version: 0.1.0
---

# vault-weaver

## Overview

vault-weaver performs a one-way sync where Notion is the single source of truth: Notion -> a Git Markdown wiki -> opened as an Obsidian vault. It fetches one or more Notion root pages or databases, renders each page to Markdown with YAML frontmatter, downloads embedded assets, writes only the documents that changed, rebuilds a content-map index in the wiki `README.md`, and commits (optionally pushes) the result. An optional LLM layer runs the `claude -p` CLI head-lessly on changed documents only, for three narrow jobs: content-map summaries, a one-line commit-message digest, and Obsidian frontmatter tags.

The whole sync is deterministic Python. The LLM layer is opt-in and degrades gracefully: if the `claude` CLI is missing or `--no-llm` is passed, every step falls back to a pure-code result and the sync still completes.

## When to use

Use this skill when the user wants to:

- Set up a Notion-to-Git-to-Obsidian wiki for the first time.
- Run or re-run the sync (`python scripts/sync.py --auto`).
- Edit `vaultweaver.yaml` (roots, wiki target, LLM options, git options).
- Schedule vault-weaver to run on cron, n8n, or GitHub Actions.
- Diagnose a failed or empty sync, missing pages, or missing LLM summaries/tags.
- Produce a change digest or a fresh-session status summary of the wiki.

## Prerequisites

- Python 3.10 or newer.
- Install dependencies from the repo root: `pip install -r requirements.txt` (installs `notion-client`, `PyYAML`, `requests`).
- Optional, only if Notion pages embed uploaded PDF/Office files that should be converted to Markdown: `pip install markitdown pdfminer.six`. `markitdown` handles a broad set of formats; `pdfminer.six` is the PDF fallback. If neither is installed, embedded office/PDF files are downloaded but not converted, and the sync still succeeds.
- Optional, only for the LLM layer: the `claude` CLI on `PATH`. Without it, the three LLM steps are skipped automatically.

## Setup

1. **Create a Notion integration.** Go to https://www.notion.so/my-integrations and create an internal integration. Copy its token.
2. **Set the token in the environment.** Export it as `NOTION_TOKEN` (for example `export NOTION_TOKEN=secret_...`). The config reads `${NOTION_TOKEN}` at runtime, so the token never lives in the YAML file.
3. **Copy the config.** From the repo root, copy `config.example.yaml` to `vaultweaver.yaml` and edit it. Relative paths in the config resolve against the config file's own directory.
4. **Fill in `notion.roots`.** Each entry is a top-level subtree: `id` is a Notion page or database id (32 hex characters, dashes optional) and `name` becomes the top-level folder in the wiki. Add one entry per subtree. Use `notion.exclude_titles` to skip pages by exact title (for example `Private`).
5. **Share the pages with the integration.** This is the step most often missed. In Notion, open each root page or database, use the connection/share menu, and grant the integration access. The Notion API only returns pages the integration can see. If pages are not shared, the wiki comes out empty. See `references/notion-setup.md`.
6. **Choose the wiki target** (see "Choosing wiki.dir vs wiki.repo" below) and review the `llm`, `git`, and `bootstrap` sections.

## Running

Four CLI entry points live under `scripts/`. Each accepts `--config PATH` (defaults to `vaultweaver.yaml`) and resolves config-relative paths.

### `python scripts/sync.py [--auto] [--no-llm] [--dry-run]`

The primary command. It fetches every configured root, renders pages to Markdown, downloads assets into the per-page assets folder, and writes only documents whose content hash changed (unchanged pages are skipped entirely via a content-hash cache kept outside the wiki). It then rebuilds the content-map index in `README.md`, commits the wiki with a digest-derived message, and pushes when `git.push` is true.

- `--auto`: head-less mode, the default behaviour; useful as an explicit marker in scheduled jobs.
- `--no-llm`: disable all `claude -p` steps (tags, content-map summaries, digest) and use pure-code fallbacks.
- `--dry-run`: report which pages would change without writing, committing, or pushing.

### `python scripts/content_map.py [--all] [--no-llm]`

Rebuilds only the content-map index in the wiki `README.md` without re-fetching Notion. By default it refreshes summaries for documents marked changed in the cache.

- `--all`: invalidate every cached summary and re-summarise every document.
- `--no-llm`: use pure-code summaries (the document's first meaningful line) instead of `claude -p`.

### `python scripts/digest.py [--since REF] [--no-llm]`

Prints a one-line change digest for the wiki. With no arguments it digests uncommitted wiki changes; this is the same subject line `sync.py` would use for its commit. Useful as a notification line or commit-subject preview.

- `--since REF`: digest the commit range `REF..HEAD` (for example `--since HEAD~5`).
- `--no-llm`: produce a deterministic template digest instead of an LLM summary.

### `python scripts/bootstrap.py`

Prints a deterministic, no-LLM status summary for a fresh session: wiki state, recent git activity, and the contents listed by `bootstrap.state_files`. Point an agent at this at session start to grasp current state. `bootstrap.git_log_count` controls how many recent commits are shown.

## The token-saving design

Token frugality is the central design point. The entire sync path is pure deterministic Python and uses zero LLM tokens: Notion API fetch, Notion-block to Markdown conversion, attachment conversion via `markitdown`/`pdfminer`, content hashing, and git commit/push. The `claude -p` CLI is invoked only on documents that actually changed, and only for three things:

1. **Content-map summaries** — a one-line description per changed document in the README index.
2. **Commit-message digest** — a single-line summary of the change set for the commit subject.
3. **Frontmatter tags** — suggested Obsidian tags for changed documents.

Each LLM call truncates document content to `llm.max_chars`, so even changed documents send a bounded amount of text. Unchanged pages never reach the model because the content-hash cache (kept outside the wiki under `.vaultweaver/`, keyed by Notion page id) skips them before any write or LLM call. Every LLM step is individually toggleable in config (`llm.content_map`, `llm.digest`, `llm.tags`) and the whole layer can be disabled per run with `--no-llm`. If the `claude` CLI is absent, each step silently falls back to its pure-code equivalent.

## Scheduling

vault-weaver is built for head-less, scheduled execution rather than interactive use. The canonical scheduled command is `python scripts/sync.py --auto`. Reference example configurations:

- `examples/crontab.txt` — a cron entry running the sync on a fixed interval.
- `examples/n8n-workflow.json` — an importable n8n workflow that runs the sync and can chain notifications.
- `examples/github-actions.yml` — a GitHub Actions workflow that runs the sync on a schedule.

All three need `NOTION_TOKEN` available in the environment (and, for pushing, a git remote and credentials). The `claude` CLI is optional in scheduled runs; omit it (or pass `--no-llm`) to skip the LLM layer entirely.

## Choosing wiki.dir vs wiki.repo

The `wiki` config section selects where the Markdown lives:

- **`wiki.dir` (Option A, default).** A folder inside the current git repo (default `./wiki`). Only that folder is committed by the sync. Choose this when the wiki should live alongside the project that runs the sync.
- **`wiki.repo` (Option B).** A separate git repo cloned under `.vaultweaver/clones/`, defined by `repo.url`, `repo.branch`, and `repo.subdir`. Choose this for a dedicated team-vault that members clone and open directly in Obsidian, kept independent of the project repo.

Use exactly one of the two. `wiki.assets_subdir` (default `_assets`) names the per-page folder that downloaded images and files go into, regardless of which option is chosen.

## Troubleshooting

- **Empty wiki / pages missing.** Almost always the root pages were not shared with the Notion integration. Open each root in Notion and grant the integration access, then re-run. Also confirm each `notion.roots` `id` is correct and that the title is not listed under `notion.exclude_titles`. See `references/notion-setup.md`.
- **No LLM summaries, tags, or digest.** The `claude` CLI is missing from `PATH`, or a step is disabled (`--no-llm`, or `llm.content_map`/`llm.digest`/`llm.tags` set to false). This is not an error; the sync completes with pure-code fallbacks. Install/locate the CLI or enable the step to restore LLM output.
- **`config error` / token errors.** `NOTION_TOKEN` is unset or the config path is wrong. Confirm the environment variable is exported in the same shell and that `--config` points at the right file.
- **Attachments not converted to Markdown.** Install the optional extras: `pip install markitdown pdfminer.six`. Without them, files are downloaded but left unconverted.
- **Nothing committed.** If no page content changed, the cache skips all pages and git reports nothing to commit. Use `--dry-run` to see what (if anything) would change, or edit a Notion page and re-sync.

## Additional resources

- `references/notion-setup.md` — creating the integration, finding page/database ids, and sharing pages.
- `references/configuration.md` — every `vaultweaver.yaml` field explained.
- `references/architecture.md` — the pure-code sync pipeline and where the three LLM steps plug in.
