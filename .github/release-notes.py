#!/usr/bin/env python3
"""Print the release notes of the version in pyproject.toml, taken from its section in CHANGELOG.md.

Usage:
    python3 .github/release-notes.py             # the notes
    python3 .github/release-notes.py --version   # only the version, such as 0.13.1

Exit codes: 0 ok, 1 the version files disagree, or CHANGELOG.md has no finished section for the version.

The Release workflow runs this with a token that can publish, so it lives under .github/ with the workflow.
Python 3.11 or newer, standard library only.
"""

from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ReleaseError(Exception):
    """Something to fix before this version can be released."""


def version_of(root: Path) -> str:
    """The version, when pyproject.toml, uv.lock and the plugin manifest agree on it."""
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    locked = tomllib.loads((root / "uv.lock").read_text(encoding="utf-8"))["package"]
    plugin = json.loads((root / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    found = {
        "pyproject.toml": project["version"],
        "uv.lock": next((p.get("version") for p in locked if p["name"] == project["name"]), None),
        ".claude-plugin/plugin.json": plugin["version"],
    }
    if len(set(found.values())) != 1:
        raise ReleaseError("the version differs between files: " + ", ".join(f"{k} has {v}" for k, v in found.items()))
    version = project["version"]
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ReleaseError("the version must be three numbers, such as 0.13.1")
    return version


def notes_for(changelog: str, version: str) -> str:
    """The text under `## [<version>] - <date>`, up to the next version or the links at the end."""
    name = re.escape(version)
    heading = re.search(rf"^## \[{name}\] - \d{{4}}-\d{{2}}-\d{{2}}$", changelog, re.M)
    if heading is None:
        raise ReleaseError(f"CHANGELOG.md has no section '## [{version}] - <date>'")
    if not re.search(rf"^\[{name}\]: \S+/releases/tag/v{name}$", changelog, re.M):
        raise ReleaseError(f"CHANGELOG.md has no link for [{version}] at the end")
    notes = re.split(r"^(?:## \[|\[\d+\.\d+\.\d+\]: )", changelog[heading.end() :], maxsplit=1, flags=re.M)[0].strip()
    if not notes:
        raise ReleaseError(f"the section for {version} in CHANGELOG.md is empty")
    return notes


def main(args: list[str]) -> int:
    try:
        version = version_of(ROOT)
        notes = notes_for((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), version)
    except ReleaseError as err:
        print(f"not ready to release: {err}", file=sys.stderr)
        return 1
    print(version if args == ["--version"] else notes)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
