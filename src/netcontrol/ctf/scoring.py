"""Judging submissions.

The rate limit matters more here than in an ordinary event. The first thing
somebody writes at a capture the flag is a script that posts a wordlist at the
submit endpoint. Over the air that becomes a station transmitting continuously,
so a rate limited submission produces no announcement at all.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field

from .challenges import Challenge, ChallengeSet
from .store import Store

CORRECT = "correct"
INCORRECT = "incorrect"
ALREADY = "already_solved"
LOCKED = "locked"
UNKNOWN = "unknown_challenge"
NO_ATTEMPTS = "no_attempts_left"
RATE_LIMITED = "rate_limited"
CLOSED = "closed"

# Statuses that should never make the station key up.
SILENT = {RATE_LIMITED, UNKNOWN, CLOSED, NO_ATTEMPTS, ALREADY}


@dataclass
class Result:
    status: str
    team: str = ""
    challenge_id: str = ""
    challenge_title: str = ""
    points: int = 0
    first_blood: bool = False
    attempts_left: int | None = None
    message: str = ""
    unlocked: list[Challenge] = field(default_factory=list)

    @property
    def correct(self) -> bool:
        return self.status == CORRECT

    @property
    def announceable(self) -> bool:
        """Should the radio say anything about this?"""
        return self.status not in SILENT

    def as_dict(self) -> dict:
        return {
            "status": self.status,
            "team": self.team,
            "challenge": self.challenge_id,
            "title": self.challenge_title,
            "points": self.points,
            "first_blood": self.first_blood,
            "attempts_left": self.attempts_left,
            "message": self.message,
            "unlocked": [c.title for c in self.unlocked],
        }


class Scoreboard:
    """Owns the rules of the event."""

    def __init__(
        self,
        challenges: ChallengeSet,
        store: Store,
        attempt_limit: int = 6,
        attempt_window_s: int = 60,
    ) -> None:
        self.challenges = challenges
        self.store = store
        self.attempt_limit = attempt_limit
        self.attempt_window_s = attempt_window_s
        self.open = True
        self._lock = threading.RLock()

    # ------------------------------------------------------------ submission

    def submit(self, team: str, challenge_id: str, answer: str) -> Result:
        team = team.strip()
        with self._lock:
            if not self.open:
                return Result(CLOSED, team, challenge_id, message="The net is closed.")
            if not team:
                return Result(UNKNOWN, team, challenge_id, message="No team name given.")

            challenge = self.challenges.get(challenge_id)
            if challenge is None:
                return Result(
                    UNKNOWN, team, challenge_id, message="No such task."
                )

            self.store.ensure_team(team)

            if self.attempt_limit and self.store.recent_submission_count(
                team, self.attempt_window_s
            ) >= self.attempt_limit:
                return Result(
                    RATE_LIMITED,
                    team,
                    challenge_id,
                    challenge.title,
                    message="Too many attempts. Wait, then try again.",
                )

            solved = self.store.solved_ids(team)
            if challenge_id in solved:
                return Result(
                    ALREADY,
                    team,
                    challenge_id,
                    challenge.title,
                    message="Already solved.",
                )
            if not set(challenge.requires) <= solved:
                return Result(
                    LOCKED,
                    team,
                    challenge_id,
                    challenge.title,
                    message="That task is not released to you yet.",
                )

            used = self.store.attempt_count(team, challenge_id)
            if challenge.max_attempts and used >= challenge.max_attempts:
                return Result(
                    NO_ATTEMPTS,
                    team,
                    challenge_id,
                    challenge.title,
                    attempts_left=0,
                    message="No attempts left on that task.",
                )

            correct = challenge.matches(answer)
            self.store.record_submission(team, challenge_id, answer, correct)

            attempts_left: int | None = None
            if challenge.max_attempts:
                attempts_left = max(0, challenge.max_attempts - (used + 1))

            if not correct:
                return Result(
                    INCORRECT,
                    team,
                    challenge_id,
                    challenge.title,
                    attempts_left=attempts_left,
                    message="Negative.",
                )

            first_blood = not self.store.anyone_solved(challenge_id)
            self.store.record_solve(team, challenge_id, challenge.points, first_blood)
            unlocked = self.challenges.unlocked_by(challenge_id, solved)

            return Result(
                CORRECT,
                team,
                challenge_id,
                challenge.title,
                points=challenge.points,
                first_blood=first_blood,
                attempts_left=attempts_left,
                message="Correct.",
                unlocked=unlocked,
            )

    # ----------------------------------------------------------------- hints

    def take_hint(
        self, team: str, challenge_id: str, index: int
    ) -> tuple[bool, str, int]:
        """Returns (granted, text, cost). Cost is zero on a repeat request."""
        with self._lock:
            challenge = self.challenges.get(challenge_id)
            if challenge is None or not 0 <= index < len(challenge.hints):
                return False, "", 0
            hint = challenge.hints[index]
            charged = self.store.take_hint(team, challenge_id, index, hint.cost)
            return True, hint.text, hint.cost if charged else 0

    # ------------------------------------------------------------- reporting

    def board_for(self, team: str) -> list[dict]:
        """What this team may see, with locked tasks marked rather than hidden."""
        solved = self.store.solved_ids(team) if team else set()
        out = []
        for challenge in self.challenges:
            entry = challenge.public()
            entry["solved"] = challenge.id in solved
            entry["available"] = set(challenge.requires) <= solved
            if not entry["available"]:
                entry["prompt"] = ""
            out.append(entry)
        return out

    def available_for(self, team: str) -> list[Challenge]:
        solved = self.store.solved_ids(team) if team else set()
        return [c for c in self.challenges.available_to(solved) if c.id not in solved]

    def standings(self) -> list[tuple[str, int]]:
        return self.store.standings()

    def close(self) -> None:
        with self._lock:
            self.open = False

    def reopen(self) -> None:
        with self._lock:
            self.open = True
