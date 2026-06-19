# Notion setup

vault-weaver reads from Notion through an **internal integration**. You create the
integration once, give vault-weaver its token, then share each root page or database
with the integration so it has permission to read them. Nothing else in Notion needs to
change.

This sync is **read-only and one-way**: Notion is the source of truth, vault-weaver only
fetches. The integration never needs write access.

---

## 1. Create the integration and copy the token

1. Go to <https://www.notion.so/my-integrations>.
2. Click **New integration**.
3. Give it a name (e.g. `vault-weaver`) and associate it with your workspace.
4. Under **Capabilities**, **Read content** is all that is required. You can leave
   *Insert content* and *Update content* off, and *No user information* is fine.
5. Submit, then open the integration and copy its **Internal Integration Secret**. It
   looks like `ntn_...` (older tokens start with `secret_`). Treat it like a password.

This is an *internal* integration, scoped to your own workspace. You do **not** need to
publish a public OAuth integration.

---

## 2. Provide the token via `NOTION_TOKEN`

The config file never stores the secret directly. In `vaultweaver.yaml` the token is
written as an environment reference:

```yaml
notion:
  token: ${NOTION_TOKEN}
```

At load time vault-weaver interpolates any `${VAR}` placeholder from the environment
(`vaultweaver/config.py`), so you supply the value through `NOTION_TOKEN` rather than
committing it.

**Shell (one session):**

```bash
export NOTION_TOKEN="ntn_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
python scripts/sync.py --auto
```

```powershell
# PowerShell
$env:NOTION_TOKEN = "ntn_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
python scripts/sync.py --auto
```

**`.env` file (for cron / n8n / local runs):** put the secret in a `.env` file next to
the project (already covered by `.gitignore`) and load it before running:

```
NOTION_TOKEN=ntn_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

Most schedulers (n8n, systemd, GitHub Actions secrets, `direnv`, `dotenv` wrappers) can
inject this into the process environment. vault-weaver itself just reads `os.environ`, so
any method that makes `NOTION_TOKEN` visible to the process works.

If the variable is missing or empty, the run fails fast with:

```
Notion token is empty. Set the NOTION_TOKEN environment variable
(or hardcode notion.token in the config).
```

You *can* hardcode `token: "ntn_..."` directly in the YAML, but then keep that file out
of version control.

---

## 3. Share each root page or database with the integration

Creating the integration is not enough. A fresh integration can see **nothing** until you
explicitly grant it access to specific pages. This is the most common reason a sync comes
back empty.

For **every** entry in `notion.roots`:

1. Open the page (or database) in Notion.
2. Click the **`...`** menu at the top-right of the page.
3. Choose **Connections** (in some Notion versions: **+ Add connections**).
4. Select your `vault-weaver` integration from the list.
5. Confirm.

Access is **inherited**: sharing a parent page also grants the integration access to all
child pages and sub-pages beneath it, so you only need to connect each top-level root,
not every nested page. vault-weaver walks down from each root automatically.

> **If a page is not shared with the integration, vault-weaver returns nothing for it** —
> no file is written, and the API reports the page as not found (see
> [object_not_found](#common-errors) below). When a sync produces an empty or partial
> wiki, the first thing to check is that every root is connected to the integration.

---

## 4. Find a page or database id

Each `notion.roots` entry needs the **id** of the page or database it points at:

```yaml
notion:
  roots:
    - id: "00000000000000000000000000000000"
      name: "Docs"
```

The id is a **32-character hexadecimal** string. You can read it straight out of the
Notion URL.

### From a page URL

Open the page and copy its URL (page menu -> **Copy link**, or the address bar):

```
https://www.notion.so/My-Team-Wiki-1a2b3c4d5e6f7081920aabbccddeeff0
                       └── title slug ──┘└──────── 32-char id ───────┘
```

The trailing block of 32 hex characters is the id. The human-readable title in front of
it is just a slug and is not part of the id.

### From a database URL

A database opened as a full page looks like:

```
https://www.notion.so/1a2b3c4d5e6f7081920aabbccddeeff0?v=99887766554433221100ffeeddccbbaa
                       └──── 32-char database id ──────┘ └──── view id (ignore) ────┘
```

The id is the 32-char block **before** the `?v=`. The `v=` part is a view id and must
**not** be used.

### Dashes are optional

Notion often shows the id in the dashed UUID form:

```
1a2b3c4d-5e6f-7081-920a-abbccddeeff0
```

Both the dashed and the un-dashed 32-char forms are accepted in the config — the value is
passed to the Notion API as-is. Pick whichever you copied; just don't mix in the title
slug or the `?v=` view id.

### Page root vs database root

The **same `id` field** is used for both kinds of root; vault-weaver figures out which it
is at runtime (it asks the Notion API whether the id is a database, then walks it the
right way):

| Root kind | What you point at | Result in the wiki |
|---|---|---|
| **Page root** | A normal Notion page | `<name>.md` for the page's own content, plus a `<name>/` folder containing one file per child page (and nested folders for grandchildren). |
| **Database root** | A Notion database | A `<name>/` folder with **one Markdown file per row**, each row's title becoming the filename. |

In both cases `name` is the top-level folder/file name in the wiki, independent of the
Notion title — so you can rename a subtree in the wiki without touching Notion.

---

## 5. Common errors

These come back from the Notion API (surfaced through `notion-client`). The message
usually contains a `code`:

### `object_not_found`

> Could not find page/database with ID ...

Meaning: the id is wrong, **or** the page/database has not been shared with the
integration. Notion deliberately returns *not found* (rather than *forbidden*) for
objects the integration cannot see, so a sharing problem and a typo look the same.

Fix:
- Double-check the id is the 32-char block from the URL (no title slug, no `?v=` view id).
- Confirm the root is connected to the integration via the page `...` menu ->
  **Connections** (step 3). This is the most frequent cause.

### `unauthorized`

> API token is invalid.

Meaning: the token itself is bad — wrong value, a revoked/regenerated secret, or
`NOTION_TOKEN` resolved to an empty/incorrect string.

Fix:
- Re-copy the **Internal Integration Secret** from
  <https://www.notion.so/my-integrations>.
- Verify the environment actually has it: `echo "$NOTION_TOKEN"` (shell) or
  `echo $env:NOTION_TOKEN` (PowerShell). An empty result means the variable was not
  exported into the process that runs the sync.

### `validation_error`

> body failed validation / path failed validation ...

Meaning: the request was malformed — almost always a malformed id. Common causes:
- A `?v=...` view id was pasted instead of the database id.
- The id was truncated, padded, or contains stray characters.
- A page id was used where a database id was expected, or vice versa, in a way the API
  rejects outright.

Fix: re-extract a clean 32-char hex id (dashed or un-dashed) from the URL per
[section 4](#4-find-a-page-or-database-id).

---

## Quick checklist

- [ ] Integration created at notion.so/my-integrations, **Read content** enabled.
- [ ] Secret exported as `NOTION_TOKEN` (shell, `.env`, or scheduler secret).
- [ ] Every `notion.roots` entry's page/database **shared with the integration**
      (`...` -> Connections).
- [ ] Each root `id` is the 32-char hex from the URL (no title slug, no `?v=` view id).
- [ ] Run `python scripts/sync.py --dry-run` first to confirm pages are discovered
      before writing.
