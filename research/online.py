"""Measure incremental learning on the held-out changed-style panel."""

import json
import statistics
import sys
import time
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from mailwisp import Sorter

from .corpus import SEEDS, group, panel, split, unlabelled
from .train import fit


def run(path):
    train, calibration, _, external = split()
    with redirect_stdout(sys.stderr):
        fit(train, calibration, path)
    held = panel(external)
    subjects = {group(x) for x in held}
    results = []
    times = []
    for seed in SEEDS:
        model = Sorter(path)
        examples = unlabelled(external, seed)
        assert not subjects.intersection(map(group, examples))
        counts = {}
        for n in range(len(examples) + 1):
            if n in (0, 5, 10, 25, 50):
                ps = [model.predict(r["subject"], r["body"]) for r in held]
                counts[n] = sum(p["folder"] == r["label"] for p, r in zip(ps, held))
            if n < len(examples):
                r = examples[n]
                before = time.perf_counter_ns()
                model.learn(r["subject"], r["body"], r["label"])
                times.append((time.perf_counter_ns() - before) / 1000)
        results.append({"seed": seed, "correct": counts})
    print(
        json.dumps(
            {"panel": len(held), "runs": results, "median_update_us": statistics.median(times)},
            indent=2,
        )
    )


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        run(Path(tmp) / "base.json.gz")
