"""The event itself.

The idea that makes this a radio event rather than a web form with a speaker
attached: a challenge can carry a radio_prompt, which is read on the air and
appears nowhere on the web page. A team that is not listening cannot solve it.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

import yaml

from ..errors import ChallengeError


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize(answer: str) -> str:
    """Case and whitespace are not the puzzle."""
    return " ".join(answer.strip().lower().split())


@dataclass
class Hint:
    text: str
    cost: int = 0


@dataclass
class Challenge:
    id: str
    title: str
    points: int = 100
    category: str = "general"
    prompt: str = ""
    radio_prompt: str = ""
    requires: list[str] = field(default_factory=list)
    unlocks: list[str] = field(default_factory=list)
    flag_sha256: str = ""
    flag_regex: str = ""
    max_attempts: int = 0
    hints: list[Hint] = field(default_factory=list)

    @property
    def on_the_air(self) -> bool:
        return bool(self.radio_prompt.strip())

    def matches(self, answer: str) -> bool:
        """Is this the right answer? The plaintext is never held."""
        candidate = normalize(answer)
        if not candidate:
            return False
        if self.flag_regex:
            try:
                return re.fullmatch(self.flag_regex, candidate, re.IGNORECASE) is not None
            except re.error as exc:  # pragma: no cover - caught at load
                raise ChallengeError(f"{self.id}: bad flag_regex: {exc}") from exc
        if self.flag_sha256:
            return sha256(candidate) == self.flag_sha256
        return False

    def public(self) -> dict[str, Any]:
        """What a participant is allowed to see. Never the answer."""
        return {
            "id": self.id,
            "title": self.title,
            "points": self.points,
            "category": self.category,
            "prompt": self.prompt.strip(),
            "on_the_air": self.on_the_air,
            "requires": list(self.requires),
            "max_attempts": self.max_attempts,
            "hints": [{"index": i, "cost": h.cost} for i, h in enumerate(self.hints)],
        }


class ChallengeSet:
    """All the challenges, with their dependency graph checked."""

    def __init__(self, challenges: list[Challenge]) -> None:
        self.challenges = challenges
        self.by_id: dict[str, Challenge] = {}
        for challenge in challenges:
            if challenge.id in self.by_id:
                raise ChallengeError(f"Duplicate challenge id: {challenge.id}")
            self.by_id[challenge.id] = challenge
        self._check_graph()

    def _check_graph(self) -> None:
        for challenge in self.challenges:
            for dependency in challenge.requires:
                if dependency not in self.by_id:
                    raise ChallengeError(
                        f"{challenge.id} requires '{dependency}', which does not exist."
                    )
            for downstream in challenge.unlocks:
                if downstream not in self.by_id:
                    raise ChallengeError(
                        f"{challenge.id} unlocks '{downstream}', which does not exist."
                    )
        self._check_cycles()

    def _check_cycles(self) -> None:
        state: dict[str, int] = {}

        def visit(node: str, trail: list[str]) -> None:
            if state.get(node) == 2:
                return
            if state.get(node) == 1:
                cycle = " -> ".join(trail + [node])
                raise ChallengeError(f"Challenge dependencies form a loop: {cycle}")
            state[node] = 1
            for dependency in self.by_id[node].requires:
                visit(dependency, trail + [node])
            state[node] = 2

        for challenge in self.challenges:
            visit(challenge.id, [])

    # ------------------------------------------------------------- accessors

    def __iter__(self) -> Iterator[Challenge]:
        return iter(self.challenges)

    def __len__(self) -> int:
        return len(self.challenges)

    def get(self, challenge_id: str) -> Challenge | None:
        return self.by_id.get(challenge_id)

    def require(self, challenge_id: str) -> Challenge:
        challenge = self.by_id.get(challenge_id)
        if challenge is None:
            raise ChallengeError(f"No such challenge: {challenge_id}")
        return challenge

    def total_points(self) -> int:
        return sum(c.points for c in self.challenges)

    def on_air_count(self) -> int:
        return sum(1 for c in self.challenges if c.on_the_air)

    def available_to(self, solved: set[str]) -> list[Challenge]:
        """Challenges whose dependencies a team has already met."""
        return [c for c in self.challenges if set(c.requires) <= solved]

    def unlocked_by(self, challenge_id: str, solved: set[str]) -> list[Challenge]:
        """Challenges that become available the moment this one is solved."""
        after = set(solved) | {challenge_id}
        out = []
        for candidate in self.challenges:
            if candidate.id in after:
                continue
            if challenge_id not in candidate.requires:
                continue
            if set(candidate.requires) <= after:
                out.append(candidate)
        return out


# -------------------------------------------------------------------- loading

_ALLOWED_KEYS = {
    "id", "title", "points", "category", "prompt", "radio_prompt", "requires",
    "unlocks", "flag", "flag_sha256", "flag_regex", "max_attempts", "hints",
}


def _build(raw: Any, index: int) -> Challenge:
    if not isinstance(raw, dict):
        raise ChallengeError(f"Challenge {index + 1} should be a mapping.")
    unknown = set(raw) - _ALLOWED_KEYS
    if unknown:
        raise ChallengeError(
            f"Challenge {raw.get('id', index + 1)} has unknown keys: "
            + ", ".join(sorted(unknown))
        )
    if not raw.get("id"):
        raise ChallengeError(f"Challenge {index + 1} has no id.")

    challenge_id = str(raw["id"])
    flag = raw.get("flag")
    flag_hash = str(raw.get("flag_sha256", ""))
    flag_regex = str(raw.get("flag_regex", ""))

    if flag is not None:
        if flag_hash:
            raise ChallengeError(
                f"{challenge_id}: set flag or flag_sha256, not both."
            )
        flag_hash = sha256(normalize(str(flag)))

    if not flag_hash and not flag_regex:
        raise ChallengeError(
            f"{challenge_id}: needs one of flag, flag_sha256, or flag_regex."
        )
    if flag_regex:
        try:
            re.compile(flag_regex)
        except re.error as exc:
            raise ChallengeError(f"{challenge_id}: bad flag_regex: {exc}") from exc

    hints: list[Hint] = []
    for item in raw.get("hints") or []:
        if isinstance(item, str):
            hints.append(Hint(item, 0))
        elif isinstance(item, dict) and "text" in item:
            hints.append(Hint(str(item["text"]), int(item.get("cost", 0))))
        else:
            raise ChallengeError(f"{challenge_id}: a hint needs text.")

    return Challenge(
        id=challenge_id,
        title=str(raw.get("title", challenge_id)),
        points=int(raw.get("points", 100)),
        category=str(raw.get("category", "general")),
        prompt=str(raw.get("prompt", "")),
        radio_prompt=str(raw.get("radio_prompt", "")),
        requires=[str(x) for x in (raw.get("requires") or [])],
        unlocks=[str(x) for x in (raw.get("unlocks") or [])],
        flag_sha256=flag_hash,
        flag_regex=flag_regex,
        max_attempts=int(raw.get("max_attempts", 0)),
        hints=hints,
    )


def from_data(data: Any) -> ChallengeSet:
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict) and "challenges" in data:
        items = data["challenges"]
    else:
        raise ChallengeError(
            "The challenge file should hold a 'challenges:' list."
        )
    if not isinstance(items, list) or not items:
        raise ChallengeError("The challenge file has no challenges in it.")
    return ChallengeSet([_build(raw, i) for i, raw in enumerate(items)])


def load(path: str | Path) -> ChallengeSet:
    path = Path(path)
    if not path.exists():
        raise ChallengeError(f"Challenge file not found: {path}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ChallengeError(f"Challenge file will not parse: {exc}") from exc
    return from_data(data)
