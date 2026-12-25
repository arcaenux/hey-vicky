"""Tests for Vicky's voice. No sound card, no internet and no model are needed."""

import hashlib
import queue
import threading
import time
from pathlib import Path

import numpy as np
import pytest

from vicky.config import load_voice_settings
from vicky.voice import files
from vicky.voice.files import VoiceFile, download_files, missing_files
from vicky.voice.kokoro import Sound
from vicky.voice.sentences import Sentence, SentenceCutter, for_speaking
from vicky.voice.speaker import Speaker, loudness_of

RATE = 1000


def cut(text: str, size: int = 3) -> list[Sentence]:
    """Send a text in small pieces, the way a model does."""
    cutter = SentenceCutter()
    done = []
    for start in range(0, len(text), size):
        done += cutter.add(text[start : start + size])
    return done + cutter.finish()


# --- sentences ---


@pytest.mark.parametrize(
    "text",
    [
        "Hey Robin! How are you today? I fixed the bug, so we can go on.",
        "Try this:\n```python\nprint('hi')\n```\nDone! It prints hi.",
        "No full stop at all, " * 30,
        "x" * 700,
        "\n\n  Hello.\n",
        "",
    ],
)
def test_nothing_gets_lost(text: str) -> None:
    assert "".join(s.text for s in cut(text)) == text


def test_sentences_come_one_by_one() -> None:
    said = [s.spoken for s in cut("Hey Robin! I looked at your code today. It is really good.")]
    assert said == ["Hey Robin!", "I looked at your code today.", "It is really good."]


def test_numbers_and_short_sentences_stay_together() -> None:
    said = [s.spoken for s in cut("Hello there! Use Python 3.12 for this one. Yes. I am sure of it.")]
    assert said[1] == "Use Python 3.12 for this one."
    assert said[2] == "Yes. I am sure of it."


def test_the_first_sentence_does_not_wait_for_the_second() -> None:
    assert [s.text for s in SentenceCutter().add("Hey Robin! And")] == ["Hey Robin!"]


def test_japanese_marks_need_no_space() -> None:
    assert len(cut("こんにちは、ジョセフさん。今日はとてもいい天気ですね、散歩に行きましょうか。はい。")) == 3


def test_code_is_shown_but_not_spoken() -> None:
    spoken = [s.spoken for s in cut("Look at this:\n```python\nx = 1.\n```\nThat's all.")]
    assert [s for s in spoken if s] == ["Look at this:", "That's all."]


def test_signs_and_emoji_are_not_spoken() -> None:
    assert for_speaking("**Nice** work 🎉 see [the docs](https://a.b/c)") == "Nice work see the docs"
    assert for_speaking("- first `thing`") == "first thing"
    assert for_speaking("Open https://a.b/c now") == "Open the link now"
    assert for_speaking("🎉🎉 ...") == ""


# --- files ---


class FakeAnswer:
    def __init__(self, data: bytes, status: int) -> None:
        self.data, self.status = data, status

    def read(self, size: int) -> bytes:
        block, self.data = self.data[:4], self.data[4:]
        return block

    def __enter__(self):
        return self

    def __exit__(self, *error) -> None:
        pass


DATA = b"0123456789"
FILE = VoiceFile("voice.bin", 10, hashlib.sha256(DATA).hexdigest())


@pytest.fixture
def server(monkeypatch):
    """A pretend web server. Returns the list of ranges that were asked for."""
    asked = []

    def urlopen(request, timeout):
        wanted = request.get_header("Range")
        asked.append(wanted)
        start = int(wanted[6:-1]) if wanted else 0
        return FakeAnswer(DATA[start:], 206 if wanted else 200)

    monkeypatch.setattr(files.urllib.request, "urlopen", urlopen)
    return asked


def test_download(tmp_path: Path, server) -> None:
    percents = []
    download_files(tmp_path / "voice", percents.append, (FILE,))
    assert (tmp_path / "voice" / "voice.bin").read_bytes() == DATA
    assert percents == [40, 80, 100]
    assert missing_files(tmp_path / "voice", (FILE,)) == []


def test_a_broken_download_continues(tmp_path: Path, server) -> None:
    (tmp_path / "voice.bin.part").write_bytes(DATA[:6])
    download_files(tmp_path, lambda percent: None, (FILE,))
    assert server == ["bytes=6-"]
    assert (tmp_path / "voice.bin").read_bytes() == DATA


