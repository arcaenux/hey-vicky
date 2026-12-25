"""Tools: things Vicky can really do, and how the model asks for them.

A language model can only write text. With *tool calling* we give it a list of tools:
name, description, and which values they need. When it wants one, it doesn't answer with
words but with a request such as `set_reminder {"text": "call mom", "minutes": 20}`.
**Our code** decides whether to do it, does it, and sends the result back as text. Then
the model writes its answer.

So the model never touches your computer itself. Everything goes through `Toolbox.use()`.
"""

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


class ToolProblem(Exception):
    """Something the model should hear about, for example "that time has passed"."""


@dataclass(frozen=True)
class Tool:
    """One thing she can do."""

    name: str
    description: str  # the model reads this to decide when to use it
    run: Callable[..., str]  # returns what happened, in words
    values: dict[str, dict] = field(default_factory=dict)  # what it needs, as JSON schema
    needed: tuple[str, ...] = ()  # the values that must always be there
    # For anything that deletes, sends or spends: the question you must answer with yes.
    question: Callable[..., str] | None = None

    def spec(self) -> dict:
        """The description in the format that the providers expect."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": self.values,
                    "required": list(self.needed),
                },
            },
        }


class Toolbox:
    """All tools, and the only way to use them."""

    def __init__(self, tools: list[Tool], confirm: Callable[[str], bool] = lambda question: False) -> None:
        self._tools = {tool.name: tool for tool in tools}
        self.confirm = confirm  # asks you a yes/no question; without one the answer is no
        self.may_go_on: Callable[[], bool] = lambda: True  # False after you pressed Stop
        self.on_use: Callable[[str], None] = lambda name: None  # so her body can join in

    def specs(self) -> list[dict]:
        """The descriptions of all tools, for the model."""
        return [tool.spec() for tool in self._tools.values()]

    def use(self, name: str, arguments: str) -> str:
        """Do what the model asked for. Always returns text, also when it goes wrong."""
        tool = self._tools.get(name)
        if tool is None:
            return f"Problem: there is no tool called {name}."
        if not self.may_go_on():
            return "Not done: the user pressed Stop."
        try:
            values = json.loads(arguments or "{}")
            if not isinstance(values, dict):
                raise ValueError
        except ValueError:
            return "Problem: the values weren't valid JSON."
        # The model can invent values, so we only pass on the ones we know.
        values = {key: value for key, value in values.items() if key in tool.values}
        missing = [key for key in tool.needed if values.get(key) in (None, "")]
        if missing:
            return f"Problem: missing {', '.join(missing)}."
        self.on_use(name)
        try:
            if tool.question is not None and not self.confirm(tool.question(**values)):
                return "Not done: the user said no."
            result = tool.run(**values)
        except ToolProblem as problem:
            logger.info("Tool %s: not possible", name)
            return f"Problem: {problem}"
        except Exception:  # noqa: BLE001 - a broken tool must not end the conversation
            logger.exception("Tool %s failed", name)
            return "Problem: this tool failed. Tell the user it didn't work."
        logger.info("Used the tool %s", name)
        return result
