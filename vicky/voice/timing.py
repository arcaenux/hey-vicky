"""When is each word of a sentence spoken?

The voice only tells us how long the whole sentence is. So we estimate: long words take
longer, and at a comma there's a short break. That's exact enough for hands and
lips: people don't notice a tenth of a second.
"""

import re
from typing import NamedTuple

LETTERS_PER_SECOND = 14.5  # how fast she talks, when we have to guess
PAUSES = {",": 3.0, ";": 4.0, ":": 4.0, ".": 5.0, "?": 5.0, "!": 5.0, "…": 5.0}  # in letters


class Word(NamedTuple):
    """One word, and the seconds from the beginning of the sentence."""

    text: str
    start: float
    end: float
    pause: bool = False  # a comma or a full stop comes after it


def word_times(text: str, seconds: float = 0.0) -> list[Word]:
    """Spread the words over the sentence. Without `seconds` we guess the length too."""
    words = text.split()
    if not words:
        return []
    lengths = [1.6 + len(re.sub(r"\W", "", word)) for word in words]
    # The pause after the last word isn't part of the sound.
    breaks = [PAUSES.get(word[-1], 0.0) for word in words[:-1]] + [0.0]
    total = sum(lengths) + sum(breaks)
    letter = (seconds or total / LETTERS_PER_SECOND) / total
    result, now = [], 0.0
    for word, length, pause in zip(words, lengths, breaks, strict=True):
        result.append(Word(word, now, now + length * letter, word[-1] in PAUSES))
        now += (length + pause) * letter
    return result


def letter_at(words: list[Word], time: float) -> str:
    """The letter she's saying right now, or "" between two words."""
    for word in words:
        if word.start <= time < word.end:
            letters = re.sub(r"\W", "", word.text).lower()
            place = int((time - word.start) / (word.end - word.start) * len(letters))
            return letters[place : place + 1]
    return ""
