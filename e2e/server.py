"""Moneander on http://127.0.0.1:8766 with an empty database and simulated banks, for e2e/run.cjs.
It is always 28 December 2026 there, so that the days of the invented bookings always fit.

With --demo it holds the demo data and a comdirect login instead, for the tests of the iOS app."""

import json
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

root = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(root / "backend"), str(root / "backend" / "tests")]

import time_machine

if "--demo" not in sys.argv:  # before the simulated banks are loaded, because they take their days from today
    time_machine.travel("2026-12-28T12:00:00Z").start()

import pytr.api
import requests
import test_banks as fakes
import test_oidc
import test_traderepublic
import uvicorn
from fakefints import GIRO, SAVE, FakeBank
from moneander import db, demo, oidc
from moneander.app import app
from moneander.banking import comdirect, enablebanking, fints
from moneander.config import settings

if __name__ == "__main__":
    home = Path(tempfile.mkdtemp(prefix="moneander-e2e-"))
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
        bank.book(
            GIRO,
            (f"{date.today() - timedelta(days=days):%y%m%d}", amount, payee, purpose),
        )
    bank.book(SAVE)
    fints.BANKS[0]["url"] = bank.url

    fake_comdirect = fakes.FakeComdirect("P_TAN")
    comdirect.requests = SimpleNamespace(
        **vars(requests) | {"Session": lambda: fake_comdirect}
    )

    fake_enable = fakes.FakeEnable()

    def enable(method, url, json=None, **more):
        if url.endswith("/auth"):
            return fakes.Reply(
                {
                    "url": f"https://bank.example/login?state={json['state']}",
                    "authorization_id": "x",
                }
            )
        return fake_enable(method, url, json=json, **more)

    enablebanking.requests.request = enable
    settings.oidc_issuer, settings.oidc_client_id, settings.oidc_client_secret = (
        test_oidc.ISSUER,
        "moneander",
        "geheim",
    )
    settings.oidc_name, settings.public_url = "Heim-Login", "http://127.0.0.1:8766"
    provider = test_oidc.Provider("http://127.0.0.1:8766")

    def sso(method, url, **more):
        if (
            method == "POST"
        ):  # the browser's request to the provider travels in the code, see run.cjs
            provider.codes[more["data"]["code"]] = json.loads(more["data"]["code"])
        return provider(method, url, **more)

    trade = test_traderepublic.FakeTrade()
    real = requests.Session.request
    requests.Session.request = lambda session, method, url, **more: (
        trade.request if url.startswith(test_traderepublic.HOST) else real
    )(session, method, url, **more)
    pytr.api.websockets.connect = trade.connect

    oidc.requests = SimpleNamespace(request=sso, RequestException=OSError)

    (home / "key.pem").write_text(fakes.APP["private_key"])
    print(home / "key.pem", flush=True)
    if "--demo" in sys.argv:
        db.init()
        demo.fill()
    uvicorn.run(app, port=8766, log_level="warning")
