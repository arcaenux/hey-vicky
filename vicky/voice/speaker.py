"""Speak sentences in order, without making anybody wait.

Three threads work like a small factory:

- the *maker* turns the next sentence into sound,
- the *player* plays the sound that is ready,
- and a *starter* downloads and loads the model once.

While the player speaks sentence 1, the maker already works on sentence 2.

Every sentence is reported when it starts, also when there is no sound for it (voice
off, still downloading, broken, a language she can't speak). So the bubble always gets
its words, and the rest of the program needs no special cases.
"""

import itertools
import logging
import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

from vicky.voice.kokoro import Sound
from vicky.voice.sentences import Sentence
from vicky.voice.soundcard import SoundCard

logger = logging.getLogger(__name__)

BLOCK_SECONDS = 0.03  # sound is played in small blocks, so "stop" works at once
LOUD = 0.16  # this loud means "mouth wide open"


class Engine(Protocol):
    """Anything that can turn text into sound. Another voice model would fit here."""

    def make_sound(self, text: str, language: str) -> Sound | None:
        """The sound of a sentence, or None if this language isn't possible."""

    def choose_voice(self, name: str) -> bool:
        """Use another voice from now on. False if this engine doesn't have it."""


# Prepares the engine for a voice. It also gets a function to report the download.
MakeEngine = Callable[[Callable[[int], None], str], Engine]


@dataclass(frozen=True)
class Job:
    """One sentence on its way through the factory."""

    order: int  # which "stop" it belongs to; older ones are thrown away
    turn: int
    sentence: Sentence | None  # None = the end of the reply
    language: str = ""
    on_made: Callable[[], None] | None = None  # only for a rehearsal: it's ready


# What waits for the maker. Queues with priorities give out the smallest item first, so
# talking (1) comes before rehearsing (2). The number keeps equal ones in order.
@dataclass(order=True)
class Waiting:
    """A job, and how urgent it is."""

    urgency: int
    number: int
    job: Job | None = field(compare=False)


