"""Terminal chat with Vicky.

Run with:  uv run python -m vicky.chat

Commands:  /quit  /new  /memories  /forget <id>  /forget all  /provider  /lang  /help
Saying "forget that" removes the most recent memory (after you confirm).
"""

import logging
import re
import sys
from collections.abc import Callable
from contextlib import closing

from vicky.config import PROJECT_ROOT, load_memory_db_path, load_user_name
from vicky.core import MEMORY_THREAD, Companion
from vicky.memory.db import connect
from vicky.persona import Persona

LOG_FILE = PROJECT_ROOT / "data" / "vicky.log"
HELP = (
    "Commands: /quit, /new (fresh conversation), /memories, /forget <id>, /forget all, "
    "/provider, /lang, /help"
)

# Shown before forgetting a fact: recent messages may mention it too.
FRESH_START_NOTE = "I'll also start a fresh conversation."

# A function that asks a yes/no question and returns True for "yes".
# Tests pass a fake one, so they never wait for keyboard input.
ConfirmFunction = Callable[[str], bool]

# "forget that", "please forget it", "Forget that!" — but not
# "don't forget that I have an exam", so it must be the whole message.
FORGET_THAT = re.compile(r"^\s*(please\s+)?forget\s+(that|it)(\s+please)?\s*[.!]*\s*$", re.IGNORECASE)


def ask_yes_no(question: str) -> bool:
    """Ask in the terminal; only "y" or "yes" counts as yes."""
    try:
        answer = input(f"{question} (yes/no) ")
    except (EOFError, KeyboardInterrupt):
        return False
    if not sys.stdin.isatty():
        print(answer)  # piped input isn't shown, so echo it
    return answer.strip().lower() in ("y", "yes")


def is_forget_that(text: str) -> bool:
    """True if the whole message is a request to forget the last memory."""
    return FORGET_THAT.match(text) is not None


def handle_command(companion: Companion, text: str, confirm: ConfirmFunction = ask_yes_no) -> str | None:
    """Run a /command (or "forget that") and return what to print.

    Returns None if `text` isn't a command, and "QUIT" for /quit.
    Anything that deletes memories asks `confirm` first.
    """
    if is_forget_that(text):
        return forget_latest(companion, confirm)

    command = " ".join(text.strip().lower().split())
    if not command.startswith("/"):
        return None
    if command in ("/quit", "/exit"):
        return "QUIT"
    if command in ("/new", "/reset"):
        companion.new_session()
        return "(New conversation. Fresh start.)"
    if command == "/memories":
        return list_memories(companion)
    if command == "/forget all":
        return forget_all(companion, confirm)
    if command.startswith("/forget"):
        return forget_one(companion, command.removeprefix("/forget").strip(), confirm)
    if command == "/provider":
        if companion.last_provider is None:
            return "(No reply from a provider yet.)"
        return f"(Last reply came from: {companion.last_provider})"
    if command == "/lang":
        return f"(Current language: {companion.persona.language})"
    if command == "/help":
        return f"({HELP})"
    return f"(Unknown command. {HELP})"


def list_memories(companion: Companion) -> str:
    """The text for /memories: every fact with its id."""
    rows = companion.memories()
    if not rows:
        return "(I don't remember any facts yet.)"
    lines = [f"  #{row['id']} [{row['category']}] {row['text']}" for row in rows]
    return "What I remember:\n" + "\n".join(lines) + "\n(/forget <id> removes one.)"


def forget_one(companion: Companion, arg: str, confirm: ConfirmFunction) -> str:
    """/forget <id>: delete one fact after confirming."""
    if not arg.lstrip("#").isdigit():
        return "(Usage: /forget <id> or /forget all. /memories shows the ids.)"
    fact = companion.get_memory(int(arg.lstrip("#")))
    if fact is None:
        return f"(There's no memory #{arg.lstrip('#')}.)"
    if not confirm(f'Forget #{fact["id"]}: "{fact["text"]}"? {FRESH_START_NOTE}'):
        return "(Okay, keeping it.)"
    companion.forget(fact["id"])
    return f'(Forgotten: "{fact["text"]}". Fresh start.)'


def forget_latest(companion: Companion, confirm: ConfirmFunction) -> str:
    """ "forget that": delete the most recent fact after confirming."""
    fact = companion.latest_memory()
    if fact is None:
        return "(There's nothing in my memory to forget.)"
    if not confirm(f'Forget "{fact["text"]}"? {FRESH_START_NOTE}'):
        return "(Okay, keeping it.)"
    companion.forget(fact["id"])
    return f'(Forgotten: "{fact["text"]}". Fresh start.)'


def forget_all(companion: Companion, confirm: ConfirmFunction) -> str:
    """/forget all: wipe every memory and the conversation log after confirming."""
    if not confirm("Forget EVERYTHING: all facts, summaries and past conversations? This can't be undone."):
        return "(Okay, nothing was deleted.)"
    companion.forget_everything()
    return "(All memories wiped. Fresh start.)"


def show_reply(companion: Companion, text: str) -> None:
    """Print Vicky's reply as it arrives. Ctrl+C stops the reply, not the program."""
    print("Vicky> ", end="", flush=True)
    try:
        # closing() closes the reply as soon as we leave this block, even after
        # Ctrl+C, so the core saves the part that was shown right away.
        with closing(companion.reply(text)) as reply:
            for piece in reply:
                print(piece, end="", flush=True)  # flush: show each piece right away
    except KeyboardInterrupt:
        print(" (interrupted)", end="")
    print("\n")


def not_from_memory_thread(record: logging.LogRecord) -> bool:
    """False for messages from the background thread, so they don't land in your typing."""
    return not (record.threadName or "").startswith(MEMORY_THREAD)


def setup_logging() -> None:
    """Details go to data/vicky.log; only warnings show in the terminal."""
    LOG_FILE.parent.mkdir(exist_ok=True)
    file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))

    console = logging.StreamHandler()
    console.setLevel(logging.WARNING)
    console.setFormatter(logging.Formatter("  (%(message)s)"))
    console.addFilter(not_from_memory_thread)  # the log file still gets everything

    logging.basicConfig(level=logging.INFO, handlers=[file_handler, console])
    logging.getLogger("httpx2").setLevel(logging.WARNING)  # hide HTTP request lines


def main() -> int:
    """Run the chat loop until /quit, Ctrl+C or end of input."""
    # Make sure Spanish accents and Japanese characters print on every terminal.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    setup_logging()

    db = connect(load_memory_db_path())
    companion = Companion.resume(Persona(load_user_name()), db)
    echo_input = not sys.stdin.isatty()  # when input is piped, show it in the output
    print(f"Vicky is here. {HELP}")
    if companion.history:
        print(
            f"(Continuing our last conversation: {len(companion.history)} recent messages. "
            "/new starts fresh.)"
        )
    print()

    while True:
        try:
            text = input("you> ")
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if echo_input:
            print(text)
        if not text.strip():
            continue

        result = handle_command(companion, text)
        if result == "QUIT":
            break
        if result is not None:
            print(result)
            continue

        show_reply(companion, text)
        companion.after_reply_in_background()  # memory upkeep; the chat goes on

    print("(Saving memories...)")
    companion.end_session()
    db.close()
    print("Bye for now.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
