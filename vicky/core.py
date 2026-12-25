"""The core: the hub every message goes through.

Your words arrive here, typed or spoken. For each message, the core:
1. checks for a language switch (persona),
2. builds the messages: system prompt + recent conversation history,
3. asks the brain for a streamed reply,
4. remembers the exchange: in memory for this session, and in the
   database (if there is one) so it survives a restart.

Modules don't call each other directly; they all go through here.
"""

import logging
import sqlite3
import time
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from vicky.brain import Answer, ReplyStream, ask_for_memory, ask_stream
from vicky.memory import facts, lessons, log, recall, summaries
from vicky.memory.db import connect, database_path
from vicky.persona import Persona
from vicky.tools.toolbox import Toolbox

logger = logging.getLogger(__name__)

# How many past messages (user + assistant) we send with each request.
# Models can only read a limited amount of text at once (the *context
# window*), and every message costs tokens, so we keep only the recent ones.
MAX_HISTORY = 20

# For this long, your message may be an answer to something she said on her own.
REMARK_SECONDS = 600

# Messages shorter than this ("ok", "thanks!") aren't checked for facts,
# which saves a model call per small reply.
MIN_WORDS_FOR_FACTS = 4

# Name of the background thread for memory work. It shows up in log records.
MEMORY_THREAD = "memory"

# (user message id, user text, reply text) of one real exchange.
Exchange = tuple[int | None, str, str]

StreamFunction = Callable[[list[dict]], ReplyStream]
AskFunction = Callable[[list[dict]], Answer]


