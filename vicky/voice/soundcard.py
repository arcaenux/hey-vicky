"""Send sound to your speakers or headphones."""

import numpy as np


class SoundCard:
    """Plays small blocks of sound, one after the other."""

    def __init__(self) -> None:
        self._stream = None
        self._rate = 0
        self.delay = 0.0  # seconds between giving a block and hearing it

    def play(self, block: np.ndarray, rate: int) -> None:
        """Play a block. Waits when the sound card has enough for the moment."""
        if self._stream is None or rate != self._rate:
            self._open(rate)
        if self._stream.stopped:
            self._stream.start()
        self._stream.write(block)

    def _open(self, rate: int) -> None:
        import sounddevice  # looks for the sound system, so only when we need it

        self.close()
        # One channel is enough: her voice is the same on the left and on the right.
        self._stream = sounddevice.OutputStream(rate, channels=1, dtype="float32")
        self._rate = rate
        self.delay = self._stream.latency

    def finish(self) -> None:
        """Wait until everything was heard, then rest."""
        if self._stream is not None and not self._stream.stopped:
            self._stream.stop()

    def stop_now(self) -> None:
        """Silence at once: throw away what wasn't heard yet."""
        if self._stream is not None and not self._stream.stopped:
            self._stream.abort()

    def close(self) -> None:
        """Give the sound card back."""
        if self._stream is not None:
            self._stream.close()
            self._stream = None
