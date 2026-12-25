"""The conversation log: every message, saved in the database.

A *session* is one conversation. Each message is stored with its session id,
so we can reload the last conversation after a restart.
"""

import sqlite3
from datetime import datetime
from uuid import uuid4

from vicky.memory.db import now_iso

# The name under which the `state` table keeps the last fresh start.
FRESH_START = "fresh_start_after_message_id"


def new_session_id() -> str:
    """A new, unique session id, e.g. "20261203-140500-a1b2c3".

    It starts with the date and time so ids sort in order; the random end
    (from uuid4) keeps two sessions started in the same second apart.
    """
    return datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid4().hex[:6]


def save_message(conn: sqlite3.Connection, session_id: str, role: str, content: str) -> int:
    """Store one message and return its id."""
    # The "?" placeholders let sqlite3 insert the values safely. Never build
    # SQL by pasting text into the string: that's how SQL injection happens.
    cursor = conn.execute(
        "INSERT INTO messages (session_id, role, content, created_at) VALUES (?, ?, ?, ?)",
        (session_id, role, content, now_iso()),
    )
    conn.commit()
    return cursor.lastrowid


def recent_messages(conn: sqlite3.Connection, session_id: str, limit: int) -> list[dict]:
    """The last `limit` messages of a session, oldest first, ready for the model."""
    rows = conn.execute(
        "SELECT role, content FROM messages WHERE session_id = ? ORDER BY id DESC LIMIT ?",
        (session_id, limit),
    ).fetchall()
    return [{"role": row["role"], "content": row["content"]} for row in reversed(rows)]


def mark_fresh_start(conn: sqlite3.Connection) -> None:
    """Remember that a fresh conversation starts now, even after a restart.

    We store the id of the newest message. Everything up to it is "before"
    the fresh start and won't be loaded again. It stays in the database.
    """
    newest = conn.execute("SELECT MAX(id) AS id FROM messages").fetchone()["id"] or 0
    conn.execute("INSERT OR REPLACE INTO state (key, value) VALUES (?, ?)", (FRESH_START, str(newest)))
    conn.commit()


def last_session_id(conn: sqlite3.Connection) -> str | None:
    """The session with the newest message since the last fresh start, or None."""
    state = conn.execute("SELECT value FROM state WHERE key = ?", (FRESH_START,)).fetchone()
    after_id = int(state["value"]) if state else 0
    row = conn.execute(
        "SELECT session_id FROM messages WHERE id > ? ORDER BY id DESC LIMIT 1", (after_id,)
    ).fetchone()
    return row["session_id"] if row else None


def messages_after(conn: sqlite3.Connection, session_id: str, after_id: int) -> list[sqlite3.Row]:
    """All messages of a session with an id greater than `after_id`, oldest first."""
    return conn.execute(
        "SELECT id, role, content FROM messages WHERE session_id = ? AND id > ? ORDER BY id",
        (session_id, after_id),
    ).fetchall()
