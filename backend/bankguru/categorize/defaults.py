"""Categories a new space starts with, and the names under which other apps know them."""

from .text import normalize

# key, name, kind, other names (normalised)
DEFAULTS = [
    ("salary", "Gehalt", "income", "lohn salary income einkommen gehaelter"),
    ("child_benefit", "Kindergeld & Elterngeld", "income", "kindergeld elterngeld"),
    ("interest", "Zinsen & Dividenden", "income", "zinsen dividenden interest"),
    ("refund", "Erstattungen", "income", "erstattung refunds"),
    ("other_income", "Sonstige Einnahmen", "income", ""),
    ("housing", "Miete & Wohnen", "expense", "miete wohnen rent housing wohnung"),
    ("energy", "Strom, Gas & Wasser", "expense", "strom energie utilities nebenkosten"),
    ("groceries", "Lebensmittel", "expense", "groceries supermarkt einkauf food einkaeufe"),
    ("dining", "Restaurant & Lieferdienst", "expense", "restaurant restaurants essengehen dining gastronomie"),
    ("drugstore", "Drogerie", "expense", "koerperpflege pflege drogerieartikel"),
    ("mobility", "Auto & Tanken", "expense", "auto tanken kfz car benzin"),
    ("transit", "Bahn & ÖPNV", "expense", "oepnv bahn transport mobilitaet"),
    ("telecom", "Internet & Handy", "expense", "internet handy telefon mobilfunk"),
    ("insurance", "Versicherungen", "expense", "versicherung insurance"),
    ("health", "Gesundheit", "expense", "health arzt apotheke"),
    ("subscriptions", "Abos & Streaming", "expense", "abos streaming subscriptions abonnements"),
    ("shopping", "Shopping", "expense", "einkaufen onlineshopping"),
    ("clothing", "Kleidung", "expense", "clothing mode klamotten"),
    ("home", "Haushalt & Möbel", "expense", "haushalt moebel haus einrichtung"),
    ("leisure", "Freizeit & Sport", "expense", "freizeit sport hobby entertainment unterhaltung hobbys"),
    ("travel", "Urlaub & Reisen", "expense", "urlaub reisen travel reise vacation"),
    ("kids", "Kinder", "expense", "kind kids"),
    ("pets", "Haustiere", "expense", "haustier hund katze pets"),
    ("gifts", "Geschenke & Spenden", "expense", "geschenke spenden gifts"),
    ("education", "Bildung", "expense", "weiterbildung education"),
    ("cash", "Bargeld", "expense", "cash"),
    ("fees", "Gebühren & Steuern", "expense", "gebuehren steuern bank steuer"),
    ("loans", "Kredite", "expense", "kredit loan"),
    ("other", "Sonstiges", "expense", "general allgemein misc diverses"),
    ("saving", "Sparen & Anlegen", "saving", "sparen savings investments sparplan etf anlage"),
]


def guess_key(name: str, kind: str) -> str | None:
    """Which default category a category from another app corresponds to."""
    wanted = normalize(name)
    joined = wanted.replace(" ", "")
    for key, default, default_kind, others in DEFAULTS:
        same_kind = default_kind == kind or (kind == "expense" and default_kind == "saving")
        if same_kind and (wanted == normalize(default) or joined in others.split()):
            return key
    return None


def create_for(conn, space_id: int) -> None:
    conn.executemany(
        "INSERT INTO categories (space_id, key, name, kind, sort) VALUES (?, ?, ?, ?, ?)",
        [(space_id, key, name, kind, i) for i, (key, name, kind, _) in enumerate(DEFAULTS)],
    )
