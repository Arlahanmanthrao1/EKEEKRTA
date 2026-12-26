"""Local, extractive ranking for faculty-reviewed lecture notes."""
import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.config import settings
from app.native_ai.course_retrieval import STOP_WORDS


MODEL_SCHEMA = 1
BASELINE_ID = "ekeekrta-lecture-notes-baseline-v1"
FEATURES = ("centrality", "definition", "example", "length", "filler")
BASELINE_WEIGHTS = (2.0, 0.4, 0.25, 0.35, -2.0)
MAX_NOTES = 6
_TIMESTAMP = re.compile(r"^\[(?:Slide )?(?P<time>\d{1,4}:[0-5]\d(?::[0-5]\d)?)\]\s*")
_SPEAKER = re.compile(r"^[^:]{1,80}:\s+")
_TOKEN = re.compile(r"[^\W\d_][\w-]{2,}", re.UNICODE)
_FILLER = re.compile(
    r"^(?:can everyone hear|can you hear me|can (?:everyone|you) see (?:my|the) screen|"
    r"let me (?:share|unmute|check)|(?:good morning|good afternoon|hello)(?: everyone| class)|"
    r"please (?:mute|unmute)|thanks for (?:joining|coming))\b", re.I,
)


@dataclass(frozen=True)
class Statement:
    number: int
    text: str
    timestamp: str | None
    tokens: frozenset[str]
    features: tuple[float, ...]

    @property
    def eligible(self) -> bool:
        return bool(self.tokens and not self.features[-1] and not self.text.endswith(("?", "？")))


class InsufficientLectureContent(ValueError):
    """The transcript does not contain enough usable teaching content."""


def _tokens(text: str) -> frozenset[str]:
    return frozenset(word for word in _TOKEN.findall(text.casefold()) if word not in STOP_WORDS)


def transcript_statements(transcript: str) -> list[Statement]:
    """Return numbered source excerpts and bounded features in transcript order."""
    excerpts = []
    for raw_line in transcript.splitlines():
        line = raw_line.strip(" -•\t")
        match = _TIMESTAMP.match(line)
        timestamp = match["time"] if match else None
        if match:
            body = line[match.end():]
            line = _SPEAKER.sub("", body, count=1) if not line.startswith("[Slide ") else body
        for part in re.split(r"(?<=[.!?।])\s+", line):
            text = part.strip()
            if len(text) >= 30:
                excerpts.append((text, timestamp, _tokens(text)))
    if len(excerpts) < 3:
        raise InsufficientLectureContent("Add at least three complete lecture statements before creating notes")

    counts = Counter(token for _, _, tokens in excerpts for token in tokens)
    maximum = max(counts.values(), default=1)
    statements = []
    for number, (text, timestamp, tokens) in enumerate(excerpts, start=1):
        centrality = sum(counts[word] for word in tokens) / (max(len(tokens), 1) * maximum)
        lower = text.casefold()
        cues = (
            float(bool(re.search(r"\b(?:defined as|refers to|means|is called)\b", lower))),
            float(bool(re.search(r"\b(?:for example|for instance|such as)\b", lower))),
        )
        features = (centrality, *cues, min(len(text.split()) / 20, 1), float(bool(_FILLER.search(text))))
        statements.append(Statement(number, text, timestamp, tokens, features))
    return statements


def select_notes(statements: list[Statement], weights: tuple[float, ...]) -> list[Statement]:
    base_scores = {row.number: sum(weight * value for weight, value in zip(weights, row.features))
                   for row in statements}
    selected = []
    remaining = [row for row in statements if row.eligible]
    if not remaining:
        raise InsufficientLectureContent("Add lecture content with complete teaching statements to create reviewable notes")
    while remaining and len(selected) < MAX_NOTES:
        def score(row):
            overlap = max((len(row.tokens & note.tokens) / len(row.tokens | note.tokens)
                           for note in selected), default=0)
            return base_scores[row.number] - 1.5 * overlap, -row.number

        best = max(remaining, key=score)
        selected.append(best)
        remaining = [row for row in remaining
                     if len(row.tokens & best.tokens) / len(row.tokens | best.tokens) < 0.85]
    return sorted(selected, key=lambda row: row.number)


@lru_cache(maxsize=4)
def _load_ranker(path: str) -> tuple[str, tuple[float, ...]]:
    model_path = Path(path)
    try:
        if model_path.stat().st_size > 16384:
            raise ValueError
        model = json.loads(model_path.read_text(encoding="utf-8"))
        weights = tuple(model["weights"])
        model_id = model["model_id"]
        if (model["schema_version"] != MODEL_SCHEMA or tuple(model["features"]) != FEATURES
                or not isinstance(model_id, str) or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,100}", model_id)
                or len(weights) != len(FEATURES)
                or any(type(weight) not in (int, float) or not math.isfinite(weight)
                       or abs(weight) > 100 for weight in weights)):
            raise ValueError
    except (KeyError, TypeError, OSError, ValueError, OverflowError):
        raise ValueError("The configured lecture notes model is unavailable. Contact your administrator.") from None
    return model_id, weights


def build_digest(transcript: str) -> dict:
    path = settings.native_lecture_ranker_path.strip()
    model_id, weights = _load_ranker(path) if path else (BASELINE_ID, BASELINE_WEIGHTS)
    statements = transcript_statements(transcript)
    selected = select_notes(statements, weights)
    topic_counts = Counter(word for row in selected for word in sorted(row.tokens))
    topics = [word for word, count in topic_counts.most_common(8) if count >= 2]
    notes = [{"statement_number": row.number, "text": row.text,
              **({"timestamp": row.timestamp} if row.timestamp else {})}
             for row in selected]
    return {"summary": " ".join(note["text"] for note in notes),
            "notes": notes, "candidate_notes": notes, "topics": topics, "candidate_topics": topics,
            "statement_count": len(statements), "method": "extractive_transcript_selection",
            "notes_model_id": model_id, "external_model": False, "review_required": True}
