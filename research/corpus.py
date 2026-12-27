"""Reproducible, public-only email benchmark. No account access."""

import hashlib
import json
import re
import urllib.request
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
from sklearn.model_selection import StratifiedGroupKFold

SOURCES = {
    "train.parquet": (
        "weijianzhg/email-triage-action-seed/resolve/8c98baa8b10a1dddd676c860d9e1b86c89141c38/data/train.parquet",
        "9ea7c656d016012f7e800a9612d399114ca081bfcbdce4101d1999cb6c293854",
    ),
    "email_dataset.json": (
        "imnim/multiclass-email-classification/resolve/e95090f0bb6dae0b05c9cd6db314dcae1d40db3f/email_dataset.json",
        "1093f1a3191e52b715ae728609b2e15bac71ba2573814a968856c43b009a0b30",
    ),
}
MAPPING = {
    "Events & Invitations": "events",
    "Personal": "personal",
    "Travel & Bookings": "travel",
    "Customer Support": "support",
    "Finance & Bills": "finance",
    "Newsletters": "newsletter",
    "Promotions": "promotion",
    "Job Application": "hiring",
}
EXTRA = {"promotion", "newsletter", "hiring"}


def fetch(name):
    path = Path("data") / name
    path.parent.mkdir(exist_ok=True)
    url, digest = SOURCES[name]
    if not path.exists():
        with urllib.request.urlopen("https://huggingface.co/datasets/" + url, timeout=60) as r:
            path.write_bytes(r.read())
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Unexpected data at {path}")
    return path


def group(row):
    return re.sub(r"[\W\d_]+", " ", row["subject"].casefold()).strip()


def split():
    rows, external = [], []
    rename = {"customer_support": "support", "meeting_request": "events", "phishing": "suspicious"}
    for row in pq.read_table(fetch("train.parquet")).to_pylist():
        cat = row["category"]
        rows.append(dict(subject=row["subject"], body=row["body"], label=rename.get(cat, cat)))
    for row in json.loads(fetch("email_dataset.json").read_bytes()):
        labels = {MAPPING[x] for x in row["labels"] if x in MAPPING}
        if len(labels) != 1:
            continue
        label = labels.pop()
        target = rows if label in EXTRA else external
        target.append(dict(subject=row["subject"], body=row["body"], label=label))
    # Reserve every overlapping subject for the main experiment only.
    known = {group(r) for r in rows}
    bodies = {r["body"].casefold().strip() for r in rows}
    external = [
        r for r in external if group(r) not in known and r["body"].casefold().strip() not in bodies
    ]
    folds = StratifiedGroupKFold(n_splits=6, shuffle=True, random_state=42)
    groups = [group(r) for r in rows]
    sets = [
        [rows[i] for i in ids] for _, ids in folds.split(rows, [r["label"] for r in rows], groups)
    ]
    return sum(sets[2:], []), sets[1], sets[0], external


def panel(rows, n=250):
    # Simple random sample for the more expensive paired benchmark.
    return [rows[i] for i in np.random.default_rng(42).choice(len(rows), n, replace=False)]


def adaptation(external, seed=7, per_label=10):
    """One message per subject, no subject in the paired test panel."""
    reserved = {group(r) for r in panel(external)}
    rng = np.random.default_rng(seed)
    selected = []
    for label in sorted({r["label"] for r in external}):
        pool = [r for r in external if r["label"] == label and group(r) not in reserved]
        rng.shuffle(pool)
        unique = {group(r): r for r in pool}
        if len(unique) < per_label:
            raise ValueError(label)
        chosen = list(unique.values())[:per_label]
        reserved.update(map(group, chosen))
        selected.extend(chosen)
    return selected


def unlabelled(external, seed=7):
    reserved = {group(r) for r in panel(external)}
    pool = [r for r in external if group(r) not in reserved]
    np.random.default_rng(seed).shuffle(pool)
    return list({group(r): r for r in pool}.values())[:50]


SEEDS = range(7, 12)
