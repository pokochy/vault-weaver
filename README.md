# vault-weaver

Notion is the single source of truth; vault-weaver mirrors it one-way into a Git Markdown wiki you open as an Obsidian vault. The sync is pure deterministic Python and spends zero LLM tokens by default.

## What it does

vault-weaver unifies four tools around one rule: **Notion is the source of truth, everything downstream is a generated mirror.**

- You author and organize in **Notion** (pages and databases).
- vault-weaver fetches those roots through the Notion API and renders each page to **Obsidian-flavoured Markdown** with YAML frontmatter, downloading uploaded images and files alongside each page.
- The wiki is a **Git** repository (a folder in your current repo, or a separate cloned repo), so every sync is a commit you can review, diff, and push.
- You open the wiki folder as an **Obsidian vault** for local reading, backlinks, and graph view — no plugins, no lock-in, just Markdown.

The flow is strictly one-way (Notion -> wiki). Editing the Markdown never writes back to Notion; the next sync regenerates changed pages from Notion. An **optional LLM layer** (the `claude -p` CLI, run head-lessly) adds nicer commit messages, a content-map index, and Obsidian tags — but only ever looks at the documents that actually changed.

## Data flow

```
                                     Notion  (single source of truth)
                                        |
                                        |  Notion API: walk roots,
                                        |  render blocks -> Markdown,
                                        |  collect asset URLs
                                        v
                              +--------------------+
                              |  scripts/sync.py   |   pure Python, 0 tokens
                              +--------------------+
                                        |
                 content hash per page (cached outside the wiki)
                 unchanged pages  -->  SKIPPED (no write, no LLM)
                                        |
                       changed pages only
                                        v
          +------------------------------------------------------+
          |   Markdown wiki/   +   _assets/  (images & files)    |
          |   YAML frontmatter: title, source, notion_url, tags  |
          +------------------------------------------------------+
                                        |
                                        |          .------------------------------------.
                                        |          |  optional:  claude -p              |
                  changed docs only ----+--------> |  (1) content-map README summaries  |
                                        |          |  (2) one-line commit digest        |
                                        |          |  (3) Obsidian frontmatter tags     |
                                        |          '------------------------------------'
                                        v               (skipped entirely with --no-llm
                              +--------------------+      or if `claude` is absent)
                              |  git commit + push |
                              +--------------------+
                                        |
                                        v
                          Obsidian vault  (open the wiki folder)
```

## Key ideas: token frugality

Token frugality is the central design principle, not an afterthought:

- **The whole sync is pure deterministic Python.** Fetching from Notion, converting blocks to Markdown, downloading and converting attachments, content hashing, and the Git commit/push all run with **zero LLM tokens**. If you never enable the LLM layer, vault-weaver still does its entire job.
- **Unchanged pages are skipped via a hash cache.** A content hash for every Notion page is stored in a content-hash cache kept **outside** the wiki (under `.vaultweaver/`, never committed). On the next run, a page whose content hash matches and whose file already exists is skipped completely — no rewrite, no commit churn, and no LLM call.
- **`claude -p` runs only on changed documents**, and only for three narrow jobs: (1) one-line summaries for the content-map README index, (2) a single-line commit-message digest, and (3) suggested Obsidian frontmatter tags. Document content sent to the model is truncated to `llm.max_chars`.
- **Every LLM step degrades gracefully.** If the `claude` CLI is missing, or you pass `--no-llm`, or you set a step to `false` in config, that step falls back to deterministic code (template commit subject, plain content map, existing tags preserved) and the sync still completes.

## Features

