"""Attachment handling: download assets and convert office/PDF files to Markdown.

Conversion uses ``markitdown`` when installed (broad format support), falling back to
``pdfminer.six`` for PDFs. Both are optional dependencies; if neither can handle a file
the attachment is left as a plain download link.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional


def download(url: str, dest: str | Path, timeout: int = 60) -> bool:
    """Download ``url`` to ``dest``. Returns True on success. http(s) only (SSRF guard)."""
    from urllib.parse import urlparse

    if urlparse(url).scheme.lower() not in ("http", "https"):
        return False
    try:
        import requests
    except ModuleNotFoundError as e:  # requests is a core dependency
        raise RuntimeError(
            "the 'requests' package is required for asset download: pip install requests"
        ) from e

    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        r = requests.get(url, timeout=timeout)
        r.raise_for_status()
        dest.write_bytes(r.content)
        return True
    except Exception:
        return False


def attachment_to_markdown(path: str | Path) -> Optional[str]:
    """Best-effort conversion of a local file to Markdown/plain text. None if unsupported."""
    path = Path(path)
    try:
        from markitdown import MarkItDown

        result = MarkItDown().convert(str(path))
        text = getattr(result, "text_content", None)
        if text and text.strip():
            return text
    except Exception:
        pass

    if path.suffix.lower() == ".pdf":
        try:
            from pdfminer.high_level import extract_text

            text = extract_text(str(path))
            if text and text.strip():
                return text
        except Exception:
            return None
    return None
