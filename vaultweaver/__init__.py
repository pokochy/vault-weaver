"""vault-weaver — keep a Notion workspace, a Git wiki, and an Obsidian vault in sync.

Notion is the single source of truth. Sync is one-way: Notion -> Markdown wiki (Git)
-> opened as an Obsidian vault. The heavy lifting (Notion fetch, Markdown/attachment
conversion, hashing, Git commit) is pure deterministic Python and uses zero LLM tokens.
An optional LLM layer (`claude -p`) runs only on *changed* documents to regenerate the
content-map index, write a change digest, and suggest Obsidian tags.
"""

__version__ = "0.1.0"
