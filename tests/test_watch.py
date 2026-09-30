"""Watcher wiring tests.

Regression: watch() called ``inotify_simple.flags.ALL_EVENTS``, which does not
exist in inotify_simple ≥2.0 (it lives in ``masks``).  Under systemd this
turned into a restart loop that re-ran apply_all every RestartSec.
"""

from __future__ import annotations

import sys
import time
import types
from pathlib import Path

import pytest

from repo_overlays.config import AppConfig, SourceConfig, load_config
from repo_overlays.watch import _IN_CLOSE_WRITE, _WATCH_FLAGS, watch
from tests.conftest import make_source, make_top_config


class _StubINotify:
    """Records add_watch calls; ends the watch loop on first read()."""

    def __init__(self) -> None:
        self.watched: list[tuple[str, int]] = []

    def add_watch(self, path: str, mask: int) -> int:
        self.watched.append((path, mask))
        return len(self.watched)

    def read(self, timeout: int | None = None) -> list:
        raise KeyboardInterrupt


def test_watch_registers_watches_with_supported_mask(
    tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """watch() adds watches using the raw event mask, not a library constant.

    ``flags`` in inotify_simple 2.x carries no ALL_EVENTS; the stub mirrors that
    so any reintroduction of the attribute access fails here.
    """
    stub_inotify = _StubINotify()
    module = types.ModuleType("inotify_simple")
    module.INotify = lambda: stub_inotify  # type: ignore[attr-defined]
    module.flags = type("flags", (), {})  # no ALL_EVENTS, as in ≥2.0
    monkeypatch.setitem(sys.modules, "inotify_simple", module)

    src = make_source(tmp, "personal")
    config = AppConfig(sources=[SourceConfig(name="personal", path=src)])
    with pytest.raises(KeyboardInterrupt):
        watch(config)

    assert stub_inotify.watched, "no inotify watches registered"
    assert all(mask == _WATCH_FLAGS for _p, mask in stub_inotify.watched)


class _Event:
    """Minimal stand-in for inotify_simple's Event tuple."""

    def __init__(self, wd: int, mask: int, cookie: int, name: str) -> None:
        self.wd, self.mask, self.cookie, self.name = wd, mask, cookie, name


def test_directory_rename_is_recorded_as_a_pair(tmp: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A moved directory is logged as (old, new), the form a rewrite needs.

    inotify reports a rename as MOVED_FROM + MOVED_TO sharing a cookie; the
    pair is what makes a stale-path rewrite exact rather than guessed.
    """
    from repo_overlays.events import log_path
    from repo_overlays.watch import _IN_ISDIR, _IN_MOVED_FROM, _IN_MOVED_TO, _note_rename

    monkeypatch.setenv("XDG_STATE_HOME", str(tmp / "state"))
    wd_paths = {1: tmp / "Overlays"}
    pending: dict[int, Path] = {}

    _note_rename(_Event(1, _IN_MOVED_FROM | _IN_ISDIR, 42, "ai-overlay"), wd_paths, pending)
    assert not log_path().exists(), "half a rename is not a rename"
    _note_rename(_Event(1, _IN_MOVED_TO | _IN_ISDIR, 42, "defaults"), wd_paths, pending)

    line = log_path().read_text().strip().split("\t")
    assert line[1] == "rename"
    assert line[2] == str(tmp / "Overlays" / "ai-overlay")
    assert line[3] == str(tmp / "Overlays" / "defaults")


class _Inotify:
    """Records add_watch calls and hands out increasing watch descriptors."""

    def __init__(self) -> None:
        self.watched: list[tuple[str, int]] = []

    def add_watch(self, path: str, mask: int) -> int:
        self.watched.append((path, mask))
        return len(self.watched) + 1


def test_created_directory_gets_a_watch(tmp: Path) -> None:
    """A directory created after startup is watched immediately.

    The initial watch set is a one-shot walk, so a new ``_shared/mcp/`` or a
    new overlay key would otherwise be invisible to inotify until the watcher
    restarted — partial edits inside it would never re-apply.
    """
    from repo_overlays.watch import _IN_CREATE, _IN_ISDIR, _UNBOUNDED, _watch_created_dir

    src = tmp / "Overlays" / "defaults"
    src.mkdir(parents=True)
    (src / "_shared").mkdir()  # the event follows the on-disk mkdir
    wd_paths = {1: src}
    wd_budget = {1: _UNBOUNDED}

    ino = _Inotify()
    _watch_created_dir(_Event(1, _IN_CREATE | _IN_ISDIR, 0, "_shared"), wd_paths, wd_budget, ino)
    assert wd_paths[2] == src / "_shared"
    assert ino.watched == [(str(src / "_shared"), _WATCH_FLAGS)]
    assert wd_budget[2] is _UNBOUNDED, "a source tree's claim carries down"

    # File creates and ignored dirs (git dirs, render output) must not add watches.
    _watch_created_dir(_Event(1, _IN_CREATE, 0, "note.md"), wd_paths, wd_budget, ino)
    _watch_created_dir(_Event(1, _IN_CREATE | _IN_ISDIR, 0, "_rendered"), wd_paths, wd_budget, ino)
    _watch_created_dir(_Event(1, _IN_CREATE | _IN_ISDIR, 0, ".git"), wd_paths, wd_budget, ino)
    assert len(ino.watched) == 1, ino.watched


def test_repo_created_under_a_watched_root_is_not_descended_into(tmp: Path) -> None:
    """A watched_root stays top-level, however its children come into being.

    Regression: `_watch_created_dir` used to watch every directory created
    under any watch, unbounded. One clone under a watched root then dragged
    the whole checkout in (`node_modules` and all), and once a *destination*
    was watched, apply's own manifest write scheduled the next apply. The
    watch set grew 166 → 1141 and the daemon burned a core indefinitely.
    """
    from repo_overlays.watch import (
        _IN_CREATE,
        _IN_ISDIR,
        _TOP_LEVEL_ONLY,
        _watch_created_dir,
    )

    code = tmp / "Code"
    (code / "newrepo").mkdir(parents=True)
    wd_paths = {1: code}
    wd_budget = {1: _TOP_LEVEL_ONLY}

    ino = _Inotify()
    _watch_created_dir(_Event(1, _IN_CREATE | _IN_ISDIR, 0, "newrepo"), wd_paths, wd_budget, ino)

    assert ino.watched == [], "a repo under a watched_root must not be watched"
    assert 2 not in wd_paths


def test_a_source_is_watched_to_any_depth(tmp: Path) -> None:
    """A note filed deep inside a key still reaches the watcher.

    Regression: the walk stopped at depth 3, which cuts through the house
    layout for working notes (`<key>/wip.local/done/<yyyy-mm>-<set>/demo/`, depth 4). Files
    there fire events at their own directory, so a cap there is a silent hole:
    the edit never re-applies, and nothing reports the omission.
    """
    from repo_overlays.watch import _IN_CREATE, _IN_ISDIR, _UNBOUNDED, _watch_created_dir

    src = tmp / "Overlays" / "beadpot-docs"
    branch_dir = src / "beadpot" / "wip.local" / "done" / "2026-08-feature-x" / "detail"
    branch_dir.mkdir(parents=True)

    ino = _Inotify()
    wd_paths, wd_budget = {1: src}, {1: _UNBOUNDED}

    # One event for the top of the new tree, as `mkdir -p` delivers it.
    added = _watch_created_dir(
        _Event(1, _IN_CREATE | _IN_ISDIR, 0, "beadpot"), wd_paths, wd_budget, ino
    )

    assert added is True, "the caller needs to know an apply is owed"
    watched = {p for p, _m in ino.watched}
    assert watched == {
        str(src / "beadpot"),
        str(src / "beadpot" / "wip.local"),
        str(src / "beadpot" / "wip.local" / "done"),
        str(src / "beadpot" / "wip.local" / "done" / "2026-08-feature-x"),
        str(branch_dir),
    }, "the whole subtree, at any depth"


def test_a_tree_created_in_one_go_is_caught_up(tmp: Path) -> None:
    """`mkdir -p a/b/c` loses a race that only a catch-up walk can win.

    The CREATE of `a` reaches the watcher after `b` and `c` already exist, so
    their own CREATEs went to watches that did not exist yet. Watching `a`
    alone leaves the tree half-seen: a note written into `c` fires nothing,
    never materialises, and nothing reports the omission. Observed live on
    `mkdir -p <source>/<key>/wip.local/done/<yyyy-mm>-<set>`.
    """
    from repo_overlays.watch import _IN_CREATE, _IN_ISDIR, _UNBOUNDED, _watch_created_dir

    src = tmp / "Overlays" / "defaults"
    (src / "keydir" / "wip.local" / "done" / "2026-08-branch-x").mkdir(parents=True)

    ino = _Inotify()
    wd_paths, wd_budget = {1: src}, {1: _UNBOUNDED}
    # Only the top directory's event ever arrives; the rest were lost.
    _watch_created_dir(_Event(1, _IN_CREATE | _IN_ISDIR, 0, "keydir"), wd_paths, wd_budget, ino)

    assert str(src / "keydir" / "wip.local" / "done" / "2026-08-branch-x") in {p for p, _m in ino.watched}


def test_initial_walk_covers_a_deep_source_but_not_a_watched_root(tmp: Path) -> None:
    """The two tree kinds get opposite treatment, and the walk proves it."""
    from repo_overlays.config import AppConfig, SourceConfig
    from repo_overlays.watch import _TOP_LEVEL_ONLY, _UNBOUNDED, _collect_watch_paths

    src = make_source(tmp, "defaults", watched_roots=[str(tmp / "Code")])
    deep = src / "beadpot" / "wip.local" / "done" / "2026-08-feature-x"
    deep.mkdir(parents=True)
    (tmp / "Code" / "somerepo" / "node_modules" / "pkg").mkdir(parents=True)

    config = AppConfig(
        sources=[SourceConfig(name="defaults", path=src, watched_roots=[tmp / "Code"])]
    )
    got = dict(_collect_watch_paths(config))

    assert got[deep] is _UNBOUNDED, "a source is watched whole"
    assert got[tmp / "Code"] == _TOP_LEVEL_ONLY
    assert tmp / "Code" / "somerepo" not in got, "a repo under a watched_root is not watched"
    assert not any("node_modules" in str(p) for p in got)


def test_a_symlink_loop_inside_a_source_terminates(tmp: Path) -> None:
    """An unbounded walk must not recurse forever through a self-referring link."""
    from repo_overlays.config import AppConfig, SourceConfig
    from repo_overlays.watch import _collect_watch_paths

    src = make_source(tmp, "defaults")
    (src / "keydir").mkdir()
    (src / "keydir" / "loop").symlink_to(src, target_is_directory=True)

    config = AppConfig(sources=[SourceConfig(name="defaults", path=src)])
    got = dict(_collect_watch_paths(config))

    assert src / "keydir" in got


def test_own_manifest_write_is_not_an_event(tmp: Path) -> None:
    """The artifacts apply writes must never trigger the apply that writes them.

    A destination that ends up watched (a fixed target inside a source's
    parent, say) would otherwise loop: write manifest → event → apply → write
    manifest. Belt to `apply_all`'s braces, which is not to write at all when
    there is nothing to do.
    """
    from repo_overlays.manifest import MANIFEST_FILENAME
    from repo_overlays.watch import _should_ignore

    assert _should_ignore(MANIFEST_FILENAME)
    assert _should_ignore(str(tmp / "Code" / "proj" / MANIFEST_FILENAME))
    assert _should_ignore("CLAUDE.md.proposed")
    assert _should_ignore(".divergent")
    # A skip marker is a real instruction: creating one must still re-apply,
    # so that the destination's links are withdrawn.
    assert not _should_ignore(".repo-overlays-skip")
    assert not _should_ignore("AGENTS.md")


def test_file_moves_and_unpaired_moves_are_not_recorded(tmp: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Only completed *directory* moves are events; editor churn is not."""
    from repo_overlays.events import log_path
    from repo_overlays.watch import _IN_ISDIR, _IN_MOVED_FROM, _IN_MOVED_TO, _note_rename

    monkeypatch.setenv("XDG_STATE_HOME", str(tmp / "state"))
    wd_paths = {1: tmp / "Code"}
    pending: dict[int, Path] = {}

    # A file rename (no ISDIR) — editors do this constantly.
    _note_rename(_Event(1, _IN_MOVED_FROM, 7, "notes.md"), wd_paths, pending)
    _note_rename(_Event(1, _IN_MOVED_TO, 7, "notes.md~"), wd_paths, pending)
    # A directory moved *out* of the watched set: no destination to record.
    _note_rename(_Event(1, _IN_MOVED_FROM | _IN_ISDIR, 9, "gone"), wd_paths, pending)

    assert not log_path().exists()


class _Clock:
    """Monotonic clock the test can jump, so the debounce fires without waiting."""

    def __init__(self) -> None:
        self._real = time.monotonic
        self._offset = 0.0

    def now(self) -> float:
        return self._real() + self._offset

    def jump(self, seconds: float) -> None:
        self._offset += seconds


class _ScriptedINotify:
    """inotify stand-in whose reads run scripted effects and return scripted events.

    Each read serves one ``(events, effect)`` pair, and an exhausted script
    ends the watch loop the way a real interrupt would. Descriptors mirror
    the kernel: a path already watched keeps its wd, and ``rm_watch`` forgets
    it, which is what lets a test assert what the reload added and dropped.
    """

    def __init__(self, script: list[tuple[list, object]]) -> None:
        self._script = list(script)
        self.watched: list[str] = []
        self.removed: list[str] = []
        self._paths: dict[int, str] = {}
        self._next_wd = 0

    def add_watch(self, path: str, mask: int) -> int:
        for wd, seen in self._paths.items():
            if seen == path:
                return wd
        self._next_wd += 1
        self._paths[self._next_wd] = path
        self.watched.append(path)
        return self._next_wd

    def rm_watch(self, wd: int) -> None:
        self.removed.append(self._paths.pop(wd))

    def read(self, timeout: int | None = None) -> list:
        if not self._script:
            raise KeyboardInterrupt
        events, effect = self._script.pop(0)
        if effect is not None:
            effect()
        return events


def _install_stub(monkeypatch: pytest.MonkeyPatch, stub: _ScriptedINotify) -> None:
    module = types.ModuleType("inotify_simple")
    module.INotify = lambda: stub  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "inotify_simple", module)


def _write_close(path: Path) -> None:
    path.write_text("probe\n")


def test_a_source_added_while_watching_keeps_its_links_on_the_next_edit(
    tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Start, add a source, edit elsewhere: the added source's links survive.

    Regression: `watch()` applied the AppConfig it was handed for the life of
    the process. A source registered after startup then contributed nothing to
    the keep-set `prune` computes, so the first edit anywhere deleted every
    link it owned (`ro:apply:watch-holds-a-stale-config`). The reload also has
    to rebuild the watch set: without it the new source's own edit below would
    never wake a real inotify.
    """
    dest = tmp / "dest"
    dest.mkdir()
    personal = make_source(tmp, "personal", targets={"_k": str(dest)})
    (personal / "_k").mkdir()
    (personal / "_k" / "a.md").write_text("a\n")
    extra = make_source(tmp, "extra", targets={"_k": str(dest)})
    (extra / "_k").mkdir()
    (extra / "_k" / "b.md").write_text("b\n")

    top = make_top_config(tmp, [{"name": "personal", "path": str(personal)}])
    config = load_config(top)

    state_after_add: set[str] = set()

    def register_extra() -> None:
        make_top_config(
            tmp,
            [
                {"name": "personal", "path": str(personal)},
                {"name": "extra", "path": str(extra)},
            ],
        )

    def edit_elsewhere() -> None:
        state_after_add.update(p.name for p in dest.iterdir())
        (personal / "_k" / "a2.md").write_text("a2\n")

    clock = _Clock()
    monkeypatch.setattr(time, "monotonic", clock.now)
    stub = _ScriptedINotify(
        [
            ([_Event(1, _IN_CLOSE_WRITE, 0, top.name)], register_extra),
            ([], lambda: clock.jump(1.0)),
            # The added source's own edit. A real one reaches the watcher only
            # if the reload put a watch on the tree.
            ([_Event(1, _IN_CLOSE_WRITE, 0, "b2.md")], lambda: _write_close(extra / "_k" / "b2.md")),
            ([], lambda: clock.jump(1.0)),
            ([_Event(1, _IN_CLOSE_WRITE, 0, "a2.md")], edit_elsewhere),
            ([], lambda: clock.jump(1.0)),
        ]
    )
    _install_stub(monkeypatch, stub)

    with pytest.raises(KeyboardInterrupt):
        watch(config, top_config=top)

    assert str(extra) in stub.watched, "the reload watches the new source's tree"
    assert {"a.md", "b.md", "b2.md"} <= state_after_add, "the new source is materialised"
    assert all(
        (dest / name).is_symlink() for name in ("a.md", "b.md", "b2.md", "a2.md")
    ), "no edit anywhere pruned the added source's links"


def test_a_source_removed_while_watching_loses_its_watches_and_its_links(
    tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The reload drops the watches of a source the config no longer names.

    The links go with them, which is the removal path USAGE documents: the
    source contributes nothing to the keep-set, so the next apply prunes what
    it owned. Without the drop, a removed tree would keep waking the loop.
    """
    dest = tmp / "dest"
    dest.mkdir()
    personal = make_source(tmp, "personal", targets={"_k": str(dest)})
    (personal / "_k").mkdir()
    (personal / "_k" / "a.md").write_text("a\n")
    extra = make_source(tmp, "extra", targets={"_k": str(dest)})
    (extra / "_k").mkdir()
    (extra / "_k" / "b.md").write_text("b\n")

    top = make_top_config(
        tmp,
        [
            {"name": "personal", "path": str(personal)},
            {"name": "extra", "path": str(extra)},
        ],
    )
    config = load_config(top)

    clock = _Clock()
    monkeypatch.setattr(time, "monotonic", clock.now)
    stub = _ScriptedINotify(
        [
            (
                [_Event(1, _IN_CLOSE_WRITE, 0, top.name)],
                lambda: make_top_config(tmp, [{"name": "personal", "path": str(personal)}]),
            ),
            ([], lambda: clock.jump(1.0)),
        ]
    )
    _install_stub(monkeypatch, stub)

    with pytest.raises(KeyboardInterrupt):
        watch(config, top_config=top)

    assert str(extra) in stub.removed, "the removed source's tree is unwatched"
    assert not (dest / "b.md").exists(), "its links are pruned, as removal means"
    assert (dest / "a.md").is_symlink(), "the kept source's links stay"


def test_a_failed_reload_keeps_the_previous_configuration_and_says_so(
    tmp: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A half-typed TOML file must not disarm the watcher.

    The person is still typing when the reload lands. Returning None is what
    keeps the running configuration, and the warning is what tells the reader
    why the edit took no effect yet.
    """
    from repo_overlays.watch import _reload_config

    personal = make_source(tmp, "personal", targets={"_k": str(tmp / "dest")})
    top = make_top_config(tmp, [{"name": "personal", "path": str(personal)}])
    top.write_text("[[sources]\n")  # the file mid-edit

    assert _reload_config(top) is None
    assert "keeping the previous configuration" in capsys.readouterr().err


def test_a_vanished_top_config_keeps_the_previous_configuration(
    tmp: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A top-level config being replaced must not empty the source list.

    Editors write the new file and rename it over the old one. Reloading in
    the window between the two would read no sources at all, and the apply
    that follows would prune every link on the machine.
    """
    from repo_overlays.watch import _reload_config

    personal = make_source(tmp, "personal", targets={"_k": str(tmp / "dest")})
    top = make_top_config(tmp, [{"name": "personal", "path": str(personal)}])
    top.unlink()

    assert _reload_config(top) is None
    assert "is missing" in capsys.readouterr().err
