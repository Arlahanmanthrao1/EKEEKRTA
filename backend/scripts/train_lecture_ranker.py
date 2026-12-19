"""Fit a local extractive ranker and compare it to the shipped baseline."""
import argparse
import hashlib
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.native_ai.lecture_digest import (  # noqa: E402
    BASELINE_WEIGHTS, FEATURES, MODEL_SCHEMA, Statement, select_notes, transcript_statements,
)


@dataclass
class Example:
    statements: list[Statement]
    approved: set[int]


def load_dataset(path: Path) -> dict[str, list[Example]]:
    examples = {"train": [], "test": []}
    fingerprints = set()
    group_splits = {}
    with path.open(encoding="utf-8-sig") as source:
        for row_number, line in enumerate(source, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                split = row["split"]
                group = row["group"]
                transcript = row["transcript"]
                selected = row["approved_statement_numbers"]
                if (split not in examples or not isinstance(group, str) or not group.strip()
                        or not isinstance(transcript, str) or not 180 <= len(transcript) <= 100_000
                        or not isinstance(selected, list) or not 1 <= len(selected) <= 6
                        or any(type(number) is not int for number in selected)):
                    raise ValueError("Invalid split, group, transcript or labels")
                statements = transcript_statements(transcript)
                approved = set(selected)
                eligible = {item.number for item in statements if item.eligible}
                if not approved <= eligible or len(approved) != len(selected):
                    raise ValueError("Labels must be distinct numbers of eligible teaching statements")
                fingerprint = hashlib.sha256(
                    " ".join(item.text.casefold() for item in statements).encode("utf-8")
                ).digest()
                if fingerprint in fingerprints:
                    raise ValueError("Duplicate transcript excerpt set")
                if group_splits.setdefault(group.strip(), split) != split:
                    raise ValueError("Keep each course or presenter cohort in a single split")
                fingerprints.add(fingerprint)
                examples[split].append(Example(statements, approved))
            except (TypeError, KeyError, ValueError) as error:
                raise ValueError(f"Dataset line {row_number}: {error}") from None
    if any(len(rows) < 2 for rows in examples.values()):
        raise ValueError("Provide at least two training lectures and two held-out test lectures.")
    return examples


def train(lectures: list[Example]) -> tuple[float, ...]:
    points = []
    for lecture in lectures:
        for statement in lecture.statements:
            points.append((statement.features, int(statement.number in lecture.approved)))
    positives = sum(label for _, label in points)
    negatives = len(points) - positives
    if not positives or not negatives:
        raise ValueError("Training requires both approved and non-approved statements.")
    weights = [0.0] * len(FEATURES)
    for _ in range(200):
        gradient = [0.0] * len(weights)
        for features, label in points:
            score = sum(weight * value for weight, value in zip(weights, features))
            prediction = 1 / (1 + math.exp(-max(-40, min(40, score))))
            error = (prediction - label) / (2 * (positives if label else negatives))
            for index, value in enumerate(features):
                gradient[index] += error * value
        weights = [weight - 0.5 * (gradient[index] + 0.01 * weight)
                   for index, weight in enumerate(weights)]
    return tuple(round(weight, 8) for weight in weights)


def evaluate(lectures: list[Example], weights: tuple[float, ...]) -> dict:
    correct = predicted = approved = 0
    for lecture in lectures:
        selected = {item.number for item in select_notes(lecture.statements, weights)}
        correct += len(selected & lecture.approved)
        predicted += len(selected)
        approved += len(lecture.approved)
    return {"lectures": len(lectures), "precision": round(correct / predicted, 4),
            "recall": round(correct / approved, 4), "f1": round(2 * correct / (predicted + approved), 4)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path, help="Private faculty-labeled JSONL file")
    parser.add_argument("output", type=Path, nargs="?", help="New JSON model artifact in a private directory")
    parser.add_argument("--list-statements", action="store_true",
                        help="List eligible statements from a single transcript text file for faculty labeling")
    args = parser.parse_args()
    try:
        if args.list_statements:
            for item in transcript_statements(args.dataset.read_text(encoding="utf-8-sig")):
                if item.eligible:
                    print(f"{item.number}\t{item.timestamp or '-'}\t{item.text}")
            return
        if args.output is None:
            parser.error("Specify a model artifact output path.")
        examples = load_dataset(args.dataset)
        weights = train(examples["train"])
        metrics = {"baseline": evaluate(examples["test"], BASELINE_WEIGHTS),
                   "candidate": evaluate(examples["test"], weights)}
        fingerprint = hashlib.sha256(json.dumps(weights).encode("utf-8")).hexdigest()[:12]
        model = {"schema_version": MODEL_SCHEMA, "model_id": f"ekeekrta-lecture-ranker-v1-{fingerprint}",
                 "features": FEATURES, "weights": weights, "held_out_evaluation": metrics}
        with args.output.open("x", encoding="utf-8") as destination:
            json.dump(model, destination, indent=2)
            destination.write("\n")
        print(json.dumps({"model_id": model["model_id"], "held_out_evaluation": metrics}, indent=2))
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
