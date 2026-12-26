"""Evaluate published-passage retrieval on the original SQuAD 2.0 development set."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.native_ai.course_retrieval import retrieve


def normalize(text):
    return " " + " ".join(re.findall(r"\w+", text.casefold())) + " "


def evaluate(dataset):
    answerable = unanswerable = hit_at_1 = hit_at_3 = abstentions = 0
    for article in dataset["data"]:
        for paragraph in article["paragraphs"]:
            source = SimpleNamespace(id=1, title=article["title"], source_type="reference",
                                     content=paragraph["context"])
            for item in paragraph["qas"]:
                result = retrieve(item["question"], [source])
                if item["is_impossible"]:
                    unanswerable += 1
                    abstentions += not result["answered"]
                    continue
                answerable += 1
                gold = [normalize(answer["text"]) for answer in item["answers"]]
                hits = [any(answer.strip() and answer in normalize(citation["excerpt"]) for answer in gold)
                        for citation in result["citations"]]
                hit_at_1 += bool(hits and hits[0])
                hit_at_3 += any(hits)
    if not answerable or not unanswerable:
        raise ValueError("Expected answerable and unanswerable questions from SQuAD 2.0")
    return {
        "answerable_questions": answerable,
        "unanswerable_questions": unanswerable,
        "answer_span_hit_at_1": round(hit_at_1 / answerable, 4),
        "answer_span_hit_at_3": round(hit_at_3 / answerable, 4),
        "unanswerable_abstention_rate": round(abstentions / unanswerable, 4),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    args = parser.parse_args()
    raw = args.dataset.read_bytes()
    dataset = json.loads(raw)
    if str(dataset["version"]) not in {"2.0", "v2.0"}:
        parser.error("Expected SQuAD 2.0")
    print(json.dumps({
        "dataset": "SQuAD 2.0 development set",
        "sha256": hashlib.sha256(raw).hexdigest(),
        "method": "Retrieve excerpts from each question's reference paragraph. This is a passage benchmark, not SQuAD exact match.",
        **evaluate(dataset),
    }, indent=2))
