"""Runs bank fetches in the background and lets them talk to the user.

A fetch is a job: a thread that may stop and ask (PIN, TAN, approval on the phone, which account is
which). Jobs live in memory only, so the server must run as a single process.
"""

import json
import logging
import threading
import time
import uuid
from contextlib import closing, contextmanager
from datetime import UTC, date, datetime, timedelta

from .. import autobackup, depots, security, spaces
from ..db import connect, tx
from ..ingest import ingest, set_balance
from ..texts import tr
from .base import BankAccount, BankError, Cancelled, NeedsUser, Provider
from .comdirect import Comdirect
from .enablebanking import EnableBanking
from .fints import Fints
from .traderepublic import TradeRepublic

log = logging.getLogger("moneander.sync")

PROVIDERS: dict[str, type[Provider]] = {
    "fints": Fints,
    "comdirect": Comdirect,
    "enablebanking": EnableBanking,
    "traderepublic": TradeRepublic,
}
ANSWER_SECONDS = 300
AUTO_EVERY = timedelta(hours=8)  # banks allow about four unattended fetches a day
EXPIRING_DAYS = 14  # before the end of a permission the user hears about it
FORGOTTEN_DAYS = 14  # so long without a fetch where only the user can start one
FIRST_FETCH_DAYS = 89  # beyond 90 days banks usually want an extra approval
OVERLAP_DAYS = 10


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Job:
    def __init__(self, connection_id: int, user_id: int, interactive: bool):
        self.id = uuid.uuid4().hex
        self.connection_id, self.user_id, self.interactive = connection_id, user_id, interactive
        self.state = "running"  # running | waiting | done | error
        self.message = "Abruf startet"
        self.prompt: dict | None = None
        self.notes: list[str] = []
        self.result: dict = {}
        self.approvals = 0
        self.pin: str | None = None
        self.finished_at: float | None = None
        self.save_state = lambda: None
        self._answer = None
        self._event = threading.Event()
        self._cancelled = False
        self._lock = threading.Lock()

    def view(self) -> dict:
        prompt = self.prompt and self.prompt | {"text": tr(self.prompt["text"])}
        if prompt and prompt.get("options"):
            prompt["options"] = [o | {"label": tr(o["label"])} for o in prompt["options"]]
        return {
            "id": self.id,
            "connection_id": self.connection_id,
            "state": self.state,
            "message": tr(self.message),
            "prompt": prompt,
            "notes": [tr(n) for n in self.notes],
            "result": self.result,
        }

    # --- called by the thread ---------------------------------------------------------------

    def status(self, text: str) -> None:
        self._check()
        self.message = text

    def note(self, text: str) -> None:
        if text not in self.notes:
            self.notes.append(text)

    def _check(self) -> None:
        if self._cancelled:
            raise Cancelled

    def ask(self, prompt: dict):
        """Shows prompt and waits for the answer. prompt['kind']: pin, tan, text, choose, accounts."""
        if not self.interactive:
            raise NeedsUser
        self.approvals += prompt["kind"] == "tan"
        with self._lock:
            self._event.clear()
            self.prompt = prompt | {"id": uuid.uuid4().hex}
            self.state = "waiting"
        answered = self._event.wait(ANSWER_SECONDS)
        with self._lock:
            self.prompt, self.state = None, "running"
        self._check()
        if not answered:
            raise BankError("Es kam keine Antwort. Bitte starte den Abruf noch einmal.")
        return self._answer

    def approval(self, text: str, approved, first_wait: float = 2, wait: float = 2) -> None:
        """Waits until the user has approved in the bank's app. approved() asks the bank."""
        self.approvals += 1
        if not self.interactive:
            raise NeedsUser
        with self._lock:
            # An earlier answer leaves the event set; without this the bank would be asked nonstop.
            if not self._cancelled:
                self._event.clear()
            self.prompt, self.state = {"kind": "approve", "text": text, "id": uuid.uuid4().hex}, "waiting"
        try:
            end = time.monotonic() + ANSWER_SECONDS
            pause = first_wait
            while time.monotonic() < end:
                self._event.wait(pause)  # only set when cancelled
                self._check()
                if approved():
                    return
                pause = wait
            raise BankError("Die Freigabe kam nicht rechtzeitig. Bitte starte den Abruf noch einmal.")
        finally:
            self.prompt, self.state = None, "running"

    # --- called by the web server -----------------------------------------------------------

    def answer(self, prompt_id: str, value) -> bool:
        with self._lock:
            if not self.prompt or self.prompt["id"] != prompt_id or self.prompt["kind"] == "approve":
                return False
            self._answer = value
            self._event.set()
            return True

    def cancel(self) -> None:
        with self._lock:
            self._cancelled = True
            self._event.set()


