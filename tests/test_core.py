"""Tests for the core (Companion) and the chat commands, with a fake brain."""

from pathlib import Path

from vicky.brain import FALLBACK_LINE
from vicky.chat import handle_command, show_reply
from vicky.core import MAX_HISTORY, Companion
from vicky.persona import Persona


class FakeStream:
    """Pretends to be a ReplyStream: yields fixed pieces, records the messages."""

    def __init__(self, messages: list[dict], pieces: list[str], provider: str | None) -> None:
        self.messages = messages
        self.pieces = pieces
        self.provider = provider

    def __iter__(self):
        return iter(self.pieces)


class FakeBrain:
    """A stand-in for ask_stream that remembers what it was asked."""

    def __init__(self, pieces=("Hi", " there"), provider: str | None = "groq") -> None:
        self.pieces = list(pieces)
        self.provider = provider
        self.calls: list[list[dict]] = []

    def __call__(self, messages: list[dict]) -> FakeStream:
        self.calls.append(messages)
        return FakeStream(messages, self.pieces, self.provider)


def make_companion(tmp_path: Path, brain: FakeBrain) -> Companion:
    character = tmp_path / "character.md"
    character.write_text("You are Vicky, friend of [USER_NAME].", encoding="utf-8")
    return Companion(Persona("Ari", character_path=character), stream_fn=brain)


def test_reply_streams_and_remembers(tmp_path: Path) -> None:
    brain = FakeBrain()
    companion = make_companion(tmp_path, brain)

    assert list(companion.reply("hello")) == ["Hi", " there"]
    assert companion.history == [
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "Hi there"},
    ]
    assert companion.last_provider == "groq"


def test_system_prompt_comes_first_with_language(tmp_path: Path) -> None:
    brain = FakeBrain()
    companion = make_companion(tmp_path, brain)

    list(companion.reply("Spanish mode"))
    sent = brain.calls[0]
    assert sent[0]["role"] == "system"
    assert "friend of Ari" in sent[0]["content"]
    assert "Current language: Spanish" in sent[0]["content"]
    assert sent[1] == {"role": "user", "content": "Spanish mode"}


def test_history_is_trimmed(tmp_path: Path) -> None:
    brain = FakeBrain()
    companion = make_companion(tmp_path, brain)

    for i in range(30):
        list(companion.reply(f"message {i}"))

    assert len(companion.history) <= MAX_HISTORY
    assert companion.history[0]["role"] == "user"
    assert companion.history[-1]["role"] == "assistant"
    # The newest messages survive; the oldest are dropped.
    assert {"role": "user", "content": "message 29"} in companion.history
    assert {"role": "user", "content": "message 0"} not in companion.history
    # The model gets the system prompt plus the trimmed history.
    assert len(brain.calls[-1]) <= MAX_HISTORY + 1


def test_fallback_line_is_not_saved(tmp_path: Path) -> None:
    brain = FakeBrain(pieces=[FALLBACK_LINE], provider=None)
    companion = make_companion(tmp_path, brain)

    list(companion.reply("hello?"))
    assert companion.history == [{"role": "user", "content": "hello?"}]
    assert companion.last_provider is None


def test_commands(tmp_path: Path) -> None:
    companion = make_companion(tmp_path, FakeBrain(provider="gemini"))

    assert handle_command(companion, "hello") is None  # not a command
    assert "No reply" in handle_command(companion, "/provider")
    list(companion.reply("Japanese mode"))

    assert "gemini" in handle_command(companion, "/provider")
    assert "Japanese" in handle_command(companion, "/LANG")
    assert "New conversation" in handle_command(companion, "/reset")
    list(companion.reply("hi again"))
    assert "Fresh start" in handle_command(companion, "/new")
    assert companion.history == []
    assert handle_command(companion, "/quit") == "QUIT"
    assert "Unknown command" in handle_command(companion, "/dance")


class InterruptedStream(FakeStream):
    """A reply cut short by Ctrl+C: sends its pieces, then the interrupt arrives."""

    def __iter__(self):
        yield from self.pieces
        raise KeyboardInterrupt


def test_reply_closed_early_keeps_what_was_shown(tmp_path: Path) -> None:
    companion = make_companion(tmp_path, FakeBrain(pieces=["Once ", "upon ", "a time"]))

    reply = companion.reply("tell me a story")
    next(reply)
    next(reply)
    reply.close()  # what happens when the listener stops halfway

    assert companion.history == [
        {"role": "user", "content": "tell me a story"},
        {"role": "assistant", "content": "Once upon "},
    ]


def test_ctrl_c_keeps_what_was_shown(tmp_path: Path, capsys) -> None:
    companion = make_companion(tmp_path, FakeBrain())
    companion.stream_fn = lambda messages: InterruptedStream(messages, ["Once ", "upon "], "groq")

    show_reply(companion, "tell me a story")

    assert "Once upon  (interrupted)" in capsys.readouterr().out
    assert companion.history[-1] == {"role": "assistant", "content": "Once upon "}
    # The next message is a normal turn: roles alternate again.
    companion.stream_fn = FakeBrain()
    list(companion.reply("what were you saying?"))
    assert [m["role"] for m in companion.history] == ["user", "assistant"] * 2


def test_interrupt_before_any_text_saves_no_reply(tmp_path: Path) -> None:
    companion = make_companion(tmp_path, FakeBrain())
    companion.stream_fn = lambda messages: InterruptedStream(messages, [], None)

    show_reply(companion, "hello?")
    assert companion.history == [{"role": "user", "content": "hello?"}]


def test_interrupted_fallback_line_is_not_saved(tmp_path: Path) -> None:
    companion = make_companion(tmp_path, FakeBrain(pieces=[FALLBACK_LINE], provider=None))

    reply = companion.reply("hello?")
    next(reply)
    reply.close()
    assert companion.history == [{"role": "user", "content": "hello?"}]
