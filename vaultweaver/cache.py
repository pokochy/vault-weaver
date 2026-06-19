"""Content hashing + a tiny JSON cache.

The cache stores a content digest per Notion page so unchanged pages are skipped
entirely (no file write, no LLM call). It also caches per-document one-line summaries
used by the content map. Lives at ``<wiki>/.vaultweaver-cache.json`` (git-ignored).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Optional


def digest_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Cache:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._data: dict[str, Optional[str]] = {}

    @classmethod
    def load(cls, path: str | Path) -> "Cache":
        c = cls(Path(path))
        if c.path.exists():
            try:
                data = json.loads(c.path.read_text(encoding="utf-8"))
                c._data = data if isinstance(data, dict) else {}
            except Exception:
                c._data = {}
        return c

    def changed(self, key: str, new_digest: str) -> bool:
        return self._data.get(key) != new_digest

    def get(self, key: str) -> Optional[str]:
        return self._data.get(key)

    def update(self, key: str, value: Optional[str]) -> None:
        self._data[key] = value

    def invalidate_prefix(self, prefix: str) -> None:
        for k in list(self._data):
            if k.startswith(prefix):
                self._data[k] = None

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
