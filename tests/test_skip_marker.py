"""Skip marker: nothing at or under an ``.overlay-skip`` directory materialises.

Contracts covered (USAGE.md "Keeping a tree in the source: `.overlay-skip`"):
- no file under a skipped directory is linked, and markers inside it declare
  nothing, so no exclude line names it;
- adding the marker after an apply prunes the links already placed there;
- the marker in one source skips the same directory in every source;
- the watcher watches a skipped directory at its top level only.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from repo_overlays.apply import apply_one
from repo_overlays.config import AppConfig, SourceConfig
from repo_overlays.manifest import read as read_manifest
from tests.conftest import make_source


def _git_init(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", str(path)], check=True, capture_output=True)


def _project(tmp: Path) -> tuple[Path, Path, AppConfig]:
    """Key ``myproject`` with guidance and an ``exp.local/`` holding a run's output."""
    src_dir = make_source(tmp, "personal")
    overlay = src_dir / "myproject"
    run = overlay / "exp.local" / "area" / "slug" / "runs" / "20261208-1200-first"
    run.mkdir(parents=True)
    (run / "out.txt").write_text("measurement\n")
    (overlay / "exp.local" / "README.md").write_text("experiments\n")
    (overlay / "exp.local" / "area" / ".overlay-own").write_text("")
    (overlay / "AGENTS.md").write_text("guidance\n")
    project = tmp / "myproject"
    _git_init(project)
    config = AppConfig(sources=[SourceConfig(name="personal", path=src_dir, private=True)])
    return overlay, project, config


def test_a_skipped_tree_never_materialises(tmp: Path) -> None:
    overlay, project, config = _project(tmp)
    (overlay / "exp.local" / ".overlay-skip").write_text("")

    apply_one(project, config)

    assert (project / "AGENTS.md").is_symlink()
    assert not (project / "exp.local").exists()
    assert not any(lr.path.startswith("exp.local") for lr in read_manifest(project).links)
    exclude = (project / ".git" / "info" / "exclude").read_text()
    assert "exp.local" not in exclude


def test_adding_the_marker_prunes_links_already_placed(tmp: Path) -> None:
    overlay, project, config = _project(tmp)
    apply_one(project, config)
    assert (project / "exp.local" / "README.md").is_symlink()

    (overlay / "exp.local" / ".overlay-skip").write_text("")
    apply_one(project, config)

    assert not (project / "exp.local" / "README.md").exists()
    assert not (project / "exp.local" / "area" / "slug" / "runs").exists()
    assert (project / "AGENTS.md").is_symlink()


def test_a_marker_in_one_source_skips_the_directory_in_every_source(tmp: Path) -> None:
    overlay, project, config = _project(tmp)
    (overlay / "exp.local" / ".overlay-skip").write_text("")
    other = make_source(tmp, "shared")
    (other / "myproject" / "exp.local").mkdir(parents=True)
    (other / "myproject" / "exp.local" / "notes.md").write_text("from another source\n")
    config = AppConfig(
        sources=[SourceConfig(name="shared", path=other), *config.sources],
    )

    apply_one(project, config)

    assert not (project / "exp.local").exists()


def test_the_watcher_watches_a_skipped_directory_at_its_top_level_only(tmp: Path) -> None:
    from repo_overlays.watch import _TOP_LEVEL_ONLY, _UNBOUNDED, _collect_watch_paths

    overlay, _project_dir, config = _project(tmp)
    (overlay / "exp.local" / ".overlay-skip").write_text("")

    got = dict(_collect_watch_paths(config))

    assert got[overlay] is _UNBOUNDED
    assert got[overlay / "exp.local"] == _TOP_LEVEL_ONLY
    assert overlay / "exp.local" / "area" not in got
