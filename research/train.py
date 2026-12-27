"""Fit a new linear classifier, export to a compact portable model and validate."""

import gzip
import json

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.svm import LinearSVC

from mailwisp.core import MODEL, Sorter, features, message

from .corpus import split


def texts(rows):
    return [message(r["subject"], r["body"]) for r in rows]


def fit(train, calibration, path=MODEL):
    vectorizer = TfidfVectorizer(analyzer=features, min_df=3, max_features=18000, sublinear_tf=True)
    matrix = vectorizer.fit_transform(texts(train))
    clf = LinearSVC(C=1.0, random_state=42, class_weight="balanced")
    clf.fit(matrix, [r["label"] for r in train])
    model = dict(
        labels=clf.classes_.tolist(),
        bias=clf.intercept_.tolist(),
        threshold=0.0,
        terms={
            term: [round(idf, 6), *weights]
            for term, idf, weights in zip(
                vectorizer.get_feature_names_out(), vectorizer.idf_, clf.coef_.T.round(6).tolist()
            )
        },
    )

    def save():
        path.write_bytes(gzip.compress(json.dumps(model, separators=(",", ":")).encode(), mtime=0))

    save()
    sorter = Sorter(path)
    exported = [sorter.scores(r["subject"], r["body"])[0] for r in calibration]
    expected = clf.decision_function(vectorizer.transform(texts(calibration)))
    np.testing.assert_allclose(exported, expected, atol=1e-5)
    predictions = [sorter.predict(r["subject"], r["body"]) for r in calibration]
    candidates = [
        (p["margin"], p["folder"] == r["label"])
        for p, r in zip(predictions, calibration)
        if not p["review"]
    ]
    # Predefined grid. Choose the highest coverage reaching 98% on calibration.
    model["threshold"] = 1e6
    for i in range(81):
        hits = [ok for margin, ok in candidates if margin >= i / 20]
        if len(hits) >= 50 and sum(hits) / len(hits) >= 0.98:
            model["threshold"] = i / 20
            break
    save()
    print(
        len(train),
        "training emails,",
        len(model["terms"]),
        "features,",
        path.stat().st_size,
        "bytes, margin threshold",
        model["threshold"],
    )


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    from .corpus import unlabelled

    parser = argparse.ArgumentParser(description="Retrain offline once data is cached.")
    parser.add_argument("--feedback", type=Path, help="Local JSONL with subject, body and label")
    parser.add_argument("--output", type=Path, default=Path("data/trained.json.gz"))
    args = parser.parse_args()
    train, calibration, _, external = split()
    examples = unlabelled(external)
    if args.feedback:
        if args.output.resolve() == MODEL.resolve():
            parser.error("Choose a private output path outside the package.")
        allowed = {r["label"] for r in train}
        for line in args.feedback.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                if r["label"] not in allowed:
                    raise ValueError(f"Expected a label in {sorted(allowed)}")
                examples.append(r)
    fit(train + examples, calibration, args.output)
