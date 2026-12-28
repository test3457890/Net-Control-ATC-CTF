"""The decision about whether a transmission of a given length may start now.

Five independent conditions, four of which have to agree before anything is
allowed. Refusals come back as data rather than exceptions, because the console
has to show the operator what did not go out and why, and the net has to keep
running.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass

# Refusal reasons. Split into the ones time will fix and the ones it will not.
NOT_ENABLED = "not_enabled"
NOT_ARMED = "not_armed"
EMERGENCY_STOP = "emergency_stop"
HELD = "held"
TOO_LONG = "too_long"
TOO_SOON = "too_soon"
DUTY_CYCLE = "duty_cycle"

RETRYABLE = {TOO_SOON, DUTY_CYCLE, HELD}
TERMINAL = {NOT_ENABLED, NOT_ARMED, EMERGENCY_STOP, TOO_LONG}


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str = ""
    detail: str = ""
    retry_after_s: float = 0.0

    def __bool__(self) -> bool:
        return self.allowed


PERMITTED = Decision(True)


class Interlock:
    """Guards the transmitter. One instance per station."""

    def __init__(
        self,
        enabled: bool = False,
        require_arming: bool = True,
        max_seconds: float = 60.0,
        min_gap_s: float = 1.5,
        duty_window_s: float = 600.0,
        duty_max_ratio: float = 0.30,
        clock=time.monotonic,
    ) -> None:
        self.enabled = enabled
        self.require_arming = require_arming
        self.max_seconds = max_seconds
        self.min_gap_s = min_gap_s
        self.duty_window_s = duty_window_s
        self.duty_max_ratio = duty_max_ratio
        self.clock = clock

        self.armed = not require_arming
        self.held = False
        self.stopped = False
        self.stop_reason = ""

        self._lock = threading.RLock()
        self._emissions: deque[tuple[float, float]] = deque()
        self._last_end: float | None = None
        self.refusals: dict[str, int] = {}

    # ------------------------------------------------------------- operator

    def arm(self) -> None:
        with self._lock:
            if self.stopped:
                self.stopped = False
                self.stop_reason = ""
            self.armed = True

    def disarm(self) -> None:
        with self._lock:
            self.armed = False if self.require_arming else self.armed

    def hold(self, on: bool = True) -> None:
        with self._lock:
            self.held = bool(on)

    def emergency_stop(self, reason: str = "operator") -> None:
        with self._lock:
            self.stopped = True
            self.stop_reason = reason
            self.armed = False

    def reset(self) -> None:
        """Clear a latched stop. Deliberately separate from arming."""
        with self._lock:
            self.stopped = False
            self.stop_reason = ""

    # -------------------------------------------------------------- decision

    def check(self, seconds: float) -> Decision:
        """May a transmission of this length start right now?"""
        with self._lock:
            now = self.clock()

            if not self.enabled:
                return self._refuse(
                    NOT_ENABLED,
                    "transmit.enabled is false in the station file.",
                )
            if self.stopped:
                return self._refuse(
                    EMERGENCY_STOP,
                    f"Emergency stop is latched: {self.stop_reason}.",
                )
            if self.require_arming and not self.armed:
                return self._refuse(
                    NOT_ARMED, "The operator has not armed the transmitter."
                )
            if self.held:
                return self._refuse(HELD, "The net is on hold.", retry_after_s=5.0)
            if seconds > self.max_seconds:
                return self._refuse(
                    TOO_LONG,
                    f"{seconds:.1f} s is above the {self.max_seconds:.0f} s ceiling.",
                )

            if self._last_end is not None:
                gap = now - self._last_end
                if gap < self.min_gap_s:
                    wait = self.min_gap_s - gap
                    return self._refuse(
                        TOO_SOON,
                        f"Only {gap:.1f} s since the last transmission.",
                        retry_after_s=wait,
                    )

            self._expire(now)
            used = sum(d for _, d in self._emissions)
            if (used + seconds) > (self.duty_window_s * self.duty_max_ratio):
                return self._refuse(
                    DUTY_CYCLE,
                    f"{used:.0f} s used in the last {self.duty_window_s:.0f} s "
                    f"window, limit {self.duty_window_s * self.duty_max_ratio:.0f} s.",
                    retry_after_s=15.0,
                )

            return PERMITTED

    def _refuse(self, reason: str, detail: str, retry_after_s: float = 0.0) -> Decision:
        self.refusals[reason] = self.refusals.get(reason, 0) + 1
        return Decision(False, reason, detail, retry_after_s)

    # ------------------------------------------------------------ accounting

    def record(self, seconds: float) -> None:
        """Note that a transmission of this length just finished."""
        with self._lock:
            now = self.clock()
            self._emissions.append((now, seconds))
            self._last_end = now
            self._expire(now)

    def _expire(self, now: float) -> None:
        cutoff = now - self.duty_window_s
        while self._emissions and self._emissions[0][0] < cutoff:
            self._emissions.popleft()

    def duty_used_s(self) -> float:
        with self._lock:
            self._expire(self.clock())
            return sum(d for _, d in self._emissions)

    def duty_ratio(self) -> float:
        if self.duty_window_s <= 0:
            return 0.0
        return self.duty_used_s() / self.duty_window_s

    def status(self) -> dict:
        with self._lock:
            return {
                "enabled": self.enabled,
                "armed": self.armed,
                "held": self.held,
                "stopped": self.stopped,
                "stop_reason": self.stop_reason,
                "duty_used_s": round(self.duty_used_s(), 1),
                "duty_limit_s": round(self.duty_window_s * self.duty_max_ratio, 1),
                "duty_ratio": round(self.duty_ratio(), 3),
                "max_seconds": self.max_seconds,
                "refusals": dict(self.refusals),
            }


def build_interlock(cfg, clock=time.monotonic) -> Interlock:
    # The master switch guards radiating. A station whose keying backend is null
    # cannot key anything, so there is nothing there to guard, and blocking it
    # would make the dry run useless: no audio, no timings, nothing to listen to
    # before an event. Any backend that can actually key a radio still needs
    # transmit.enabled set by hand.
    emits = cfg.ptt.backend != "null"
    return Interlock(
        enabled=cfg.transmit.enabled or not emits,
        require_arming=cfg.transmit.require_arming,
        max_seconds=cfg.transmit.max_seconds,
        min_gap_s=cfg.transmit.min_gap_s,
        duty_window_s=cfg.transmit.duty_window_s,
        # The duty cycle protects a transmitter and a shared channel. Demo mode
        # has neither, and at 30 percent one crew working through the example
        # challenge loses its last task prompt. Test and Live keep the limit.
        duty_max_ratio=cfg.transmit.duty_max_ratio if cfg.mode_spec.may_key else 1.0,
        clock=clock,
    )
