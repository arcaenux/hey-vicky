"""Are you done, or only thinking about the next word?

Waiting for a fixed pause has two problems: a short pause cuts you off, a long one makes
her slow. People listen to *how* a sentence ends. The Smart Turn model (8 MB) does the
same: it hears the last 8 seconds and says how likely it is that you've finished.

The model doesn't want the sound itself but a picture of it, a *mel spectrogram*: for
every hundredth of a second, how strong each of 80 pitches is. `picture_of()` makes it.
"""

from pathlib import Path

import numpy as np

from vicky.voice.microphone import RATE

LISTENS_TO = 8 * RATE  # numbers of sound the model wants, no more and no less
WINDOW = 400  # each column of the picture looks at 25 milliseconds
STEP = 160  # and the next column starts 10 milliseconds later
PITCHES = 80


def mel_filters() -> np.ndarray:
    """80 overlapping bands of pitch: narrow for deep sounds, wide for high ones, like our ears."""
    # The mel scale: even steps up to 1000 Hz, then steps that grow.
    even, bend, growth = 200 / 3, 1000 / (200 / 3), np.log(6.4) / 27
    highest = bend + np.log(RATE / 2 / 1000) / growth
    mels = np.linspace(0, highest, PITCHES + 2)
    edges = np.where(mels >= bend, 1000 * np.exp(growth * (mels - bend)), even * mels)
    low, middle, high = (edges[i : i + PITCHES, None] for i in range(3))
    pitches = np.linspace(0, RATE / 2, WINDOW // 2 + 1)[None]
    rising, falling = (pitches - low) / (middle - low), (high - pitches) / (high - middle)
    return np.maximum(0, np.minimum(rising, falling)) * 2 / (high - low)


FILTERS = mel_filters()
FADE = np.hanning(WINDOW + 1)[:-1]  # soft edges, so that cutting the sound adds no clicks


def picture_of(sound: np.ndarray) -> np.ndarray:
    """The mel spectrogram of the last 8 seconds, exactly as the model learned it."""
    sound = sound[-LISTENS_TO:]
    sound = np.concatenate([np.zeros(LISTENS_TO - len(sound)), sound])
    sound = (sound - sound.mean()) / np.sqrt(sound.var() + 1e-7)  # loud or soft: no matter
    padded = np.pad(sound, WINDOW // 2, mode="reflect")
    columns = np.lib.stride_tricks.sliding_window_view(padded, WINDOW)[::STEP][: LISTENS_TO // STEP]
    strength = np.abs(np.fft.rfft(columns * FADE, axis=1)) ** 2
    picture = np.log10(np.maximum(FILTERS @ strength.T, 1e-10))
    picture = np.maximum(picture, picture.max() - 8)
    return ((picture + 4) / 4).astype(np.float32)


class TurnJudge:
    """The Smart Turn model."""

    def __init__(self, path: Path) -> None:
        import onnxruntime

        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 1
        self._model = onnxruntime.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])

    def finished(self, sound: np.ndarray) -> bool:
        """True if this sounds like the end of what you wanted to say."""
        return self._model.run(None, {"input_features": picture_of(sound)[None]})[0].item() > 0.5
