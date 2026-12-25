"""Tests for memory work on a background thread.

The fake memory brain here waits until the test says "go", so we decide
exactly what is still running. No test depends on lucky timing.
"""

import logging
import threading
from pathlib import Path

import pytest

from tests.test_core import FakeBrain
from vicky.brain import Answer
from vicky.chat import handle_command, not_from_memory_thread
from vicky.core import Companion
from vicky.memory import facts, log, summaries
from vicky.memory.db import connect
from vicky.persona import Persona

PIXEL = '[{"text": "Has a cat named Pixel", "category": "other"}]'


class SlowMemoryBrain:
    """A memory brain that doesn't answer until `go` is set."""

    def __init__(self, text: str = PIXEL) -> None:
        self.text = text
        self.started = threading.Event()
        self.go = threading.Event()
        self.thread_names: list[str] = []

    def __call__(self, messages: list[dict]) -> Answer:
        self.thread_names.append(threading.current_thread().name)
        self.started.set()
        assert self.go.wait(timeout=5), "the test forgot to say go"
        return Answer(text=self.text, provider="gemini")

    def go_soon(self) -> None:
        """Say go a moment from now, while the main thread is waiting."""
        threading.Timer(0.1, self.go.set).start()


@pytest.fixture
def memory() -> SlowMemoryBrain:
    return SlowMemoryBrain()


@pytest.fixture
def companion(tmp_path: Path, memory: SlowMemoryBrain):
    character = tmp_path / "character.md"
    character.write_text("You are Vicky.", encoding="utf-8")
    db = connect(tmp_path / "vicky.db")
    companion = Companion(
        Persona("Ari", character_path=character), stream_fn=FakeBrain(), db=db, memory_ask=memory
    )
    yield companion
    memory.go.set()
    companion.wait_for_upkeep()
    db.close()


def say(companion: Companion, text: str) -> None:
    """One message and reply, with the memory work started in the background."""
    list(companion.reply(text))
    companion.after_reply_in_background()


def test_chat_goes_on_while_memory_work_is_running(companion, memory) -> None:
    say(companion, "I have a cat named Pixel")
    assert memory.started.wait(timeout=5)

    # The memory brain still hasn't answered, but we can already chat.
    assert list(companion.reply("tell me a joke")) == ["Hi", " there"]
    assert facts.list_facts(companion.db) == []

    memory.go.set()
    assert [row["text"] for row in companion.memories()] == ["Has a cat named Pixel"]
    assert memory.thread_names[0].startswith("memory")


def test_memories_waits_for_the_work_to_finish(companion, memory) -> None:
    say(companion, "I have a cat named Pixel")
    memory.go_soon()
    assert "Pixel" in handle_command(companion, "/memories")


def test_forgetting_while_it_runs_leaves_nothing_behind(companion, memory) -> None:
    say(companion, "I have a cat named Pixel")
    memory.go_soon()
    assert "Forgotten" in handle_command(companion, "forget that", lambda question: True)

    companion.wait_for_upkeep()
    assert companion.memories() == []


def test_forget_all_while_it_runs_leaves_nothing_behind(companion, memory) -> None:
    say(companion, "I have a cat named Pixel")
    memory.go_soon()
    handle_command(companion, "/forget all", lambda question: True)

    companion.wait_for_upkeep()
    assert companion.memories() == []
    assert log.last_session_id(companion.db) is None


def test_new_conversation_does_not_mix_with_running_work(companion, memory) -> None:
    memory.text = "Ari talked about cats."  # used for the summary too
    for i in range(10):  # 20 messages: time for a summary
        list(companion.reply(f"message {i}"))
    old_session = companion.session_id
    companion.after_reply_in_background()
    memory.go_soon()
    companion.new_session()

    rows = companion.db.execute("SELECT session_id FROM summaries").fetchall()
    assert [row["session_id"] for row in rows] == [old_session]
    assert summaries.unsummarized(companion.db, old_session) == []


def test_errors_are_logged_and_the_chat_goes_on(companion, caplog) -> None:
    def broken(messages: list[dict]) -> Answer:
        raise RuntimeError("memory brain exploded")

    companion.memory_ask = broken
    say(companion, "I have a cat named Pixel")
    companion.wait_for_upkeep()

    assert "memory brain exploded" in caplog.text
    assert list(companion.reply("still there?")) == ["Hi", " there"]


def test_without_a_database_nothing_is_started(tmp_path: Path, memory) -> None:
    character = tmp_path / "character.md"
    character.write_text("You are Vicky.", encoding="utf-8")
    companion = Companion(Persona("Ari", character_path=character), stream_fn=FakeBrain(), memory_ask=memory)
    say(companion, "I have a cat named Pixel")
    companion.wait_for_upkeep()
    assert not memory.started.is_set()


def test_background_warnings_stay_out_of_the_terminal() -> None:
    record = logging.LogRecord("x", logging.WARNING, "f", 1, "slow", None, None)
    record.threadName = "MainThread"
    assert not_from_memory_thread(record)
    record.threadName = "memory_0"
    assert not not_from_memory_thread(record)
