"""The first start: where your data lives, and how your name and key are saved."""

import os
import time
from pathlib import Path

import httpx2 as httpx
import openai
import pytest
from dotenv import dotenv_values

from tests.test_body_window import app  # noqa: F401 - a fixture
from vicky import config
from vicky.body.welcome import Welcome
from vicky.brain import check_key
from vicky.config import PROJECT_ROOT, load_providers
from vicky.first_start import SERVICES, as_provider, save_setup
from vicky.persona import find_character

GEMINI, GROQ = SERVICES


@pytest.fixture(autouse=True)
def no_real_keys(monkeypatch):
    for name in ("GEMINI_API_KEY", "GROQ_API_KEY"):
        monkeypatch.delenv(name, raising=False)


def test_the_installed_app_keeps_your_data_in_your_user_folder(tmp_path: Path) -> None:
    env = {"LOCALAPPDATA": str(tmp_path), "XDG_DATA_HOME": str(tmp_path)}
    assert config.find_home(False, env, windows=True) == PROJECT_ROOT
    assert config.find_home(True, env, windows=True) == tmp_path / "HeyVicky"
    assert config.find_home(True, env, windows=False) == tmp_path / "hey-vicky"


def test_your_own_character_wins(tmp_path: Path) -> None:
    assert find_character(tmp_path) == PROJECT_ROOT / "character.md"
    (tmp_path / "character.md").write_text("You are Vicky.", encoding="utf-8")
    assert find_character(tmp_path) == tmp_path / "character.md"


def test_saving_makes_a_file_that_works(tmp_path: Path) -> None:
    path = tmp_path / "new folder" / ".env"
    save_setup("Ari O'Neill #1", GEMINI, " my-key\n", path)
    values = dotenv_values(path)
    assert values["USER_NAME"] == "Ari O'Neill #1" and values["GEMINI_API_KEY"] == "my-key"
    assert "gemini" in {provider.name for provider in load_providers(values)}


def test_saving_again_changes_only_what_you_changed(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    path.write_text("# mine\nUSER_NAME=Ari\nGROQ_API_KEY=old\nVOICE=off\n", encoding="utf-8")
    save_setup("${HOME} Mia", GROQ, "", path)
    assert dotenv_values(path) == {"USER_NAME": "{HOME} Mia", "GROQ_API_KEY": "old", "VOICE": "off"}
    assert path.read_text(encoding="utf-8").startswith("# mine")


class FakeClient:
    """Pretends to be a service that lists its models, or fails."""

    def __init__(self, error: Exception | None) -> None:
        self.error, self.models = error, self

    def list(self) -> list:
        if self.error:
            raise self.error
        return []


def status_error(code: int) -> openai.APIStatusError:
    request = httpx.Request("GET", "https://service.example")
    return openai.APIStatusError("no", response=httpx.Response(code, request=request), body=None)


@pytest.mark.parametrize(
    ("error", "answer"),
    [(None, True), (status_error(401), False), (status_error(400), False), (status_error(503), None)]
    + [(RuntimeError("no internet"), None)],
)
def test_checking_a_key(error: Exception | None, answer: bool | None) -> None:
    provider = as_provider(GROQ, " key ")
    assert provider.api_key == "key" and provider.base_url.startswith("https://")
    assert check_key(provider, lambda _: FakeClient(error)) is answer


def open_window(app, works: bool | None) -> tuple[Welcome, list]:  # noqa: F811
    saved = []
    window = Welcome(check=lambda provider: works, save=lambda *values: saved.append(values))
    window.show()
    return window, saved


def wait_for(app, done) -> None:  # noqa: F811
    end = time.monotonic() + 5
    while not done() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)
    assert done()


def test_window_saves_a_good_key(app) -> None:  # noqa: F811
    window, saved = open_window(app, works=True)
    window._start()
    assert "need a key" in window.problem.text() and not saved
    window.name.setText("Ari")
    window.services.button(1).click()
    window.key.setText("my-key")
    window._start()
    wait_for(app, lambda: saved)
    assert saved == [("Ari", GROQ, "my-key")] and window.result() == 1


def test_window_keeps_a_wrong_key_out(app) -> None:  # noqa: F811
    window, saved = open_window(app, works=False)
    window.key.setText("typo")
    window._start()
    wait_for(app, lambda: window.problem.text())
    assert "doesn't accept" in window.problem.text() and not saved and window.start.isEnabled()
    window.close()


def test_later_saves_nothing_even_while_checking(app) -> None:  # noqa: F811
    window, saved = open_window(app, works=True)
    window.key.setText("my-key")
    window._busy(True)
    window.reject()
    window._on_checked(True)
    assert not saved and window.result() == 0
    assert "GEMINI_API_KEY" not in os.environ
