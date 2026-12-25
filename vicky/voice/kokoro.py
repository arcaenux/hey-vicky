"""Vicky's voice: the Kokoro model turns a sentence into sound.

Kokoro is a small text-to-speech model (82 million numbers; the model that writes
her replies has billions). It works in two steps: first the text becomes *phonemes*,
signs for how it sounds ("hey" -> "hˈA"), then the model turns those into a sound wave.
It runs on the normal processor (CPU), so no graphics card is needed.
"""

import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from vicky.config import VoiceSettings
from vicky.voice.files import MODEL, VOICES

logger = logging.getLogger(__name__)

# The voices in her menu. More names: huggingface.co/hexgrad/Kokoro-82M, file VOICES.md.
VOICE_CHOICES = {
    "af_heart": "Heart (warm)",
    "af_bella": "Bella (bright)",
    "af_heart+af_bella": "Heart and Bella mixed",
    "quick:F1": "Quick voice 1",
    "quick:F2": "Quick voice 2",
    "quick:F3": "Quick voice 3",
    "quick:F4": "Quick voice 4",
    "quick:F5": "Quick voice 5",
}

PAUSE = 0.14  # seconds of silence after a sentence, like taking a breath


@dataclass(frozen=True)
class Sound:
    """A sound wave: many numbers between -1 and 1, `rate` of them for each second."""

    samples: np.ndarray
    rate: int

    @property
    def seconds(self) -> float:
        """How long it takes to play."""
        return len(self.samples) / self.rate


def load_engine_early() -> None:
    """Load the engine that runs the model. Must happen before Qt is loaded.

    On Windows, Qt brings its own copy of a Microsoft library that the engine needs
    as well. If Qt's copy is loaded first, the engine can refuse to start.
    """
    try:
        import onnxruntime  # noqa: F401 - loading it is all we want
    except ImportError:
        logger.exception("The voice engine can't be loaded; Vicky will only write")


class KokoroVoice:
    """The loaded model, ready to speak."""

    def __init__(self, folder: Path, settings: VoiceSettings) -> None:
        from kokoro_onnx import Kokoro  # slow to load, so only when we need it

        self._model = Kokoro(str(folder / MODEL.name), str(folder / VOICES.name))
        self._speed = settings.speed
        # Which voice and which pronunciation rules belong to each language.
        # Japanese isn't here: these rules read its characters badly, so she writes it.
        self._languages = {
            "English": (self._style(settings.english), "en-us"),
            "Spanish": (self._style(settings.spanish), "es"),
        }

    @property
    def languages(self) -> set[str]:
        """What she can speak with this model."""
        return set(self._languages)

    def choose_voice(self, name: str) -> bool:
        """Use another English voice. False if it belongs to the other model."""
        if ":" in name:
            return False
        self._languages["English"] = (self._style(name), "en-us")
        return True

    def _style(self, name: str) -> np.ndarray:
        """Look up a voice. "af_heart+af_bella" gives a voice halfway between the two.

        A voice is just a list of numbers, so the average of two is a voice as well.
        """
        styles = [self._model.get_voice_style(part.strip()) for part in name.split("+")]
        return np.mean(styles, axis=0, dtype=np.float32)

    def make_sound(self, text: str, language: str) -> Sound | None:
        """Turn a sentence into sound, or None if she can't speak this language."""
        if language not in self._languages:
            return None
        style, rules = self._languages[language]
        samples, rate = self._model.create(text, voice=style, speed=self._speed, lang=rules)
        breath = np.zeros(int(rate * PAUSE), dtype=np.float32)
        return Sound(np.concatenate([samples.astype(np.float32), breath]), rate)
