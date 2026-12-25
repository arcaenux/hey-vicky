"""Tests for understanding what you ask Vicky to do."""

import pytest

from vicky.body.habits import Gadget
from vicky.body.requests import gadget_for_job, look_in, wish_in


@pytest.mark.parametrize(
    ("text", "wish"),
    [
        ("Open your laptop", Gadget.LAPTOP),
        ("hey vicky, take out your laptop please", Gadget.LAPTOP),
        ("Ride your hoverboard!", Gadget.BOARD),
        ("can you launch the drone?", Gadget.DRONE),
        ("have a coffee with me", Gadget.COFFEE),
        ("put on your magnet boots", Gadget.BOOTS),
        ("climb the wall", "climb"),
        ("walk on the ceiling", "ceiling"),
        ("sit down.", "sit"),
        ("take a nap", "nap"),
    ],
)
def test_wishes(text: str, wish) -> None:
    assert wish_in(text) == wish


@pytest.mark.parametrize(
    "text",
    [
        "open my laptop",
        "my laptop is slow",
        "don't climb the wall",
        "how do I use a drone?",
        "what is a hoverboard",
        "I have a meeting about the project",
        "I need to get to the airport",
        "why do people climb mountains?",
    ],
)
def test_ordinary_sentences_are_no_wishes(text: str) -> None:
    assert wish_in(text) is None


def test_the_right_gadget_for_the_job() -> None:
    assert gadget_for_job("Fix this Python function") is Gadget.LAPTOP
    assert gadget_for_job("help me write an email") is Gadget.LAPTOP
    assert gadget_for_job("What is recursion?") is Gadget.TABLET
    assert gadget_for_job("I'm tired today") is None


@pytest.mark.parametrize(
    ("text", "look"),
    [
        ("Go into emerald mode", "emerald"),
        ("Vicky, wear the copper colours!", "copper"),
        ("switch to the lime outfit", "lime"),
        ("Don't use lime mode", None),
        ("What is copper?", None),
        ("I bought a lime", None),
    ],
)
def test_colours_you_ask_for(text: str, look: str | None) -> None:
    assert look_in(text) == look
