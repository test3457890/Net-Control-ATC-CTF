"""Reading the simulator.

TRC Simulators do not publish an API for the TRC3000. Their product pages say the
fixed base simulators run **X-Plane 11 Pro or Prepar3D**, and the TRC hardware
appears to the computer as USB HID controllers driving that software. So the
integration point is not "the TRC3000", it is whichever flight simulator the
cabinet is running.

That gives three adapters:

    XPlaneUDP    X-Plane's documented UDP interface. Works over the network, so
                 the station does not have to be the simulator machine.
    SimConnect   Prepar3D and Microsoft Flight Simulator. Windows only, needs the
                 SimConnect SDK and the Python bindings.
    Replay       A scripted, synthetic series of states. No simulator needed,
                 which is what makes the ATC logic testable and lets a team
                 rehearse linked cue timing. Always reported as synthetic.

Confirm which software your cabinet runs before configuring this. See
docs/SIMULATOR.md.

Nothing here can control the simulator. Every adapter is read only, deliberately:
an ATC component that could reposition an aircraft mid-flight is a much larger
safety question than one that can only watch.
"""

from __future__ import annotations

import socket
import struct
import threading
import time
from dataclasses import dataclass, field, replace

DISCONNECTED = "disconnected"
CONNECTED = "connected"
STALE = "stale"
#: The adapter is listening and has never received a sample.
WAITING = "waiting"
ERROR = "error"

#: Where the samples come from. Every screen that shows aircraft state shows
#: this too, so a rehearsal cannot be mistaken for a cabinet connection.
SOURCE_NONE = "none"
SOURCE_SYNTHETIC = "synthetic"
SOURCE_SIMULATOR = "simulator"

_SOURCE_LABELS = {
    (SOURCE_SYNTHETIC, CONNECTED): "SYNTHETIC REPLAY. Scripted data, no simulator",
    (SOURCE_SYNTHETIC, STALE): "SYNTHETIC REPLAY, stale. The scripted feed has stopped",
    (SOURCE_SYNTHETIC, WAITING): "SYNTHETIC REPLAY, waiting for the first scripted sample",
    (SOURCE_SIMULATOR, CONNECTED): "Simulator connected",
    (SOURCE_SIMULATOR, STALE): "Simulator data stale. Showing no current aircraft state",
    (SOURCE_SIMULATOR, WAITING): "Waiting for simulator. No data received yet",
}


def source_label(source: str, status: str) -> str:
    """One sentence saying what the aircraft data is, or why there is none."""
    if status == ERROR:
        return "Simulator adapter error"
    return _SOURCE_LABELS.get((source, status), "No simulator connected")


@dataclass
class AircraftState:
    """What the ATC component is allowed to know about the aircraft."""

    latitude: float = 0.0
    longitude: float = 0.0
    altitude_ft: float = 0.0
    heading_deg: float = 0.0
    groundspeed_kt: float = 0.0
    vertical_speed_fpm: float = 0.0
    on_ground: bool = True
    at: float = field(default_factory=time.monotonic)

    def age_s(self, now: float | None = None) -> float:
        return (now if now is not None else time.monotonic()) - self.at

    def as_dict(self) -> dict:
        return {
            "latitude": round(self.latitude, 5),
            "longitude": round(self.longitude, 5),
            "altitude_ft": round(self.altitude_ft),
            "heading_deg": round(self.heading_deg),
            "groundspeed_kt": round(self.groundspeed_kt),
            "vertical_speed_fpm": round(self.vertical_speed_fpm),
            "on_ground": bool(self.on_ground),
            "age_s": round(self.age_s(), 1),
        }

    def phase(self) -> str:
        """A coarse flight phase, which is all the ATC logic needs."""
        if self.on_ground:
            return "taxi" if self.groundspeed_kt > 3 else "parked"
        if self.vertical_speed_fpm > 300:
            return "climb"
        if self.vertical_speed_fpm < -300:
            return "descent"
        return "cruise"


class SimAdapter:
    """Base class. Read only, always."""

    name = "base"
    source = SOURCE_SIMULATOR

    def __init__(self, stale_after_s: float = 5.0) -> None:
        self.stale_after_s = stale_after_s
        self.state = AircraftState()
        self.status = DISCONNECTED
        self.last_error = ""
        self.updates = 0

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def poll(self) -> AircraftState:  # pragma: no cover - abstract
        raise NotImplementedError

    def current(self) -> AircraftState:
        return self.state

    def fresh_on_ground(self) -> bool | None:
        if self.status != CONNECTED or not self.updates or self.state.age_s() > self.stale_after_s:
            return None
        return self.state.on_ground

    def health(self) -> dict:
        age = self.state.age_s()
        status = self.status
        if status == CONNECTED and not self.updates:
            # An open socket is not a simulator. Nothing has arrived yet.
            status = WAITING
        elif status == CONNECTED and age > self.stale_after_s:
            status = STALE
        return {
            "adapter": self.name,
            "source": self.source,
            "label": source_label(self.source, status),
            "status": status,
            "updates": self.updates,
            "age_s": round(age, 1),
            "error": self.last_error,
            "state": self.state.as_dict(),
        }


