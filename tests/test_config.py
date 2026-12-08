"""Tests for config loading, validation, and the unified-targets / privacy rules.

Features covered (USAGE.md §6.1, §6.2, §6.3):
- Top-level config loads multiple sources.
- Drop-ins in config.d/ stack after the top-level sources, in name order.
- A drop-in may hold only [[sources]] entries; a repeated name or path is refused.
- A drop-in may be a symlink into the source it registers.
- `config` names the file each source came from.
- unified_targets raises when two sources declare same key with conflicting paths.
- Privacy: public source may not declare same target key as private source.
- Per-source watched_roots and targets are merged correctly.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pytest

from repo_overlays.cli import cmd_config
from repo_overlays.config import load_config
from tests.conftest import make_source, make_top_config, render_sources


def _drop_in(top: Path, filename: str, sources: list[dict]) -> Path:
    """Write a drop-in beside *top* and return its path."""
    directory = top.parent / "config.d"
    directory.mkdir(exist_ok=True)
    path = directory / filename
    path.write_text(render_sources(sources))
    return path


def test_load_two_sources(tmp: Path) -> None:
    """Top-level config enumerates and orders sources; both are loaded."""
    s1 = make_source(tmp, "personal", private=True)
    s2 = make_source(tmp, "public-wiki")
    cfg_file = make_top_config(
        tmp,
        [
            {"name": "personal", "path": str(s1), "private": True},
            {"name": "public-wiki", "path": str(s2)},
        ],
    )
    config = load_config(cfg_file)
    assert len(config.sources) == 2
    assert config.sources[0].name == "personal"
    assert config.sources[0].private is True
    assert config.sources[1].name == "public-wiki"
    assert config.sources[1].private is False


def test_unified_targets_merge(tmp: Path) -> None:
    """Sources with non-conflicting targets merge cleanly."""
    fixed = tmp / "fixed_target"
    fixed.mkdir()
    s1 = make_source(tmp, "src1", targets={"_claude": str(fixed)})
    cfg_file = make_top_config(tmp, [{"name": "src1", "path": str(s1)}])
    config = load_config(cfg_file)
    assert config.unified_targets["_claude"] == fixed


def test_unified_targets_conflict_raises(tmp: Path) -> None:
    """Same target key bound to different paths across sources raises ValueError."""
    t1 = tmp / "target1"
    t2 = tmp / "target2"
    t1.mkdir()
    t2.mkdir()
    s1 = make_source(tmp, "src1", targets={"_claude": str(t1)})
    s2 = make_source(tmp, "src2", targets={"_claude": str(t2)})
    cfg_file = make_top_config(
        tmp,
        [{"name": "src1", "path": str(s1)}, {"name": "src2", "path": str(s2)}],
    )
    with pytest.raises(ValueError, match="_claude"):
        load_config(cfg_file)


def test_missing_top_config_returns_empty(tmp: Path) -> None:
    """When no top-level config exists, an empty AppConfig is returned gracefully."""
    config = load_config(tmp / "nonexistent.toml")
    assert config.sources == []


def test_per_source_watched_roots(tmp: Path) -> None:
    """watched_roots declared in per-source config.toml are propagated."""
    watched = tmp / "Code"
    watched.mkdir()
    s1 = make_source(tmp, "src1", watched_roots=[str(watched)])
    cfg_file = make_top_config(tmp, [{"name": "src1", "path": str(s1)}])
    config = load_config(cfg_file)
    assert watched in config.sources[0].watched_roots


# ── drop-ins in config.d/ ────────────────────────────────────────────────


def test_no_drop_in_directory_is_not_an_error(tmp: Path) -> None:
    """A machine with only the top-level file loads exactly its sources."""
    src = make_source(tmp, "personal")
    cfg_file = make_top_config(tmp, [{"name": "personal", "path": str(src)}])

    config = load_config(cfg_file)

    assert [s.name for s in config.sources] == ["personal"]
    assert config.sources[0].origin == cfg_file


def test_drop_ins_stack_after_the_top_level_in_name_order(tmp: Path) -> None:
    """Drop-ins append after the top-level sources, sorted by file name."""
    personal = make_source(tmp, "personal")
    notes = make_source(tmp, "notes")
    extra = make_source(tmp, "extra")
    cfg_file = make_top_config(tmp, [{"name": "personal", "path": str(personal)}])
    later = _drop_in(cfg_file, "20-extra.toml", [{"name": "extra", "path": str(extra)}])
    earlier = _drop_in(cfg_file, "10-notes.toml", [{"name": "notes", "path": str(notes)}])

    config = load_config(cfg_file)

    assert [s.name for s in config.sources] == ["personal", "notes", "extra"]
    assert [s.origin for s in config.sources] == [cfg_file, earlier, later]


def test_a_drop_in_repeating_a_source_name_is_refused(tmp: Path) -> None:
    """A repeated source name errors, naming the file that declared each one."""
    personal = make_source(tmp, "personal")
    other = make_source(tmp, "other")
    cfg_file = make_top_config(tmp, [{"name": "personal", "path": str(personal)}])
    drop_in = _drop_in(cfg_file, "notes.toml", [{"name": "personal", "path": str(other)}])

    with pytest.raises(ValueError) as raised:
        load_config(cfg_file)

    message = str(raised.value)
    assert "personal" in message
    assert str(cfg_file) in message, "the earlier declaration is named"
    assert str(drop_in) in message, "the repeated declaration is named"


def test_a_drop_in_repeating_a_source_path_is_refused(tmp: Path) -> None:
    """A second name on the same resolved path is refused, naming both files."""
    personal = make_source(tmp, "personal")
    cfg_file = make_top_config(tmp, [{"name": "personal", "path": str(personal)}])
    drop_in = _drop_in(cfg_file, "notes.toml", [{"name": "notes", "path": str(personal)}])

    with pytest.raises(ValueError) as raised:
        load_config(cfg_file)

    message = str(raised.value)
    assert str(personal) in message
    assert str(cfg_file) in message
    assert str(drop_in) in message


def test_a_drop_in_rejects_any_top_level_key_other_than_sources(tmp: Path) -> None:
    """An unsupported key is an error that names the file and the key."""
    cfg_file = make_top_config(tmp, [])
    drop_in = cfg_file.parent / "config.d" / "notes.toml"
    drop_in.parent.mkdir()
    drop_in.write_text('watched_roots = ["~/Code"]\n')

    with pytest.raises(ValueError) as raised:
        load_config(cfg_file)

    message = str(raised.value)
    assert str(drop_in) in message
    assert "watched_roots" in message


def test_an_invalid_drop_in_names_the_file(tmp: Path) -> None:
    """A syntax error in a drop-in is reported against its own file."""
    cfg_file = make_top_config(tmp, [])
    drop_in = cfg_file.parent / "config.d" / "notes.toml"
    drop_in.parent.mkdir()
    drop_in.write_text("[[sources]\n")

    with pytest.raises(ValueError) as raised:
        load_config(cfg_file)

    assert str(drop_in) in str(raised.value)


def test_a_drop_in_may_be_a_symlink_into_its_source(tmp: Path) -> None:
    """A symlinked drop-in is followed, so the registration lives with the source."""
    src = make_source(tmp, "notes")
    registration = src / "registration.toml"
    registration.write_text(render_sources([{"name": "notes", "path": str(src)}]))
    cfg_file = make_top_config(tmp, [])
    directory = cfg_file.parent / "config.d"
    directory.mkdir()
    link = directory / "notes.toml"
    link.symlink_to(registration)

    config = load_config(cfg_file)

    assert [s.name for s in config.sources] == ["notes"]
    assert config.sources[0].path == src
    assert config.sources[0].origin == link


def test_config_output_names_the_file_each_source_came_from(
    tmp: Path, capsys: pytest.CaptureFixture
) -> None:
    """`config` reports the drop-in for a source the top-level file does not name."""
    personal = make_source(tmp, "personal")
    notes = make_source(tmp, "notes")
    cfg_file = make_top_config(tmp, [{"name": "personal", "path": str(personal)}])
    drop_in = _drop_in(cfg_file, "notes.toml", [{"name": "notes", "path": str(notes)}])

    assert cmd_config(argparse.Namespace(config=str(cfg_file))) == 0

    out = capsys.readouterr().out
    assert f"declared in {cfg_file}" in out
    assert f"declared in {drop_in}" in out
    assert out.index("personal") < out.index("notes"), "drop-in source stacks last"
