"""Texts that people see, in German or English.

German texts stand in the code and in the database. What leaves the server goes through tr(), which
finds the English version here; {} stands for what a text contains. The language is that of the
request: ?lang=, else the browser's first language.
"""

import functools
import re
from contextlib import contextmanager
from contextvars import ContextVar

_language: ContextVar[str] = ContextVar("language", default="de")

ENGLISH = {
    # requests
    "Die Anfrage ist zu groß.": "The request is too large.",
    "Eine Zahl ist zu groß.": "A number is too large.",
    "Eine Angabe fehlt oder ist ungültig.": "Something is missing or not valid.",
    "Das gibt es nicht.": "This does not exist.",
    "Anfrage abgelehnt.": "Request refused.",
    "Das Passwort braucht mindestens 10 Zeichen.": "The password needs at least 10 characters.",
    "Die Oberfläche ist nicht gebaut (npm run build in frontend/).": "The interface has not been built (npm run build in frontend/).",
    "{} gibt es nicht.": "{} does not exist.",
    "Dieses Konto": "This account",
    "Diese Kategorie": "This category",
    "Diese Regel": "This rule",
    "Diesen Urlaub oder Tag": "This trip or tag",
    "Diesen Umsatz": "This transaction",
    "Diesen Bereich": "This space",
    "Diesen Bankzugang": "This bank connection",
    "Diesen Abruf": "This update",
    "Diesen Import": "This import",
    "Diese Sicherung": "This backup",
    "Bitte melde dich an.": "Please sign in.",
    "Das darf nur, wer Moneander verwaltet.": "Only those who manage Moneander may do this.",
    "Die Kategorie gehört zu einem anderen Bereich.": "The category belongs to another space.",
    # backup
    "Das ist keine Sicherung von Moneander.": "This is not a Moneander backup.",
    "Das Passwort stimmt nicht, oder die Datei ist beschädigt.": "The password is wrong, or the file is damaged.",
    "Die Sicherung ist unvollständig.": "The backup is incomplete.",
    "Die Datenbank in der Sicherung ist zu groß.": "The database in the backup is too large.",
    "Die Sicherung stammt von einer neueren Version. Aktualisiere zuerst Moneander.": "The backup comes from a newer version. Update Moneander first.",
    "Die Datenbank in der Sicherung ist beschädigt.": "The database in the backup is damaged.",
    "Die Datenbank auf dem Server ist beschädigt. Stelle eine frühere Sicherung wieder her.": "The database on the server is damaged. Restore an earlier backup.",
    "Die Sicherung ließ sich nicht schreiben. Ist genug Platz frei, und darf Moneander in den Ordner {} schreiben?": "The backup could not be written. Is there enough free space, and may Moneander write to the folder {}?",
    "Bitte leg das Passwort für die automatische Sicherung neu fest.": "Please set the password for the automatic backup again.",
    "In der Sicherung ist niemand, der Moneander verwaltet.": "Nobody in the backup manages Moneander.",
    # fetching from banks
    "Melde mich bei comdirect an": "Signing in at comdirect",
    "comdirect hat die Anmeldung abgelehnt. Bitte prüfe Zugangsnummer, PIN, Client-ID und Client-Secret, bevor du es noch einmal versuchst.": "comdirect refused the login. Please check the access number, PIN, client ID and client secret before you try again.",
    "comdirect antwortet mit einem Fehler ({}).": "comdirect answers with an error ({}).",
    "Bitte bestätige die Anmeldung in der photoTAN-App von comdirect.": "Please confirm the login in comdirect’s photoTAN app.",
    "Bitte scanne die Grafik und gib die TAN ein.": "Please scan the image and enter the TAN.",
    "Bitte gib die TAN aus der SMS ein.": "Please enter the TAN from the text message.",
    "Die letzten Freigaben blieben offen. Nach fünf offenen Freigaben sperrt comdirect den Zugang. Melde dich zuerst auf comdirect.de an und gib dort eine TAN ein.": "The last approvals were left open. After five open approvals comdirect blocks the access. First sign in on comdirect.de and enter a TAN there.",
    "Der Abruf wurde abgebrochen.": "The update was cancelled.",
    "comdirect ist gerade nicht erreichbar.": "comdirect cannot be reached right now.",
    "comdirect hat eine unerwartete Antwort geschickt.": "comdirect sent an unexpected answer.",
    "Erledigt, weiter": "Done, continue",
    "Abbrechen": "Cancel",
    "Die Erlaubnis bei der Bank ist abgelaufen. Bitte verbinde das Konto neu.": "The permission at the bank has expired. Please connect the account again.",
    "Für heute sind bei der Bank keine weiteren Abrufe erlaubt. Morgen geht es weiter.": "The bank allows no more updates today. It continues tomorrow.",
    "Der private Schlüssel ist nicht lesbar. Erwartet wird der Inhalt der .pem-Datei.": "The private key cannot be read. It should be the content of the .pem file.",
    "Enable Banking ist gerade nicht erreichbar.": "Enable Banking cannot be reached right now.",
    "Enable Banking meldet einen Fehler ({}). {}": "Enable Banking reports an error ({}). {}",
    "Enable Banking lehnt die Anfrage ab. Stimmen App-ID und Schlüssel? {}": "Enable Banking refuses the request. Are the App-ID and the key right? {}",
    "Volksbank / Raiffeisenbank (Variante 2)": "Volksbank / Raiffeisenbank (variant 2)",
    "Andere Bank": "Another bank",
    "Verbinde mit der Bank": "Connecting to the bank",
    "Für FinTS fehlt die Produkt-ID der Deutschen Kreditwirtschaft. Trage sie ein, wenn du unter „Konten“ eine Bank verbindest.": "FinTS needs the product ID from Deutsche Kreditwirtschaft. Enter it when you connect a bank under “Accounts”.",
    "Die FinTS-Adresse muss mit https:// beginnen.": "The FinTS address has to start with https://.",
    "Die Bank bietet kein TAN-Verfahren an, das Moneander kennt.": "The bank offers no TAN method that Moneander knows.",
    "Die Bank hat Anmeldename oder PIN abgelehnt. Bitte prüfe beides, bevor du es noch einmal versuchst: Nach mehreren falschen Versuchen sperrt die Bank den Zugang.": "The bank refused the login name or PIN. Please check both before you try again: after several wrong attempts the bank blocks the access.",
    "Die Bank hat den Zugang vorübergehend gesperrt. Entsperre ihn im Onlinebanking.": "The bank has blocked the access for now. Unblock it in online banking.",
    "Diesen Abruf bietet die Bank über FinTS nicht an.": "The bank does not offer this through FinTS.",
    "Die Bank ist gerade nicht erreichbar. Stimmt die FinTS-Adresse?": "The bank cannot be reached right now. Is the FinTS address right?",
    "Die Bank hat den Abruf abgebrochen.": "The bank cancelled the update.",
    "Die Bank hat den Abruf abgelehnt.": "The bank refused the update.",
    "Womit möchtest du bei der Bank freigeben?": "How would you like to approve at the bank?",
    "Dieses TAN-Verfahren gibt es bei der Bank nicht.": "The bank does not have this TAN method.",
    "Die Umsätze der Bank sind nicht lesbar.": "The transactions from the bank cannot be read.",
    "Die Depotliste der Bank ist nicht lesbar.": "The list of positions from the bank cannot be read.",
    "Bitte bestätige den Abruf in der App deiner Bank.": "Please confirm the update in your bank’s app.",
    "„{}“ gibt die Bank über FinTS nicht im üblichen Format heraus.": "The bank does not provide “{}” in the usual format through FinTS.",
    "Auf welchem Gerät möchtest du freigeben?": "On which device would you like to approve?",
    "Bitte gib die TAN ein.": "Please enter the TAN.",
    "Abruf startet": "Starting the update",
    "Fertig": "Done",
    "Deine Bank verlangt eine Freigabe. Bitte starte den Abruf selbst.": "Your bank asks for an approval. Please start the update yourself.",
    "Unerwarteter Fehler beim Abruf.": "Unexpected error during the update.",
    "Unerwarteter Fehler beim Abruf ({}).": "Unexpected error during the update ({}).",
    "Diese Konten hat die Bank gemeldet. Wohin sollen sie?": "The bank reported these accounts. Where should they go?",
    "Es kam keine Antwort. Bitte starte den Abruf noch einmal.": "There was no answer. Please start the update again.",
    "Die Freigabe kam nicht rechtzeitig. Bitte starte den Abruf noch einmal.": "The approval did not come in time. Please start the update again.",
    "Gerade läuft ein Bankabruf. Warte, bis er fertig ist, oder brich ihn ab.": "A bank update is running right now. Wait until it has finished, or cancel it.",
    "Die Antwort der Bank ist nicht lesbar.": "The bank’s answer cannot be read.",
    "Dieses Konto ist noch nicht mit Enable Banking verbunden.": "This account is not connected to Enable Banking yet.",
    "Lese die Konten": "Reading the accounts",
    "Hole Umsätze: {}": "Fetching transactions: {}",
    "Bitte gib die PIN für „{}“ ein.": "Please enter the PIN for “{}”.",
    "Trade Republic ist gerade nicht erreichbar. Bitte versuche es später noch einmal.": "Trade Republic cannot be reached right now. Please try again later.",
    "Trade Republic nimmt den inoffiziellen Zugang in dieser Version nicht mehr an. Abhilfe bringt meist ein Update von Moneander. Bis dahin hilft der Import einer CSV-Datei.": "Trade Republic no longer accepts the unofficial access in this version. A newer Moneander usually helps. Until then you can import a CSV file.",
    "Die Anmeldung wurde in der App abgelehnt.": "The login was refused in the app.",
    "Trade Republic kennt diese Anmeldung nicht mehr. Bitte starte den Abruf noch einmal.": "Trade Republic no longer knows this login. Please start the update again.",
    "Zu viele Versuche. Warte eine Weile, bevor du es noch einmal probierst.": "Too many attempts. Wait a while before you try again.",
    "Der Code stimmt nicht.": "The code is wrong.",
    "Der Code wurde schon benutzt. Warte auf den nächsten.": "The code has been used already. Wait for the next one.",
    "Trade Republic blockiert den inoffiziellen Zugang gerade. Bis dahin hilft der Import einer CSV-Datei.": "Trade Republic is blocking the unofficial access right now. Until this changes you can import a CSV file.",
    "Trade Republic hat die Anmeldung nicht angenommen.": "Trade Republic did not accept the login.",
    "Trade Republic hat die Anmeldung abgelehnt ({}).": "Trade Republic refused the login ({}).",
    "Melde dich bei Trade Republic an": "Signing you in at Trade Republic",
    "Handynummer oder PIN wurde abgelehnt.": "The mobile number or PIN was refused.",
    "Nicht für jede Position gab es einen Kurs. Dort zählt dein Kaufpreis.": "There was not a price for every position. Your purchase price counts there.",
    "Bitte gib deine PIN für Trade Republic ein.": "Please enter your PIN for Trade Republic.",
    "Bestätige die Anmeldung in der Trade-Republic-App.": "Confirm the login in the Trade Republic app.",
    "Trade Republic hat das Depot nicht herausgegeben.": "Trade Republic did not provide the portfolio.",
    "Bitte gib den Code aus deiner Authenticator-App ein.": "Please enter the code from your authenticator app.",
    "Bitte gib deine Depotnummer ein. Sie steht auf jeder Abrechnung.": "Please enter your portfolio number. It is on every statement.",
    "Für den automatischen Abruf muss die PIN gespeichert sein.": "Automatic updates need the saved PIN.",
    "Diese Bank verlangt bei jedem Abruf eine Freigabe. Automatisch geht es deshalb nicht.": "This bank asks for an approval at every update, so it cannot run automatically.",
    "Rufe das Konto erst einmal selbst ab. Danach ist klar, ob es ohne Freigabe geht.": "Update the account yourself first. Then it is clear whether it works without an approval.",
    "Bitte gib die Handynummer an, mit der du dich bei Trade Republic anmeldest.": "Please enter the mobile number that you use to sign in at Trade Republic.",
    "Diese Frage ist nicht mehr offen.": "This question is no longer open.",
    "Trage zuerst deine App-ID und den Schlüssel von Enable Banking ein.": "First enter your App-ID and the key from Enable Banking.",
    "Enable Banking hat eine unerwartete Adresse geschickt.": "Enable Banking sent an unexpected address.",
    "Diese Anmeldung ist abgelaufen. Bitte verbinde das Konto noch einmal.": "This login has expired. Please connect the account again.",
    "Für FinTS fehlt noch die Produkt-ID.": "The product ID for FinTS is still missing.",
    "Bitte gib die Bankleitzahl mit acht Ziffern an.": "Please enter the bank code with eight digits.",
    "Bitte gib Client-ID und Client-Secret aus dem comdirect-Bereich an.": "Please enter the client ID and client secret from your comdirect area.",
    "Die gespeicherten Zugangsdaten passen nicht zum Schlüssel in config/{}. Stelle den alten Schlüssel wieder her oder gib die Zugangsdaten neu ein.": "The saved access data does not match the key in config/{}. Restore the old key or enter the access data again.",
    # why a transaction has its category
    "Händlerliste: „{}“": "Merchant list: “{}”",
    "Gelernt: {} frühere Umsätze mit „{}“ sind so eingeordnet": "Learned: {} earlier transactions with “{}” are categorised like this",
    "Gelernt aus ähnlichen Umsätzen": "Learned from similar transactions",
    "Umbuchung zwischen eigenen Konten": "Transfer between your own accounts",
    "Von dir eingeordnet": "Categorised by you",
    "Von dir als Umbuchung markiert": "Marked as a transfer by you",
    "Von dir aufgeteilt": "Split by you",
    "Aus Actual übernommen": "Taken from Actual",
    "Aus der Datei übernommen": "Taken from the file",
    # rules
    "Das Feld „{}“ gibt es in Moneander nicht.": "Moneander has no field “{}”.",
    "Der Vergleich „{}“ geht bei „{}“ nicht.": "The comparison “{}” does not work for “{}”.",
    "Formeln und Vorlagen unterstützt Moneander nicht.": "Moneander does not support formulas and templates.",
    "Die Regel ist unvollständig.": "The rule is incomplete.",
    "Die Regel hat keine Bedingung.": "The rule has no condition.",
    "Die Regel hat keine Aktion.": "The rule has no action.",
    "Das Datum in der Bedingung ist ungültig.": "The date in the condition is not valid.",
    "Diese Bedingung braucht mindestens einen Wert.": "This condition needs at least one value.",
    "Eine Regel kann „{}“ nicht setzen.": "A rule cannot set “{}”.",
    "Bei einer Aktion fehlt der Wert.": "An action has no value.",
    "Diese Bedingung braucht zwei Werte.": "This condition needs two values.",
    "Der Betrag in der Bedingung fehlt.": "The amount in the condition is missing.",
    "Das Suchmuster „{}“ ist ungültig.": "The search pattern “{}” is not valid.",
    "Bei einer Aktion fehlt der Text.": "An action has no text.",
    "Die Aktion „{}“ gibt es in Moneander nicht.": "Moneander has no action “{}”.",
    "Diese Aufteilung kennt Moneander nicht.": "Moneander does not know this kind of split.",
    "Bei der Aufteilung fehlt der Betrag.": "The amount of the split is missing.",
    "Diese Bedingung braucht zwei Beträge.": "This condition needs two amounts.",
    "Wiederkehrende Termine kennt Moneander in Regeln nicht.": "Moneander does not know recurring dates in rules.",
    "Der Text in der Bedingung fehlt.": "The text in the condition is missing.",
    "Die Regel verweist auf etwas, das es in diesem Bereich nicht gibt.": "The rule refers to something that does not exist in this space.",
    # imports
    "Die Datei ist beschädigt oder unvollständig. Lade sie am besten noch einmal herunter.": "The file is damaged or incomplete. It is best to download it again.",
    "ohne Bedingung": "without a condition",
    "nicht lesbar": "not readable",
    "Das ist keine lesbare ZIP-Datei.": "This is not a readable ZIP file.",
    "Die Regel ist beschädigt.": "The rule is damaged.",
    "Budget-Konten unterscheidet Moneander nicht.": "Moneander does not tell budget accounts apart.",
    "In der ZIP-Datei fehlt db.sqlite. Ist das ein Export aus Actual?": "The ZIP file has no db.sqlite. Is this an export from Actual?",
    "Der Export ist zu groß.": "The export is too large.",
    "Die Datenbank im Export ist nicht lesbar ({}).": "The database in the export cannot be read ({}).",
    "Umbuchungen erkennt Moneander selbst, dafür braucht es keine Regel.": "Moneander recognises transfers by itself and needs no rule for them.",
    "Den Empfänger dieser Regel gibt es in Actual nicht mehr.": "The payee of this rule no longer exists in Actual.",
    "Die Regel hat ein unbekanntes Format.": "The rule has an unknown format.",
    "Die Kategorie dieser Regel gibt es in Actual nicht mehr.": "The category of this rule no longer exists in Actual.",
    "{} Zeilen kann ich nicht lesen.": "{} lines cannot be read.",
    "{} Zeilen haben kein lesbares Datum, keine ISIN oder keine Stückzahl.": "{} lines have no readable date, no ISIN or no number of shares.",
    "Die Datei enthält keine ausgeführten Käufe oder Verkäufe.": "The file has no completed purchases or sales.",
    "Depot (CSV)": "Portfolio (CSV)",
    "Kauf oder Verkauf": "Purchase or sale",
    "Stückzahl": "Number of shares",
    "Datum": "Date",
    "Das sieht nach einem Depot aus, aber mir fehlt: {}. Gefundene Spalten: {}": "This looks like a portfolio, but something is missing: {}. Columns found: {}",
    "Die Datei enthält Beträge in {}. Bisher kann ich nur Euro.": "The file has amounts in {}. So far only euros work.",
    "CSV-Datei": "CSV file",
    "DKB Konto (CSV)": "DKB account (CSV)",
    "DKB Kreditkarte (CSV)": "DKB credit card (CSV)",
    "DKB, altes Format (CSV)": "DKB, old format (CSV)",
    "In der ZIP-Datei ist kein Kontoauszug (XML, CSV oder MT940).": "The ZIP file has no bank statement (XML, CSV or MT940).",
    "Das Format kenne ich nicht. In der Datei fehlt eine Kopfzeile mit Datum und Betrag, zum Beispiel „Buchungstag“ und „Betrag“.": "This format is not known. The file has no header line with date and amount, for example “Date” and “Amount”.",
    "{} Zeilen haben kein lesbares Datum oder keinen lesbaren Betrag.": "{} lines have no readable date or no readable amount.",
    "Die Datei enthält keine gebuchten Umsätze.": "The file has no booked transactions.",
    "Die XML-Datei enthält unerlaubte Angaben.": "The XML file contains something that is not allowed.",
    "Die XML-Datei ist kein Kontoauszug im CAMT-Format oder enthält keine Umsätze.": "The XML file is not a bank statement in CAMT format or has no transactions.",
    "Die MT940-Datei enthält keine Umsätze.": "The MT940 file has no transactions.",
    "In der ZIP-Datei steckt noch eine ZIP-Datei. Bitte entpacke sie zuerst.": "There is another ZIP file inside the ZIP file. Please unpack it first.",
    "Die XML-Datei ist beschädigt.": "The XML file is damaged.",
    "Die ZIP-Datei ist zu groß.": "The ZIP file is too large.",
    "Die MT940-Datei ist beschädigt.": "The MT940 file is damaged.",
    "In der Datei stehen mehr als 100 verschiedene Konten.": "The file has more than 100 different accounts.",
    "Die Datei ist nicht mehr da. Bitte wähle sie noch einmal aus.": "The file is no longer there. Please choose it again.",
    "Die Datei ist größer als 100 MB.": "The file is larger than 100 MB.",
    "Es ist kein Konto ausgewählt.": "No account is selected.",
    "Käufe und Verkäufe gehören in ein Depot. Wähle ein Depot oder lege ein neues an.": "Purchases and sales belong in a portfolio. Choose one or add a new one.",
    "Dieses Depot füllt schon deine Bank. Lege für die Datei ein eigenes an.": "Your bank already fills this portfolio. Add a separate one for the file.",
    "Zwei Konten können nicht in dasselbe Konto importiert werden.": "Two accounts cannot be imported into the same account.",
    "Bitte gib jedem neuen Konto einen Namen.": "Please give every new account a name.",
    "Die Datei hat sich geändert. Bitte wähle sie noch einmal aus.": "The file has changed. Please choose it again.",
    # signing in, people, spaces
    "Die Antwort des Anmeldedienstes ist ungültig.": "The answer of the login service is not valid.",
    "Der Anmeldedienst muss über https erreichbar sein.": "The login service has to be reachable through https.",
    "Der Anmeldedienst hat die Anfrage abgelehnt. Prüfe die OIDC-Einstellungen von Moneander.": "The login service refused the request. Check the OIDC settings of Moneander.",
    "Der Anmeldedienst nennt eine andere Adresse, als in MONEANDER_OIDC_ISSUER steht.": "The login service names a different address than MONEANDER_OIDC_ISSUER.",
    "Der Anmeldedienst liefert unvollständige Angaben.": "The login service provides incomplete information.",
    "Die Anmeldung ist abgelaufen. Bitte versuche es noch einmal.": "The login has expired. Please try again.",
    "Der Anmeldedienst hat die Anmeldung abgebrochen.": "The login service cancelled the login.",
    "Der Anmeldedienst antwortet nicht.": "The login service does not answer.",
    "Zu viele Versuche. Bitte warte {} Sekunden.": "Too many attempts. Please wait {} seconds.",
    "Name oder Passwort stimmt nicht.": "The name or password is wrong.",
    "Du hast kein Passwort. Wer Moneander verwaltet, kann dir eines geben.": "You have no password. Whoever manages Moneander can give you one.",
    "Das alte Passwort stimmt nicht.": "The old password is wrong.",
    "Bitte melde dich über {} an.": "Please sign in through {}.",
    "Die Anmeldung über einen Anmeldedienst ist nicht eingerichtet.": "Signing in through a login service is not set up.",
    "Dieses Konto gibt es nicht mehr.": "This account no longer exists.",
    "Der Anmeldedienst nennt keinen Benutzernamen.": "The login service gives no user name.",
    "Den Namen „{}“ gibt es in Moneander schon. Ist das dein Konto, melde dich mit deinem Passwort an und verknüpfe es unter „Mehr“, „Mein Zugang“.": "The name “{}” already exists in Moneander. If this is your account, sign in with your password and link it under “More”, “My login”.",
    "Diese Anmeldung gehört schon zu einem anderen Konto.": "This login already belongs to another account.",
    "Ohne diese Verknüpfung könntest du dich nicht mehr anmelden.": "Without this link you could not sign in any more.",
    "Du kannst dich nicht selbst löschen.": "You cannot delete yourself.",
    "Diese Person gibt es nicht.": "This person does not exist.",
    "Diesen Namen gibt es schon.": "This name already exists.",
    "Moneander ist schon eingerichtet.": "Moneander is already set up.",
    "Lege zuerst ein Konto mit Passwort an und verknüpfe es dann unter „Mehr“, „Mein Zugang“.": "First create an account with a password, then link it under “More”, “My login”.",
    "Mit dieser Anmeldung ist noch kein Konto verknüpft. Melde dich mit deinem Passwort an und verknüpfe es unter „Mehr“, „Mein Zugang“.": "No account is linked to this login yet. Sign in with your password and link it under “More”, “My login”.",
    "In diesem Bereich liegen noch Konten. Verschiebe oder lösche sie zuerst.": "There are still accounts in this space. Move or delete them first.",
    "Das ist dein einziger Bereich.": "This is your only space.",
    "Gemeinsam": "Shared",
    "{} ruft hier Konten bei der Bank ab und muss sie zuerst in einen anderen Bereich verschieben.": "{} fetches accounts from the bank here and has to move them to another space first.",
    "{} ruft dieses Konto bei der Bank ab und kann als einzige Person ändern, wer es sieht.": "{} fetches this account from the bank and is the only person who can change who sees it.",
    "Du bist inzwischen nicht mehr angemeldet. Bitte versuche es noch einmal.": "You are no longer signed in. Please try again.",
    "Privat": "Private",
    # transactions, categories, portfolios, trips
    "Diesen Vertrag gibt es nicht mehr. Lade die Seite neu.": "This contract no longer exists. Reload the page.",
    "Freigegeben": "Shared",
    "Anderer Bereich": "Another space",
    "Für diese Position lässt sich kein Kurs eintragen.": "No price can be entered for this position.",
    "Der Wert lässt sich nur bei Depots eintragen, die du von Hand führst.": "The value can only be entered for portfolios that you keep by hand.",
    "Limits gibt es nur für Ausgaben.": "Limits only exist for expenses.",
    "Der Umsatz gehört schon zu diesem Bereich.": "The transaction already belongs to this space.",
    "Umbuchungen lassen sich nicht freigeben.": "Transfers cannot be shared.",
    "Wähle zuerst eine Kategorie.": "Choose a category first.",
    "Eine Kategorie mit diesem Namen gibt es schon.": "A category with this name already exists.",
    "Wähle eine andere Kategorie.": "Choose another category.",
    "Die Namen meinen dasselbe.": "The names mean the same.",
    "Beide haben Umsätze bei {} und {}.": "Both have transactions at {} and {}.",
    "Eine Umbuchung braucht zwei verschiedene Konten.": "A transfer needs two different accounts.",
    "Die Teile ergeben zusammen nicht den Betrag des Umsatzes.": "The parts do not add up to the amount of the transaction.",
    "Zu einem letzten Tag gehört auch ein erster.": "A last day also needs a first day.",
    "Der letzte Tag liegt vor dem ersten.": "The last day is before the first.",
    "Einen Zeitraum haben nur Urlaube und Projekte.": "Only trips and projects have a period.",
    "Diesen Namen gibt es hier schon.": "This name already exists here.",
    "Einige dieser Umsätze gehören schon zu einem anderen Urlaub oder Projekt.": "Some of these transactions already belong to another trip or project.",
    "Umbuchungen gehören zu keinem Urlaub oder Tag.": "Transfers do not belong to a trip or tag.",
    "Dieser Umsatz ist schon für einen anderen Bereich freigegeben.": "This transaction is already shared with another space.",
    # overview
    "Noch offen": "Not categorised",
    "Noch offene Eingänge": "Money in, not categorised",
    "Übertrag in anderen Bereich": "Transfer to another space",
    "Übertrag aus anderem Bereich": "Transfer from another space",
    "Sparen & Anlegen": "Saving & investing",
}


