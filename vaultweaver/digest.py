"""One-line change digest used as the Git commit subject (and for notifications).

LLM writes a single sentence from the list of changed files; without the LLM it falls
back to a deterministic template. Reads the working tree (pre-commit) by default, or a
``since..HEAD`` range when given an explicit ref.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import List, Optional, Tuple

from . import llm
from .config import LLMConfig

_INSTR = (
    "Write ONE concise git commit subject (max 18 words, imperative mood, no trailing period, "
    "no quotes) describing this documentation update, given the list of changed files below."
)


def _git(repo: Path, *args: str) -> Tuple[int, str]:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8"
    )
    return proc.returncode, proc.stdout or ""


def changed_files(
    repo: Path, since: Optional[str] = None, pathspec: Optional[List[str]] = None
) -> List[str]:
    repo = Path(repo)
    spec = (["--", *pathspec] if pathspec else [])
    if since:
        _, out = _git(repo, "diff", "--name-only", f"{since}..HEAD", *spec)
        return [l.strip() for l in out.splitlines() if l.strip()]
    _, out = _git(repo, "status", "--porcelain", *spec)
    names: List[str] = []
    for line in out.splitlines():
        if not line.strip():
            continue
        name = line[3:].strip()
        if " -> " in name:  # rename: take the new path
            name = name.split(" -> ", 1)[1].strip()
        if len(name) >= 2 and name.startswith('"') and name.endswith('"'):
            name = name[1:-1]
        if name and not name.endswith("/"):  # skip untracked-dir summary entries
            names.append(name)
    return names


def make_digest(
    repo: Path,
    llm_cfg: LLMConfig,
    *,
    since: Optional[str] = None,
    pathspec: Optional[List[str]] = None,
    use_llm: bool = True,
) -> str:
    names = changed_files(repo, since, pathspec)
    if not names:
        return ""
    if use_llm and llm_cfg.digest and llm.available(llm_cfg.command):
        content = "\n".join(names[:200])
        s = llm.run(_INSTR, content, command=llm_cfg.command, model=llm_cfg.model)
        if s:
            return s.splitlines()[0].strip().strip('"').rstrip(".")
    return _template(names)


def _template(names: List[str]) -> str:
    stems = [Path(n).stem for n in names if n.endswith(".md")]
    shown = ", ".join(stems[:3]) if stems else f"{len(names)} file(s)"
    more = f" (+{len(stems) - 3} more)" if len(stems) > 3 else ""
    return f"sync {len(names)} change(s): {shown}{more}"
