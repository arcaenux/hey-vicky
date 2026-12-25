"""The microphone. It's only open while Vicky may listen."""

from collections.abc import Callable

import numpy as np

RATE = 16_000  # numbers per second; enough for speech, and what the models expect
BLOCK = 512  # numbers per block: 0.032 seconds


class Microphone:
    """Hands over the sound in small blocks while it's open."""

    def __init__(self) -> None:
        self._stream = None

    def open(self, on_block: Callable[[np.ndarray], None]) -> None:
        """Start listening. `on_block` is called from the sound system's own thread."""
        import sounddevice  # looks for the sound system, so only when we need it

        def heard(block, count, moment, status) -> None:
            on_block(block[:, 0].copy())  # copy: the sound system reuses its memory

        self.close()
        self._stream = sounddevice.InputStream(
            RATE, blocksize=BLOCK, channels=1, dtype="float32", callback=heard
        )
        self._stream.start()

    def close(self) -> None:
        """Stop listening. Windows then shows the microphone as free again."""
        if self._stream is not None:
            self._stream.close()
            self._stream = None
