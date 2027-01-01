"""Automatic cues for fictional, local Demo exercises."""

from __future__ import annotations

from dataclasses import dataclass
import secrets
import threading
import time

from .simulator import SOURCE_NONE


@dataclass(frozen=True)
class Cue:
    challenge: str
    after: int
    title: str
    message: str
    phase: str = ""
    signal: str = ""


PACKS = {
    "atc": (
        Cue("atc-similar-callsigns", 0, "Two aircraft check in", "Listen for the corrected registration."),
        Cue("atc-readback", 20, "Readback incomplete", "The pilot acknowledges the hold without repeating the instruction."),
        Cue("atc-light", 30, "Exercise radio silent", "On the ground. Watch the simulated tower signal.", signal="Steady red"),
    ),
    "flight-sim": (
        Cue("sim-briefing", 0, "Parked briefing", "Confirm parked for the opening check."),
        Cue("sim-engine-warning", 20, "Simulated engine fire indication", "Brief the crew and use the instructor's aircraft-specific exercise materials.", phase="airborne"),
        Cue("sim-radio-outage", 30, "Exercise radio silent", "Back on the ground. Watch the simulated tower signal.", phase="ground", signal="Steady red"),
        Cue("sim-telemetry", 25, "Training display stopped updating", "Compare the fictional last report with the independent observation."),
    ),
    "cyber-defense": (
        Cue("cyber-callsign", 0, "Conflicting tower message", "A fictional voice transcript conflicts with the briefing."),
        Cue("cyber-position", 25, "Position reports disagree", "Compare the exercise dashboard with the independent observation."),
        Cue("cyber-disruption", 30, "Training feed paused", "The fictional dashboard is showing its last known sample."),
        Cue("cyber-recovery", 35, "Recovery report arrived", "Verify the fictional recovery report against independent evidence."),
    ),
    "cyber-resilience": (
        Cue("resilience-recognize", 0, "Conflicting strip overlay", "Compare the fictional digital strip overlay against the independent paper strip and voice log."),
        Cue("resilience-escalate", 25, "Persistent display discrepancy", "Escalate the unverified display state to the designated technical training role while maintaining manual control."),
        Cue("resilience-diagnose", 30, "Relay sequence mismatch", "Review the fictional diagnostic sequence and checksum card before trusting feed updates."),
        Cue("resilience-recover", 35, "Dual-role recovery check", "Confirm independent paper log and restored synthetic feed match before leaving manual fallback."),
    ),
}


class ScenarioRun:
    """One shared timeline per station, isolated from cockpit controls and RF."""

    def __init__(self, exercise, simulator, *, clock=time.monotonic, log=None):
        self.exercise = exercise
        self.simulator = simulator
        self.cues = PACKS[exercise]
        self.clock = clock
        self.log = log
        self.lock = threading.RLock()
        self._worker = None
        self._shutdown = threading.Event()
        self._reset()

    def _reset(self):
        self.status = "ready"
        self.source = "rehearsal"
        self.run_id = ""
        self.released = []
        self.elapsed = 0.0
        self.since_cue = 0.0
        self.last_tick = None
        self.waiting = ""

    def command(self, action, source="rehearsal"):
        with self.lock:
            self.tick()
            if action == "start" and self.status == "ready":
                if source not in ("rehearsal", "simulator"):
                    raise ValueError("Choose rehearsal or simulator.")
                if source == "simulator":
                    if self.exercise != "flight-sim":
                        raise ValueError("Simulator timing is available for the flight exercise.")
                    if getattr(self.simulator, "source", "") == SOURCE_NONE:
                        raise ValueError("No simulator is connected. Choose Timed rehearsal.")
                    if self._on_ground() is not True:
                        raise ValueError("Start when fresh simulator telemetry reports parked or on the ground.")
                self.source = source
                self.run_id = secrets.token_hex(8)
                self.status = "running"
                self.last_tick = self.clock()
                self.tick()
            elif action == "pause" and self.status == "running":
                self.status = "paused"
            elif action == "resume" and self.status == "paused":
                self.status = "running"
                self.last_tick = None
            elif action == "stop" and self.status in ("running", "paused", "complete"):
                self.status = "stopped"
            elif action == "reset" and self.status in ("ready", "stopped", "complete"):
                self._reset()
            else:
                raise ValueError(f"That action is unavailable while the exercise is {self.status}.")
            return self.snapshot()

    def _on_ground(self):
        return self.simulator.fresh_on_ground()

    def _telemetry(self):
        health = getattr(self.simulator, "health", None)
        return health()["label"] if self.source == "simulator" and health else ""

    def tick(self):
        with self.lock:
            if self.status != "running":
                return
            now = self.clock()
            on_ground = self._on_ground() if self.source == "simulator" else None
            if self.source == "simulator" and on_ground is None:
                self.waiting = "Waiting for fresh simulator telemetry"
                self.last_tick = None
                return
            step = max(0.0, now - self.last_tick) if self.last_tick is not None else 0.0
            self.last_tick = now
            self.elapsed += step
            self.since_cue += step
            cue = self.cues[len(self.released)]
            self.waiting = ""
            if self.since_cue < cue.after:
                return
            if self.source == "simulator":
                if cue.phase == "ground" and not on_ground:
                    self.waiting = "Waiting for the simulated aircraft to be on the ground"
                    return
                if cue.phase == "airborne" and on_ground:
                    self.waiting = "Waiting for the simulated aircraft to be airborne"
                    return
            self.released.append(cue)
            if self.log:
                self.log("scenario_cue", f"{self.run_id} {int(self.elapsed)}s {cue.challenge}")
            self.since_cue = 0.0
            if len(self.released) == len(self.cues):
                self.status = "complete"

    def access(self):
        with self.lock:
            self.tick()
            ids = frozenset(cue.challenge for cue in self.released)
            return self.run_id, ids, self.status in ("running", "complete")

    def snapshot(self):
        with self.lock:
            self.tick()
            return {
                "status": self.status, "source": self.source, "run_id": self.run_id,
                "elapsed": int(self.elapsed), "waiting": self.waiting,
                "telemetry": self._telemetry(),
                "total_cues": len(self.cues),
                "cues": [
                    {"title": cue.title, "message": cue.message, "signal": cue.signal}
                    for cue in self.released
                ],
            }

    def radio_unavailable(self):
        with self.lock:
            self.tick()
            return self.status in ("running", "paused", "complete") and any(
                cue.signal for cue in self.released
            )

    def _run(self):
        while not self._shutdown.wait(0.25):
            self.tick()

    def start_worker(self):
        if self._worker is None:
            self._shutdown.clear()
            self._worker = threading.Thread(target=self._run, name="exercise-cues", daemon=True)
            self._worker.start()

    def stop_worker(self):
        self._shutdown.set()
        if self._worker is not None:
            self._worker.join()
            self._worker = None
