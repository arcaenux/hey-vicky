"""Recall: pick the few memories worth sending with the next reply.

This is *retrieval*: out of everything Vicky remembers, choose only what's
likely to matter right now. We never send all memories, because:
- every token costs (rate limits, speed),
- the context window is limited and the conversation needs room,
- privacy: the less we send to the cloud, the better.

The method is deliberately simple for now: facts that share words with the
user's message come first, then the most recently updated ones.
(A smarter method, "embeddings", compares meaning instead of words.)
"""

import re
import sqlite3

from vicky.memory import facts, summaries

MAX_FACTS = 5
# About 300 tokens (roughly 4 characters per token in English).
MAX_MEMORY_CHARS = 1200

# Common words that say nothing about the topic.
STOPWORDS = {
    "the",
    "and",
    "for",
    "are",
    "but",
    "not",
    "you",
    "your",
    "with",
    "this",
    "that",
    "have",
    "has",
    "had",
    "was",
    "were",
    "what",
    "when",
    "where",
    "who",
    "how",
    "why",
    "about",
    "from",
    "they",
    "them",
    "their",
    "there",
    "can",
    "could",
    "would",
    "should",
    "will",
    "just",
    "like",
    "get",
    "got",
    "did",
    "does",
    "doing",
    "been",
    "being",
    "its",
    "our",
    "out",
    "all",
    "any",
    "some",
    "into",
    "than",
    "then",
    "too",
    "very",
    "also",
}


def keywords(text: str) -> set[str]:
    """The meaningful words in `text`: lowercase, 3+ letters, no stopwords."""
    words = re.findall(r"\w+", text.lower())
    return {word for word in words if len(word) >= 3 and word not in STOPWORDS}


def relevant_facts(conn: sqlite3.Connection, user_text: str, limit: int = MAX_FACTS) -> list[str]:
    """The `limit` facts most relevant to `user_text`.

    Score = how many keywords a fact shares with the message. Ties (including
    "no shared words at all") go to the most recently updated fact.
    """
    wanted = keywords(user_text)
    rows = facts.list_facts(conn)
    ranked = sorted(
        rows,
        key=lambda row: (len(wanted & keywords(row["text"])), row["updated_at"], row["id"]),
        reverse=True,
    )
    return [row["text"] for row in ranked[:limit]]


def memory_section(conn: sqlite3.Connection, user_text: str, max_chars: int = MAX_MEMORY_CHARS) -> str:
    """The memories to add to the system prompt, as plain text ("" if none).

    Facts first, then the latest summary, never more than `max_chars` in total,
    so memory can't crowd out the conversation.
    """
    lines: list[str] = []
    used = 0
    for fact in relevant_facts(conn, user_text):
        line = f"- {fact}"
        if used + len(line) + 1 > max_chars:
            break
        lines.append(line)
        used += len(line) + 1

    summary = summaries.latest_summary(conn)
    if summary:
        label = "Last conversation, in short: "
        room = max_chars - used - len(label)
        if room > 40:  # only worth adding if a useful piece fits
            if len(summary) > room:
                summary = summary[: room - 3].rstrip() + "..."
            lines.append(label + summary)

    return "\n".join(lines)