class NullSim(SimAdapter):
    """No simulator. Reports disconnected honestly rather than faking a state."""

    name = "null"
    source = SOURCE_NONE

    def poll(self) -> AircraftState:
        return self.state


#: One entry per leg of the built-in fictional circuit: seconds, on the ground,
#: and the altitude, heading, groundspeed and vertical speed at its end.
_CIRCUIT = (
    (25, True, 0, 270, 0, 0),
    (10, True, 0, 270, 12, 0),
    (15, False, 1000, 270, 80, 700),
    (20, False, 1500, 90, 105, 0),
    (15, False, 200, 270, 75, -650),
    (10, True, 0, 270, 10, 0),
)

REPLAY_SCENARIOS = ("circuit", "dropout")


def synthetic_circuit(dropout: bool = False) -> list[AircraftState | None]:
    """A fictional parked, airborne, landed loop at one sample a second.

    With dropout, the feed goes silent for fifteen seconds in the cruise. None
    means nothing arrived that second, so the adapter goes stale by itself in
    the same way a lost connection would.
    """
    samples: list[AircraftState | None] = []
    altitude = 0.0
    for seconds, on_ground, end_altitude, heading, speed, climb in _CIRCUIT:
        start = altitude
        for step in range(1, seconds + 1):
            altitude = start + (end_altitude - start) * step / seconds
            samples.append(AircraftState(
                altitude_ft=altitude, heading_deg=heading, groundspeed_kt=speed,
                vertical_speed_fpm=climb, on_ground=on_ground,
            ))
        if dropout and climb == 0 and not on_ground:
            samples.extend([None] * 15)
    return samples


