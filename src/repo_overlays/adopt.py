"""Move unmanaged files from an own-marked tree into the source that owns it.

`status` reports a real file in an own-marked destination tree as
``unmanaged:``. The tree is excluded from git as one directory, so such a file
is invisible to git and absent from every source: a ``git clean`` or a removed
worktree deletes it silently. `adopt` makes the move `status` asks for, but
only for text files; everything else is kept and named with its reason and its
cure.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path

from .apply import _apply_and_record, _contributing_sources, unmanaged_owned_paths
from .config import AppConfig
from .manifest import read as read_manifest
from .resolve import iter_all_destinations, resolve_key_dest, source_roots
from .sources import OWN_MARKER, SourceStack

@dataclass(frozen=True)
class Verdict:
    """What `adopt` does with one unmanaged file: a source path, or a reason to keep it."""

    path: Path
    target: Path | None = None
    reason: str | None = None


def _undot(rel: Path, is_fixed: bool) -> Path:
    """Inverse of the ``dot_`` rewrite: a destination path to its source form."""
    if is_fixed:
        return rel
    return Path(*(f"dot_{p[1:]}" if p.startswith(".") else p for p in rel.parts))


def _owning_targets(key: str, rel: Path, is_fixed: bool, stack: SourceStack) -> list[Path]:
    """Return where *rel* would live in each source owning its directory, best first.

    Best is the source already holding the deepest part of the file's
    directory, so a file joins its siblings; among equals, the later source in
    config order, which wins every override too.
    """
    src_rel = _undot(rel, is_fixed)
    ranked: list[tuple[int, int, Path]] = []
    for order, src in enumerate(stack.sources):
        if key in src.ignore_keys:
            continue
        key_dir = src.path / key
        for ancestor in src_rel.parents:
            if (key_dir / ancestor / OWN_MARKER).is_file() and ancestor != Path("."):
                target = key_dir / src_rel
                depth = sum(1 for p in target.parents if p.is_dir() and key_dir in p.parents)
                ranked.append((depth, order, target))
                break
    ranked.sort(key=lambda t: (t[0], t[1]), reverse=True)
    return [t for _, _, t in ranked]


def _is_text(path: Path) -> bool:
    data = path.read_bytes()
    if b"\0" in data:
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def judge(
    path: Path,
    key: str,
    rel: Path,
    is_fixed: bool,
    stack: SourceStack,
    excludes: list[tuple[str, str]],
) -> Verdict:
    """Decide whether the unmanaged file at *path* moves, and where.

    *excludes* pairs each glob with where it was declared. Every reason to
    keep a file names the cure after a colon, or names the declaration to edit.
    """
    for glob, origin in excludes:
        if fnmatch(str(path), glob):
            return Verdict(path, reason=f"excluded by {glob} {origin}")
    if path.is_symlink() or not path.is_file():
        return Verdict(
            path, reason="not a regular file: move it out of the owned tree or delete it"
        )
    if not _is_text(path):
        return Verdict(path, reason="binary: move it under the set's exp.local/ or delete it")
    targets = _owning_targets(key, rel, is_fixed, stack)
    if not targets:
        return Verdict(
            path,
            reason="no source owns its directory: "
            "mark the directory with .overlay-own in a source, or move it",
        )
    target = targets[0]
    if target.exists() or target.is_symlink():
        return Verdict(path, reason=f"the source already holds {target}: diff and remove one")
    return Verdict(path, target=target)


def adopt(
    config: AppConfig,
    path: Path | None = None,
    *,
    write: bool = False,
    excludes: list[str] | None = None,
) -> list[Verdict]:
    """Judge every unmanaged file, and with *write* move the movable ones.

    The config's `adopt_exclude` globs always apply; *excludes*, from the
    command line, add to them. Each destination that received a move is
    applied again, so the moved file comes back at its old path as a link into
    the source.
    """
    where = f"in {config.path}" if config.path is not None else "in the config"
    globs = [(g, where) for g in config.adopt_exclude]
    globs += [(g, "on the command line") for g in excludes or []]
    stack = SourceStack(config)
    if path is not None:
        resolved = resolve_key_dest(path.resolve(), config)
        if resolved is None or resolved[1] in source_roots(config):
            return []
        destinations = [resolved]
    else:
        destinations = list(iter_all_destinations(config))

    verdicts: list[Verdict] = []
    for key, dest_root, is_fixed in destinations:
        sources = _contributing_sources(key, config)
        if not sources:
            continue
        links = [lr.path for lr in read_manifest(dest_root).links]
        moved = False
        for rel in unmanaged_owned_paths(key, dest_root, is_fixed, stack, links):
            v = judge(dest_root / rel, key, Path(rel), is_fixed, stack, globs)
            verdicts.append(v)
            if write and v.target is not None:
                v.target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(v.path, v.target)
                moved = True
        if moved:
            _apply_and_record(key, dest_root, is_fixed, stack, config, sources)
    return verdicts

