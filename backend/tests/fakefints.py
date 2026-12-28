"""A small FinTS bank for tests, after the one in the test suite of python-fints (LGPL-3.0)."""

import base64
import http.server
import re
import socketserver
import threading

from fints.formals import (
    BankIdentifier,
    EncryptionAlgorithm,
    KeyName,
    SecurityDateTime,
    SecurityIdentificationDetails,
    SecurityProfile,
)
from fints.segments.message import HNHBK3, HNHBS1, HNVSD1, HNVSK3
from fints.types import SegmentSequence

GIRO, SAVE = "DE02120300000000202051", "DE02500105170137075030"

_COMMON = "N:2:N:0:0:N:N:00:0:N:1"
BPD = (
    "HIBPA:6:3:4+78+280:12030000+Test Bank+1+1+300+500'"
    "HIKAZS:12:6:4+1+1+1+365:J:N'HIKAZS:13:7:4+1+1+1+365:J:N'"
    "HISALS:19:5:4+3+1'HISALS:20:7:4+1+1+1'HIWPDS:21:6:4+1+1+1+J:J:J'"
    "HISPAS:31:1:4+1+1+1+J:J:N:sepade?:xsd?:pain.001.001.02.xsd'"
    f"HITANS:53:7:4+1+1+1+J:N:0:900:2:SecureGo:Decoupled::Freigabe per App:::Freigabe:2048:{_COMMON}:180:1:1:N:J"
    f":901:2:PHOTO:HHDOPT1:1.4:photoTAN:6:1:Challenge:2048:{_COMMON}'"
    "HIPINS:54:1:4+1+1+1+5:20:6:Benutzer ID::HKSPA:N:HKKAZ:{kaz}:HKSAL:N:HKWPD:N:HKTAN:N'"
)
_CAN = "+HKSAL:1+HKKAZ:1+HKSPA:1+HKTAN:1'"
UPD = (
    "HIUPA:57:4:4+test1+3+0'"
    f"HIUPD:58:6:4+202051::280:12030000+{GIRO}+test1++EUR+Anna++Girokonto+{_CAN}"
    f"HIUPD:59:6:4+137075030::280:12030000+{SAVE}+test1++EUR+Anna++Tagesgeld+{_CAN}"
    "HIUPD:60:6:4+500123::280:12030000++test1++EUR+Anna++Depot++HKWPD:1+HKTAN:1'"
)

DEPOT = """
:16R:GENL
:28E:1/ONLY
:16S:GENL
:16R:FIN
:35B:ISIN IE00B4L5Y983
/DE/A0RPWH
ISHSIII-CORE MSCI WLD
:90B::MRKT//ACTU/EUR100,5
:98A::PRIC//20261218
:93B::AGGR//UNIT/10,5
:19A::HOLD//EUR1055,25
:16S:FIN
-"""


