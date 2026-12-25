"""Tests for tool calling in the brain, with pretend providers."""

from types import SimpleNamespace as Bag

import openai

from tests.test_brain import GEMINI, GROQ, REQUEST, FakeClock, chunk, client_with_chunks, factory
from vicky.brain import FALLBACK_LINE, MAX_TOOL_ROUNDS, Cooldowns, ask_stream
from vicky.tools.toolbox import Tool, Toolbox


def asks_for(name=None, arguments=None, index=0, id=None, extra=None):
    """A chunk with a piece of a tool call."""
    part = Bag(id=id, index=index, function=Bag(name=name, arguments=arguments))
    part.model_extra = {"extra_content": extra} if extra else {}
    return Bag(choices=[Bag(delta=Bag(content=None, tool_calls=[part]))])


def answers(*replies):
    """A client that gives one reply (a list of chunks, or an error) per request."""
    client = client_with_chunks([])
    client.chat.completions.create.side_effect = [
        reply if isinstance(reply, Exception) else iter(reply) for reply in replies
    ]
    return client


def box(done: list) -> Toolbox:
    values = {"what": {"type": "string"}}
    return Toolbox([Tool("make", "", lambda what: done.append(what) or f"Made {what}.", values)])


def ask(clients: dict, toolbox: Toolbox, providers=(GROQ, GEMINI)):
    messages = [{"role": "user", "content": "make tea"}]
    return ask_stream(messages, list(providers), factory(clients), Cooldowns(FakeClock()), toolbox)


def sent(client, request: int) -> dict:
    return client.chat.completions.create.call_args_list[request].kwargs


CALL = [asks_for("make", "", id="c1"), asks_for(None, '{"wh'), asks_for(None, 'at": "tea"}')]


def test_the_model_asks_our_code_does_it_and_the_model_answers() -> None:
    done = []
    groq = answers([chunk("One sec. "), *CALL], [chunk("Tea is ready.")])
    stream = ask({"groq": groq}, box(done))
    assert list(stream) == ["One sec. ", "Tea is ready."]
    assert done == ["tea"]
    assert sent(groq, 0)["tools"][0]["function"]["name"] == "make"
    asked, result = sent(groq, 1)["messages"][-2:]
    assert asked["content"] == "One sec. "
    assert asked["tool_calls"][0]["function"] == {"name": "make", "arguments": '{"what": "tea"}'}
    assert result == {"role": "tool", "tool_call_id": "c1", "content": "Made tea."}


def test_gemini_gets_its_secret_note_back() -> None:
    note = {"google": {"thought_signature": "abc"}}
    first = asks_for("make", '{"what": "tea"}', index=None, id="a", extra=note)
    second = asks_for("make", '{"what": "cake"}', index=None, id="b")
    done = []
    gemini = answers([first, second], [chunk("Done.")])
    assert list(ask({"gemini": gemini}, box(done), [GEMINI])) == ["Done."]
    assert done == ["tea", "cake"]
    calls = sent(gemini, 1)["messages"][-3]["tool_calls"]
    assert calls[0]["extra_content"] == note and "extra_content" not in calls[1]


def test_another_provider_goes_on_without_doing_it_twice() -> None:
    done = []
    clients = {
        "groq": answers(CALL, openai.APITimeoutError(request=REQUEST)),
        "gemini": answers([chunk("Tea is ready.")]),
    }
    assert list(ask(clients, box(done))) == ["Tea is ready."]
    assert done == ["tea"]
    note = sent(clients["gemini"], 0)["messages"][-1]
    assert note["role"] == "user" and "Made tea." in note["content"]
    assert "Automatic note" in note["content"]


def test_if_nobody_can_finish_you_still_hear_what_was_done() -> None:
    error = openai.APITimeoutError(request=REQUEST)
    clients = {"groq": answers(CALL, error), "gemini": answers(error)}
    assert list(ask(clients, box([]))) == ["Made tea."]


def test_half_a_request_is_never_carried_out() -> None:
    done = []

    def breaks():
        yield chunk("Okay, ")
        yield asks_for("make", '{"what": "te', id="c1")
        raise openai.APITimeoutError(request=REQUEST)

    groq = client_with_chunks([])
    groq.chat.completions.create.side_effect = [breaks()]
    assert list(ask({"groq": groq}, box(done), [GROQ])) == ["Okay, "]
    assert done == []


def test_she_cannot_use_tools_forever() -> None:
    done = []
    groq = answers(*[list(CALL)] * MAX_TOOL_ROUNDS, [chunk("Enough.")])
    assert list(ask({"groq": groq}, box(done), [GROQ])) == ["Enough."]
    assert len(done) == MAX_TOOL_ROUNDS
    assert "tools" not in sent(groq, MAX_TOOL_ROUNDS)


def test_without_a_toolbox_nothing_changes() -> None:
    groq = answers(openai.APITimeoutError(request=REQUEST))
    stream = ask_stream([], [GROQ], factory({"groq": groq}), Cooldowns(FakeClock()))
    assert list(stream) == [FALLBACK_LINE]
    assert "tools" not in sent(groq, 0)
