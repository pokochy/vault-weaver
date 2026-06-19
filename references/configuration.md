# Configuration reference

A vault-weaver project is described by a single YAML file. The default name is
`vaultweaver.yaml` in the current directory; override it with `--config PATH` or the
`VAULTWEAVER_CONFIG` environment variable. The loader is `vaultweaver/config.py`.

Relative paths in the file resolve against the **directory the config file lives in**
(`base_dir`), not the current working directory.

## Environment interpolation (`${ENV_VAR}`)

Any string value may contain `${NAME}` placeholders. At load time each `${NAME}` is
replaced with the value of the `NAME` environment variable. A missing variable becomes
an empty string (it is not an error at interpolation time). Interpolation is recursive
over the whole document — it applies inside lists and nested mappings, not just
top-level scalars. The pattern accepted is `${...}` where the name starts with a letter
or underscore and continues with letters, digits, or underscores; other forms (for
example `$NAME` without braces) are left untouched.

This is how secrets stay out of the file: the canonical config sets
`notion.token: ${NOTION_TOKEN}` and the real token lives only in the environment.

```yaml
notion:
  token: ${NOTION_TOKEN}     # becomes os.environ["NOTION_TOKEN"], or "" if unset
```

## Key reference

Every key below is read in `load_config()`. Defaults are the dataclass / `.get()`
defaults from `config.py`.

### `notion`

| Key | Type | Default | Meaning |
|---|---|---|---|
| `notion.token` | string | `""` (empty) | Notion internal-integration token used to authenticate the API client. Whitespace is stripped. Normally set via `${NOTION_TOKEN}`. If empty when a sync runs, `require_notion_token()` raises `ConfigError` and the run aborts. |
| `notion.roots` | list of `{id, name}` | `[]` | The top-level subtrees to sync. Each entry is required to have both `id` and `name`; a malformed entry raises `ConfigError`. |
| `notion.roots[].id` | string | (required) | A Notion page **or** database id (32 hex chars). The client auto-detects which it is (`databases.retrieve` probe) and walks it as a page tree or a database. Value is `str`-cast and stripped. |
| `notion.roots[].name` | string | (required) | The top-level folder name this root maps to in the wiki. A root page becomes `<name>.md` plus a `<name>/` folder for its children; a database becomes one file per row under `<name>/`. Value is `str`-cast and stripped. |
| `notion.exclude_titles` | list of strings | `[]` | Page titles to skip entirely. The match is against the **raw** Notion title (before filename sanitisation), exact and case-sensitive. A skipped page and its descendants are not emitted. |

### `wiki`

Two mutually exclusive targets. If `wiki.repo.url` is present the **separate-repo** mode
is used and `wiki.dir` is ignored; otherwise the **in-repo folder** mode is used.

| Key | Type | Default | Meaning |
|---|---|---|---|
| `wiki.dir` | string (path) | `"./wiki"` | Folder **inside the current repo** to write the wiki into. Resolved against `base_dir`. Only this folder is staged at commit time, so unrelated changes in the surrounding repo are never committed. Ignored when `wiki.repo` is set. |
| `wiki.assets_subdir` | string | `"_assets"` | Subfolder name (created next to each page) where downloaded images and uploaded files are stored. Also excluded from the content-map index. |
| `wiki.repo` | mapping or unset | unset | If present (and `repo.url` is non-empty), switches to separate-repo mode: the repo is cloned/pulled into `.vaultweaver/clones/` under `base_dir` and the wiki subtree (`subdir`) is committed there. |
| `wiki.repo.url` | string | (required when `repo` set) | Git remote URL of the separate wiki repo. Its presence is what activates separate-repo mode. |
| `wiki.repo.branch` | string | `"main"` | Branch to check out / create in the cloned wiki repo. On clone, if the branch does not exist it is created with `checkout -b`. |
| `wiki.repo.subdir` | string | `"."` | Subdirectory **within** the cloned repo to write the wiki into. Use `.` for the repo root. |

### `llm`

The optional LLM layer (`claude -p`). Every LLM step degrades gracefully to pure code if
the CLI is absent (`shutil.which` miss), if `--no-llm` is passed, or if the specific
boolean below is `false`.

