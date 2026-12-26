"""Fit and evaluate a nearest-centroid digit recognizer on UCI Optdigits."""
import argparse
from collections import defaultdict
import csv
import hashlib
from io import TextIOWrapper
import json
from math import dist
from pathlib import Path
from statistics import mean
from zipfile import ZipFile


def samples(archive, filename):
    with archive.open(filename) as binary, TextIOWrapper(binary, encoding="ascii") as stream:
        for row in csv.reader(stream):
            if not row:
                continue
            *features, label = map(int, row)
            if len(features) != 64 or label not in range(10) or any(value not in range(17) for value in features):
                raise ValueError(f"Invalid Optdigits sample in {filename}")
            yield features, label


def train(rows):
    by_label = defaultdict(list)
    for features, label in rows:
        by_label[label].append(features)
    if set(by_label) != set(range(10)):
        raise ValueError("Training split must contain all ten digits")
    return {label: [mean(values) for values in zip(*images)] for label, images in by_label.items()}


def evaluate(rows, centroids):
    confusion = [[0] * 10 for _ in range(10)]
    for features, label in rows:
        prediction = min(centroids, key=lambda digit: (dist(centroids[digit], features), digit))
        confusion[label][prediction] += 1
    total = sum(map(sum, confusion))
    if any(not sum(row) for row in confusion):
        raise ValueError("Test split must contain all ten digits")
    return {
        "test_samples": total,
        "accuracy": round(sum(confusion[label][label] for label in range(10)) / total, 4),
        "recall_by_digit": [round(confusion[label][label] / sum(confusion[label]), 4) for label in range(10)],
        "confusion_matrix": confusion,
    }


def run(path):
    with ZipFile(path) as archive:
        train_data = list(samples(archive, "optdigits.tra"))
        centroids = train(train_data)
        metrics = evaluate(samples(archive, "optdigits.tes"), centroids)
    with path.open("rb") as dataset_file:
        digest = hashlib.file_digest(dataset_file, "sha256").hexdigest()
    return {
        "dataset": "UCI Optical Recognition of Handwritten Digits",
        "sha256": digest,
        "model": "nearest digit centroid, Euclidean distance",
        "input": "64 ink-count values from an 8-by-8 grid over one pre-segmented digit",
        "train_samples": len(train_data),
        "metrics": metrics,
        "centroids": centroids,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--out", type=Path, help="Optional output path for metrics and centroids")
    args = parser.parse_args()
    fitted = run(args.dataset)
    if args.out:
        args.out.write_text(json.dumps(fitted, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in fitted.items() if key != "centroids"}, indent=2))
