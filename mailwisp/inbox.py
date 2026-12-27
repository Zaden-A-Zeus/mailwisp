"""Read-only inbox adapters. IMAP fetches only a few headers over verified TLS."""

from __future__ import annotations

import hashlib
import imaplib
import re
import ssl
from dataclasses import dataclass
from email import policy
from email.parser import BytesHeaderParser
from pathlib import Path

from .eml import read_eml
from .profile import mailbox, sender_identity

GMAIL = "imap.gmail.com"
MAX_POOL = 500


def fingerprint(*parts):
    return hashlib.sha256("\0".join(parts).encode("utf-8", "replace")).hexdigest()


@dataclass(frozen=True)
class Message:
    """An opaque source key and the fields needed for classification."""

    key: str
    subject: str
    sender: str = ""
    body: str = ""

    @property
    def identity(self):
        return fingerprint("mailwisp", self.key)

    def predict(self, sorter):
        return sorter.predict(self.subject, self.body, sender=self.sender)

    def teach(self, sorter, folder):
        sorter.learn(self.subject, self.body, folder, sender=self.sender)


def _headers(raw):
    msg = BytesHeaderParser(policy=policy.default).parsebytes(raw)
    subject = str(msg.get("Subject", ""))[:512]
    origins = msg.get_all("From", [])
    sender = mailbox(origins[0]) if len(origins) == 1 else ""
    if len(sender) > 320:
        sender = ""
    return subject, sender, str(msg.get("Message-ID", "")).strip()


def exported(path):
    path = Path(path)
    with path.open("rb") as f:
        _, sender, mid = _headers(f.read(65536))
    subject, body = read_eml(path)
    return Message(mid or fingerprint(subject, sender, body), subject, sender, body[:6000])


def from_directory(directory, limit=MAX_POOL):
    root = Path(directory).expanduser()
    if not root.is_dir():
        raise ValueError("Choose a directory containing .eml files.")
    files = sorted(
        (
            p
            for p in root.iterdir()
            if p.suffix.lower() == ".eml" and not p.is_symlink() and p.is_file()
        ),
        key=lambda p: p.stat().st_mtime_ns,
        reverse=True,
    )
    for path in files[:limit]:
        yield exported(path)


def recent(client, limit=150):
    """Use an already authenticated IMAP connection. Never request the body."""
    if not 1 <= limit <= MAX_POOL:
        raise ValueError(f"Choose between 1 and {MAX_POOL} messages.")
    status, data = client.select("INBOX", readonly=True)
    if status != "OK":
        raise ValueError("Could not open the inbox read-only.")
    count = int(data[0])
    if not count:
        return []
    messages = []
    for end in range(count, max(0, count - limit), -50):
        start = max(1, count - limit + 1, end - 49)
        status, data = client.fetch(
            f"{start}:{end}", "(UID BODY.PEEK[HEADER.FIELDS (SUBJECT FROM MESSAGE-ID)]<0.16384>)"
        )
        if status != "OK":
            raise ValueError("The provider refused the header preview.")
        for row in data:
            if not isinstance(row, tuple) or not isinstance(row[1], bytes):
                continue
            subject, sender, mid = _headers(row[1])
            sequence = int(row[0].split()[0])
            messages.append(
                (sequence, Message(mid or fingerprint(subject, sender), subject, sender))
            )
    messages.sort(key=lambda x: x[0], reverse=True)
    return [msg for _, msg in messages[:limit]]


def connect(host, user, password, limit=150):
    """Login using provider-supported IMAP credentials. No credentials are saved."""
    try:
        with imaplib.IMAP4_SSL(
            host, 993, ssl_context=ssl.create_default_context(), timeout=30
        ) as client:
            client.login(user, password)
            return recent(client, limit)
    except (imaplib.IMAP4.error, OSError, UnicodeError) as exc:
        raise ValueError(
            "IMAP connection failed. Check the host, address and app password, or use .eml files."
        ) from exc


def varied(messages, seen):
    """Prefer distinct subjects and senders before revisiting recurring templates."""
    senders, subjects, ids = set(), set(), set(seen)
    first, others, repeats = [], [], []
    for item in messages:
        if item.identity in ids:
            continue
        ids.add(item.identity)
        sender = sender_identity(item.sender)
        subject = re.sub(r"\d+", " ", item.subject.casefold()).strip()
        if subject and subject in subjects:
            repeats.append(item)
        elif sender and sender in senders:
            others.append(item)
        else:
            first.append(item)
        if subject:
            subjects.add(subject)
        senders.add(sender)
    return first + others + repeats
