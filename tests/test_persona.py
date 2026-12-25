"""Tests for vicky.persona: language detection and the system prompt."""

from datetime import datetime
from pathlib import Path

import pytest

from vicky.config import load_user_name
from vicky.persona import Persona, build_system_prompt, detect_language_switch

NOW = datetime(2026, 11, 29, 14, 5)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Spanish mode", "Spanish"),
        ("can you speak spanish now?", "Spanish"),
        ("JAPANESE MODE please", "Japanese"),
        ("Speak Japanese", "Japanese"),
        ("english mode", "English"),
        ("ok, back to English", "English"),
        ("speak english", "English"),
        ("I had Spanish class today", None),  # mentions Spanish, but no command
        ("hello there", None),
        ("Spanish mode... no wait, Japanese mode", "Japanese"),  # last one wins
    ],
)
def test_detect_language_switch(text: str, expected: str | None) -> None:
    assert detect_language_switch(text) == expected


def test_language_sticks_until_changed(tmp_path: Path) -> None:
    persona = Persona("Ari", character_path=write_character(tmp_path, "Hi"))
    assert persona.language == "English"

    assert persona.update_language("Spanish mode") == "Spanish"
    assert persona.update_language("how are you?") is None  # no command: stays
    assert persona.language == "Spanish"
    assert persona.update_language("spanish mode") is None  # already Spanish
    assert persona.update_language("back to English") == "English"


def test_prompt_has_name_date_and_language(tmp_path: Path) -> None:
    path = write_character(tmp_path, "You are Vicky. You live with [USER_NAME].")
    prompt = build_system_prompt("Ari", "Spanish", now=NOW, character_path=path)

    assert "You live with Ari." in prompt
    assert "[USER_NAME]" not in prompt
    assert "Sunday, 29 November 2026, 14:05" in prompt
    assert prompt.endswith("Current language: Spanish. Reply only in Spanish.")


def test_editing_character_file_changes_prompt(tmp_path: Path) -> None:
    path = write_character(tmp_path, "Vicky loves cats.")
    persona = Persona("Ari", character_path=path)
    assert "loves cats" in persona.system_prompt(now=NOW)

    path.write_text("Vicky loves dogs.", encoding="utf-8")
    prompt = persona.system_prompt(now=NOW)
    assert "loves dogs" in prompt
    assert "cats" not in prompt


def test_real_character_file_loads() -> None:
    prompt = Persona("Ari").system_prompt(now=NOW)
    assert "Vicky" in prompt
    assert "[USER_NAME]" not in prompt


def test_user_name_defaults_to_friend() -> None:
    assert load_user_name({"USER_NAME": "  "}) == "friend"
    assert load_user_name({"USER_NAME": "Ari"}) == "Ari"


def write_character(folder: Path, text: str) -> Path:
    """Write a small fake character.md for a test."""
    path = folder / "character.md"
    path.write_text(text, encoding="utf-8")
    return path


def test_what_changes_comes_last() -> None:
    """Providers remember the beginning of a request if it's always the same."""
    persona = Persona("Ari")
    persona.extra = "You have a hoverboard."
    first = persona.system_prompt(datetime(2026, 1, 1, 10), memories="- likes tea")
    second = persona.system_prompt(datetime(2026, 1, 2, 11))
    same = first.index("You have a hoverboard.") + len(persona.extra)
    assert first[:same] == second[:same]
