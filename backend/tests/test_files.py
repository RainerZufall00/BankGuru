import io
import re
import zipfile

import pytest

from moneander.importers import actual, files
from moneander.ingest import Booking

DKB = """"Girokonto";"DE02120300000000202051"
"Zeitraum:";"01.12.2026 - 20.12.2026"
"Kontostand vom 20.12.2026:";"1.234,56 €"
""
"Buchungsdatum";"Wertstellung";"Status";"Zahlungspflichtige*r";"Zahlungsempfänger*in";"Verwendungszweck";"Umsatztyp";"IBAN";"Betrag (€)";"Gläubiger-ID";"Mandatsreferenz";"Kundenreferenz"
"18.12.26";"18.12.26";"Gebucht";"ISSUER";"REWE.Markt.GmbH//KOELN/DE";"VISA Debitkartenumsatz vom 16.12.2026";"Ausgang";"DE02120300000000202051";"-54,23";"";"";"48"
"15.12.26";"15.12.26";"Gebucht";"Muster GmbH";"Anna Beispiel";"Gehalt 12/2026";"Eingang";"DE02500105170137075030";"3.506,00 €";"";"";""
"14.12.26";"";"Vorgemerkt";"ISSUER";"Aral";"";"Ausgang";"";"-10";"";"";""
"""
DKB_CARD = """"Karte";"Visa Kreditkarte";"4930 •••• •••• 1234"
""
"Saldo vom 20.12.2026:";"-100,00 €"
"Belegdatum";"Wertstellung";"Status";"Beschreibung";"Umsatztyp";"Betrag (€)";"Fremdwährungsbetrag"
"18.12.26";"19.12.26";"Gebucht";"HOTEL PARIS";"Im Geschäft";"-1.100,5";""
"""
COMDIRECT = """;
"Umsätze Girokonto";"Zeitraum: 30 Tage";
"Neuer Kontostand";"2.000,00 EUR";

"Buchungstag";"Wertstellung (Valuta)";"Vorgang";"Buchungstext";"Umsatz in EUR";
"offen";"--";"Karte";"Buchungstext: Etwas";"-9,99";
"03.12.2026";"03.12.2026";"Lastschrift / Belastung";" Auftraggeber: Stadtwerke Musterstadt Buchungstext: Abschlag Strom Ref. ABC123/45";"-85,00";
"02.12.2026";"02.12.2026";"Kartenverfügung";" Buchungstext: EDEKA Schmidt//HAMBURG/DE 2026-12-01T18:01:02 KFN 1 VJ 2912 Ref. XYZ/1";"-23,45";
"01.12.2026";"01.12.2026";"Übertrag / Überweisung";" Empfänger: Tierarzt Dr. MeierKto/IBAN: DE02 5001 0517 0137 0750 30 BLZ/BIC: INGDDEFFXXX  Buchungstext: Rechnung 7 Ref. Q/1";"-120,00";
"Alter Kontostand";"2.228,45 EUR";
"""
VR = """Bezeichnung Auftragskonto;IBAN Auftragskonto;BIC Auftragskonto;Bankname Auftragskonto;Buchungstag;Valutadatum;Name Zahlungsbeteiligter;IBAN Zahlungsbeteiligter;BIC (SWIFT-Code) Zahlungsbeteiligter;Buchungstext;Verwendungszweck;Betrag;Waehrung;Saldo nach Buchung;Bemerkung;Gekennzeichneter Umsatz;Glaeubiger ID;Mandatsreferenz
Kontokorrent;DE02120300000000202051;GENODEF1XXX;Volksbank;17.12.2026;17.12.2026;Telekom Deutschland GmbH;DE02500105170137075030;INGDDEFF;Basislastschrift;Rechnung Festnetz;-39,95;EUR;960,05;;;DE93ZZZ00000078611;M1
Kontokorrent;DE02120300000000202051;GENODEF1XXX;Volksbank;16.12.2026;16.12.2026;Oma;;;Gutschrift;Geschenk;50,00;EUR;1000,00;;;;
"""

