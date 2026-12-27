"""Replay labelled mail oldest first, retaining only learned features and counts."""

import json
from collections import Counter, defaultdict

from .core import Sorter, features, message
from .inbox import Message, fingerprint
from .profile import sender_identity, valid_label
from .setup import GOAL


def _example(row, number):
    if not isinstance(row, dict) or not all(
        isinstance(row.get(k, ""), str) for k in ("subject", "sender", "body", "id", "thread_id")
    ):
        raise ValueError(f"Row {number} needs a message object with string fields.")
    folder = row.get("folder")
    key = row.get("id", "").strip()
    item = Message(key, row.get("subject", ""), row.get("sender", "").strip(), row.get("body", ""))
    if not valid_label(folder) or not key:
        raise ValueError(f"Row {number} needs a stable id and a folder.")
    if not item.sender and not next(features(message(item.subject, item.body)), None):
        raise ValueError(f"Row {number} needs usable text or a sender.")
    return item, folder.strip(), row.get("thread_id", "").strip()


def _score(correct, total):
    return {
        "correct": correct,
        "total": total,
        "accuracy": round(correct / total, 6) if total else None,
    }


def evaluate(rows, train_count=GOAL):
    """Fit on the first N distinct messages and score later ones without updating.

    Input order determines the time split. When supplied, thread_id restricts
    evaluation and training to one example per conversation across the stream.
    """
    if type(train_count) is not int or train_count < 1:
        raise ValueError("The training count must be a positive integer.")
    ids, threads = set(), set()
    by_sender = defaultdict(Counter)
    folders, counts = Counter(), Counter()
    model = Sorter()
    for number, row in enumerate(rows, 1):
        item, folder, thread = _example(row, number)
        identity = item.identity
        tid = fingerprint("thread", thread) if thread else None
        duplicate = identity in ids or tid in threads
        ids.add(identity)
        if tid is not None:
            threads.add(tid)
        if duplicate:
            counts["skipped"] += 1
            continue
        sender = fingerprint("sender", sender_identity(item.sender)) if item.sender else None
        if counts["trained"] < train_count:
            item.teach(model, folder)
            folders[folder] += 1
            if sender:
                by_sender[sender][folder] += 1
            counts["trained"] += 1
            continue
        prediction = item.predict(model)
        correct = prediction["folder"] == folder
        majority = folders.most_common(1)[0][0]
        baseline = by_sender[sender].most_common(1)[0][0] if sender in by_sender else majority
        counts["tested"] += 1
        counts["correct"] += correct
        counts["majority"] += majority == folder
        counts["sender_rule"] += baseline == folder
        counts["no_suggestion"] += prediction["folder"] is None
        counts["unseen_folder"] += folder not in folders
        if not prediction["review"]:
            counts["unflagged"] += 1
            counts["unflagged_correct"] += correct
        if sender and sender not in by_sender:
            counts["new_sender"] += 1
            counts["new_sender_correct"] += correct
    n = counts["tested"]
    if not n:
        raise ValueError(
            f"Provide more than {train_count} distinct examples or reduce --train-count."
        )
    return {
        "trained": counts["trained"],
        "skipped_duplicates": counts["skipped"],
        "mailwisp": _score(counts["correct"], n),
        "most_frequent_folder": _score(counts["majority"], n),
        "sender_rule": _score(counts["sender_rule"], n),
        "unseen_senders": _score(counts["new_sender_correct"], counts["new_sender"]),
        "unflagged": _score(counts["unflagged_correct"], counts["unflagged"]),
        "unflagged_fraction": round(counts["unflagged"] / n, 6),
        "no_suggestion": counts["no_suggestion"],
        "unseen_folder": counts["unseen_folder"],
    }


def json_rows(stream):
    for number, line in enumerate(stream, 1):
        if line.strip():
            try:
                yield json.loads(line)
            except (ValueError, RecursionError):
                raise ValueError(f"Invalid JSON on line {number}.") from None
