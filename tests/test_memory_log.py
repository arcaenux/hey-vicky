"""Tests for the conversation log and resuming a session (temporary database)."""

from pathlib import Path

import pytest

from tests.test_core import FakeBrain
from vicky.core import MAX_HISTORY, Companion
from vicky.memory import log
from vicky.memory.db import connect
from vicky.persona import Persona


@pytest.fixture
def db(tmp_path: Path):
    """A fresh database for each test."""
    conn = connect(tmp_path / "vicky.db")
    yield conn
    conn.close()


@pytest.fixture
def persona(tmp_path: Path) -> Persona:
    character = tmp_path / "character.md"
    character.write_text("You are Vicky, friend of [USER_NAME].", encoding="utf-8")
    return Persona("Ari", character_path=character)


def test_save_and_read_back(db) -> None:
    log.save_message(db, "s1", "user", "hi")
    log.save_message(db, "s1", "assistant", "hello!")
    log.save_message(db, "s2", "user", "other session")

    assert log.recent_messages(db, "s1", 10) == [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "hello!"},
    ]
    assert log.last_session_id(db) == "s2"


def test_interrupted_reply_survives_a_restart(db, persona) -> None:
    companion = Companion(persona, stream_fn=FakeBrain(pieces=["Once ", "upon ", "a time"]), db=db)
    reply = companion.reply("tell me a story")
    next(reply)
    next(reply)
    reply.close()

    resumed = Companion.resume(persona, db, stream_fn=FakeBrain())
    assert resumed.history[-1] == {"role": "assistant", "content": "Once upon "}


def test_recent_messages_keeps_the_newest(db) -> None:
    for i in range(5):
        log.save_message(db, "s1", "user", f"m{i}")
    assert [m["content"] for m in log.recent_messages(db, "s1", 2)] == ["m3", "m4"]


def test_empty_log_has_no_last_session(db) -> None:
    assert log.last_session_id(db) is None


def test_session_ids_are_unique() -> None:
    assert log.new_session_id() != log.new_session_id()


def test_companion_saves_both_sides(db, persona) -> None:
    companion = Companion(persona, stream_fn=FakeBrain(), db=db)
    list(companion.reply("hello"))

    saved = log.recent_messages(db, companion.session_id, 10)
    assert saved == [
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "Hi there"},
    ]


def test_fallback_line_is_not_saved(db, persona) -> None:
    companion = Companion(persona, stream_fn=FakeBrain(provider=None), db=db)
    list(companion.reply("anyone there?"))
    saved = log.recent_messages(db, companion.session_id, 10)
    assert saved == [{"role": "user", "content": "anyone there?"}]


def test_resume_continues_last_session(db, persona) -> None:
    first = Companion(persona, stream_fn=FakeBrain(), db=db)
    list(first.reply("I'm learning SQLite"))

    # "Restart": a new Companion built from the same database.
    second = Companion.resume(persona, db, stream_fn=FakeBrain())
    assert second.session_id == first.session_id
    assert second.history[0] == {"role": "user", "content": "I'm learning SQLite"}


def test_resume_loads_at_most_max_history(db, persona) -> None:
    for i in range(MAX_HISTORY + 10):
        log.save_message(db, "s1", "user" if i % 2 == 0 else "assistant", f"m{i}")
    companion = Companion.resume(persona, db)
    assert len(companion.history) <= MAX_HISTORY
    assert companion.history[0]["role"] == "user"


def test_resume_with_empty_db_starts_new_session(db, persona) -> None:
    companion = Companion.resume(persona, db)
    assert companion.history == []
    assert companion.session_id


def test_new_session_keeps_old_one_in_db(db, persona) -> None:
    companion = Companion(persona, stream_fn=FakeBrain(), db=db)
    list(companion.reply("first chat"))
    old_id = companion.session_id

    companion.new_session()
    assert companion.session_id != old_id
    assert companion.history == []
    assert log.recent_messages(db, old_id, 10)[0]["content"] == "first chat"


def test_new_session_stays_new_after_a_restart(db, persona) -> None:
    companion = Companion(persona, stream_fn=FakeBrain(), db=db)
    list(companion.reply("first chat"))
    companion.new_session()

    restarted = Companion.resume(persona, db, stream_fn=FakeBrain())
    assert restarted.history == []

    list(restarted.reply("second chat"))
    again = Companion.resume(persona, db)
    assert again.history[0]["content"] == "second chat"
