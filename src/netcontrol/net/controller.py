"""One thread owns the transmitter.

The web server, the console, and the command line hand messages to the
controller and never touch the radio. That is why two announcements cannot key
at once, and why the interlock only has to reason about a single caller.
"""

from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass

from ..radio import interlock as interlock_mod
from ..radio.transmitter import SPEECH_FAILED, Transmitter, TransmissionRecord
from . import messages as msg
from .messages import Message

MAX_ATTEMPTS = 6

# Refusals that time alone will fix.
RETRYABLE = set(interlock_mod.RETRYABLE)
# Refusals that retrying will not change.
TERMINAL = set(interlock_mod.TERMINAL) | {"content_policy", SPEECH_FAILED}


@dataclass(order=True)
class _Item:
    sort_index: tuple[int, int]
    message: Message

    @classmethod
    def of(cls, message: Message) -> "_Item":
        return cls(message.sort_index, message)


class NetController:
    """Holds the queue and drives the transmitter."""

    def __init__(
        self,
        cfg,
        transmitter: Transmitter,
        store=None,
        clock=time.monotonic,
        recent_limit: int = 60,
    ) -> None:
        self.cfg = cfg
        self.tx = transmitter
        self.store = store
        self.clock = clock
        self.recent_limit = recent_limit

        self.poll_interval = 0.2
        self.net_open = False
        self.dropped = 0
        self.recent: list[TransmissionRecord] = []

        self._queue: queue.PriorityQueue[_Item] = queue.PriorityQueue()
        self._deferred: list[tuple[float, Message]] = []
        self._lock = threading.RLock()
        self._run_number = 0
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()

    # ------------------------------------------------------------- accepting

    def announce(self, message: Message) -> bool:
        """Queue one message. False means the queue is full and it was dropped."""
        with self._lock:
            if self._queue.qsize() >= self.cfg.transmit.max_queue_depth:
                self.dropped += 1
                self._log("queue_full", message.text[:120])
                return False
            self._queue.put(_Item.of(message))
            return True

    def announce_all(self, items: list[Message]) -> int:
        """Queue several. Returns how many were accepted."""
        return sum(1 for message in items if self.announce(message))

    def queue_depth(self) -> int:
        return self._queue.qsize()

    def clear_queue(self) -> int:
        """Drop everything waiting. Returns how many were removed."""
        removed = 0
        with self._lock:
            while True:
                try:
                    self._queue.get_nowait()
                except queue.Empty:
                    break
                removed += 1
            removed += len(self._deferred)
            self._deferred.clear()
        if removed:
            self._log("queue_cleared", str(removed))
        return removed

    def start_over(self) -> None:
        """Clear the radio between runs, including a message now being prepared."""
        with self._lock:
            self._run_number += 1
            self.clear_queue()
            forget = getattr(self.tx.sink, "forget_clips", None)
            if forget:
                forget()

    # ------------------------------------------------------- operator controls

    def arm(self) -> None:
        self.tx.interlock.arm()
        self._log("armed")

    def disarm(self) -> None:
        self.tx.interlock.disarm()
        self._log("disarmed")

    def hold(self, on: bool = True) -> None:
        self.tx.interlock.hold(on)
        self._log("hold_on" if on else "hold_off")

    def emergency_stop(self, reason: str = "operator") -> None:
        self.tx.interlock.emergency_stop(reason)
        self.clear_queue()
        self._log("emergency_stop", reason)

    # -------------------------------------------------------------- the loop

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run, name="netcontrol-tx", daemon=True
            )
            self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop_event.set()
        thread = self._thread
        if thread is not None:
            thread.join(timeout=timeout)
        self._thread = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                self._requeue_ready()
                self._tick()
            except Exception as exc:  # pragma: no cover - last resort
                self._log("controller_error", repr(exc))
            self._stop_event.wait(self.poll_interval)

    def _tick(self) -> None:
        """One pass. Called by the worker thread, and directly by tests."""
        with self._lock:
            run = self._run_number
            begin = getattr(self.tx.sink, "begin_message", None)
            if begin:
                begin()
            try:
                item = self._queue.get_nowait()
            except queue.Empty:
                item = None
        if item is None:
            if self._identification_due():
                self._record(self.tx.identify_now())
            return
        self._send(item.message, run)

    def _send(self, message: Message, run: int) -> None:
        record = self.tx.transmit(message.text, message.kind, message.label)
        self._record(record)

        if record.sent or not record.refused_reason:
            return

        reason = record.refused_reason
        if reason in RETRYABLE and message.attempts + 1 < MAX_ATTEMPTS:
            delay = record.retry_after_s or 2.0
            with self._lock:
                if run == self._run_number:
                    self._deferred.append((self.clock() + delay, message.retried()))
            return

        self.dropped += 1
        self._log("dropped", f"{reason}: {message.text[:100]}")

    def _requeue_ready(self) -> None:
        """Move deferred messages back into the queue once their delay is up."""
        now = self.clock()
        with self._lock:
            ready = [m for when, m in self._deferred if when <= now]
            self._deferred = [(w, m) for w, m in self._deferred if w > now]
        for message in ready:
            self._queue.put(_Item.of(message))

    def _identification_due(self) -> bool:
        return self.tx.identifier.standalone_due()

    # ------------------------------------------------------------- recording

    def _record(self, record: TransmissionRecord) -> None:
        self.recent.append(record)
        if len(self.recent) > self.recent_limit:
            del self.recent[: len(self.recent) - self.recent_limit]
        if self.store is not None:
            try:
                self.store.record_transmission(record)
            except Exception:  # pragma: no cover - logging must not break the net
                pass

    def _log(self, event: str, detail: str = "") -> None:
        if self.store is not None:
            try:
                self.store.log(event, detail)
            except Exception:  # pragma: no cover
                pass

    # ------------------------------------------------------- net convenience

    def open_net(self) -> bool:
        self.net_open = True
        return self.announce(
            msg.net_open(
                self.cfg.server.event_name,
                self.cfg.callsign or "net control",
                self.cfg.frequency_label,
            )
        )

    def close_net(self) -> bool:
        self.net_open = False
        return self.announce(
            msg.net_close(self.cfg.server.event_name, self.cfg.callsign or "net control")
        )

    # ---------------------------------------------------------------- status

    def status(self) -> dict:
        base = self.tx.status()
        base.update(
            {
                "queue_depth": self.queue_depth(),
                "deferred": len(self._deferred),
                "dropped": self.dropped,
                "net_open": self.net_open,
                "running": self.running,
                "recent": [r.as_dict() for r in reversed(self.recent[-15:])],
            }
        )
        return base
