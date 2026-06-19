"""Regenerate the LLM content-map index in the wiki README.

Pure code builds the file tree and links; the LLM only writes a one-line summary per
*changed* document (cached, so unchanged docs cost zero tokens). With no LLM available
it falls back to the document's first heading/line. The index is injected between marker
comments in ``<wiki>/README.md`` so the rest of that file is preserved.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import List, Tuple

from . import llm
from .cache import Cache
from .config import LLMConfig
from .frontmatter import split

MARK_START = "<!-- vault-weaver:content-map:start -->"
MARK_END = "<!-- vault-weaver:content-map:end -->"

_SUMMARY_INSTR = (
    "Summarise this wiki document in ONE concise sentence (max 18 words). "
    "Reply with the sentence only — no quotes, no leading dash."
)


def _first_line_summary(body: str) -> str:
    """First real sentence; prefer body text over a leading heading (which is the title)."""
    heading = ""
    for raw in body.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            if not heading:
                heading = re.sub(r"^#+\s*", "", line).strip()
            continue
        line = re.sub(r"[*_`>\[\]]", "", line).strip()
        if line:
            return line[:120]
    return heading[:120]


def _summary_for(rel: str, title: str, body: str, llm_cfg: LLMConfig, cache: Cache, use_llm: bool) -> str:
    key = "summary::" + rel
    cached = cache.get(key)
    if cached:
        return cached
    if use_llm and llm_cfg.content_map and llm.available(llm_cfg.command):
        s = llm.run(
            _SUMMARY_INSTR,
            llm.truncate(body, llm_cfg.max_chars),
            command=llm_cfg.command,
            model=llm_cfg.model,
        )
        if s:
            s = s.splitlines()[0].strip().strip('"').lstrip("- ").strip()
            cache.update(key, s)
            return s
    fb = _first_line_summary(body)
    cache.update(key, fb)
    return fb


def _collect(wiki_path: Path, assets_subdir: str) -> List[Path]:
    out: List[Path] = []
    for p in sorted(wiki_path.rglob("*.md")):
        rel = p.relative_to(wiki_path)
        if rel.name == "README.md" and len(rel.parts) == 1:
            continue
        if assets_subdir in rel.parts:
            continue
        out.append(p)
    return out


def build_content_map(
    wiki_path: Path,
    llm_cfg: LLMConfig,
    cache: Cache,
    assets_subdir: str = "_assets",
    *,
    use_llm: bool = True,
) -> int:
    """Render the index into <wiki>/README.md. Returns the number of indexed documents."""
    wiki_path = Path(wiki_path)
    entries: List[Tuple[str, str, str]] = []  # (rel_posix, title, summary)
    for p in _collect(wiki_path, assets_subdir):
        rel = p.relative_to(wiki_path).as_posix()
        fm, body = split(p.read_text(encoding="utf-8"))
        title = str(fm.get("title") or p.stem)
        summary = _summary_for(rel, title, body, llm_cfg, cache, use_llm)
        entries.append((rel, title, summary))

    block = _render_index(entries)
    readme = wiki_path / "README.md"
    _inject(readme, block)
    return len(entries)


def _render_index(entries: List[Tuple[str, str, str]]) -> str:
    lines = [MARK_START, "## Contents", ""]
    if not entries:
        lines += ["_No documents synced yet._", "", MARK_END]
        return "\n".join(lines)

    current_root = None
    for rel, title, summary in entries:
        parts = rel.split("/")
        root = parts[0] if len(parts) > 1 else ""
        if root != current_root and root:
            lines += ["", f"### {root}", ""]
            current_root = root
        indent = "  " * max(0, len(parts) - 2)
        tail = f" — {summary}" if summary else ""
        lines.append(f"{indent}- [{title}](<{rel}>){tail}")
    lines += ["", MARK_END]
    return "\n".join(lines)


def _inject(readme: Path, block: str) -> None:
    if readme.exists():
        text = readme.read_text(encoding="utf-8")
    else:
        text = "# Wiki\n\nSynced from Notion by [vault-weaver](https://github.com/pokochy/vault-weaver).\n\n"
    pattern = re.compile(re.escape(MARK_START) + r".*?" + re.escape(MARK_END), re.S)
    if pattern.search(text):
        text = pattern.sub(block, text)
    else:
        text = text.rstrip() + "\n\n" + block + "\n"
    readme.parent.mkdir(parents=True, exist_ok=True)
    readme.write_text(text, encoding="utf-8")
