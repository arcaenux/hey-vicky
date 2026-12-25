"""Tests for vicky.memory.db, using a temporary database file."""

import sqlite3
from pathlib import Path

from vicky.config import DEFAULT_MEMORY_DB, PROJECT_ROOT, load_memory_db_path
from vicky.memory.db import SCHEMA_V1, SCHEMA_VERSION, connect, table_names


def test_connect_creates_tables(tmp_path: Path) -> None:
    conn = connect(tmp_path / "sub" / "vicky.db")  # missing folders are created
    assert {"messages", "summaries", "facts"} <= table_names(conn)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION


def test_reopening_keeps_data(tmp_path: Path) -> None:
    path = tmp_path / "vicky.db"
    conn = connect(path)
    conn.execute(
        "INSERT INTO facts (text, category, created_at, updated_at) VALUES (?, ?, ?, ?)",
        ("Likes tea", "preference", "now", "now"),
    )
    conn.commit()
    conn.close()

    again = connect(path)
    rows = again.execute("SELECT text FROM facts").fetchall()
    assert [row["text"] for row in rows] == ["Likes tea"]


def test_rows_work_like_dicts(tmp_path: Path) -> None:
    conn = connect(tmp_path / "vicky.db")
    row = conn.execute("SELECT 1 AS answer").fetchone()
    assert row["answer"] == 1


def test_memory_db_path_from_env() -> None:
    assert load_memory_db_path({}) == DEFAULT_MEMORY_DB
    assert load_memory_db_path({"MEMORY_DB": "data/test.db"}) == PROJECT_ROOT / "data" / "test.db"
    absolute = Path.home() / "elsewhere.db"
    assert load_memory_db_path({"MEMORY_DB": str(absolute)}) == absolute


def test_version_1_database_is_upgraded_without_losing_data(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript(SCHEMA_V1)
    old.execute("INSERT INTO facts VALUES (1, 'Likes tea', 'other', 'now', 'now', NULL)")
    old.execute("PRAGMA user_version = 1")
    old.commit()
    old.close()

    conn = connect(path)
    assert "state" in table_names(conn)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    assert conn.execute("SELECT text FROM facts").fetchone()["text"] == "Likes tea"