class Speaker:
    """Vicky's mouth. All public methods return at once."""

    def __init__(self, make_engine: MakeEngine | None = None, card: SoundCard | None = None) -> None:
        self._make_engine = make_engine
        self._card = card or SoundCard()
        self._engine: Engine | None = None
        self._voice = ""  # a voice you chose; empty = the engine's own
        self._pace = 0.5  # seconds of work for one second of sound, measured while she talks
        self._loading = False
        self._waiting_is_useless = False  # True during a download: that takes minutes
        self._closing = False
        self._order = 0
        self._rehearsal = 0  # like _order, but for rehearsals
        self._numbers = itertools.count()
        # Sounds that were made in advance: (language, text) -> sound.
        self._ready: dict[tuple[str, str], Sound] = {}
        self._to_make: queue.PriorityQueue[Waiting] = queue.PriorityQueue()
        self._to_play: queue.Queue[tuple[Job, Sound | None] | None] = queue.Queue()
        self._threads: list[threading.Thread] = []
        self.on = False
        # How loud she is right now, from 0 to 1. None = there is no sound to follow.
        self.loudness: float | None = None
        self.making = False  # True while the model works; then the drawing slows down a bit

    def start(
        self,
        on_started: Callable[[int, str, float], None],
        on_finished: Callable[[int], None],
        on_news: Callable[[str, int], None],
        on: bool = True,
    ) -> None:
        """Begin working. The three functions are called from other threads.

        on_started(turn, text, seconds): this sentence starts now (0 s = no sound)
        on_finished(turn): the whole reply was spoken
        on_news(what, percent): "downloading", "loading", "ready" or "broken"
        """
        self._on_started, self._on_finished, self._on_news = on_started, on_finished, on_news
        for work in (self._make_loop, self._play_loop):
            thread = threading.Thread(target=work, name=work.__name__, daemon=True)
            thread.start()
            self._threads.append(thread)
        self.set_on(on)

    # --- called by the window ---

    def set_on(self, on: bool) -> None:
        """Switch the voice on or off. The model is loaded the first time it's on."""
        self.on = on
        if on and self._make_engine and self._engine is None and not self._loading:
            self._loading = True
            threading.Thread(target=self._prepare, name="voice_starter", daemon=True).start()

    def choose_voice(self, name: str) -> None:
        """Speak with another voice. If it needs another model, that is loaded."""
        self._voice = name
        self.forget_rehearsal()  # those sounds have the old voice
        if self._engine and not self._engine.choose_voice(name):
            self._engine = None
            self.set_on(self.on)

    def say(self, turn: int, sentence: Sentence, language: str) -> None:
        """Put a sentence at the end of the line."""
        self._put(1, Job(self._order, turn, sentence, language))

    def end(self, turn: int) -> None:
        """No more sentences in this reply."""
        self._put(1, Job(self._order, turn, None))

    def rehearse(
        self, sentences: list[Sentence], language: str, on_made: Callable[[], None] | None = None
    ) -> None:
        """Make these sounds in advance. Saying them later starts at once.

        `on_made` is called from another thread, once for every sentence.
        """
        for sentence in sentences:
            self._put(2, Job(self._rehearsal, 0, sentence, language, on_made or (lambda: None)))

    def forget_rehearsal(self) -> None:
        """Throw away everything that was made in advance."""
        self._rehearsal += 1
        self._ready.clear()

    def takes(self, sentence: Sentence) -> float:
        """How many seconds it will probably take until you hear this sentence."""
        if not (self.on and self._engine):
            return 0.0
        return self._pace * len(sentence.spoken) / 15  # people say about 15 letters a second

    def knows(self, sentence: Sentence, language: str) -> bool:
        """Is the sound of this sentence ready?"""
        return (language, sentence.spoken) in self._ready

    def _put(self, urgency: int, job: Job | None) -> None:
        self._to_make.put(Waiting(urgency, next(self._numbers), job))

    def stop(self) -> None:
        """Be quiet at once, and forget everything that was waiting."""
        self._order += 1
        self.loudness = None

    def close(self) -> None:
        """Stop for good."""
        self._closing = True
        self.stop()
        self._put(0, None)
        for thread in self._threads:
            thread.join(timeout=3)

    # --- the starter ---

    def _prepare(self) -> None:
        """Download the model if needed, and load it."""
        try:
            started = time.monotonic()
            engine, voice = None, None
            while voice != self._voice:  # you may choose another one while it loads
                voice = self._voice
                if engine is None or not engine.choose_voice(voice):
                    engine = self._make_engine(self._report_download, voice)
            self._engine = engine
            logger.info("Voice ready after %.1f s", time.monotonic() - started)
        except Exception:  # noqa: BLE001 - without a voice she can still write
            logger.exception("Couldn't get the voice ready")
        self._waiting_is_useless = False
        self._loading = False
        if not self._closing:
            self._on_news("ready" if self._engine else "broken", 100)

    def _report_download(self, percent: int) -> None:
        if self._closing:
            raise InterruptedError("Vicky is closing")  # ends the download
        self._waiting_is_useless = percent < 100
        self._on_news("downloading", percent)

    # --- the maker ---

    def _make_loop(self) -> None:
        while (job := self._to_make.get().job) is not None:
            if job.on_made:
                self._rehearse(job)
                continue
            while self._loading and self.on and not self._waiting_is_useless and self._current(job):
                time.sleep(0.02)  # the model is ready in a few seconds
            self._to_play.put((job, self._make(job)))
        self._to_play.put(None)

    def _rehearse(self, job: Job) -> None:
        """Make a sound for later."""
        while self._loading and self.on and not self._closing and job.order == self._rehearsal:
            time.sleep(0.05)  # here a download is worth waiting for
        if job.order != self._rehearsal or self._closing:
            return
        sound = self._ready.get((job.language, job.sentence.spoken))
        if sound is None and self.on and self._engine and job.sentence.spoken:
            sound = self._use_engine(job)
        if sound is not None and job.order == self._rehearsal:
            self._ready[job.language, job.sentence.spoken] = sound
        job.on_made()

    def _current(self, job: Job) -> bool:
        return job.order == self._order

    def _make(self, job: Job) -> Sound | None:
        """The sound for a sentence, or None if there is nothing to hear."""
        if not (self.on and job.sentence and job.sentence.spoken and self._current(job)):
            return None
        known = self._ready.get((job.language, job.sentence.spoken))
        return known or (self._use_engine(job) if self._engine else None)

    def _use_engine(self, job: Job) -> Sound | None:
        engine = self._engine
        started = time.monotonic()
        self.making = True
        try:
            sound = engine.make_sound(job.sentence.spoken, job.language)
        except Exception:  # noqa: BLE001 - one bad sentence must not silence her for good
            logger.exception("Couldn't speak a sentence")
            return None
        finally:
            self.making = False
        if sound is not None:
            took = time.monotonic() - started
            self._pace += 0.4 * (took / sound.seconds - self._pace)
            # Below 1.0 is good: she makes sound faster than she speaks it.
            logger.info("Voice: %.1f s of sound in %.1f s (%.2f)", sound.seconds, took, took / sound.seconds)
        return sound

    # --- the player ---

    def _play_loop(self) -> None:
        while (item := self._to_play.get()) is not None:
            job, sound = item
            if not self._current(job):
                continue
            try:
                self._play(job, sound)
            except Exception:  # noqa: BLE001 - for example: no speakers connected
                logger.exception("Couldn't play the sound")
                self._card.close()
        self._card.close()

    def _play(self, job: Job, sound: Sound | None) -> None:
        if job.sentence is None:
            self.loudness = None
            try:
                self._card.finish()
            finally:
                self._on_finished(job.turn)
            return
        if sound is None or not self.on:
            self.loudness = None
            self._on_started(job.turn, job.sentence.text, 0.0)
            return

        self._on_started(job.turn, job.sentence.text, sound.seconds)
        step = int(sound.rate * BLOCK_SECONDS)
        heard: list[float] = []
        for start in range(0, len(sound.samples), step):
            if not self._current(job) or not self.on:
                self.loudness = None
                self._card.stop_now()
                return
            block = sound.samples[start : start + step]
            self._card.play(block, sound.rate)
            # You hear a block a moment after we hand it over. The mouth has to wait
            # just as long, or it would move before the sound.
            heard.append(loudness_of(block))
            late = int(self._card.delay / BLOCK_SECONDS)
            self.loudness = heard[-1 - late] if late < len(heard) else 0.0


def loudness_of(block: np.ndarray) -> float:
    """How loud a block is, from 0 to 1: the average size of the wave."""
    return min(1.0, float(np.sqrt(np.mean(block**2))) / LOUD)
