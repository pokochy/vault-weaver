"""Configuration loading.

A vault-weaver project is described by a single YAML file (default ``vaultweaver.yaml``).
Values of the form ``${ENV_VAR}`` are interpolated from the environment at load time, so
secrets such as the Notion token never live in the file. See ``config.example.yaml``.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, List, Optional

import yaml

_ENV_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def _interpolate(obj: Any) -> Any:
    """Recursively replace ``${VAR}`` with ``os.environ['VAR']`` (missing -> empty)."""
    if isinstance(obj, str):
        return _ENV_RE.sub(lambda m: os.environ.get(m.group(1), ""), obj)
    if isinstance(obj, dict):
        return {k: _interpolate(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_interpolate(v) for v in obj]
    return obj


@dataclass
class Root:
    """A Notion page or database that is the root of one wiki subtree."""

    id: str
    name: str  # top-level folder name under the wiki for this root


@dataclass
class NotionConfig:
    token: str
    roots: List[Root] = field(default_factory=list)
    exclude_titles: List[str] = field(default_factory=list)


@dataclass
class WikiRepo:
    url: str
    branch: str = "main"
    subdir: str = "."


@dataclass
class WikiConfig:
    dir: str = "./wiki"
    assets_subdir: str = "_assets"
    repo: Optional[WikiRepo] = None  # if set, write to a separate repo instead of `dir`


@dataclass
class LLMConfig:
    command: str = "claude"
    model: Optional[str] = None
    max_chars: int = 12000
    content_map: bool = True
    digest: bool = True
    tags: bool = True

    def any_enabled(self) -> bool:
        return bool(self.content_map or self.digest or self.tags)


@dataclass
class GitConfig:
    author_name: str = "vault-weaver"
    author_email: str = "vault-weaver@users.noreply.github.com"
    commit_prefix: str = "docs(wiki): "
    push: bool = True


@dataclass
class BootstrapConfig:
    state_files: List[str] = field(default_factory=list)
    git_log_count: int = 12


@dataclass
class Config:
    notion: NotionConfig
    wiki: WikiConfig
    llm: LLMConfig
    git: GitConfig
    bootstrap: BootstrapConfig
    base_dir: Path  # directory the config file lives in; relative paths resolve here
    path: Path

    def require_notion_token(self) -> None:
        if not self.notion.token:
            raise ConfigError(
                "Notion token is empty. Set the NOTION_TOKEN environment variable "
                "(or hardcode notion.token in the config). See references/notion-setup.md."
            )


class ConfigError(Exception):
    pass


def _int(val: Any, key: str, default: int) -> int:
    if val is None:
        return default
    try:
        return int(val)
    except (TypeError, ValueError):
        raise ConfigError(f"{key} must be an integer, got {val!r}")


def _root_from(d: Any) -> Root:
    if not isinstance(d, dict) or "id" not in d or "name" not in d:
        raise ConfigError(f"each notion.roots entry needs 'id' and 'name': got {d!r}")
    return Root(id=str(d["id"]).strip(), name=str(d["name"]).strip())


def load_config(path: str | os.PathLike | None = None) -> Config:
    """Load and validate the YAML config, interpolating ``${ENV}`` references."""
    if path is None:
        path = os.environ.get("VAULTWEAVER_CONFIG", "vaultweaver.yaml")
    cfg_path = Path(path).expanduser().resolve()
    if not cfg_path.exists():
        raise ConfigError(f"config file not found: {cfg_path}")

    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    raw = _interpolate(raw)
    if not isinstance(raw, dict):
        raise ConfigError("top level of the config must be a mapping")

    n = raw.get("notion") or {}
    notion = NotionConfig(
        token=str(n.get("token", "")).strip(),
        roots=[_root_from(r) for r in (n.get("roots") or [])],
        exclude_titles=[str(t) for t in (n.get("exclude_titles") or [])],
    )

    w = raw.get("wiki") or {}
    repo = None
    if isinstance(w.get("repo"), dict) and w["repo"].get("url"):
        repo = WikiRepo(
            url=str(w["repo"]["url"]).strip(),
            branch=str(w["repo"].get("branch", "main")),
            subdir=str(w["repo"].get("subdir", ".")),
        )
    wiki = WikiConfig(
        dir=str(w.get("dir", "./wiki")),
        assets_subdir=str(w.get("assets_subdir", "_assets")),
        repo=repo,
    )

    ll = raw.get("llm") or {}
    llm = LLMConfig(
        command=str(ll.get("command", "claude")),
        model=(str(ll["model"]) if ll.get("model") else None),
        max_chars=_int(ll.get("max_chars"), "llm.max_chars", 12000),
        content_map=bool(ll.get("content_map", True)),
        digest=bool(ll.get("digest", True)),
        tags=bool(ll.get("tags", True)),
    )

    g = raw.get("git") or {}
    git = GitConfig(
        author_name=str(g.get("author_name", "vault-weaver")),
        author_email=str(g.get("author_email", "vault-weaver@users.noreply.github.com")),
        commit_prefix=str(g.get("commit_prefix", "docs(wiki): ")),
        push=bool(g.get("push", True)),
    )

    b = raw.get("bootstrap") or {}
    bootstrap = BootstrapConfig(
        state_files=[str(p) for p in (b.get("state_files") or [])],
        git_log_count=_int(b.get("git_log_count"), "bootstrap.git_log_count", 12),
    )

    return Config(
        notion=notion,
        wiki=wiki,
        llm=llm,
        git=git,
        bootstrap=bootstrap,
        base_dir=cfg_path.parent,
        path=cfg_path,
    )
