"""Extract a subject and plain text from one exported email, without opening links."""

from email import policy
from email.errors import HeaderParseError
from email.parser import BytesParser
from pathlib import Path

# Python's email parser can raise AttributeError for malformed groups, TypeError
# for broken encoded words and UnboundLocalError for unfinished domain literals.
HEADER_ERRORS = (
    HeaderParseError,
    ValueError,
    IndexError,
    RecursionError,
    AttributeError,
    TypeError,
    UnboundLocalError,
)


class UnreadableEmail(ValueError):
    """A malformed MIME message that cannot be decoded for setup."""


def _subject(msg):
    try:
        return str(msg.get("Subject", ""))
    except HEADER_ERRORS:
        return ""


def read_eml(path):
    """Read a local .eml file of up to 10 MiB. Ignore attachments and HTML."""
    msg, body, _ = _read_eml(path)
    return _subject(msg), body


def _read_eml(path):
    """Keep the complete parsed headers alongside the plain text for adapters."""
    limit = 10 * 1024 * 1024
    with Path(path).open("rb") as f:
        raw = f.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Email exceeds the 10 MiB limit")
    try:
        msg = BytesParser(policy=policy.default).parsebytes(raw)
        part = msg.get_body(preferencelist=("plain",))
        body = part.get_content() if part is not None else ""
    except (*HEADER_ERRORS, LookupError):
        raise UnreadableEmail("Cannot decode the email format or character set.") from None
    return msg, body, raw
