"""Station identification.

47 CFR 97.119 requires an amateur station to transmit its call sign at the end
of each communication and at least every ten minutes during one. An automated
announcer is close to the situation that rule was written for, so this is not
optional and not configurable away. There is no code path that keys the radio
and skips the call sign.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

LEADING = "leading"
TRAILING = "trailing"
BOTH = "both"
NONE = "none"


@dataclass(frozen=True)
class IdPlan:
    """Where the call sign goes for one particular transmission."""

    placement: str
    reason: str

    @property
    def leads(self) -> bool:
        return self.placement in (LEADING, BOTH)

    @property
    def trails(self) -> bool:
        return self.placement in (TRAILING, BOTH)

    @property
    def identifies(self) -> bool:
        return self.placement != NONE


class StationIdentifier:
    """Tracks when the call sign was last sent and decides where it goes next."""

    def __init__(
        self,
        callsign: str,
        interval_s: float = 540.0,
        margin_s: float = 30.0,
        mode: str = "voice",
        clock=time.monotonic,
    ) -> None:
        self.callsign = callsign.upper().strip()
        self.interval_s = interval_s
        self.margin_s = margin_s
        self.mode = mode
        self.clock = clock

        self._lock = threading.RLock()
        self.last_id_at: float = self.clock()
        self.transmitted_since_id = False
        self.id_count = 0

    # ---------------------------------------------------------------- timing

    def seconds_until_due(self) -> float:
        with self._lock:
            if not self.callsign:
                return float("inf")
            return self.interval_s - (self.clock() - self.last_id_at)

    def overdue(self) -> bool:
        return self.seconds_until_due() <= 0

    def owes_identification(self) -> bool:
        """True when the station has spoken since its last call sign."""
        with self._lock:
            return bool(self.callsign) and self.transmitted_since_id

    # -------------------------------------------------------------- planning

    def plan(self, seconds: float) -> IdPlan:
        """Decide where the call sign goes on a transmission of this length."""
        with self._lock:
            if not self.callsign:
                return IdPlan(NONE, "No call sign is configured.")

            remaining = self.seconds_until_due()

            # If saying this would carry the station past the deadline, the call
            # sign moves to the front so the deadline is met before the
            # transmission rather than after it.
            if remaining - seconds <= self.margin_s:
                if seconds > self.interval_s:
                    return IdPlan(
                        BOTH,
                        "This transmission is longer than the identification "
                        "interval, so the call sign goes at both ends.",
                    )
                return IdPlan(
                    LEADING,
                    f"Only {max(0.0, remaining):.0f} s of the interval remain, "
                    f"and this takes {seconds:.0f} s.",
                )

            return IdPlan(TRAILING, "Each announcement is a complete communication.")

    def standalone_due(self) -> bool:
        """Should a call sign go out on its own, with nothing else to say?"""
        with self._lock:
            if not self.callsign or not self.transmitted_since_id:
                return False
            return self.seconds_until_due() <= self.margin_s

    # ------------------------------------------------------------ accounting

    def note_transmission(self, identified: bool) -> None:
        with self._lock:
            if identified:
                self.last_id_at = self.clock()
                self.transmitted_since_id = False
                self.id_count += 1
            else:
                self.transmitted_since_id = True

    def status(self) -> dict:
        with self._lock:
            due = self.seconds_until_due()
            return {
                "callsign": self.callsign,
                "interval_s": self.interval_s,
                "seconds_until_due": None if due == float("inf") else round(due, 1),
                "overdue": self.overdue() if self.callsign else False,
                "owes": self.owes_identification(),
                "count": self.id_count,
                "mode": self.mode,
            }


def build_identifier(cfg, clock=time.monotonic) -> StationIdentifier:
    return StationIdentifier(
        callsign=cfg.callsign,
        interval_s=cfg.ident.interval_s,
        margin_s=cfg.ident.margin_s,
        mode=cfg.ident.mode,
        clock=clock,
    )
