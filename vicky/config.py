"""Load settings from the `.env` file.

A `.env` file holds settings as simple `NAME=value` lines. We keep secrets
(API keys) there instead of in code, so they never end up on GitHub.

This module turns those lines into a list of providers, in the order given
by PROVIDER_ORDER. A provider is a company that runs an LLM for us
(e.g. Groq, Gemini). Later, `brain.ask()` will try them one by one.
"""

import logging
import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

logger = logging.getLogger(__name__)

# The project root is one folder above this file (vicky/config.py -> vicky/).
# pathlib builds the path the right way on both Windows and Linux.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
# The Windows app is one packed program. PyInstaller, which packs it, sets `sys.frozen`.
INSTALLED = bool(getattr(sys, "frozen", False))


def find_home(installed: bool, env: Mapping[str, str], windows: bool) -> Path:
    """The folder for everything that is yours: settings, memories and downloaded voices.

    In the project folder when you run the code. The installed app uses a folder of your
    user account, because an update replaces everything in the program's own folder.
    """
    if not installed:
        return PROJECT_ROOT
    if windows:
        return Path(env.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "HeyVicky"
    return Path(env.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "hey-vicky"


HOME = find_home(INSTALLED, os.environ, sys.platform == "win32")
DATA_FOLDER = HOME / "data"
ENV_FILE = HOME / ".env"


@dataclass(frozen=True)
class ProviderSettings:
    """Everything needed to talk to one LLM provider.

    frozen=True means the settings can't be changed by accident after loading.
    """

    name: str
    base_url: str
    model: str
    # repr=False hides the key when the object is printed or logged,
    # so it can't leak into the terminal or a log file by accident.
    api_key: str = field(repr=False)
    # How hard a "reasoning" model thinks before it answers ("low", "high"...).
    # None means: don't send it, use the provider's default.
    reasoning_effort: str | None = None
    # Set when PROVIDER_ORDER names a model, e.g. "groq:openai/gpt-oss-20b".
    label: str = ""

    @property
    def display_name(self) -> str:
        """How this entry appears in logs and /provider: "groq:openai/gpt-oss-20b" or "gemini"."""
        return self.label or self.name


# Values the OpenAI-style `reasoning_effort` parameter accepts.
REASONING_EFFORTS = {"none", "minimal", "low", "medium", "high"}


def load_env_file(path: Path = ENV_FILE) -> None:
    """Read the `.env` file into the environment variables (os.environ).

    Variables already set in the environment win over the file
    (override=False), which is handy for testing. A missing file is fine.
    """
    load_dotenv(path, override=False)


DEFAULT_USER_NAME = "friend"
DEFAULT_MEMORY_DB = DATA_FOLDER / "vicky.db"
VOICE_FOLDER = DATA_FOLDER / "voice"


def load_memory_db_path(env: Mapping[str, str] | None = None) -> Path:
    """Where the memory database lives: MEMORY_DB from `.env`, or data/vicky.db.

    A relative path is taken relative to the folder with your data, so it works
    no matter which folder you start Vicky from.
    """
    if env is None:
        load_env_file()
        env = os.environ
    raw = env.get("MEMORY_DB", "").strip()
    if not raw:
        return DEFAULT_MEMORY_DB
    path = Path(raw).expanduser()
    return path if path.is_absolute() else HOME / path


def load_user_name(env: Mapping[str, str] | None = None) -> str:
    """Return USER_NAME from `.env`, or "friend" if it's not set."""
    if env is None:
        load_env_file()
        env = os.environ
    name = env.get("USER_NAME", "").strip()
    if not name:
        logger.warning("USER_NAME is empty; Vicky will call you %r.", DEFAULT_USER_NAME)
        return DEFAULT_USER_NAME
    return name


@dataclass(frozen=True)
class VoiceSettings:
    """How Vicky sounds."""

    on: bool = True
    english: str = "af_heart"
    spanish: str = "ef_dora"
    speed: float = 1.0


def load_voice_settings(env: Mapping[str, str] | None = None) -> VoiceSettings:
    """Read VOICE, VOICE_ENGLISH, VOICE_SPANISH and VOICE_SPEED from `.env`."""
    if env is None:
        load_env_file()
        env = os.environ
    default = VoiceSettings()
    try:
        speed = float(env.get("VOICE_SPEED", "").strip() or default.speed)
    except ValueError:
        logger.warning("VOICE_SPEED isn't a number; using %s.", default.speed)
        speed = default.speed
    return VoiceSettings(
        on=env.get("VOICE", "").strip().lower() not in {"off", "no", "false", "0"},
        english=env.get("VOICE_ENGLISH", "").strip() or default.english,
        spanish=env.get("VOICE_SPANISH", "").strip() or default.spanish,
        speed=min(2.0, max(0.5, speed)),  # outside this range it's hard to understand
    )


def load_folders(env: Mapping[str, str] | None = None) -> str:
    """FOLDERS from `.env`: more folders where she may look for files."""
    if env is None:
        load_env_file()
        env = os.environ
    return env.get("FOLDERS", "").strip()


def load_quiet_hours(env: Mapping[str, str] | None = None) -> tuple[int, int]:
    """QUIET_HOURS from `.env`, such as "22-7": then she never speaks up on her own."""
    if env is None:
        load_env_file()
        env = os.environ
    try:
        start, end = (int(part) % 24 for part in env.get("QUIET_HOURS", "").split("-"))
    except ValueError:
        return 22, 7  # empty or unreadable: the normal hours
    return start, end


def load_memory_providers(env: Mapping[str, str] | None = None) -> list[ProviderSettings]:
    """Providers for background memory work (summaries, fact extraction).

    Uses MEMORY_PROVIDER_ORDER (e.g. "gemini, groq:openai/gpt-oss-20b") so these
    extra calls don't use up the chat providers' rate limits. If it's empty,
    we use PROVIDER_ORDER like chat does.
    """
    if env is None:
        load_env_file()
        env = os.environ
    if env.get("MEMORY_PROVIDER_ORDER", "").strip():
        return load_providers(env, order_key="MEMORY_PROVIDER_ORDER")
    return load_providers(env)


def load_providers(
    env: Mapping[str, str] | None = None, order_key: str = "PROVIDER_ORDER"
) -> list[ProviderSettings]:
    """Return the usable provider entries, in PROVIDER_ORDER order.

    Each entry is a provider name, optionally with a model:
        PROVIDER_ORDER=groq:openai/gpt-oss-120b, groq:openai/gpt-oss-20b, gemini
    For "groq" we read GROQ_API_KEY and GROQ_BASE_URL, and the model comes
    from the entry or, if the entry has none, from GROQ_MODEL. An entry with
    anything missing is skipped with a warning instead of crashing.

    `env` lets tests pass in fake settings. By default we load `.env`
    and use the real environment variables.
    """
    if env is None:
        load_env_file()
        env = os.environ

    entries = _parse_entries(env.get(order_key, ""))
    if not entries:
        logger.warning("%s is empty, so no providers are configured.", order_key)

    effort = _parse_effort(env.get("REASONING_EFFORT", ""))

    # DISABLE_PROVIDERS turns entries off without deleting their settings.
    # Handy for testing the fallback ("fallback drill").
    # "groq" disables every Groq entry; "groq:openai/gpt-oss-20b" just that one.
    disabled = _parse_entries(env.get("DISABLE_PROVIDERS", ""))

    providers = []
    for name, model in entries:
        if (name, None) in disabled or (name, model) in disabled:
            label = f"{name}:{model}" if model else name
            logger.warning("Provider %r is disabled by DISABLE_PROVIDERS.", label)
            continue
        provider = _load_one(name, env, effort, model=model)
        if provider is not None:
            providers.append(provider)
    return providers


def _parse_effort(raw: str) -> str | None:
    """Read REASONING_EFFORT. Empty means "not set"; unknown values are ignored."""
    effort = raw.strip().lower()
    if not effort:
        return None
    if effort not in REASONING_EFFORTS:
        logger.warning(
            "Ignoring REASONING_EFFORT=%r (use one of: %s)",
            effort,
            ", ".join(sorted(REASONING_EFFORTS)),
        )
        return None
    return effort


def _is_gemini(name: str, base_url: str) -> bool:
    """True if this provider is Google's Gemini API."""
    return name == "gemini" or "generativelanguage.googleapis.com" in base_url


def _parse_entries(raw: str) -> list[tuple[str, str | None]]:
    """Parse a provider list into (name, model) pairs, dropping blanks and repeats.

    "Groq:openai/gpt-oss-20b, gemini" -> [("groq", "openai/gpt-oss-20b"), ("gemini", None)]
    Only the first ":" splits, so model IDs that contain ":" still work.
    Names are lowercased; model IDs are kept exactly as written.
    """
    entries: list[tuple[str, str | None]] = []
    for part in raw.split(","):
        name, _, model = part.strip().partition(":")
        name = name.strip().lower()
        entry = (name, model.strip() or None)
        if name and entry not in entries:
            entries.append(entry)
    return entries


def _load_one(
    name: str,
    env: Mapping[str, str],
    effort: str | None = None,
    model: str | None = None,
) -> ProviderSettings | None:
    """Build one entry's settings, or return None if something is missing.

    `model` comes from PROVIDER_ORDER ("groq:<model>"); if it's None we use
    the provider's default, e.g. GROQ_MODEL.
    """
    prefix = name.upper()  # "groq" -> "GROQ", so we look up GROQ_API_KEY etc.
    api_key = env.get(f"{prefix}_API_KEY", "").strip()
    base_url = env.get(f"{prefix}_BASE_URL", "").strip()
    label = f"{name}:{model}" if model else ""
    if model is None:
        model = env.get(f"{prefix}_MODEL", "").strip()

    missing = [
        var
        for var, value in [
            (f"{prefix}_API_KEY", api_key),
            (f"{prefix}_BASE_URL", base_url),
            (f"{prefix}_MODEL", model),
        ]
        if not value
    ]
    if missing:
        # We log the variable *names* only, never their values.
        logger.warning("Skipping provider %r: missing %s", label or name, ", ".join(missing))
        return None

    # Gemini's OpenAI-compatible endpoint returns an error for "minimal",
    # so we use the closest safe value instead.
    if effort == "minimal" and _is_gemini(name, base_url):
        logger.warning("Gemini doesn't accept reasoning effort 'minimal'; using 'low'.")
        effort = "low"

    return ProviderSettings(
        name=name,
        base_url=base_url,
        model=model,
        api_key=api_key,
        reasoning_effort=effort,
        label=label,
    )


if __name__ == "__main__":
    # `uv run python -m vicky.config` shows which providers loaded (no keys).
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    loaded = load_providers()
    print(f"{len(loaded)} provider(s) ready:")
    for p in loaded:
        effort = p.reasoning_effort or "provider default"
        print(f"  - {p.display_name}: model={p.model} effort={effort} url={p.base_url}")