CAMT = """<?xml version="1.0" encoding="UTF-8"?>
<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.052.001.08"><BkToCstmrAcctRpt><Rpt>
<Acct><Id><IBAN>DE02120300000000202051</IBAN></Id><Ccy>EUR</Ccy></Acct>
<Bal><Tp><CdOrPrtry><Cd>PRCD</Cd></CdOrPrtry></Tp><Amt Ccy="EUR">1.00</Amt><CdtDbtInd>CRDT</CdtDbtInd><Dt><Dt>2026-12-01</Dt></Dt></Bal>
<Bal><Tp><CdOrPrtry><Cd>CLBD</Cd></CdOrPrtry></Tp><Amt Ccy="EUR">12.30</Amt><CdtDbtInd>DBIT</CdtDbtInd><Dt><Dt>2026-12-05</Dt></Dt></Bal>
<Ntry><Amt Ccy="EUR">39.95</Amt><CdtDbtInd>DBIT</CdtDbtInd><Sts><Cd>BOOK</Cd></Sts><BookgDt><Dt>2026-12-04</Dt></BookgDt><ValDt><Dt>2026-12-04</Dt></ValDt>
 <NtryDtls><TxDtls><RltdPties><Dbtr><Pty><Nm>Anna</Nm></Pty></Dbtr><Cdtr><Pty><Nm>Telekom</Nm><Id><PrvtId><Othr><Id>DE93ZZZ00000078611</Id></Othr></PrvtId></Id></Pty></Cdtr><CdtrAcct><Id><IBAN>DE02500105170137075030</IBAN></Id></CdtrAcct></RltdPties><RmtInf><Ustrd>Rechnung</Ustrd><Ustrd>Dezember</Ustrd></RmtInf></TxDtls></NtryDtls><AddtlNtryInf>Lastschrift</AddtlNtryInf></Ntry>
<Ntry><Amt Ccy="EUR">30.00</Amt><CdtDbtInd>CRDT</CdtDbtInd><Sts>BOOK</Sts><BookgDt><Dt>2026-12-05</Dt></BookgDt>
 <NtryDtls><TxDtls><AmtDtls><TxAmt><Amt Ccy="EUR">10.00</Amt></TxAmt></AmtDtls><RltdPties><Dbtr><Nm>Ben</Nm></Dbtr></RltdPties></TxDtls>
 <TxDtls><AmtDtls><TxAmt><Amt Ccy="EUR">20.00</Amt></TxAmt></AmtDtls><RltdPties><Dbtr><Nm>Oma</Nm></Dbtr></RltdPties></TxDtls></NtryDtls></Ntry>
<Ntry><Amt Ccy="EUR">5.00</Amt><CdtDbtInd>DBIT</CdtDbtInd><Sts><Cd>PDNG</Cd></Sts><BookgDt><Dt>2026-12-06</Dt></BookgDt></Ntry>
</Rpt></BkToCstmrAcctRpt></Document>"""

MT940 = """:20:STARTUMS
:25:12030000/0000202051
:28C:0
:60F:C261230EUR100,00
:61:2612311231D54,23N005NONREF
:86:005?00Lastschrift?10931?20EREF+1234?21SVWZ+Einkauf Nr. 7
?30INGDDEFF?31DE02500105170137075030?32REWE Markt?33 GmbH
:61:2701021230C10,00N051NONREF
:86:166?00Gutschrift?20Taschengeld?32Oma
:62F:C270102EUR55,77
-"""


def one(text, encoding="utf-8"):
    (s,) = files.read(text.encode(encoding))
    return s


def test_dkb():
    s = one("\ufeff" + DKB)
    assert (s.source, s.iban, s.balance, s.balance_at) == ("csv-dkb", "DE02120300000000202051", 123456, "2026-12-20")
    card, salary = s.bookings
    assert (card.date, card.amount, card.payee) == ("2026-12-18", -5423, "REWE.Markt.GmbH//KOELN/DE")
    assert (salary.amount, salary.payee, salary.counter_iban) == (350600, "Muster GmbH", "DE02500105170137075030")


def test_dkb_card():
    s = one(DKB_CARD)
    assert (s.source, s.kind, s.balance) == ("csv-dkb-card", "card", -10000)
    assert [(b.payee, b.amount) for b in s.bookings] == [("HOTEL PARIS", -110050)]


def test_comdirect():
    s = one(COMDIRECT, "cp1252")
    assert [(b.payee, b.purpose, b.amount) for b in s.bookings] == [
        ("Stadtwerke Musterstadt", "Abschlag Strom", -8500),
        ("EDEKA Schmidt//HAMBURG/DE", "EDEKA Schmidt//HAMBURG/DE 2026-12-01T18:01:02 KFN 1 VJ 2912", -2345),
        ("Tierarzt Dr. Meier", "Rechnung 7", -12000),
    ]
    assert s.bookings[2].counter_iban == "DE02500105170137075030"


def test_volksbank():
    s = one(VR)
    assert (s.source, s.iban, s.balance, s.balance_at) == ("csv-vr", "DE02120300000000202051", 96005, "2026-12-17")
    assert s.bookings[0].creditor_id == "DE93ZZZ00000078611" and s.bookings[0].booking_text == "Basislastschrift"


