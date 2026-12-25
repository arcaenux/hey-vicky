"""Remember what you choose in Vicky's menu: her colours, her voice and her freedom.

`.env` is for secrets and technical settings that you type yourself. This small file is
written by the program: `data/settings.json`. JSON is a simple text format for data.
"""

import json
import logging
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from vicky.config import PROJECT_ROOT

logger = logging.getLogger(__name__)

SETTINGS_FILE = PROJECT_ROOT / "data" / "settings.json"


@dataclass
class Settings:
    """Your choices, with the values they have at the start."""

    look: str = "coral"
    voice: str = ""  # empty = the one from .env
    roam: bool = True  # may she move around?
    windows: bool = False  # may she climb on your windows? Off until you allow it
    ears: bool = False  # may she use the microphone? Off until you allow it
    always: bool = False  # does she listen for her name all the time?
    initiative: bool = True  # may she start a conversation herself?
    folders: list = field(default_factory=list)  # more folders where she may find and open files
    path: Path | None = None  # where to save; None = nowhere (for tests)

    def save(self) -> None:
        """Write the choices to the file."""
        if self.path is None:
            return
        data = asdict(self)
        del data["path"]
        try:
            self.path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except OSError:
            logger.exception("Couldn't save the settings")


def load_settings(path: Path = SETTINGS_FILE) -> Settings:
    """Read the file. Anything missing or strange gets its normal value."""
    settings = Settings(path=path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return settings
    except (OSError, ValueError):
        logger.warning("Can't read %s; using the normal settings", path.name)
        return settings
    for option in fields(Settings):
        value = data.get(option.name) if isinstance(data, dict) else None
        if option.name != "path" and type(value) is type(getattr(settings, option.name)):
            setattr(settings, option.name, value)
    return settings
