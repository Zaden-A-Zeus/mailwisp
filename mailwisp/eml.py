"""Extract a subject and plain text from one exported email, without opening links."""

from email import policy
from email.parser import BytesParser
from pathlib import Path


def read_eml(path):
    """Read a local .eml file of up to 10 MiB. Ignore attachments and HTML."""
    limit = 10 * 1024 * 1024
    with Path(path).open("rb") as f:
        raw = f.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Email exceeds the 10 MiB limit")
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    part = msg.get_body(preferencelist=("plain",))
    body = part.get_content() if part is not None else ""
    return str(msg.get("Subject", "")), body
