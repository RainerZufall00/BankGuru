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
    # Where automatic backups go, best on another disk. Empty: next to the database.
    own_backup_dir: str = field(default_factory=lambda: _env("BACKUP_DIR").strip())
    scheduler: bool = field(default_factory=lambda: _env("SCHEDULER", "1") != "0")
    # Login through an identity provider; needs PUBLIC_URL, too.
    oidc_issuer: str = field(default_factory=lambda: _env("OIDC_ISSUER").strip())
    oidc_client_id: str = field(default_factory=lambda: _env("OIDC_CLIENT_ID").strip())
    oidc_client_secret: str = field(default_factory=lambda: _env("OIDC_CLIENT_SECRET").strip())
    oidc_name: str = field(default_factory=lambda: _env("OIDC_NAME") or "Single Sign-on")
    oidc_auto_create: bool = field(default_factory=lambda: _env("OIDC_AUTO_CREATE", "0") == "1")
    password_login: bool = field(default_factory=lambda: _env("PASSWORD_LOGIN", "1") != "0")
    # Which web app version to name at Trade Republic, if they refuse the one that pytr knows.
    tr_app_version: str = field(default_factory=lambda: _env("TR_APP_VERSION").strip())
    allow_insecure_oidc: bool = False  # only for tests
    allow_insecure_banks: bool = False  # only tests talk to a bank server over plain http

    @property
    def db_path(self) -> Path:
        return self.data_dir / "bankguru.sqlite"

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def backup_dir(self) -> Path:
        return Path(self.own_backup_dir) if self.own_backup_dir else self.data_dir / "backups"


settings = Settings()
