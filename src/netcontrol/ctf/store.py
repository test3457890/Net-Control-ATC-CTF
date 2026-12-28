"""Persistence.

SQLite, one file, no migrations. An event lasts an afternoon and the log is
worth more than the schema.
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

#: Teams are stored as @<run id>/<name> inside a run, so a reset starts everyone
#: at zero while the earlier run stays in the database.
RUN_KEY = re.compile(r"^@[0-9a-f]{16}/")

SCHEMA = """
CREATE TABLE IF NOT EXISTS teams (
    name        TEXT PRIMARY KEY,
    joined_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS competitor_accounts (
    team             TEXT PRIMARY KEY,
    password_hash    TEXT NOT NULL,
    credential_id    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS solves (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    team        TEXT NOT NULL,
    challenge   TEXT NOT NULL,
    points      INTEGER NOT NULL,
    first_blood INTEGER NOT NULL DEFAULT 0,
    at          TEXT NOT NULL,
    UNIQUE(team, challenge)
);
CREATE TABLE IF NOT EXISTS submissions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    team        TEXT NOT NULL,
    challenge   TEXT NOT NULL,
    answer      TEXT NOT NULL,
    correct     INTEGER NOT NULL,
    at          TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS hints_taken (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    team        TEXT NOT NULL,
    challenge   TEXT NOT NULL,
    hint_index  INTEGER NOT NULL,
    cost        INTEGER NOT NULL,
    at          TEXT NOT NULL,
    UNIQUE(team, challenge, hint_index)
);
CREATE TABLE IF NOT EXISTS transmissions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    at          TEXT NOT NULL,
    kind        TEXT NOT NULL,
    text        TEXT NOT NULL,
    sent        INTEGER NOT NULL,
    seconds     REAL NOT NULL DEFAULT 0,
    identified  INTEGER NOT NULL DEFAULT 0,
    reason      TEXT NOT NULL DEFAULT '',
    detail      TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS settings (
    name        TEXT PRIMARY KEY,
    value       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    at          TEXT NOT NULL,
    event       TEXT NOT NULL,
    detail      TEXT NOT NULL DEFAULT ''
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class Team:
    name: str
    joined_at: str


class Store:
    """Every write goes through here, under one lock."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = ":memory:" if path is None else str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.db.commit()

    def close(self) -> None:
        with self._lock:
            self.db.close()

    # -------------------------------------------------------------- settings

    def setting(self, name: str) -> str:
        with self._lock:
            row = self.db.execute("SELECT value FROM settings WHERE name = ?", (name,)).fetchone()
        return row["value"] if row else ""

    def set_setting(self, name: str, value: str) -> None:
        with self._lock, self.db:
            self.db.execute(
                "INSERT INTO settings (name, value) VALUES (?, ?) "
                "ON CONFLICT(name) DO UPDATE SET value = excluded.value", (name, value),
            )

    # ----------------------------------------------------------------- teams

    def ensure_team(self, name: str) -> Team:
        with self._lock:
            row = self.db.execute(
                "SELECT * FROM teams WHERE name = ?", (name,)
            ).fetchone()
            if row:
                return Team(row["name"], row["joined_at"])
            stamp = now()
            self.db.execute(
                "INSERT INTO teams (name, joined_at) VALUES (?, ?)", (name, stamp)
            )
            self.db.commit()
            return Team(name, stamp)

    def teams(self) -> list[Team]:
        with self._lock:
            rows = self.db.execute("SELECT * FROM teams ORDER BY joined_at").fetchall()
        return [Team(r["name"], r["joined_at"]) for r in rows]

    def competitor_sign_in_required(self) -> bool:
        with self._lock:
            return self.db.execute("SELECT EXISTS(SELECT 1 FROM competitor_accounts)").fetchone()[0] == 1

    def competitor_teams(self) -> list[str]:
        with self._lock:
            rows = self.db.execute("SELECT team FROM competitor_accounts ORDER BY team").fetchall()
        return [row["team"] for row in rows]

    def competitor_credentials(self, team: str) -> tuple[str, str] | None:
        with self._lock:
            row = self.db.execute(
                "SELECT password_hash, credential_id FROM competitor_accounts WHERE team = ?", (team,),
            ).fetchone()
        return (row["password_hash"], row["credential_id"]) if row else None

    def set_competitor_credentials(self, team: str, password_hash: str, credential_id: str,
                                   *, replace: bool = False) -> bool:
        with self._lock, self.db:
            if replace:
                cursor = self.db.execute(
                    "UPDATE competitor_accounts SET password_hash = ?, credential_id = ? WHERE team = ?",
                    (password_hash, credential_id, team),
                )
            else:
                cursor = self.db.execute(
                    "INSERT INTO competitor_accounts (team, password_hash, credential_id) VALUES (?, ?, ?) "
                    "ON CONFLICT(team) DO NOTHING", (team, password_hash, credential_id),
                )
            return cursor.rowcount == 1

    # ---------------------------------------------------------------- solves

    def record_solve(
        self, team: str, challenge: str, points: int, first_blood: bool
    ) -> bool:
        """Returns False when this team had already solved it."""
        self.ensure_team(team)
        with self._lock:
            try:
                self.db.execute(
                    "INSERT INTO solves (team, challenge, points, first_blood, at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (team, challenge, points, int(first_blood), now()),
                )
                self.db.commit()
                return True
            except sqlite3.IntegrityError:
                return False

    def solved_ids(self, team: str) -> set[str]:
        with self._lock:
            rows = self.db.execute(
                "SELECT challenge FROM solves WHERE team = ?", (team,)
            ).fetchall()
        return {r["challenge"] for r in rows}

    def anyone_solved(self, challenge: str, team_prefix: str = "") -> bool:
        with self._lock:
            rows = self.db.execute(
                "SELECT team FROM solves WHERE challenge = ? AND substr(team, 1, ?) = ?",
                (challenge, len(team_prefix), team_prefix),
            ).fetchall()
        # Without a prefix this asks about the unscoped run only.
        return any(team_prefix or not RUN_KEY.match(row["team"]) for row in rows)

    def solves(self) -> list[dict]:
        with self._lock:
            rows = self.db.execute("SELECT * FROM solves ORDER BY at").fetchall()
        return [dict(r) for r in rows]

    # ----------------------------------------------------------- submissions

    def record_submission(
        self, team: str, challenge: str, answer: str, correct: bool
    ) -> None:
        self.ensure_team(team)
        with self._lock:
            self.db.execute(
                "INSERT INTO submissions (team, challenge, answer, correct, at) "
                "VALUES (?, ?, ?, ?, ?)",
                (team, challenge, answer, int(correct), now()),
            )
            self.db.commit()

    def attempt_count(self, team: str, challenge: str) -> int:
        with self._lock:
            row = self.db.execute(
                "SELECT COUNT(*) AS n FROM submissions WHERE team = ? AND challenge = ?",
                (team, challenge),
            ).fetchone()
        return int(row["n"])

    def recent_submission_count(self, team: str, seconds: int = 60) -> int:
        cutoff = datetime.now(timezone.utc).timestamp() - seconds
        with self._lock:
            rows = self.db.execute(
                "SELECT at FROM submissions WHERE team = ? ORDER BY id DESC LIMIT 200",
                (team,),
            ).fetchall()
        count = 0
        for row in rows:
            try:
                stamp = datetime.fromisoformat(row["at"]).timestamp()
            except ValueError:  # pragma: no cover
                continue
            if stamp >= cutoff:
                count += 1
        return count

    def submissions(self, limit: int = 200) -> list[dict]:
        with self._lock:
            rows = self.db.execute(
                "SELECT * FROM submissions ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    # ----------------------------------------------------------------- hints

    def take_hint(self, team: str, challenge: str, index: int, cost: int) -> bool:
        """Returns True the first time only, so a hint is charged once."""
        self.ensure_team(team)
        with self._lock:
            try:
                self.db.execute(
                    "INSERT INTO hints_taken (team, challenge, hint_index, cost, at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (team, challenge, index, cost, now()),
                )
                self.db.commit()
                return True
            except sqlite3.IntegrityError:
                return False

    def hints_taken(self, team: str, challenge: str) -> set[int]:
        with self._lock:
            rows = self.db.execute(
                "SELECT hint_index FROM hints_taken WHERE team = ? AND challenge = ?",
                (team, challenge),
            ).fetchall()
        return {row["hint_index"] for row in rows}

    def hint_cost_total(self, team: str) -> int:
        with self._lock:
            row = self.db.execute(
                "SELECT COALESCE(SUM(cost), 0) AS total FROM hints_taken WHERE team = ?",
                (team,),
            ).fetchone()
        return int(row["total"])

    # ------------------------------------------------------------- standings

    def standings(self) -> list[tuple[str, int]]:
        """Teams by score, highest first. Hint costs are deducted."""
        with self._lock:
            rows = self.db.execute(
                """
                SELECT t.name AS name,
                       COALESCE((SELECT SUM(points) FROM solves s
                                 WHERE s.team = t.name), 0) AS earned,
                       COALESCE((SELECT SUM(cost) FROM hints_taken h
                                 WHERE h.team = t.name), 0) AS spent,
                       (SELECT MAX(at) FROM solves s2 WHERE s2.team = t.name) AS last
                FROM teams t
                """
            ).fetchall()
        table = [(r["name"], int(r["earned"]) - int(r["spent"]), r["last"] or "") for r in rows]
        # Ties break toward whoever got there first.
        table.sort(key=lambda item: (-item[1], item[2] or "9999"))
        return [(name, score) for name, score, _ in table]

    # -------------------------------------------------------- station record

    def record_transmission(self, record) -> None:
        with self._lock:
            self.db.execute(
                "INSERT INTO transmissions "
                "(at, kind, text, sent, seconds, identified, reason, detail) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    record.at,
                    record.kind,
                    record.text,
                    int(record.sent),
                    float(record.seconds),
                    int(record.identified),
                    record.refused_reason,
                    record.refused_detail,
                ),
            )
            self.db.commit()

    def transmissions(self, limit: int = 100) -> list[dict]:
        with self._lock:
            rows = self.db.execute(
                "SELECT * FROM transmissions ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def log(self, event: str, detail: str = "") -> None:
        with self._lock:
            self.db.execute(
                "INSERT INTO log (at, event, detail) VALUES (?, ?, ?)",
                (now(), event, detail),
            )
            self.db.commit()

    def log_entries(self, limit: int = 100) -> list[dict]:
        with self._lock:
            rows = self.db.execute(
                "SELECT * FROM log ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    # ---------------------------------------------------------------- export

    def export(self) -> dict:
        """The whole event, for keeping after the fact."""
        return {
            "exported_at": now(),
            "teams": [{"name": t.name, "joined_at": t.joined_at} for t in self.teams()],
            "standings": [
                {"team": n, "score": s} for n, s in self.standings()
            ],
            "solves": self.solves(),
            "submissions": self.submissions(limit=10000),
            "transmissions": self.transmissions(limit=10000),
            "log": self.log_entries(limit=10000),
        }

    def export_json(self) -> str:
        return json.dumps(self.export(), indent=2)
