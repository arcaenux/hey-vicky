"""Vicky's mind on its own thread.

A window must answer the mouse many times a second. If it waited for a reply from
the internet, everything would freeze. So the core (persona, memory, brain) lives
on a second thread, and the two sides only send each other messages:

- window -> mind: a queue of things you said
- mind -> window: Qt *signals*, which arrive safely on the window's thread

The memory database is opened here too, because a SQLite connection only works
in the thread that opened it.
"""

import json
import logging
import queue
import time
from collections.abc import Callable
from contextlib import closing
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from vicky.chat import handle_command
from vicky.config import load_memory_db_path, load_quiet_hours, load_user_name
from vicky.core import Companion
from vicky.memory.db import connect
from vicky.memory.recall import memory_section
from vicky.persona import Persona, character_prompt
from vicky.scheduler.reminders import open_reminders, take_due
from vicky.scheduler.thoughts import WORTH_SAYING, Rhythm, ask_for_thought, read_thought
from vicky.tools.all_tools import HOW_TO_USE, make_toolbox

logger = logging.getLogger(__name__)

# What she says when something in our own code breaks.
OOPS = "Something went wrong inside me. The details are in data/vicky.log."


# The model can't see her body, so we tell it. Otherwise she'd say "I can't climb".
BODY = (
    "You live on the user's screen as a small animated character. You can walk, climb the "
    "screen edges and use what's in your backpack: hoverboard, grapple, magnet boots, "
    "umbrella, laptop, drone, coffee. You can also change your colours. "
    "If asked to do one of these, it happens right after "
    "your reply, so just agree in a few words. Those gadgets are for fun; the real work is "
    "done by your tools. You two talk out loud, like friends on a call: 1 to 3 short "
    "sentences, contractions, no lists or formatting. React to what was said before you add "
    "something. Have opinions. Don't end every reply with a question or an offer to help. The "
    "user's words come from speech recognition: if a word makes no sense, think of one that "
    "sounds alike, and if you still can't tell, ask."
)


def make_companion(folders: list[Path] | None = None) -> Companion:
    """The real Vicky: your name, your memories, the last conversation."""
    persona = Persona(load_user_name())
    persona.extra = f"{BODY}\n{HOW_TO_USE}"
    companion = Companion.resume(persona, connect(load_memory_db_path()))
    companion.toolbox = make_toolbox(companion.db, folders or [])
    return companion


