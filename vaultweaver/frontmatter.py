"""YAML frontmatter helpers for the synced Markdown files.

Each wiki file carries Obsidian-friendly frontmatter recording the Notion source URL,
the last sync time, and any LLM-suggested tags, so the vault stays navigable and the
provenance back to the SSOT is always one click away.
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

# tolerate CRLF (Windows / Obsidian-saved files) so frontmatter (and tags) survive re-sync
_FM_RE = re.compile(r"^---\r?\n(.*?)\r?\n---\r?\n?(.*)$", re.S)


def build(
    *,
    title: str,
    notion_url: Optional[str] = None,
    last_synced: Optional[str] = None,
    tags: Optional[List[str]] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    fm: Dict[str, Any] = {"title": title, "source": "notion"}
    if notion_url:
        fm["notion_url"] = notion_url
    fm["last_synced"] = last_synced or datetime.now().strftime("%Y-%m-%d %H:%M")
    if tags:
        fm["tags"] = tags
    if extra:
        fm.update(extra)
    return fm


def dump(fm: Dict[str, Any]) -> str:
    body = yaml.safe_dump(fm, allow_unicode=True, sort_keys=False).strip()
    return f"---\n{body}\n---\n"


def split(md: str) -> Tuple[Dict[str, Any], str]:
    """Return ``(frontmatter_dict, body)``. Empty dict if there is no frontmatter."""
    m = _FM_RE.match(md or "")
    if not m:
        return {}, md or ""
    try:
        fm = yaml.safe_load(m.group(1)) or {}
    except Exception:
        fm = {}
    if not isinstance(fm, dict):
        fm = {}
    return fm, m.group(2)


def merge_tags(existing: Optional[List[str]], new: Optional[List[str]]) -> List[str]:
    seen: List[str] = []
    for t in list(existing or []) + list(new or []):
        t = str(t).strip()
        if t and t not in seen:
            seen.append(t)
    return seen


def write(path: str | Path, fm: Dict[str, Any], body: str) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(dump(fm) + "\n" + (body or "").lstrip("\n"), encoding="utf-8")
