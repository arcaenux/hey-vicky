"""Tests for vicky.brain, with a fake client instead of the network.

MagicMock is an object that accepts any call and remembers it, so we can
pretend to be the OpenAI client and check what our code sent to it.
"""

import logging
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx2  # the HTTP library the openai package uses
import openai
import pytest

from vicky.brain import (
    DEFAULT_COOLDOWN_SECONDS,
    FALLBACK_LINE,
    MAX_COOLDOWN_SECONDS,
    NO_KEY_LINE,
    Cooldowns,
    Usage,
    ask,
    ask_stream,
    call_provider,
    cooldown_seconds,
    describe_error,
    make_client,
)
from vicky.config import ProviderSettings

PROVIDER = ProviderSettings(
    name="groq",
    base_url="https://groq.example/v1",
    model="test-model",
    api_key="fake-key",
)


def fake_client(reply: str | None) -> MagicMock:
    """A fake client whose create() returns a response shaped like the real one."""
    response = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=reply))])
    client = MagicMock()
    client.chat.completions.create.return_value = response
    return client


def test_call_provider_returns_reply_text() -> None:
    client = fake_client("Hi there!")
    messages = [{"role": "user", "content": "Say hi"}]

    assert call_provider(PROVIDER, messages, client=client) == "Hi there!"
    client.chat.completions.create.assert_called_once_with(model="test-model", messages=messages)


def test_empty_reply_becomes_empty_string() -> None:
    assert call_provider(PROVIDER, [], client=fake_client(None)) == ""


def test_errors_are_raised_to_caller() -> None:
    client = MagicMock()
    client.chat.completions.create.side_effect = TimeoutError("too slow")
    with pytest.raises(TimeoutError):
        call_provider(PROVIDER, [], client=client)


def test_make_client_uses_provider_settings() -> None:
    # Creating a client doesn't touch the network, so this is safe offline.
    client = make_client(PROVIDER)
    assert str(client.base_url).startswith("https://groq.example/v1")
    assert client.max_retries == 0


def test_reasoning_effort_is_sent_when_set() -> None:
    provider = ProviderSettings(
        name="groq",
        base_url="https://groq.example/v1",
        model="test-model",
        api_key="fake-key",
        reasoning_effort="low",
    )
    client = fake_client("ok")
    call_provider(provider, [], client=client)
    client.chat.completions.create.assert_called_once_with(
        model="test-model", messages=[], reasoning_effort="low"
    )


# --- ask() with fallback -------------------------------------------------

GROQ = ProviderSettings(name="groq", base_url="https://g.example", model="m1", api_key="k1")
GEMINI = ProviderSettings(name="gemini", base_url="https://m.example", model="m2", api_key="k2")
REQUEST = httpx2.Request("POST", "https://g.example/chat/completions")


def rate_limit_error() -> openai.RateLimitError:
    """A fake HTTP 429 error, built the same way the openai package builds it."""
    response = httpx2.Response(429, request=REQUEST)
    return openai.RateLimitError("slow down", response=response, body=None)


def failing_client(error: Exception) -> MagicMock:
    client = MagicMock()
    client.chat.completions.create.side_effect = error
    return client


def factory(clients: dict[str, MagicMock]):
    """A client_factory that hands out our fake clients by provider name."""
    return lambda provider: clients[provider.name]


def test_ask_uses_first_provider_when_it_works() -> None:
    clients = {"groq": fake_client("from groq"), "gemini": fake_client("from gemini")}
    answer = ask([], providers=[GROQ, GEMINI], client_factory=factory(clients))

    assert answer.text == "from groq"
    assert answer.provider == "groq"
    clients["gemini"].chat.completions.create.assert_not_called()


def test_ask_falls_back_when_first_provider_fails() -> None:
    clients = {"groq": failing_client(rate_limit_error()), "gemini": fake_client("hi")}
    answer = ask([], providers=[GROQ, GEMINI], client_factory=factory(clients))

    assert answer.text == "hi"
    assert answer.provider == "gemini"
    assert answer.errors == ["groq: rate limited (HTTP 429), resting for 60s"]


def test_ask_falls_back_on_timeout() -> None:
    clients = {
        "groq": failing_client(openai.APITimeoutError(request=REQUEST)),
        "gemini": fake_client("hi"),
    }
    answer = ask([], providers=[GROQ, GEMINI], client_factory=factory(clients))
    assert answer.provider == "gemini"
    assert "timed out" in answer.errors[0]


def test_ask_skips_empty_replies() -> None:
    clients = {"groq": fake_client(""), "gemini": fake_client("hi")}
    answer = ask([], providers=[GROQ, GEMINI], client_factory=factory(clients))
    assert answer.provider == "gemini"


