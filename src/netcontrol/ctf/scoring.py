"""Judging submissions.

The rate limit matters more here than in an ordinary event. The first thing
somebody writes at a capture the flag is a script that posts a wordlist at the
submit endpoint. Over the air that becomes a station transmitting continuously,
so a rate limited submission produces no announcement at all.
"""

from __future__ import annotations

import secrets
import threading
from dataclasses import dataclass, field

from .challenges import Challenge, ChallengeSet
from .store import RUN_KEY, Store

CORRECT = "correct"
INCORRECT = "incorrect"
ALREADY = "already_solved"
LOCKED = "locked"
UNKNOWN = "unknown_challenge"
NO_ATTEMPTS = "no_attempts_left"
RATE_LIMITED = "rate_limited"
CLOSED = "closed"

PRACTICE_RUN = "practice_run"
NOT_RUNNING = {
    "ready": "The exercise has not started. Wait for the instructor.",
    "paused": "The exercise is paused. File again when the instructor resumes it.",
    "stopped": "The exercise has ended. No further answers are being scored.",
}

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
        scenario=None,
    ) -> None:
        self.challenges = challenges
        self.store = store
        self.attempt_limit = attempt_limit
        self.attempt_window_s = attempt_window_s
        self.open = True
        self.scenario = scenario
        # Self-paced exercises have no timeline, so their run is kept here. It
        # is stored, which is what lets a restarted station resume the scores.
        self.practice_run = "" if scenario else store.setting(PRACTICE_RUN)
        self._lock = threading.RLock()

    # ------------------------------------------------------------ submission

    def submit(self, team: str, challenge_id: str, answer: str, run_id=None) -> Result:
        team = team.strip()
        with self._lock:
            current_run, released, running = self._scope()
            if not self.open:
                return Result(CLOSED, team, challenge_id, message="The net is closed.")
            if not running:
                return Result(CLOSED, team, challenge_id,
                              message=NOT_RUNNING.get(self.scenario.status, "The exercise is not running."))
            if run_id is not None and run_id != current_run:
                return Result(CLOSED, team, challenge_id,
                              message="That form was from an earlier run. This page now shows the "
                                      "current run, so file your answer again.")
            if not team:
                return Result(UNKNOWN, team, challenge_id, message="No team name given.")

            challenge = self.challenges.get(challenge_id)
            if challenge is None:
                return Result(
                    UNKNOWN, team, challenge_id, message="No such task."
                )

            if released is not None and challenge_id not in released:
                return Result(LOCKED, team, challenge_id, message="This exercise cue has not been released.")
            score_team = self._team_key(team, current_run)
            self.store.ensure_team(score_team)

            if self.attempt_limit and self.store.recent_submission_count(
                score_team, self.attempt_window_s
            ) >= self.attempt_limit:
                return Result(
                    RATE_LIMITED,
                    team,
                    challenge_id,
                    challenge.title,
                    message=f"Too many attempts. A crew may file {self.attempt_limit} answers "
                            f"every {self.attempt_window_s} seconds. Wait, then try again.",
                )

            solved = self.store.solved_ids(score_team)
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

            used = self.store.attempt_count(score_team, challenge_id)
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
            self.store.record_submission(score_team, challenge_id, answer, correct)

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

            first_blood = not self.store.anyone_solved(challenge_id, self._prefix(current_run))
            self.store.record_solve(score_team, challenge_id, challenge.points, first_blood)
            unlocked = self.challenges.unlocked_by(challenge_id, solved)
            if released is not None:
                unlocked = [card for card in unlocked if card.id in released]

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
        self, team: str, challenge_id: str, index: int, run_id=None
    ) -> tuple[bool, str, int]:
        """Returns (granted, text, cost). Cost is zero on a repeat request."""
        with self._lock:
            challenge = self.challenges.get(challenge_id)
            if challenge is None or not 0 <= index < len(challenge.hints):
                return False, "", 0
            current_run, released, running = self._scope()
            if (
                not running or not self.open or not team
                or (run_id != current_run and (released is not None or run_id is not None))
                or (released is not None and challenge_id not in released)
                or not set(challenge.requires) <= self.store.solved_ids(self._team_key(team, current_run))
            ):
                return False, "", 0
            hint = challenge.hints[index]
            charged = self.store.take_hint(self._team_key(team, current_run), challenge_id, index, hint.cost)
            return True, hint.text, hint.cost if charged else 0

    def hints_for(self, team: str, challenge: Challenge) -> list[dict]:
        """Every hint with its cost, and its text once this team has paid for it."""
        current_run, _, _ = self._scope()
        taken = self.store.hints_taken(self._team_key(team, current_run), challenge.id) if team else set()
        return [
            {"index": i, "cost": h.cost, "text": h.text if i in taken else ""}
            for i, h in enumerate(challenge.hints)
        ]

    # ------------------------------------------------------------- reporting

    @property
    def run_id(self) -> str:
        return self._scope()[0]

    def check_in(self, team: str) -> None:
        self.store.ensure_team(self._team_key(team, self.run_id))

    def progress(self, team: str) -> dict:
        """How far this team has got, counting tasks that are not released yet."""
        current_run, _, _ = self._scope()
        key = self._team_key(team, current_run)
        solved = self.store.solved_ids(key) if team else set()
        earned = sum(c.points for c in self.challenges if c.id in solved)
        return {
            "solved": sum(1 for c in self.challenges if c.id in solved),
            "tasks": len(self.challenges),
            "score": earned - (self.store.hint_cost_total(key) if team else 0),
            "possible": self.challenges.total_points(),
        }

    def board_for(self, team: str) -> list[dict]:
        """What this team may see, with locked tasks marked rather than hidden."""
        current_run, released, _ = self._scope()
        solved = self.store.solved_ids(self._team_key(team, current_run)) if team else set()
        out = []
        for challenge in self.challenges:
            if released is not None and challenge.id not in released:
                continue
            entry = challenge.public()
            entry["solved"] = challenge.id in solved
            entry["available"] = set(challenge.requires) <= solved
            entry["attempts_left"] = (
                max(0, challenge.max_attempts
                    - self.store.attempt_count(self._team_key(team, current_run), challenge.id))
                if challenge.max_attempts else None
            )
            entry["waiting_for"] = [
                self.challenges.require(needed).title for needed in challenge.requires
                if needed not in solved
            ]
            if not entry["available"]:
                entry["prompt"] = ""
            out.append(entry)
        return out

    def available_for(self, team: str) -> list[Challenge]:
        current_run, released, _ = self._scope()
        solved = self.store.solved_ids(self._team_key(team, current_run)) if team else set()
        return [c for c in self.challenges.available_to(solved)
                if c.id not in solved and (released is None or c.id in released)]

    def standings(self) -> list[tuple[str, int]]:
        current_run, _, _ = self._scope()
        if not current_run:
            return [] if self.scenario else [
                (name, score) for name, score in self.store.standings() if not RUN_KEY.match(name)
            ]
        prefix = self._prefix(current_run)
        return [(name[len(prefix):], score) for name, score in self.store.standings()
                if name.startswith(prefix)]

    def _scope(self):
        return self.scenario.access() if self.scenario else (self.practice_run, None, True)

    def reset_practice(self) -> str:
        """Start a self-paced exercise again. Earlier runs stay in the database."""
        with self._lock:
            if self.scenario is not None:
                raise ValueError("Use the exercise controls to reset a timed exercise.")
            run_id = secrets.token_hex(8)
            self.store.set_setting(PRACTICE_RUN, run_id)
            self.practice_run = run_id
            self.open = True
            return run_id

    def scenario_command(self, action, source):
        with self._lock:
            return self.scenario.command(action, source)

    @staticmethod
    def _prefix(run_id):
        return f"@{run_id}/" if run_id else ""

    def _team_key(self, team, run_id):
        return self._prefix(run_id) + team

    def close(self) -> None:
        with self._lock:
            self.open = False

    def reopen(self) -> None:
        with self._lock:
            self.open = True
