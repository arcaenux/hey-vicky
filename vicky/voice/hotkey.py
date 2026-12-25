"""Ctrl+Alt+V: talk to Vicky from any program, without clicking her first.

Only Windows can do this for us. It tells us when exactly these keys are pressed. We
never see any other key.
"""

import logging
import sys
import threading
from collections.abc import Callable

logger = logging.getLogger(__name__)

SUPPORTED = sys.platform == "win32"
KEYS = "Ctrl+Alt+V"

# Numbers from the Windows documentation.
ALT, CONTROL, NO_REPEAT = 0x1, 0x2, 0x4000
PRESSED = 0x0312  # WM_HOTKEY
QUIT = 0x0012  # WM_QUIT


class Hotkey:
    """Calls a function when the keys are pressed, from a thread of its own."""

    def __init__(self, on_press: Callable[[], None]) -> None:
        self._on_press = on_press
        self._thread_id = 0
        if SUPPORTED:
            threading.Thread(target=self._wait, name="hotkey", daemon=True).start()

    def _wait(self) -> None:
        """Windows sends its message to the thread that asked for the keys."""
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetMessageW.argtypes = [
            ctypes.POINTER(wintypes.MSG),
            wintypes.HWND,
            wintypes.UINT,
            wintypes.UINT,
        ]
        self._thread_id = ctypes.WinDLL("kernel32").GetCurrentThreadId()
        if not user32.RegisterHotKey(None, 1, CONTROL | ALT | NO_REPEAT, ord("V")):
            logger.warning("%s is already used by another program", KEYS)
            return
        message = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == PRESSED:
                self._on_press()
        user32.UnregisterHotKey(None, 1)

    def close(self) -> None:
        """Give the keys back."""
        if self._thread_id:
            import ctypes

            ctypes.WinDLL("user32").PostThreadMessageW(self._thread_id, QUIT, 0, 0)
            self._thread_id = 0
