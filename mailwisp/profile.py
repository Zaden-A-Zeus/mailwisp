"""Sparse linear corrections. Features are hashed, not anonymised."""

import hashlib
import json
import math
import os
import tempfile
from email import policy
from email.errors import HeaderParseError, ObsoleteHeaderDefect
from pathlib import Path


def mailbox(header):
    """Extract one unambiguous mailbox, never just the first address in a list."""
    if header is None or len(header.addresses) != 1 or len(header.groups) != 1:
        return ""
    # Dots in common display names such as "Dr. Smith" are obsolete but unambiguous.
    if any(not isinstance(d, ObsoleteHeaderDefect) for d in header.defects):
        return ""
    address = header.addresses[0]
    if header.groups[0].display_name is not None or not address.username or not address.domain:
        return ""
    return address.addr_spec


def sender_identity(sender):
    """Unify display names with bare addresses. Keep opaque IDs distinct."""
    raw = sender.strip()
    if "@" in raw and len(raw) <= 2048 and raw.isprintable() and any(c in raw for c in "<>("):
        try:
            raw = mailbox(policy.default.header_factory("From", raw)) or raw
        except (HeaderParseError, ValueError, IndexError, RecursionError):
            pass
    return raw.casefold()


def _sender_key(identity):
    return hashlib.blake2b(("sender:" + identity).encode(), digest_size=12).hexdigest()


def vector(counts, sender="", *, legacy_weights=None):
    weights = {}
    for term, count in counts.items():
        key = hashlib.blake2b(term.encode(), digest_size=12).hexdigest()
        weights[key] = 1.0 + math.log(count)
    norm = math.sqrt(sum(w * w for w in weights.values()))
    if sender.strip():
        # Keep sender weight independent of message length.
        identity = sender_identity(sender)
        key = _sender_key(identity)
        # Older profiles can only identify a display name when it is supplied again.
        if legacy_weights and key not in legacy_weights and identity != sender.strip().casefold():
            old = _sender_key(sender.strip().casefold())
            if old in legacy_weights:
                key = old
        weights[key] = norm or 1.0
        norm = math.hypot(norm, weights[key])
    return {key: w / norm for key, w in weights.items()}


def valid_label(label):
    return (
        isinstance(label, str) and label.isprintable() and bool(label.strip()) and len(label) <= 80
    )


def validate_folders(labels):
    if (
        not isinstance(labels, list)
        or not 2 <= len(labels) <= 40
        or not all(valid_label(x) for x in labels)
    ):
        raise ValueError("Choose 2 to 40 printable folder names, each up to 80 characters.")
    if len(set(labels)) != len(labels) or any(x.strip() != x for x in labels):
        raise ValueError("Choose distinct folder names.")


class Profile:
    def __init__(self, path=None):
        self.weights = {}
        self.lessons = {}
        self.folders = []
        if path is not None:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            if not isinstance(data, dict) or data.get("format") != "mailwisp-1":
                raise ValueError("Expected a Mailwisp profile")
            self.weights = data["weights"]
            self.folders = data.get("folders", [])
            if self.folders != []:
                validate_folders(self.folders)
            self.lessons = data.get("lessons", {})
            if not isinstance(self.lessons, dict) or not all(
                isinstance(k, str) and isinstance(v, str) and v.isprintable() and 0 < len(v) <= 80
                for k, v in self.lessons.items()
            ):
                raise ValueError("Invalid lesson history")
            if not isinstance(self.weights, dict) or not all(
                isinstance(values, dict)
                and all(
                    valid_label(k) and isinstance(v, (int, float)) and math.isfinite(v)
                    for k, v in values.items()
                )
                for values in self.weights.values()
            ):
                raise ValueError("Invalid profile weights")

    def copy(self):
        """Isolate mutable containers while sharing immutable strings and numbers."""
        result = Profile()
        result.weights = {key: row.copy() for key, row in self.weights.items()}
        result.lessons = self.lessons.copy()
        result.folders = self.folders.copy()
        return result

    def apply(self, x, scores):
        hits = 0
        for key, value in x.items():
            if key in self.weights:
                hits += 1
                for label, w in self.weights[key].items():
                    scores[label] = scores.get(label, -1.0) + w * value
        return hits

    def update(self, x, scores, label):
        """Fit a unit margin against competing folders on a unit-norm example."""
        if not x:
            raise ValueError("No usable words to learn from")
        if not valid_label(label):
            raise ValueError("Use a printable folder name of 1 to 80 characters")
        label = label.strip()
        if self.folders and label not in self.folders:
            raise ValueError("Choose one of the folders in this profile.")
        scores.setdefault(label, -1.0)
        # Each projection raises the preferred score and lowers its closest rival.
        for _ in range(len(scores)):
            rival = max((k for k in scores if k != label), key=scores.get)
            step = (1 + scores[rival] - scores[label]) / 2
            if step < 1e-6:
                break
            scores[label] += step
            scores[rival] -= step
            for key, value in x.items():
                row = self.weights.setdefault(key, {})
                row[label] = row.get(label, 0.0) + step * value
                row[rival] = row.get(rival, 0.0) - step * value

    def save(self, path):
        path = Path(path)
        tmp = tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf-8")
        try:
            with tmp:
                json.dump(
                    {
                        "format": "mailwisp-1",
                        "weights": self.weights,
                        "lessons": self.lessons,
                        "folders": self.folders,
                    },
                    tmp,
                    separators=(",", ":"),
                )
            os.replace(tmp.name, path)
        except BaseException:
            Path(tmp.name).unlink(missing_ok=True)
            raise
