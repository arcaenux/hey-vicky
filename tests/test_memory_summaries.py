"""Tests for session summaries, with a fake brain and a temporary database."""

from pathlib import Path

import pytest

from tests.test_core import FakeBrain
from vicky.brain import FALLBACK_LINE, Answer
from vicky.config import load_memory_providers
from vicky.core import Companion
from vicky.memory import log, summaries
from vicky.memory.db import connect
from vicky.persona import Persona


class FakeMemoryBrain:
    """Stands in for ask_for_memory: returns a fixed Answer, records requests."""

    def __init__(self, text: str = "Ari talked about cats.", provider: str | None = "gemini"):
        self.answer = Answer(text=text, provider=provider)
        self.requests: list[list[dict]] = []

    def __call__(self, messages: list[dict]) -> Answer:
        self.requests.append(messages)
        return self.answer


@pytest.fixture
def db(tmp_path: Path):
    conn = connect(tmp_path / "vicky.db")
    yield conn
    conn.close()


@pytest.fixture
def persona(tmp_path: Path) -> Persona:
    character = tmp_path / "character.md"
    character.write_text("You are Vicky.", encoding="utf-8")
    return Persona("Ari", character_path=character)


def chat(companion: Companion, turns: int) -> None:
    """Have `turns` exchanges (2 messages each), running upkeep after each."""
    for i in range(turns):
        list(companion.reply(f"message {i}"))
        companion.after_reply()


def test_transcript_and_request(db) -> None:
    log.save_message(db, "s1", "user", "I adopted a cat")
    log.save_message(db, "s1", "assistant", "Congrats!")
    rows = summaries.unsummarized(db, "s1")

    assert summaries.format_transcript(rows, "Ari") == "Ari: I adopted a cat\nVicky: Congrats!"
    request = summaries.build_summary_request(rows, "Ari")
    assert request[0]["role"] == "user"
    assert "Ari: I adopted a cat" in request[0]["content"]
    assert "{conversation}" not in request[0]["content"]


def test_summary_after_twenty_messages(db, persona) -> None:
    memory = FakeMemoryBrain()
    companion = Companion(persona, stream_fn=FakeBrain(), db=db, memory_ask=memory)

    chat(companion, 9)  # 18 messages: not yet
    assert memory.requests == []
    chat(companion, 1)  # 20 messages: summarize

    assert len(memory.requests) == 1
    assert summaries.latest_summary(db) == "Ari talked about cats."
    assert summaries.unsummarized(db, companion.session_id) == []


def test_end_session_summarizes_the_rest(db, persona) -> None:
    memory = FakeMemoryBrain()
    companion = Companion(persona, stream_fn=FakeBrain(), db=db, memory_ask=memory)
    chat(companion, 2)  # 4 messages

    companion.end_session()
    assert summaries.latest_summary(db) == "Ari talked about cats."


def test_short_session_is_not_summarized(db, persona) -> None:
    memory = FakeMemoryBrain()
    companion = Companion(persona, stream_fn=FakeBrain(), db=db, memory_ask=memory)
    chat(companion, 1)  # 2 messages: too short to bother

    companion.end_session()
    assert memory.requests == []


def test_new_session_summarizes_the_old_one(db, persona) -> None:
    memory = FakeMemoryBrain()
    companion = Companion(persona, stream_fn=FakeBrain(), db=db, memory_ask=memory)
    chat(companion, 2)
    old_id = companion.session_id

    companion.new_session()
    row = db.execute("SELECT session_id FROM summaries").fetchone()
    assert row["session_id"] == old_id


def test_failed_summary_is_not_saved(db, persona) -> None:
    memory = FakeMemoryBrain(text=FALLBACK_LINE, provider=None)
    companion = Companion(persona, stream_fn=FakeBrain(), db=db, memory_ask=memory)
    chat(companion, 2)

    companion.end_session()
    assert summaries.latest_summary(db) is None
    assert len(summaries.unsummarized(db, companion.session_id)) == 4  # retried later


def test_memory_provider_order() -> None:
    env = {
        "PROVIDER_ORDER": "groq, gemini",
        "MEMORY_PROVIDER_ORDER": "gemini, groq",
        "GROQ_API_KEY": "k",
        "GROQ_BASE_URL": "https://g",
        "GROQ_MODEL": "m",
        "GEMINI_API_KEY": "k",
        "GEMINI_BASE_URL": "https://m",
        "GEMINI_MODEL": "m",
    }
    assert [p.name for p in load_memory_providers(env)] == ["gemini", "groq"]
    env["MEMORY_PROVIDER_ORDER"] = ""
    assert [p.name for p in load_memory_providers(env)] == ["groq", "gemini"]