_jobs: dict[str, Job] = {}
_jobs_lock = threading.Lock()


def get_job(job_id: str) -> Job | None:
    return _jobs.get(job_id)


def running_job(connection_id: int) -> Job | None:
    return next((j for j in _jobs.values() if j.connection_id == connection_id and j.finished_at is None), None)


@contextmanager
def paused():
    """No fetch runs or starts meanwhile, for exchanging the database."""
    with _jobs_lock:
        if any(j.finished_at is None for j in _jobs.values()):
            raise BankError("Gerade läuft ein Bankabruf. Warte, bis er fertig ist, oder brich ihn ab.")
        yield
        _jobs.clear()


def start(connection_id: int, user_id: int, interactive: bool = True, pin: str | None = None) -> Job:
    """Starts a fetch, or returns the one that is already running for this connection.

    pin: just typed in by the user, for this fetch only.
    """
    with _jobs_lock:
        for old in [j for j in _jobs.values() if j.finished_at and time.monotonic() - j.finished_at > 3600]:
            del _jobs[old.id]
        if job := running_job(connection_id):
            return job
        job = Job(connection_id, user_id, interactive)
        job.pin = pin
        _jobs[job.id] = job
    threading.Thread(target=_run, args=(job,), name=f"sync-{connection_id}", daemon=True).start()
    return job


def _run(job: Job) -> None:
    """However it ends, the job is over afterwards; else no other fetch could ever start."""
    error = "Unerwarteter Fehler beim Abruf."
    try:
        with closing(connect()) as conn:
            error = _attempt(conn, job)
            if error:
                conn.execute("UPDATE connections SET last_error = ? WHERE id = ?", (error, job.connection_id))
    except Exception as e:  # noqa: BLE001
        log.error("sync failed: %s at %s", type(e).__name__, _where(e))
    finally:
        job.message = error or "Fertig"
        job.prompt = job.pin = job._answer = None
        job.state = "error" if error else "done"
        job.finished_at = time.monotonic()


def _attempt(conn, job: Job) -> str | None:
    """Fetches, and returns what the user has to know when it did not work."""
    error = None
    try:
        conn.execute("UPDATE connections SET last_try = ? WHERE id = ?", (now(), job.connection_id))
        _sync(conn, job)
        conn.execute(
            """UPDATE connections SET last_sync = ?, last_error = NULL, needs_approval = ?,
               auto = CASE WHEN ? THEN 0 ELSE auto END WHERE id = ?""",
            (now(), int(job.approvals > 0), int(job.approvals > 0), job.connection_id),
        )
    except Cancelled:
        error = "Der Abruf wurde abgebrochen."
    except NeedsUser:
        # The bank wants an approval after all: from now on only when the user asks for it.
        error = "Deine Bank verlangt eine Freigabe. Bitte starte den Abruf selbst."
        conn.execute("UPDATE connections SET auto = 0, needs_approval = 1 WHERE id = ?", (job.connection_id,))
    except BankError as e:
        error = str(e)
        if e.forget_pin:
            _forget_pin(conn, job.connection_id)
    except ValueError as e:  # wrong key for stored logins
        error = str(e) if "Schlüssel" in str(e) else "Die Antwort der Bank ist nicht lesbar."
        log.warning("sync failed: %s", type(e).__name__)
    except Exception as e:  # noqa: BLE001
        # Never log the message: it may contain account data.
        log.error("sync failed: %s at %s", type(e).__name__, _where(e))
        error = f"Unerwarteter Fehler beim Abruf ({type(e).__name__})."
    return error


