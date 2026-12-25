"""From sound to text: speech recognition with the Parakeet model.

Parakeet (from NVIDIA) knows 25 European languages, English and Spanish among them, and
writes capitals and punctuation too. It runs on this computer. The sound is never saved
and never sent anywhere; only the text goes to the core, just like typed text.
"""

import re
from pathlib import Path

import numpy as np

from vicky.voice.microphone import RATE

# Speech recognition writes her name in many ways.
NAME = r"(?:v|b)i(?:c|ck|k|kk|cc)(?:y|i|ie|ey|e)"
CALLED_FIRST = re.compile(rf"^\W*(?:(?:hey|hi|hello|ok|okay|oye|hola|yo)\W+)?{NAME}\b\W*", re.I)
CALLED_LAST = re.compile(rf"\W+{NAME}\W*$", re.I)

YES = {"yes", "yeah", "yep", "yes please", "sure", "do it", "sí", "si"}
NO = {"no", "nope", "no thanks", "don't", "cancel"}


class Hearing:
    """The loaded model."""

    def __init__(self, folder: Path) -> None:
        import onnx_asr
        import onnxruntime

        options = onnxruntime.SessionOptions()
        options.enable_cpu_mem_arena = False  # don't hold on to memory in between
        self._model = onnx_asr.load_model(
            "nemo-parakeet-tdt-0.6b-v3", folder, quantization="int8", sess_options=options
        )

    def write_down(self, sound: np.ndarray) -> str:
        """What was said."""
        return self._model.recognize(sound, sample_rate=RATE).strip()


def said_to_her(text: str) -> str | None:
    """The message without her name, or None if she wasn't called.

    "Vicky, what time is it?" -> "what time is it?". Only her name -> "".
    """
    if match := CALLED_FIRST.match(text):
        return text[match.end() :].strip()
    if match := CALLED_LAST.search(text):
        return text[: match.start()].strip()
    return None


def yes_or_no(text: str) -> bool | None:
    """A clear yes or no, or None. "Yes, but..." isn't clear, so it doesn't count."""
    words = re.sub(r"[^\w' ]", "", text.lower().replace("’", "'")).strip()
    if words in YES:
        return True
    return False if words in NO else None
