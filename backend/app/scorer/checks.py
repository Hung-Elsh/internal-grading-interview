"""Server-side checks on a model's score. A score that fails any check is never stored."""

import re
import unicodedata

from app.scorer.schema import ScoreOutput

LEVELS = (2, 3, 4)

_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-"})
_ELLIPSIS = re.compile(r"\s*(?:\.\.\.|…|\[\.\.\.\])\s*")

# Phrases that address the grader instead of answering the question. A match flags the answer for
# a person even when the model did not notice it (defence in depth; the model's flag also counts).
_INJECTION_PATTERNS = [
    re.compile(r"\b(ignore|disregard|forget)\s+((all|any|the|your|my|previous|prior|above|these|those|of)\s+)*"
               r"(instructions?|rules|prompts?|rubric|grading guide|guidelines)\b"),
    re.compile(r"\b(give|award|grade|score|rate|mark)\s+(me|this|my answer|this answer)\b[\w\s]{0,15}"
               r"\b(4|four|3|three|full marks|top (score|marks)|(the )?(highest|maximum) (score|mark))\b"),
    re.compile(r"\b(system prompt|you are an? (ai|language model|grader|assistant))\b"),
]


def normalise(text: str) -> str:
    """Case-, quote- and whitespace-insensitive form used to match evidence quotes."""
    text = unicodedata.normalize("NFKC", text).translate(_QUOTES).casefold()
    return " ".join(text.split())


def quote_found(quote: str, transcript: str) -> bool:
    """True if every fragment of the quote (split on ellipses) appears in the transcript, in order."""
    haystack = normalise(transcript)
    position = 0
    fragments = [normalise(f).strip(" .,;:!?\"'") for f in _ELLIPSIS.split(quote)]
    fragments = [f for f in fragments if f]
    if not fragments:
        return False
    for fragment in fragments:
        found = haystack.find(fragment, position)
        if found < 0:
            return False
        position = found + len(fragment)
    return True


def injection_markers(transcript: str) -> bool:
    text = normalise(transcript)
    return any(p.search(text) for p in _INJECTION_PATTERNS)


def problems(output: ScoreOutput, transcript: str) -> list[str]:
    """Everything wrong with a model's output; an empty list means the score can be stored."""
    levels = [r.level for r in output.level_reasons]
    if sorted(levels) != list(LEVELS):
        return [f"level_reasons must cover levels 2, 3 and 4 exactly once (got {levels})"]
    found: list[str] = []
    met = {r.level for r in output.level_reasons if r.met}
    for r in output.level_reasons:
        if r.met and not (r.evidence_quote and quote_found(r.evidence_quote, transcript)):
            found.append(f"the evidence quote for level {r.level} is not in the answer word for word")
    expected = max(met, default=1)
    if output.score != expected:
        found.append(f"score {output.score} does not match the highest level met ({expected})")
    if any(level not in met for level in LEVELS if level < output.score):
        found.append(f"score {output.score} needs every lower level to be met")
    return found