def test_a_damaged_file_is_refused(tmp_path: Path, server) -> None:
    (tmp_path / "voice.bin.part").write_bytes(b"wrong!")
    with pytest.raises(OSError, match="damaged"):
        download_files(tmp_path, lambda percent: None, (FILE,))
    assert list(tmp_path.iterdir()) == []


# --- settings ---


def test_voice_settings() -> None:
    settings = load_voice_settings({})
    assert (settings.on, settings.english, settings.speed) == (True, "af_heart", 1.0)
    settings = load_voice_settings({"VOICE": "Off", "VOICE_SPEED": "9", "VOICE_ENGLISH": "af_bella"})
    assert (settings.on, settings.english, settings.speed) == (False, "af_bella", 2.0)
    assert load_voice_settings({"VOICE_SPEED": "fast"}).speed == 1.0


# --- the speaker ---


class FakeVoice:
    """Makes 0.3 seconds of loud sound for every sentence."""

    def __init__(self, voice: str = "normal") -> None:
        self.voice = voice

    def choose_voice(self, name: str) -> bool:
        if name.startswith("quick:"):
            return False
        self.voice = name
        return True

    def make_sound(self, text: str, language: str) -> Sound | None:
        if language == "Japanese":
            return None
        if "broken" in text:
            raise RuntimeError("can't say this")
        return Sound(np.full(300, 0.5, dtype=np.float32), RATE)


class FakeCard:
    """A pretend sound card. With `gate` closed it's "still playing"."""

    delay = 0.0

    def __init__(self) -> None:
        self.blocks = 0
        self.stops = 0
        self.gate = threading.Event()
        self.gate.set()

    def play(self, block, rate) -> None:
        self.blocks += 1
        assert self.gate.wait(5)

    def finish(self) -> None:
        pass

    def stop_now(self) -> None:
        self.stops += 1

    def close(self) -> None:
        pass


class Talk:
    """A speaker plus everything it reported."""

    def __init__(self, make_engine=lambda progress, voice: FakeVoice(), on: bool = True) -> None:
        self.card = FakeCard()
        self.speaker = Speaker(make_engine, self.card)
        self.events: queue.Queue = queue.Queue()
        self.news: list = []
        self.speaker.start(
            lambda turn, text, seconds: self.events.put((text, seconds)),
            lambda turn: self.events.put("finished"),
            lambda what, percent: self.news.append((what, percent)),
            on,
        )

    def say(self, *texts: str, language: str = "English") -> None:
        for text in texts:
            self.speaker.say(1, Sentence(text, for_speaking(text)), language)
        self.speaker.end(1)

    def next(self):
        return self.events.get(timeout=5)


@pytest.fixture
def talks():
    made = []

    def make(*args, **kwargs) -> Talk:
        made.append(Talk(*args, **kwargs))
        return made[-1]

    yield make
    for talk in made:
        talk.card.gate.set()
        talk.speaker.close()


def test_sentences_are_spoken_in_order(talks) -> None:
    talk = talks()
    talk.say("One.", "Two.")
    assert [talk.next() for _ in range(3)] == [("One.", 0.3), ("Two.", 0.3), "finished"]
    assert talk.card.blocks == 20
    assert talk.news == [("ready", 100)]
    assert talk.speaker.loudness is None


def test_the_mouth_follows_the_sound(talks) -> None:
    talk = talks()
    seen = []
    talk.card.play = lambda block, rate: seen.append(talk.speaker.loudness)
    talk.say("One.")
    while talk.next() != "finished":
        pass
    assert seen[0] is None and seen[1:] == [1.0] * 9
    assert loudness_of(np.zeros(10, dtype=np.float32)) == 0.0


def test_words_arrive_without_any_sound(talks) -> None:
    for talk in (talks(on=False), talks(make_engine=None)):
        talk.say("One.", "🎉")
        assert [talk.next() for _ in range(3)] == [("One.", 0.0), ("🎉", 0.0), "finished"]
        assert talk.card.blocks == 0


def test_a_language_she_cannot_speak_is_written(talks) -> None:
    talk = talks()
    talk.say("こんにちは。", language="Japanese")
    assert talk.next() == ("こんにちは。", 0.0)