- One-way Notion -> Git Markdown -> Obsidian sync, with Notion as the single source of truth.
- Pure-Python Notion-block -> Markdown rendering: headings, lists, to-dos, toggles, quotes, callouts, code blocks, equations, tables, dividers, bookmarks/embeds, and nested children.
- Folder model that mirrors a workspace: a root page becomes `<root>.md` plus a `<root>/` folder; child pages nest as `<root>/<Title>.md`; a database root becomes one file per row.
- Asset handling: uploaded images and files are downloaded into a per-page `_assets/` folder; external media is linked in place. Optional `markitdown` / `pdfminer.six` convert embedded office/PDF attachments to Markdown.
- YAML frontmatter on every file: `title`, `source: notion`, `notion_url`, `last_synced`, and `tags`.
- Content-hash cache so only changed pages are written and committed.
- Optional LLM layer (`claude -p`) for content-map summaries, commit-message digests, and tag suggestions — each independently toggleable and each with a pure-code fallback.
- Two wiki targets: a folder in the current repo, or a separate cloned Git repo (handy for a dedicated team vault).
- Environment-variable interpolation (`${NOTION_TOKEN}`) so no secret lives in the config file.
- Head-less by design: `--auto`, `--no-llm`, and `--dry-run` for unattended runs from cron, n8n, or GitHub Actions.
- Installable as a Claude Code plugin or standalone via `pip`.

## Install

### As a Claude Code plugin

Install the plugin from this repository so the `vault-weaver` skill is available inside Claude Code:

```
/plugin install vault-weaver@pokochy/vault-weaver
```

The plugin bundles `skills/vault-weaver/SKILL.md`; the Python library and CLIs still run with the standalone setup below.

### Standalone (git clone + pip)

```bash
git clone https://github.com/pokochy/vault-weaver.git
cd vault-weaver
pip install -r requirements.txt
```

Core dependencies are `notion-client`, `PyYAML`, and `requests`. Attachment conversion is optional:

```bash
pip install markitdown pdfminer.six   # only if Notion pages embed uploaded office/PDF files
```

The `claude` CLI is optional — install it only if you want the LLM layer.

## Quickstart

1. **Create a Notion integration** at <https://www.notion.so/my-integrations> and copy its internal token. See [references/notion-setup.md](references/notion-setup.md).
2. **Share each root page or database** with that integration so the API can read it.
3. **Export the token** so the config can interpolate it:
   ```bash
   export NOTION_TOKEN=secret_xxx        # Windows PowerShell: $env:NOTION_TOKEN="secret_xxx"
   ```
4. **Create your config** from the template and edit the `notion.roots` ids/names:
   ```bash
   cp config.example.yaml vaultweaver.yaml
   ```
5. **Preview without writing** to confirm what would change:
   ```bash
   python scripts/sync.py --dry-run
   ```
6. **Run the sync** (pure code, no tokens):
   ```bash
   python scripts/sync.py --auto --no-llm
   ```
   Or enable the LLM layer (commit digest, content map, tags on changed docs only) by dropping `--no-llm`:
   ```bash
   python scripts/sync.py --auto
   ```
7. **Open the wiki folder** (`./wiki` by default) as a vault in Obsidian.

### CLI reference

```bash
python scripts/sync.py        [--config PATH] [--auto] [--no-llm] [--dry-run]
python scripts/content_map.py [--config PATH] [--all]  [--no-llm]
python scripts/digest.py      [--config PATH] [--since REF] [--no-llm]
python scripts/bootstrap.py   [--config PATH]
```

- `sync.py` is the primary command: fetch, render, write changed pages, rebuild the content map, commit, push.
- `content_map.py` regenerates the README content-map index (`--all` re-summarises every document).
- `digest.py` prints a one-line change digest (a `--since REF` digests the `REF..HEAD` range).
- `bootstrap.py` prints a session/status snapshot (configured state files plus recent git log).

## Configuration

Config lives in a single `vaultweaver.yaml` (copy `config.example.yaml`). Values of the form `${ENV_VAR}` are read from the environment at load time, and relative paths resolve against the config file's directory. Full key-by-key reference: [references/configuration.md](references/configuration.md).

| Top-level key | Purpose |
|---|---|
| `notion.token` | Notion integration token (use `${NOTION_TOKEN}` to read from the environment). |
| `notion.roots` | List of `{id, name}` subtrees; `id` is a page or database id, `name` is the top-level wiki folder. |
| `notion.exclude_titles` | Page titles to skip entirely. |
| `wiki.dir` | Wiki folder inside the current repo (default `./wiki`). |
| `wiki.repo` | Alternative: a separate Git repo `{url, branch, subdir}` cloned into `.vaultweaver/clones/`. |
| `wiki.assets_subdir` | Per-page folder for downloaded assets (default `_assets`). |
| `llm.command` | LLM CLI to invoke (default `claude`). |
| `llm.model` | Model id passed to the CLI (a cheap model is plenty). |
| `llm.max_chars` | Truncation limit for document content sent to the model. |
| `llm.content_map` / `llm.digest` / `llm.tags` | Per-step booleans for the three LLM jobs. |
| `git.author_name` / `git.author_email` | Identity for wiki commits. |
| `git.commit_prefix` | Prefix prepended to the commit subject (default `docs(wiki): `). |
| `git.push` | Push after committing (needs a configured remote). |
| `bootstrap.state_files` | Extra status files folded into `bootstrap.py` output. |
| `bootstrap.git_log_count` | How many recent commits `bootstrap.py` shows. |

