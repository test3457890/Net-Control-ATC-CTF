"""Flight plans.

A competitor fills in a plan, the ATC component reads it, and the station talks
to them about it. The plan is the only competitor supplied data the AI ever sees,
so every field is constrained here rather than being trusted later.

The constraints are deliberately tight. An identifier is letters and digits. An
altitude is a number in a range. A route is a list of short tokens. There is no
field where a competitor can write a paragraph, because a paragraph is how you
get an instruction into a system that reads its input aloud.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

MAX_ROUTE_POINTS = 12
MAX_REMARKS = 120

# Aircraft identifiers, airports, and waypoints are all short alphanumeric
# tokens. Anchored, because an unanchored pattern would match a token inside a
# longer hostile string.
_CALLSIGN = re.compile(r"^[A-Z0-9]{2,8}$")
_AIRPORT = re.compile(r"^[A-Z0-9]{3,5}$")
_WAYPOINT = re.compile(r"^[A-Z0-9]{2,6}$")
_SAFE_TEXT = re.compile(r"^[A-Za-z0-9 ,.\-/]{0,120}$")

RULES = ("VFR", "IFR")
TYPES = ("C172", "C152", "PA28", "BE58", "SR22")

PENDING = "pending"
ACCEPTED = "accepted"
REJECTED = "rejected"
ACTIVE = "active"
CLOSED = "closed"


class FlightPlanError(ValueError):
    """The submitted plan cannot be used as written."""


def _token(value, pattern, name: str, upper: bool = True) -> str:
    text = str(value or "").strip()
    if upper:
        text = text.upper()
    if not pattern.match(text):
        raise FlightPlanError(
            f"{name} should be {pattern.pattern.strip('^$')}. Got '{text[:24]}'."
        )
    return text


@dataclass
class FlightPlan:
    """One submitted plan. Every field has already been validated."""

    callsign: str
    aircraft_type: str
    rules: str
    departure: str
    destination: str
    cruise_altitude_ft: int
    route: list[str] = field(default_factory=list)
    souls_on_board: int = 1
    remarks: str = ""

    team: str = ""
    plan_id: str = ""
    status: str = PENDING
    submitted_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )
    reject_reason: str = ""

    # ------------------------------------------------------------ derived

    @property
    def route_text(self) -> str:
        return " ".join(self.route) if self.route else "direct"

    def as_dict(self) -> dict:
        return {
            "plan_id": self.plan_id,
            "team": self.team,
            "callsign": self.callsign,
            "aircraft_type": self.aircraft_type,
            "rules": self.rules,
            "departure": self.departure,
            "destination": self.destination,
            "cruise_altitude_ft": self.cruise_altitude_ft,
            "route": list(self.route),
            "souls_on_board": self.souls_on_board,
            "remarks": self.remarks,
            "status": self.status,
            "submitted_at": self.submitted_at,
            "reject_reason": self.reject_reason,
        }

    def summary(self) -> str:
        return (
            f"{self.callsign}, {self.aircraft_type}, {self.rules}, "
            f"{self.departure} to {self.destination} at "
            f"{self.cruise_altitude_ft} feet via {self.route_text}"
        )


def parse(data: dict, team: str = "", *, min_altitude: int = 500,
          max_altitude: int = 17500) -> FlightPlan:
    """Build a plan from submitted fields, or refuse it with a clear reason."""
    if not isinstance(data, dict):
        raise FlightPlanError("A flight plan should be a set of fields.")

    callsign = _token(data.get("callsign"), _CALLSIGN, "The aircraft identifier")
    departure = _token(data.get("departure"), _AIRPORT, "The departure airport")
    destination = _token(data.get("destination"), _AIRPORT, "The destination airport")

    aircraft_type = str(data.get("aircraft_type") or "C172").strip().upper()
    if aircraft_type not in TYPES:
        raise FlightPlanError(
            f"Aircraft type should be one of: {', '.join(TYPES)}."
        )

    rules = str(data.get("rules") or "VFR").strip().upper()
    if rules not in RULES:
        raise FlightPlanError("Flight rules should be VFR or IFR.")

    try:
        altitude = int(float(data.get("cruise_altitude_ft", 0)))
    except (TypeError, ValueError):
        raise FlightPlanError("Cruise altitude should be a number of feet.") from None
    if not min_altitude <= altitude <= max_altitude:
        raise FlightPlanError(
            f"Cruise altitude should be between {min_altitude} and "
            f"{max_altitude} feet. Got {altitude}."
        )

    raw_route = data.get("route") or []
    if isinstance(raw_route, str):
        raw_route = raw_route.replace(",", " ").split()
    if not isinstance(raw_route, (list, tuple)):
        raise FlightPlanError("The route should be a list of waypoints.")
    if len(raw_route) > MAX_ROUTE_POINTS:
        raise FlightPlanError(
            f"A route may have at most {MAX_ROUTE_POINTS} waypoints."
        )
    route = [_token(point, _WAYPOINT, "Each waypoint") for point in raw_route]

    try:
        souls = int(data.get("souls_on_board", 1))
    except (TypeError, ValueError):
        raise FlightPlanError("Souls on board should be a whole number.") from None
    if not 1 <= souls <= 10:
        raise FlightPlanError("Souls on board should be between 1 and 10.")

    remarks = str(data.get("remarks") or "").strip()[:MAX_REMARKS]
    if remarks and not _SAFE_TEXT.match(remarks):
        raise FlightPlanError(
            "Remarks may contain letters, digits, spaces, and , . - / only."
        )

    if departure == destination:
        raise FlightPlanError("Departure and destination are the same airport.")

    return FlightPlan(
        callsign=callsign,
        aircraft_type=aircraft_type,
        rules=rules,
        departure=departure,
        destination=destination,
        cruise_altitude_ft=altitude,
        route=route,
        souls_on_board=souls,
        remarks=remarks,
        team=str(team or "")[:48],
    )


class FlightPlanStore:
    """Holds plans for the event. One active plan per team."""

    def __init__(self, store=None, max_plans: int = 200,
                 per_team_limit: int = 5, window_s: float = 60.0,
                 max_per_team: int = 20, clock=None) -> None:
        import time as _time

        self.store = store
        self.max_plans = max_plans
        #: Filing is rate limited here rather than in the web layer, because the
        #: web layer's submission counter tracks answers, not plans. Counting the
        #: wrong thing meant the limit never fired.
        self.per_team_limit = per_team_limit
        self.window_s = window_s
        self.max_per_team = max_per_team
        self.clock = clock or _time.monotonic
        self.plans: dict[str, FlightPlan] = {}
        self._filed_at: dict[str, list[float]] = {}
        self._counter = 0

    def _within_rate(self, team: str) -> bool:
        now = self.clock()
        recent = [t for t in self._filed_at.get(team, []) if now - t < self.window_s]
        self._filed_at[team] = recent
        return len(recent) < self.per_team_limit

    def _next_id(self) -> str:
        self._counter += 1
        return f"FP{self._counter:04d}"

    def submit(self, plan: FlightPlan) -> FlightPlan:
        if len(self.plans) >= self.max_plans:
            raise FlightPlanError("The flight plan file is full.")

        team = plan.team or "anonymous"
        if not self._within_rate(team):
            raise FlightPlanError(
                f"Too many flight plans filed in the last "
                f"{int(self.window_s)} seconds. Wait, then try again."
            )
        if len(self.for_team(team)) >= self.max_per_team:
            raise FlightPlanError(
                f"A team may have at most {self.max_per_team} plans on file."
            )
        self._filed_at.setdefault(team, []).append(self.clock())
        plan.plan_id = self._next_id()
        plan.status = PENDING
        self.plans[plan.plan_id] = plan
        self._log("flight_plan_submitted", f"{plan.plan_id} {plan.summary()}")
        return plan

    def get(self, plan_id: str) -> FlightPlan | None:
        return self.plans.get(str(plan_id).strip().upper())

    def for_team(self, team: str) -> list[FlightPlan]:
        return [p for p in self.plans.values() if p.team == team]

    def active_for(self, callsign: str) -> FlightPlan | None:
        callsign = str(callsign).strip().upper()
        for plan in self.plans.values():
            if plan.callsign == callsign and plan.status in (ACCEPTED, ACTIVE):
                return plan
        return None

    def set_status(self, plan_id: str, status: str, reason: str = "") -> FlightPlan | None:
        plan = self.get(plan_id)
        if plan is None:
            return None
        plan.status = status
        plan.reject_reason = reason
        self._log("flight_plan_status", f"{plan_id} -> {status} {reason}".strip())
        return plan

    def all(self) -> list[FlightPlan]:
        return sorted(self.plans.values(), key=lambda p: p.plan_id)

    def _log(self, event: str, detail: str) -> None:
        if self.store is not None:
            try:
                self.store.log(event, detail)
            except Exception:  # pragma: no cover - logging must not break the net
                pass
