"""Runtime settings, all from environment variables."""

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str = "") -> str:
    return os.environ.get(f"BANKGURU_{name}", default)


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(_env("DATA_DIR", "./data")))
    # The key lives apart from the database so that a copied database alone reveals no bank logins.
    config_dir: Path = field(default_factory=lambda: Path(_env("CONFIG_DIR", "./config")))
    fints_product_id: str = field(default_factory=lambda: _env("FINTS_PRODUCT_ID"))
    public_url: str = field(default_factory=lambda: _env("PUBLIC_URL").rstrip("/"))
    scheduler: bool = field(default_factory=lambda: _env("SCHEDULER", "1") != "0")
    allow_insecure_banks: bool = False  # only tests talk to a bank server over plain http

    @property
    def db_path(self) -> Path:
        return self.data_dir / "bankguru.sqlite"

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"


settings = Settings()
