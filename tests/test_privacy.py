"""Privacy checks: what leaves the machine, and what never goes into git.

Only the current conversation and a few relevant memories may go to the model. These tests fill the memory with lots of data and check that
each request to the model stays small and only holds what it should.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

from tests.test_core import FakeBrain
from tests.test_memory_summaries import FakeMemoryBrain
from vicky.config import PROJECT_ROOT
from vicky.core import MAX_HISTORY, Companion
from vicky.memory import facts, log, recall
from vicky.memory.db import connect
from vicky.persona import Persona


@pytest.fixture
def busy_companion(tmp_path: Path):
    """A companion whose memory is full: 30 facts and an old 50-message session."""
    character = tmp_path / "character.md"
    character.write_text("You are Vicky.", encoding="utf-8")
    db = connect(tmp_path / "vicky.db")
    for i in range(30):
        facts.save_fact(db, f"Remembered fact number {i}", "other")
    for i in range(50):
        log.save_message(db, "old-session", "user" if i % 2 == 0 else "assistant", f"old message {i}")

    memory = FakeMemoryBrain(text="[]")
    companion = Companion(
        Persona("Ari", character_path=character), stream_fn=FakeBrain(), db=db, memory_ask=memory
    )
    companion.new_session()  # a new conversation; the old one stays in the database
    yield companion
    db.close()


def test_chat_request_holds_only_system_prompt_and_recent_history(busy_companion) -> None:
    for i in range(15):
        list(busy_companion.reply(f"new message {i}"))
    sent = busy_companion.stream_fn.calls[-1]

    assert sent[0]["role"] == "system"
    assert all(m["role"] in ("user", "assistant") for m in sent[1:])
    assert len(sent) <= MAX_HISTORY + 1
    # Nothing from the old session's log is sent.
    assert not any("old message" in m["content"] for m in sent)


def test_only_a_few_memories_go_into_the_system_prompt(busy_companion) -> None:
    list(busy_companion.reply("hello"))
    system = busy_companion.stream_fn.calls[-1][0]["content"]
    assert system.count("Remembered fact number") == recall.MAX_FACTS


def test_fact_extraction_sends_only_the_last_exchange(busy_companion) -> None:
    list(busy_companion.reply("first thing I said today"))
    busy_companion.after_reply()
    list(busy_companion.reply("I started learning the guitar this week"))
    busy_companion.after_reply()

    request = busy_companion.memory_ask.requests[-1][0]["content"]
    assert "guitar" in request
    assert "first thing I said today" not in request
    assert "old message" not in request


def test_gitignore_keeps_secrets_and_data_out() -> None:
    lines = (PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert ".env" in lines
    assert "data/*" in lines


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_no_data_or_env_files_are_tracked_by_git() -> None:
    result = subprocess.run(
        ["git", "ls-files"], cwd=PROJECT_ROOT, capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        pytest.skip("not inside a git repository")
    tracked = result.stdout.splitlines()
    assert ".env" not in tracked
    assert [path for path in tracked if path.startswith("data/")] == ["data/.gitkeep"]
    assert not any(path.endswith((".db", ".log")) for path in tracked)