class FakeBank:
    """approval: 'login' = app approval at every login, 'tan' = TAN for bookings, None = none."""

    def __init__(self):
        self.approval: str | None = None
        self.approve_after = 2  # status queries until the user has "approved"
        self.pin = "1234"
        self.logins = 0
        self.ranges: list[tuple[str, str]] = []
        self.statements: dict[str, list[bytes]] = {}
        self._dialogs: dict[str, dict] = {}
        bank = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                message = base64.b64decode(self.rfile.read(int(self.headers["Content-Length"])))
                answer = base64.b64encode(bank.answer(message))
                self.send_response(200)
                self.send_header("Content-Length", str(len(answer)))
                self.end_headers()
                self.wfile.write(answer)

            def log_message(self, *args):
                pass

        # Not HTTPServer: that one looks up the name of the computer, which can take half a minute on a Mac.
        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def book(self, iban: str, *bookings: tuple[str, str, str, str]):
        """(YYMMDD, 'D54,23', payee, purpose)"""
        lines = [":20:STARTUMS", f":25:12030000/{iban[-10:]}", ":28C:0", ":60F:C261201EUR1000,00"]
        for day, amount, payee, purpose in bookings:
            lines += [f":61:{day}{day[2:]}{amount}N005NONREF"]
            lines += [f":86:005?00Umsatz?20SVWZ+{purpose}?30INGDDEFF?31DE88100900001234567892?32{payee}"]
        lines += [":62F:C261220EUR1234,56", "-", ""]
        self.statements.setdefault(iban, []).append(("\r\n" + "\r\n".join(lines)).encode("iso-8859-1"))

    def answer(self, message: bytes) -> bytes:
        dialog_id = re.match(rb"HNHBK:1:3\+\d+\+300\+([^+]+)", message).group(1).decode()
        if dialog_id == "0":
            dialog_id = f"dialog{len(self._dialogs) + 1}"
            self._dialogs[dialog_id] = {"count": 0, "asked": 0, "approved": self.approval != "login"}
        dialog = self._dialogs[dialog_id]
        dialog["count"] += 1
        reply = SegmentSequence(
            [
                HNHBK3(hbci_version=300, dialog_id=dialog_id, message_number=dialog["count"]),
                HNVSK3(
                    SecurityProfile("PIN", "1"), "998", "1", SecurityIdentificationDetails("1", None, "0"),
                    SecurityDateTime("1"), EncryptionAlgorithm("2", "2", "13", None, "5", "1"),
                    KeyName(BankIdentifier("280", "12030000"), "0", "S", 0, 0), "0",
                ),
                HNVSD1(),
                HNHBS1(message_number=dialog["count"]),
            ]
        )  # fmt: skip
        reply.segments[2].data = self._segments(dialog, message)
        for i, seg in enumerate(reply.find_segments(callback=lambda s: s.header.type not in ("HNVSK", "HNVSD"))):
            seg.header.number = i
        return reply.render_bytes()

    def _segments(self, dialog: dict, message: bytes) -> bytes:
        login = re.search(rb"HNSHA:\d+:\d+\+[^+]*\+[^+]*\+([^:+?']+)(?::([^:+?']+))?'", message)
        pin, tan = (login.group(1).decode(), (login.group(2) or b"").decode()) if login else ("", "")
        if pin != self.pin:
            return "HIRMG::2+9910::Pin ungültig'".encode("iso-8859-1")
        out = [b"HIRMG::2+0010::Nachricht entgegengenommen'"]
        two_step = re.search(rb"'HKTAN:(\d+):7\+(\w)", message)

        if hello := re.search(rb"'HKVVB:(\d+):3\+(\d+)\+(\d+)", message):
            self.logins += 1
            codes = ["0020::Dialog initialisiert", "3920::Zugelassene Verfahren:900:901"]
            out.append(f"HIRMS::2:{hello.group(1).decode()}+{'+'.join(codes)}'".encode())
            if hello.group(2) != b"78":
                out.append(BPD.replace("{kaz}", "J" if self.approval == "tan" else "N").encode())
            if hello.group(3) != b"3":
                out.append(UPD.encode())
            if b"'HKSYN:" in message:
                out.append(b"HISYN::4:5+system1'")
            if two_step and not dialog["approved"]:
                segment = two_step.group(1).decode()
                out.append(f"HIRMS::2:{segment}+3955::Freigabe in der App'".encode())
                out.append(f"HITAN::7:{segment}+4++ref1+Bitte Login bestaetigen'".encode())
        elif two_step and two_step.group(2) == b"S":
            segment = two_step.group(1).decode()
            dialog["asked"] += 1
            dialog["approved"] = dialog["asked"] >= self.approve_after
            code = "0020::Freigegeben" if dialog["approved"] else "3956::Freigabe steht aus"
            out += [f"HIRMS::2:{segment}+{code}'".encode(), f"HITAN::7:{segment}+S++ref1'".encode()]
            return b"".join(out)
        elif two_step and two_step.group(2) == b"2":
            segment = two_step.group(1).decode()
            if tan != "123456":
                return b"HIRMG::2+9050::Fehler'" + f"HIRMS::2:{segment}+9941::TAN ungueltig'".encode()
            out += self._bookings(segment, dialog["waiting"])
            return b"".join(out)

        if not dialog["approved"]:
            return b"".join(out)
        if b"'HKSPA:" in message:
            out.append(
                f"HISPA::1:4+J:{GIRO}:BYLADEM1001:202051::280:12030000+J:{SAVE}:BYLADEM1001:137075030::280:12030000'"
                .encode()
            )  # fmt: skip
        if wanted := re.search(rb"'HKKAZ:(\d+):7\+(\w+):[^+]+\+N\+(\d+)\+(\d+)", message):
            segment, iban = wanted.group(1).decode(), wanted.group(2).decode()
            self.ranges.append((iban, wanted.group(3).decode()))
            if self.approval == "tan":
                dialog["waiting"] = iban
                asks = two_step.group(1).decode()
                out.append(f"HIRMS::2:{asks}+0030::Auftrag empfangen'".encode())
                out.append(f"HITAN::7:{asks}+4++ref2+Bitte TAN eingeben'".encode())
            else:
                out += self._bookings(segment, iban)
        if wanted := re.search(rb"'HKSAL:(\d+):7", message):
            out.append(
                f"HISAL::7:{wanted.group(1).decode()}+{GIRO}:BYLADEM1001:202051::280:12030000+Girokonto+EUR"
                "+C:1234,56:EUR:20261220'".encode()
            )  # fmt: skip
        if wanted := re.search(rb"'HKWPD:(\d+):6", message):
            data = DEPOT.replace("\n", "\r\n").encode()
            out.append(f"HIWPD::6:{wanted.group(1).decode()}+@{len(data)}@".encode() + data + b"'")
        return b"".join(out)

    def _bookings(self, segment: str, iban: str) -> list[bytes]:
        data = b"".join(self.statements.get(iban, []))
        return [f"HIKAZ::7:{segment}+@{len(data)}@".encode() + data + b"'"] if data else []
