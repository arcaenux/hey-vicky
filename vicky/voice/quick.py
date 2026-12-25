"""Vicky's quick voices: the Supertonic model.

It needs about half the time of Kokoro, so she speaks without pauses on a slower
computer. It also speaks Japanese. Like Kokoro, it runs on this computer only.
"""

from pathlib import Path

import numpy as np

from vicky.config import VoiceSettings
from vicky.voice.kokoro import PAUSE, Sound

LANGUAGES = {"English": "en", "Spanish": "es", "Japanese": "ja"}
STEPS = 5  # the sound gets cleaner with every step, but each one takes time
LOUDER = 1.3  # makes it as loud as Kokoro

QUICK = "quick:"  # these voices are called "quick:F1" and so on


def without_silence(sound: np.ndarray, rate: int) -> np.ndarray:
    """Cut off the quiet start and end. This model adds up to half a second of it."""
    loud = np.flatnonzero(np.abs(sound) > 0.012)
    if not len(loud):
        return sound
    edge = int(rate * 0.05)  # soft letters such as "h" need a little room
    return sound[max(0, loud[0] - edge) : loud[-1] + edge]


class QuickVoice:
    """The loaded model, ready to speak."""

    languages = set(LANGUAGES)

    def __init__(self, folder: Path, settings: VoiceSettings, voice: str) -> None:
        from supertonic import TTS  # slow to load, so only when we need it

        self._model = TTS(model_dir=folder, auto_download=False)
        self._speed = settings.speed
        self.choose_voice(voice)

    def choose_voice(self, name: str) -> bool:
        """Use another voice. False if it belongs to the other model."""
        if not name.startswith(QUICK):
            return False
        self._style = self._model.get_voice_style(name.removeprefix(QUICK))
        return True

    def make_sound(self, text: str, language: str) -> Sound | None:
        """Turn a sentence into sound, or None if she can't speak this language."""
        if language not in LANGUAGES:
            return None
        sound, _ = self._model.synthesize(
            text,
            voice_style=self._style,
            lang=LANGUAGES[language],
            total_steps=STEPS,
            speed=self._speed,
        )
        rate = self._model.sample_rate
        sound = without_silence(sound.reshape(-1), rate)
        sound = np.clip(sound * LOUDER, -1, 1).astype(np.float32)
        return Sound(np.concatenate([sound, np.zeros(int(rate * PAUSE), np.float32)]), rate)