class ReplaySim(SimAdapter):
    """A scripted series of states, for testing without a simulator."""

    name = "replay"
    source = SOURCE_SYNTHETIC

    def __init__(self, states: list[AircraftState | None] | None = None, loop: bool = False,
                 stale_after_s: float = 5.0, interval_s: float = 1.0) -> None:
        super().__init__(stale_after_s)
        self.states = list(states or [])
        self.loop = loop
        self.interval_s = interval_s
        self.index = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.status = CONNECTED if self.states else DISCONNECTED

    def poll(self) -> AircraftState:
        if not self.states:
            self.status = DISCONNECTED
            return self.state
        if self.index >= len(self.states):
            if not self.loop:
                return self.state
            self.index = 0
        sample = self.states[self.index]
        self.index += 1
        if sample is None:
            return self.state
        self.state = replace(sample, at=time.monotonic())
        self.updates += 1
        self.status = CONNECTED
        return self.state

    def start(self) -> None:
        if not self.states or self._thread is not None:
            return
        self._stop.clear()
        self.poll()
        self._thread = threading.Thread(target=self._run, name="netcontrol-replay", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.wait(self.interval_s):
            self.poll()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        self.status = DISCONNECTED


# ---------------------------------------------------------------- X-Plane

#: Datarefs, with more than one candidate per field.
#:
#: X-Plane 11 and X-Plane 12 share the RREF protocol and almost all of these
#: names, but a few moved. Rather than asking the operator which version they
#: have, the station subscribes to every candidate for a field. X-Plane simply
#: does not send values for a dataref it does not recognise, so the unused ones
#: cost one subscription packet each and nothing after that. Whichever resolves
#: is the one that arrives.
#:
#: Verified against the X-Plane 11 and 12 dataref lists. If a future version
#: moves one again, add the new name to the front of its tuple.
XPLANE_DATAREFS: dict[str, tuple[str, ...]] = {
    "latitude": ("sim/flightmodel/position/latitude",),
    "longitude": ("sim/flightmodel/position/longitude",),
    "altitude_ft": (
        "sim/cockpit2/gauges/indicators/altitude_ft_pilot",  # 11 and 12
        "sim/flightmodel/misc/h_ind",                        # older, still present
    ),
    "heading_deg": (
        "sim/cockpit2/gauges/indicators/heading_electric_deg_mag_pilot",
        "sim/flightmodel/position/mag_psi",
    ),
    "groundspeed_kt": (
        "sim/flightmodel/position/groundspeed",  # metres per second
    ),
    "vertical_speed_fpm": (
        "sim/cockpit2/gauges/indicators/vvi_fpm_pilot",
        "sim/flightmodel/position/vh_ind_fpm",
    ),
    "on_ground": (
        "sim/flightmodel/failures/onground_any",
    ),
}

#: Fields that arrive in metres per second and have to be converted to knots.
_METRES_PER_SECOND = {"groundspeed_kt"}
MPS_TO_KNOTS = 1.94384

#: X-Plane versions this has been written against. Both use the same protocol.
SUPPORTED_XPLANE = ("11", "12")


class XPlaneUDP(SimAdapter):
    """X-Plane 11 and 12, over its UDP interface.

    Sends one RREF subscription per dataref and then reads the values X-Plane
    pushes back. The socket is bound locally, so X-Plane may be on another
    machine on the same network.

    In X-Plane: Settings, Data Output, and make sure the network is enabled.
    See docs/SIMULATOR.md.
    """

    name = "xplane"

    def __init__(self, host: str = "127.0.0.1", port: int = 49000,
                 listen_port: int = 49010, rate_hz: int = 4,
                 stale_after_s: float = 5.0) -> None:
        super().__init__(stale_after_s)
        self.host = host
        self.port = port
        self.listen_port = listen_port
        self.rate_hz = max(1, min(30, rate_hz))
        self._socket: socket.socket | None = None
        self._index_to_field: dict[int, str] = {}
        self._subscribed: dict[int, str] = {}
        self.subscriptions = 0
        #: Which dataref actually answered for each field, so the operator can
        #: see what the simulator resolved rather than guessing.
        self.resolved: dict[str, str] = {}
        self._ground_sample: tuple[float, bool] | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def fresh_on_ground(self) -> bool | None:
        sample = self._ground_sample
        if self.status != CONNECTED or sample is None or time.monotonic() - sample[0] > self.stale_after_s:
            return None
        return sample[1]

    def start(self) -> None:
        self._ground_sample = None
        try:
            self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self._socket.settimeout(1.0)
            self._socket.bind(("", self.listen_port))
            self._subscribe()
            self.status = CONNECTED
            self.last_error = ""
        except OSError as exc:
            self.status = ERROR
            self.last_error = f"Could not open the X-Plane socket: {exc}"
            return

        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="netcontrol-sim", daemon=True)
        self._thread.start()

    def _subscribe(self) -> None:
        """Subscribe to every candidate dataref for every field.

        X-Plane ignores a dataref it does not know, so subscribing to both the
        X-Plane 12 name and the older name means the same station configuration
        works against either version with nothing to choose.
        """
        assert self._socket is not None
        index = 0
        for field_name, candidates in XPLANE_DATAREFS.items():
            for dataref in candidates:
                self._index_to_field[index] = field_name
                # RREF: 4 byte header, null, frequency, index, 400 byte name.
                message = struct.pack(
                    "<5sii400s", b"RREF\x00", self.rate_hz, index,
                    dataref.encode("utf-8"),
                )
                self._socket.sendto(message, (self.host, self.port))
                self._subscribed[index] = dataref
                index += 1
        self.subscriptions = index

    def _run(self) -> None:  # pragma: no cover - needs a simulator
        subscribed_at = time.monotonic()
        while not self._stop.is_set():
            try:
                # X-Plane forgets subscriptions when it restarts, and never saw
                # them if it was started after the station. Ask again.
                now = time.monotonic()
                quiet = not self.updates or self.state.age_s(now) > self.stale_after_s
                if quiet and now - subscribed_at > self.stale_after_s:
                    subscribed_at = now
                    self._subscribe()
                self.poll()
            except OSError:
                pass
            except Exception as exc:
                self.last_error = f"{type(exc).__name__}: {exc}"

    def poll(self) -> AircraftState:
        if self._socket is None:
            return self.state
        try:
            data, _ = self._socket.recvfrom(2048)
        except (socket.timeout, ConnectionResetError):
            # Windows reports a simulator that is not listening yet as a reset.
            return self.state
        except OSError as exc:
            self.status = ERROR
            self.last_error = str(exc)
            return self.state
        self.ingest(data)
        return self.state

    def ingest(self, data: bytes) -> AircraftState:
        """Parse an RREF packet. Separated out so it is testable without X-Plane."""
        if len(data) < 5 or data[:4] != b"RREF":
            return self.state

        body = data[5:]
        updated = False
        for offset in range(0, len(body) - 7, 8):
            index, value = struct.unpack("<if", body[offset : offset + 8])
            field_name = self._index_to_field.get(index)
            if field_name is None:
                continue
            if field_name == "on_ground":
                if value not in (0.0, 1.0):
                    continue
                self.state.on_ground = value > 0.5
                self._ground_sample = (time.monotonic(), self.state.on_ground)
            elif field_name in _METRES_PER_SECOND:
                self.state.groundspeed_kt = value * MPS_TO_KNOTS
            else:
                setattr(self.state, field_name, float(value))
            self.resolved[field_name] = self._subscribed.get(index, "")
            updated = True

        if updated:
            self.state.at = time.monotonic()
            self.updates += 1
            self.status = CONNECTED
        return self.state

    def health(self) -> dict:
        base = super().health()
        base["subscriptions"] = self.subscriptions
        base["resolved_datarefs"] = dict(self.resolved)
        base["supported_versions"] = list(SUPPORTED_XPLANE)
        missing = [f for f in XPLANE_DATAREFS if f not in self.resolved]
        base["fields_not_yet_seen"] = missing
        return base

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        if self._socket is not None:
            try:
                self._socket.close()
            except OSError:
                pass
        self._socket = None
        self.status = DISCONNECTED
        self._ground_sample = None


