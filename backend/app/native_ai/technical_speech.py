"""Local phonetic matching for technical caption phrases."""
from collections import defaultdict
from functools import lru_cache
import json
from pathlib import Path
import re


WORDS = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")
VOWELS = frozenset("AA AE AH AO AW AY EH ER EY IH IY OW OY UH UW".split())
SIMILAR_SOUNDS = (
    {"AH", "IH", "EH", "AE"}, {"AA", "AO", "OW"}, {"IY", "IH", "EY"},
    {"T", "D", "TH", "DH"}, {"S", "Z", "SH", "ZH"}, {"P", "B"},
    {"K", "G"}, {"F", "V"}, {"M", "N", "NG"}, {"R", "L"},
)
COMMON = frozenset("the a an i is in into and or it this these that there if while how she he they "
                   "you of by for with from on to as was were has have what be not at but my me our "
                   "will can do so which are where when one two up down say just more their".split())


def phone_distance(left, right):
    prior = [index * 10 for index in range(len(right) + 1)]
    for index, a in enumerate(left, 1):
        row = [index * 10]
        for offset, b in enumerate(right, 1):
            if a == b:
                substitution = 0
            elif any(a in group and b in group for group in SIMILAR_SOUNDS):
                substitution = 4
            elif a in VOWELS and b in VOWELS:
                substitution = 7
            else:
                substitution = 10
            row.append(min(prior[offset] + 10, row[-1] + 10, prior[offset - 1] + substitution))
        prior = row
    return prior[-1] / (10 * max(len(left), len(right), 1))


class TechnicalSpeech:
    def __init__(self, vocabulary):
        self.phones = vocabulary["pronunciations"]
        self.terms = {}
        self.anchors = defaultdict(list)
        for label, sources in vocabulary["terms"]:
            tokens = tuple(label.split())
            self.terms[tokens] = (tuple(phone for word in tokens for phone in self.phones[word]), sources)
            for word in set(tokens):
                if word not in COMMON and len(word) >= 4:
                    self.anchors[word].append(tokens)

    @lru_cache(maxsize=4096)
    def match(self, observed):
        if observed in self.terms or not all(word in self.phones for word in observed):
            return None
        heard = tuple(phone for word in observed for phone in self.phones[word])
        if len(heard) < 8:
            return None

        candidates = set()
        for word in observed:
            anchored = self.anchors.get(word, ())
            if len(anchored) <= 250:
                candidates.update(anchored)

        ranked = []
        for term in sorted(candidates):
            phonemes, sources = self.terms[term]
            # Require a content word the recognizer already heard. Replacing
            # two unfamiliar words from phonetics alone creates false terms.
            anchors = (set(observed) & set(term)) - COMMON
            if not anchors or abs(len(phonemes) - len(heard)) > 3:
                continue
            # Protect the ordinary words and phrasing around the technical span.
            if (set(observed) & COMMON) != (set(term) & COMMON):
                continue
            error = phone_distance(heard, phonemes)
            if error <= 0.16:
                ranked.append((error - 0.015 * (sources - 1), term))
        ranked.sort()
        if not ranked or (len(ranked) > 1 and ranked[1][0] - ranked[0][0] < 0.025):
            return None
        return " ".join(ranked[0][1])

    def adapt(self, text, limit):
        if limit <= 0:
            return text, []
        tokens = list(WORDS.finditer(text))
        edits = []
        segments = []
        last_end = index = 0
        while index < len(tokens) - 1 and len(edits) < limit:
            for size in (4, 3, 2):
                if index + size > len(tokens):
                    continue
                start, end = tokens[index].start(), tokens[index + size - 1].end()
                raw = text[start:end]
                if re.search(r"[^A-Za-z' \t-]", raw):
                    continue
                found = self.match(tuple(word.group().lower() for word in tokens[index:index + size]))
                if found:
                    next_word = tokens[index + size].group().lower() if index + size < len(tokens) else ""
                    # Do not rewrite an adjective before its noun as an unrelated
                    # noun phrase merely because the endings sound similar.
                    if (raw.lower().endswith(("ic", "ive", "al")) and not found.endswith(("ic", "ive", "al"))
                            and next_word and next_word not in COMMON):
                        continue
                    segments.extend((text[last_end:start], found))
                    edits.append({"recognized": raw, "term": found})
                    last_end = end
                    index += size
                    break
            else:
                index += 1
        return ("".join(segments) + text[last_end:], edits) if edits else (text, [])


@lru_cache(maxsize=2)
def load_technical_speech(path):
    file = Path(path)
    if file.stat().st_size > 15_000_000:
        raise ValueError("Technical pronunciation vocabulary is too large")
    vocabulary = json.loads(file.read_text(encoding="utf-8"))
    if (not isinstance(vocabulary, dict) or vocabulary.get("schema_version") != 1
            or not isinstance(vocabulary.get("pronunciations"), dict)
            or not isinstance(vocabulary.get("terms"), list)):
        raise ValueError("Unsupported technical pronunciation vocabulary")
    return TechnicalSpeech(vocabulary)
