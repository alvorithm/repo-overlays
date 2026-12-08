"""`adopt`: unmanaged files in an own-marked tree move into the owning source.

Contracts covered (USAGE.md §5 `adopt`):
- a text file of any size moves into its source and comes back as a link;
- a dry run moves nothing;
- a binary file, an excluded file, and a file whose path the source already
  holds are kept, each with its reason and its cure;
- the config's `adopt_exclude` globs apply on every run, besides `--exclude`;
- of two sources owning the directory, the one already holding the file's
  directory receives it.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from repo_overlays.adopt import adopt
from repo_overlays.apply import apply_one
from repo_overlays.config import AppConfig, SourceConfig
from tests.conftest import make_source


def _git_init(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", str(path)], check=True, capture_output=True)


def _owned(src_dir: Path, rel: str = "myproject/wip.local") -> Path:
    owned = src_dir / rel
    owned.mkdir(parents=True, exist_ok=True)
    (owned / ".overlay-own").write_text("")
    (owned / "README.md").write_text("scratch\n")
    return owned


def _setup(tmp: Path) -> tuple[Path, Path, AppConfig]:
    src_dir = make_source(tmp, "personal")
    owned = _owned(src_dir)
    project = tmp / "myproject"
    _git_init(project)
    config = AppConfig(sources=[SourceConfig(name="personal", path=src_dir, private=True)])
    apply_one(project, config)
    return owned, project, config


def _by_name(verdicts) -> dict[str, object]:
    return {v.path.name: v for v in verdicts}


def test_small_text_file_moves_into_the_source_and_returns_as_a_link(tmp: Path) -> None:
    owned, project, config = _setup(tmp)
    note = project / "wip.local" / "20261207-study" / "notes.md"
    note.parent.mkdir()
    note.write_text("findings\n")

    adopt(config, project, write=True)

    moved = owned / "20261207-study" / "notes.md"
    assert moved.read_text() == "findings\n"
    assert note.is_symlink() and note.resolve() == moved.resolve()
    assert adopt(config, project) == [], "nothing is unmanaged any more"


def test_a_large_text_file_moves_too(tmp: Path) -> None:
    owned, project, config = _setup(tmp)
    log = project / "wip.local" / "run.log"
    log.write_text("line\n" * 100_000)  # 500,000 bytes

    [verdict] = adopt(config, project, write=True)

    assert verdict.target == owned / "run.log"
    assert log.is_symlink() and (owned / "run.log").stat().st_size == 500_000


def test_dry_run_moves_nothing(tmp: Path) -> None:
    owned, project, config = _setup(tmp)
    note = project / "wip.local" / "notes.md"
    note.write_text("findings\n")

    [verdict] = adopt(config, project)

    assert verdict.target == owned / "notes.md"
    assert note.is_file() and not note.is_symlink()
    assert not (owned / "notes.md").exists()


def test_files_outside_the_rule_are_kept_with_their_reason(tmp: Path) -> None:
    owned, project, config = _setup(tmp)
    wip = project / "wip.local"
    (wip / "image.png").write_bytes(b"\x89PNG\r\n\x1a\n\0\0")
    (wip / "big.json").write_text("x" * 400_000)
    (wip / "tabs").mkdir()
    (wip / "tabs" / "tabs.org").write_text("private\n")
    # The source holds this path, but no apply ran since, so the real file at
    # the destination is unmanaged and moving it would overwrite the source's.
    (owned / "taken.md").write_text("the source's own\n")
    (wip / "taken.md").write_text("local\n")

    verdicts = _by_name(adopt(config, project, write=True, excludes=["*/wip.local/tabs/*"]))

    assert verdicts["image.png"].reason == "binary: move it under the set's exp.local/ or delete it"
    assert verdicts["big.json"].target == owned / "big.json"
    assert verdicts["tabs.org"].reason == "excluded by */wip.local/tabs/* on the command line"
    assert verdicts["taken.md"].reason == (
        f"the source already holds {owned / 'taken.md'}: diff and remove one"
    )
    for name in ("image.png", "taken.md"):
        assert not (wip / name).is_symlink(), f"{name} stays where it was"
    assert (owned / "taken.md").read_text() == "the source's own\n"
    assert (wip / "tabs" / "tabs.org").read_text() == "private\n"


def test_the_source_holding_the_directory_receives_the_file(tmp: Path) -> None:
    first = make_source(tmp, "first")
    second = make_source(tmp, "second")
    _owned(first)
    study = _owned(second) / "20261207-study"
    study.mkdir()
    (study / "plan.md").write_text("plan\n")
    # "first" comes later, so it would win a tie: the existing directory decides.
    config = AppConfig(
        sources=[
            SourceConfig(name="second", path=second, private=True),
            SourceConfig(name="first", path=first, private=True),
        ]
    )
    project = tmp / "myproject"
    _git_init(project)
    apply_one(project, config)
    (project / "wip.local" / "20261207-study" / "data.json").write_text("{}\n")
    (project / "wip.local" / "top.md").write_text("top\n")

    verdicts = _by_name(adopt(config, project))

    assert verdicts["data.json"].target == study / "data.json"
    assert verdicts["top.md"].target == first / "myproject" / "wip.local" / "top.md"


def test_config_excludes_apply_without_the_flag(tmp: Path) -> None:
    owned, project, _ = _setup(tmp)
    cfg_file = tmp / "config.toml"
    config = AppConfig(
        sources=[SourceConfig(name="personal", path=owned.parent.parent, private=True)],
        adopt_exclude=["*/wip.local/tabs/*"],
        path=cfg_file,
    )
    wip = project / "wip.local"
    (wip / "tabs").mkdir()
    (wip / "tabs" / "tabs.org").write_text("private\n")
    (wip / "extra.md").write_text("extra\n")

    verdicts = _by_name(adopt(config, project, write=True, excludes=["*/extra.md"]))

    assert verdicts["tabs.org"].reason == f"excluded by */wip.local/tabs/* in {cfg_file}"
    assert verdicts["extra.md"].reason == "excluded by */extra.md on the command line"
    assert not (wip / "tabs" / "tabs.org").is_symlink()
    assert not (owned / "tabs").exists()