class _XPlaneHealthMixin:  # pragma: no cover - documentation of intent
    pass


class SimConnectSim(SimAdapter):  # pragma: no cover - Windows and an SDK
    """Prepar3D and Microsoft Flight Simulator, through SimConnect.

    Windows only, and needs `pip install SimConnect` plus the simulator running
    on the same machine. Read only: only simulation variables are requested, and
    no event is ever transmitted.
    """

    name = "simconnect"

    def __init__(self, stale_after_s: float = 5.0) -> None:
        super().__init__(stale_after_s)
        self._sm = None
        self._aq = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        try:
            from SimConnect import AircraftRequests, SimConnect
        except Exception as exc:
            self.status = ERROR
            self.last_error = (
                "The SimConnect package is not installed. On Windows: "
                f"pip install SimConnect. ({exc})"
            )
            return
        try:
            self._sm = SimConnect()
            self._aq = AircraftRequests(self._sm, _time=200)
            self.status = CONNECTED
            self.updates = 0
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="netcontrol-sim", daemon=True)
            self._thread.start()
        except Exception as exc:
            self.status = ERROR
            self.last_error = f"Could not reach the simulator: {exc}"

    def _run(self):
        while not self._stop.wait(0.25):
            self.poll()

    def poll(self) -> AircraftState:
        if self._aq is None:
            return self.state
        try:
            get = self._aq.get
            self.state.latitude = float(get("PLANE_LATITUDE") or 0.0)
            self.state.longitude = float(get("PLANE_LONGITUDE") or 0.0)
            self.state.altitude_ft = float(get("INDICATED_ALTITUDE") or 0.0)
            self.state.heading_deg = float(get("PLANE_HEADING_DEGREES_MAGNETIC") or 0.0) * 57.2958
            self.state.groundspeed_kt = float(get("GROUND_VELOCITY") or 0.0)
            self.state.vertical_speed_fpm = float(get("VERTICAL_SPEED") or 0.0)
            on_ground = get("SIM_ON_GROUND")
            if on_ground not in (0, 1):
                raise ValueError("Simulator did not provide a valid ground state.")
            self.state.on_ground = bool(on_ground)
            self.state.at = time.monotonic()
            self.updates += 1
            self.status = CONNECTED
        except Exception as exc:
            self.status = ERROR
            self.last_error = f"{type(exc).__name__}: {exc}"
        return self.state

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1.0)
            self._thread = None
        try:
            if self._sm is not None:
                self._sm.exit()
        except Exception:
            pass
        self._sm = None
        self._aq = None
        self.status = DISCONNECTED


ADAPTERS = {
    "null": NullSim,
    "replay": ReplaySim,
    "xplane": XPlaneUDP,
    "simconnect": SimConnectSim,
}


def build_adapter(cfg) -> SimAdapter:
    backend = cfg.simulator.backend
    if backend == "null":
        return NullSim(stale_after_s=cfg.simulator.stale_after_s)
    if backend == "replay":
        return ReplaySim(
            synthetic_circuit(dropout=cfg.simulator.replay_scenario == "dropout"),
            loop=True, stale_after_s=cfg.simulator.stale_after_s,
        )
    if backend == "xplane":
        return XPlaneUDP(
            host=cfg.simulator.host,
            port=cfg.simulator.port,
            listen_port=cfg.simulator.listen_port,
            rate_hz=cfg.simulator.rate_hz,
            stale_after_s=cfg.simulator.stale_after_s,
        )
    if backend == "simconnect":
        return SimConnectSim(stale_after_s=cfg.simulator.stale_after_s)
    raise ValueError(
        f"Unknown simulator backend '{backend}'. Choose one of: "
        + ", ".join(ADAPTERS)
    )
