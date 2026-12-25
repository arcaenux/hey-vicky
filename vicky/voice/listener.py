"""Vicky's ears: they open the microphone, wait for you to finish, and write it down.

Two ways to talk to her:
- **Once:** you press Talk (or the keys). The microphone opens, and closes again when
  you pause.
- **Always:** the microphone stays open, and she reacts to her name. Everything else is
  forgotten at once. Nothing of it is saved, logged or sent.

All the work happens on one thread of its own.
"""

import logging
import queue
import threading
from collections.abc import Callable
from typing import Protocol

import numpy as np

from vicky.voice.microphone import Microphone
from vicky.voice.speech_detector import BLOCK_SECONDS, Recorder

logger = logging.getLogger(__name__)

PATIENCE_SECONDS = 8.0  # after pressing Talk, without a word


class Detector(Protocol):
    """Anything that can tell speech from other sounds."""

    def chance(self, block: np.ndarray) -> float:
        """How likely it is that this block contains speech, from 0 to 1."""

    def reset(self) -> None:
        """Forget what came before."""


class Writer(Protocol):
    """Anything that can turn speech into text."""

    def write_down(self, sound: np.ndarray) -> str:
        """What was said."""


class Judge(Protocol):
    """Anything that can hear if a sentence is complete."""

    def finished(self, sound: np.ndarray) -> bool:
        """True if you're done talking."""


MakeEars = Callable[[Callable[[int], None]], tuple[Detector, Writer, Judge]]


class Listener:
    """Vicky's ears. All public methods return at once."""

    def __init__(self, make_ears: MakeEars | None = None, microphone: Microphone | None = None) -> None:
        self._make_ears = make_ears
        self._microphone = microphone or Microphone()
        self._ears: tuple[Detector, Writer, Judge] | None = None
        self._jobs: queue.Queue = queue.Queue()  # sounds and orders, in order
        self._recorder = Recorder()
        self._waited = 0.0
        self._open = False
        self._closing = False
        self._thread: threading.Thread | None = None
        self.on = False
        self.always = False
        self._once = False
        self._paused = False

    def start(
        self,
        on_heard: Callable[[str, bool], None],
        on_news: Callable[[str, int], None],
        on_open: Callable[[bool], None],
    ) -> None:
        """Begin working. The three functions are called from another thread.

        on_heard(text, asked): what you said. asked = you pressed Talk for it
        on_news(what, percent): "downloading", "ready", "broken" or "no microphone"
        on_open(is_open): the microphone was opened or closed
        """
        self._on_heard, self._on_news, self._on_open = on_heard, on_news, on_open
        self._thread = threading.Thread(target=self._work, name="ears", daemon=True)
        self._thread.start()

    # --- called by the window: each only leaves an order in the queue ---

    def set_on(self, on: bool) -> None:
        """May she hear you at all? The first time, the model is loaded."""
        self.on = on
        self._jobs.put(self._switch)

    def set_always(self, always: bool) -> None:
        """Listen for her name all the time, or only when you press Talk."""
        self.always = always
        self._jobs.put(self._switch)

    def listen_once(self) -> None:
        """You pressed Talk."""
        self._jobs.put(self._begin_once)

    def finish(self) -> None:
        """You pressed Done: don't wait for the pause."""
        self._jobs.put(self._finish_once)

    def cancel(self) -> None:
        """Forget what was said just now."""
        self._jobs.put(self._cancel_once)

    def pause(self, paused: bool) -> None:
        """While she speaks, she must not listen: she'd hear herself."""
        if paused != self._paused:
            self._paused = paused
            self._jobs.put(self._recorder.reset)

    def close(self) -> None:
        """Stop for good."""
        self._closing = True
        self._jobs.put(None)
        if self._thread:
            self._thread.join(timeout=3)

    # --- everything below runs on the thread ---

    def _work(self) -> None:
        while (job := self._jobs.get()) is not None:
            try:
                if callable(job):
                    job()
                else:
                    self._hear(job)
            except Exception:  # noqa: BLE001 - one problem must not make her deaf
                logger.exception("Something went wrong while listening")
                self._end_once("")
        self._microphone.close()

    def _switch(self) -> None:
        """Load the model if needed, then open or close the microphone."""
        if self.on and self._ears is None and self._make_ears:
            try:
                self._ears = self._make_ears(self._report_download)
                self._recorder.judge = self._ears[2].finished
                logger.info("Ears ready")
            except Exception:  # noqa: BLE001 - without ears you can still type
                logger.exception("Couldn't get the ears ready")
            if not self._closing:
                self._on_news("ready" if self._ears else "broken", 100)
        self._set_microphone()

    def _report_download(self, percent: int) -> None:
        if self._closing or not self.on:
            raise InterruptedError("Not needed any more")  # ends the download
        self._on_news("downloading", percent)

    def _set_microphone(self) -> None:
        """Open or close the microphone, depending on what is allowed right now."""
        wanted = self.on and self._ears is not None and (self._once or self.always)
        if wanted == self._open:
            return
        if wanted:
            self._recorder.reset()
            self._ears[0].reset()
            try:
                self._microphone.open(self._jobs.put)
            except Exception:  # noqa: BLE001 - no microphone, or Windows forbids it
                logger.exception("Couldn't open the microphone")
                self._once = self.always = False
                self._on_news("no microphone", 100)
                return
        else:
            self._microphone.close()
        self._open = wanted
        self._on_open(wanted)

    def _begin_once(self) -> None:
        if self._ears is None:
            return
        self._once, self._waited = True, 0.0
        self._recorder.reset()
        self._set_microphone()

    def _finish_once(self) -> None:
        if self._once:
            self._understand(self._recorder.finish())

    def _cancel_once(self) -> None:
        self._once = False
        self._recorder.reset()
        self._set_microphone()

    def _hear(self, block: np.ndarray) -> None:
        """One block of sound from the microphone."""
        if not self._open or self._ears is None or (self._paused and not self._once):
            return
        sound = self._recorder.add(block, self._ears[0].chance(block))
        if sound is not None:
            self._understand(sound)
        elif self._once and not self._recorder.speaking:
            self._waited += BLOCK_SECONDS
            if self._waited > PATIENCE_SECONDS:
                self._end_once("")

    def _understand(self, sound: np.ndarray | None) -> None:
        """Turn a finished message into text."""
        asked = self._once
        if asked:  # close the microphone first, then do the slow part
            self._once = False
            self._set_microphone()
        text = self._ears[1].write_down(sound) if sound is not None else ""
        if text or asked:
            self._on_heard(text, asked)

    def _end_once(self, text: str) -> None:
        if self._once:
            self._once = False
            self._set_microphone()
            self._on_heard(text, True)