def test_ask_returns_fallback_line_when_all_fail(caplog) -> None:
    clients = {
        "groq": failing_client(rate_limit_error()),
        "gemini": failing_client(RuntimeError("boom")),
    }
    answer = ask([], providers=[GROQ, GEMINI], client_factory=factory(clients))

    assert answer.text == FALLBACK_LINE
    assert answer.provider is None
    assert len(answer.errors) == 2
    assert "All providers failed" in caplog.text


def test_without_a_key_she_says_what_to_do() -> None:
    assert ask([], providers=[]).text == NO_KEY_LINE
    assert list(ask_stream([], providers=[])) == [NO_KEY_LINE]


def test_describe_error_never_includes_the_key() -> None:
    reason = describe_error(rate_limit_error())
    assert reason == "rate limited (HTTP 429)"
    assert "k1" not in reason


# --- ask_stream() ---------------------------------------------------------


def chunk(text: str | None) -> SimpleNamespace:
    """One streamed piece, shaped like the openai package's chunk objects."""
    return SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=text))])


def streaming_client(pieces: list, error_after: Exception | None = None) -> MagicMock:
    """A fake client whose create(stream=True) yields `pieces`, then maybe fails."""

    def fake_stream(**kwargs):
        for piece in pieces:
            yield chunk(piece)
        if error_after is not None:
            raise error_after

    client = MagicMock()
    client.chat.completions.create.side_effect = lambda **kwargs: fake_stream(**kwargs)
    return client


def test_stream_yields_chunks_from_first_provider() -> None:
    clients = {"groq": streaming_client(["Hi", None, " there"]), "gemini": streaming_client(["no"])}
    stream = ask_stream([], providers=[GROQ, GEMINI], client_factory=factory(clients))

    assert list(stream) == ["Hi", " there"]  # the empty (None) chunk is skipped
    assert stream.provider == "groq"
    call = clients["groq"].chat.completions.create.call_args
    assert call.kwargs["stream"] is True


def test_stream_falls_back_if_first_provider_fails_before_any_text() -> None:
    clients = {
        "groq": failing_client(rate_limit_error()),
        "gemini": streaming_client(["Ho", "la"]),
    }
    stream = ask_stream([], providers=[GROQ, GEMINI], client_factory=factory(clients))
    assert "".join(stream) == "Hola"
    assert stream.provider == "gemini"
    assert stream.errors == ["groq: rate limited (HTTP 429), resting for 60s"]


def test_stream_falls_back_if_stream_breaks_before_first_chunk() -> None:
    clients = {
        "groq": streaming_client([], error_after=openai.APITimeoutError(request=REQUEST)),
        "gemini": streaming_client(["ok"]),
    }
    stream = ask_stream([], providers=[GROQ, GEMINI], client_factory=factory(clients))
    assert list(stream) == ["ok"]
    assert stream.provider == "gemini"


def test_stream_does_not_fall_back_after_text_was_shown() -> None:
    clients = {
        "groq": streaming_client(["Half a "], error_after=RuntimeError("connection lost")),
        "gemini": streaming_client(["should not be used"]),
    }
    stream = ask_stream([], providers=[GROQ, GEMINI], client_factory=factory(clients))
    assert list(stream) == ["Half a "]
    assert stream.provider == "groq"
    clients["gemini"].chat.completions.create.assert_not_called()


def test_stream_skips_provider_with_empty_stream() -> None:
    clients = {"groq": streaming_client([None]), "gemini": streaming_client(["hi"])}
    stream = ask_stream([], providers=[GROQ, GEMINI], client_factory=factory(clients))
    assert list(stream) == ["hi"]


def test_stream_gives_fallback_line_when_all_fail() -> None:
    clients = {
        "groq": failing_client(rate_limit_error()),
        "gemini": failing_client(RuntimeError("down")),
    }
    stream = ask_stream([], providers=[GROQ, GEMINI], client_factory=factory(clients))
    assert list(stream) == [FALLBACK_LINE]
    assert stream.provider is None


def test_answer_names_the_entry_that_replied() -> None:
    entry = ProviderSettings(
        name="groq",
        base_url="https://g.example",
        model="openai/gpt-oss-20b",
        api_key="k",
        label="groq:openai/gpt-oss-20b",
    )
    answer = ask([], providers=[entry], client_factory=lambda p: fake_client("hi"))
    assert answer.provider == "groq:openai/gpt-oss-20b"


# --- cooldown after HTTP 429 ----------------------------------------------


