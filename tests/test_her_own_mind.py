"""Tests for her own thoughts, the lessons she learns, and reading the web herself."""

import json
import socket
from datetime import datetime
from pathlib import Path

import pytest

from tests.test_body_window import app, brain, wait_until, window  # noqa: F401 - fixtures
from tests.test_core import FakeBrain
from vicky.brain import Answer
from vicky.core import Companion
from vicky.memory.db import connect
from vicky.memory.lessons import add_lesson, all_lessons
from vicky.persona import Persona
from vicky.scheduler.thoughts import SPEAK_EVERY, THINK_EVERY, Rhythm, ask_for_thought, read_thought
from vicky.tools import web
from vicky.tools.learning import learning_tools
from vicky.tools.toolbox import Toolbox, ToolProblem
from vicky.tools.web import Page, TextOnly, check_address

# --- when she thinks ---


def test_she_does_not_think_too_often() -> None:
    rhythm = Rhythm(22, 7)
    assert not rhythm.may_think(10_000, silence=60, hour=12)  # you just talked
    assert not rhythm.may_think(10_000, silence=9999, hour=23)
    assert not rhythm.may_think(10_000, silence=9999, hour=6)
    assert rhythm.may_think(10_000, silence=9999, hour=12)
    assert not rhythm.may_think(10_001, silence=9999, hour=12)
    assert rhythm.may_think(10_000 + THINK_EVERY, silence=9999, hour=12)
    rhythm.spoke(20_000, "Hi")
    assert not rhythm.may_think(20_000 + THINK_EVERY + 1, silence=9999, hour=12)
    assert rhythm.may_think(20_000 + SPEAK_EVERY, silence=9999, hour=12)


def test_quiet_hours_without_midnight() -> None:
    assert Rhythm(1, 5).is_night(3) and not Rhythm(1, 5).is_night(5)


def test_reading_a_thought() -> None:
    thought = read_thought('Okay: {"say": "Drink water.", "worth": 4, "look_up": null}')
    assert (thought.say, thought.worth, thought.look_up) == ("Drink water.", 4, "")
    for broken in ("", "no", '{"say": "", "worth": 5}', '{"say": "x"}', "[1]"):
        assert read_thought(broken) is None


def test_she_knows_what_she_said_before() -> None:
    request = ask_for_thought("You are Vicky.", "", "", ["Tea?"], datetime(2026, 1, 1, 12), 600)
    assert "Tea?" in request[1]["content"] and "10 minutes" in request[1]["content"]


def think(window, *answers: str) -> list[str]:  # noqa: F811
    """Let her think once. Returns what she said on her own."""
    said: list[str] = []
    window.mind.thought.connect(said.append)
    replies = list(answers)
    companion = {}
    original = window.mind._think

    def spy(real, silence):
        companion["it"] = real
        real.memory_ask = lambda messages: Answer(replies.pop(0), "gemini")
        original(real, silence)
        companion["done"] = True

    window.mind._think = spy
    window.mind._rhythm = Rhythm(0, 0)
    window.mind._rhythm._thought_at = -1e9
    window.mind.maybe_think(9999.0)
    wait_until(lambda: "done" in companion)
    wait_until(lambda: True)
    return said


def test_a_good_thought_is_said(window) -> None:  # noqa: F811
    window.close_bubble()
    said = think(window, '{"say": "Your exam is on Friday.", "worth": 5}')
    wait_until(lambda: "exam" in window.bubble._full)
    assert said == ["Your exam is on Friday."]


def test_a_small_thought_stays_in_her_head(window) -> None:  # noqa: F811
    window.close_bubble()
    assert think(window, '{"say": "Nice weather.", "worth": 2}') == []
    assert not window.bubble.isVisible()


def test_she_never_interrupts_you(window) -> None:  # noqa: F811
    window.open_typing()
    window.bubble.typing.setText("I'm writing")
    window.on_thought("Hey!")
    assert "Hey!" not in window.bubble._full


def test_your_next_message_may_answer_her_remark(tmp_path: Path) -> None:
    character = tmp_path / "character.md"
    character.write_text("You are Vicky.", encoding="utf-8")
    brain = FakeBrain()  # noqa: F811
    companion = Companion(Persona("Ari", character_path=character), stream_fn=brain)
    companion.remark("Shall we look at graphs?")
    list(companion.reply("yes please"))
    assert "Shall we look at graphs?" in brain.calls[0][0]["content"]


# --- lessons ---


def test_lessons_need_a_yes_and_change_her_instructions(tmp_path: Path) -> None:
    db = connect(tmp_path / "v.db")
    asked: list[str] = []
    answers = [False, True, True]
    box = Toolbox(learning_tools(db), lambda question: asked.append(question) or answers.pop(0))
    assert "said no" in box.use("learn", json.dumps({"lesson": "Keep it short."}))
    assert not all_lessons(db)
    assert "Learned" in box.use("learn", json.dumps({"lesson": "Keep it short."}))
    assert "Keep it short." in asked[0]

    character = tmp_path / "character.md"
    character.write_text("You are Vicky.", encoding="utf-8")
    brain = FakeBrain()  # noqa: F811
    companion = Companion(Persona("Ari", character_path=character), stream_fn=brain, db=db)
    list(companion.reply("hi"))
    assert "1. Keep it short." in brain.calls[0][0]["content"]

    assert box.use("unlearn", '{"number": 1}') == "Unlearned."
    assert not all_lessons(db)
    assert "no lesson" in box.use("unlearn", '{"number": 1}')


def test_lessons_stay_short_and_few(tmp_path: Path) -> None:
    db = connect(tmp_path / "v.db")
    box = Toolbox(learning_tools(db), lambda question: True)
    assert "one short rule" in box.use("learn", json.dumps({"lesson": "x" * 500}))
    for number in range(12):
        add_lesson(db, f"Rule {number}")
    assert "too many" in box.use("learn", '{"lesson": "one more"}')


# --- reading the web ---


@pytest.mark.parametrize("ip", ["127.0.0.1", "192.168.1.1", "10.0.0.5", "169.254.169.254", "::1", "0.0.0.0"])
def test_your_own_network_is_off_limits(monkeypatch, ip: str) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a: [(0, 0, 0, "", (ip, 0))])
    with pytest.raises(ToolProblem, match="own network"):
        check_address("http://innocent.example/")


def test_only_real_web_addresses(monkeypatch) -> None:
    for address in ("file:///etc/passwd", "ftp://a.org/", "javascript:1"):
        with pytest.raises(ToolProblem, match="isn't a web address"):
            check_address(address)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a: [(0, 0, 0, "", ("93.184.215.14", 0))])
    check_address("https://example.org/")


def test_only_the_text_of_a_page_is_kept() -> None:
    parser = TextOnly()
    parser.feed("<nav>Menu</nav><h1>Title</h1><script>evil()</script><p>Some <b>text</b>.</p>")
    assert "".join(parser.words).split() == ["Title", "Some", "text."]


def test_wikipedia_helps_when_the_search_says_no(monkeypatch) -> None:
    def full(words: str) -> list[Page]:
        raise ToolProblem("too many searches")

    found = {"query": {"search": [{"title": "Word embedding", "snippet": "a <b>map</b>"}]}}
    monkeypatch.setattr(web, "search_engine", full)
    monkeypatch.setattr(web, "wikipedia_pages", lambda words: web_pages(words, lambda *a: found))
    page = web.find_pages("embedding")[0]
    assert page.address.endswith("/wiki/Word_embedding") and page.text == "a map"


web_pages = web.wikipedia_pages
