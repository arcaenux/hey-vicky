"""Tools for reminders and notes. Everything stays in the database on this computer."""

import sqlite3
from collections.abc import Callable
from datetime import datetime, timedelta

from vicky.memory.db import now_iso
from vicky.scheduler import reminders
from vicky.tools.toolbox import Tool, ToolProblem

LONGEST_TEXT = 2000  # letters in one note or reminder


def planning_tools(db: sqlite3.Connection, now: Callable[[], datetime] = datetime.now) -> list[Tool]:
    """The tools, connected to this database. Tests pass their own clock."""

    def set_reminder(
        text: str, minutes: float | None = None, at: str | None = None, repeat: str = "once"
    ) -> str:
        due = when(now(), minutes, at)
        if repeat not in reminders.REPEATS:
            raise ToolProblem(f"repeat must be one of {', '.join(reminders.REPEATS)}")
        number = reminders.add_reminder(db, text.strip()[:LONGEST_TEXT], due, repeat)
        often = "" if repeat == "once" else f", {repeat}"
        return f"Reminder #{number} is set for {in_words(due, now())}{often}."

    def list_reminders() -> str:
        rows = reminders.open_reminders(db)
        if not rows:
            return "There are no reminders."
        return "\n".join(
            f"#{row['id']} {in_words(datetime.fromisoformat(row['due_at']), now())}"
            f"{'' if row['repeat'] == 'once' else ' (' + row['repeat'] + ')'}: {row['text']}"
            for row in rows
        )

    def find_reminder(number: int) -> sqlite3.Row:
        row = reminders.get_reminder(db, as_number(number))
        if row is None:
            raise ToolProblem("there's no such reminder. Use list_reminders to see the numbers")
        return row

    def delete_reminder(number: int) -> str:
        row = find_reminder(number)
        reminders.delete_reminder(db, row["id"])
        return f"Deleted the reminder: {row['text']}"

    def add_note(text: str) -> str:
        cursor = db.execute(
            "INSERT INTO notes (text, created_at) VALUES (?, ?)",
            (text.strip()[:LONGEST_TEXT], now_iso()),
        )
        db.commit()
        return f"Saved as note #{cursor.lastrowid}."

    def read_notes(words: str = "") -> str:
        rows = db.execute("SELECT * FROM notes ORDER BY id DESC").fetchall()
        wanted = words.lower().split()
        rows = [row for row in rows if all(word in row["text"].lower() for word in wanted)]
        if not rows:
            return "No notes found."
        shown = [f"#{row['id']} ({row['created_at'][:10]}): {row['text']}" for row in rows[:15]]
        more = f"\n({len(rows) - 15} older notes are not shown.)" if len(rows) > 15 else ""
        return "\n".join(shown) + more

    def find_note(number: int) -> sqlite3.Row:
        row = db.execute("SELECT * FROM notes WHERE id = ?", (as_number(number),)).fetchone()
        if row is None:
            raise ToolProblem("there's no such note. Use read_notes to see the numbers")
        return row

    def delete_note(number: int) -> str:
        row = find_note(number)
        db.execute("DELETE FROM notes WHERE id = ?", (row["id"],))
        db.commit()
        return "Deleted the note."

    text = {"type": "string"}
    number = {"type": "integer"}
    return [
        Tool(
            "set_reminder",
            "Remind the user later. Give either minutes from now, or at.",
            set_reminder,
            {
                "text": {"type": "string", "description": "what to remind them of"},
                "minutes": {"type": "number"},
                "at": {"type": "string", "description": "local time, YYYY-MM-DD HH:MM"},
                "repeat": {"type": "string", "enum": list(reminders.REPEATS)},
            },
            ("text",),
        ),
        Tool("list_reminders", "Show the open reminders with their numbers.", list_reminders),
        Tool(
            "delete_reminder",
            "Delete a reminder.",
            delete_reminder,
            {"number": number},
            ("number",),
            question=lambda number: f'Delete the reminder "{find_reminder(number)["text"]}"?',
        ),
        Tool("add_note", "Write down a note for the user.", add_note, {"text": text}, ("text",)),
        Tool(
            "read_notes",
            "Read the user's notes, newest first. words = only notes with these words.",
            read_notes,
            {"words": text},
        ),
        Tool(
            "delete_note",
            "Delete a note.",
            delete_note,
            {"number": number},
            ("number",),
            question=lambda number: f'Delete the note "{shorten(find_note(number)["text"])}"?',
        ),
    ]


def when(now: datetime, minutes: float | None, at: str | None) -> datetime:
    """Work out the moment a reminder must ring."""
    if at:
        try:
            due = datetime.fromisoformat(at.strip()).replace(tzinfo=None)
        except ValueError:
            raise ToolProblem("at must look like 2026-12-24 15:30") from None
    elif minutes is not None:
        try:
            due = now + timedelta(minutes=float(minutes))
        except (TypeError, ValueError, OverflowError):
            raise ToolProblem("minutes must be a number") from None
    else:
        raise ToolProblem("say when: minutes or at. Ask the user if you don't know")
    if due <= now:
        raise ToolProblem(f"that time has already passed. It is now {now:%Y-%m-%d %H:%M}")
    return due


def in_words(due: datetime, now: datetime) -> str:
    """A moment the way people say it: "today at 15:30"."""
    days = (due.date() - now.date()).days
    day = {0: "today", 1: "tomorrow"}.get(days, f"{due:%A %d %B}")
    return f"{day} at {due:%H:%M}"


def as_number(value) -> int:
    """The model sometimes writes "#3" or "3" where we need 3."""
    try:
        return int(str(value).lstrip("#"))
    except ValueError:
        raise ToolProblem("that isn't a number") from None


def shorten(text: str, longest: int = 80) -> str:
    """The beginning of a long text."""
    return text if len(text) <= longest else text[: longest - 1].rstrip() + "…"
