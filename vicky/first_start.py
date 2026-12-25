"""The first start: save your name and your key, so nobody has to edit a file."""

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values, load_dotenv, set_key

from vicky.config import ENV_FILE, PROJECT_ROOT, ProviderSettings, load_providers

TEMPLATE = PROJECT_ROOT / ".env.example"


@dataclass(frozen=True)
class Service:
    """An AI service with a free plan."""

    name: str  # as in PROVIDER_ORDER
    title: str
    key_page: str  # where you get a key


SERVICES = (
    Service("gemini", "Google Gemini", "https://aistudio.google.com/apikey"),
    Service("groq", "Groq", "https://console.groq.com/keys"),
)


def needs_setup() -> bool:
    """True if there is no AI service that she could use."""
    return not load_providers()


def saved_value(name: str, path: Path = ENV_FILE) -> str:
    """One setting from your `.env`, or an empty text."""
    return (dotenv_values(path).get(name) or "").strip() if path.is_file() else ""


def as_provider(service: Service, key: str) -> ProviderSettings:
    """What is needed to try a key before it is saved."""
    address = dotenv_values(TEMPLATE)[f"{service.name.upper()}_BASE_URL"] or ""
    return ProviderSettings(service.name, address, "", key.strip())


def save_setup(name: str, service: Service, key: str, path: Path = ENV_FILE) -> None:
    """Write your name and key to `.env`. Everything else in the file stays as it is."""
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(TEMPLATE, path)
        path.chmod(0o600)  # only you can read it (Windows protects your user folder itself)
    set_key(path, "USER_NAME", _one_line(name), encoding="utf-8")
    if key.strip():
        set_key(path, f"{service.name.upper()}_API_KEY", _one_line(key), encoding="utf-8")
    if path == ENV_FILE:
        load_dotenv(path, override=True)  # use it now, not only after a restart


def has_key(service: Service) -> bool:
    """Is there a key for this service already?"""
    return bool(os.environ.get(f"{service.name.upper()}_API_KEY", "").strip())


def _one_line(text: str) -> str:
    """Without line breaks, and without "$", which has a special meaning in the file."""
    return " ".join(text.replace("$", "").split())
