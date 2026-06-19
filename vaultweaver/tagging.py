"""LLM-suggested Obsidian tags for a document (optional, changed docs only)."""

from __future__ import annotations

from typing import List, Optional

from . import llm
from .config import LLMConfig
from .frontmatter import merge_tags

_INSTR = (
    "Tag this wiki document for an Obsidian knowledge graph. Reply ONLY with a JSON array "
    'of 3-6 short lowercase kebab-case topical tags, no prose. Example: ["machine-learning","ais"].'
)


def suggest_tags(
    title: str,
    body: str,
    llm_cfg: LLMConfig,
    existing: Optional[List[str]] = None,
    *,
    use_llm: bool = True,
) -> List[str]:
    existing = list(existing or [])
    if not (use_llm and llm_cfg.tags and llm.available(llm_cfg.command)):
        return existing
    content = llm.truncate(f"# {title}\n\n{body}", llm_cfg.max_chars)
    res = llm.run_json(_INSTR, content, command=llm_cfg.command, model=llm_cfg.model)
    if isinstance(res, list):
        new = [str(t).strip() for t in res if str(t).strip()]
        return merge_tags(existing, new)
    return existing
