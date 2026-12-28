"""BankGuru on http://127.0.0.1:8766 with an empty database and simulated banks, for e2e/run.cjs."""

import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

root = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(root / "backend"), str(root / "backend" / "tests")]

import test_banks as fakes  # noqa: E402
import uvicorn  # noqa: E402
from fakefints import GIRO, SAVE, FakeBank  # noqa: E402

from bankguru.app import app  # noqa: E402
from bankguru.banking import comdirect, enablebanking, fints  # noqa: E402
from bankguru.config import settings  # noqa: E402

if __name__ == "__main__":
    home = Path(tempfile.mkdtemp(prefix="bankguru-e2e-"))
    settings.data_dir, settings.config_dir = home / "data", home / "config"
    settings.scheduler, settings.allow_insecure_banks = False, True

    bank = FakeBank()
    bank.approval = "login"
    for days, amount, payee, purpose in [
        (6, "C3506,00", "Muster GmbH", "LOHN/GEHALT 12/2026"),
        (5, "D54,23", "REWE Markt GmbH", "Einkauf"),
        (4, "D31,40", "Marktstand Huber", "Kartenzahlung"),
        (3, "D12,99", "Spotify AB", "Premium"),
    ]:
        bank.book(GIRO, (f"{date.today() - timedelta(days=days):%y%m%d}", amount, payee, purpose))
    bank.book(SAVE)
    fints.BANKS[0]["url"] = bank.url

    fake_comdirect = fakes.FakeComdirect("P_TAN")
    comdirect.requests.Session = lambda: fake_comdirect

    fake_enable = fakes.FakeEnable()

    def enable(method, url, json=None, **more):
        if url.endswith("/auth"):
            return fakes.Reply({"url": f"https://bank.example/login?state={json['state']}", "authorization_id": "x"})
        return fake_enable(method, url, json=json, **more)

    enablebanking.requests.request = enable
    (home / "key.pem").write_text(fakes.APP["private_key"])
    print(home / "key.pem", flush=True)
    uvicorn.run(app, port=8766, log_level="warning")
