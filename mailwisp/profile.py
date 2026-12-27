"""Sparse linear corrections. Features are hashed, not anonymised."""

import hashlib
import json
import math
import os
import tempfile
from pathlib import Path


def vector(counts):
    weights = {}
    for term, count in counts.items():
        key = hashlib.blake2b(term.encode(), digest_size=12).hexdigest()
        weights[key] = 1.0 + math.log(count)
    norm = math.sqrt(sum(w * w for w in weights.values()))
    return {key: w / norm for key, w in weights.items()}


class Profile:
    def __init__(self, path=None):
        self.weights = {}
        if path is not None:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            if not isinstance(data, dict) or data.get("format") != "mailwisp-1":
                raise ValueError("Expected a Mailwisp profile")
            self.weights = data["weights"]
            if not isinstance(self.weights, dict) or not all(
                isinstance(values, dict)
                and all(isinstance(v, (int, float)) and math.isfinite(v) for v in values.values())
                for values in self.weights.values()
            ):
                raise ValueError("Invalid profile weights")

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
        if (
            not isinstance(label, str)
            or not label.strip()
            or len(label) > 80
            or not label.isprintable()
        ):
            raise ValueError("Use a printable folder name of 1 to 80 characters")
        label = label.strip()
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
                    {"format": "mailwisp-1", "weights": self.weights}, tmp, separators=(",", ":")
                )
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
