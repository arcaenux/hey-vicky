"""Reminders: saved in the database, so they survive a restart.

Vicky can only ring while she is running. What came due while she was off, she tells you
when she starts again.
"""

import sqlite3
from datetime import datetime, timedelta

REPEATS = ("once", "daily", "weekdays", "weekly")


def add_reminder(db: sqlite3.Connection, text: str, due: datetime, repeat: str = "once") -> int:
    """Save a reminder and return its number."""
    cursor = db.execute(
        "INSERT INTO reminders (text, due_at, repeat) VALUES (?, ?, ?)",
        (text, _as_text(due), repeat),
    )
    db.commit()
    return cursor.lastrowid


def open_reminders(db: sqlite3.Connection) -> list[sqlite3.Row]:
    """Everything that still has to ring, the soonest first."""
    return db.execute("SELECT * FROM reminders WHERE done = 0 ORDER BY due_at, id").fetchall()


def get_reminder(db: sqlite3.Connection, number: int) -> sqlite3.Row | None:
    """One open reminder, or None."""
    return db.execute("SELECT * FROM reminders WHERE id = ? AND done = 0", (number,)).fetchone()


def delete_reminder(db: sqlite3.Connection, number: int) -> None:
    """Remove a reminder for good."""
    db.execute("DELETE FROM reminders WHERE id = ?", (number,))
    db.commit()


def take_due(db: sqlite3.Connection, now: datetime) -> list[sqlite3.Row]:
    """The reminders that ring now. Each is returned once, then done or moved ahead."""
    due = db.execute(
        "SELECT * FROM reminders WHERE done = 0 AND due_at <= ? ORDER BY due_at, id",
        (_as_text(now),),
    ).fetchall()
    for row in due:
        again = next_time(datetime.fromisoformat(row["due_at"]), row["repeat"], now)
        if again is None:
            db.execute("UPDATE reminders SET done = 1 WHERE id = ?", (row["id"],))
        else:
            db.execute("UPDATE reminders SET due_at = ? WHERE id = ?", (_as_text(again), row["id"]))
    db.commit()
    return due


def next_time(due: datetime, repeat: str, now: datetime) -> datetime | None:
    """When a repeated reminder rings again: the first time that isn't over yet."""
    if repeat not in REPEATS or repeat == "once":
        return None
    step = timedelta(days=7 if repeat == "weekly" else 1)
    while due <= now or (repeat == "weekdays" and due.weekday() >= 5):
        due += step
    return due


def _as_text(moment: datetime) -> str:
    """Local time as text. In this form, sorting by letters is sorting by time."""
    return moment.replace(tzinfo=None).isoformat(sep=" ", timespec="seconds")
