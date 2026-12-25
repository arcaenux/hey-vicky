"""Tests for what Vicky remembers from her menu."""

from pathlib import Path

from vicky.settings import Settings, load_settings


def test_choices_survive_a_restart(tmp_path: Path) -> None:
    settings = load_settings(tmp_path / "settings.json")
    assert settings.look == "coral" and settings.windows is False
    settings.look, settings.windows = "lime", True
    settings.save()
    again = load_settings(tmp_path / "settings.json")
    assert again.look == "lime" and again.windows is True and again.roam is True


def test_a_broken_file_gives_normal_settings(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    for text in ("{not json", "[1, 2]", '{"look": 5, "roam": "maybe", "unknown": 1}'):
        path.write_text(text, encoding="utf-8")
        settings = load_settings(path)
        assert settings.look == "coral" and settings.roam is True


def test_without_a_file_nothing_is_written() -> None:
    Settings().save()  # must simply do nothing
