"""Compare paired folder predictions. Never reads user mail or calls an LLM."""

import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from sklearn.metrics import f1_score

from mailwisp.core import Sorter

from .corpus import SEEDS, adaptation, group, panel, split, unlabelled
from .teacher import key, load
from .train import fit


def metrics(rows, predictions):
    truth = [r["label"] for r in rows]
    return dict(
        correct=sum(x == y for x, y in zip(truth, predictions)),
        total=len(rows),
        accuracy=round(float(np.mean(np.array(truth) == predictions)), 5),
        macro_f1=round(
            f1_score(
                truth, predictions, labels=sorted(set(truth)), average="macro", zero_division=0
            ),
            5,
        ),
    )


def evaluate(model, rows):
    ps = [model.predict(r["subject"], r["body"]) for r in rows]
    ids = [i for i, p in enumerate(ps) if not p["review"]]
    return dict(
        all=metrics(rows, [p["folder"] for p in ps]),
        unflagged=metrics([rows[i] for i in ids], [ps[i]["folder"] for i in ids]),
    )


def latency(model, rows):
    us = []
    for r in rows * 5:
        t = time.perf_counter_ns()
        model.predict(r["subject"], r["body"])
        us.append((time.perf_counter_ns() - t) / 1000)
    return {
        "median_us": round(float(np.median(us)), 2),
        "p95_us": round(float(np.percentile(us, 95)), 2),
    }


def experiment(path):
    tr, cal, test, other = split()
    sets = {"familiar": panel(test), "shifted": panel(other)}
    cached = load()
    if not cached:
        raise RuntimeError("Run teacher.py to cache local predictions first.")
    for i, s in enumerate((tr, cal, test, other)):
        for z in (tr, cal, test, other)[:i]:
            assert not set(map(group, s)).intersection(map(group, z))
            assert not {r["body"] for r in s}.intersection(r["body"] for r in z)
    result = {"train": len(tr), "calibration": len(cal), "paired": {}, "additional_labels": []}
    fit(tr, cal, path)
    base = Sorter(path)
    result["full_baseline"] = {
        name: evaluate(base, rows) for name, rows in zip(sets, (test, other))
    }
    # Same 250 examples per test set throughout, regardless of which labels we add.
    for name, rows in sets.items():
        q = [cached[key(r)] for r in rows]
        result["paired"][name] = dict(
            base=evaluate(base, rows),
            qwen=metrics(rows, [p["label"] for p in q]),
            qwen_median_ms=round(float(np.median([p["ms"] for p in q])), 3),
        )
    for seed in SEEDS:
        pool = unlabelled(other, seed)
        auto = [dict(r, label=cached[key(r)]["label"]) for r in pool]
        for method, extra in [
            ("qwen_labels", auto),
            ("dataset_labels", pool),
            ("balanced_labels", adaptation(other, seed)),
        ]:
            assert len(extra) == 50 and not set(map(group, extra)).intersection(
                map(group, sets["shifted"])
            )
            fit(tr + extra, cal, path)
            model = Sorter(path)
            entry = dict(seed=seed, method=method)
            for name, rows in sets.items():
                entry[name] = evaluate(model, rows)
                # Replay the 20% least confident messages through cached Qwen predictions.
                pred = [model.predict(r["subject"], r["body"]) for r in rows]
                uncertain = set(
                    sorted(range(len(pred)), key=lambda i: pred[i]["margin"])[: len(rows) // 5]
                )
                routed = [
                    cached[key(r)]["label"] if i in uncertain else pred[i]["folder"]
                    for i, r in enumerate(rows)
                ]
                entry[name]["hybrid"] = metrics(rows, routed)
            result["additional_labels"].append(entry)
            if seed == SEEDS.start and method == "dataset_labels":
                result["demo"] = dict(
                    bytes=path.stat().st_size,
                    threshold=model.threshold,
                    **latency(model, sets["familiar"] + sets["shifted"]),
                )
    return result


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        results = experiment(Path(tmp) / "test.json.gz")
    Path("data/results.json").write_text(json.dumps(results, indent=2) + "\n")
    print(results["demo"], results["paired"])
    for name in results["paired"]:
        for method in ["qwen_labels", "dataset_labels", "balanced_labels"]:
            for metric in ["all", "hybrid"]:
                acc = [
                    i[name][metric]["accuracy"]
                    for i in results["additional_labels"]
                    if i["method"] == method
                ]
                print(name, method, metric, np.mean(acc), acc)
