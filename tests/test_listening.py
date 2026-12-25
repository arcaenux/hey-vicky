"""Tests for Vicky's ears. No microphone and no models are needed."""

import queue

import numpy as np
import pytest

from vicky.voice.hearing import said_to_her, yes_or_no
from vicky.voice.listener import Listener
from vicky.voice.microphone import BLOCK
from vicky.voice.speech_detector import BLOCK_SECONDS, Recorder
from vicky.voice.turns import picture_of

LOUD = np.ones(BLOCK, dtype=np.float32)  # in these tests, this is speech
QUIET = np.zeros(BLOCK, dtype=np.float32)


def blocks(seconds: float) -> int:
    return round(seconds / BLOCK_SECONDS)


# --- your words ---


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("Hey Vicky, what time is it?", "what time is it?"),
        ("Vicki. Open YouTube.", "Open YouTube."),
        ("Okay Vickie, stop", "stop"),
        ("What time is it, Vicky?", "What time is it"),
        ("Vicky!", ""),
        ("Hola Vicky, ¿qué tal?", "qué tal?"),
        ("Victory is ours.", None),
        ("I told Vicky about it yesterday.", None),
        ("The weather is nice.", None),
    ],
)
def test_her_name(text: str, message: str | None) -> None:
    assert said_to_her(text) == message


def test_only_a_clear_yes_counts() -> None:
    assert yes_or_no("Yes.") is True
    assert yes_or_no("Yes, please!") is True
    assert yes_or_no("No.") is False
    assert yes_or_no("Don’t!") is False
    for unclear in ("Yes, but not that one", "yesterday", "", "I don't know"):
        assert yes_or_no(unclear) is None


# --- cutting out a message ---


def feed(recorder: Recorder, seconds: float, block, chance: float):
    for _ in range(blocks(seconds)):
        if (sound := recorder.add(block, chance)) is not None:
            return sound
    return None


def test_a_message_ends_with_a_pause() -> None:
    recorder = Recorder()
    assert feed(recorder, 2, QUIET, 0.0) is None
    assert feed(recorder, 1, LOUD, 0.9) is None
    assert feed(recorder, 0.5, QUIET, 0.1) is None  # only taking a breath
    assert feed(recorder, 1, LOUD, 0.9) is None
    sound = feed(recorder, 2, QUIET, 0.1)
    assert sound.sum() / BLOCK == pytest.approx(blocks(1) * 2, abs=1)
    assert sound[0] == 0  # a bit from before the first word
    assert not recorder.speaking


def test_a_judge_ends_a_message_sooner_or_later() -> None:
    asked = []
    recorder = Recorder(lambda sound: asked.append(len(sound)) or len(asked) > 1)
    feed(recorder, 1, LOUD, 0.9)
    assert feed(recorder, 1.5, QUIET, 0.0) is None  # "I want to…": she waits
    assert len(asked) == 1  # asked once in this pause
    feed(recorder, 1, LOUD, 0.9)
    assert feed(recorder, 0.45, QUIET, 0.0) is not None  # complete: no long wait
    recorder = Recorder(lambda sound: False)
    feed(recorder, 1, LOUD, 0.9)
    assert feed(recorder, 2.2, QUIET, 0.0) is not None  # nobody waits forever


def test_the_picture_for_the_judge() -> None:
    tone = np.sin(np.arange(16_000) * 2 * np.pi * 1000 / 16_000)
    picture = picture_of(tone)
    assert picture.shape == (80, 800) and picture.dtype == np.float32
    assert picture[:, :690].max() < picture[:, 720:790].max()  # the sound is at the end
    strongest = picture[:, 750].argmax()
    assert 24 <= strongest <= 30  # 1000 Hz lies in one of these bands


def test_a_click_is_no_message() -> None:
    recorder = Recorder()
    recorder.add(LOUD, 0.9)
    assert feed(recorder, 3, QUIET, 0.0) is None


def test_nobody_can_talk_forever() -> None:
    assert feed(Recorder(), 40, LOUD, 0.9) is not None


# --- the ears ---


class FakeMicrophone:
    is_open = False
    broken = False

    def open(self, on_block) -> None:
        if self.broken:
            raise OSError("no microphone")
        self.is_open, self.on_block = True, on_block

    def close(self) -> None:
        self.is_open = False


