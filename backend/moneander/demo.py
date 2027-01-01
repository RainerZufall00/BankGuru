"""Fills an empty installation with invented data to look around: python -m moneander.demo

Everything runs through the same steps as real bank data, so categories are really recognised.
"""

import random
from datetime import date, timedelta
from decimal import Decimal

from . import db, depots, security, tags
from .categorize import defaults, engine
from .depots import Trade
from .ingest import Booking, cents, ingest
from .spaces import give_everyone_one

USER, PASSWORD = "demo", "demo-passwort"
PARTNER = "mia"  # shares "Family"; the same password, to look at it from the other side
MONTHLY = [
    (1, -6300, "Deutschlandticket Abo", "DB Vertrieb GmbH"),
    (1, -7750, "Haftpflicht und Hausrat", "HUK-COBURG"),
    (2, -1499, "Abo", "Audible GmbH"),
    (4, -98000, "Miete Wohnung 12", "Hausverwaltung Klein"),
    (4, -9501, "Abschlag Strom", "Stadtwerke Musterstadt"),
    (7, -4499, "Festnetz und Internet", "Telekom Deutschland GmbH"),
    (7, -1999, "", "Netflix International B.V."),
    (15, -7140, "Berufsunfähigkeit", "Allianz Lebensversicherungs-AG"),
    (22, -1299, "Spotify Premium", "Spotify AB"),
]
OFTEN = [
    ("REWE.Markt.GmbH//BERLIN/DE", 2500, 6500, 5),
    ("EDEKA CENTER 8812//BERLIN/DE", 3000, 9500, 2),
    ("ALDI SAGT DANKE//BERLIN/DE", 1500, 4500, 2),
    ("DM-DROGERIE MARKT//BERLIN/DE", 900, 2600, 1),
    ("ARAL STATION 1234//BERLIN/DE", 5500, 9500, 1),
    ("TRATTORIA LUCIA//BERLIN/DE", 3500, 6800, 2),
    ("Cafe Morgenrot//BERLIN/DE", 600, 1800, 3),
    ("BUCHHANDLUNG SEITENWEISE", 1200, 4200, 1),
]
TRIP = [
    (8, -4260, "Osteria al Porto//VERONA/IT"),
    (9, -3100, "Funivia Malcesine//MALCESINE/IT"),
    (10, -1890, "Gelateria Centrale//GARDA/IT"),
    (11, -7650, "Osteria al Porto//VERONA/IT"),
    (12, -11800, "Noleggio Barche//GARDA/IT"),
    (14, -5480, "Mercato Coperto//VERONA/IT"),
]
YEARLY = "Kfz-Versicherung Jahresbeitrag"
LEFT_OPEN = "Mercato Coperto//VERONA/IT"


