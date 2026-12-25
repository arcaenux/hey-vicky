"""Is somebody speaking right now? And when is the sentence over?

Two small steps before the big model does anything:

1. `SpeechDetector` gives each block of sound a chance from 0 to 1 that it's speech.
   This is called *voice activity detection* (VAD). The model for it, Silero, has only
   2 MB, so it can run all the time.
2. `Recorder` collects the blocks from the first word until you pause.
"""

from collections import deque
from collections.abc import Callable
from pathlib import Path

import numpy as np

from vicky.voice.microphone import BLOCK, RATE

CONTEXT = 64  # Silero also wants to see the end of the block before
BLOCK_SECONDS = BLOCK / RATE

STARTS = 0.5  # above this chance, somebody started to speak
GOES_ON = 0.35  # it may drop to this between words
PAUSE_SECONDS = 0.8  # this much silence means "I'm done"
SHORT_PAUSE = 0.35  # with a judge: after this much silence we ask if you're done
LONG_PAUSE = 2.0  # with a judge: after this much, it's over, whatever the judge says
SHORTEST_SECONDS = 0.2  # shorter sounds are a cough or a click
LONGEST_SECONDS = 25.0
BEFORE_SECONDS = 0.35  # kept from before the start, or the first letter is missing


class SpeechDetector:
    """The Silero model."""

    def __init__(self, path: Path) -> None:
        import onnxruntime

        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 1  # tiny model: more threads only cost energy
        self._model = onnxruntime.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])
        self.reset()

    def reset(self) -> None:
        """Forget what came before."""
        self._memory = np.zeros((2, 1, 128), dtype=np.float32)
        self._context = np.zeros(CONTEXT, dtype=np.float32)

    def chance(self, block: np.ndarray) -> float:
        """How likely it is that this block contains speech."""
        sound = np.concatenate([self._context, block])[None]
        self._context = block[-CONTEXT:]
        chance, self._memory = self._model.run(
            None, {"input": sound, "state": self._memory, "sr": np.array(RATE, dtype=np.int64)}
        )
        return float(chance[0, 0])


class Recorder:
    """Cuts one spoken message out of the endless stream of blocks."""

    def __init__(self, judge: Callable[[np.ndarray], bool] | None = None) -> None:
        self.judge = judge  # hears if a sentence is complete (see turns.py)
        self._asked = False  # the judge was asked in this pause already
        self._before: deque = deque(maxlen=int(BEFORE_SECONDS / BLOCK_SECONDS))
        self.reset()

    def reset(self) -> None:
        """Throw away everything and wait for speech."""
        self._before.clear()
        self._blocks: list[np.ndarray] = []
        self._spoken = 0.0  # seconds with speech in them
        self._silent = 0.0  # seconds of silence at the end
        self._asked = False

    @property
    def speaking(self) -> bool:
        """True from the first word until the message is over."""
        return bool(self._blocks)

    def add(self, block: np.ndarray, chance: float) -> np.ndarray | None:
        """Take the next block. Returns the whole message when you've finished it."""
        if not self._blocks:
            self._before.append(block)
            if chance >= STARTS:
                self._blocks = list(self._before)
                self._spoken = BLOCK_SECONDS
            return None
        self._blocks.append(block)
        if chance >= GOES_ON:
            self._spoken += BLOCK_SECONDS
            self._silent = 0.0
            self._asked = False
        else:
            self._silent += BLOCK_SECONDS
        too_long = len(self._blocks) * BLOCK_SECONDS >= LONGEST_SECONDS
        return self.finish() if too_long or self._is_over() else None

    def _is_over(self) -> bool:
        """Have you said everything? Without a judge, only the length of the pause counts."""
        if self.judge is None:
            return self._silent >= PAUSE_SECONDS
        if self._silent >= SHORT_PAUSE and not self._asked:
            self._asked = True  # once per pause is enough
            return self.judge(np.concatenate(self._blocks))
        return self._silent >= LONG_PAUSE

    def finish(self) -> np.ndarray | None:
        """End the message now. None if there was hardly any speech."""
        blocks, spoken = self._blocks, self._spoken
        self.reset()
        return np.concatenate(blocks) if blocks and spoken >= SHORTEST_SECONDS else None