class FakeDetector:
    def chance(self, block) -> float:
        return float(block[0])

    def reset(self) -> None:
        pass


class FakeWriter:
    def write_down(self, sound) -> str:
        return "hello there"


class FakeJudge:
    """Thinks that every sentence is complete."""

    def finished(self, sound) -> bool:
        return True


class Ears:
    """A listener plus everything it reported."""

    def __init__(self, make_ears=lambda progress: (FakeDetector(), FakeWriter(), FakeJudge())) -> None:
        self.microphone = FakeMicrophone()
        self.listener = Listener(make_ears, self.microphone)
        self.heard: queue.Queue = queue.Queue()
        self.news: queue.Queue = queue.Queue()
        self.listener.start(
            lambda text, asked: self.heard.put((text, asked)),
            lambda what, percent: self.news.put(what),
            lambda is_open: None,
        )

    def wait(self) -> None:
        """Until everything in the queue is done."""
        done = queue.Queue()
        self.listener._jobs.put(lambda: done.put(1))
        done.get(timeout=5)

    def speak(self, seconds: float = 1.0) -> None:
        for block, length in ((LOUD, seconds), (QUIET, 1.0)):
            for _ in range(blocks(length)):
                if self.microphone.is_open:
                    self.microphone.on_block(block)
        self.wait()


@pytest.fixture
def ears():
    made = Ears()
    yield made
    made.listener.close()


def test_the_microphone_stays_closed_until_you_ask(ears) -> None:
    ears.listener.set_on(True)
    ears.wait()
    assert ears.news.get_nowait() == "ready"
    assert not ears.microphone.is_open
    ears.listener.listen_once()
    ears.wait()
    assert ears.microphone.is_open
    ears.speak()
    assert ears.heard.get_nowait() == ("hello there", True)
    assert not ears.microphone.is_open  # and closed again


def test_switched_off_means_closed(ears) -> None:
    ears.listener.listen_once()
    ears.wait()
    assert not ears.microphone.is_open  # never switched on
    ears.listener.set_on(True)
    ears.listener.set_always(True)
    ears.wait()
    assert ears.microphone.is_open
    ears.listener.set_on(False)
    ears.wait()
    assert not ears.microphone.is_open


def test_always_listening_hears_message_after_message(ears) -> None:
    ears.listener.set_on(True)
    ears.listener.set_always(True)
    ears.wait()
    ears.speak()
    ears.speak()
    assert ears.heard.get_nowait() == ears.heard.get_nowait() == ("hello there", False)
    assert ears.microphone.is_open


def test_she_does_not_hear_herself(ears) -> None:
    ears.listener.set_on(True)
    ears.listener.set_always(True)
    ears.listener.pause(True)
    ears.wait()
    ears.speak()
    assert ears.heard.empty()
    ears.listener.pause(False)
    ears.speak()
    assert not ears.heard.empty()


def test_done_and_cancel(ears) -> None:
    ears.listener.set_on(True)
    ears.listener.listen_once()
    ears.wait()
    for _ in range(blocks(1)):
        ears.microphone.on_block(LOUD)
    ears.listener.finish()  # without waiting for the pause
    ears.wait()
    assert ears.heard.get_nowait() == ("hello there", True)
    ears.listener.listen_once()
    ears.wait()
    ears.listener.cancel()
    ears.wait()
    assert ears.heard.empty() and not ears.microphone.is_open


def test_silence_after_talk_gives_up(ears) -> None:
    ears.listener.set_on(True)
    ears.listener.listen_once()
    ears.wait()
    for _ in range(blocks(9)):
        ears.microphone.on_block(QUIET)
    ears.wait()
    assert ears.heard.get_nowait() == ("", True)
    assert not ears.microphone.is_open


def test_no_microphone_and_no_model() -> None:
    ears = Ears()
    ears.microphone.broken = True
    ears.listener.set_on(True)
    ears.listener.listen_once()
    ears.wait()
    assert [ears.news.get_nowait() for _ in range(2)] == ["ready", "no microphone"]
    ears.listener.close()

    def fails(progress):
        raise OSError("no internet")

    deaf = Ears(fails)
    deaf.listener.set_on(True)
    deaf.wait()
    assert deaf.news.get_nowait() == "broken"
    deaf.listener.close()