class Companion:
    """One chat session with Vicky: persona + conversation history + memory."""

    def __init__(
        self,
        persona: Persona,
        stream_fn: StreamFunction = ask_stream,
        db: sqlite3.Connection | None = None,
        session_id: str | None = None,
        memory_ask: AskFunction = ask_for_memory,
        toolbox: Toolbox | None = None,
    ) -> None:
        self.persona = persona
        self.stream_fn = stream_fn  # tests swap in a fake brain here
        self.memory_ask = memory_ask  # the brain for background memory work
        self.toolbox = toolbox  # what she can do; None = only talk
        self.db = db  # None = don't save anything (used by some tests)
        self.session_id = session_id or log.new_session_id()
        self.history: list[dict] = []
        self.last_provider: str | None = None
        self._remark: tuple[float, str] | None = None  # what she said on her own, and when
        # The last real exchange, waiting to be checked for facts.
        self._last_exchange: Exchange | None = None
        # One background thread for memory work. With a single worker, jobs run
        # one after another, in order. The thread starts with the first job.
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix=MEMORY_THREAD)
        self._newest_job: Future | None = None

    @classmethod
    def resume(
        cls,
        persona: Persona,
        db: sqlite3.Connection,
        stream_fn: StreamFunction = ask_stream,
        memory_ask: AskFunction = ask_for_memory,
    ) -> "Companion":
        """Continue the last session saved in `db`, or start a new one if there's none."""
        session_id = log.last_session_id(db)
        companion = cls(persona, stream_fn=stream_fn, db=db, session_id=session_id, memory_ask=memory_ask)
        if session_id is not None:
            companion.history = log.recent_messages(db, session_id, MAX_HISTORY)
            companion._trim()
        return companion

    def reply(self, user_text: str) -> Iterator[str]:
        """Yield Vicky's reply to `user_text`, chunk by chunk.

        If the reply is stopped early (Ctrl+C now, talking over her later),
        the part that was already shown is still remembered.
        """
        self.persona.update_language(user_text)
        self._last_exchange = None  # set below once there's a real reply
        user_message_id = self._remember("user", user_text)

        # The system prompt is rebuilt every turn, so it always has the
        # current time, language, latest character.md and the memories that
        # fit this message. It's not stored in the history, so trimming
        # never removes it.
        memories = recall.memory_section(self.db, user_text) if self.db is not None else ""
        system = self.persona.system_prompt(memories=memories)
        if self.db is not None:
            system = "\n".join(filter(None, [system, lessons.lessons_section(self.db)]))
        if self._remark and time.monotonic() - self._remark[0] < REMARK_SECONDS:
            system += f"\nA moment ago you said this on your own: “{self._remark[1]}”"
        messages = [{"role": "system", "content": system}]
        messages += self.history

        if self.toolbox is None:
            stream = self.stream_fn(messages)
        else:
            stream = self.stream_fn(messages, toolbox=self.toolbox)
        parts: list[str] = []
        try:
            for piece in stream:
                parts.append(piece)
                yield piece
        finally:
            # `finally` runs however the loop ends: normally, on Ctrl+C, or when
            # the caller closes this generator halfway through a reply.
            self.last_provider = stream.provider
            if stream.provider is not None and parts:
                # Only real replies are remembered. The "can't reach my brain"
                # line would just confuse the model next turn.
                reply_text = "".join(parts)
                self._remember("assistant", reply_text)
                self._last_exchange = (user_message_id, user_text, reply_text)

    def remark(self, text: str) -> None:
        """She said something without being asked. Your next message may be about it."""
        self._remark = (time.monotonic(), text)

    def after_reply(self) -> None:
        """Memory upkeep after a reply, done right here: the caller waits for it.

        The chat uses after_reply_in_background(). This direct version keeps
        the tests simple.
        """
        exchange = self._take_exchange()
        if self.db is not None:
            self._upkeep(self.db, self.session_id, exchange)

    def after_reply_in_background(self) -> None:
        """Start the memory upkeep on the background thread and return at once."""
        exchange = self._take_exchange()
        if self.db is None:
            return
        # The job gets its own copy of what it needs. It must not read
        # self.session_id later, because the chat may have changed it by then.
        self._newest_job = self._worker.submit(
            self._background_upkeep, database_path(self.db), self.session_id, exchange
        )

    def wait_for_upkeep(self) -> None:
        """Wait until all background memory work is done.

        Jobs run in order, so when the newest is done, they all are.
        """
        if self._newest_job is not None:
            self._newest_job.result()
            self._newest_job = None

    def _background_upkeep(self, path: Path, session_id: str, exchange: Exchange | None) -> None:
        """The job that runs on the background thread."""
        try:
            # A SQLite connection only works in the thread that opened it, so
            # this thread opens its own.
            with closing(connect(path)) as db:
                self._upkeep(db, session_id, exchange)
        except Exception:  # noqa: BLE001 - failed memory work must never stop the chat
            # Errors on another thread are silent unless we log them ourselves.
            logger.exception("Memory upkeep failed")

    def _upkeep(self, db: sqlite3.Connection, session_id: str, exchange: Exchange | None) -> None:
        """Look for facts in `exchange`, and write a summary if it's time for one."""
        if exchange is not None:
            self._extract_facts(db, exchange)
        waiting = summaries.unsummarized(db, session_id)
        if len(waiting) >= summaries.SUMMARIZE_EVERY:
            self._summarize(db, session_id, waiting)

    def _take_exchange(self) -> Exchange | None:
        """Hand over the waiting exchange and clear it, so it's checked only once."""
        exchange, self._last_exchange = self._last_exchange, None
        return exchange

    def end_session(self) -> None:
        """Wrap up the session: summarize whatever isn't summarized yet."""
        if self.db is None:
            return
        self.wait_for_upkeep()
        waiting = summaries.unsummarized(self.db, self.session_id)
        if len(waiting) >= summaries.MIN_TO_SUMMARIZE:
            self._summarize(self.db, self.session_id, waiting)

    def new_session(self) -> None:
        """Start a fresh conversation. The old one stays in the database."""
        self.end_session()
        self._start_fresh()

    # /reset means the same as /new.
    reset = new_session

    # --- viewing and forgetting memories (the chat asks for confirmation) ---
    # These wait for the background work first. Otherwise a fact could be
    # saved just after the user asked to see or forget it.

    def memories(self) -> list:
        """Every stored fact, oldest first."""
        self.wait_for_upkeep()
        return facts.list_facts(self.db) if self.db is not None else []

    def get_memory(self, fact_id: int):
        """One fact by id, or None."""
        self.wait_for_upkeep()
        return facts.get_fact(self.db, fact_id) if self.db is not None else None

    def latest_memory(self):
        """The most recently learned or updated fact, or None."""
        self.wait_for_upkeep()
        return facts.latest_fact(self.db) if self.db is not None else None

    def forget(self, fact_id: int) -> bool:
        """Forget one fact everywhere it could still be sent from.

        The fact itself is only one copy. Summaries and the recent messages can
        mention it too, so we blank those summaries and start a fresh
        conversation. Returns True if the fact existed.
        """
        fact = self.get_memory(fact_id)  # this also waits for background work
        if fact is None:
            return False
        # Not end_session(): that would summarize the chat we want to forget.
        self._start_fresh()
        # Without a known source message, 0 means "every summary".
        summaries.blank_summaries_since(self.db, fact["source_message_id"] or 0)
        # The fact goes last: if something fails before this, it's still listed
        # in /memories and can be forgotten again.
        return facts.delete_fact(self.db, fact_id)

    def forget_everything(self) -> None:
        """Wipe all facts, summaries and the conversation log, and start fresh."""
        self.wait_for_upkeep()
        if self.db is not None:
            facts.wipe_all(self.db)
        self._start_fresh()

    def _start_fresh(self) -> None:
        """Begin a new, empty conversation, and keep it that way after a restart."""
        if self.db is not None:
            log.mark_fresh_start(self.db)
        self._last_exchange = None  # don't look for facts in the old conversation
        self.session_id = log.new_session_id()
        self.history.clear()

    def _summarize(self, db: sqlite3.Connection, session_id: str, rows: list) -> None:
        """Ask the brain to summarize `rows` and store the result."""
        request = summaries.build_summary_request(rows, self.persona.user_name)
        answer = self.memory_ask(request)
        if answer.provider is None:
            # No provider answered: try again next time instead of saving the fallback line.
            logger.warning("Couldn't summarize the conversation this time; will retry later.")
            return
        # Same rule as facts: money and account details are never stored.
        text = facts.scrub_blocked(answer.text)
        summaries.save_summary(db, session_id, text, rows[-1]["id"])
        logger.info("Saved a summary of %d messages (via %s)", len(rows), answer.provider)

    def _extract_facts(self, db: sqlite3.Connection, exchange: Exchange) -> None:
        """Ask the brain for new facts in one exchange and store them."""
        message_id, user_text, reply_text = exchange
        if len(user_text.split()) < MIN_WORDS_FOR_FACTS:
            return  # "ok", "thanks", "hi there": nothing worth remembering

        known = facts.list_facts(db)
        messages = [
            {"role": "user", "content": user_text},
            {"role": "assistant", "content": reply_text},
        ]
        request = facts.build_extraction_request(messages, known, self.persona.user_name)
        answer = self.memory_ask(request)
        if answer.provider is None:
            logger.warning("Couldn't check the last exchange for facts.")
            return

        known_ids = {row["id"] for row in known}
        for fact in facts.parse_facts(answer.text, known_ids):
            facts.save_fact(db, fact["text"], fact["category"], message_id, fact["replaces"])

    def _remember(self, role: str, content: str) -> int | None:
        """Add a message to the history and, if we have one, the database.

        Returns the database id of the message (None without a database).
        """
        self.history.append({"role": role, "content": content})
        self._trim()
        if self.db is None:
            return None
        return log.save_message(self.db, self.session_id, role, content)

    def _trim(self) -> None:
        """Keep only the last MAX_HISTORY messages, starting with a user message."""
        if len(self.history) > MAX_HISTORY:
            self.history = self.history[-MAX_HISTORY:]
        # A conversation should start with the user, not a reply to nothing.
        while self.history and self.history[0]["role"] != "user":
            self.history.pop(0)