| Key | Type | Default | Meaning |
|---|---|---|---|
| `llm.command` | string | `"claude"` | Executable invoked for every LLM step. Its presence on `PATH` is checked with `shutil.which` before each call; if missing, the call returns `None` and the pure-code fallback is used. Swap this to point at any compatible CLI (see `architecture.md`). |
| `llm.model` | string or unset | `None` | Model id passed as `--model` to the CLI. When unset, no `--model` flag is added and the CLI's own default applies. |
| `llm.max_chars` | int | `12000` | Document content sent to the model is truncated to this many characters (a truncation marker is appended). Keeps token cost bounded. `0` disables truncation. |
| `llm.content_map` | bool | `true` | Gates the content-map README one-line summaries. When `false`, the index still rebuilds but every summary uses the pure-code first-line fallback. |
| `llm.digest` | bool | `true` | Gates the one-line commit-message digest. When `false`, the digest is produced by the pure-code fallback. |
| `llm.tags` | bool | `true` | Gates Obsidian frontmatter tag suggestions for changed docs. When `false`, tags come from the pure-code fallback (and any existing tags are preserved). |

**Which key gates which LLM step**

- `llm.content_map` → per-document one-line summaries in `<wiki>/README.md` (`content_map.py`, checked alongside `use_llm` and CLI availability before calling the model).
- `llm.digest` → the commit-message body (`digest.py`).
- `llm.tags` → frontmatter tag suggestions (`tagging.py`).

All three are additionally gated by the global `use_llm` flag (the `--no-llm` CLI option
inverts it) and by `llm.command` actually being found on `PATH`. If none of the three
booleans is true, `LLMConfig.any_enabled()` is `false`.

### `git`

| Key | Type | Default | Meaning |
|---|---|---|---|
| `git.author_name` | string | `"vault-weaver"` | Commit author name, passed per-commit via `-c user.name=...` (does not mutate global git config). |
| `git.author_email` | string | `"vault-weaver@users.noreply.github.com"` | Commit author email, passed per-commit via `-c user.email=...`. |
| `git.commit_prefix` | string | `"docs(wiki): "` | Prefix prepended to the digest body to form the full commit message. |
| `git.push` | bool | `true` | Whether to `git push` after a successful commit. A push is also skipped when no remote is configured. |

### `bootstrap`

Consumed by `scripts/bootstrap.py` to print a session-startup status summary.

| Key | Type | Default | Meaning |
|---|---|---|---|
| `bootstrap.state_files` | list of strings | `[]` | Extra status files (paths) to surface in bootstrap output, e.g. `state.json` or a `STATUS.md`. |
| `bootstrap.git_log_count` | int | `12` | Number of recent git log entries bootstrap shows. |

## Example A — in-repo folder (default)

Writes the wiki into `./wiki` inside the repo that contains the config file, commits only
that folder, and uses a cheap model for the optional LLM steps.

```yaml
notion:
  token: ${NOTION_TOKEN}
  roots:
    - id: "00000000000000000000000000000000"
      name: "Docs"
    - id: "11111111111111111111111111111111"
      name: "Knowledge Base"
  exclude_titles:
    - "Private"

wiki:
  dir: "./wiki"
  assets_subdir: "_assets"

llm:
  command: "claude"
  model: "claude-haiku-4-5-20251001"
  max_chars: 12000
  content_map: true
  digest: true
  tags: true

git:
  author_name: "vault-weaver"
  author_email: "vault-weaver@users.noreply.github.com"
  commit_prefix: "docs(wiki): "
  push: true

bootstrap:
  state_files: []
  git_log_count: 12
```

## Example B — separate wiki repo

Clones a dedicated wiki repo into `.vaultweaver/clones/`, writes into its root, commits
the whole tree there, and runs with the LLM layer disabled (pure code only). Because
`wiki.repo.url` is set, `wiki.dir` would be ignored even if present.

```yaml
notion:
  token: ${NOTION_TOKEN}
  roots:
    - id: "00000000000000000000000000000000"
      name: "Team Vault"
  exclude_titles: []

wiki:
  assets_subdir: "_assets"
  repo:
    url: "git@github.com:you/team-vault.git"
    branch: "main"
    subdir: "."

llm:
  content_map: false
  digest: false
  tags: false

git:
  commit_prefix: "docs(vault): "
  push: true

bootstrap:
  state_files: ["state.json"]
  git_log_count: 20
```

With all three `llm.*` booleans false (or by passing `--no-llm` on any command), the
entire sync runs as pure deterministic Python and consumes zero LLM tokens.
