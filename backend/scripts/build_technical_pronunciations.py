"""Build a local phonetic vocabulary from public terminology and CMUdict."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import re


WORD = re.compile(r"[a-z]+(?:'[a-z]+)?")


def read_pronunciations(path):
    lexicon = {}
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            entry = line.split("#", 1)[0].split()
            if len(entry) < 2 or entry[0].startswith(";"):
                continue
            word = re.sub(r"\(\d+\)$", "", entry[0])
            lexicon.setdefault(word, tuple(phone.rstrip("012") for phone in entry[1:]))
    return lexicon


def terms_from_topics(path):
    for record in json.loads(path.read_text(encoding="utf-8-sig")):
        for phrase in record["keywords"]:
            yield phrase


def terms_from_nasa(path):
    seen = set()
    with path.open(encoding="utf-8-sig", errors="replace", newline="") as stream:
        for entry in csv.reader(stream):
            row = next(csv.reader(entry)) if len(entry) == 1 else entry
            if len(row) == 7 and row[0].isdigit() and row[2] == "NASA Thesaurus" and row[0] not in seen:
                seen.add(row[0])
                yield row[1]


def build(topics, nasa, dictionary):
    phones = read_pronunciations(dictionary)
    term_counts = Counter()
    for terms in (terms_from_topics(topics), terms_from_nasa(nasa)):
        unique = {phrase.strip().casefold() for phrase in terms}
        for phrase in unique:
            tokens = WORD.findall(phrase)
            if not (2 <= len(tokens) <= 4 and 9 <= len(phrase) <= 60):
                continue
            if not re.fullmatch(r"[a-z]+(?:[ '-][a-z]+)*", phrase):
                continue
            if all(word in phones for word in tokens):
                term_counts[" ".join(tokens)] += 1
    return {
        "schema_version": 1,
        "sources": {
            name: hashlib.sha256(path.read_bytes()).hexdigest()
            for name, path in {"openalex": topics, "nasa": nasa, "cmudict": dictionary}.items()
        },
        "pronunciations": phones,
        "terms": sorted(term_counts.items()),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("openalex", type=Path)
    parser.add_argument("nasa", type=Path)
    parser.add_argument("cmudict", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    vocabulary = build(args.openalex, args.nasa, args.cmudict)
    args.destination.write_text(json.dumps(vocabulary, separators=(",", ":")), encoding="utf-8")
    print(f"Built {len(vocabulary['terms']):,} technical phrases and {len(vocabulary['pronunciations']):,} pronunciations")
