"""Categories a new space starts with, and the names under which other apps know them."""

from .. import texts
from .text import normalize

# key, name in German and English, kind, other names (normalised)
DEFAULTS = [
    ("salary", "Gehalt", "Salary", "income", "lohn salary income einkommen gehaelter"),
    ("child_benefit", "Kindergeld & Elterngeld", "Child & parental benefit", "income", "kindergeld elterngeld"),
    ("interest", "Zinsen & Dividenden", "Interest & dividends", "income", "zinsen dividenden interest"),
    ("refund", "Erstattungen", "Refunds", "income", "erstattung refunds"),
    ("side_income", "Nebeneinkünfte", "Side income", "income", "nebenjob honorar freelance"),
    ("pension", "Rente & Sozialleistungen", "Pension & benefits", "income", "rente pension sozialleistungen"),
    ("tax_refund", "Steuererstattung", "Tax refund", "income", "steuerrueckzahlung"),
    ("rental_income", "Mieteinnahmen", "Rental income", "income", ""),
    ("sales", "Verkäufe", "Sales", "income", "verkauf kleinanzeigen"),
    ("money_gifts", "Geldgeschenke", "Money gifts", "income", "geschenke gifts"),
    ("friends", "Von Familie & Freunden", "From family & friends", "income", "familie freunde"),
    ("other_income", "Sonstige Einnahmen", "Other income", "income", ""),
    ("housing", "Miete & Wohnen", "Rent & housing", "expense", "miete wohnen rent housing wohnung"),
    (
        "energy",
        "Strom, Gas & Wasser",
        "Electricity, gas & water",
        "expense",
        "strom energie utilities nebenkosten",
    ),
    ("groceries", "Lebensmittel", "Groceries", "expense", "groceries supermarkt einkauf food einkaeufe"),
    (
        "dining",
        "Restaurant & Lieferdienst",
        "Restaurants & delivery",
        "expense",
        "restaurant restaurants essengehen dining gastronomie",
    ),
    ("drugstore", "Drogerie", "Drugstore", "expense", "koerperpflege pflege drogerieartikel"),
    ("mobility", "Auto & Tanken", "Car & fuel", "expense", "auto tanken kfz car benzin"),
    ("transit", "Bahn & ÖPNV", "Train & public transport", "expense", "oepnv bahn transport mobilitaet"),
    ("telecom", "Internet & Handy", "Internet & phone", "expense", "internet handy telefon mobilfunk"),
    ("insurance", "Versicherungen", "Insurance", "expense", "versicherung insurance"),
    ("health", "Gesundheit", "Health", "expense", "health arzt apotheke"),
    (
        "subscriptions",
        "Abos & Streaming",
        "Subscriptions & streaming",
        "expense",
        "abos streaming subscriptions abonnements",
    ),
    ("shopping", "Shopping", "Shopping", "expense", "einkaufen onlineshopping"),
    ("clothing", "Kleidung", "Clothing", "expense", "clothing mode klamotten"),
    ("home", "Haushalt & Möbel", "Household & furniture", "expense", "haushalt moebel haus einrichtung"),
    (
        "leisure",
        "Freizeit & Sport",
        "Leisure & sports",
        "expense",
        "freizeit sport hobby entertainment unterhaltung hobbys",
    ),
    ("travel", "Urlaub & Reisen", "Holidays & travel", "expense", "urlaub reisen travel reise vacation"),
    ("kids", "Kinder", "Children", "expense", "kind kids"),
    ("pets", "Haustiere", "Pets", "expense", "haustier hund katze pets"),
    ("gifts", "Geschenke & Spenden", "Gifts & donations", "expense", "geschenke spenden gifts"),
    ("education", "Bildung", "Education", "expense", "weiterbildung education"),
    ("cash", "Bargeld", "Cash", "expense", "cash"),
    ("fees", "Gebühren & Steuern", "Fees & taxes", "expense", "gebuehren steuern bank steuer"),
    ("loans", "Kredite", "Loans", "expense", "kredit loan"),
    ("other", "Sonstiges", "Other", "expense", "general allgemein misc diverses"),
    (
        "saving",
        "Sparen & Anlegen",
        "Saving & investing",
        "saving",
        "sparen savings investments sparplan etf anlage",
    ),
]

_ENGLISH = {(key, german): english for key, german, english, _, _ in DEFAULTS}


def shown_name(key: str | None, name: str | None) -> str | None:
    """A default category follows the language until someone gives it a name of their own.

    In SQL this is shown_name(c.key, c.name).
    """
    return name if texts.language() == "de" else _ENGLISH.get((key, name), name)


def guess_key(name: str, kind: str) -> str | None:
    """Which default category a category from another app corresponds to."""
    wanted = normalize(name)
    joined = wanted.replace(" ", "")
    for key, german, english, default_kind, others in DEFAULTS:
        same_kind = default_kind == kind or (kind == "expense" and default_kind == "saving")
        if same_kind and (wanted in (normalize(german), normalize(english)) or joined in others.split()):
            return key
    return None


def create_for(conn, space_id: int) -> None:
    conn.executemany(
        "INSERT INTO categories (space_id, key, name, kind, sort) VALUES (?, ?, ?, ?, ?)",
        [(space_id, key, name, kind, i) for i, (key, name, _, kind, _) in enumerate(DEFAULTS)],
    )
