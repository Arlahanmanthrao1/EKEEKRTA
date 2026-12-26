"""Train and evaluate an offline day-60 benchmark using the public OULAD zip."""
import argparse
from collections import defaultdict
import csv
import hashlib
from io import TextIOWrapper
import json
from math import exp
from pathlib import Path
from statistics import mean
from zipfile import ZipFile


CUTOFF_DAY = 60
TEST_PRESENTATION = "2014J"
TRAIN_PRESENTATIONS = {"2013B", "2013J", "2014B"}
FEATURES = ("on_time_submission_fraction", "submission_fraction", "due_assessments_fraction")


def rows(archive, filename):
    with archive.open(filename) as binary, TextIOWrapper(binary, encoding="utf-8-sig") as stream:
        yield from csv.DictReader(stream)


def build_examples(archive):
    assessments = {}
    counts = defaultdict(int)
    for row in rows(archive, "assessments.csv"):
        if row["assessment_type"] == "Exam" or row["date"] in {"", "?"} or int(row["date"]) > CUTOFF_DAY:
            continue
        offering = row["code_module"], row["code_presentation"]
        assessments[row["id_assessment"]] = offering, int(row["date"])
        counts[offering] += 1

    submissions = defaultdict(dict)
    for row in rows(archive, "studentAssessment.csv"):
        assessment = assessments.get(row["id_assessment"])
        day = int(row["date_submitted"])
        if assessment is None or day > CUTOFF_DAY or row["is_banked"] != "0":
            continue
        offering, deadline = assessment
        # The dataset provides submission dates but has no grading timestamps.
        # Only use submission timing, never the score from the submitted work.
        submissions[(*offering, row["id_student"])][row["id_assessment"]] = day <= deadline

    active_registrations = set()
    for row in rows(archive, "studentRegistration.csv"):
        start, end = row["date_registration"], row["date_unregistration"]
        if start in {"", "?"} or int(start) > CUTOFF_DAY:
            continue
        if end not in {"", "?"} and int(end) <= CUTOFF_DAY:
            continue
        active_registrations.add((row["code_module"], row["code_presentation"], row["id_student"]))
    examples = []
    for row in rows(archive, "studentInfo.csv"):
        student = row["id_student"]
        offering = row["code_module"], row["code_presentation"]
        key = (*offering, student)
        due = counts[offering]
        if not due or key not in active_registrations:
            continue
        outcome = row["final_result"]
        if outcome not in {"Pass", "Distinction", "Fail", "Withdrawn"}:
            continue
        records = submissions[key].values()
        values = (sum(records) / due, len(records) / due, min(due, 10) / 10)
        examples.append((student, offering[1], values, int(outcome in {"Fail", "Withdrawn"})))
    return examples


def probability(weights, inputs):
    logit = weights[0] + sum(weight * value for weight, value in zip(weights[1:], inputs))
    return 1 / (1 + exp(-max(-35, min(35, logit))))


def train(examples, feature_count):
    weights = [0.0] * (feature_count + 1)
    for _ in range(300):
        gradients = [0.0] * len(weights)
        for inputs, label in examples:
            error = probability(weights, inputs) - label
            for index, value in enumerate((1.0, *inputs)):
                gradients[index] += error * value
        weights = [weight - 0.6 * (gradient / len(examples) + (0.002 * weight if index else 0))
                   for index, (weight, gradient) in enumerate(zip(weights, gradients))]
    return weights


def evaluate(examples, score):
    buckets = defaultdict(lambda: [0, 0])
    squared_errors = []
    tp = tn = fp = fn = 0
    for inputs, label in examples:
        estimate = score(inputs)
        buckets[estimate][label] += 1
        squared_errors.append((estimate - label) ** 2)
        positive = estimate >= 0.5
        tp += positive and label == 1
        tn += not positive and label == 0
        fp += positive and label == 0
        fn += not positive and label == 1
    negatives_seen = pair_wins = 0
    for negative_count, positive_count in (buckets[key] for key in sorted(buckets)):
        pair_wins += positive_count * (negatives_seen + negative_count / 2)
        negatives_seen += negative_count
    recall = tp / (tp + fn)
    specificity = tn / (tn + fp)
    return {
        "outcome_rate": round((tp + fn) / len(examples), 4),
        "auroc": round(pair_wins / ((tp + fn) * (tn + fp)), 4),
        "brier": round(mean(squared_errors), 4),
        "balanced_accuracy_at_half": round((recall + specificity) / 2, 4),
        "recall_at_half": round(recall, 4),
        "precision_at_half": round(tp / (tp + fp), 4) if tp + fp else None,
        "confusion_matrix": {"true_positive": tp, "true_negative": tn, "false_positive": fp, "false_negative": fn},
    }


def run(path):
    with ZipFile(path) as archive:
        examples = build_examples(archive)
    test_ids = {student for student, presentation, _, _ in examples if presentation == TEST_PRESENTATION}
    train_data = [(values, label) for student, presentation, values, label in examples
                  if presentation in TRAIN_PRESENTATIONS and student not in test_ids]
    test_data = [(values, label) for _, presentation, values, label in examples
                 if presentation == TEST_PRESENTATION]
    if any({label for _, label in split} != {0, 1} for split in (train_data, test_data)):
        raise ValueError("Both presentations must contain positive and negative examples")
    weights = train(train_data, len(FEATURES))
    baseline = mean(label for _, label in train_data)
    with path.open("rb") as dataset_file:
        digest = hashlib.file_digest(dataset_file, "sha256").hexdigest()
    return {
        "dataset": "Open University Learning Analytics Dataset",
        "dataset_sha256": digest,
        "cutoff_day": CUTOFF_DAY,
        "outcome": "Subsequent withdrawal or final failure among students still registered after the cutoff",
        "train_presentations": sorted(TRAIN_PRESENTATIONS),
        "test_presentation": TEST_PRESENTATION,
        "train_examples": len(train_data),
        "test_examples": len(test_data),
        "features": list(FEATURES),
        "intercept": weights[0],
        "weights": weights[1:],
        "logistic_regression": evaluate(test_data, lambda values: probability(weights, values)),
        "constant_baseline": evaluate(test_data, lambda _: baseline),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--out", type=Path, help="Optional output path for aggregate metrics and model weights")
    args = parser.parse_args()
    result = json.dumps(run(args.dataset), indent=2) + "\n"
    if args.out:
        args.out.write_text(result, encoding="utf-8")
    print(result, end="")