def fill(today: date | None = None) -> None:
    today = today or date.today()
    rnd = random.Random(7)
    conn = db.connect()
    with db.tx(conn):
        if conn.execute("SELECT 1 FROM users").fetchone():
            raise SystemExit("There is data already. The examples only go into an empty installation.")
        user = conn.execute(
            "INSERT INTO users (username, display_name, pw_hash, is_admin) VALUES (?, ?, ?, 1)",
            (USER, USER, security.hash_password(PASSWORD)),
        ).lastrowid
        partner = conn.execute(
            "INSERT INTO users (username, display_name, pw_hash) VALUES (?, ?, ?)",
            (PARTNER, PARTNER, security.hash_password(PASSWORD)),
        ).lastrowid
        spaces = {}
        for name, shared in (("Privat", 0), ("Family", 1)):
            spaces[name] = conn.execute(
                "INSERT INTO spaces (name, shared) VALUES (?, ?)", (name, shared)
            ).lastrowid
            conn.execute("INSERT INTO members VALUES (?, ?)", (spaces[name], user))
            defaults.create_for(conn, spaces[name])
        conn.execute("INSERT INTO members VALUES (?, ?)", (spaces["Family"], partner))
        give_everyone_one(conn)

        def account(space, name, kind, iban, start):
            new = conn.execute(
                "INSERT INTO accounts (space_id, name, kind, iban, in_stats) VALUES (?, ?, ?, ?, ?)",
                (spaces[space], name, kind, iban, int(kind != "depot")),
            ).lastrowid
            first = (today.replace(day=1) - timedelta(days=200)).replace(day=1)
            conn.execute(
                """INSERT INTO transactions (account_id, date, amount, payee, source, flow)
                   VALUES (?, ?, ?, 'Anfangsbestand', 'demo', 'opening')""",
                (new, str(first), start),
            )
            return new

        giro = account("Privat", "DKB", "giro", "DE02120300000000202051", 180000)
        save = account("Privat", "Tagesgeld", "savings", "DE02500105170137075030", 520000)
        depot = account("Privat", "Trade Republic", "depot", None, 0)
        house = account("Family", "Haushaltskonto", "giro", "DE88100900001234567892", 60000)

        months, first = [], today.replace(day=1)
        for _ in range(7):
            months.append(first)
            first = (first - timedelta(days=1)).replace(day=1)
        for start in reversed(months):
            own, saved, shared = [], [], []

            def on(day, start=start):
                return str(start.replace(day=day))

            def ago(days):
                return str(today - timedelta(days=days))

            own.append(Booking(on(1), 342000, "Nordlicht GmbH", "LOHN/GEHALT"))
            for day, amount, purpose, payee in MONTHLY:
                own.append(Booking(on(day), amount, payee, purpose, booking_text="Lastschrift"))
            for payee, low, high, times in OFTEN:
                for _ in range(times):
                    amount = -rnd.randint(low, high)
                    own.append(Booking(on(rnd.randint(2, 28)), amount, payee, "VISA Debitkartenumsatz"))
            own.append(Booking(on(3), -40000, "Demo", "Sparen", "DE02500105170137075030"))
            saved.append(Booking(on(3), 40000, "Demo", "Sparen", "DE02120300000000202051"))
            own.append(Booking(on(5), -60000, "Haushaltskonto", "Haushaltsgeld", "DE88100900001234567892"))
            shared.append(Booking(on(5), 60000, "Demo", "Haushaltsgeld", "DE02120300000000202051"))
            shared.append(Booking(on(9), -rnd.randint(9000, 16000), "KAUFLAND//BERLIN/DE", "Kartenzahlung"))
            shared.append(Booking(on(19), -rnd.randint(12000, 21000), "IKEA DEUTSCHLAND", "Kartenzahlung"))
            # Paid once a year; whether it counts in monthly parts is asked on the contracts page.
            if start == months[2]:
                own.append(Booking(on(6), -58800, "HUK-COBURG", YEARLY, booking_text="Lastschrift"))
            # Reserves: far more than a month leaves over, so they do not count as saved in it.
            if start == months[0]:
                own.append(Booking(on(12), -150000, "Demo", "Rücklagen", "DE02500105170137075030"))
                saved.append(Booking(on(12), 150000, "Demo", "Rücklagen", "DE02120300000000202051"))
            # A holiday last month; the train was paid long before.
            if start == months[3]:
                own.append(Booking(on(16), -23980, "DB Vertrieb GmbH", "Fahrkarte Berlin Verona"))
            if start == months[1]:
                own += [Booking(on(day), amount, payee, "VISA Debitkartenumsatz") for day, amount, payee in TRIP]
                shared.append(Booking(on(8), -64000, "Residence Lago", "Ferienwohnung 8.-15."))
            if start == months[2]:
                shared.append(Booking(on(12), -16000, "Residence Lago", "Anzahlung Ferienwohnung"))
            # Always shortly before today, so that there is something to sort on the first of a month, too.
            if start == months[0]:
                own += [
                    Booking(ago(10), -23900, "Spielwaren Kaiser", "Geschenke"),
                    Booking(ago(4), -14900, "Zalando SE", "Bestellung"),
                    Booking(ago(3), 8640, "Krankenkasse", "Erstattung Zahnreinigung"),
                    Booking(ago(3), -3140, "SUMUP *MARKTSTAND//BERLIN/DE", "Kartenzahlung"),
                    Booking(
                        ago(1), -3490, "PayPal Europe S.a.r.l. et Cie S.C.A", "Ihr Einkauf bei Wollwerk, Danke"
                    ),
                ]
            for account_id, bookings in ((giro, own), (save, saved), (house, shared)):
                ingest(conn, account_id, [b for b in bookings if b.date <= str(today)], "demo")
            # The demo person has sorted the older months already.
            chosen = {
                "Cafe Morgenrot": "dining",
                "Trattoria Lucia": "dining",
                "Buchhandlung Seitenweise": "leisure",
            }
            for payee, key in chosen.items() if start != months[0] else ():
                conn.execute(
                    """UPDATE transactions SET cat_source = 'manual', cat_reason = 'Von dir eingeordnet',
                         category_id = (SELECT id FROM categories WHERE space_id = ? AND key = ?)
                       WHERE account_id = ? AND payee = ? COLLATE NOCASE AND cat_source IS NOT 'manual'""",
                    (spaces["Privat"], key, giro, payee),
                )
        trades = []
        for n, start in enumerate(reversed(months)):
            for isin, name, shares, price in (
                ("IE00B4L5Y983", "MSCI World ETF", "3.5", 94 + n * 1.7 - (n == 4) * 6),
                ("DE0007164600", "SAP SE", "1", 210 + n * 4),
            ):
                price = Decimal(str(round(price, 2)))
                trades.append(
                    Trade(
                        f"{isin}{n}",
                        str(start),
                        isin,
                        name,
                        Decimal(shares),
                        price,
                        -cents(price * Decimal(shares)),
                    )
                )
        depots.store(conn, depot, trades, None)
        depots.rebuild(conn, depot)
        conn.execute("UPDATE spaces SET month_limit = 60000 WHERE id = ?", (spaces["Family"],))
        for space, key, limit in (
            ("Privat", "groceries", 45000),
            ("Privat", "dining", 12000),
            ("Family", "home", 15000),
        ):
            conn.execute(
                "UPDATE categories SET month_limit = ? WHERE space_id = ? AND key = ?", (limit, spaces[space], key)
            )
        # Paid with the private card, but meant for the family.
        conn.execute(
            """INSERT INTO shares SELECT t.id, c.space_id, c.id, ?, 0 FROM transactions t, categories c
               WHERE t.payee LIKE 'Spielwaren%' AND c.space_id = ? AND c.key = 'gifts'""",
            (user, spaces["Family"]),
        )
        conn.execute(
            """INSERT INTO contract_choices (transaction_id, name, months, term_until, renews, notice, notice_unit)
               SELECT id, 'Autoversicherung', 12, ?, 12, 1, 'months' FROM transactions WHERE purpose = ?""",
            (str(today + timedelta(days=50)), YEARLY),  # so that it has to be cancelled soon
        )
        for space in spaces.values():
            engine.recategorize_open(conn, space)
        _trip(conn, user, spaces["Privat"], spaces["Family"], months[1])
    conn.close()


