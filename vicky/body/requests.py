"""Understand when you ask Vicky to *do* something, and which gadget suits a job.

This only looks at words. It's quick, costs nothing and works without the internet. The
message still goes to the model as well, so she also answers you.
"""

import re

from vicky.body.habits import Gadget
from vicky.body.looks import LOOKS

# Words for each gadget.
NAMES = {
    Gadget.LAPTOP: r"laptop|computer",
    Gadget.BOARD: r"hover ?board|board",
    Gadget.GRAPPLE: r"grapple|grappling hook|hook|rope",
    Gadget.BOOTS: r"(?:magnet(?:ic)? )?boots",
    Gadget.UMBRELLA: r"umbrella",
    Gadget.DRONE: r"drone",
    Gadget.COFFEE: r"coffee|mug",
}
ASKING = (
    r"\b(?:use|open|take out|pull out|bring out|get out|get|grab|ride|try|launch|fly|start"
    r"|put on|hop on|jump on|show me|drink|have|swing on|play with)\b"
)
# "your laptop" or "a coffee", but not "my laptop": that one is yours.
WHOSE = r"(?: (?:up|on|with|from))? (?:your|the|a|an|some)(?: \w+)? "

# Things to do without naming a gadget. The names on the right are plans in habits.py.
ACTIONS = {
    r"\b(?:walk|hang|stand|go) (?:up )?(?:on|to) the ceiling\b": "ceiling",
    r"\bclimb\b(?! on my)": "climb",
    r"\bsit(?: down)?$|\bsit down\b|\btake a seat\b": "sit",
    r"\b(?:take|go for|have) a walk\b|\bwalk around\b": "stroll",
    r"\b(?:go for a run|run around|start running)\b": "run",
    r"\bfly around\b": "board",
    r"\bswing around\b": "grapple",
    r"\b(?:go to sleep|take a nap)\b": "nap",
}
NOT_NOW = re.compile(r"\b(?:don'?t|do not|stop|never|how (?:do|can|to|would)|what|why|should i|can i)\b")

# Which gadget suits a job. She uses it while she thinks and answers.
JOBS = (
    (
        Gadget.LAPTOP,
        re.compile(
            r"\b(?:code|coding|program|script|function|bug|debug|error|python|java|css|html|sql"
            r"|git|website|write|draft|essay|email|post|build|fix|calculate|plan|project)\b"
        ),
    ),
    (
        Gadget.TABLET,
        re.compile(
            r"\b(?:look up|search|find|check|remember|remind|note|notes|list|schedule|when|date"
            r"|what is|what's|who|where|explain|tell me about|summar\w+|translate)\b"
        ),
    ),
)


def wish_in(text: str) -> Gadget | str | None:
    """What you ask her to do: a gadget, the name of an activity, or None."""
    text = text.lower().replace("’", "'").strip(" .!?")
    if NOT_NOW.search(text):
        return None
    for gadget, names in NAMES.items():
        if re.search(rf"{ASKING}{WHOSE}(?:{names})\b", text):
            return gadget
    for pattern, activity in ACTIONS.items():
        if re.search(pattern, text):
            return activity
    return None


def look_in(text: str) -> str | None:
    """The colours you ask her to wear, for example "wear emerald"."""
    text = text.lower().replace("’", "'")
    if NOT_NOW.search(text) or not re.search(r"\b(?:mode|wear|colou?rs?|outfit|look)\b", text):
        return None
    return next((name for name in LOOKS if re.search(rf"\b{name}\b", text)), None)


def gadget_for_job(text: str) -> Gadget | None:
    """The gadget that suits this question, or None for a normal chat."""
    text = text.lower()
    for gadget, words in JOBS:
        if words.search(text):
            return gadget
    return None
