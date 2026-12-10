"""Key and destination resolution: map a path to (key, dest_root, is_fixed)."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Iterator

from .config import AppConfig


def _git_toplevel(path: Path) -> Path | None:
    result = subprocess.run(
        ["git", "-C", str(path), "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
    )
    return Path(result.stdout.strip()) if result.returncode == 0 else None


def _git_remote_candidates(toplevel: Path) -> tuple[str | None, str | None]:
    """Return ``(owner_repo slug, bare repo name)`` from origin, or (None, None).

    A linked worktree shares its origin with the main checkout, so this
    resolves the repo identity regardless of the worktree's directory name.
    """
    result = subprocess.run(
        ["git", "-C", str(toplevel), "remote", "get-url", "origin"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0 or not result.stdout.strip():
        return None, None
    url = result.stdout.strip()
    # git@host:owner/repo.git  or  https://host/owner/repo.git  ->  owner/repo
    url = re.sub(r"^(git@|https?://)([^:/]+)[:/]", "", url)
    path = re.sub(r"\.git$", "", url)
    return path.replace("/", "_"), path.rsplit("/", 1)[-1]


def _collect_project_keys(config: AppConfig) -> set[str]:
    """Return the set of non-fixed overlay key names across all sources."""
    keys: set[str] = set()
    for src in config.sources:
        if not src.path.is_dir():
            continue
        for child in src.path.iterdir():
            if child.is_dir() and not child.name.startswith("_") and child.name not in src.ignore_keys:
                keys.add(child.name)
    return keys


def _resolve_project_key(toplevel: Path, config: AppConfig) -> str:
    """Resolve a project overlay key for a git toplevel.

    Match order against the overlay keys present in some source:
      1. git remote slug (``owner_repo``),
      2. toplevel directory basename,
      3. bare git remote repo name (``repo``).

    (3) makes linked worktrees resolve correctly even when their directory is
    not named after the repo — e.g. ``~/Code/worktrees/penpot-feature`` or
    ``<repo>/.claude/worktrees/<name>``. A worktree shares origin with its main
    checkout, so the bare repo name still matches the ``repo`` overlay key.
    Returns the first candidate that matches; falls back to the slug (else
    basename) when none match.
    """
    project_keys = _collect_project_keys(config)
    remote_slug, remote_repo = _git_remote_candidates(toplevel)
    basename_key = toplevel.name
    for key in (remote_slug, basename_key, remote_repo):
        if key and key in project_keys:
            return key
    return remote_slug or basename_key


def resolve_key_dest(
    path: Path,
    config: AppConfig,
) -> tuple[str, Path, bool] | None:
    """Return ``(key, dest_root, is_fixed)`` for a given path, or None.

    Resolution order:
    1. Longest-prefix match against unified [targets].
    2. Git remote slug (owner_repo).
    3. Git toplevel basename.
    """
    path = path.resolve()
    targets = config.unified_targets

    # 1. Fixed-target longest-prefix match.
    best_key: str | None = None
    best_len = -1
    for key, tpath in targets.items():
        tpath_r = tpath.resolve()
        try:
            path.relative_to(tpath_r)
            match_len = len(str(tpath_r))
            if match_len > best_len:
                best_key = key
                best_len = match_len
        except ValueError:
            continue
    if best_key is not None:
        return best_key, targets[best_key], True

    # 2 & 3. Git-based resolution.
    toplevel = _git_toplevel(path)
    if toplevel is None:
        return None
    key = _resolve_project_key(toplevel, config)
    return key, toplevel, False


_MAX_SEARCH_DEPTH = 4


def _is_work_tree(path: Path) -> bool:
    """True if git answers that *path* is inside a work tree.

    A directory holding a ``.git`` entry is answered without a subprocess: git
    treats it as a work tree. The answer matters for a path that holds none,
    such as a separate git directory (``git init --separate-git-dir``), which
    ``git worktree list`` names as its own main work tree although it holds
    only an object store.
    """
    if (path / ".git").exists():
        return True
    result = subprocess.run(
        ["git", "-C", str(path), "rev-parse", "--is-inside-work-tree"],
        capture_output=True,
        text=True,
    )
    return result.stdout.strip() == "true"


def _linked_worktrees(toplevel: Path) -> list[Path]:
    """Return the work trees of the repo at *toplevel* (git's own list).

    Asking git is both exhaustive and O(1) in filesystem work: worktrees are
    registered in the common dir, so they are found wherever they live — inside
    the repo, under a watched root, or anywhere else on disk. A listed path that
    is not a work tree (:func:`_is_work_tree`) is left out.
    """
    result = subprocess.run(
        ["git", "-C", str(toplevel), "worktree", "list", "--porcelain"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return []
    listed = (
        Path(line[len("worktree ") :].strip())
        for line in result.stdout.splitlines()
        if line.startswith("worktree ")
    )
    return [p for p in listed if _is_work_tree(p)]


def _holds_only_a_git_dir_of_files_elsewhere(root: Path, children: list[Path]) -> bool:
    """True if *root* holds only a ``.git`` directory whose HEAD names files.

    Such a ``.git`` is the separate git directory of a work tree elsewhere
    (``git init --separate-git-dir <root>/.git <work tree>``): every file it
    tracks is absent from *root*, and git, which records the work tree only in
    the work tree's own ``.git`` file, still answers that *root* is one. A fresh
    repository holding only ``.git``, with no commit or an empty one, cannot be
    told apart from that git directory before its first file, so it stays a
    destination.
    """
    if len(children) != 1 or not children[0].is_dir():
        return False
    result = subprocess.run(
        ["git", "-C", str(root), "ls-tree", "--name-only", "HEAD"],
        capture_output=True,
        text=True,
    )
    return result.returncode == 0 and bool(result.stdout.strip())


def _iter_repo_roots(root: Path, depth: int = _MAX_SEARCH_DEPTH) -> Iterator[Path]:
    """Yield directories under *root* that hold a ``.git`` entry.

    Descent stops at a repository: its worktrees come from
    :func:`_linked_worktrees`, so there is no reason to walk (potentially
    enormous) working trees.  This is what keeps discovery off ``node_modules``
    and friends. A directory that holds nothing but the git directory of a
    work tree elsewhere is no repository root
    (:func:`_holds_only_a_git_dir_of_files_elsewhere`).
    """
    if depth < 0 or not root.is_dir():
        return
    try:
        children = list(root.iterdir())
    except OSError:
        return
    if any(c.name == ".git" for c in children):
        if not _holds_only_a_git_dir_of_files_elsewhere(root, children):
            yield root
        return
    for child in children:
        if child.is_dir() and not child.is_symlink() and not child.name.startswith("."):
            yield from _iter_repo_roots(child, depth - 1)


def source_roots(config: AppConfig) -> set[Path]:
    """Return every path that is an overlay source's tree, not a destination.

    A source resolves by the ``path`` in ``~/.config/repo-overlays/config.toml``,
    and, while the caller stands in one of its linked worktrees, by that worktree
    (``SourceConfig.registered_path`` then names the registered tree). Both are
    source trees: their files are hand-authored under ``<source>/<key>`` and
    materialise into a checkout, so neither is ever a destination.
    """
    roots: set[Path] = set()
    for src in config.sources:
        roots.add(src.path)
        if src.registered_path is not None:
            roots.add(src.registered_path)
    return roots


def iter_all_destinations(config: AppConfig) -> Iterator[tuple[str, Path, bool]]:
    """Yield ``(key, dest_root, is_fixed)`` for every known destination.

    Covers fixed targets + every git repo under watched_roots (depth ≤ 4) and
    every linked worktree of those repos, wherever it is checked out. A source's
    own tree is skipped even when it sits under a watched root, because a source
    is not a destination (:func:`source_roots`).
    """
    targets = config.unified_targets
    for key, tpath in targets.items():
        if tpath.exists():
            yield key, tpath, True

    sources = source_roots(config)
    seen_tops: set[Path] = set()
    for root in config.all_watched_roots:
        for repo_root in _iter_repo_roots(root):
            for toplevel in [repo_root, *_linked_worktrees(repo_root)]:
                if toplevel in seen_tops or not toplevel.is_dir():
                    continue
                if toplevel in sources:
                    continue
                seen_tops.add(toplevel)
                key = _resolve_project_key(toplevel, config)
                yield key, toplevel, False
