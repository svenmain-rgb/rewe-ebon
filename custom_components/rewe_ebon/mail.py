"""IMAP-Abruf der weitergeleiteten eBon-Mails (synchron, läuft im Executor)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import email
from email import policy
from email.message import EmailMessage
from email.utils import parseaddr, parsedate_to_datetime
import imaplib
import logging
import ssl

_LOGGER = logging.getLogger(__name__)


class MailAuthError(Exception):
    """Login am Postfach fehlgeschlagen."""


class MailConnectionError(Exception):
    """Postfach nicht erreichbar."""


@dataclass
class EbonMail:
    """Eine Mail mit einem oder mehreren eBon-PDFs."""

    uid: int
    message_id: str
    sender: str
    date: datetime | None
    pdfs: list[bytes] = field(default_factory=list)


def _connect(server: str, port: int, username: str, password: str) -> imaplib.IMAP4_SSL:
    try:
        conn = imaplib.IMAP4_SSL(server, port, ssl_context=ssl.create_default_context(),
                                 timeout=30)
    except (OSError, imaplib.IMAP4.error) as err:
        raise MailConnectionError(str(err)) from err
    try:
        conn.login(username, password)
    except imaplib.IMAP4.error as err:
        raise MailAuthError(str(err)) from err
    return conn


def test_login(server: str, port: int, username: str, password: str, folder: str) -> None:
    """Zugangsdaten prüfen (für den Einrichtungsdialog)."""
    conn = _connect(server, port, username, password)
    try:
        status, _ = conn.select(_quote(folder), readonly=True)
        if status != "OK":
            raise MailConnectionError(f"Ordner {folder} nicht gefunden")
    finally:
        _logout(conn)


def _quote(folder: str) -> str:
    return folder if folder.startswith('"') else f'"{folder}"'


def _logout(conn: imaplib.IMAP4_SSL) -> None:
    try:
        conn.logout()
    except (OSError, imaplib.IMAP4.error):
        pass


def _collect_pdfs(msg: EmailMessage, out: list[bytes]) -> None:
    """PDF-Anhänge einsammeln, auch aus als Anhang weitergeleiteten Mails (.eml)."""
    for part in msg.walk():
        ctype = part.get_content_type()
        filename = (part.get_filename() or "").lower()
        if ctype == "application/pdf" or filename.endswith(".pdf") or (
            ctype == "application/octet-stream" and filename.endswith(".pdf")
        ):
            payload = part.get_payload(decode=True)
            if payload and payload[:5] == b"%PDF-":
                out.append(payload)


def fetch_new_mails(
    server: str,
    port: int,
    username: str,
    password: str,
    folder: str,
    last_uid: int,
    uid_validity: int | None,
) -> tuple[list[EbonMail], int, int | None]:
    """Neue Mails seit last_uid holen.

    Gibt (Mails, höchste UID, UIDVALIDITY) zurück. Wechselt UIDVALIDITY (Postfach neu
    angelegt), wird alles neu gelesen; doppelte Bons verhindert der Aufrufer per Bon-ID.
    """
    conn = _connect(server, port, username, password)
    try:
        status, _ = conn.select(_quote(folder))
        if status != "OK":
            raise MailConnectionError(f"Ordner {folder} nicht gefunden")
        new_validity: int | None = None
        status, resp = conn.response("UIDVALIDITY")
        if resp and resp[0]:
            try:
                new_validity = int(resp[0])
            except (TypeError, ValueError):
                new_validity = None
        if new_validity is not None and uid_validity is not None and new_validity != uid_validity:
            _LOGGER.info("UIDVALIDITY hat sich geändert, lese Postfach komplett neu")
            last_uid = 0

        status, data = conn.uid("search", None, f"UID {last_uid + 1}:*")
        if status != "OK":
            raise MailConnectionError("IMAP-Suche fehlgeschlagen")
        uids = [int(x) for x in (data[0] or b"").split() if int(x) > last_uid]

        mails: list[EbonMail] = []
        max_uid = last_uid
        for uid in sorted(uids):
            status, msg_data = conn.uid("fetch", str(uid), "(RFC822)")
            if status != "OK" or not msg_data or not isinstance(msg_data[0], tuple):
                _LOGGER.warning("Mail UID %s konnte nicht geladen werden", uid)
                continue
            msg = email.message_from_bytes(msg_data[0][1], policy=policy.default)
            pdfs: list[bytes] = []
            _collect_pdfs(msg, pdfs)
            date = None
            if msg["Date"]:
                try:
                    date = parsedate_to_datetime(str(msg["Date"]))
                except (TypeError, ValueError):
                    date = None
            mails.append(
                EbonMail(
                    uid=uid,
                    message_id=str(msg["Message-ID"] or f"uid-{uid}"),
                    sender=parseaddr(str(msg["From"] or ""))[1].lower(),
                    date=date,
                    pdfs=pdfs,
                )
            )
            max_uid = max(max_uid, uid)
        return mails, max_uid, new_validity
    finally:
        _logout(conn)
