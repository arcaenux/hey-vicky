"""The memory database: one SQLite file on this machine.

SQLite is a whole database stored in a single file (data/vicky.db). It comes
built into Python (`import sqlite3`), needs no server, and is plenty for one
user. Data is kept in *tables*; each table is like a spreadsheet where every
*row* is one record (one message, one fact...) and every *column* is a field.

Nothing here talks to the network. Memory stays on this machine.
"""

import sqlite3
from datetime import datetime
from pathlib import Path

# Bump this when the tables change, and add a step to _migrate().
SCHEMA_VERSION = 4

# The tables, written in SQL (the language databases understand).
# "IF NOT EXISTS" makes this safe to run on a database that already has them.
SCHEMA_V1 = """
CREATE TABLE IF NOT EXISTS messages (
    id          INTEGER PRIMARY KEY,   -- a number SQLite assigns automatically
    session_id  TEXT NOT NULL,         -- which conversation this belongs to
    role        TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content     TEXT NOT NULL,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS messages_by_session ON messages (session_id, id);

CREATE TABLE IF NOT EXISTS summaries (
    id               INTEGER PRIMARY KEY,
    session_id       TEXT NOT NULL,
    text             TEXT NOT NULL,
    up_to_message_id INTEGER NOT NULL,  -- the last message this summary covers
    created_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS facts (
    id                INTEGER PRIMARY KEY,
    text              TEXT NOT NULL,
    category          TEXT NOT NULL,
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    source_message_id INTEGER          -- the message it was learned from, if known
);
"""

# Added in version 2: a place for single values we must remember across restarts.
SCHEMA_V2 = """
CREATE TABLE IF NOT EXISTS state (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);
"""

# Added in version 3: what her tools need.
SCHEMA_V3 = """
CREATE TABLE IF NOT EXISTS reminders (
    id      INTEGER PRIMARY KEY,
    text    TEXT NOT NULL,
    due_at  TEXT NOT NULL,             -- local time, "2026-12-24 15:30:00"
    repeat  TEXT NOT NULL DEFAULT 'once',
    done    INTEGER NOT NULL DEFAULT 0  -- 1 = it has rung
);

CREATE TABLE IF NOT EXISTS notes (
    id          INTEGER PRIMARY KEY,
    text        TEXT NOT NULL,
    created_at  TEXT NOT NULL
);
"""


# Version 4: lessons, how you want her to do things.
SCHEMA_V4 = """
CREATE TABLE IF NOT EXISTS lessons (
    id          INTEGER PRIMARY KEY,
    text        TEXT NOT NULL,
    created_at  TEXT NOT NULL
);
"""


def connect(path: Path) -> sqlite3.Connection:
    """Open the database at `path`, creating the file and tables if needed.

    Opening an existing database never wipes it: tables are only created
    when they're missing.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    # Rows behave like dicts: row["content"] instead of row[3].
    conn.row_factory = sqlite3.Row
    _migrate(conn)
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    """Bring an older database up to SCHEMA_VERSION.

    SQLite keeps a free number in every file, `user_version`, which we use
    to remember which schema version the file has.
    """
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version >= SCHEMA_VERSION:
        return  # already up to date, so don't write anything
    if version < 1:
        conn.executescript(SCHEMA_V1)
    if version < 2:
        conn.executescript(SCHEMA_V2)
    if version < 3:
        conn.executescript(SCHEMA_V3)
    if version < 4:
        conn.executescript(SCHEMA_V4)
    # Future changes go here, e.g. `if version < 5: add a column...`
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    conn.commit()


def database_path(conn: sqlite3.Connection) -> Path:
    """The file behind a connection, so another thread can open its own."""
    return Path(conn.execute("PRAGMA database_list").fetchone()["file"])


def table_names(conn: sqlite3.Connection) -> set[str]:
    """Names of the tables in the database (handy for tests and debugging)."""
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    return {row["name"] for row in rows}


def now_iso() -> str:
    """The current local time as text, e.g. "2026-12-03T14:05:00+01:00"."""
    return datetime.now().astimezone().isoformat(timespec="seconds")
