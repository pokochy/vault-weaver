"""Resolve where the wiki is written and commit/push changes there.

Two targets, chosen by config:
- ``wiki.dir``  : a folder inside the *current* repo. Only that folder is staged, so
  unrelated changes in the surrounding repo are never committed by vault-weaver.
- ``wiki.repo`` : a *separate* Git repo. It is cloned/pulled into ``.vaultweaver/clones/``
  and the whole tree is committed there.
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path
from typing import List, Optional, Tuple

from .config import GitConfig, WikiConfig
from .notion import safe_filename


def _git(repo: Path, *args: str) -> Tuple[int, str]:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


class WikiTarget:
    def __init__(self, wiki: WikiConfig, git: GitConfig, base_dir: Path):
        self.wiki = wiki
        self.git = git
        self.base_dir = Path(base_dir)
        self._wiki_path: Optional[Path] = None
        self._repo_dir: Optional[Path] = None
        self._separate = wiki.repo is not None

    # ----- resolution ---------------------------------------------------------

    def ensure(self) -> Path:
        """Resolve and create the wiki directory; clone/pull a separate repo if configured."""
        if self._separate:
            assert self.wiki.repo is not None
            clones = self.base_dir / ".vaultweaver" / "clones"
            clones.mkdir(parents=True, exist_ok=True)
            repo_name = safe_filename(self.wiki.repo.url.rstrip("/").rsplit("/", 1)[-1]).removesuffix(".git")
            self._repo_dir = clones / (repo_name or "wiki-repo")
            self._clone_or_pull()
            self._wiki_path = self._repo_dir / self.wiki.repo.subdir
        else:
            self._wiki_path = (self.base_dir / self.wiki.dir).resolve()
            self._repo_dir = self._toplevel(self._wiki_path) or self.base_dir
        self._wiki_path.mkdir(parents=True, exist_ok=True)
        return self._wiki_path

    def path(self) -> Path:
        if self._wiki_path is None:
            return self.ensure()
        return self._wiki_path

    def repo(self) -> Path:
        """The Git repo working dir the wiki is committed in (clone root or current repo)."""
        return self._repo_dir or self.base_dir

    def cache_path(self) -> Path:
        """Cache location OUTSIDE the wiki tree, so it is never committed/pushed into the wiki.

        Keyed by the resolved wiki path so multiple wikis under one project don't clash.
        """
        key = hashlib.sha1(str(self.path()).encode("utf-8")).hexdigest()[:12]
        return self.base_dir / ".vaultweaver" / "cache" / f"{key}.json"

    def _toplevel(self, start: Path) -> Optional[Path]:
        probe = start if start.exists() else start.parent
        probe.mkdir(parents=True, exist_ok=True)
        code, out = _git(probe, "rev-parse", "--show-toplevel")
        return Path(out.strip()) if code == 0 and out.strip() else None

    def _clone_or_pull(self) -> None:
        assert self.wiki.repo is not None and self._repo_dir is not None
        branch = self.wiki.repo.branch
        if (self._repo_dir / ".git").exists():
            code, out = _git(self._repo_dir, "checkout", branch)
            if code != 0:
                raise RuntimeError(f"git checkout {branch} failed in {self._repo_dir}: {out.strip()}")
            code, out = _git(self._repo_dir, "pull", "--ff-only")
            if code != 0:
                # surface drift instead of silently committing onto a stale base
                raise RuntimeError(
                    f"git pull --ff-only failed for the wiki clone (local diverged?): {out.strip()}"
                )
            return
        code, out = _git(self.base_dir, "clone", self.wiki.repo.url, str(self._repo_dir))
        if code != 0:
            raise RuntimeError(f"git clone failed: {out.strip()}")
        # ensure the requested branch exists / is checked out
        if _git(self._repo_dir, "checkout", branch)[0] != 0:
            _git(self._repo_dir, "checkout", "-b", branch)

    # ----- commit / push ------------------------------------------------------

    def _pathspec(self) -> List[str]:
        # Stage only the wiki path in BOTH modes. In-repo: never touches unrelated repo files.
        # Separate-repo: scopes to the wiki subdir so commit and digest cover the same fileset
        # and the out-of-tree cache is never swept in by `git add -A`.
        assert self._wiki_path is not None
        return ["--", str(self._wiki_path)]

    def has_changes(self) -> bool:
        repo = self._repo_dir or self.base_dir
        code, out = _git(repo, "status", "--porcelain", *self._pathspec())
        return code == 0 and bool(out.strip())

    def commit(self, message: str) -> bool:
        """Stage the wiki and commit. Returns True if a commit was actually made."""
        repo = self._repo_dir or self.base_dir
        _git(repo, "add", *self._pathspec())
        # nothing staged -> skip (avoids empty commits)
        if _git(repo, "diff", "--cached", "--quiet")[0] == 0:
            return False
        code, out = _git(
            repo,
            "-c",
            f"user.name={self.git.author_name}",
            "-c",
            f"user.email={self.git.author_email}",
            "commit",
            "-m",
            message,
        )
        return code == 0

    def push(self) -> bool:
        if not self.git.push:
            return False
        repo = self._repo_dir or self.base_dir
        if not _git(repo, "remote")[1].strip():
            return False  # no remote configured
        return _git(repo, "push")[0] == 0
