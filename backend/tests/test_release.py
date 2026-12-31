"""What server.yml relies on when it publishes a version."""

import re
from pathlib import Path

from moneander import __version__

ROOT = Path(__file__).parents[2]


def test_changelog_describes_this_version():
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__)
    sections = re.split(r"^## \[(.+?)\].*$", (ROOT / "CHANGELOG.md").read_text(), flags=re.MULTILINE)
    notes = dict(zip(sections[1::2], sections[2::2], strict=True))
    assert next(iter(notes)) == "Unreleased"
    assert notes[__version__].strip()
