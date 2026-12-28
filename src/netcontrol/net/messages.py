"""What net control says.

Every announcement is built here, so the voice of the station is in one file
and the phrasing can be reviewed the way a script is reviewed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import count

from ..speech import phonetics

PRIORITY_CONTROL = 10   # opening the net, identification, operator messages
PRIORITY_RESULT = 20    # answers to a team that is waiting
PRIORITY_ROUTINE = 30   # standings, reminders, colour commentary
PRIORITY_CLOSING = 40   # the last thing said, after everything already queued

_sequence = count()


@dataclass(order=True)
class Message:
    """One thing to say, with enough context to order it in the queue."""

    sort_index: tuple[int, int] = field(init=False, repr=False)
    text: str = ""
    kind: str = "operator"
    label: str = ""
    priority: int = PRIORITY_ROUTINE
    attempts: int = field(default=0, compare=False)

    def __post_init__(self) -> None:
        # Priority first, then arrival order, so equal priority is first in
        # first out rather than alphabetical by text.
        self.sort_index = (self.priority, next(_sequence))

    def retried(self) -> "Message":
        clone = Message(self.text, self.kind, self.label, self.priority)
        clone.attempts = self.attempts + 1
        clone.sort_index = self.sort_index  # keep its place in the running order
        return clone


# ------------------------------------------------------------ net management


def net_open(event_name: str, callsign: str, frequency_label: str = "") -> Message:
    where = f" on {frequency_label}" if frequency_label else ""
    text = (
        f"All stations, all stations. This is {phonetics.callsign_spoken(callsign)}, "
        f"net control for {event_name}. The net is now open{where}. "
        f"Stations wishing to check in, call net control. "
        f"Please wait for your team name before transmitting."
    )
    return Message(text, "net_open", "net-open", PRIORITY_CONTROL)


def net_close(event_name: str, callsign: str) -> Message:
    text = (
        f"All stations, this is net control. The {event_name} net is now closed. "
        f"Thank you for your participation. "
        f"This is {phonetics.callsign_spoken(callsign)}, clear."
    )
    # Deliberately the lowest priority in the system. Closing the net has to
    # happen after the results teams are still waiting on, otherwise the station
    # announces that the net is over and then keeps talking.
    return Message(text, "net_close", "net-close", PRIORITY_CLOSING)


def check_in(team: str) -> Message:
    text = f"Net control copies {team}. You are checked in. Stand by for tasking."
    return Message(text, "check_in", f"checkin-{team}", PRIORITY_RESULT)


def atc(text: str) -> Message:
    """A reply from the ATC component.

    Result priority, not control priority: a pilot waiting on an instruction
    should be answered before the standings are read, and after anything the
    human operator has said.
    """
    return Message(text.strip(), "atc", "atc", PRIORITY_RESULT)


def operator(text: str) -> Message:
    return Message(text.strip(), "operator", "operator", PRIORITY_CONTROL)


# ---------------------------------------------------------------- event flow


def solved(team: str, title: str, points: int) -> Message:
    text = (
        f"Net control to {team}. Your answer for {title} is correct. "
        f"{points} points. Well done."
    )
    return Message(text, "solved", f"solved-{team}", PRIORITY_RESULT)


def first_blood(team: str, title: str) -> Message:
    text = f"All stations, {team} is first to complete {title}."
    return Message(text, "first_blood", f"first-{team}", PRIORITY_RESULT)


def rejected(team: str, title: str, attempts_left: int | None = None) -> Message:
    tail = ""
    if attempts_left is not None:
        if attempts_left <= 0:
            tail = " You have no attempts remaining on that task."
        else:
            word = "attempt" if attempts_left == 1 else "attempts"
            tail = f" You have {phonetics.say_number(attempts_left)} {word} remaining."
    text = f"Net control to {team}. Negative on {title}.{tail} Try again."
    return Message(text, "rejected", f"rejected-{team}", PRIORITY_RESULT)


def locked(team: str, title: str) -> Message:
    text = f"Net control to {team}. {title} is not released to you yet. Stand by."
    return Message(text, "locked", f"locked-{team}", PRIORITY_RESULT)


def unlocked(team: str, title: str, radio_prompt: str) -> Message:
    text = (
        f"Net control to {team}. New tasking, {title}. "
        f"{radio_prompt.strip()} "
        f"I say again. {radio_prompt.strip()}"
    )
    return Message(text, "unlocked", f"task-{team}", PRIORITY_RESULT)


def say_again(team: str, title: str, radio_prompt: str) -> Message:
    text = f"Net control to {team}. I say again, {title}. {radio_prompt.strip()}"
    return Message(text, "say_again", f"again-{team}", PRIORITY_RESULT)


def hint(team: str, title: str, hint_text: str) -> Message:
    text = (
        f"Net control to {team}. Hint for {title}. {hint_text.strip()} "
        f"I say again. {hint_text.strip()}"
    )
    return Message(text, "hint", f"hint-{team}", PRIORITY_RESULT)


def standings(table: list[tuple[str, int]], limit: int = 5) -> Message:
    if not table:
        text = "All stations, this is net control. No scores posted yet."
    else:
        parts = []
        for place, (team, score) in enumerate(table[:limit], start=1):
            parts.append(
                f"{_ordinal(place)}, {team}, {phonetics.say_number(score)} points"
            )
        text = "All stations, standings from net control. " + ". ".join(parts) + "."
    return Message(text, "standings", "standings", PRIORITY_ROUTINE)


def time_remaining(minutes: int) -> Message:
    word = "minute" if minutes == 1 else "minutes"
    text = (
        f"All stations, this is net control. "
        f"{phonetics.say_number(minutes)} {word} remaining."
    )
    return Message(text, "time_remaining", "time", PRIORITY_ROUTINE)


def announcement(text: str) -> Message:
    return Message(text.strip(), "announcement", "announcement", PRIORITY_ROUTINE)


_ORDINALS = {
    1: "First", 2: "Second", 3: "Third", 4: "Fourth", 5: "Fifth",
    6: "Sixth", 7: "Seventh", 8: "Eighth", 9: "Ninth", 10: "Tenth",
}


def _ordinal(place: int) -> str:
    return _ORDINALS.get(place, f"Number {place}")


def for_result(result, challenges=None) -> list[Message]:
    """Turn a scoring result into everything the station should say about it."""
    from ..ctf import scoring

    if not result.announceable:
        return []

    out: list[Message] = []
    if result.status == scoring.CORRECT:
        out.append(solved(result.team, result.challenge_title, result.points))
        if result.first_blood:
            out.append(first_blood(result.team, result.challenge_title))
        for challenge in result.unlocked:
            if challenge.on_the_air:
                out.append(unlocked(result.team, challenge.title, challenge.radio_prompt))
    elif result.status == scoring.INCORRECT:
        out.append(rejected(result.team, result.challenge_title, result.attempts_left))
    elif result.status == scoring.LOCKED:
        out.append(locked(result.team, result.challenge_title))
    return out