def test_unknown_csv_says_why():
    with pytest.raises(files.FileError, match="Kopfzeile"):
        files.read(b"a;b\n1;2\n")
    with pytest.raises(files.FileError, match="1 Zeilen"):
        files.read(b"Datum;Betrag;Name;Verwendungszweck\n32.13.2026;1,00;A;B\n01.12.2026;1,00;A;B\n")


@pytest.mark.parametrize(
    "text, value",
    [("-1.234,56 €", -123456), ("1234.56", 123456), ("12,5-", -1250), ("1.234", 123400), ("0,07", 7), ("+3", 300),
     ("1,234.50", 123450), ("--", None), ("", None)],
)  # fmt: skip
def test_amounts(text, value):
    assert files.parse_amount(text) == value


def test_camt_also_zipped():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("a.xml", CAMT)
        z.writestr("b.xml", CAMT.replace("39.95", "40.95"))
    (s,) = files.read(out.getvalue())
    assert len(s.bookings) == 6
    s = one(CAMT)
    assert (s.iban, s.balance, s.balance_at) == ("DE02120300000000202051", -1230, "2026-12-05")
    phone, ben, oma = s.bookings
    assert (phone.payee, phone.purpose, phone.amount) == ("Telekom", "Rechnung Dezember", -3995)
    assert phone.creditor_id == "DE93ZZZ00000078611"
    assert [(b.payee, b.amount) for b in (ben, oma)] == [("Ben", 1000), ("Oma", 2000)]


def test_xml_bomb_is_refused():
    with pytest.raises(files.FileError):
        files.read(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>')


def test_mt940_around_new_year():
    s = one(MT940)
    assert (s.balance, s.balance_at) == (5577, "2027-01-02")
    a, b = s.bookings
    assert (a.date, a.amount, a.payee, a.counter_iban) == ("2026-12-31", -5423, "REWE Markt GmbH", "DE02500105170137075030")
    assert a.purpose == "Einkauf Nr. 7"
    assert (b.date, b.amount, b.payee) == ("2026-12-30", 1000, "Oma")


def test_zip_inside_a_zip_is_refused():
    inner, outer = io.BytesIO(), io.BytesIO()
    for out, name, content in ((inner, "a.xml", CAMT), (outer, "b.xml", None)):
        with zipfile.ZipFile(out, "w") as z:
            z.writestr(name, content or inner.getvalue())
    with pytest.raises(files.FileError, match="noch eine ZIP"):
        files.read(outer.getvalue())


@pytest.mark.parametrize(
    "data",
    [
        (DKB + '"' + "x" * 200_000).encode(),
        re.sub(r"\.(\d\d)</Amt>", r",\1,0</Amt>", CAMT).encode(),
        b'<?xml version="1.0" encoding="nonsense"?><a/>',
    ],
)
def test_damaged_files_get_an_answer(data):
    with pytest.raises(files.FileError):
        files.read(data)


def test_the_log_never_quotes_a_statement(caplog, capfd):
    with pytest.raises(files.FileError):
        files.read(MT940.replace(":61:26", ":61:x6", 1).encode())
    err = capfd.readouterr().err
    assert "no match" not in caplog.text + err and "NONREF" not in caplog.text + err


@pytest.mark.parametrize("name", ["a.xml", "db.sqlite"])
@pytest.mark.parametrize("method", [zipfile.ZIP_DEFLATED, zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
def test_zip_with_damaged_content(name, method):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", method) as z:
        z.writestr(name, "hello world" * 500)
    for at in range(30 + len(name), 90, 3):
        data = bytearray(out.getvalue())
        data[at] ^= 0xFF
        with pytest.raises(files.FileError):
            files.read(bytes(data))
        with pytest.raises(actual.ActualError):
            actual.preview(bytes(data))


@pytest.mark.parametrize("newest_first", [True, False])
def test_balance_after_booking(newest_first):
    lines = ["01.12.2026;A;-1,00;99,00", "02.12.2026;B;-2,00;97,00", "02.12.2026;C;-3,00;94,00"]
    lines = lines[::-1] if newest_first else lines
    s = one("\n".join(["Buchungstag;Name Zahlungsbeteiligter;Betrag;Saldo nach Buchung", *lines]))
    assert (s.balance, s.balance_at) == (9400, "2026-12-02")


def test_days_that_cannot_be():
    with pytest.raises(files.FileError, match="kein lesbares Datum"):
        one("Buchungstag;Name;Betrag;Zweck\n31.12.9999;A;-1,00;x")
    with pytest.raises(ValueError, match="not a day"):
        Booking("9999-12-31", 1)
