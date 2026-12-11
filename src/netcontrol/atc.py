"""The AI air traffic control component, and the box it lives in.

The sandbox here is not a container or a seccomp filter. It is narrower than
that, and stronger for this purpose: **the component is never given a capability
it would need to misuse.**

    no filesystem access        it is passed values, never paths
    no network access           it is passed values, never a client
    no subprocess or eval       there is no code path that executes anything
    no configuration access     it cannot see or change bands, modes, or keys
    no transmitter access       it returns text, it does not key anything
    fixed output vocabulary     every phrase it can emit is written below

That last one is the important one. The default controller cannot produce a
sentence that is not in this file. It selects a template and fills numbered
slots, and each slot is validated against a pattern before the phrase is built.
There is no path from a competitor's input to the words that go on the air.

Everything it returns still goes through the ordinary transmit path afterwards,
so it is capped, content screened, and identified like any other message. Two
independent checks, because the interesting failure is the one that gets past
the first.

If a future backend does call a language model, `ExternalBackend` shows the shape:
the model's output is a *proposal*, and `Controller.respond` validates it against
the same vocabulary before anything is returned. A proposal that does not match
is discarded, not trimmed.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from . import flightplan as fp
from .speech.phonetics import ALPHABET, DIGITS

# ---------------------------------------------------------------- refusals

REFUSED_UNKNOWN_INTENT = "unknown_intent"
REFUSED_NO_PLAN = "no_flight_plan"
REFUSED_BAD_SLOT = "slot_failed_validation"
REFUSED_NOT_IN_VOCABULARY = "not_in_vocabulary"
REFUSED_RATE = "rate_limited"
REFUSED_EMERGENCY = "emergency_phraseology"
REFUSED_BACKEND_ERROR = "backend_error"

#: Phrases that must never be synthesized by an automated station, in any mode.
#: A simulated event has no business emitting distress phraseology, and on a
#: shared channel it could be heard by somebody who is not in the event.
FORBIDDEN = re.compile(
    r"\b(mayday|pan[ -]?pan|declare\w* an? emergency|squawk 7[567]00|"
    r"seven seven zero zero|actual emergency)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Reply:
    text: str
    allowed: bool
    intent: str = ""
    reason: str = ""
    detail: str = ""

    def __bool__(self) -> bool:
        return self.allowed


# ------------------------------------------------------------- the vocabulary
#
# Every sentence the controller can say. Slots are named, and each name maps to a
# validator in SLOTS. A template with a slot that has no validator is a bug, and
# the test suite asserts that none exists.

PHRASES: dict[str, str] = {
    "readback_plan": (
        "{callsign}, {facility}, flight plan on file."
    ),
    "clearance": (
        "{callsign}, cleared to {destination} as filed. "
        "Climb and maintain {altitude}. Squawk {squawk}."
    ),
    "taxi": "{callsign}, taxi to runway {runway} via taxiway alpha. Hold short.",
    "takeoff": "{callsign}, runway {runway}, cleared for takeoff. Wind calm.",
    "hold_short": "{callsign}, hold short of runway {runway}. Traffic on final.",
    "climb": "{callsign}, climb and maintain {altitude}.",
    "descend": "{callsign}, descend and maintain {altitude}.",
    "maintain": "{callsign}, maintain {altitude}.",
    "turn": "{callsign}, turn {direction} heading {heading}.",
    "direct": "{callsign}, proceed direct {waypoint}.",
    "traffic": (
        "{callsign}, traffic {oclock} o'clock, {miles} miles, "
        "{relative_altitude}. Report in sight."
    ),
    "altimeter": "{callsign}, altimeter {altimeter}.",
    "position_report": "{callsign}, say position and altitude.",
    "approach": "{callsign}, cleared for the visual approach runway {runway}.",
    "land": "{callsign}, runway {runway}, cleared to land. Wind calm.",
    "go_around": "{callsign}, go around. Climb and maintain {altitude}.",
    "contact": "{callsign}, contact {facility} now. Good day.",
    "roger": "{callsign}, {facility}, roger.",
    "standby": "{callsign}, stand by.",
    "identify": "{facility}, say call sign.",
    "hold_position": "{callsign}, hold position.",
    "readback_hold": "{callsign}, read back hold instructions.",
    "say_again": "{callsign}, say again.",
    "unable": "{callsign}, unable. Maintain present altitude and heading.",
    "radio_check": "{callsign}, {facility}, read you loud and clear.",
    "no_plan": (
        "{callsign}, {facility}, no flight plan on file."
    ),
    "closed": "{callsign}, {facility}. Flight plan closed. Good day.",
}

#: A slot value has to match its pattern or the phrase is not built at all.
SLOTS: dict[str, re.Pattern[str]] = {
    "callsign": re.compile(r"^[A-Za-z0-9 ]{2,40}$"),
    "facility": re.compile(r"^[A-Za-z ]{2,30}$"),
    "rules": re.compile(r"^(VFR|IFR)$"),
    "departure": re.compile(r"^[A-Za-z0-9 ]{3,40}$"),
    "destination": re.compile(r"^[A-Za-z0-9 ]{3,40}$"),
    "altitude": re.compile(r"^[0-9,]{3,7} feet$"),
    "route": re.compile(r"^[A-Z0-9 ]{2,80}$"),
    "squawk": re.compile(r"^[0-7]{4}$"),
    "runway": re.compile(r"^(0[1-9]|[12][0-9]|3[0-6])[LCR]?$"),
    "direction": re.compile(r"^(left|right)$"),
    "heading": re.compile(r"^[0-3][0-9]{2}$"),
    "waypoint": re.compile(r"^[A-Z0-9]{2,6}$"),
    "oclock": re.compile(r"^([1-9]|1[0-2])$"),
    "miles": re.compile(r"^([1-9]|1[0-9]|20)$"),
    "relative_altitude": re.compile(r"^(above|below|same altitude)$"),
    "altimeter": re.compile(r"^[23][0-9] [0-9]{2}$"),
}

#: Squawk codes that mean something specific and must never be assigned.
RESERVED_SQUAWKS = {"7500", "7600", "7700", "7777", "0000"}


# ------------------------------------------------------------------ intents

_INTENTS: list[tuple[str, re.Pattern[str]]] = [
    ("radio_check", re.compile(r"\b(radio check|how do you (read|hear)|comm check)\b", re.I)),
    ("request_clearance", re.compile(r"\b(request(ing)? (ifr |vfr )?clearance|clearance delivery)\b", re.I)),
    ("request_taxi", re.compile(r"\b(request(ing)? taxi|ready to taxi)\b", re.I)),
    ("request_takeoff", re.compile(r"\b(ready for (departure|takeoff)|request(ing)? takeoff)\b", re.I)),
    ("request_landing", re.compile(r"\b(request(ing)? landing|inbound for landing|full stop)\b", re.I)),
    ("request_approach", re.compile(r"\b(request(ing)? (the )?(visual )?approach)\b", re.I)),
    ("position_report", re.compile(r"\b(position report|reporting|with you|passing)\b", re.I)),
    ("say_again", re.compile(r"\b(say again|repeat|did not copy)\b", re.I)),
    ("close_plan", re.compile(r"\b(clos(e|ing) (my )?flight plan|cancel(ling)? (my )?flight plan)\b", re.I)),
    ("readback_plan", re.compile(r"\b(verify|confirm|read ?back) (my )?(flight )?plan\b", re.I)),
]


def classify(heard: str) -> str:
    for name, pattern in _INTENTS:
        if pattern.search(heard or ""):
            return name
    return ""


def extract_callsign(heard: str, known: set[str] | None = None) -> str:
    """Recognize one unambiguous registered call sign in a transcript."""
    # A pilot who explicitly corrects a call sign supersedes the earlier one.
    heard = re.split(r"\bcorrection\b", heard or "", flags=re.I)[-1]
    transcript = " ".join(re.findall(r"[A-Z0-9]+", (heard or "").upper()))
    matches = set()
    for callsign in known or ():
        spoken = spoken_callsign(callsign).upper()
        forms = (callsign, spoken, " ".join(callsign))
        if any(f" {form} " in f" {transcript} " for form in forms):
            matches.add(callsign)
    return next(iter(matches)) if len(matches) == 1 else ""


# ------------------------------------------------------------------ backends


class Backend:
    """A backend proposes an intent and slot values. It never produces prose."""

    name = "base"

    def propose(self, heard: str, context: dict) -> tuple[str, dict]:  # pragma: no cover
        raise NotImplementedError


class OfflineController(Backend):
    """The default. Deterministic, offline, and unable to invent a sentence."""

    name = "offline"

    def __init__(self, demo_ground_exercise: bool = False) -> None:
        self.demo_ground_exercise = demo_ground_exercise
        self.pending_holds: set[str] = set()

    def propose(self, heard: str, context: dict) -> tuple[str, dict]:
        intent = classify(heard)
        plan = context.get("plan")

        if not context.get("identified"):
            return "identify", {}
        if intent == "radio_check":
            return "radio_check", {}
        if self.demo_ground_exercise and plan is not None:
            if intent == "request_taxi":
                self.pending_holds.add(plan.callsign)
                return "hold_position", {}
            if plan.callsign in self.pending_holds:
                if intent == "say_again":
                    return "hold_position", {}
                if not intent and is_hold_readback(heard, plan.callsign):
                    self.pending_holds.discard(plan.callsign)
                    return "roger", {}
                return "readback_hold", {}
        if not intent:
            return "say_again", {}
        if intent == "readback_plan":
            return ("readback_plan" if plan else "no_plan"), {}
        # The station lacks airport routing, traffic separation and clearance
        # state. Filing a plan supplies none of those prerequisites.
        return "standby", {}


def is_hold_readback(heard: str, callsign: str) -> bool:
    words = " ".join(re.findall(r"[A-Z0-9]+", heard.upper()))
    for identity in (callsign, spoken_callsign(callsign).upper(), " ".join(callsign)):
        for instruction in ("HOLD POSITION", "HOLDING POSITION"):
            if words in (f"{instruction} {identity}", f"{identity} {instruction}"):
                return True
    return False


class ExternalBackend(Backend):
    """Shape for a backend that consults a language model.

    Not wired to anything. It exists to show where such a thing would sit and to
    make the boundary explicit: it may only return an intent name and slot
    values, both of which the controller validates. It is handed the heard text
    and a small dictionary. It is never handed a file handle, a socket, the
    configuration, or the transmitter.
    """

    name = "external"

    def __init__(self, propose_fn=None) -> None:
        self._propose = propose_fn

    def propose(self, heard: str, context: dict) -> tuple[str, dict]:
        if self._propose is None:
            raise RuntimeError("No external proposer is configured.")
        intent, slots = self._propose(heard, dict(context))
        # Coerced to plain strings here so a backend cannot smuggle an object
        # with a hostile __str__ into the formatter.
        return str(intent), {str(k): str(v) for k, v in dict(slots).items()}


BACKENDS: dict[str, type[Backend]] = {
    "offline": OfflineController,
    "external": ExternalBackend,
}


# ------------------------------------------------------------------ helpers


def feet(value: int) -> str:
    return f"{int(value):,} feet"


def squawk_for(callsign: str) -> str:
    """A stable code per call sign, never one of the reserved ones."""
    total = sum(ord(c) for c in callsign) if callsign else 1
    for offset in range(4096):
        digits = f"{(total + offset) % 4096:04o}"
        if digits not in RESERVED_SQUAWKS and all(d in "01234567" for d in digits):
            return digits
    return "1200"  # pragma: no cover - unreachable, the loop always finds one


# --------------------------------------------------------------- the controller


@dataclass
class Event:
    at: float
    heard: str
    intent: str
    reply: str
    allowed: bool
    reason: str = ""


class Controller:
    """The sandbox. Everything the AI component can do passes through here."""

    def __init__(
        self,
        backend: Backend | str = "offline",
        facility: str = "Cedar Ground",
        plans: fp.FlightPlanStore | None = None,
        max_replies_per_minute: int = 20,
        clock=time.monotonic,
    ) -> None:
        self.backend = BACKENDS[backend]() if isinstance(backend, str) else backend
        self.facility = facility
        self.plans = plans
        self.max_replies_per_minute = max_replies_per_minute
        self.clock = clock

        self.history: list[Event] = []
        self.refusals: dict[str, int] = {}
        self._recent: list[float] = []

    # ------------------------------------------------------------ the gate

    def respond(self, heard: str, context: dict | None = None) -> Reply:
        context = dict(context or {})
        heard = str(heard or "")[:400]

        if not self._within_rate():
            return self._refuse("", REFUSED_RATE, "Too many replies in the last minute.")

        callsign = extract_callsign(heard, self._known_callsigns())
        plan = self.plans.active_for(callsign) if (self.plans and callsign) else None
        context.setdefault("plan", plan)

        # The backend proposes. It never produces the sentence.
        try:
            proposal_context = self._safe_context(context)
            if type(self.backend) is OfflineController:
                proposal_context["identified"] = bool(callsign)
            intent, slots = self.backend.propose(heard, proposal_context)
        except Exception as exc:
            # A backend that raises must not take the station down with it.
            return self._refuse("", REFUSED_BACKEND_ERROR, f"{type(exc).__name__}: {exc}")

        if intent not in PHRASES:
            return self._refuse(
                intent, REFUSED_NOT_IN_VOCABULARY,
                f"'{str(intent)[:40]}' is not a phrase this controller can say.",
            )

        slots = dict(slots)
        slots.setdefault("callsign", spoken_callsign(callsign) if callsign else "Station calling")
        slots.setdefault("facility", self.facility)

        template = PHRASES[intent]
        needed = set(re.findall(r"\{(\w+)\}", template))

        for name in needed:
            if name not in slots:
                return self._refuse(
                    intent, REFUSED_BAD_SLOT, f"The phrase needs '{name}' and it was not given."
                )
            pattern = SLOTS.get(name)
            if pattern is None:  # pragma: no cover - asserted absent by the tests
                return self._refuse(intent, REFUSED_BAD_SLOT, f"No validator for '{name}'.")
            value = str(slots[name])
            if not pattern.match(value):
                return self._refuse(
                    intent, REFUSED_BAD_SLOT,
                    f"'{name}' was '{value[:40]}', which does not match {pattern.pattern}.",
                )
            if name == "squawk" and value in RESERVED_SQUAWKS:
                return self._refuse(intent, REFUSED_BAD_SLOT, f"{value} is a reserved code.")

        # Only validated slots reach the formatter. Anything the backend added
        # that the template does not use is discarded rather than carried along.
        text = template.format(**{name: str(slots[name]) for name in needed})

        if FORBIDDEN.search(text):
            return self._refuse(intent, REFUSED_EMERGENCY, "Emergency phraseology.")

        self._recent.append(self.clock())
        self._record(heard, intent, text, True)
        return Reply(text, True, intent=intent)

    # ------------------------------------------------------------- internals

    def _safe_context(self, context: dict) -> dict:
        """What the backend is allowed to see. A copy, and only these keys."""
        return {
            "plan": context.get("plan"),
            "runway": str(context.get("runway", "27"))[:3],
            "facility": self.facility,
            "phase": str(context.get("phase", ""))[:24],
            "altitude_ft": context.get("altitude_ft"),
            "heading_deg": context.get("heading_deg"),
            "groundspeed_kt": context.get("groundspeed_kt"),
            "on_ground": context.get("on_ground"),
        }

    def _known_callsigns(self) -> set[str]:
        if not self.plans:
            return set()
        return {p.callsign for p in self.plans.all()}

    def _within_rate(self) -> bool:
        now = self.clock()
        self._recent = [t for t in self._recent if now - t < 60.0]
        return len(self._recent) < self.max_replies_per_minute

    def _refuse(self, intent: str, reason: str, detail: str) -> Reply:
        self.refusals[reason] = self.refusals.get(reason, 0) + 1
        self._record("", intent, "", False, reason)
        return Reply("", False, intent=intent, reason=reason, detail=detail)

    def _record(self, heard, intent, reply, allowed, reason="") -> None:
        self.history.append(Event(self.clock(), heard[:200], intent, reply, allowed, reason))
        if len(self.history) > 300:
            del self.history[: len(self.history) - 300]

    def status(self) -> dict:
        return {
            "backend": self.backend.name,
            "facility": self.facility,
            "vocabulary_size": len(PHRASES),
            "replies": sum(1 for e in self.history if e.allowed),
            "refusals": dict(self.refusals),
            "rate_limit_per_minute": self.max_replies_per_minute,
        }


def spoken_callsign(callsign: str) -> str:
    """Spell a registration in plain words for the speech synthesizer."""
    return " ".join(ALPHABET.get(char, DIGITS.get(char, char)) for char in callsign.upper())


def build_controller(cfg, plans=None) -> Controller:
    backend = cfg.atc.backend
    if backend == "offline" and cfg.atc.demo_ground_exercise and not cfg.mode_spec.may_key:
        backend = OfflineController(demo_ground_exercise=True)
    return Controller(
        backend=backend,
        facility=cfg.atc.facility,
        plans=plans,
        max_replies_per_minute=cfg.atc.max_replies_per_minute,
    )
