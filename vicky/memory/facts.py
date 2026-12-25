"""Facts: short, durable things Vicky knows about the user.

After each exchange, the core asks the model to pull out new facts as JSON
(*structured output*). Models don't always follow instructions, so we
*validate* the reply: bad JSON or odd items are skipped, never trusted.

Rules:
- An updated fact ("the exam moved to Friday") replaces the old one.
- The same fact twice is stored once.
- Money and account details are never stored (the user's decision). The
  prompt asks the model to leave them out, and `is_blocked()` checks again.
"""

import json
import logging
import re
import sqlite3
from pathlib import Path

from vicky.memory.db import now_iso
from vicky.memory.summaries import PROMPTS_DIR, format_transcript

logger = logging.getLogger(__name__)

FACTS_PROMPT_FILE = PROMPTS_DIR / "facts.md"
CATEGORIES = {"person", "preference", "goal", "event", "other"}
MAX_FACT_LENGTH = 200
# How many known facts we show the model, so it can spot updates and repeats.
KNOWN_FACTS_IN_PROMPT = 30

# Safety net for "never store money or account details".
BLOCKED_PATTERNS = [
    r"\bbank",
    r"\b(credit|debit)\s*card",
    r"\bcard\s*(number|details)",
    r"\baccount\s*(number|details|no\b)",
    r"\biban\b",
    r"\brouting\s*number",
    r"\bsort\s*code",
    r"\bpin\b",
    r"\bpass(word|code)",
    r"\bsalary\b",
    r"\bincome\b",
    r"\bdebts?\b",
    r"\bloans?\b",
    r"\bmortgage",
    r"\bsavings\b",
    r"\bnet\s*worth",
    r"\bcrypto\s*wallet",
    r"\d{6,}",  # long digit runs look like card or account numbers
]


def is_blocked(text: str) -> bool:
    """True if a fact mentions money or account details."""
    return any(re.search(pattern, text, flags=re.IGNORECASE) for pattern in BLOCKED_PATTERNS)


def scrub_blocked(text: str) -> str:
    """Drop every sentence that mentions money or account details (used for summaries)."""
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    return " ".join(s for s in sentences if s and not is_blocked(s))


def list_facts(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """All facts, oldest first."""
    return conn.execute("SELECT id, text, category, updated_at FROM facts ORDER BY id").fetchall()


def get_fact(conn: sqlite3.Connection, fact_id: int) -> sqlite3.Row | None:
    """One fact by id, or None."""
    return conn.execute(
        "SELECT id, text, category, updated_at, source_message_id FROM facts WHERE id = ?",
        (fact_id,),
    ).fetchone()


def latest_fact(conn: sqlite3.Connection) -> sqlite3.Row | None:
    """The most recently learned or updated fact, or None."""
    return conn.execute(
        "SELECT id, text, category, updated_at FROM facts ORDER BY updated_at DESC, id DESC LIMIT 1"
    ).fetchone()


def delete_fact(conn: sqlite3.Connection, fact_id: int) -> bool:
    """Delete one fact. Returns True if it existed."""
    cursor = conn.execute("DELETE FROM facts WHERE id = ?", (fact_id,))
    conn.commit()
    return cursor.rowcount > 0


def wipe_all(conn: sqlite3.Connection) -> None:
    """Delete every fact, summary, logged message and stored state. Cannot be undone."""
    with conn:  # one transaction: either everything is deleted, or nothing
        conn.execute("DELETE FROM facts")
        conn.execute("DELETE FROM summaries")
        conn.execute("DELETE FROM messages")
        # Message ids start at 1 again, so an old "fresh start" id would be wrong.
        conn.execute("DELETE FROM state")


def build_extraction_request(
    exchange: list[dict],
    known: list[sqlite3.Row],
    user_name: str,
    prompt_file: Path = FACTS_PROMPT_FILE,
) -> list[dict]:
    """The messages to send to the model to extract facts from `exchange`."""
    recent_known = known[-KNOWN_FACTS_IN_PROMPT:]
    known_text = "\n".join(f"- id {row['id']}: {row['text']}" for row in recent_known)
    template = prompt_file.read_text(encoding="utf-8")
    prompt = (
        template.replace("{user_name}", user_name)
        .replace("{known_facts}", known_text or "(none yet)")
        .replace("{conversation}", format_transcript(exchange, user_name))
    )
    return [{"role": "user", "content": prompt}]


def parse_facts(reply: str, known_ids: set[int]) -> list[dict]:
    """Turn the model's reply into a list of clean facts. Bad input gives []."""
    data = _load_json_list(reply)
    if data is None:
        logger.warning("Fact extraction returned something that isn't a JSON list; skipped.")
        return []

    facts = []
    for item in data:
        if not isinstance(item, dict):
            continue
        text = item.get("text")
        if not isinstance(text, str) or not text.strip():
            continue
        text = " ".join(text.split())  # tidy up spaces and line breaks
        if len(text) > MAX_FACT_LENGTH:
            continue
        category = str(item.get("category", "other")).strip().lower()
        if category not in CATEGORIES:
            category = "other"
        replaces = item.get("replaces")
        if not (isinstance(replaces, int) and replaces in known_ids):
            replaces = None  # only allow replacing facts that really exist
        facts.append({"text": text, "category": category, "replaces": replaces})
    return facts


def save_fact(
    conn: sqlite3.Connection,
    text: str,
    category: str,
    source_message_id: int | None = None,
    replaces: int | None = None,
) -> int | None:
    """Store a fact, merging with what's known. Returns its id, or None if blocked."""
    if is_blocked(text):
        logger.info("Not storing a fact about money or accounts.")
        return None
    now = now_iso()

    if replaces is not None:
        conn.execute(
            "UPDATE facts SET text = ?, category = ?, updated_at = ? WHERE id = ?",
            (text, category, now, replaces),
        )
        conn.commit()
        return replaces

    duplicate = _find_same(conn, text)
    if duplicate is not None:
        conn.execute("UPDATE facts SET updated_at = ? WHERE id = ?", (now, duplicate))
        conn.commit()
        return duplicate

    cursor = conn.execute(
        "INSERT INTO facts (text, category, created_at, updated_at, source_message_id)"
        " VALUES (?, ?, ?, ?, ?)",
        (text, category, now, now, source_message_id),
    )
    conn.commit()
    return cursor.lastrowid


def _normalize(text: str) -> str:
    """Lowercase, no punctuation, single spaces: so "Likes tea." == "likes tea"."""
    return " ".join(re.sub(r"[^\w\s]", " ", text.lower()).split())


def _find_same(conn: sqlite3.Connection, text: str) -> int | None:
    """The id of a stored fact that says the same thing, if any."""
    target = _normalize(text)
    for row in list_facts(conn):
        if _normalize(row["text"]) == target:
            return row["id"]
    return None


def _load_json_list(reply: str) -> list | None:
    """Find and parse the JSON list in a reply, even if wrapped in ```json fences."""
    start, end = reply.find("["), reply.rfind("]")
    if start == -1 or end < start:
        return None
    try:
        data = json.loads(reply[start : end + 1])
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, list) else None
