"""Tests for vicky.config.

We pass a fake `env` dict into load_providers(), so the tests never read
your real `.env` file and never need real API keys.
"""

import logging

from vicky.config import ProviderSettings, load_providers


def make_env(**overrides: str) -> dict[str, str]:
    """A fake environment with two fully configured providers."""
    env = {
        "PROVIDER_ORDER": "groq,gemini",
        "GROQ_API_KEY": "fake-groq-key",
        "GROQ_BASE_URL": "https://groq.example/v1",
        "GROQ_MODEL": "groq-model",
        "GEMINI_API_KEY": "fake-gemini-key",
        "GEMINI_BASE_URL": "https://gemini.example/v1",
        "GEMINI_MODEL": "gemini-model",
    }
    env.update(overrides)
    return env


def test_providers_load_in_order() -> None:
    providers = load_providers(make_env())
    assert [p.name for p in providers] == ["groq", "gemini"]
    assert providers[0] == ProviderSettings(
        name="groq",
        base_url="https://groq.example/v1",
        model="groq-model",
        api_key="fake-groq-key",
    )


def test_order_follows_provider_order() -> None:
    providers = load_providers(make_env(PROVIDER_ORDER="gemini, groq"))
    assert [p.name for p in providers] == ["gemini", "groq"]


def test_provider_without_key_is_skipped(caplog) -> None:
    # caplog is a pytest helper that captures log messages.
    with caplog.at_level(logging.WARNING):
        providers = load_providers(make_env(GROQ_API_KEY=""))

    assert [p.name for p in providers] == ["gemini"]
    assert "groq" in caplog.text
    assert "GROQ_API_KEY" in caplog.text


def test_missing_model_is_skipped() -> None:
    providers = load_providers(make_env(GEMINI_MODEL=""))
    assert [p.name for p in providers] == ["groq"]


def test_empty_order_gives_no_providers() -> None:
    assert load_providers(make_env(PROVIDER_ORDER="")) == []


def test_key_is_not_shown_when_printed() -> None:
    provider = load_providers(make_env())[0]
    assert "fake-groq-key" not in repr(provider)


def test_reasoning_effort_is_optional() -> None:
    providers = load_providers(make_env())
    assert all(p.reasoning_effort is None for p in providers)


def test_reasoning_effort_goes_to_every_provider() -> None:
    providers = load_providers(make_env(REASONING_EFFORT=" LOW "))
    assert [p.reasoning_effort for p in providers] == ["low", "low"]


def test_unknown_reasoning_effort_is_ignored(caplog) -> None:
    with caplog.at_level(logging.WARNING):
        providers = load_providers(make_env(REASONING_EFFORT="turbo"))
    assert all(p.reasoning_effort is None for p in providers)
    assert "turbo" in caplog.text


def test_gemini_never_gets_minimal() -> None:
    providers = load_providers(make_env(REASONING_EFFORT="minimal"))
    efforts = {p.name: p.reasoning_effort for p in providers}
    assert efforts == {"groq": "minimal", "gemini": "low"}


def test_disabled_provider_is_skipped(caplog) -> None:
    with caplog.at_level(logging.WARNING):
        providers = load_providers(make_env(DISABLE_PROVIDERS="Groq"))
    assert [p.name for p in providers] == ["gemini"]
    assert "disabled" in caplog.text


def test_disabling_several_providers() -> None:
    assert load_providers(make_env(DISABLE_PROVIDERS="groq, gemini")) == []


# --- several entries per provider ---------------------------------------


def test_entries_can_name_a_model() -> None:
    env = make_env(PROVIDER_ORDER="groq:openai/gpt-oss-120b, Groq:openai/gpt-oss-20b, gemini")
    providers = load_providers(env)

    assert [p.display_name for p in providers] == [
        "groq:openai/gpt-oss-120b",
        "groq:openai/gpt-oss-20b",
        "gemini",
    ]
    assert [p.model for p in providers] == [
        "openai/gpt-oss-120b",
        "openai/gpt-oss-20b",
        "gemini-model",  # no model in the entry -> GEMINI_MODEL
    ]
    # Both Groq entries share the same key and URL.
    assert providers[0].api_key == providers[1].api_key == "fake-groq-key"


def test_entry_with_model_does_not_need_default_model() -> None:
    env = make_env(PROVIDER_ORDER="groq:openai/gpt-oss-20b", GROQ_MODEL="")
    assert [p.model for p in load_providers(env)] == ["openai/gpt-oss-20b"]


def test_repeated_entries_are_dropped() -> None:
    env = make_env(PROVIDER_ORDER="groq:a, groq:a, gemini, gemini")
    assert [p.display_name for p in load_providers(env)] == ["groq:a", "gemini"]


def test_missing_key_skips_every_entry_of_that_provider() -> None:
    env = make_env(PROVIDER_ORDER="groq:a, groq:b, gemini", GROQ_API_KEY="")
    assert [p.display_name for p in load_providers(env)] == ["gemini"]


def test_disable_by_name_or_single_entry() -> None:
    order = "groq:a, groq:b, gemini"
    by_name = load_providers(make_env(PROVIDER_ORDER=order, DISABLE_PROVIDERS="groq"))
    assert [p.display_name for p in by_name] == ["gemini"]

    one = load_providers(make_env(PROVIDER_ORDER=order, DISABLE_PROVIDERS="groq:a"))
    assert [p.display_name for p in one] == ["groq:b", "gemini"]


# --- Cerebras -------------------------------------------------------------


def test_cerebras_loads_like_any_other_provider() -> None:
    env = make_env(
        PROVIDER_ORDER="groq, gemini, cerebras",
        CEREBRAS_API_KEY="fake-cerebras-key",
        CEREBRAS_BASE_URL="https://api.cerebras.ai/v1",
        CEREBRAS_MODEL="qwen-3.8-27b",
        REASONING_EFFORT="low",
    )
    cerebras = load_providers(env)[-1]
    assert cerebras.name == "cerebras"
    assert cerebras.base_url == "https://api.cerebras.ai/v1"
    assert cerebras.model == "qwen-3.8-27b"
    assert cerebras.reasoning_effort == "low"


def test_cerebras_without_key_is_skipped(caplog) -> None:
    env = make_env(
        PROVIDER_ORDER="groq, gemini, cerebras",
        CEREBRAS_BASE_URL="https://api.cerebras.ai/v1",
        CEREBRAS_MODEL="qwen-3.8-27b",
    )
    with caplog.at_level(logging.WARNING):
        providers = load_providers(env)
    assert [p.name for p in providers] == ["groq", "gemini"]
    assert "CEREBRAS_API_KEY" in caplog.text
