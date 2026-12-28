"""Replay labelled mail oldest first, retaining only learned features and counts."""

import json
from collections import Counter, defaultdict
from copy import copy
from dataclasses import asdict, dataclass

from .core import Sorter, features, message
from .inbox import Message, fingerprint
from .profile import sender_identity, valid_label
from .setup import GOAL, Session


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


@dataclass
class Impact:
    """Paired outcomes for a fixed set of examples, without retaining labels."""

    helped: int = 0
    hurt: int = 0
    both_correct: int = 0
    both_wrong: int = 0

    def record(self, base_correct, personal_correct):
        if base_correct and personal_correct:
            self.both_correct += 1
        elif base_correct:
            self.hurt += 1
        elif personal_correct:
            self.helped += 1
        else:
            self.both_wrong += 1


class _Comparison:
    """Compare two training budgets on the same held-out examples."""

    def __init__(self):
        self.impact = Impact()
        self.unflagged = Counter()
        self.unflagged_correct = Counter()

    def record(self, before, after, expected):
        self.impact.record(before["folder"] == expected, after["folder"] == expected)
        for stage, prediction in (("before", before), ("after", after)):
            if not prediction["review"]:
                self.unflagged[stage] += 1
                self.unflagged_correct[stage] += prediction["folder"] == expected

    def report(self):
        impact = asdict(self.impact)
        total = sum(impact.values())
        return {
            "before": _score(self.impact.both_correct + self.impact.hurt, total),
            "after": _score(self.impact.both_correct + self.impact.helped, total),
            "impact": impact,
            "unflagged_before": _score(self.unflagged_correct["before"], self.unflagged["before"]),
            "unflagged_after": _score(self.unflagged_correct["after"], self.unflagged["after"]),
        }


def evaluate(rows, train_count=GOAL, *, custom_only=False, compare_after=None):
    """Fit on the first N distinct messages and score later ones without updating.

    Input order determines the time split. When supplied, thread_id restricts
    evaluation and training to one example per conversation across the stream.
    With custom_only=True, the first object must be a configure request with
    the original folder list. That object does not count as a training example.
    Set compare_after to an earlier lesson count to score that snapshot on
    exactly the same test messages, without moving the training boundary.
    """
    if type(train_count) is not int or train_count < 1:
        raise ValueError("The training count must be a positive integer.")
    if type(custom_only) is not bool:
        raise ValueError("custom_only must be a boolean.")
    if compare_after is not None and (
        type(compare_after) is not int or not 1 <= compare_after < train_count
    ):
        raise ValueError(
            "The comparison count must be a positive integer below the training count."
        )
    ids, threads = set(), set()
    by_sender = defaultdict(Counter)
    folders, counts = Counter(), Counter()
    impact, new_sender_impact = Impact(), Impact()
    model = Sorter()
    earlier = None
    records = enumerate(rows, 1)
    if custom_only:
        _, config = next(records, (None, None))
        if (
            not isinstance(config, dict)
            or set(config) != {"op", "folders"}
            or config["op"] != "configure"
        ):
            raise ValueError("Custom-only evaluation needs a configure object as the first row.")
        Session(model, None).configure(config["folders"])
    for number, row in records:
        if (
            isinstance(row, dict)
            and row.get("op") == "configure"
            and (custom_only or "id" not in row)
        ):
            raise ValueError("Use --custom-only with exactly one configure object at the start.")
        item, folder, thread = _example(row, number)
        if custom_only and folder not in model.profile.folders:
            raise ValueError(f"Row {number} uses a folder outside the configured list.")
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
            if counts["trained"] == compare_after:
                # Share the read-only classifier, isolate the learned weights.
                earlier = copy(model)
                earlier.profile = model.profile.copy()
                early_folders = set(folders)
                overall, retention, unfamiliar = _Comparison(), _Comparison(), _Comparison()
            continue
        new_sender = bool(sender) and sender not in by_sender
        if custom_only:
            prediction = item.predict(model)
        else:
            base, prediction = model.predict_pair(item.subject, item.body, sender=item.sender)
            impact.record(base["folder"] == folder, prediction["folder"] == folder)
            if new_sender:
                new_sender_impact.record(base["folder"] == folder, prediction["folder"] == folder)
        correct = prediction["folder"] == folder
        if earlier is not None:
            before = item.predict(earlier)
            overall.record(before, prediction, folder)
            if folder in early_folders:
                retention.record(before, prediction, folder)
            if new_sender:
                unfamiliar.record(before, prediction, folder)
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
        if new_sender:
            counts["new_sender"] += 1
            counts["new_sender_correct"] += correct
    n = counts["tested"]
    if not n:
        raise ValueError(
            f"Provide more than {train_count} distinct examples or reduce --train-count."
        )
    report = {
        "trained": counts["trained"],
        "skipped_duplicates": counts["skipped"],
        "mailwisp": _score(counts["correct"], n),
        "bundled": None if custom_only else _score(impact.both_correct + impact.hurt, n),
        "personalisation": None if custom_only else asdict(impact),
        "unseen_sender_personalisation": None if custom_only else asdict(new_sender_impact),
        "most_frequent_folder": _score(counts["majority"], n),
        "sender_rule": _score(counts["sender_rule"], n),
        "unseen_senders": _score(counts["new_sender_correct"], counts["new_sender"]),
        "unflagged": _score(counts["unflagged_correct"], counts["unflagged"]),
        "unflagged_fraction": round(counts["unflagged"] / n, 6),
        "no_suggestion": counts["no_suggestion"],
        "unseen_folder": counts["unseen_folder"],
    }
    if earlier is not None:
        report["lesson_comparison"] = {
            "compare_after": compare_after,
            "all": overall.report(),
            "earlier_folders": retention.report(),
            "unseen_senders": unfamiliar.report(),
        }
    return report


def json_rows(stream):
    for number, line in enumerate(stream, 1):
        if line.strip():
            try:
                yield json.loads(line)
            except (ValueError, RecursionError):
                raise ValueError(f"Invalid JSON on line {number}.") from None
