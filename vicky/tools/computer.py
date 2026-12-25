"""Tools for this computer: programs, websites, files, and music.

What keeps this safe:
- Files are only searched and opened in your own folders (Documents, Downloads, ...).
- Files that are programs or scripts are never opened, because opening means running.
- Nothing here can change, move or delete a file.
"""

import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import webbrowser
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

from vicky.tools.toolbox import Tool, ToolProblem

WINDOWS = sys.platform == "win32"
SEARCH_SECONDS = 4.0  # stop looking after this long
MOST_RESULTS = 8
SKIP = {"node_modules", "__pycache__", "venv", "site-packages", "$RECYCLE.BIN"}

# Opening one of these would run it.
PROGRAMS = {
    ".exe", ".msi", ".msix", ".appx", ".bat", ".cmd", ".com", ".scr", ".pif", ".ps1", ".psm1",
    ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".hta", ".jar", ".reg", ".lnk", ".url",
    ".cpl", ".msc", ".dll", ".sys", ".py", ".pyw", ".sh", ".desktop", ".run", ".appimage",
    ".inf", ".chm", ".scf", ".application", ".gadget", ".xll", ".iso", ".img", ".vhd",
}  # fmt: skip

SEARCH_PAGES = {
    "web": "https://duckduckgo.com/?q=",
    "youtube": "https://www.youtube.com/results?search_query=",
    "maps": "https://www.google.com/maps/search/",
    "images": "https://duckduckgo.com/?ia=images&iax=images&q=",
}

# The numbers of the media keys on a keyboard, from the Windows documentation.
MEDIA_KEYS = {
    "play_pause": 0xB3, "next": 0xB0, "previous": 0xB1,
    "volume_up": 0xAF, "volume_down": 0xAE, "mute": 0xAD,
}  # fmt: skip


# --- programs ---


@lru_cache(maxsize=1)
def installed_apps() -> dict[str, str]:
    """All programs in the start menu: name -> how to start it. Asked once per run."""
    if not WINDOWS:
        return _linux_apps()
    # Get-StartApps is the only way to see normal programs and Store apps in one list.
    answer = subprocess.run(
        [
            "powershell", "-NoProfile", "-NonInteractive", "-Command",
            "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
            "Get-StartApps | ConvertTo-Json -Compress",
        ],
        capture_output=True, timeout=20, check=True,
        creationflags=subprocess.CREATE_NO_WINDOW,  # no black window for a moment
    )  # fmt: skip
    apps = json.loads(answer.stdout.decode("utf-8", errors="replace"))
    apps = [apps] if isinstance(apps, dict) else apps
    return {app["Name"]: app["AppID"] for app in apps if "uninstall" not in app["Name"].lower()}


def _linux_apps() -> dict[str, str]:
    """On Linux, every program describes itself in a small .desktop file."""
    apps = {}
    for folder in (Path("/usr/share/applications"), Path.home() / ".local/share/applications"):
        for path in folder.glob("*.desktop"):
            name = re.search(r"^Name=(.+)$", path.read_text("utf-8", errors="replace"), re.M)
            if name:
                apps[name[1].strip()] = path.stem
    return apps


def start_app(how: str) -> None:
    """Start a program from the list."""
    if WINDOWS:
        subprocess.Popen(["explorer.exe", rf"shell:AppsFolder\{how}"])
    elif shutil.which("gtk-launch"):
        subprocess.Popen(["gtk-launch", how], start_new_session=True)
    else:
        raise ToolProblem("starting programs needs gtk-launch on this system")


def best_match(wanted: str, names: list[str]) -> str | None:
    """The name you most likely mean. "chrome" finds "Google Chrome"."""
    wanted = wanted.lower().strip()
    if not wanted:
        return None
    lower = {name.lower(): name for name in names}
    if wanted in lower:
        return lower[wanted]
    # All words must be in the name. The shortest such name is the closest one.
    words = wanted.split()
    having = [name for name in lower if all(re.search(rf"\b{re.escape(w)}", name) for w in words)]
    if having:
        return lower[min(having, key=len)]
    close = difflib.get_close_matches(wanted, lower, n=1, cutoff=0.75)  # typing mistakes
    return lower[close[0]] if close else None


# --- files ---


def own_folders(extra: str = "") -> list[Path]:
    """The folders she may look in. `extra` comes from FOLDERS in `.env`."""
    names = ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos")
    home = Path.home()
    folders = [base / name for base in (home, home / "OneDrive") for name in names]
    folders += [Path(part.strip()) for part in extra.split(";") if part.strip()]
    return [folder.resolve() for folder in folders if folder.is_dir()]


