"""Read-only inbox adapters. IMAP fetches only a few headers over verified TLS."""

from __future__ import annotations

import hashlib
import imaplib
import re
import ssl
from dataclasses import dataclass
from email import policy
from email.errors import (
    FirstHeaderLineIsContinuationDefect,
    MisplacedEnvelopeHeaderDefect,
    MissingHeaderBodySeparatorDefect,
)
from email.parser import BytesHeaderParser
from pathlib import Path

from .eml import HEADER_ERRORS, UnreadableEmail, _read_eml, _subject
from .profile import mailbox, sender_identity

GMAIL = "imap.gmail.com"
MAX_POOL = 500
IMAP_HEADER_LIMIT = 16384
_IDENTITY_LIMIT = 4096
_BOUNDARY_DEFECTS = (
    FirstHeaderLineIsContinuationDefect,
    MisplacedEnvelopeHeaderDefect,
    MissingHeaderBodySeparatorDefect,
)
# Mixed line endings occur in exports. A single CRLF is never a blank line.
_BLANK_LINE = re.compile(rb"(?:\r\n|\r(?!\n)|\n)[\r\n]")
_SPACED_FROM = re.compile(rb"(?:^|[\r\n])From[ \t]+:", re.IGNORECASE)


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


def _single_header(msg, name):
    # Count raw occurrences before asking the email parser to decode a structured
    # field. Never parse a huge field or accept the first of several identities.
    values = [value for key, value in msg.raw_items() if key.lower() == name.lower()]
    if len(values) != 1 or len(values[0]) > _IDENTITY_LIMIT:
        return None
    try:
        return msg[name]
    except HEADER_ERRORS:
        return None


def _metadata(msg, raw):
    if any(isinstance(d, _BOUNDARY_DEFECTS) for d in msg.defects):
        return "", ""
    # The parser can treat "From :" as an mbox envelope, even between headers.
    # Restrict this check to headers so quoted messages in the body don't count.
    end = _BLANK_LINE.search(raw)
    ambiguous = _SPACED_FROM.search(raw, 0, end.start() if end else len(raw))
    sender = "" if ambiguous else mailbox(_single_header(msg, "From"))
    mid = str(_single_header(msg, "Message-ID") or "").strip()
    return sender if len(sender) <= 320 else "", mid


def exported(path):
    msg, body, raw = _read_eml(path)
    sender, mid = _metadata(msg, raw)
    subject = _subject(msg)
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
        try:
            item = exported(path)
        except UnreadableEmail:
            continue
        yield item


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
            f"{start}:{end}",
            f"(UID BODY.PEEK[HEADER.FIELDS (SUBJECT FROM MESSAGE-ID)]<0.{IMAP_HEADER_LIMIT}>)",
        )
        if status != "OK":
            raise ValueError("The provider refused the header preview.")
        for row in data:
            if not isinstance(row, tuple) or not isinstance(row[1], bytes):
                continue
            raw = row[1]
            # A partial response can end inside an address or before a second From.
            if len(raw) >= IMAP_HEADER_LIMIT and not raw.endswith(b"\r\n\r\n"):
                continue
            try:
                msg = BytesHeaderParser(policy=policy.default).parsebytes(raw)
            except HEADER_ERRORS:
                continue
            subject = _subject(msg)[:512]
            # HEADER.FIELDS never includes a body. An apparent payload can hide
            # another From or Message-ID after a premature blank line.
            sender, mid = ("", "") if msg.get_payload() else _metadata(msg, raw)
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