### How it saves tokens

Concretely, across a typical run:

- **Sync itself never calls an LLM.** Notion fetch, Markdown rendering, asset download, hashing, and the Git commit/push are all deterministic Python. The token bill for the data pipeline is exactly zero.
- **The cache gates everything downstream.** Each page's content hash is compared against the content-hash cache (kept outside the wiki under `.vaultweaver/`). If it matches and the file exists, the page is skipped before any write — and therefore before any tag, summary, or digest call. On a run where nothing changed in Notion, the LLM is invoked zero times.
- **Only changed pages reach `claude -p`.** Tag suggestion runs on the changed page's text; the content-map summary is recomputed only for documents whose cached summary was invalidated by a write; the digest summarizes just the changed-file list. Content is truncated to `llm.max_chars` before being sent.
- **Per-step opt-out and global opt-out.** Set any of `llm.content_map`, `llm.digest`, `llm.tags` to `false` to drop that call, or pass `--no-llm` to drop all three. With the LLM off (or the `claude` CLI missing), each step falls back to deterministic output, so disabling it never breaks a sync.

## Scheduling

vault-weaver is head-less and idempotent, so it is meant to run on a timer. The cache keeps repeated runs cheap — a run with no Notion changes writes nothing and calls no LLM. See [examples/](examples/) for ready-to-use configurations.

**cron** (every 30 minutes):

```cron
*/30 * * * * cd /path/to/vault-weaver && NOTION_TOKEN=secret_xxx python scripts/sync.py --auto >> sync.log 2>&1
```

**n8n**: an *Execute Command* node running `python scripts/sync.py --auto`, triggered by a *Schedule* node, with `NOTION_TOKEN` provided as an environment variable to the n8n process.

**GitHub Actions** (the runner commits and pushes the wiki):

```yaml
name: vault-weaver sync
on:
  schedule:
    - cron: "0 * * * *"
  workflow_dispatch:
jobs:
  sync:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.11" }
      - run: pip install -r requirements.txt
      - run: python scripts/sync.py --auto --no-llm
        env:
          NOTION_TOKEN: ${{ secrets.NOTION_TOKEN }}
```

## Project layout

```
vault-weaver/
  .claude-plugin/
    plugin.json                 # Claude Code plugin manifest
  skills/
    vault-weaver/
      SKILL.md                  # the bundled Claude Code skill
  vaultweaver/                  # the Python library
    config.py                   # YAML load + ${ENV} interpolation
    notion.py                   # Notion API client + block -> Markdown
    convert.py                  # asset download + office/PDF -> Markdown
    cache.py                    # per-page content-hash cache
    frontmatter.py              # YAML frontmatter read/build/write
    tagging.py                  # Obsidian tag suggestions (LLM optional)
    content_map.py              # README content-map index builder
    digest.py                   # one-line commit digest (LLM optional)
    llm.py                      # claude -p wrapper + graceful fallback
    gitio.py                    # wiki target, commit, push
    bootstrap.py                # status snapshot
    sync.py                     # the sync orchestrator
  scripts/                      # CLI entry points
    sync.py
    content_map.py
    digest.py
    bootstrap.py
  config.example.yaml           # copy to vaultweaver.yaml
  requirements.txt
  references/                   # documentation
  examples/                     # scheduling / config examples
  LICENSE
```

## References

- [references/configuration.md](references/configuration.md) — every config key in detail.
- [references/notion-setup.md](references/notion-setup.md) — creating the integration token and sharing roots.
- [examples/](examples/) — cron, n8n, and GitHub Actions setups.

## License

MIT. See [LICENSE](LICENSE).