def _where(error: BaseException) -> str:
    trace = error.__traceback__
    while trace and trace.tb_next:
        trace = trace.tb_next
    return f"{trace.tb_frame.f_code.co_filename}:{trace.tb_lineno}" if trace else "?"


def _forget_pin(conn, connection_id: int) -> None:
    row = conn.execute("SELECT secrets FROM connections WHERE id = ?", (connection_id,)).fetchone()
    secrets = security.decrypt(row["secrets"]) or {}
    if secrets.pop("pin", None):
        conn.execute(
            "UPDATE connections SET secrets = ?, auto = 0 WHERE id = ?", (security.encrypt(secrets), connection_id)
        )


def _sync(conn, job: Job) -> None:
    row = conn.execute("SELECT * FROM connections WHERE id = ?", (job.connection_id,)).fetchone()
    secrets = security.decrypt(row["secrets"]) or {}
    state = security.decrypt(row["state"]) or {}
    if row["provider"] == "enablebanking":
        if row["valid_until"] and row["valid_until"][:10] < str(date.today()):
            raise BankError("Die Erlaubnis bei der Bank ist abgelaufen. Bitte verbinde das Konto neu.")
        secrets = user_secret(conn, row["user_id"], "enablebanking")
        if not secrets or not state.get("accounts"):
            raise BankError("Dieses Konto ist noch nicht mit Enable Banking verbunden.")
    elif job.pin:
        secrets["pin"] = job.pin
    # Trade Republic asks by itself, because a login that still holds needs no PIN.
    elif not secrets.get("pin") and row["provider"] != "traderepublic":
        secrets["pin"] = job.ask({"kind": "pin", "text": f"Bitte gib die PIN für „{row['name']}“ ein."})

    def save_state():
        conn.execute("UPDATE connections SET state = ? WHERE id = ?", (security.encrypt(state), row["id"]))

    product_id = conn.execute("SELECT value FROM settings WHERE key = 'fints_product_id'").fetchone()
    config = json.loads(row["config"]) | {"product_id": product_id["value"] if product_id else ""}
    job.save_state = save_state
    summary = {"new": 0, "known": 0, "unsure": 0, "depots": 0, "accounts": [], "spaces": []}
    try:
        with PROVIDERS[row["provider"]](config, secrets, state, job) as bank:
            job.status("Lese die Konten")
            accounts = bank.accounts()
            links = _link_accounts(conn, job, row, accounts)
            for account in accounts:
                account_id = links.get(account.external_id)
                if account_id is None:
                    continue
                job.status(f"Hole Umsätze: {account.name}")
                since = _since(conn, account_id, row["id"])
                fetched = bank.fetch(account, since)
                fresh = [b for b in fetched.bookings if b.date >= since]
                with tx(conn):
                    result = ingest(conn, account_id, fresh, fetched.source)
                    if fetched.balance is not None:
                        set_balance(conn, account_id, fetched.balance, fetched.balance_at)
                    if fetched.holdings is not None:
                        depots.set_holdings(conn, account_id, fetched.holdings)
                summary["depots"] += fetched.holdings is not None
                summary["new"] += len(result.new)
                summary["known"] += result.known
                summary["unsure"] += result.unsure
                summary["accounts"].append(account.name)
                home = conn.execute("SELECT space_id FROM accounts WHERE id = ?", (account_id,)).fetchone()[
                    "space_id"
                ]
                if home not in summary["spaces"]:
                    summary["spaces"].append(home)
    finally:
        save_state()
    job.result = summary


def user_secret(conn, user_id: int, key: str):
    row = conn.execute("SELECT value FROM user_secrets WHERE user_id = ? AND key = ?", (user_id, key)).fetchone()
    return security.decrypt(row["value"]) if row else None


