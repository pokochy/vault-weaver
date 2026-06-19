"""Thin wrapper around the ``claude -p`` CLI (headless / print mode).

Design goals:
- Token frugality: callers truncate content with :func:`truncate` before sending.
- Graceful degradation: if the CLI is missing or errors, every call returns ``None`` so
  the surrounding pure-Python pipeline keeps working without the LLM.
- The instruction is passed as the ``-p`` argument; the (large) document content is piped
  on stdin, matching ``echo "<content>" | claude -p "<instruction>"``.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from typing import Any, Optional


def available(command: str = "claude") -> bool:
    return shutil.which(command) is not None


def truncate(text: str, max_chars: int) -> str:
    if max_chars and len(text) > max_chars:
        return text[:max_chars] + "\n\n...[truncated by vault-weaver]..."
    return text


def run(
    instruction: str,
    content: str = "",
    *,
    command: str = "claude",
    model: Optional[str] = None,
    timeout: int = 120,
) -> Optional[str]:
    """Run ``claude -p <instruction>`` with ``content`` on stdin. Returns stdout text or None."""
    if not available(command):
        return None
    args = [command, "-p", instruction]
    if model:
        args += ["--model", model]
    try:
        proc = subprocess.run(
            args,
            input=content,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=timeout,
        )
    except Exception:
        return None
    if proc.returncode != 0:
        return None
    out = (proc.stdout or "").strip()
    return out or None


def _strip_code_fence(s: str) -> str:
    s = s.strip()
    if s.startswith("```"):
        # drop the opening fence line (``` or ```json)
        s = s.split("\n", 1)[1] if "\n" in s else ""
        s = s.rstrip()
        if s.endswith("```"):
            s = s[:-3]
    return s.strip()


def run_json(instruction: str, content: str = "", **kw: Any) -> Optional[Any]:
    """Like :func:`run` but parse the reply as JSON (object or array). None on failure."""
    out = run(instruction, content, **kw)
    if not out:
        return None
    try:
        return json.loads(_strip_code_fence(out))
    except Exception:
        return None
