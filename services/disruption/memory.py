"""What the team remembers about a customer from one disruption to the next (Week 8, pattern 11).

A model remembers nothing between calls. "Memory" is our own store, plus the choice of what to put
back in the prompt. So the design questions are the ones for any store of facts:

- Who may write?   A model or a person can PROPOSE a note. It is used only after a named person
                   approves it. Otherwise one poisoned email would give orders for ever.
- What comes back? Only notes about the customers in this case, newest first, a few at most.
- When does it go? Every note has an end date, and `forget` removes a customer's notes for good.

SQLite keeps this to one file. With several copies of the service it would be a Postgres table.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from pathlib import Path

MAX_CHARS = 200
MAX_NOTES = 3  # for one customer: every note costs tokens in every later prompt
KEEP_DAYS = 180

_SCHEMA = """
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY,
    customer TEXT NOT NULL,
    text TEXT NOT NULL,
    source TEXT NOT NULL,          -- where it came from, so it can be checked
    expires TEXT NOT NULL,
    approved_by TEXT               -- NULL: proposed, and never shown to a model
)
"""


class Memory:
    def __init__(self, path: Path | str = ":memory:") -> None:
        self._db = sqlite3.connect(path)
        self._db.execute(_SCHEMA)

    def propose(self, customer: str, text: str, source: str, today: date) -> int:
        """Suggest a note. It does nothing until someone approves it."""
        text = " ".join(text.split())
        if not text or len(text) > MAX_CHARS:
            raise ValueError(f"a note is 1 to {MAX_CHARS} characters")
        expires = today + timedelta(days=KEEP_DAYS)
        with self._db:
            row = self._db.execute(
                "INSERT INTO notes (customer, text, source, expires) VALUES (?, ?, ?, ?)",
                (customer, text, source, expires.isoformat()),
            )
        return int(row.lastrowid or 0)

    def approve(self, note_id: int, person: str) -> bool:
        """False if there is no such note or it is already approved."""
        if not person.strip():
            raise ValueError("an approval needs a name")
        with self._db:
            done = self._db.execute(
                "UPDATE notes SET approved_by = ? WHERE id = ? AND approved_by IS NULL",
                (person, note_id),
            )
        return done.rowcount == 1

    def recall(self, customer: str, today: date) -> list[str]:
        """Approved notes about this customer that are still in date, newest first."""
        rows = self._db.execute(
            "SELECT text FROM notes WHERE customer = ? AND approved_by IS NOT NULL"
            " AND expires >= ? ORDER BY id DESC LIMIT ?",
            (customer, today.isoformat(), MAX_NOTES),
        )
        return [text for (text,) in rows]

    def forget(self, customer: str) -> int:
        """Delete everything about a customer. Returns how many notes went."""
        with self._db:
            return self._db.execute("DELETE FROM notes WHERE customer = ?", (customer,)).rowcount

    def close(self) -> None:
        self._db.close()
