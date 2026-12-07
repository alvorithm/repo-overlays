"""`adopt`: unmanaged files in an own-marked tree move into the owning source.

Contracts covered (USAGE.md §5 `adopt`):
- a small text file moves into its source and comes back as a link;
- a dry run moves nothing;
- a binary file, a file over the cap, an excluded file, and a file whose path
  the source already holds are kept, each with its reason;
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
    (wip / "big.json").write_text("x" * 101)
    (wip / "tabs").mkdir()
    (wip / "tabs" / "tabs.org").write_text("private\n")
    # The source holds this path, but no apply ran since, so the real file at
    # the destination is unmanaged and moving it would overwrite the source's.
    (owned / "taken.md").write_text("the source's own\n")
    (wip / "taken.md").write_text("local\n")

    verdicts = _by_name(
        adopt(config, project, write=True, max_bytes=100, excludes=["*/wip.local/tabs/*"])
    )

    assert verdicts["image.png"].reason == "binary"
    assert verdicts["big.json"].reason == "101 bytes, over the 100-byte cap"
    assert verdicts["tabs.org"].reason == "excluded by */wip.local/tabs/*"
    assert verdicts["taken.md"].reason.startswith("the source already holds ")
    for name in ("image.png", "big.json", "taken.md"):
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