class FakeClock:
    """A clock we can move forward by hand, so tests never really wait."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def rate_limit_with_headers(headers: dict[str, str]) -> openai.RateLimitError:
    response = httpx2.Response(429, request=REQUEST, headers=headers)
    return openai.RateLimitError("slow down", response=response, body=None)


def test_429_puts_provider_on_cooldown_and_skips_it() -> None:
    clock = FakeClock()
    cooldowns = Cooldowns(clock)
    groq = failing_client(rate_limit_error())
    clients = {"groq": groq, "gemini": fake_client("hi")}

    first = ask([], providers=[GROQ, GEMINI], client_factory=factory(clients), cooldowns=cooldowns)
    second = ask([], providers=[GROQ, GEMINI], client_factory=factory(clients), cooldowns=cooldowns)

    assert first.provider == second.provider == "gemini"
    assert groq.chat.completions.create.call_count == 1  # not called the second time
    assert second.errors == []  # groq was skipped, not tried


def test_provider_comes_back_after_cooldown() -> None:
    clock = FakeClock()
    cooldowns = Cooldowns(clock)
    cooldowns.start("groq", DEFAULT_COOLDOWN_SECONDS)
    clients = {"groq": fake_client("groq again"), "gemini": fake_client("hi")}

    assert ask([], [GROQ, GEMINI], factory(clients), cooldowns).provider == "gemini"
    clock.now += DEFAULT_COOLDOWN_SECONDS + 1
    assert ask([], [GROQ, GEMINI], factory(clients), cooldowns).provider == "groq"


def test_other_errors_do_not_start_a_cooldown() -> None:
    cooldowns = Cooldowns(FakeClock())
    clients = {"groq": failing_client(RuntimeError("boom")), "gemini": fake_client("hi")}
    ask([], [GROQ, GEMINI], factory(clients), cooldowns)
    assert cooldowns.remaining("groq") == 0


def test_cooldown_uses_retry_after_header() -> None:
    assert cooldown_seconds(rate_limit_with_headers({"retry-after": "12"})) == 12
    assert cooldown_seconds(rate_limit_with_headers({"retry-after-ms": "2500"})) == 2.5


def test_cooldown_default_and_limits() -> None:
    assert cooldown_seconds(rate_limit_error()) == DEFAULT_COOLDOWN_SECONDS
    assert cooldown_seconds(rate_limit_with_headers({"retry-after": "99999"})) == MAX_COOLDOWN_SECONDS
    assert cooldown_seconds(rate_limit_with_headers({"retry-after": "0"})) == 1.0
    assert cooldown_seconds(rate_limit_with_headers({"retry-after": "soon"})) == DEFAULT_COOLDOWN_SECONDS


def test_cooldown_reads_http_date() -> None:
    error = rate_limit_with_headers({"retry-after": "Wed, 21 Oct 2015 07:28:00 GMT"})
    assert cooldown_seconds(error) == 1.0  # a date in the past -> shortest wait


def test_cooldown_is_per_entry() -> None:
    big = ProviderSettings("groq", "https://g.example", "big", "k", label="groq:big")
    small = ProviderSettings("groq", "https://g.example", "small", "k", label="groq:small")
    cooldowns = Cooldowns(FakeClock())
    clients = {"big": failing_client(rate_limit_error()), "small": fake_client("hi")}

    answer = ask([], [big, small], lambda p: clients[p.model], cooldowns)
    assert answer.provider == "groq:small"
    assert cooldowns.remaining("groq:big") > 0
    assert cooldowns.remaining("groq:small") == 0


def test_all_cooling_down_still_tries_soonest_first() -> None:
    clock = FakeClock()
    cooldowns = Cooldowns(clock)
    cooldowns.start("groq", 50)
    cooldowns.start("gemini", 10)
    clients = {"groq": fake_client("groq"), "gemini": fake_client("gemini")}

    assert ask([], [GROQ, GEMINI], factory(clients), cooldowns).provider == "gemini"


def test_stream_skips_provider_on_cooldown() -> None:
    cooldowns = Cooldowns(FakeClock())
    groq = failing_client(rate_limit_error())
    clients = {"groq": groq, "gemini": streaming_client(["hi"])}

    list(ask_stream([], [GROQ, GEMINI], factory(clients), cooldowns))
    stream = ask_stream([], [GROQ, GEMINI], factory(clients), cooldowns)
    assert list(stream) == ["hi"]
    assert stream.provider == "gemini"
    assert groq.chat.completions.create.call_count == 1


# --- resting providers that hang or break (Task 2.5.3) ----------------------


def server_error(status: int) -> openai.APIStatusError:
    """An error where the provider's own server is broken (HTTP 500-599)."""
    response = httpx2.Response(status, request=REQUEST)
    return openai.InternalServerError("oops", response=response, body=None)


