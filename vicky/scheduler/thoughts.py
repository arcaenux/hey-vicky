"""Vicky's own thoughts: when she speaks up without being asked.

A normal assistant only answers. Now and then, Vicky thinks for herself: she looks at the
time, what she knows about you and what you talked about, and has a thought. Then she
judges it: is it worth saying now? Most thoughts she keeps to herself, and that's what makes
it feel natural. (The idea is called "Inner Thoughts" in research.)

This isn't consciousness. It's a question to the model at a well-chosen moment, plus rules
in our code that the model can't change: how often, how late, and never when you're busy.
"""

import json
from dataclasses import dataclass
from datetime import datetime

THINK_EVERY = 12 * 60.0  # seconds between two thoughts
QUIET_BEFORE = 6 * 60.0  # you talked a moment ago: no need to speak up
SPEAK_EVERY = 40 * 60.0  # seconds between two times that she speaks up
WORTH_SAYING = 4  # from 1 to 5; below this she keeps it to herself


@dataclass(frozen=True)
class Thought:
    """What came to her mind."""

    say: str
    worth: int  # 1 = keep it to yourself, 5 = really wants to say it
    look_up: str = ""  # something she wants to check on the internet first


class Rhythm:
    """The rules in our code: when she may think, and when she may speak."""

    def __init__(self, quiet_from: int, quiet_to: int) -> None:
        self.quiet_from, self.quiet_to = quiet_from, quiet_to  # hours of the day
        self._thought_at = 0.0
        self._spoke_at = -SPEAK_EVERY
        self.said: list[str] = []  # what she said on her own, so she doesn't repeat herself

    def is_night(self, hour: int) -> bool:
        """Is it a time when she stays quiet? Works across midnight too."""
        if self.quiet_from <= self.quiet_to:
            return self.quiet_from <= hour < self.quiet_to
        return hour >= self.quiet_from or hour < self.quiet_to

    def may_think(self, now: float, silence: float, hour: int) -> bool:
        """`now` counts in seconds, `silence` is how long you haven't talked."""
        if self.is_night(hour) or silence < QUIET_BEFORE:
            return False
        if now - self._thought_at < THINK_EVERY or now - self._spoke_at < SPEAK_EVERY:
            return False
        self._thought_at = now
        return True

    def spoke(self, now: float, text: str) -> None:
        """She said something on her own."""
        self._spoke_at = now
        self.said = [*self.said[-7:], text]


def ask_for_thought(
    character: str, memories: str, plans: str, said: list[str], now: datetime, silence: float
) -> list[dict]:
    """The question to the model."""
    before = "\n".join(f"- {text}" for text in said) or "- nothing yet"
    return [
        {"role": "system", "content": character},
        {
            "role": "user",
            "content": (
                "(Automatic, not from the user.) Nobody asked you anything. This is a quiet "
                f"moment to think for yourself. It's {now:%A, %H:%M}. The user is at the computer "
                f"and hasn't talked to you for {silence / 60:.0f} minutes.\n"
                f"What you remember:\n{memories or '- nothing'}\n"
                f"Open reminders and newest notes:\n{plans or '- none'}\n"
                f"What you already said on your own (don't repeat or rephrase it):\n{before}\n\n"
                "Think of one thing that would really be good for them right now: following up "
                "on something they care about, a useful idea, something interesting about what "
                "they're learning. Don't invent facts about them. No small talk for its own "
                "sake, and never ask why they're silent.\n"
                'Answer only with JSON: {"say": "1 or 2 short sentences", "worth": 1 to 5, '
                '"look_up": "words to check on the internet first, or empty"}\n'
                "Be strict with worth: 5 = they'd be sorry to miss it, 3 = nice but can wait, "
                "1 = keep it to yourself."
            ),
        },
    ]


def read_thought(answer: str) -> Thought | None:
    """The thought in the model's answer, or None if it's unusable."""
    try:
        data = json.loads(answer[answer.find("{") : answer.rfind("}") + 1])
        say, worth = str(data["say"]).strip(), int(data["worth"])
    except (ValueError, KeyError, TypeError):
        return None
    return Thought(say[:400], worth, str(data.get("look_up") or "").strip()) if say else None