def test_one_broken_sentence_does_not_stop_the_rest(talks) -> None:
    talk = talks()
    talk.say("This is broken.", "Fine.")
    assert [talk.next() for _ in range(3)] == [("This is broken.", 0.0), ("Fine.", 0.3), "finished"]


def test_no_speakers_connected(talks) -> None:
    talk = talks()

    def no_card(block, rate) -> None:
        raise OSError("no output device")

    talk.card.play = no_card
    talk.say("One.", "Two.")
    assert [talk.next()[0] for _ in range(2)] == ["One.", "Two."]
    assert talk.next() == "finished"


def test_stop_is_quick_and_drops_the_rest(talks) -> None:
    talk = talks()
    talk.card.gate.clear()
    talk.say("One.", "Two.")
    assert talk.next() == ("One.", 0.3)
    talk.speaker.stop()
    talk.card.gate.set()
    talk.say("New.")
    assert [talk.next() for _ in range(2)] == [("New.", 0.3), "finished"]
    assert talk.card.stops == 1 and talk.card.blocks < 15


def test_switching_off_halfway_keeps_the_words(talks) -> None:
    talk = talks()
    talk.card.gate.clear()
    talk.say("One.", "Two.")
    talk.next()
    talk.speaker.set_on(False)
    talk.card.gate.set()
    assert talk.next() == ("Two.", 0.0)


def test_during_the_download_she_writes(talks) -> None:
    go_on = threading.Event()

    def slow(progress, voice):
        progress(0)
        go_on.wait(5)
        progress(100)
        return FakeVoice()

    talk = talks(slow)
    while not talk.news:
        time.sleep(0.001)
    talk.say("One.")
    assert talk.next() == ("One.", 0.0)
    go_on.set()
    while ("ready", 100) not in talk.news:
        time.sleep(0.001)
    assert talk.next() == "finished"
    talk.say("Two.")
    assert talk.next() == ("Two.", 0.3)


def test_a_model_that_cannot_load(talks) -> None:
    def broken(progress, voice):
        raise OSError("no internet")

    talk = talks(broken)
    talk.say("One.")
    assert talk.next() == ("One.", 0.0)
    assert talk.news == [("broken", 100)]


def test_a_voice_can_be_chosen_before_and_after_loading(talks) -> None:
    made = []

    def make(progress, voice):
        made.append(FakeVoice(voice))
        return made[-1]

    talk = talks(make, on=False)
    talk.speaker.choose_voice("early")
    talk.speaker.set_on(True)
    while not talk.news:
        time.sleep(0.001)
    assert made[0].voice == "early"
    talk.speaker.choose_voice("late")
    assert made[0].voice == "late" and len(made) == 1
    talk.speaker.choose_voice("quick:F1")  # belongs to another model
    while len(talk.news) < 2:
        time.sleep(0.001)
    assert made[1].voice == "quick:F1"
    talk.say("One.")
    assert talk.next() == ("One.", 0.3)


# --- practising ---


def test_practised_sentences_need_no_work_later(talks) -> None:
    talk = talks()
    made = []
    engine = FakeVoice()
    talk.say("Warm up.")
    while talk.next() != "finished":
        pass
    engine, talk.speaker._engine = talk.speaker._engine, engine
    calls = []
    original = engine.make_sound
    engine.make_sound = lambda text, language: calls.append(text) or original(text, language)
    talk.speaker._engine = engine
    line = Sentence("One.", "One.")
    talk.speaker.rehearse([line, line], "English", lambda: made.append(1))
    end = time.monotonic() + 5
    while len(made) < 2 and time.monotonic() < end:
        time.sleep(0.005)
    assert calls == ["One."] and talk.speaker.knows(line, "English")
    talk.say("One.")
    assert talk.next() == ("One.", 0.3)
    assert calls == ["One."]
    talk.speaker.choose_voice("other")
    assert not talk.speaker.knows(line, "English")  # it had the old voice


def test_a_long_first_sentence_starts_early() -> None:
    text = "That's a really good question, and I think the answer is to start small."
    assert [s.text for s in cut(text)][0] == "That's a really good question,"
    cutter = SentenceCutter(quick_start=False)
    assert cutter.add(text) == [] and cutter.finish()[0].text == text
