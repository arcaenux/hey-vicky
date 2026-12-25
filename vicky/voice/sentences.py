"""Cut a reply into sentences while it is still arriving.

The model sends its reply in small pieces ("Hey Jo", "seph! How", " are you?").
A voice needs whole sentences, because the tone depends on how a sentence ends.
So we collect pieces until a sentence is complete, and pass it on at once. That way
she starts speaking before the whole reply is there.
"""

import re
from dataclasses import dataclass

# Shorter sentences are joined with the next one: "Yes. I think so."
SHORTEST = 24
SHORTEST_FIRST = 8  # the first one may be short, so that she starts quickly
FIRST_PART = 18  # a long first sentence is cut at a comma after this many letters
LONGEST = 220  # without a full stop for this long, we cut at a comma or a space

# The end of a sentence: . ! ? or … (maybe a quote or bracket), then a space.
# Japanese marks need no space after them.
COMMA = re.compile(r"[,;:](?=\s)| [–—](?=\s)|[、，]")
SENTENCE_END = re.compile(r"[.!?…]+[\"'”’)\]*_]*(?=\s)|[。！？]+[」』）]*")


@dataclass(frozen=True)
class Sentence:
    """A piece of a reply: as it is written, and as it should be spoken."""

    text: str
    spoken: str  # empty when there is nothing to say aloud, for example for code


def for_speaking(text: str) -> str:
    """Remove what makes no sense aloud: links, Markdown signs and emoji."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)  # [name](link) -> name
    text = re.sub(r"https?://\S+", "the link", text)
    text = re.sub(r"^\s*(#+|[-*•>])\s+", "", text, flags=re.MULTILINE)  # headings, lists
    text = re.sub(r"[*_`~#|]+", " ", text)
    # Emoji and other pictures have code numbers from U+2190 up, except for the
    # Japanese and Chinese letters (U+3000 to U+FFEF).
    text = re.sub(r"[\u2190-\u2bff\ufe0f\u200d\U0001f000-\U0001faff]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text if re.search(r"\w", text) else ""


class SentenceCutter:
    """Give it pieces, get sentences. All texts together are exactly the reply."""

    def __init__(self, quick_start: bool = True) -> None:
        self._quick = quick_start  # may a long first sentence be cut at a comma?
        self._waiting = ""  # text that isn't a complete sentence yet
        self._first = True
        self._in_code = False  # between two ``` lines

    def add(self, piece: str) -> list[Sentence]:
        """Take the next piece. Returns the sentences that are complete now."""
        self._waiting += piece
        done = []
        while (end := self._find_end()) is not None:
            done.append(self._cut(end))
        return done

    def finish(self) -> list[Sentence]:
        """The reply is over: return what is left."""
        return [self._cut(len(self._waiting))] if self._waiting else []

    def _find_end(self) -> int | None:
        """The position where the first complete sentence ends, or None."""
        text = self._waiting
        line = text.find("\n")
        if not self._in_code and not text.lstrip().startswith("```"):
            shortest = SHORTEST_FIRST if self._first else SHORTEST
            for match in SENTENCE_END.finditer(text):
                if -1 < line < match.end():
                    break
                if match.end() >= shortest:
                    return match.end()
            if self._quick and self._first and line < 0 and len(text) > 2 * FIRST_PART:
                # Making sound takes longer for longer texts. So that you hear her soon,
                # she starts with the part before the comma.
                for match in COMMA.finditer(text, FIRST_PART):
                    return match.end()
        if line >= 0:  # a new line always ends a sentence
            return line + 1
        if len(text) > LONGEST:
            comma = text.rfind(", ", 0, LONGEST)
            space = text.rfind(" ", 0, LONGEST)
            return (comma if comma > SHORTEST else max(space, SHORTEST)) + 1
        return None

    def _cut(self, end: int) -> Sentence:
        text, self._waiting = self._waiting[:end], self._waiting[end:]
        if text.strip():
            self._first = False
        if text.strip().startswith("```"):
            self._in_code = not self._in_code
            return Sentence(text, "")
        return Sentence(text, "" if self._in_code else for_speaking(text))
