"""Assembling the object graph.

One place that knows how the pieces fit together, so the command line, the web
server, and the tests all build the same station.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from . import atc as atc_mod
from . import flightplan as fp
from .scenario import ScenarioRun
from . import simulator as sim_mod
from .ai import Generator, build_generator
from .config import Config
from .ctf import challenges as challenges_mod
from .ctf.challenges import ChallengeSet
from .ctf.scoring import Scoreboard
from .ctf.store import Store
from .net.controller import NetController
from .net.listener import Listener, ListenerConfig
from .radio.audio import build_source
from .radio.transmitter import Transmitter, build_transmitter
from .speech import stt


@dataclass
class Station:
    cfg: Config
    challenges: ChallengeSet
    store: Store
    scoreboard: Scoreboard
    transmitter: Transmitter
    controller: NetController
    generator: Generator
    plans: fp.FlightPlanStore
    atc: atc_mod.Controller
    simulator: sim_mod.SimAdapter
    listener: Listener | None = None
    scenario: ScenarioRun | None = None

    def start(self) -> None:
        """Bring up every component, and let each one fail on its own.

        A simulator that will not connect must not stop the net from running,
        and a receive path that cannot open a sound card must not stop
        transmissions going out. Each start is separate and each failure is
        recorded rather than raised.
        """
        self.controller.start()

        try:
            self.simulator.start()
        except Exception as exc:
            self.store.log("simulator_start_failed", f"{type(exc).__name__}: {exc}")
        if self.scenario is not None:
            self.scenario.start_worker()

        if self.listener is not None:
            try:
                self.listener.start()
            except Exception as exc:
                self.store.log("listener_start_failed", f"{type(exc).__name__}: {exc}")

    def stop(self) -> None:
        if self.scenario is not None:
            self.scenario.stop_worker()
        if self.listener is not None:
            try:
                self.listener.stop()
            except Exception:
                pass
        try:
            self.simulator.stop()
        except Exception:
            pass
        self.controller.stop()

    def close(self) -> None:
        self.stop()
        self.transmitter.close()
        self.store.close()

    def health(self) -> dict:
        """One place the console can ask how every component is doing."""
        return {
            "controller": {"running": self.controller.running,
                           "queue": self.controller.queue_depth()},
            "simulator": self.simulator.health(),
            "atc": self.atc.status(),
            "listener": self.listener.status() if self.listener else
                        {"running": False, "reason": "not enabled"},
            "flight_plans": {
                "total": len(self.plans.all()),
                "active": sum(1 for p in self.plans.all()
                              if p.status in (fp.ACCEPTED, fp.ACTIVE)),
            },
        }


def build_station(
    cfg: Config,
    realtime: bool = True,
    in_memory: bool = False,
    clock=time.monotonic,
    challenges: ChallengeSet | None = None,
) -> Station:
    """Build everything a running event needs."""
    if challenges is None:
        challenges = challenges_mod.load(cfg.challenges_file)

    store = Store(None if in_memory else cfg.database_path)
    transmitter = build_transmitter(cfg, realtime=realtime, clock=clock)
    controller = NetController(cfg, transmitter, store=store, clock=clock)

    plans = fp.FlightPlanStore(store=store)
    atc = atc_mod.build_controller(cfg, plans=plans)

    # A simulator that cannot be built is a null one, not an exception. The net
    # has to be able to run with the simulator unplugged.
    try:
        simulator = sim_mod.build_adapter(cfg)
    except Exception as exc:
        store.log("simulator_build_failed", f"{type(exc).__name__}: {exc}")
        simulator = sim_mod.NullSim()

    scenario = ScenarioRun(cfg.exercise, simulator, clock=clock, log=store.log) if (
        cfg.exercise and cfg.timed_scenarios and not cfg.mode_spec.may_key
    ) else None
    scoreboard = Scoreboard(challenges, store, scenario=scenario)

    listener = None
    if cfg.atc.enabled and cfg.audio.input_backend != "null":
        try:
            listener = build_listener(cfg, controller, atc, simulator, store, scenario)
        except Exception as exc:
            store.log("listener_build_failed", f"{type(exc).__name__}: {exc}")

    return Station(
        cfg=cfg,
        challenges=challenges,
        store=store,
        scoreboard=scoreboard,
        transmitter=transmitter,
        controller=controller,
        generator=build_generator(cfg),
        plans=plans,
        atc=atc,
        simulator=simulator,
        listener=listener,
        scenario=scenario,
    )


def build_listener(cfg, controller, atc, simulator, store, scenario=None) -> Listener:
    """The receive path, with the ATC component wired to it.

    What arrives from the radio is transcribed, handed to the ATC controller
    along with the current aircraft state, and the reply goes back through the
    ordinary transmit queue. It is screened, capped, and identified there like
    any other message, so the ATC vocabulary check is the first of two gates and
    not the only one.
    """
    listener = Listener(
        source=build_source(cfg),
        recognizer=stt.build_recognizer(cfg.speech.stt_backend, cfg.speech.stt_model),
        controller=controller,
        generator=None,
        settings=ListenerConfig(reply=False),
    )

    def on_heard(text: str) -> None:
        if scenario and scenario.radio_unavailable():
            return
        state = simulator.current()
        context = {"runway": cfg.atc.default_runway}
        # A stale or absent feed says nothing about where the aircraft is now.
        if simulator.health()["status"] == sim_mod.CONNECTED:
            context.update({
                "phase": state.phase(),
                "altitude_ft": state.altitude_ft,
                "heading_deg": state.heading_deg,
                "groundspeed_kt": state.groundspeed_kt,
                "on_ground": state.on_ground,
            })
        reply = atc.respond(text, context)
        if reply.allowed:
            from .net import messages as msg

            controller.announce(msg.atc(reply.text))
            store.log("atc_reply", f"{reply.intent}: {reply.text[:120]}")
        else:
            store.log("atc_refused", f"{reply.reason}: {reply.detail[:160]}")

    listener.on_heard = on_heard
    return listener
