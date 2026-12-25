"""Lessons: how you want Vicky to do things.

This is how she improves herself. She doesn't change her own code. When you correct her, she
turns it into a short rule, asks if she got it right, and reads all her rules before every
reply. You can see them, and take each one back.
"""

import sqlite3

from vicky.memory.db import now_iso

MOST_LESSONS = 12  # every lesson costs a few tokens in every message
LONGEST_LESSON = 160


def add_lesson(db: sqlite3.Connection, text: str) -> int:
    """Save a lesson and return its number."""
    cursor = db.execute("INSERT INTO lessons (text, created_at) VALUES (?, ?)", (text, now_iso()))
    db.commit()
    return cursor.lastrowid


def all_lessons(db: sqlite3.Connection) -> list[sqlite3.Row]:
    """Every lesson, the oldest first."""
    return db.execute("SELECT * FROM lessons ORDER BY id").fetchall()


def delete_lesson(db: sqlite3.Connection, number: int) -> None:
    """Take a lesson back."""
    db.execute("DELETE FROM lessons WHERE id = ?", (number,))
    db.commit()


def lessons_section(db: sqlite3.Connection) -> str:
    """The lessons as a part of the instructions, or an empty text."""
    lines = [f"{row['id']}. {row['text']}" for row in all_lessons(db)[-MOST_LESSONS:]]
    if not lines:
        return ""
    return "Lessons the user taught you (follow them; the numbers are for unlearn):\n" + "\n".join(lines)
