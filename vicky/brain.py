"""Vicky's brain: the one door to the LLM.

Every model call in the project goes through this module.

- `ask(messages)` tries each provider in order (from PROVIDER_ORDER).
  If one errors, times out or is rate-limited (HTTP 429), it logs why and
  tries the next one. This is called *fallback*.
- If every provider fails, Vicky answers with a friendly fallback line
  instead of crashing.
- `ask_stream(messages)` does the same, but hands back the reply in small
  chunks as they arrive (streaming).
- A provider that says "too many requests" (HTTP 429), hangs, or has a broken
  server is put on a short *cooldown*: we skip it for a while instead of
  waiting for it on every message. This idea is called a *circuit breaker*.
"""

import logging
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from functools import lru_cache

import openai
from openai import OpenAI

from vicky.config import ProviderSettings, load_memory_providers, load_providers
from vicky.tools.toolbox import Toolbox

logger = logging.getLogger(__name__)

# How long to wait for a provider before giving up (seconds).
TIMEOUT_SECONDS = 15.0

# What Vicky says when no provider can answer. Short and in character,
# so the chat keeps feeling like her even when the internet doesn't work.
FALLBACK_LINE = "Ugh, I can't reach my brain right now. Give me a minute and try again?"

# What she says when there is no provider at all, usually the first time you start her.
NO_KEY_LINE = (
    "I don't have a key for an AI model yet, so I can't think. Right-click me, choose "
    "Name and key, and add a free one."
)

# A "factory" is a function that makes something. Tests swap in a factory
# that returns fake clients, so no real network calls happen.
ClientFactory = Callable[[ProviderSettings], OpenAI]

# How long to rest a provider when it doesn't say how long to wait,
# and the longest we'll ever wait (some daily limits ask for hours).
DEFAULT_COOLDOWN_SECONDS = 60.0
MAX_COOLDOWN_SECONDS = 3600.0

# After using tools this many times in a row, she has to answer.
MAX_TOOL_ROUNDS = 8


