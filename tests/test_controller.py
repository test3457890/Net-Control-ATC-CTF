"""Controller tests.

The controller normally runs its own thread. These tests drive _tick() by hand
instead, because a test that sleeps waiting for a background thread is a test
that fails on a loaded machine for no reason. The thread itself gets one test,
which only checks that it starts and stops.
"""

from __future__ import annotations

import time

from netcontrol import config as configmod
from netcontrol.net import messages as msg
from netcontrol.net.controller import NetController
from netcontrol.radio.transmitter import build_transmitter


class FakeClock:
    def __init__(self, start: float = 5000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def make_controller(station_dict, tmp_path, **overrides):
    for section, values in overrides.items():
        # "mode" is a top level string, not a section of settings.
        if isinstance(values, dict):
            station_dict.setdefault(section, {}).update(values)
        else:
            station_dict[section] = values
    station_dict["data_dir"] = str(tmp_path / "var")
    cfg = configmod.from_dict(station_dict)
    clock = FakeClock()
    tx = build_transmitter(cfg, realtime=False, clock=clock)
    # One clock for the whole station, so advancing it moves the queue, the
    # duty cycle window, and the identification timer together.
    tx.interlock.clock = clock
    tx.identifier.clock = clock
    tx.identifier.last_id_at = clock()
    controller = NetController(cfg, tx, store=None, clock=clock)
    controller.poll_interval = 0.01
    return cfg, controller, clock


# ------------------------------------------------------------------- queueing


def test_a_message_is_queued_and_then_sent(station_dict, tmp_path):
    _, controller, _ = make_controller(
        station_dict, tmp_path,
        station={"service": "gmrs", "callsign": "WRAB123", "operator": "A Person",
                 "channel": "GMRS20", "certified_radio": True},
        transmit={"enabled": True, "require_arming": False},
        ptt={"backend": "vox"},
    )
    assert controller.announce(msg.operator("First message")) is True
    assert controller.queue_depth() == 1
    controller._tick()
    assert controller.queue_depth() == 0
    assert controller.recent[-1].sent is True
    controller.tx.close()


def test_the_queue_has_a_ceiling(station_dict, tmp_path):
    _, controller, _ = make_controller(
        station_dict, tmp_path, transmit={"max_queue_depth": 3}
    )
    accepted = [controller.announce(msg.operator(f"message {i}")) for i in range(5)]
    assert accepted == [True, True, True, False, False]
    assert controller.dropped == 2
    controller.tx.close()


def test_higher_priority_traffic_goes_first(station_dict, tmp_path):
    _, controller, _ = make_controller(station_dict, tmp_path)
    controller.announce(msg.standings([("Team One", 100)]))          # routine
    controller.announce(msg.solved("Team Three", "Signal Report", 100))  # result
    controller.announce(msg.net_open("Event", "KD7XYZ"))             # control
    order = []
    for _ in range(3):
        controller._tick()
        order.append(controller.recent[-1].kind)
    assert order == ["net_open", "solved", "standings"]
    controller.tx.close()


def test_equal_priority_traffic_stays_in_order(station_dict, tmp_path):
    _, controller, _ = make_controller(station_dict, tmp_path)
    controller.announce_all([msg.operator("zulu"), msg.operator("alpha")])
    order = []
    for _ in range(2):
        controller._tick()
        order.append(controller.recent[-1].text)
    assert order == ["zulu", "alpha"]
    controller.tx.close()


def test_closing_the_net_is_said_last(station_dict, tmp_path):
    # Closing has the lowest priority on purpose. Announcing that the net is
    # over and then reading three more results would be worse than a short wait.
    _, controller, _ = make_controller(station_dict, tmp_path)
    controller.announce(msg.net_close("Event", "KD7XYZ"))
    controller.announce(msg.solved("Team Three", "Signal Report", 100))
    controller.announce(msg.standings([("Team Three", 100)]))
    order = []
    for _ in range(3):
        controller._tick()
        order.append(controller.recent[-1].kind)
    assert order == ["solved", "standings", "net_close"]
    controller.tx.close()


def test_clearing_the_queue_drops_everything_waiting(station_dict, tmp_path):
    _, controller, _ = make_controller(station_dict, tmp_path)
    controller.announce_all([msg.operator("one"), msg.operator("two")])
    assert controller.clear_queue() == 2
    assert controller.queue_depth() == 0
    controller.tx.close()


def test_announce_all_reports_how_many_were_accepted(station_dict, tmp_path):
    _, controller, _ = make_controller(
        station_dict, tmp_path, transmit={"max_queue_depth": 2}
    )
    assert controller.announce_all([msg.operator(str(i)) for i in range(4)]) == 2
    controller.tx.close()


def test_an_empty_queue_is_not_an_error(station_dict, tmp_path):
    _, controller, _ = make_controller(station_dict, tmp_path)
    controller._tick()
    assert controller.recent == []
    controller.tx.close()


# ---------------------------------------------------------- refusals and retries


def test_a_timing_refusal_is_retried_later(station_dict, tmp_path):
    _, controller, clock = make_controller(
        station_dict, tmp_path,
        station={"service": "gmrs", "callsign": "WRAB123", "operator": "A Person",
                 "channel": "GMRS20", "certified_radio": True},
        transmit={"enabled": True, "require_arming": False, "min_gap_s": 30.0},
        ptt={"backend": "vox"},
    )
    controller.announce(msg.operator("first"))
    controller.announce(msg.operator("second"))
    controller._tick()
    controller._tick()

    assert controller.recent[-1].refused_reason == "too_soon"
    assert len(controller._deferred) == 1
    assert controller.dropped == 0

    clock.advance(60)
    controller._requeue_ready()
    controller._tick()
    assert controller.recent[-1].sent is True
    controller.tx.close()


def test_a_content_refusal_is_dropped_not_retried(station_dict, tmp_path):
    _, controller, _ = make_controller(
        station_dict, tmp_path,
        station={"service": "gmrs", "callsign": "WRAB123", "operator": "A Person",
                 "channel": "GMRS20", "certified_radio": True},
        transmit={"enabled": True, "require_arming": False},
        ptt={"backend": "vox"},
    )
    controller.announce(msg.operator("the answer is flag{never_on_the_air}"))
    controller._tick()
    assert controller.recent[-1].refused_reason == "content_policy"
    assert controller._deferred == []
    assert controller.dropped == 1
    controller.tx.close()


def test_a_message_is_given_up_on_after_repeated_refusals(station_dict, tmp_path):
    _, controller, clock = make_controller(
        station_dict, tmp_path,
        station={"service": "gmrs", "callsign": "WRAB123", "operator": "A Person",
                 "channel": "GMRS20", "certified_radio": True},
        transmit={"enabled": True, "require_arming": True},
        ptt={"backend": "vox"},
    )
    controller.hold(True)
    controller.arm()
    controller.announce(msg.operator("held forever"))
    for _ in range(8):
        controller._tick()
        clock.advance(30)
        controller._requeue_ready()
    assert controller.dropped == 1
    assert controller.queue_depth() == 0
    controller.tx.close()


# ----------------------------------------------------------- operator controls


def test_arming_and_disarming_reach_the_interlock(station_dict, tmp_path):
    _, controller, _ = make_controller(station_dict, tmp_path)
    controller.arm()
    assert controller.tx.interlock.armed is True
    controller.disarm()
    assert controller.tx.interlock.armed is False
    controller.tx.close()


def test_the_emergency_stop_clears_the_queue_and_latches(station_dict, tmp_path):
    _, controller, _ = make_controller(station_dict, tmp_path)
    controller.arm()
    controller.announce_all([msg.operator("one"), msg.operator("two")])
    controller.emergency_stop("smoke")
    assert controller.queue_depth() == 0
    assert controller.tx.interlock.stopped is True
    assert controller.tx.interlock.armed is False
    controller.tx.close()


def test_hold_stops_traffic_and_releasing_resumes_it(station_dict, tmp_path):
    _, controller, clock = make_controller(
        station_dict, tmp_path,
        station={"service": "gmrs", "callsign": "WRAB123", "operator": "A Person",
                 "channel": "GMRS20", "certified_radio": True},
        transmit={"enabled": True, "require_arming": False},
        ptt={"backend": "vox"},
    )
    controller.hold(True)
    controller.announce(msg.operator("waiting for the hold to lift"))
    controller._tick()
    assert controller.recent[-1].refused_reason == "held"

    controller.hold(False)
    clock.advance(10)
    controller._requeue_ready()
    controller._tick()
    assert controller.recent[-1].sent is True
    controller.tx.close()


def test_opening_and_closing_the_net_queues_the_announcements(station_dict, tmp_path):
    _, controller, _ = make_controller(station_dict, tmp_path)
    controller.open_net()
    assert controller.net_open is True
    controller.close_net()
    assert controller.net_open is False
    assert controller.queue_depth() == 2
    controller.tx.close()


# ---------------------------------------------------------------- identification


def test_the_controller_identifies_when_the_clock_runs_out(station_dict, tmp_path):
    _, controller, _ = make_controller(
        station_dict, tmp_path,
        station={"service": "gmrs", "callsign": "WRAB123", "operator": "A Person",
                 "channel": "GMRS20", "certified_radio": True},
        transmit={"enabled": True, "require_arming": False},
        ptt={"backend": "vox"},
        ident={"interval_s": 60},
    )
    controller.announce(msg.operator("opening traffic"))
    controller._tick()
    assert controller.recent[-1].sent is True

    # Push the identification clock past due with nothing left in the queue.
    controller.tx.identifier.last_id_at = controller.tx.identifier.clock() - 120
    controller.tx.identifier.transmitted_since_id = True

    controller._tick()
    assert controller.recent[-1].kind == "identification"
    assert controller.recent[-1].identified is True
    controller.tx.close()


def test_pending_traffic_takes_priority_over_a_standalone_identification(
    station_dict, tmp_path
):
    _, controller, _ = make_controller(
        station_dict, tmp_path,
        station={"service": "gmrs", "callsign": "WRAB123", "operator": "A Person",
                 "channel": "GMRS20", "certified_radio": True},
        transmit={"enabled": True, "require_arming": False},
        ptt={"backend": "vox"},
        ident={"interval_s": 60},
    )
    controller.tx.identifier.last_id_at = controller.tx.identifier.clock() - 120
    controller.tx.identifier.transmitted_since_id = True
    controller.announce(msg.operator("real traffic first"))
    controller._tick()
    assert controller.recent[-1].kind == "operator"
    controller.tx.close()


def test_a_station_with_no_call_sign_never_owes_an_identification(station_dict, tmp_path):
    station_dict["station"]["callsign"] = ""
    _, controller, _ = make_controller(station_dict, tmp_path)
    controller.announce(msg.operator("unlicensed simulation"))
    controller._tick()
    assert controller.recent[-1].identified is False
    assert controller._identification_due() is False
    controller.tx.close()


# --------------------------------------------------------------- thread and state


def test_the_worker_thread_starts_and_stops(station_dict, tmp_path):
    _, controller, _ = make_controller(
        station_dict, tmp_path,
        station={"service": "gmrs", "callsign": "WRAB123", "operator": "A Person",
                 "channel": "GMRS20", "certified_radio": True},
        transmit={"enabled": True, "require_arming": False},
        ptt={"backend": "vox"},
    )
    controller.start()
    assert controller.running is True
    controller.announce(msg.operator("thread check"))
    deadline = time.monotonic() + 5
    while controller.queue_depth() and time.monotonic() < deadline:
        time.sleep(0.02)
    time.sleep(0.2)
    controller.stop()
    assert controller.running is False
    assert any(r.sent for r in controller.recent)
    controller.tx.close()


def test_starting_twice_does_not_make_a_second_thread(station_dict, tmp_path):
    _, controller, _ = make_controller(station_dict, tmp_path)
    controller.start()
    first = controller._thread
    controller.start()
    assert controller._thread is first
    controller.stop()
    controller.tx.close()


def test_status_reports_everything_the_console_draws(station_dict, tmp_path):
    _, controller, _ = make_controller(station_dict, tmp_path)
    controller.announce(msg.operator("status check"))
    controller._tick()
    status = controller.status()
    for key in ("keyed", "queue_depth", "interlock", "identification", "recent", "dropped"):
        assert key in status
    assert status["recent"][0]["text"] == "status check"
    controller.tx.close()


def test_records_are_written_to_the_store_when_one_is_attached(
    station_dict, tmp_path, store
):
    _, controller, _ = make_controller(station_dict, tmp_path)
    controller.store = store
    controller.announce(msg.operator("logged to the store"))
    controller._tick()
    assert store.transmissions(limit=5)[0]["text"] == "logged to the store"
    controller.tx.close()


def test_the_recent_list_does_not_grow_without_limit(station_dict, tmp_path):
    _, controller, _ = make_controller(station_dict, tmp_path)
    controller.recent_limit = 5
    for i in range(20):
        controller.announce(msg.operator(f"message {i}"))
        controller._tick()
    assert len(controller.recent) == 5
    controller.tx.close()
