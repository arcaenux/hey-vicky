"""Tests for recall: which memories go into the system prompt."""

from datetime import datetime
from pathlib import Path

import pytest

from tests.test_core import FakeBrain
from vicky.core import Companion
from vicky.memory import facts, recall, summaries
from vicky.memory.db import connect
from vicky.persona import Persona, build_system_prompt


@pytest.fixture
def db(tmp_path: Path):
    conn = connect(tmp_path / "vicky.db")
    yield conn
    conn.close()


def add_facts(db, texts: list[str]) -> None:
    for text in texts:
        facts.save_fact(db, text, "other")


def test_keywords_skip_short_and_common_words() -> None:
    assert recall.keywords("How did the Python exam go?") == {"python", "exam"}


def test_matching_facts_come_first(db) -> None:
    add_facts(db, ["Likes green tea", "Has a Python exam on Friday", "Sister Mia visits"])
    assert recall.relevant_facts(db, "nervous about my exam", limit=1) == ["Has a Python exam on Friday"]


def test_without_matches_newest_facts_win(db) -> None:
    add_facts(db, [f"Fact number {i}" for i in range(8)])
    chosen = recall.relevant_facts(db, "hello", limit=3)
    assert chosen == ["Fact number 7", "Fact number 6", "Fact number 5"]


def test_only_a_few_facts_are_sent(db) -> None:
    add_facts(db, [f"Fact number {i}" for i in range(20)])
    section = recall.memory_section(db, "hello")
    assert section.count("\n- ") + 1 == recall.MAX_FACTS


def test_section_is_capped(db) -> None:
    add_facts(db, ["x" * 150 + f" {i}" for i in range(5)])
    summaries.save_summary(db, "s1", "y" * 2000, 1)
    section = recall.memory_section(db, "hello", max_chars=400)
    assert len(section) <= 400


def test_section_includes_latest_summary(db) -> None:
    summaries.save_summary(db, "s1", "Old talk.", 1)
    summaries.save_summary(db, "s2", "Ari studied recursion.", 2)
    assert "Last conversation, in short: Ari studied recursion." in recall.memory_section(db, "hi")


def test_empty_memory_gives_empty_section(db) -> None:
    assert recall.memory_section(db, "hi") == ""


def test_prompt_has_memory_block_only_when_there_are_memories(tmp_path: Path) -> None:
    character = tmp_path / "character.md"
    character.write_text("You are Vicky.", encoding="utf-8")
    now = datetime(2026, 12, 3, 10, 0)

    with_memories = build_system_prompt("Ari", now=now, character_path=character, memories="- Likes tea")
    assert "What you remember about Ari" in with_memories
    assert "- Likes tea" in with_memories
    without = build_system_prompt("Ari", now=now, character_path=character)
    assert "What you remember" not in without


def test_core_sends_relevant_memories(db, tmp_path: Path) -> None:
    character = tmp_path / "character.md"
    character.write_text("You are Vicky.", encoding="utf-8")
    add_facts(db, ["Has a cat named Pixel"])
    brain = FakeBrain()
    companion = Companion(Persona("Ari", character_path=character), stream_fn=brain, db=db)

    list(companion.reply("how is my cat doing?"))
    assert "Has a cat named Pixel" in brain.calls[0][0]["content"]
