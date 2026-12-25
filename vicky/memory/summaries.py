"""Session summaries: a few sentences instead of the whole conversation.

Sending every old message to the model would overflow its context window
and burn tokens. Instead, every so often we ask the model to *summarize*
a chunk of conversation, store the summary, and later send just that.

This module never calls the model itself: it builds the request and saves
the result. The core does the asking, through the brain.
"""

import sqlite3
from pathlib import Path

from vicky.memory import log
from vicky.memory.db import now_iso

PROMPTS_DIR = Path(__file__).parent / "prompts"
SUMMARY_PROMPT_FILE = PROMPTS_DIR / "summary.md"

# Summarize once this many messages are waiting (same as the chat history size).
SUMMARIZE_EVERY = 20
# When a session ends, summarize what's left if there are at least this many.
MIN_TO_SUMMARIZE = 4


def last_summarized_id(conn: sqlite3.Connection, session_id: str) -> int:
    """The id of the last message already covered by a summary (0 if none)."""
    row = conn.execute(
        "SELECT MAX(up_to_message_id) AS last FROM summaries WHERE session_id = ?",
        (session_id,),
    ).fetchone()
    return row["last"] or 0


def unsummarized(conn: sqlite3.Connection, session_id: str) -> list[sqlite3.Row]:
    """Messages of this session that no summary covers yet, oldest first."""
    return log.messages_after(conn, session_id, last_summarized_id(conn, session_id))


def format_transcript(rows: list[sqlite3.Row], user_name: str) -> str:
    """Turn messages into plain text lines like "Ari: hi" / "Vicky: hello"."""
    names = {"user": user_name, "assistant": "Vicky"}
    return "\n".join(f"{names[row['role']]}: {row['content']}" for row in rows)


def build_summary_request(
    rows: list[sqlite3.Row], user_name: str, prompt_file: Path = SUMMARY_PROMPT_FILE
) -> list[dict]:
    """The messages to send to the model to get a summary of `rows`."""
    template = prompt_file.read_text(encoding="utf-8")
    # str.replace instead of str.format, so braces elsewhere in the
    # template (or in the conversation) can't break anything.
    prompt = template.replace("{user_name}", user_name).replace(
        "{conversation}", format_transcript(rows, user_name)
    )
    return [{"role": "user", "content": prompt}]


def save_summary(conn: sqlite3.Connection, session_id: str, text: str, up_to_message_id: int) -> int:
    """Store a summary that covers messages up to `up_to_message_id`."""
    cursor = conn.execute(
        "INSERT INTO summaries (session_id, text, up_to_message_id, created_at) VALUES (?, ?, ?, ?)",
        (session_id, text.strip(), up_to_message_id, now_iso()),
    )
    conn.commit()
    return cursor.lastrowid


def blank_summaries_since(conn: sqlite3.Connection, message_id: int) -> None:
    """Empty the text of every summary that covers `message_id` or anything later.

    The rows stay, because they record which messages are already summarized.
    Without them, the same messages would be summarized again.
    """
    conn.execute("UPDATE summaries SET text = '' WHERE up_to_message_id >= ?", (message_id,))
    conn.commit()


def latest_summary(conn: sqlite3.Connection) -> str | None:
    """The most recent summary from any session ("" if it was blanked), or None."""
    row = conn.execute("SELECT text FROM summaries ORDER BY id DESC LIMIT 1").fetchone()
    return row["text"] if row else None
