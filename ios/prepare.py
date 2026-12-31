"""Adds a comdirect login to "e2e/server.py --demo" and fetches once, so that the app finds a bank to fetch from."""

import json
import time
import urllib.request

BASE = "http://127.0.0.1:8766/api/"
cookie = ""


def call(method, path, body=None):
    global cookie
    head = {"X-Requested-With": "moneander", "Content-Type": "application/json", "Cookie": cookie}
    request = urllib.request.Request(BASE + path, json.dumps(body).encode() if body else None, head, method=method)
    with urllib.request.urlopen(request, timeout=10) as answer:
        cookie = (answer.headers["Set-Cookie"] or cookie).split(";")[0]
        return json.load(answer)


call("POST", "login", {"username": "demo", "password": "demo-passwort"})
space = call("GET", "me")["spaces"][0]["id"]
bank = {"provider": "comdirect", "name": "comdirect", "login": "12345678", "pin": "123456", "save_pin": True}
call("POST", "connections", bank | {"client_id": "id", "client_secret": "geheim"})
job = call("POST", f"connections/{call('GET', 'connections')[0]['id']}/sync")
for _ in range(100):
    if job["state"] in ("done", "error"):
        break
    if prompt := job["prompt"]:
        if prompt["kind"] == "accounts":
            value = {a["external_id"]: {"action": "create", "space_id": space, "name": a["name"]} for a in prompt["accounts"]}
        else:
            value = "654321"
        call("POST", f"jobs/{job['id']}/answer", {"prompt_id": prompt["id"], "value": value})
    time.sleep(0.2)
    job = call("GET", f"jobs/{job['id']}")
print(job["state"], job["message"], job["result"])
assert job["state"] == "done"
