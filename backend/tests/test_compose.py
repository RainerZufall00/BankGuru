"""The template for the environment variables of a stack."""

import re
from pathlib import Path

ROOT = Path(__file__).parents[2]


def test_template_has_every_setting():
    used = dict(re.findall(r"\$\{(\w+):-(.*?)\}", (ROOT / "docker-compose.yml").read_text()))
    offered = dict(re.findall(r"^(\w+)=(.*)$", (ROOT / ".env.example").read_text(), re.MULTILINE))
    assert offered == used | {"BACKUP_FOLDER": ""}  # empty means the volume, too
