"""Start Vicky on your desktop.

Run with:  uv run python -m vicky.body
On Windows you can also double-click start_vicky.bat.
"""

import logging
import os
import sys
from dataclasses import replace

from vicky.config import DATA_FOLDER, VOICE_FOLDER, load_folders, load_voice_settings
from vicky.settings import load_settings

LOG_FILE = DATA_FOLDER / "vicky.log"
QUICK_FOLDER = VOICE_FOLDER / "quick"
EARS_FOLDER = VOICE_FOLDER / "ears"
LOCK_FILE = DATA_FOLDER / "vicky.lock"


def setup_logging() -> None:
    """Write everything to data/vicky.log. There may be no terminal to print to."""
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        filename=LOG_FILE,
        encoding="utf-8",
    )
    logging.getLogger("httpx2").setLevel(logging.WARNING)  # hide HTTP request lines
    # Errors that nobody caught go to the log too.
    sys.excepthook = lambda *error: logging.critical("Unexpected error", exc_info=error)


def make_voice(on_progress, voice: str):
    """Load the model for this voice, and download it first if it isn't here yet."""
    from vicky.voice.files import FILES, QUICK_FILES, download_files, missing_files
    from vicky.voice.kokoro import KokoroVoice
    from vicky.voice.quick import QUICK, QuickVoice

    settings = load_voice_settings()
    voice = voice or settings.english
    quick = voice.startswith(QUICK)
    folder, files = (QUICK_FOLDER, QUICK_FILES) if quick else (VOICE_FOLDER, FILES)
    if missing_files(folder, files):
        on_progress(0)
        download_files(folder, on_progress, files)
    if quick:
        return QuickVoice(folder, settings, voice)
    return KokoroVoice(folder, replace(settings, english=voice))


def make_ears(on_progress):
    """Load the models that hear you, and download them first if they aren't here yet."""
    from vicky.voice.files import ALL_EARS, DETECTOR, TURNS, download_files, missing_files
    from vicky.voice.hearing import Hearing
    from vicky.voice.speech_detector import SpeechDetector
    from vicky.voice.turns import TurnJudge

    if missing_files(EARS_FOLDER, ALL_EARS):
        on_progress(0)
        download_files(EARS_FOLDER, on_progress, ALL_EARS)
    return (
        SpeechDetector(EARS_FOLDER / DETECTOR.name),
        Hearing(EARS_FOLDER),
        TurnJudge(EARS_FOLDER / TURNS.name),
    )


def main() -> int:
    """Create Vicky and run until you quit."""
    setup_logging()
    if sys.platform.startswith("linux"):
        # Newer Linux desktops (Wayland) don't let a program place its own window.
        # The older system, X11, does, and it's available there as well.
        os.environ.setdefault("QT_QPA_PLATFORM", "xcb")

    # The order matters here: first the voice engine, then Qt.
    from vicky.voice.kokoro import load_engine_early

    load_engine_early()

    from PySide6.QtCore import QLockFile
    from PySide6.QtWidgets import QApplication

    from vicky.body.menu import make_icon
    from vicky.body.welcome import Welcome
    from vicky.body.window import VickyWindow
    from vicky.body.worker import Mind
    from vicky.first_start import needs_setup
    from vicky.tools.computer import own_folders
    from vicky.voice.files import ALL_EARS, missing_files
    from vicky.voice.hotkey import Hotkey
    from vicky.voice.listener import Listener
    from vicky.voice.speaker import Speaker

    app = QApplication(sys.argv)
    app.setApplicationName("Vicky")
    app.setQuitOnLastWindowClosed(False)  # hiding her must not end the program
    app.setWindowIcon(make_icon())

    # Only one Vicky at a time: two would write to the same memories.
    lock = QLockFile(str(LOCK_FILE))
    if not lock.tryLock(100):
        logging.warning("Vicky is already running.")
        return 0

    settings = load_settings()
    if needs_setup():
        Welcome(settings.look).exec()  # waits until you close it
    # One list for everybody: a folder you add in the menu works in the tools at once.
    folders = own_folders(";".join([load_folders(), *settings.folders]))
    mind = Mind(folders=folders)
    window = VickyWindow(
        mind,
        speaker=Speaker(make_voice),
        voice_on=load_voice_settings().on,
        settings=settings,
        folders=folders,
        listener=Listener(make_ears),
        ears_missing=lambda: bool(missing_files(EARS_FOLDER, ALL_EARS)),
    )
    hotkey = Hotkey(window.keys_pressed.emit)
    window.show()
    mind.start()
    result = app.exec()  # hands control to Qt until someone calls quit()
    hotkey.close()
    window.listener.close()
    window.speaker.close()
    mind.shut_down()
    mind.wait(60_000)  # at most a minute, for example when the computer shuts down
    return result


if __name__ == "__main__":
    sys.exit(main())