def _since(conn, account_id: int, connection_id: int) -> str:
    """Some days of overlap, because banks add late bookings with an earlier day."""
    row = conn.execute(
        """SELECT a.sync_from, c.last_sync,
             (SELECT max(date) FROM transactions t JOIN tx_keys k ON k.transaction_id = t.id
              WHERE t.account_id = a.id AND k.source = c.provider) AS newest
           FROM accounts a, connections c WHERE a.id = ? AND c.id = ?""",
        (account_id, connection_id),
    ).fetchone()
    earliest = str(date.today() - timedelta(days=FIRST_FETCH_DAYS))
    if row["newest"] and row["last_sync"]:
        start = min(row["newest"], row["last_sync"][:10])
        start = str(date.fromisoformat(start) - timedelta(days=OVERLAP_DAYS))
    else:
        start = earliest
    return max(start, row["sync_from"] or start)


def _same(account: BankAccount, known) -> bool:
    if account.iban:
        return known["iban"] == account.iban
    # A depot has no IBAN. One that was filled from files so far usually carries the broker's name.
    return account.kind == known["kind"] == "depot" and account.name.lower() in known["name"].lower()


def _link_accounts(conn, job: Job, row, accounts: list[BankAccount]) -> dict[str, int | None]:
    """Which bank account belongs to which account; asks the user about new ones."""
    known = {
        r["external_id"]: r["account_id"]
        # An account in a space that the user has left since is no longer fed.
        for r in conn.execute(
            """SELECT b.external_id, a.id AS account_id FROM bank_accounts b LEFT JOIN accounts a
                 ON a.id = b.account_id AND a.space_id IN (SELECT space_id FROM members WHERE user_id = ?)
               WHERE b.connection_id = ?""",
            (row["user_id"], row["id"]),
        )
    }
    unknown = [a for a in accounts if a.external_id not in known]
    if not unknown:
        return known
    if not job.interactive:
        return known  # asked at the next fetch that the user starts
    # source: the connection that feeds the account so far. Choosing it here switches the source.
    usable = conn.execute(
        """SELECT a.id, a.name, a.iban, a.kind, s.name AS space, c.name AS source FROM accounts a
           JOIN members m ON m.space_id = a.space_id JOIN spaces s ON s.id = a.space_id
           LEFT JOIN bank_accounts b ON b.account_id = a.id LEFT JOIN connections c ON c.id = b.connection_id
           WHERE m.user_id = ? AND a.closed = 0 AND c.id IS NOT ?
           ORDER BY NOT EXISTS (SELECT 1 FROM trades t WHERE t.account_id = a.id), a.id""",
        (row["user_id"], row["id"]),
    ).fetchall()
    same = {a.external_id: next((u for u in usable if _same(a, u)), None) for a in unknown}

    def suggest(account: BankAccount) -> str:
        """Enable Banking is only added to fetch in the background, so there it takes the account over."""
        match = same[account.external_id]
        if not match:
            # An account from Actual or a file has no IBAN, so only the user knows whether it is this one.
            # "create" as the default would double everything in it.
            loose = (u for u in usable if not u["iban"] and not u["source"] and u["kind"] != "depot")
            return "ask" if account.kind != "depot" and any(loose) else "create"
        if account.kind == "depot" and not match["source"]:
            return "link"
        return "skip" if match["source"] and row["provider"] != "enablebanking" else "link"

    answer = job.ask(
        {
            "kind": "accounts",
            "text": "Diese Konten hat die Bank gemeldet. Wohin sollen sie?",
            "accounts": [
                {
                    "external_id": a.external_id,
                    "name": a.name,
                    "kind": a.kind,
                    "iban": a.iban,
                    "suggestion": suggest(a),
                    "match": same[a.external_id] and same[a.external_id]["id"],
                }
                for a in unknown
            ],
            "existing": [dict(u) for u in usable],
        }
    )
    mine = {
        r["space_id"] for r in conn.execute("SELECT space_id FROM members WHERE user_id = ?", (row["user_id"],))
    }
    allowed = {u["id"] for u in usable}
    with tx(conn):
        for a in unknown:
            choice = (answer or {}).get(a.external_id) or {}
            account_id = None
            if choice.get("action") == "link" and choice.get("account_id") in allowed:
                account_id = choice["account_id"]
                allowed.discard(account_id)
                conn.execute("UPDATE bank_accounts SET account_id = NULL WHERE account_id = ?", (account_id,))
                conn.execute("UPDATE accounts SET iban = coalesce(iban, ?) WHERE id = ?", (a.iban, account_id))
            elif choice.get("action") == "create" and (home := _home(conn, row["user_id"], choice, mine)):
                name = str(choice.get("name") or a.name).strip()[:80]
                account_id = conn.execute(
                    "INSERT INTO accounts (space_id, name, kind, iban, in_stats) VALUES (?, ?, ?, ?, ?)",
                    (home, name, a.kind, a.iban, int(a.kind != "depot")),
                ).lastrowid
            conn.execute(
                "INSERT INTO bank_accounts VALUES (?, ?, ?, ?, ?, ?)",
                (row["id"], a.external_id, a.name, a.iban, a.kind, account_id),
            )
            known[a.external_id] = account_id
    return known


