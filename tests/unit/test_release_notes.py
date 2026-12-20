"""Tests for .github/release-notes.py, which the Release workflow runs."""

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("release_notes", ROOT / ".github" / "release-notes.py")
release_notes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release_notes)

CHANGELOG = """# Changelog

## [Unreleased]

- not yet

## [1.2.0] - 2026-01-02

What it is about.

### Added

- a [link](https://example.com) and `[1.0.0]: text`

## [1.1.0] - 2026-01-01

- older

[1.2.0]: https://github.com/o/r/releases/tag/v1.2.0
[1.1.0]: https://github.com/o/r/releases/tag/v1.1.0
"""


def make_repo(root, project="1.2.0", lock="1.2.0", plugin="1.2.0"):
    (root / "pyproject.toml").write_text(f'[project]\nname = "x"\nversion = "{project}"\n')
    (root / "uv.lock").write_text(f'[[package]]\nname = "a"\nversion = "9.9.9"\n\n[[package]]\nname = "x"\nversion = "{lock}"\n')
    (root / ".claude-plugin").mkdir()
    (root / ".claude-plugin" / "plugin.json").write_text(json.dumps({"version": plugin}))
    return root


def test_this_repo_is_ready_to_release():
    """Fails when a pull request raises the version in one file only, or without release notes."""
    version = release_notes.version_of(ROOT)
    assert release_notes.notes_for((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), version)


def test_version_is_read_from_the_project_itself(tmp_path):
    assert release_notes.version_of(make_repo(tmp_path)) == "1.2.0"


@pytest.mark.parametrize("stale", ["project", "lock", "plugin"])
def test_version_files_must_agree(tmp_path, stale):
    with pytest.raises(release_notes.ReleaseError, match="differs between files"):
        release_notes.version_of(make_repo(tmp_path, **{stale: "1.1.0"}))


@pytest.mark.parametrize("version", ["1.2.0; id", "1.2", "1.2.0rc1", "1.2.\uff10"])
def test_version_must_be_three_numbers(tmp_path, version):
    with pytest.raises(release_notes.ReleaseError, match="three numbers"):
        release_notes.version_of(make_repo(tmp_path, *[version] * 3))


def test_notes_are_the_versions_own_section():
    assert release_notes.notes_for(CHANGELOG, "1.2.0") == (
        "What it is about.\n\n### Added\n\n- a [link](https://example.com) and `[1.0.0]: text`"
    )
    assert release_notes.notes_for(CHANGELOG, "1.1.0") == "- older"


@pytest.mark.parametrize(
    ("changelog", "reason"),
    [
        (CHANGELOG.replace("## [1.2.0] - 2026-01-02", "## [1.2.0]"), "no section"),
        (CHANGELOG.replace("[1.2.0]: https", "[1.2.1]: https"), "no link"),
        ("## [1.2.0] - 2026-01-02\n\n[1.2.0]: https://github.com/o/r/releases/tag/v1.2.0\n", "is empty"),
    ],
)
def test_an_unfinished_section_is_refused(changelog, reason):
    with pytest.raises(release_notes.ReleaseError, match=reason):
        release_notes.notes_for(changelog, "1.2.0")


def test_main_prints_the_version_or_the_notes(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(release_notes, "ROOT", make_repo(tmp_path))
    (tmp_path / "CHANGELOG.md").write_text(CHANGELOG)
    assert release_notes.main(["--version"]) == 0
    assert capsys.readouterr().out == "1.2.0\n"
    assert release_notes.main([]) == 0
    assert capsys.readouterr().out.startswith("What it is about.")
    (tmp_path / "CHANGELOG.md").write_text("# Changelog\n")
    assert release_notes.main(["--version"]) == 1
    assert "not ready to release" in capsys.readouterr().err