class Cooldowns:
    """Remembers which provider entries are resting, and until when.

    `clock` returns the current time in seconds. Tests pass a fake clock,
    so they can "jump forward in time" without actually waiting.
    time.monotonic is a clock that never jumps back (unlike wall-clock time).
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._until: dict[str, float] = {}  # entry name -> time it's ready again

    def start(self, name: str, seconds: float) -> None:
        """Put `name` on cooldown for `seconds`."""
        self._until[name] = self._clock() + seconds

    def remaining(self, name: str) -> float:
        """Seconds until `name` is ready again (0 if it's ready now)."""
        until = self._until.get(name)
        if until is None:
            return 0.0
        left = until - self._clock()
        if left <= 0:
            # The cooldown is over, forget it. pop(name, None) doesn't mind if
            # another thread removed the entry a moment ago; `del` would crash.
            self._until.pop(name, None)
            return 0.0
        return left

    def clear(self) -> None:
        """Forget all cooldowns."""
        self._until.clear()


# One shared set of cooldowns for the whole program.
COOLDOWNS = Cooldowns()


@dataclass
class Answer:
    """The result of ask(): the reply and who produced it."""

    text: str
    provider: str | None  # None means every provider failed (fallback line)
    errors: list[str] = field(default_factory=list)  # why earlier providers failed


@dataclass
class ToolCall:
    """The model asks for a tool. It arrives in pieces, just like text."""

    id: str = ""
    name: str = ""
    arguments: str = ""  # JSON text, for example {"text": "call mom", "minutes": 20}
    extra: dict | None = None  # Gemini's secret note to itself; it wants it back
    result: str = ""  # what our code answered


@dataclass
class ToolRound:
    """The tools one provider asked for in one go."""

    provider: str
    said: str  # text it wrote before asking
    calls: list[ToolCall]


@dataclass(frozen=True)
class Usage:
    """How many tokens one request used."""

    prompt: int  # everything we sent
    cached: int | None  # the part of it the provider could reuse; None = not reported
    reply: int  # what the model wrote


def make_client(provider: ProviderSettings) -> OpenAI:
    """Create an OpenAI-compatible client pointed at this provider.

    Groq and Gemini both speak the same "Chat Completions" format that
    OpenAI invented, so one package works for all of them. Only the
    base_url (where to send requests) and the API key change.
    max_retries=0: we handle failures ourselves, with fallback.
    """
    return OpenAI(
        api_key=provider.api_key,
        base_url=provider.base_url,
        timeout=TIMEOUT_SECONDS,
        max_retries=0,
    )


def call_provider(
    provider: ProviderSettings,
    messages: list[dict],
    client: OpenAI | None = None,
    timeout: float | None = None,
) -> str:
    """Send `messages` to one provider and return the reply text.

    `messages` is a list like [{"role": "user", "content": "hi"}].
    `client` can be passed in by tests, so no real network call happens.
    Errors (bad key, timeout, rate limit) are raised to the caller.
    """
    if client is None:
        client = make_client(provider)
    response = client.chat.completions.create(
        model=provider.model,
        messages=messages,
        **_options(provider),
        **({"timeout": timeout} if timeout else {}),
    )
    log_usage(provider, read_usage(response))
    # The API can return several alternative replies ("choices"); we ask for one.
    return response.choices[0].message.content or ""


def ask(
    messages: list[dict],
    providers: list[ProviderSettings] | None = None,
    client_factory: ClientFactory = make_client,
    cooldowns: Cooldowns = COOLDOWNS,
    timeout: float | None = None,
) -> Answer:
    """Get a reply, trying providers in order until one works.

    `providers` defaults to the ones in `.env`. Tests pass their own,
    along with a `client_factory` that makes fake clients and their own
    `cooldowns`. `timeout` allows more seconds than usual, for long answers.
    """
    if providers is None:
        providers = default_providers()

    errors: list[str] = []
    for provider in ready_providers(providers, cooldowns):
        try:
            text = call_provider(provider, messages, client=client_factory(provider), timeout=timeout)
        except Exception as error:  # noqa: BLE001 - any failure means "try the next one"
            reason = handle_failure(provider, error, cooldowns)
            errors.append(f"{provider.display_name}: {reason}")
            continue

        if not text.strip():
            # An empty reply is useless to the user, so treat it as a failure.
            logger.warning("Provider %s returned an empty reply", provider.display_name)
            errors.append(f"{provider.display_name}: empty reply")
            continue

        logger.info("Answered by %s", provider.display_name)
        return Answer(text=text, provider=provider.display_name, errors=errors)

    logger.error("All providers failed: %s", "; ".join(errors) or "none configured")
    return Answer(text=FALLBACK_LINE if errors else NO_KEY_LINE, provider=None, errors=errors)


class ReplyStream:
    """A reply that arrives piece by piece. Use it in a for loop.

    Streaming means the provider sends the reply in small chunks as it
    writes them, instead of all at once at the end. The user sees text
    sooner, and the voice can start speaking before the reply
    is finished.

    Fallback rule: if a provider fails *before* its first chunk, we quietly
    try the next one. Once text has been shown we can't take it back, so a
    failure after that just ends the reply early.

    With a toolbox, the model may ask for tools first. Then we use them, send the
    results back and ask again, until it answers with words only.

    After the loop, `.provider` says who answered (None = fallback line).
    """

    def __init__(
        self,
        messages: list[dict],
        providers: list[ProviderSettings] | None = None,
        client_factory: ClientFactory = make_client,
        cooldowns: Cooldowns = COOLDOWNS,
        toolbox: Toolbox | None = None,
    ) -> None:
        self.toolbox = toolbox
        self.rounds: list[ToolRound] = []  # the tools used so far
        self._calls: list[ToolCall] = []  # what the current stream asks for
        self.messages = messages
        self.providers = default_providers() if providers is None else providers
        self.client_factory = client_factory
        self.cooldowns = cooldowns
        self.provider: str | None = None
        self.errors: list[str] = []
        self.usage: Usage | None = None  # token counts, known after the last chunk

    def __iter__(self) -> Iterator[str]:
        """Yield the reply in pieces, using tools in between when the model asks."""
        while True:
            said = yield from self._one_answer()
            if not self._calls:
                return
            self._use_tools(said)

    def _use_tools(self, said: str) -> None:
        """Do what the model asked for, and remember the results for the next request."""
        for call in self._calls:
            call.result = self.toolbox.use(call.name, call.arguments)
        self.rounds.append(ToolRound(self.provider or "", said, self._calls))

    def _one_answer(self) -> Iterator[str]:
        """Text from the first provider that starts answering. Returns all of it."""
        self._calls = []
        for provider in ready_providers(self.providers, self.cooldowns):
            chunks = self._chunks_from(provider)
            said = ""
            try:
                # Wait for the first piece of text. Errors here mean "try the next one".
                said = next(chunks)
            except StopIteration:
                if not self._calls:  # neither words nor tools
                    self._fail(provider, "empty reply")
                    continue
            except Exception as error:  # noqa: BLE001
                self._calls = []
                reason = handle_failure(provider, error, self.cooldowns)
                self.errors.append(f"{provider.display_name}: {reason}")
                continue

            self.provider = provider.display_name
            logger.info("Answered by %s (streaming)", provider.display_name)
            if said:
                yield said
            try:
                for piece in chunks:
                    said += piece
                    yield piece
                log_usage(provider, self.usage)
            except Exception as error:  # noqa: BLE001
                # Too late to switch providers: part of the reply is already shown.
                self._calls = []  # half a request must never be carried out
                logger.warning("Stream from %s broke mid-reply", provider.display_name)
                handle_failure(provider, error, self.cooldowns)
            return said

        logger.error("All providers failed: %s", "; ".join(self.errors) or "none configured")
        if self.rounds:  # something was done already, so at least say what
            yield "\n".join(call.result for call in self.rounds[-1].calls)
        else:
            yield FALLBACK_LINE if self.errors else NO_KEY_LINE
        return ""

    def _chunks_from(self, provider: ProviderSettings) -> Iterator[str]:
        """Ask one provider for a streamed reply. Yields text, and collects tool calls."""
        self._calls = []
        client = self.client_factory(provider)
        options = _options(provider)
        if self.toolbox is not None and len(self.rounds) < MAX_TOOL_ROUNDS:
            options["tools"] = self.toolbox.specs()
        stream = client.chat.completions.create(
            model=provider.model,
            messages=self.messages + tool_messages(self.rounds, provider),
            stream=True,
            stream_options={"include_usage": True},  # also send the token counts
            **options,
        )
        for chunk in stream:
            # Most providers send the counts once, in a last chunk without text.
            # Gemini sends them with every chunk, so we keep the newest.
            self.usage = read_usage(chunk) or self.usage
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            for part in getattr(delta, "tool_calls", None) or []:
                collect_call(self._calls, part)
            if delta.content:
                yield delta.content

    def _fail(self, provider: ProviderSettings, reason: str) -> None:
        """Log and remember why a provider failed."""
        logger.warning("Provider %s failed: %s", provider.display_name, reason)
        self.errors.append(f"{provider.display_name}: {reason}")


def ask_stream(
    messages: list[dict],
    providers: list[ProviderSettings] | None = None,
    client_factory: ClientFactory = make_client,
    cooldowns: Cooldowns = COOLDOWNS,
    toolbox: Toolbox | None = None,
) -> ReplyStream:
    """Like ask(), but the reply arrives in chunks. Loop over the result."""
    return ReplyStream(messages, providers, client_factory, cooldowns, toolbox)


def collect_call(calls: list[ToolCall], part) -> None:
    """Add a piece of a tool call to the list.

    Pieces of the same call have the same `index`. Gemini sends each call in one
    piece and leaves the index out, so there a name means "a new call".
    """
    index = getattr(part, "index", None)
    function = part.function
    if index is None:
        index = len(calls) if function and function.name or not calls else len(calls) - 1
    while len(calls) <= index:
        calls.append(ToolCall())
    call = calls[index]
    call.id = part.id or call.id or f"call_{index}"
    if function:
        call.name += function.name or ""
        call.arguments += function.arguments or ""
    call.extra = (getattr(part, "model_extra", None) or {}).get("extra_content") or call.extra


def tool_messages(rounds: list[ToolRound], provider: ProviderSettings) -> list[dict]:
    """The tools used so far, as messages for this provider.

    A provider gets its own requests back in the official format. For another provider
    (after a fallback) we describe them in words, because the formats have small
    differences, such as Gemini's notes, that the others don't accept.
    """
    messages: list[dict] = []
    for used in rounds:
        if used.provider == provider.display_name:
            calls = []
            for call in used.calls:
                item = {
                    "id": call.id,
                    "type": "function",
                    "function": {"name": call.name, "arguments": call.arguments or "{}"},
                }
                if call.extra:
                    item["extra_content"] = call.extra
                calls.append(item)
            messages.append({"role": "assistant", "content": used.said or None, "tool_calls": calls})
            messages += [
                {"role": "tool", "tool_call_id": call.id, "content": call.result} for call in used.calls
            ]
        else:
            done = "\n".join(f"- {call.name}: {call.result}" for call in used.calls)
            messages.append(
                {
                    "role": "user",
                    "content": "(Automatic note, not from the user. These tools were already "
                    f"used for this request, so don't use them again for it:\n{done})",
                }
            )
    return messages


def ready_providers(providers: list[ProviderSettings], cooldowns: Cooldowns) -> list[ProviderSettings]:
    """The providers to try now: everyone not on cooldown, in order.

    If *every* provider is cooling down, we try them all anyway (the one
    that's ready soonest first): an attempt beats a guaranteed fallback line.
    """
    ready = []
    for provider in providers:
        left = cooldowns.remaining(provider.display_name)
        if left > 0:
            logger.info("Skipping %s: cooling down for %.0fs", provider.display_name, left)
        else:
            ready.append(provider)
    if ready or not providers:
        return ready
    logger.warning("Every provider is cooling down; trying them anyway.")
    return sorted(providers, key=lambda p: cooldowns.remaining(p.display_name))


def needs_rest(error: Exception) -> bool:
    """True if trying this provider again right away would likely fail or hang too.

    "Could not connect" isn't included: that's usually our own internet, not
    the provider. Careful: in the openai package a timeout is a special kind of
    connection error, so we name APITimeoutError here, never APIConnectionError.
    """
    if isinstance(error, (openai.RateLimitError, openai.APITimeoutError)):
        return True
    # HTTP 500-599 means the provider's own server is having trouble.
    return isinstance(error, openai.APIStatusError) and error.status_code >= 500


def handle_failure(provider: ProviderSettings, error: Exception, cooldowns: Cooldowns) -> str:
    """Log why a provider failed, rest it if that helps, and return the reason."""
    reason = describe_error(error)
    if needs_rest(error):
        seconds = cooldown_seconds(error)
        cooldowns.start(provider.display_name, seconds)
        reason += f", resting for {seconds:.0f}s"
    logger.warning("Provider %s failed: %s", provider.display_name, reason)
    return reason


def cooldown_seconds(error: Exception) -> float:
    """How long to rest a provider: its own retry-after, or a default.

    Kept between 1 second and MAX_COOLDOWN_SECONDS so a strange header
    can't make us wait forever.
    """
    seconds = retry_after_seconds(getattr(error, "response", None))
    if seconds is None:
        seconds = DEFAULT_COOLDOWN_SECONDS
    return min(max(seconds, 1.0), MAX_COOLDOWN_SECONDS)


def retry_after_seconds(response) -> float | None:
    """Read the wait time a provider sent with its error, if any.

    Providers say "wait this long" in a response *header*:
    - `retry-after-ms: 1500`  (milliseconds)
    - `retry-after: 30`       (seconds)
    - `retry-after: Sun, 29 Nov 2026 14:05:00 GMT`  (a date)
    Returns None if there's no usable header.
    """
    headers = getattr(response, "headers", None)
    if not headers:
        return None

    millis = headers.get("retry-after-ms")
    if millis:
        try:
            return float(millis) / 1000
        except ValueError:
            pass

    value = headers.get("retry-after")
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return (when - datetime.now(UTC)).total_seconds()


def read_usage(response) -> Usage | None:
    """The token counts in a reply or chunk, or None if it has none."""
    usage = getattr(response, "usage", None)
    if usage is None:
        return None
    details = getattr(usage, "prompt_tokens_details", None)
    return Usage(
        prompt=usage.prompt_tokens or 0,
        cached=getattr(details, "cached_tokens", None),
        reply=usage.completion_tokens or 0,
    )


def log_usage(provider: ProviderSettings, usage: Usage | None) -> None:
    """Write the token counts to the log, if the provider sent any."""
    if usage is None:
        return
    reused = "an unknown number" if usage.cached is None else usage.cached
    logger.info(
        "Tokens (%s): %d in the prompt, %s reused, %d in the reply",
        provider.display_name,
        usage.prompt,
        reused,
        usage.reply,
    )


@lru_cache(maxsize=1)
def _cached_providers() -> tuple[ProviderSettings, ...]:
    """Load providers from `.env` once and remember them (lru_cache)."""
    return tuple(load_providers())


def forget_providers() -> None:
    """Read the settings again before the next message, because a key was changed."""
    _cached_providers.cache_clear()
    _cached_memory_providers.cache_clear()


def check_key(provider: ProviderSettings, client_factory: ClientFactory = make_client) -> bool | None:
    """Does the service accept this key? None = we can't tell, for example without internet."""
    try:
        client_factory(provider).models.list()
    except openai.APIStatusError as error:
        # 401 and 403 mean "wrong key". Gemini says 400 for that.
        return False if error.status_code in (400, 401, 403) else None
    except Exception as error:  # noqa: BLE001 - never a reason to stop the setup
        logger.warning("Couldn't check the key: %s", describe_error(error))
        return None
    return True


def default_providers() -> list[ProviderSettings]:
    """The providers from `.env`, loaded only the first time we need them."""
    return list(_cached_providers())


@lru_cache(maxsize=1)
def _cached_memory_providers() -> tuple[ProviderSettings, ...]:
    """Load the memory providers from `.env` once and remember them."""
    return tuple(load_memory_providers())


def ask_for_memory(messages: list[dict]) -> Answer:
    """ask() for background memory work, using MEMORY_PROVIDER_ORDER.

    Summaries and fact extraction go through here, so they're still behind
    the brain's one door, but they spare the chat providers' rate limits.
    """
    return ask(messages, providers=list(_cached_memory_providers()))


def describe_error(error: Exception) -> str:
    """Turn an exception into a short, key-free reason for the logs."""
    if isinstance(error, openai.RateLimitError):
        return "rate limited (HTTP 429)"
    if isinstance(error, openai.APITimeoutError):
        return f"timed out after {TIMEOUT_SECONDS:.0f}s"
    if isinstance(error, openai.APIConnectionError):
        return "could not connect"
    if isinstance(error, openai.AuthenticationError):
        return "API key rejected (HTTP 401)"
    if isinstance(error, openai.APIStatusError):
        return f"HTTP {error.status_code}"
    return f"{type(error).__name__}: {error}"


def _options(provider: ProviderSettings) -> dict:
    """Optional request settings; only the ones actually set are sent."""
    options: dict = {}
    if provider.reasoning_effort:
        # Reasoning models "think" before answering. Lower effort = faster,
        # shorter thinking. Groq and Gemini both read this same parameter.
        options["reasoning_effort"] = provider.reasoning_effort
    return options