class Mind(QThread):
    """Runs the core on a second thread and reports back with signals."""

    ready = Signal(str)  # your name
    language = Signal(str)  # the language of the reply that starts now
    piece = Signal(int, str)  # number of the turn, next piece of the reply
    reply_done = Signal(int)
    notice = Signal(int, str)  # the answer to a command such as /memories
    question = Signal(str)  # a yes/no question, answered with answer()
    using = Signal(str)  # the name of the tool she uses now
    reminder = Signal(str)  # it's time for this
    thought = Signal(str)  # something she wants to say on her own
    quit_asked = Signal()

    def __init__(
        self,
        make: Callable[[], Companion] | None = None,
        folders: list[Path] | None = None,
    ) -> None:
        super().__init__()
        # Tests pass a function that makes a fake one.
        self._make = make or (lambda: make_companion(folders))
        self._rhythm = Rhythm(*load_quiet_hours())
        self._inbox: queue.Queue[tuple[int, str | float | None] | None] = queue.Queue()
        self._answers: queue.Queue[bool] = queue.Queue()
        self._newest_turn = 0
        self._stopped_turn = 0  # turns up to this one were interrupted
        self._closing = False
        self._checking = False  # a look at the reminders is already in the queue

    # --- called by the window (these only leave a message and return at once) ---

    def say(self, text: str) -> int:
        """Send Vicky a message or a command. Returns the number of this turn."""
        self._newest_turn += 1
        self._inbox.put((self._newest_turn, text))
        return self._newest_turn

    def check_reminders(self) -> None:
        """Look if it's time for a reminder. The window asks this every few seconds."""
        if not self._checking:
            self._checking = True
            self._inbox.put((0, None))

    def maybe_think(self, silence: float) -> None:
        """A quiet moment: if it's time, think of something. `silence` is in seconds."""
        if self._rhythm.may_think(time.monotonic(), silence, datetime.now().hour):
            self._inbox.put((0, silence))

    def interrupt(self) -> None:
        """Stop the current reply. What was said so far is still remembered."""
        self._stopped_turn = self._newest_turn

    def answer(self, yes: bool) -> None:
        """Your answer to a question."""
        self._answers.put(yes)

    def shut_down(self) -> None:
        """Finish up: save memories, close the database, end the thread."""
        self._closing = True
        self.interrupt()
        self._answers.put(False)  # in case it's still waiting for an answer
        self._inbox.put(None)

    # --- everything below runs on the second thread ---

    def run(self) -> None:
        """The thread's whole life: start up, answer messages, clean up."""
        try:
            companion = self._make()
        except Exception:  # noqa: BLE001 - show it in the bubble instead of vanishing
            logger.exception("Couldn't start the core")
            self.notice.emit(0, OOPS)
            return
        if companion.toolbox is not None:
            companion.toolbox.confirm = self._ask_you
            companion.toolbox.on_use = self.using.emit
        self.ready.emit(companion.persona.user_name)

        while (message := self._inbox.get()) is not None:
            turn, text = message
            if self._closing:
                continue
            try:
                if text is None:
                    self._ring(companion)
                    continue
                if isinstance(text, float):
                    self._think(companion, text)
                    continue
                self._handle(companion, turn, text)
            except Exception:  # noqa: BLE001 - one broken turn must not end the thread
                logger.exception("A turn failed")
                self.notice.emit(turn, OOPS)

        try:
            companion.end_session()
        except Exception:  # noqa: BLE001
            logger.exception("Couldn't save the last summary")
        if companion.db is not None:
            companion.db.close()

    def _ring(self, companion: Companion) -> None:
        """Report the reminders that are due."""
        self._checking = False
        if companion.db is None:
            return
        now = datetime.now()
        for row in take_due(companion.db, now):
            due = datetime.fromisoformat(row["due_at"])
            late = (now - due).total_seconds() > 120  # she wasn't running at the time
            when = f" It was for {due:%A at %H:%M}, but I wasn't there." if late else ""
            self.reminder.emit(f"Reminder: {row['text']}.{when}".replace("..", "."))

    def _think(self, companion: Companion, silence: float) -> None:
        """Have a thought of her own, and say it only if it's worth it."""
        if companion.db is None:
            return
        character = character_prompt(companion.persona.user_name)
        plans = [f"- {row['text']} ({row['due_at']})" for row in open_reminders(companion.db)[:5]]
        notes = companion.db.execute("SELECT text FROM notes ORDER BY id DESC LIMIT 3").fetchall()
        plans += [f"- note: {row['text'][:120]}" for row in notes]
        request = ask_for_thought(
            character,
            memory_section(companion.db, ""),
            "\n".join(plans),
            self._rhythm.said,
            datetime.now(),
            silence,
        )
        answer = companion.memory_ask(request)
        thought = read_thought(answer.text) if answer.provider else None
        if thought and thought.worth >= WORTH_SAYING and thought.look_up and companion.toolbox:
            # She wants to know more first. Then she thinks again, with what she found.
            found = companion.toolbox.use("search_web", f'{{"words": {json.dumps(thought.look_up)}}}')
            follow_up = {
                "role": "user",
                "content": f"What you found:\n{found[:2500]}\n\nNow give the final JSON, in your "
                "own words. If this isn't good enough to mention, give it a low worth.",
            }
            said = {"role": "assistant", "content": answer.text}
            answer = companion.memory_ask([*request, said, follow_up])
            thought = read_thought(answer.text) if answer.provider else None
        if thought is None or thought.worth < WORTH_SAYING or not self._inbox.empty():
            logger.info("Had a thought and kept it to herself")
            return
        self._rhythm.spoke(time.monotonic(), thought.say)
        companion.remark(thought.say)
        self.thought.emit(thought.say)

    def _handle(self, companion: Companion, turn: int, text: str) -> None:
        """One message: a command, or something for Vicky to reply to."""
        result = handle_command(companion, text, self._ask_you)
        if result == "QUIT":
            self.quit_asked.emit()
        elif result is not None:
            self.notice.emit(turn, result)
        else:
            if companion.toolbox is not None:
                companion.toolbox.may_go_on = lambda: turn > self._stopped_turn
            with closing(companion.reply(text)) as reply:
                for number, piece in enumerate(reply):
                    if number == 0:  # "Spanish mode" may just have changed it
                        self.language.emit(companion.persona.language)
                    self.piece.emit(turn, piece)
                    if turn <= self._stopped_turn:
                        break
            self.reply_done.emit(turn)
            companion.after_reply_in_background()

    def _ask_you(self, question: str) -> bool:
        """Show a yes/no question in the bubble and wait here for the answer."""
        while not self._answers.empty():  # forget clicks from an earlier question
            self._answers.get_nowait()
        if self._closing:
            return False
        self.question.emit(question)
        return self._answers.get()
