"""Where the other windows are, so she can climb on them. Only if you switch it on.

This asks Windows for the *position and size* of windows, and nothing else: no titles,
no contents, no pictures of the screen. On other systems the list is empty.
"""

import ctypes
import logging
import os
import sys

logger = logging.getLogger(__name__)

# Numbers from the Windows documentation.
FRAME_BOUNDS = 9  # DWMWA_EXTENDED_FRAME_BOUNDS: the visible edge, without the shadow
CLOAKED = 14  # DWMWA_CLOAKED: hidden, for example on another virtual desktop
EXTENDED_STYLE = -20  # GWL_EXSTYLE
TOOL_WINDOW = 0x80  # small helper windows, such as Vicky herself
SEE_THROUGH = 0x20  # clicks go through it: usually an invisible overlay

SUPPORTED = sys.platform == "win32"

# (number of the window, left, top, right, bottom) in real screen pixels
Rect = tuple[int, int, int, int, int]


def window_rects() -> list[Rect]:
    """All normal, visible windows of other programs, from front to back."""
    if not SUPPORTED:
        return []
    try:
        return _ask_windows()
    except (OSError, AttributeError):
        logger.exception("Couldn't get the positions of the windows")
        return []


def _ask_windows() -> list[Rect]:
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    dwmapi = ctypes.WinDLL("dwmapi")
    # Tell ctypes what each function expects. Without this, 64-bit values get cut off.
    for name in ("IsWindowVisible", "IsIconic"):
        getattr(user32, name).argtypes = [wintypes.HWND]
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    found: list[Rect] = []

    def look(window, _) -> bool:
        """Windows calls this once for every window, starting with the front one."""
        if not user32.IsWindowVisible(window) or user32.IsIconic(window):
            return True  # True = go on with the next one
        if user32.GetWindowLongW(window, EXTENDED_STYLE) & (TOOL_WINDOW | SEE_THROUGH):
            return True
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
        hidden = wintypes.DWORD()
        dwmapi.DwmGetWindowAttribute(window, CLOAKED, ctypes.byref(hidden), 4)
        if owner.value == os.getpid() or hidden.value:
            return True
        rect = wintypes.RECT()
        failed = dwmapi.DwmGetWindowAttribute(window, FRAME_BOUNDS, ctypes.byref(rect), ctypes.sizeof(rect))
        if not failed and rect.right - rect.left > 100 and rect.bottom - rect.top > 80:
            found.append((int(window), rect.left, rect.top, rect.right, rect.bottom))
        return True

    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(look)
    user32.EnumWindows(callback, 0)
    return found