def language() -> str:
    return _language.get()


def pick(german: str, english: str) -> str:
    return german if language() == "de" else english


def speak(lang: str) -> None:
    _language.set(lang)


@contextmanager
def speaking(lang: str):
    token = _language.set(lang)
    try:
        yield
    finally:
        _language.reset(token)


def wanted(query: str | None, header: str | None) -> str:
    """'de-DE,de;q=0.9' means German, any other language English, nothing at all German."""
    if query in ("de", "en"):
        return query
    first = (header or "").split(",")[0].strip().lower()
    return "de" if first in ("", "*") or first.startswith("de") else "en"


@functools.cache
def _patterns() -> list[tuple[re.Pattern, str]]:
    def pattern(text: str) -> re.Pattern:
        return re.compile("(.*?)".join(map(re.escape, text.split("{}"))), re.DOTALL)

    # The longest first: "{} gibt es nicht." would match many others.
    return [(pattern(k), v) for k, v in sorted(ENGLISH.items(), key=lambda i: -len(i[0])) if "{}" in k]


def tr(text: str) -> str:
    if language() == "de" or not text:
        return text
    if text in ENGLISH:
        return ENGLISH[text]
    if len(text) > 2000:
        return text
    for pattern, english in _patterns():
        if found := pattern.fullmatch(text):
            # Only the first gap ever holds words of ours, the others quote files and banks.
            first, *rest = found.groups()
            return english.format(", ".join(ENGLISH.get(p, p) for p in first.split(", ")), *rest)
    return text


class LanguageMiddleware:
    """Notes the language of a request for everything that happens in it."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.inner(scope, receive, send)
        query = re.search(rb"(?:^|&)lang=(\w+)", scope.get("query_string", b""))
        header = next((v for k, v in scope["headers"] if k == b"accept-language"), b"")
        with speaking(wanted(query and query[1].decode("ascii", "ignore"), header.decode("latin-1"))):
            await self.inner(scope, receive, send)