@pytest.mark.parametrize(
    "error", [openai.APITimeoutError(request=REQUEST), server_error(500), server_error(503)]
)
def test_hanging_or_broken_provider_rests_for_a_minute(error: Exception) -> None:
    clock = FakeClock()
    cooldowns = Cooldowns(clock)
    groq = failing_client(error)
    clients = {"groq": groq, "gemini": fake_client("hi")}

    for _ in range(3):
        assert ask([], [GROQ, GEMINI], factory(clients), cooldowns).provider == "gemini"
    assert groq.chat.completions.create.call_count == 1  # only the first message waited

    clock.now += DEFAULT_COOLDOWN_SECONDS + 1
    ask([], [GROQ, GEMINI], factory(clients), cooldowns)
    assert groq.chat.completions.create.call_count == 2  # tried again after a minute


@pytest.mark.parametrize(
    "error",
    [
        openai.APIConnectionError(request=REQUEST),  # usually our own internet
        openai.AuthenticationError("bad key", response=httpx2.Response(401, request=REQUEST), body=None),
    ],
)
def test_errors_that_resting_cannot_fix_start_no_cooldown(error: Exception) -> None:
    cooldowns = Cooldowns(FakeClock())
    clients = {"groq": failing_client(error), "gemini": fake_client("hi")}
    ask([], [GROQ, GEMINI], factory(clients), cooldowns)
    assert cooldowns.remaining("groq") == 0


def test_stream_that_hangs_halfway_rests_the_provider() -> None:
    cooldowns = Cooldowns(FakeClock())
    hanging = streaming_client(["Half a "], error_after=openai.APITimeoutError(request=REQUEST))
    clients = {"groq": hanging, "gemini": streaming_client(["hi"])}

    assert list(ask_stream([], [GROQ, GEMINI], factory(clients), cooldowns)) == ["Half a "]
    second = ask_stream([], [GROQ, GEMINI], factory(clients), cooldowns)
    assert list(second) == ["hi"]
    assert second.provider == "gemini"


def test_cooldown_survives_another_thread_removing_the_entry() -> None:
    cooldowns = Cooldowns()
    cooldowns.start("groq", -1)  # already over

    def clock_while_another_thread_cleans_up() -> float:
        cooldowns.clear()
        return 10_000_000_000.0

    cooldowns._clock = clock_while_another_thread_cleans_up
    assert cooldowns.remaining("groq") == 0.0


# --- counting tokens (Task 2.5.5) -------------------------------------------


def usage(prompt: int, reply: int, cached: int | None = None) -> SimpleNamespace:
    """Token counts, shaped like the openai package's usage object."""
    details = None if cached is None else SimpleNamespace(cached_tokens=cached)
    return SimpleNamespace(prompt_tokens=prompt, completion_tokens=reply, prompt_tokens_details=details)


def client_with_chunks(chunks: list) -> MagicMock:
    client = MagicMock()
    client.chat.completions.create.return_value = iter(chunks)
    return client


def test_stream_reports_token_counts(caplog) -> None:
    caplog.set_level(logging.INFO)
    # The counts come in a last chunk without any text.
    last = SimpleNamespace(choices=[], usage=usage(1900, 40, cached=1500))
    clients = {"groq": client_with_chunks([chunk("Hi"), last])}
    stream = ask_stream([], [GROQ], factory(clients))

    assert list(stream) == ["Hi"]
    assert stream.usage == Usage(prompt=1900, cached=1500, reply=40)
    assert "1900 in the prompt, 1500 reused, 40 in the reply" in caplog.text
    options = clients["groq"].chat.completions.create.call_args.kwargs["stream_options"]
    assert options == {"include_usage": True}


def test_newest_token_counts_win() -> None:
    # Gemini sends counts with every chunk, growing as the reply grows.
    first, second = chunk("Ho"), chunk("la")
    first.usage, second.usage = usage(900, 1), usage(900, 5)
    stream = ask_stream([], [GEMINI], factory({"gemini": client_with_chunks([first, second])}))

    assert "".join(stream) == "Hola"
    assert stream.usage == Usage(prompt=900, cached=None, reply=5)  # reuse not reported


def test_missing_token_counts_are_fine(caplog) -> None:
    caplog.set_level(logging.INFO)
    stream = ask_stream([], [GROQ], factory({"groq": streaming_client(["Hi"])}))
    assert list(stream) == ["Hi"]
    assert stream.usage is None
    assert "Tokens" not in caplog.text


def test_ask_logs_token_counts_too(caplog) -> None:
    caplog.set_level(logging.INFO)
    client = fake_client("hi")
    client.chat.completions.create.return_value.usage = usage(300, 20, cached=0)
    ask([], [GROQ], factory({"groq": client}))
    assert "300 in the prompt, 0 reused, 20 in the reply" in caplog.text
