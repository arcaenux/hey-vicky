"""Tests for /memories, /forget and "forget that", with fake confirmations."""

from pathlib import Path

import pytest

from tests.test_core import FakeBrain
from tests.test_memory_summaries import FakeMemoryBrain
from vicky.chat import handle_command, is_forget_that
from vicky.core import Companion
from vicky.memory import facts, log, summaries
from vicky.memory.db import connect
from vicky.persona import Persona


def yes(question: str) -> bool:
    return True


def no(question: str) -> bool:
    return False


class RecordingConfirm:
    """Says yes or no, and remembers what it was asked."""

    def __init__(self, answer: bool) -> None:
        self.answer = answer
        self.questions: list[str] = []

    def __call__(self, question: str) -> bool:
        self.questions.append(question)
        return self.answer


@pytest.fixture
def companion(tmp_path: Path):
    character = tmp_path / "character.md"
    character.write_text("You are Vicky.", encoding="utf-8")
    db = connect(tmp_path / "vicky.db")
    yield Companion(Persona("Ari", character_path=character), stream_fn=FakeBrain(), db=db)
    db.close()


def add(companion: Companion, text: str) -> int:
    return facts.save_fact(companion.db, text, "other")


def stored(companion: Companion) -> list[str]:
    return [row["text"] for row in companion.memories()]


def test_memories_lists_facts_with_ids(companion) -> None:
    assert "don't remember" in handle_command(companion, "/memories")
    fact_id = add(companion, "Likes tea")
    assert f"#{fact_id} [other] Likes tea" in handle_command(companion, "/memories")


def test_forget_one_after_yes(companion) -> None:
    fact_id = add(companion, "Likes tea")
    confirm = RecordingConfirm(True)

    result = handle_command(companion, f"/forget {fact_id}", confirm)
    assert "Forgotten" in result
    assert "Likes tea" in confirm.questions[0]
    assert stored(companion) == []


def test_forget_one_keeps_it_after_no(companion) -> None:
    fact_id = add(companion, "Likes tea")
    assert "keeping it" in handle_command(companion, f"/forget {fact_id}", no)
    assert stored(companion) == ["Likes tea"]


def test_forget_bad_ids(companion) -> None:
    assert "no memory #42" in handle_command(companion, "/forget 42", yes)
    assert "Usage" in handle_command(companion, "/forget tea", yes)
    assert "Usage" in handle_command(companion, "/forget", yes)


def test_forget_all_wipes_everything(companion) -> None:
    add(companion, "Likes tea")
    list(companion.reply("hello there"))
    summaries.save_summary(companion.db, companion.session_id, "A chat.", 1)
    old_session = companion.session_id

    assert "nothing was deleted" in handle_command(companion, "/forget all", no)
    assert stored(companion) == ["Likes tea"]

    assert "wiped" in handle_command(companion, "/Forget  ALL", yes)
    assert stored(companion) == []
    assert summaries.latest_summary(companion.db) is None
    assert log.last_session_id(companion.db) is None
    assert companion.history == []
    assert companion.session_id != old_session


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("forget that", True),
        ("Forget that!", True),
        ("please forget it", True),
        ("forget it please.", True),
        ("don't forget that I have an exam", False),
        ("forget that I said that about Mia", False),  # longer request: Vicky answers it
        ("I always forget things", False),
    ],
)
def test_forget_that_detection(text: str, expected: bool) -> None:
    assert is_forget_that(text) is expected


def test_forget_that_removes_latest_fact(companion) -> None:
    add(companion, "Likes tea")
    add(companion, "Has a cat named Pixel")
    result = handle_command(companion, "forget that", yes)
    assert "Pixel" in result
    assert stored(companion) == ["Likes tea"]


def test_forget_that_with_nothing_stored(companion) -> None:
    assert "nothing" in handle_command(companion, "forget that", yes)


def test_forgotten_fact_is_not_recalled(companion) -> None:
    fact_id = add(companion, "Has a cat named Pixel")
    handle_command(companion, f"/forget {fact_id}", yes)

    list(companion.reply("how is my cat?"))
    assert "Pixel" not in companion.stream_fn.calls[-1][0]["content"]


# --- forgetting for real (Task 2.5.2) ---------------------------------------


def test_forgotten_detail_never_reaches_the_model_again(companion) -> None:
    list(companion.reply("I have a cat named Pixel"))
    message_id = log.messages_after(companion.db, companion.session_id, 0)[0]["id"]
    fact_id = facts.save_fact(companion.db, "Has a cat named Pixel", "other", message_id)
    summaries.save_summary(companion.db, companion.session_id, "Ari talked about Pixel.", message_id + 1)

    handle_command(companion, f"/forget {fact_id}", yes)
    list(companion.reply("how is my cat?"))
    assert "Pixel" not in str(companion.stream_fn.calls[-1])  # facts, summary and history

    # The same after a restart.
    restarted = Companion.resume(companion.persona, companion.db, stream_fn=FakeBrain())
    list(restarted.reply("and today?"))
    assert "Pixel" not in str(restarted.stream_fn.calls[-1])


def test_forgetting_then_quitting_does_not_summarize_the_old_chat(companion) -> None:
    companion.memory_ask = FakeMemoryBrain(text="Ari talked about Pixel.")
    for text in ("I have a cat named Pixel", "She is grumpy"):
        list(companion.reply(text))
    fact_id = add(companion, "Has a cat named Pixel")

    handle_command(companion, f"/forget {fact_id}", yes)
    companion.end_session()  # what /quit does
    restarted = Companion.resume(companion.persona, companion.db, memory_ask=companion.memory_ask)
    restarted.end_session()

    assert restarted.history == []
    assert companion.memory_ask.requests == []


def test_forget_keeps_summaries_from_before_the_fact(companion) -> None:
    db = companion.db
    old = log.save_message(db, "old", "user", "I like tea")
    summaries.save_summary(db, "old", "Ari likes tea.", old)
    source = log.save_message(db, "new", "user", "I have a cat named Pixel")
    fact_id = facts.save_fact(db, "Has a cat named Pixel", "other", source)
    summaries.save_summary(db, "new", "Ari talked about Pixel.", source)

    companion.forget(fact_id)
    texts = [row["text"] for row in db.execute("SELECT text FROM summaries ORDER BY id")]
    assert texts == ["Ari likes tea.", ""]  # blanked, not deleted
    assert summaries.unsummarized(db, "new") == []  # so it isn't summarized again


def test_forget_question_mentions_the_fresh_start(companion) -> None:
    fact_id = add(companion, "Likes tea")
    confirm = RecordingConfirm(False)
    handle_command(companion, f"/forget {fact_id}", confirm)
    handle_command(companion, "forget that", confirm)
    assert all("fresh conversation" in question for question in confirm.questions)


def test_saying_no_keeps_the_conversation(companion) -> None:
    list(companion.reply("hello there"))
    before = (companion.session_id, list(companion.history))
    fact_id = add(companion, "Likes tea")
    handle_command(companion, f"/forget {fact_id}", no)
    assert (companion.session_id, companion.history) == before


def test_chat_resumes_normally_after_forget_all(companion) -> None:
    for i in range(5):
        list(companion.reply(f"message {i}"))
    companion.new_session()
    handle_command(companion, "/forget all", yes)
    list(companion.reply("a new beginning"))  # message ids start at 1 again

    restarted = Companion.resume(companion.persona, companion.db)
    assert restarted.history[0]["content"] == "a new beginning"
