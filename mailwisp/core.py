"""Offline, standard-library folder suggestions. Reads JSON lines from stdin."""

import gzip
import json
import math
import re
from collections import Counter
from importlib.resources import files
from pathlib import Path

from .profile import Profile, vector

MODEL = Path(__file__).with_name("sorter.json.gz")


def features(text):
    words = re.findall(r"[^\W\d_]{2,}", text.casefold())
    yield from words
    for a, b in zip(words, words[1:]):
        yield a + " " + b


def message(subject, body):
    return (subject[:512] + "\n") * 2 + body[:6000]


class Sorter:
    def __init__(self, path=None, *, profile=None):
        """Load the bundled or custom model, optionally restoring a saved profile."""
        self.profile = Profile(profile)
        resource = files("mailwisp").joinpath("sorter.json.gz") if path is None else Path(path)
        with resource.open("rb") as raw, gzip.open(raw, "rt", encoding="utf8") as f:
            model = json.load(f)
        self.labels = model["labels"]
        self.terms = model["terms"]
        self.bias = model["bias"]
        self.threshold = model["threshold"]

    def scores(self, subject, body):
        scores = [0.0] * len(self.labels)
        length = 0.0
        known_words = 0
        for name, count in Counter(features(message(subject, body))).items():
            term = self.terms.get(name)
            if term is None:
                continue
            known_words += int(" " not in name)
            weight = (1 + math.log(count)) * term[0]
            length += weight**2
            for i, coefficient in enumerate(term[1:]):
                scores[i] += weight * coefficient
        scale = math.sqrt(length) or 1.0
        return [s / scale + b for s, b in zip(scores, self.bias)], known_words

    def _initial(self, scores):
        if self.profile.folders:
            return dict.fromkeys(self.profile.folders, 0.0)
        return dict(zip(self.labels, scores))

    def learn(self, subject, body, folder, *, sender=""):
        """Apply one labelled example in memory. Use save_profile to persist it."""
        scores, _ = self.scores(subject, body)
        merged = self._initial(scores)
        x = vector(Counter(features(message(subject, body))), sender)
        self.profile.apply(x, merged)
        self.profile.update(x, merged, folder)

    def save_profile(self, path):
        """Atomically save local weights and folder names to a private file."""
        self.profile.save(path)

    def predict(self, subject="", body="", *, sender=""):
        """Return the best folder, review flag and score gap. No disk or network I/O."""
        scores, known = self.scores(subject, body)
        return self._personalised(scores, known, subject, body, sender)

    def predict_pair(self, subject="", body="", *, sender=""):
        """Return (base prediction, profile prediction) using one text scoring pass."""
        scores, known = self.scores(subject, body)
        base = self._decision(dict(zip(self.labels, scores)), known, known > 0)
        return base, self._personalised(scores, known, subject, body, sender)

    def _personalised(self, scores, known, subject, body, sender):
        merged = self._initial(scores)
        hits = 0
        if self.profile.weights:
            x = vector(
                Counter(features(message(subject, body))),
                sender,
                legacy_weights=self.profile.weights,
            )
            hits = self.profile.apply(x, merged)
        return self._decision(merged, known, hits > 0 or (known > 0 and not self.profile.folders))

    def _decision(self, merged, known, has_evidence):
        if not has_evidence:
            return {"folder": None, "review": True, "margin": 0.0}
        label, second = sorted(merged, key=merged.get, reverse=True)[:2]
        margin = merged[label] - merged[second]
        review = known < 4 or margin < self.threshold or label == "suspicious"
        return {"folder": label, "review": review, "margin": round(margin, 6)}
