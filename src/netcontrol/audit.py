"""Local, bounded station activity shared by the launcher and web process."""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import logging
import os
from pathlib import Path
import sqlite3

from . import platformsupport

EVENT_LIMIT = 20_000
_SCHEMA = """
CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    category TEXT NOT NULL,
    action TEXT NOT NULL,
    actor TEXT NOT NULL,
    subject TEXT NOT NULL,
    source TEXT NOT NULL,
    outcome TEXT NOT NULL
)
"""


class Journal:
    def __init__(self, directory: Path):
        self.path = directory / "audit.sqlite3"

    def _connect(self):
        return sqlite3.connect(self.path, timeout=0.5)

    def record(self, category: str, action: str, *, actor: str = "", subject: str = "",
               source: str = "", outcome: str = "") -> None:
        try:
            if not self.path.exists():
                self.path.parent.mkdir(parents=True, exist_ok=True)
                try:
                    handle = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                except FileExistsError:
                    pass
                else:
                    os.close(handle)
                    if not platformsupport.restrict_to_owner(self.path).restricted:
                        logging.getLogger(__name__).warning("Could not restrict the audit file to its owner.")
            values = (category, action, actor, subject, source, outcome)
            normalized = tuple("".join(char for char in value[:100] if char.isprintable()) for value in values)
            with closing(self._connect()) as database, database:
                database.execute(_SCHEMA)
                entry = database.execute(
                    "INSERT INTO activity (at, category, action, actor, subject, source, outcome) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (datetime.now(timezone.utc).isoformat(timespec="seconds"), *normalized),
                )
                database.execute("DELETE FROM activity WHERE id <= ?", (entry.lastrowid - EVENT_LIMIT,))
        except (OSError, sqlite3.Error) as exc:
            logging.getLogger(__name__).warning("Could not write station audit event (%s).", type(exc).__name__)

    def recent(self, category: str = "", *, before: int | None = None) -> list[dict]:
        if not self.path.exists():
            return []
        with closing(self._connect()) as database:
            database.row_factory = sqlite3.Row
            query = """
                SELECT * FROM activity
                WHERE (? = '' OR category = ?) AND (? IS NULL OR id < ?)
                ORDER BY id DESC LIMIT 101
            """
            return [dict(row) for row in database.execute(query, (category, category, before, before))]
