"""Render a fresh-session status summary from the wiki, Git history, and state files.

Pure template (no LLM by design): a deterministic snapshot an agent or human can read at
the start of a session to grasp current state. Configure extra ``bootstrap.state_files``
(JSON or Markdown) to fold project status into the summary.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import List

from .config import Config


def _git_log(repo: Path, n: int) -> List[str]:
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo), "log", f"-n{n}", "--oneline"],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        if proc.returncode == 0:
            return [l for l in proc.stdout.splitlines() if l.strip()]
    except Exception:
        pass
    return []


def _wiki_dir(cfg: Config) -> Path:
    if cfg.wiki.repo is not None:
        return cfg.base_dir / ".vaultweaver" / "clones"
    return (cfg.base_dir / cfg.wiki.dir).resolve()


def _state_block(path: Path) -> List[str]:
    if not path.exists():
        return [f"- `{path.name}` — _missing_"]
    if path.suffix.lower() == ".json":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return [f"- `{path.name}` — _unreadable JSON_"]
        out = [f"**{path.name}**"]
        if isinstance(data, dict):
            for k, v in list(data.items())[:12]:
                sv = json.dumps(v, ensure_ascii=False)
                if len(sv) > 80:
                    sv = sv[:80] + "…"
                out.append(f"- {k}: {sv}")
        else:
            out.append(f"- {str(data)[:200]}")
        return out
    # markdown / text: first non-empty lines
    lines = [l.rstrip() for l in path.read_text(encoding="utf-8").splitlines()]
    head = [l for l in lines if l.strip()][:12]
    return [f"**{path.name}**", "", *head]


def summarize(cfg: Config) -> str:
    out: List[str] = ["# vault-weaver — current state", ""]

    wiki = _wiki_dir(cfg)
    md_count = len(list(wiki.rglob("*.md"))) if wiki.exists() else 0
    out += ["## Wiki", "", f"- path: `{wiki}`", f"- documents: {md_count}", ""]

    commits = _git_log(cfg.base_dir, cfg.bootstrap.git_log_count)
    out += ["## Recent commits", ""]
    out += [f"- {c}" for c in commits] if commits else ["- _no git history_"]
    out.append("")

    if cfg.bootstrap.state_files:
        out += ["## Tracked state", ""]
        for sf in cfg.bootstrap.state_files:
            p = (cfg.base_dir / sf).resolve()
            out += _state_block(p)
            out.append("")

    return "\n".join(out).rstrip() + "\n"