def search_files(words: str, folders: list[Path], seconds: float = SEARCH_SECONDS) -> list[Path]:
    """Files and folders with all these words in their name, the newest first."""
    wanted = [word for word in re.split(r"[\s_\-.]+", words.lower()) if word]
    if not wanted:
        return []
    stop = time.monotonic() + seconds
    found: dict[Path, float] = {}
    for folder in folders:
        for place, inside, files in os.walk(folder):
            # Changing this list tells os.walk which folders to leave out.
            inside[:] = [name for name in inside if name not in SKIP and name[0] != "."]
            for name in [*inside, *files]:
                if all(word in name.lower() for word in wanted):
                    path = Path(place) / name
                    try:
                        found[path] = path.stat().st_mtime
                    except OSError:
                        continue
            if time.monotonic() > stop:
                break
    return sorted(found, key=found.get, reverse=True)


def allowed_path(text: str, folders: list[Path], reading: bool = False) -> Path:
    """Check a path from the model: it must exist, be yours, and not be a program."""
    path = Path(text).resolve()  # also follows links, so nothing can point elsewhere
    if not any(path.is_relative_to(folder) for folder in folders):
        raise ToolProblem("that isn't in the user's folders")
    if not path.exists():
        raise ToolProblem("that file doesn't exist. Use find_files first")
    if not reading and path.is_file() and path.suffix.lower() in PROGRAMS:
        raise ToolProblem("that file is a program. The user must start it themselves")
    return path


def open_with_default(path: Path) -> None:
    """Open a file with the program that belongs to it, like a double-click."""
    if WINDOWS:
        os.startfile(path)
    else:
        subprocess.Popen(["xdg-open", str(path)], start_new_session=True)


def press_media_key(action: str, times: int = 1) -> None:
    """Press a media key, as if it were on your keyboard."""
    if not WINDOWS:
        raise ToolProblem("this only works on Windows")
    import ctypes

    for _ in range(times):
        for flag in (0, 2):  # down, then up
            ctypes.windll.user32.keybd_event(MEDIA_KEYS[action], 0, flag, 0)


# --- the tools ---


def computer_tools(
    folders: list[Path],
    apps: Callable[[], dict[str, str]] = installed_apps,
    start: Callable[[str], None] = start_app,
    browse: Callable[[str], bool] = webbrowser.open,
    show: Callable[[Path], None] = open_with_default,
    press: Callable[[str, int], None] = press_media_key,
) -> list[Tool]:
    """The tools. Tests replace everything that would really open something."""

    def open_app(name: str) -> str:
        known = apps()
        match = best_match(name, list(known))
        if match is None:
            raise ToolProblem(f"no program called {name} is installed. Maybe it's a website")
        start(known[match])
        return f"Started {match}."

    def open_website(address: str) -> str:
        address = address.strip()
        if "://" not in address:
            address = f"https://{address}"
        parts = urllib.parse.urlsplit(address)
        if parts.scheme not in ("http", "https") or "." not in (parts.hostname or ""):
            raise ToolProblem("that isn't a web address")
        browse(address)
        return f"Opened {parts.hostname} in the browser."

    def show_in_browser(words: str, where: str = "web") -> str:
        page = SEARCH_PAGES.get(where, SEARCH_PAGES["web"])
        browse(page + urllib.parse.quote_plus(words))
        return "The results are open in the user's browser. You can't see them yourself."

    def find_files(words: str) -> str:
        found = search_files(words, folders)
        if not found:
            return "Nothing found in the user's folders."
        lines = [str(path) for path in found[:MOST_RESULTS]]
        more = len(found) - len(lines)
        return "Newest first:\n" + "\n".join(lines) + (f"\n(and {more} more)" if more else "")

    def open_file(path: str) -> str:
        allowed = allowed_path(path, folders)
        show(allowed)
        return f"Opened {allowed.name}."

    def media(action: str) -> str:
        if action not in MEDIA_KEYS:
            raise ToolProblem(f"action must be one of {', '.join(MEDIA_KEYS)}")
        press(action, 5 if action.startswith("volume") else 1)  # 5 times 2 percent
        return "Done."

    text = {"type": "string"}
    return [
        Tool("open_app", "Start a program on this computer.", open_app, {"name": text}, ("name",)),
        Tool(
            "open_website",
            "Open a web page in the user's browser.",
            open_website,
            {"address": text},
            ("address",),
        ),
        Tool(
            "show_in_browser",
            "Open a results page in the user's browser. Only when they want to see it themselves: "
            "a song, a video, a map, pictures. You can't read it.",
            show_in_browser,
            {"words": text, "where": {"type": "string", "enum": list(SEARCH_PAGES)}},
            ("words",),
        ),
        Tool(
            "find_files",
            "Find the user's files and folders by words in the name.",
            find_files,
            {"words": text},
            ("words",),
        ),
        Tool(
            "open_file",
            "Open a file or folder. Needs the full path from find_files.",
            open_file,
            {"path": text},
            ("path",),
        ),
        Tool(
            "media",
            "Control music and volume.",
            media,
            {"action": {"type": "string", "enum": list(MEDIA_KEYS)}},
            ("action",),
        ),
    ]
