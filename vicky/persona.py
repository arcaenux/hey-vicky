"""Vicky's persona: builds the system prompt from character.md.

A *system prompt* is a hidden first message that tells the model who it is
and how to behave. The model reads it before every reply. We build it from
`character.md` each time, so editing that file changes Vicky right away:
no code changes, no restart.

This module also tracks which language Vicky is speaking. She only
switches when the user says so ("Spanish mode", "back to English", ...).
"""

import re
from datetime import datetime
from pathlib import Path

from vicky.config import HOME, PROJECT_ROOT


def find_character(home: Path = HOME) -> Path:
    """Your own character.md if you made one, or the one that comes with the program."""
    own = home / "character.md"
    return own if own.is_file() else PROJECT_ROOT / "character.md"


CHARACTER_FILE = find_character()
DEFAULT_LANGUAGE = "English"

# Phrases that switch the language, matched case-insensitively.
# \b means "word boundary", so "speak spanish" matches but "speak spanishy" doesn't.
SWITCH_PATTERNS: dict[str, list[str]] = {
    "Spanish": [r"\bspanish mode\b", r"\bspeak spanish\b"],
    "Japanese": [r"\bjapanese mode\b", r"\bspeak japanese\b"],
    "English": [r"\benglish mode\b", r"\bback to english\b", r"\bspeak english\b"],
}


def detect_language_switch(text: str) -> str | None:
    """Return the language the user asked to switch to, or None.

    If the message mentions several switch phrases, the last one wins
    ("Spanish mode... no wait, Japanese mode" -> Japanese).
    """
    best_language = None
    best_position = -1
    for language, patterns in SWITCH_PATTERNS.items():
        for pattern in patterns:
            for match in re.finditer(pattern, text, flags=re.IGNORECASE):
                if match.start() > best_position:
                    best_language, best_position = language, match.start()
    return best_language


def load_character(path: Path = CHARACTER_FILE) -> str:
    """Read the character sheet. We read it fresh each time, so edits apply at once."""
    return path.read_text(encoding="utf-8")


def character_prompt(user_name: str, character_path: Path = CHARACTER_FILE) -> str:
    """The part that stays the same all the time: who Vicky is."""
    return load_character(character_path).replace("[USER_NAME]", user_name).strip()


def context_prompt(
    user_name: str,
    language: str = DEFAULT_LANGUAGE,
    now: datetime | None = None,
    memories: str = "",
) -> str:
    """The part that changes every message: memories, date and time, language."""
    if now is None:
        now = datetime.now()
    memory_block = ""
    if memories:
        memory_block = (
            f"---\n"
            f"What you remember about {user_name} from earlier conversations "
            f"(bring it up naturally; don't recite it, and don't invent more):\n"
            f"{memories}\n\n"
        )
    return (
        f"{memory_block}"
        f"---\n"
        f"Current date and time: {now:%A, %d %B %Y, %H:%M}.\n"
        f"Current language: {language}. Reply only in {language}."
    )


def build_system_prompt(
    user_name: str,
    language: str = DEFAULT_LANGUAGE,
    now: datetime | None = None,
    character_path: Path = CHARACTER_FILE,
    memories: str = "",
) -> str:
    """Build the full system prompt: character sheet + memories + date/time + language."""
    character = character_prompt(user_name, character_path)
    return f"{character}\n\n{context_prompt(user_name, language, now, memories)}"


class Persona:
    """Who Vicky is right now: the character sheet plus the current language."""

    def __init__(
        self,
        user_name: str,
        character_path: Path = CHARACTER_FILE,
        language: str = DEFAULT_LANGUAGE,
    ) -> None:
        self.user_name = user_name
        self.character_path = character_path
        self.language = language
        self.extra = ""  # one more line for the instructions, for example about her body

    def update_language(self, user_text: str) -> str | None:
        """Switch language if the message asks for it. Returns the new language or None."""
        requested = detect_language_switch(user_text)
        if requested is None or requested == self.language:
            return None
        self.language = requested
        return requested

    def system_prompt(self, now: datetime | None = None, memories: str = "") -> str:
        """The system prompt for the next reply, with optional recalled memories."""
        # What never changes goes first. Providers remember the beginning of a request
        # when it's the same every time, so it's faster and uses less of our limit.
        character = character_prompt(self.user_name, self.character_path)
        context = context_prompt(self.user_name, self.language, now, memories)
        return "\n\n".join(filter(None, [character, self.extra, context]))
