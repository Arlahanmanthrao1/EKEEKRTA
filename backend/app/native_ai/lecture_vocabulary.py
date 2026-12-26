"""Resolve observed speech confusions with vocabulary from approved course text."""
from dataclasses import dataclass
from functools import lru_cache
import re


@dataclass(frozen=True)
class SpeechTerm:
    phrase: str
    aliases: tuple[str, ...]


# Require the complete technical phrase in an approved source. Rules match
# complete words, and ambiguous aliases keep their ordinary meaning elsewhere.
TERMS = (
    SpeechTerm("acetic acid", ("ascetic acid", "a setic acid")),
    SpeechTerm("protein bands in the gel", ("protein bands in the jail",)),
    SpeechTerm("stagnation point flow", ("stagnation point floor", "ignition point flow", "ignition point floor")),
    SpeechTerm("Blasius profile", ("glasses profile", "classes profile")),
    SpeechTerm("IP header", ("eye pee header", "i p header", "ip heather", "i p heather")),
    SpeechTerm("phase spectrum", ("face spectrum", "phase spectre")),
    SpeechTerm("magnitude spectrum", ("magnitude spectre",)),
    SpeechTerm("foreign key", ("for in key",)),
    SpeechTerm("database normalization", ("data base normalization", "database normalisation")),
    SpeechTerm("B-tree index", ("bee tree index", "b tree index")),
    SpeechTerm("query optimizer", ("query optimiser",)),
    SpeechTerm("relational algebra", ("relation all algebra",)),
)
MAX_REPLACEMENTS = 100


def _phrase_pattern(phrase: str) -> str:
    words = re.findall(r"[^\W_]+", phrase, flags=re.UNICODE)
    return r"(?<!\w)" + r"[ \t-]+".join(map(re.escape, words)) + r"(?!\w)"


def course_vocabulary(approved_sources: list[str]) -> dict[str, SpeechTerm]:
    """Enable a pronunciation rule only when its term appears in the course."""
    enabled = [term for term in TERMS if any(
        re.search(_phrase_pattern(term.phrase), source, flags=re.IGNORECASE)
        for source in approved_sources
    )]
    return {alias: term for term in enabled for alias in term.aliases}


@lru_cache(maxsize=32)
def _alias_pattern(aliases: tuple[str, ...]):
    return re.compile("|".join(_phrase_pattern(alias) for alias in sorted(aliases, key=len, reverse=True)),
                      flags=re.IGNORECASE)


def adapt_caption_vocabulary(transcript: str, aliases: dict[str, SpeechTerm],
                             limit: int = MAX_REPLACEMENTS) -> tuple[str, list[dict]]:
    """Apply a bounded set of course-specific pronunciation rules offline."""
    if not aliases or limit <= 0:
        return transcript, []

    pattern = _alias_pattern(tuple(aliases))
    replacements = []

    def replace(match):
        recognized = match[0]
        rule = aliases[" ".join(re.findall(r"[^\W_]+", recognized.casefold()))]
        if len(replacements) >= limit:
            return recognized
        canonical = rule.phrase
        replacements.append({"recognized": recognized, "term": canonical})
        return canonical

    return pattern.sub(replace, transcript), replacements
