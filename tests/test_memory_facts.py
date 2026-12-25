"""Tests for fact extraction: parsing, merging, blocking, and the core's upkeep."""

from pathlib import Path

import pytest

from tests.test_core import FakeBrain
from tests.test_memory_summaries import FakeMemoryBrain
from vicky.core import Companion
from vicky.memory import facts
from vicky.memory.db import connect
from vicky.persona import Persona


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


def texts(db) -> list[str]:
    return [row["text"] for row in facts.list_facts(db)]


# --- parsing --------------------------------------------------------------


def test_parse_good_json() -> None:
    reply = '[{"text": "Has a cat named Pixel", "category": "person", "replaces": null}]'
    assert facts.parse_facts(reply, set()) == [
        {"text": "Has a cat named Pixel", "category": "person", "replaces": None}
    ]


def test_parse_json_inside_code_fences() -> None:
    reply = '```json\n[{"text": "Likes tea", "category": "preference"}]\n```'
    assert facts.parse_facts(reply, set())[0]["text"] == "Likes tea"


@pytest.mark.parametrize(
    "reply",
    ["not json at all", "[{broken json", '{"text": "an object, not a list"}', ""],
)
def test_parse_bad_output_gives_nothing(reply: str) -> None:
    assert facts.parse_facts(reply, set()) == []


def test_parse_cleans_up_items() -> None:
    reply = """[
        {"text": "  Likes   long walks ", "category": "HOBBY"},
        {"text": ""},
        {"category": "goal"},
        "just a string",
        {"text": "%s"},
        {"text": "Exam moved to Friday", "category": "event", "replaces": 7},
        {"text": "Exam is hard", "category": "event", "replaces": 999}
    ]""" % ("x" * 300)
    parsed = facts.parse_facts(reply, known_ids={7})
    assert parsed == [
        {"text": "Likes long walks", "category": "other", "replaces": None},
        {"text": "Exam moved to Friday", "category": "event", "replaces": 7},
        {"text": "Exam is hard", "category": "event", "replaces": None},  # 999 isn't known
    ]


# --- saving and merging ---------------------------------------------------


def test_duplicates_are_merged(db) -> None:
    first = facts.save_fact(db, "Likes green tea", "preference")
    second = facts.save_fact(db, "likes green tea.", "preference")
    assert first == second
    assert texts(db) == ["Likes green tea"]


def test_update_replaces_old_fact(db) -> None:
    old = facts.save_fact(db, "Has an exam on Thursday", "event")
    facts.save_fact(db, "Has an exam on Friday", "event", replaces=old)
    assert texts(db) == ["Has an exam on Friday"]


@pytest.mark.parametrize(
    "text",
    [
        "Earns a salary of 3000 a month",
        "Has a debt with their brother",
        "Banks with Example Bank",
        "Card number is 4111111111111111",
        "Their password is hunter2",
        "Is saving up for a car with their savings account",
    ],
)
def test_money_and_accounts_are_never_stored(db, text: str) -> None:
    assert facts.save_fact(db, text, "other") is None
    assert texts(db) == []


@pytest.mark.parametrize(
    "text",
    ["Has a Python exam on Friday", "Sister Mia visits this weekend", "Feels anxious about exams"],
)
def test_normal_facts_are_not_blocked(text: str) -> None:
    assert not facts.is_blocked(text)


def test_request_lists_known_facts(db) -> None:
    facts.save_fact(db, "Likes tea", "preference")
    request = facts.build_extraction_request(
        [{"role": "user", "content": "I adopted a cat"}], facts.list_facts(db), "Ari"
    )
    content = request[0]["content"]
    assert "id 1: Likes tea" in content
    assert "Ari: I adopted a cat" in content
    assert "{known_facts}" not in content


# --- the core runs extraction after a reply ---------------------------------


def test_core_extracts_facts_after_reply(db, persona) -> None:
    memory = FakeMemoryBrain(text='[{"text": "Has a cat named Pixel", "category": "person"}]')
    companion = Companion(persona, stream_fn=FakeBrain(), db=db, memory_ask=memory)

    list(companion.reply("My cat is called Pixel and she is grumpy"))
    companion.after_reply()

    assert texts(db) == ["Has a cat named Pixel"]
    row = db.execute("SELECT source_message_id FROM facts").fetchone()
    assert row["source_message_id"] is not None


def test_core_skips_short_messages(db, persona) -> None:
    memory = FakeMemoryBrain(text='[{"text": "should not be saved"}]')
    companion = Companion(persona, stream_fn=FakeBrain(), db=db, memory_ask=memory)

    list(companion.reply("ok thanks"))
    companion.after_reply()
    assert memory.requests == []


def test_core_checks_each_exchange_once(db, persona) -> None:
    memory = FakeMemoryBrain(text="[]")
    companion = Companion(persona, stream_fn=FakeBrain(), db=db, memory_ask=memory)

    list(companion.reply("I started learning the guitar this week"))
    companion.after_reply()
    companion.after_reply()
    assert len(memory.requests) == 1


def test_no_extraction_after_fallback_line(db, persona) -> None:
    memory = FakeMemoryBrain(text='[{"text": "x"}]')
    companion = Companion(persona, stream_fn=FakeBrain(provider=None), db=db, memory_ask=memory)

    list(companion.reply("I started learning the guitar this week"))
    companion.after_reply()
    assert memory.requests == []


def test_summaries_drop_money_sentences(db, persona) -> None:
    memory = FakeMemoryBrain(text="Ari has an exam on Friday. Ari earns a salary of 2800. Mia visits soon.")
    companion = Companion(persona, stream_fn=FakeBrain(), db=db, memory_ask=memory)
    for i in range(2):
        list(companion.reply(f"message {i}"))
    companion.end_session()

    row = db.execute("SELECT text FROM summaries").fetchone()
    assert row["text"] == "Ari has an exam on Friday. Mia visits soon."