def _trip(conn, user: int, private: int, family: int, month: date) -> None:
    tag = conn.execute(
        "INSERT INTO tags (space_id, name, separate, start, end) VALUES (?, 'Urlaub Gardasee', 1, ?, ?)",
        (family, str(month.replace(day=8)), str(month.replace(day=15))),
    ).lastrowid
    trip = conn.execute("SELECT * FROM tags WHERE id = ?", (tag,)).fetchone()
    names = ["Residence Lago", *{payee for _, _, payee in TRIP}]
    rows = conn.execute(
        f"""SELECT t.*, a.space_id FROM transactions t JOIN accounts a ON a.id = t.account_id
            WHERE t.raw_payee IN ({db.placeholders(names)}) AND t.purpose NOT LIKE 'Anzahlung%'
               OR t.purpose LIKE 'Fahrkarte%'""",
        names,
    ).fetchall()
    for t in rows:
        key = "dining" if any(w in t["raw_payee"] for w in ("Osteria", "Gelateria")) else "travel"
        category = conn.execute(
            "SELECT id FROM categories WHERE space_id = ? AND key = ?", (t["space_id"], key)
        ).fetchone()["id"]
        conn.execute(
            "UPDATE transactions SET category_id = ?, cat_source = 'manual', cat_reason = 'Von dir eingeordnet' WHERE id = ?",
            (category, t["id"]),
        )
        if t["raw_payee"] != LEFT_OPEN:  # one stays as a suggestion
            tags.add(conn, trip, dict(t) | {"category_id": category}, user)
    # What was bought at home by the others does not belong to it.
    home, _ = tags.suggested(conn, trip, [private, family])
    conn.execute(
        f"""INSERT INTO tagged SELECT id, ?, 1 FROM transactions
            WHERE id IN ({db.placeholders(home)}) AND raw_payee != ?""",
        (tag, *home, LEFT_OPEN),
    )


if __name__ == "__main__":
    db.init()
    fill()
    print("Done. Sign in as demo with the password demo-passwort.")  # no secret, it is in the README too
