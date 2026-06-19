"""Notion API client + block -> Markdown converter.

Pure deterministic Python (no LLM): walks a root page or database recursively and renders
each Notion page to Obsidian-flavoured Markdown. Child pages become nested files/folders,
uploaded files are recorded as assets to download, external media is linked in place.

Folder model (mirrors the team-vault convention):
    root page  ->  <root_name>.md         (root content)   + <root_name>/   (children)
    child page ->  <root_name>/<Title>.md                    + <root_name>/<Title>/ ...
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from urllib.parse import unquote, urlparse

_ILLEGAL = re.compile(r'[\\/:*?"<>|]')
_HEADINGS = {"heading_1": "# ", "heading_2": "## ", "heading_3": "### "}
_LIST_TYPES = ("bulleted_list_item", "numbered_list_item", "to_do", "toggle")
_MAX_DEPTH = 8


def safe_name(name: Any) -> str:
    name = _ILLEGAL.sub("-", str(name))
    name = re.sub(r"-{2,}", "-", name).strip(" .-")
    return name or "Untitled"


def safe_filename(name: Any) -> str:
    name = _ILLEGAL.sub("-", str(name))
    name = re.sub(r"-{2,}", "-", name).strip(" -")
    name = name.lstrip(".")  # no leading dots: blocks hidden names and '..' traversal
    if not name or set(name) <= {"."}:
        return "asset"
    return name


def _rt_plain(rich: List[dict]) -> str:
    return "".join(r.get("plain_text", "") for r in (rich or []))


@dataclass
class NotionPage:
    id: str
    title: str
    path: List[str]  # folder segments; last element is the file stem
    markdown: str
    assets: List[Dict[str, str]] = field(default_factory=list)  # {url, name}
    url: Optional[str] = None


class NotionClient:
    def __init__(self, token: str, assets_subdir: str = "_assets"):
        from notion_client import Client

        self.api = Client(auth=token)
        self.assets_subdir = assets_subdir
        self._visited: set[str] = set()

    # ----- public entry -------------------------------------------------------

    def fetch_root(
        self, root_id: str, root_name: str, exclude_titles: Optional[List[str]] = None
    ) -> List[NotionPage]:
        exclude = set(exclude_titles or [])
        out: List[NotionPage] = []
        if self._is_database(root_id):
            self._walk_database(root_id, root_name, exclude, out)
        else:
            self._walk_root_page(root_id, root_name, exclude, out)
        return out

    # ----- walking ------------------------------------------------------------

    def _is_database(self, root_id: str) -> bool:
        try:
            self.api.databases.retrieve(database_id=root_id)
            return True
        except Exception:
            return False

    def _walk_root_page(self, page_id, root_name, exclude, out):
        if page_id in self._visited:
            return
        self._visited.add(page_id)
        page = self.api.pages.retrieve(page_id=page_id)
        blocks = self._fetch_children(page_id)
        child_pages: List[str] = []
        assets: List[Dict[str, str]] = []
        md = self._render(blocks, child_pages, assets)
        out.append(
            NotionPage(page_id, root_name, [root_name], md, assets, page.get("url"))
        )
        for cid in child_pages:
            self._walk_page(cid, [root_name], exclude, out)

    def _walk_page(self, page_id, folder, exclude, out, depth=0):
        if page_id in self._visited or depth > _MAX_DEPTH:
            return
        self._visited.add(page_id)
        page = self.api.pages.retrieve(page_id=page_id)
        raw_title = self._title_of(page)
        if raw_title in exclude:
            return
        title = safe_name(raw_title)
        blocks = self._fetch_children(page_id)
        child_pages: List[str] = []
        assets: List[Dict[str, str]] = []
        md = self._render(blocks, child_pages, assets)
        rel = folder + [title]
        out.append(NotionPage(page_id, title, rel, md, assets, page.get("url")))
        for cid in child_pages:
            self._walk_page(cid, folder + [title], exclude, out, depth + 1)

    def _walk_database(self, db_id, root_name, exclude, out):
        for page in self._query_db(db_id):
            pid = page.get("id")
            if not pid or pid in self._visited:
                continue
            raw_title = self._title_of(page)
            if raw_title in exclude:
                continue
            self._visited.add(pid)
            title = safe_name(raw_title)
            blocks = self._fetch_children(pid)
            child_pages: List[str] = []
            assets: List[Dict[str, str]] = []
            md = self._render(blocks, child_pages, assets)
            rel = [root_name, title]
            out.append(NotionPage(pid, title, rel, md, assets, page.get("url")))
            for cid in child_pages:
                self._walk_page(cid, [root_name, title], exclude, out, 1)

    # ----- API pagination -----------------------------------------------------

    def _fetch_children(self, block_id: str) -> List[dict]:
        results: List[dict] = []
        cursor = None
        while True:
            kw = {"block_id": block_id, "page_size": 100}
            if cursor:
                kw["start_cursor"] = cursor
            resp = self.api.blocks.children.list(**kw)
            results.extend(resp.get("results", []))
            if resp.get("has_more"):
                cursor = resp.get("next_cursor")
            else:
                break
        return results

    def _query_db(self, db_id: str) -> List[dict]:
        results: List[dict] = []
        cursor = None
        while True:
            kw: Dict[str, Any] = {"database_id": db_id}
            if cursor:
                kw["start_cursor"] = cursor
            resp = self.api.databases.query(**kw)
            results.extend(resp.get("results", []))
            if resp.get("has_more"):
                cursor = resp.get("next_cursor")
            else:
                break
        return results

    @staticmethod
    def _title_of(page: dict) -> str:
        for v in (page.get("properties") or {}).values():
            if v.get("type") == "title":
                return _rt_plain(v.get("title", [])) or "Untitled"
        return "Untitled"

    # ----- rendering ----------------------------------------------------------

    def _render(self, blocks, child_pages, assets, indent=0, depth=0) -> str:
        lines: List[str] = []
        num = 0
        prev = None
        pad = "  " * indent

        def push(text: str, blocklevel: bool) -> None:
            lines.append(text)
            if blocklevel:
                lines.append("")

        for b in blocks:
            t = b.get("type")
            data = b.get(t, {}) if t else {}
            num = num + 1 if (t == "numbered_list_item" and prev == "numbered_list_item") else (1 if t == "numbered_list_item" else 0)

            if t == "paragraph":
                txt = self._rt(data.get("rich_text", []))
                push(pad + txt if txt else "", blocklevel=True)
            elif t in _HEADINGS:
                push(_HEADINGS[t] + self._rt(data.get("rich_text", [])), blocklevel=True)
            elif t == "bulleted_list_item":
                push(pad + "- " + self._rt(data.get("rich_text", [])), blocklevel=False)
            elif t == "numbered_list_item":
                push(pad + f"{num}. " + self._rt(data.get("rich_text", [])), blocklevel=False)
            elif t == "to_do":
                box = "[x]" if data.get("checked") else "[ ]"
                push(pad + f"- {box} " + self._rt(data.get("rich_text", [])), blocklevel=False)
            elif t == "toggle":
                push(pad + "- " + self._rt(data.get("rich_text", [])), blocklevel=False)
            elif t == "quote":
                push("> " + self._rt(data.get("rich_text", [])), blocklevel=True)
            elif t == "callout":
                icon = (data.get("icon") or {}).get("emoji", "") or ""
                push("> " + (icon + " " if icon else "") + self._rt(data.get("rich_text", [])), blocklevel=True)
            elif t == "code":
                lang = data.get("language", "") or ""
                code = self._rt(data.get("rich_text", []), plain=True)
                push(f"```{lang}\n{code}\n```", blocklevel=True)
            elif t == "divider":
                push("---", blocklevel=True)
            elif t == "equation":
                push("$$\n" + data.get("expression", "") + "\n$$", blocklevel=True)
            elif t in ("image", "file", "pdf", "video", "audio"):
                push(self._media(t, data, assets), blocklevel=True)
            elif t in ("bookmark", "embed", "link_preview"):
                url = data.get("url", "")
                cap = self._rt(data.get("caption", [])) or url
                push(f"[{cap}]({url})" if url else "", blocklevel=True)
            elif t == "table":
                push(self._table(b), blocklevel=True)
            elif t == "child_page":
                child_pages.append(b["id"])
                push(pad + f"- [[{safe_name(data.get('title', 'Untitled'))}]]", blocklevel=False)
            elif t == "child_database":
                push(pad + f"- *(database: {data.get('title', '')})*", blocklevel=False)
            # column_list / column / synced_block / unsupported: only their children matter

            # recurse into nested children (child pages handled separately)
            if (
                b.get("has_children")
                and t not in ("child_page", "child_database", "table")
                and depth < _MAX_DEPTH
            ):
                child_blocks = self._fetch_children(b["id"])
                child_indent = indent + 1 if t in _LIST_TYPES else indent
                sub = self._render(child_blocks, child_pages, assets, child_indent, depth + 1)
                if sub:
                    lines.append(sub)
            prev = t

        text = "\n".join(lines)
        return re.sub(r"\n{3,}", "\n\n", text).strip("\n")

    def _rt(self, rich: List[dict], plain: bool = False) -> str:
        out: List[str] = []
        for r in rich or []:
            if r.get("type") == "equation":
                expr = (r.get("equation") or {}).get("expression", "")
                out.append(expr if plain else f"${expr}$")
                continue
            text = r.get("plain_text", "")
            if plain:
                out.append(text)
                continue
            ann = r.get("annotations", {}) or {}
            if ann.get("code"):
                out.append(f"`{text}`")
                continue
            if ann.get("bold"):
                text = f"**{text}**"
            if ann.get("italic"):
                text = f"*{text}*"
            if ann.get("strikethrough"):
                text = f"~~{text}~~"
            href = r.get("href")
            if href:
                text = f"[{text}]({href})"
            out.append(text)
        return "".join(out)

    def _media(self, t: str, data: dict, assets: List[Dict[str, str]]) -> str:
        caption = self._rt(data.get("caption", []))
        kind = data.get("type")
        if kind == "external":
            url = (data.get("external") or {}).get("url", "")
            if not url:
                return ""
            return f"![{caption}]({url})" if t == "image" else f"[{caption or t}]({url})"
        if kind == "file":
            url = (data.get("file") or {}).get("url", "")
            if not url:
                return ""
            name = self._asset_name(url, assets)
            assets.append({"url": url, "name": name})
            ref = f"{self.assets_subdir}/{name}"
            return f"![{caption}]({ref})" if t == "image" else f"[{caption or name}]({ref})"
        return ""

    def _asset_name(self, url: str, assets: List[Dict[str, str]]) -> str:
        # Hash the stable URL path (not the signed query) so the same file always maps to the
        # same name, and different files never collide even when sharing an _assets folder
        # across sibling pages (Notion uploads are routinely named image.png / Untitled.png).
        path = unquote(urlparse(url).path)
        base = safe_filename(path.rsplit("/", 1)[-1] or "asset")
        h = hashlib.sha1(path.encode("utf-8")).hexdigest()[:8]
        stem, dot, ext = base.partition(".")
        name = f"{stem}-{h}.{ext}" if dot else f"{base}-{h}"
        used = {a["name"] for a in assets}
        i = 1
        while name in used:  # same page referencing two distinct files that hash alike
            name = f"{stem}-{h}-{i}.{ext}" if dot else f"{base}-{h}-{i}"
            i += 1
        return name

    def _table(self, block: dict) -> str:
        rows = self._fetch_children(block["id"])
        md: List[str] = []
        emitted = 0  # count actual table_row blocks, not raw children
        for r in rows:
            if r.get("type") != "table_row":
                continue
            cells = r["table_row"]["cells"]
            cols = [self._rt(c).replace("\n", " ").replace("|", "\\|") for c in cells]
            md.append("| " + " | ".join(cols) + " |")
            if emitted == 0:
                md.append("| " + " | ".join("---" for _ in cols) + " |")
            emitted += 1
        return "\n".join(md)
