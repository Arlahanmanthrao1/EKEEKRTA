"""Rank a curated catalogue locally without sending course data to publishers."""
from collections import Counter
from functools import lru_cache
import json
import math
from pathlib import Path
import re

from app.native_ai.course_retrieval import STOP_WORDS


@lru_cache(maxsize=1)
def _catalogue():
    return json.loads(Path(__file__).with_name("study_resources.json").read_text(encoding="utf-8"))


def _topics(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+(?:\+\+|#)?", text.lower())
    return {word for word in words if len(word) > 1 and word not in STOP_WORDS}


def recommend(course_name: str, topic: str = "", limit: int = 5) -> list[dict]:
    course_terms = _topics(course_name)
    topic_terms = _topics(topic)
    if topic.strip() and not topic_terms:
        return []

    matches = []
    catalogue = _catalogue()
    document_frequency = Counter(term for entry in catalogue for term in _topics(" ".join(entry["topics"])))
    for entry in catalogue:
        tags = _topics(" ".join(entry["topics"]))
        topic_matches = topic_terms & tags
        course_matches = course_terms & tags
        relevant = topic_matches if topic_terms else course_matches
        query = topic_terms or course_terms
        if not relevant or len(relevant) < math.ceil(len(query) / 2):
            continue
        phrase_matches = sum(
            bool(_topics(tag)) and _topics(tag) <= query and len(_topics(tag)) > 1
            for tag in entry["topics"]
        )
        score = sum(math.log1p(len(catalogue) / document_frequency[term]) for term in relevant)
        score += phrase_matches * 2 + len(course_matches) * 0.25
        matches.append((score, {**entry, "matched_terms": sorted(relevant)}))

    matches.sort(key=lambda item: (-item[0], item[1]["title"]))
    return [entry for _, entry in matches[:limit]]
