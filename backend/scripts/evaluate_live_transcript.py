"""Measure word errors in a saved Meet draft against a verified transcript."""
import argparse
import json
from pathlib import Path
import re


def words(text):
    return re.findall(r"[^\W_]+(?:['’][^\W_]+)*", text.casefold().replace("’", "'"))


def term_counts(captured, terms):
    captured = " " + " ".join(words(captured)) + " "
    return {term: captured.count(" " + " ".join(words(term)) + " ") for term in terms}


def measure(reference, captured):
    reference = words(reference)
    captured = words(re.sub(r"^\[\d+:\d+(?::\d+)?\]\s+Speaker:\s+", "", captured, flags=re.M))
    if not reference:
        raise ValueError("The reference transcript must contain words")
    prior = list(range(len(captured) + 1))
    for index, expected in enumerate(reference, start=1):
        row = [index]
        for offset, actual in enumerate(captured, start=1):
            row.append(min(prior[offset] + 1, row[-1] + 1, prior[offset - 1] + (expected != actual)))
        prior = row
    return {"reference_words": len(reference), "captured_words": len(captured),
            "word_edits": prior[-1], "word_error_rate": round(prior[-1] / len(reference), 4)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("reports", type=Path, nargs="+", help="JSON files containing the draft's transcript")
    parser.add_argument("--term", action="append", default=[], help="Technical term to count, repeat as needed")
    args = parser.parse_args()
    reference = args.reference.read_text(encoding="utf-8-sig")
    for path in args.reports:
        report = json.loads(path.read_text(encoding="utf-8-sig"))
        captured = report["transcript"]
        result = {"report": path.name, **measure(reference, captured)}
        if args.term:
            result["technical_terms"] = {"reference": term_counts(reference, args.term),
                                         "transcript": term_counts(captured, args.term)}
            if report.get("raw_transcript"):
                result["raw"] = {**measure(reference, report["raw_transcript"]),
                                 "technical_terms": term_counts(report["raw_transcript"], args.term)}
        print(json.dumps(result))