def _home(conn, user_id: int, choice: dict, mine: set[int]) -> int | None:
    """The chosen space, or the one of the people that the user wants to share the account with."""
    if not isinstance(choice.get("people"), list):
        return choice.get("space_id") if choice.get("space_id") in mine else None
    known = {r["id"] for r in conn.execute("SELECT id FROM users")}
    wanted = {p for p in choice["people"] if isinstance(p, int)} | {user_id}
    if not wanted <= known:
        return None
    return spaces.of_people(conn, wanted, str(choice.get("space_name") or "").strip()[:60])


# --- automatic fetches ----------------------------------------------------------------------


def may_run_alone(conn, row) -> bool:
    """Never where a fetch would make the user's phone ask for an approval."""
    if row["provider"] == "traderepublic":  # as long as the login holds that the user has approved
        return (security.decrypt(row["state"]) or {}).get("until", 0) > time.time()
    if row["needs_approval"] != 0:
        return False
    if row["provider"] == "enablebanking":
        return True
    return row["provider"] == "fints" and bool((security.decrypt(row["secrets"]) or {}).get("pin"))


def run_due() -> list[Job]:
    conn = connect()
    try:
        limit = (datetime.now(UTC) - AUTO_EVERY).isoformat(timespec="seconds")
        rows = conn.execute(
            "SELECT * FROM connections WHERE (auto = 1 OR provider = 'traderepublic') AND (last_try IS NULL OR last_try < ?)",
            (limit,),
        ).fetchall()
        jobs = []
        for row in rows:
            try:
                if may_run_alone(conn, row):
                    jobs.append(start(row["id"], row["user_id"], interactive=False))
            except ValueError as e:
                conn.execute("UPDATE connections SET last_error = ? WHERE id = ?", (str(e), row["id"]))
        return jobs
    finally:
        conn.close()


def problems(conn, user_id: int) -> list[dict]:
    """What keeps bookings from coming in, before the user notices that weeks are missing.

    kind: expired | expiring | failing | forgotten; days: until it expires or since the last fetch.
    """
    result = []
    for r in conn.execute(
        """SELECT c.*, max(a.kind != 'depot') AS daily FROM connections c JOIN bank_accounts b ON b.connection_id = c.id
           JOIN accounts a ON a.id = b.account_id AND a.closed = 0 WHERE c.user_id = ? GROUP BY c.id ORDER BY c.id""",
        (user_id,),
    ):
        # created_at comes from SQLite, without a time zone
        since = datetime.fromisoformat(r["last_sync"] or r["created_at"] + "+00:00")
        days = (datetime.now(UTC) - since).days
        left = (date.fromisoformat(r["valid_until"][:10]) - date.today()).days if r["valid_until"] else None
        if left is not None and left < EXPIRING_DAYS:
            kind, days = ("expiring", left) if left >= 0 else ("expired", -left)
        elif r["auto"] and r["last_error"] and days >= 1:
            kind = "failing"
        elif not r["auto"] and r["daily"] and days >= FORGOTTEN_DAYS:
            kind = "forgotten"
        else:
            continue
        result.append({"id": r["id"], "name": r["name"], "kind": kind, "days": days})
    return result


class Scheduler:
    def __init__(self):
        self._stop = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._loop, name="scheduler", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.wait(300):
            for work in (run_due, autobackup.run_due):
                try:
                    work()
                except Exception as e:  # noqa: BLE001
                    log.error("scheduler: %s", type(e).__name__)
