"""Interlock, identification, and keying tests.

Timing is tested with an injected clock rather than sleeps, so the suite does
not fail on a loaded machine.
"""

from __future__ import annotations

import time

import pytest

from netcontrol.errors import HardwareError
from netcontrol.radio import interlock as ilk
from netcontrol.radio.interlock import Interlock
from netcontrol.radio.ptt import NullPtt, PttController, VoxPtt, build_backend
from netcontrol.radio.station_id import BOTH, LEADING, NONE, TRAILING, StationIdentifier


class FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def clock():
    return FakeClock()


def make_interlock(clock, **kwargs):
    settings = dict(
        enabled=True,
        require_arming=True,
        max_seconds=60.0,
        min_gap_s=1.5,
        duty_window_s=600.0,
        duty_max_ratio=0.30,
        clock=clock,
    )
    settings.update(kwargs)
    return Interlock(**settings)


# ------------------------------------------------------------ master switch


def test_a_disabled_station_refuses_everything(clock):
    lock = make_interlock(clock, enabled=False)
    lock.arm()
    decision = lock.check(5.0)
    assert not decision
    assert decision.reason == ilk.NOT_ENABLED


def test_an_unarmed_station_refuses(clock):
    lock = make_interlock(clock)
    assert lock.check(5.0).reason == ilk.NOT_ARMED


def test_arming_lets_traffic_through(clock):
    lock = make_interlock(clock)
    lock.arm()
    assert lock.check(5.0)


def test_a_station_that_does_not_require_arming_starts_armed(clock):
    assert make_interlock(clock, require_arming=False).armed is True


def test_disarming_stops_traffic_again(clock):
    lock = make_interlock(clock)
    lock.arm()
    lock.disarm()
    assert lock.check(5.0).reason == ilk.NOT_ARMED


# --------------------------------------------------------- emergency stop


def test_the_emergency_stop_latches(clock):
    lock = make_interlock(clock)
    lock.arm()
    lock.emergency_stop("smoke")
    assert lock.check(1.0).reason == ilk.EMERGENCY_STOP
    assert lock.armed is False
    # Still latched a long time later. It does not time out.
    clock.advance(3600)
    assert lock.check(1.0).reason == ilk.EMERGENCY_STOP


def test_recovering_from_a_stop_takes_a_deliberate_re_arm(clock):
    lock = make_interlock(clock)
    lock.arm()
    lock.emergency_stop()
    lock.arm()
    assert lock.check(1.0)


def test_the_stop_reason_is_kept(clock):
    lock = make_interlock(clock)
    lock.emergency_stop("the antenna fell over")
    assert "antenna" in lock.status()["stop_reason"]


# ------------------------------------------------------------------- hold


def test_a_hold_refuses_but_asks_to_be_retried(clock):
    lock = make_interlock(clock)
    lock.arm()
    lock.hold(True)
    decision = lock.check(5.0)
    assert decision.reason == ilk.HELD
    assert decision.retry_after_s > 0
    assert ilk.HELD in ilk.RETRYABLE


def test_releasing_a_hold_resumes(clock):
    lock = make_interlock(clock)
    lock.arm()
    lock.hold(True)
    lock.hold(False)
    assert lock.check(5.0)


# ------------------------------------------------------------ length ceiling


def test_a_transmission_over_the_ceiling_is_refused(clock):
    lock = make_interlock(clock, max_seconds=30.0)
    lock.arm()
    decision = lock.check(31.0)
    assert decision.reason == ilk.TOO_LONG
    assert ilk.TOO_LONG in ilk.TERMINAL


def test_exactly_the_ceiling_is_allowed(clock):
    lock = make_interlock(clock, max_seconds=30.0)
    lock.arm()
    assert lock.check(30.0)


# -------------------------------------------------------------- minimum gap


def test_a_second_transmission_too_soon_is_refused(clock):
    lock = make_interlock(clock, min_gap_s=2.0)
    lock.arm()
    lock.record(3.0)
    decision = lock.check(3.0)
    assert decision.reason == ilk.TOO_SOON
    assert decision.retry_after_s == pytest.approx(2.0, abs=0.01)


def test_waiting_out_the_gap_works(clock):
    lock = make_interlock(clock, min_gap_s=2.0)
    lock.arm()
    lock.record(3.0)
    clock.advance(2.5)
    assert lock.check(3.0)


def test_the_first_transmission_has_no_gap_to_wait_for(clock):
    lock = make_interlock(clock, min_gap_s=10.0)
    lock.arm()
    assert lock.check(3.0)


# -------------------------------------------------------------- duty cycle


def test_the_duty_cycle_limit_bites(clock):
    lock = make_interlock(clock, min_gap_s=0.0, duty_window_s=100.0, duty_max_ratio=0.3)
    lock.arm()
    for _ in range(3):
        lock.record(10.0)
        clock.advance(1.0)
    decision = lock.check(5.0)
    assert decision.reason == ilk.DUTY_CYCLE
    assert ilk.DUTY_CYCLE in ilk.RETRYABLE


def test_old_emissions_fall_out_of_the_window(clock):
    lock = make_interlock(clock, min_gap_s=0.0, duty_window_s=100.0, duty_max_ratio=0.3)
    lock.arm()
    for _ in range(3):
        lock.record(10.0)
    assert lock.check(5.0).reason == ilk.DUTY_CYCLE
    clock.advance(200)
    assert lock.check(5.0)


def test_duty_used_is_reported(clock):
    lock = make_interlock(clock, min_gap_s=0.0)
    lock.arm()
    lock.record(12.0)
    assert lock.duty_used_s() == pytest.approx(12.0)


def test_refusals_are_counted_for_the_console(clock):
    lock = make_interlock(clock)
    lock.check(1.0)
    lock.check(1.0)
    assert lock.status()["refusals"][ilk.NOT_ARMED] == 2


def test_retryable_and_terminal_do_not_overlap():
    assert ilk.RETRYABLE.isdisjoint(ilk.TERMINAL)


# --------------------------------------------------------- identification


def make_identifier(clock, **kwargs):
    settings = dict(callsign="KD7XYZ", interval_s=540.0, margin_s=30.0, clock=clock)
    settings.update(kwargs)
    return StationIdentifier(**settings)


def test_a_short_transmission_gets_a_trailing_call_sign(clock):
    assert make_identifier(clock).plan(8.0).placement == TRAILING


def test_the_call_sign_moves_to_the_front_near_the_deadline(clock):
    identifier = make_identifier(clock)
    clock.advance(520)  # 20 s of the interval left
    assert identifier.plan(8.0).placement == LEADING


def test_a_transmission_longer_than_the_interval_is_bracketed(clock):
    identifier = make_identifier(clock, interval_s=10.0, margin_s=2.0)
    assert identifier.plan(30.0).placement == BOTH


def test_no_call_sign_means_no_identification(clock):
    plan = make_identifier(clock, callsign="").plan(5.0)
    assert plan.placement == NONE
    assert plan.identifies is False


def test_identifying_resets_the_clock(clock):
    identifier = make_identifier(clock)
    clock.advance(500)
    identifier.note_transmission(identified=True)
    assert identifier.seconds_until_due() == pytest.approx(540.0, abs=0.1)
    assert identifier.id_count == 1


def test_transmitting_without_identifying_leaves_a_debt(clock):
    identifier = make_identifier(clock)
    identifier.note_transmission(identified=False)
    assert identifier.owes_identification() is True


def test_a_standalone_identification_comes_due_when_the_net_goes_quiet(clock):
    identifier = make_identifier(clock)
    identifier.note_transmission(identified=False)
    assert identifier.standalone_due() is False
    clock.advance(520)
    assert identifier.standalone_due() is True


def test_a_station_that_has_said_nothing_owes_nothing(clock):
    identifier = make_identifier(clock)
    clock.advance(1000)
    assert identifier.standalone_due() is False


def test_a_station_with_no_call_sign_is_never_overdue(clock):
    identifier = make_identifier(clock, callsign="")
    clock.advance(100000)
    assert identifier.seconds_until_due() == float("inf")
    assert identifier.standalone_due() is False


def test_status_reports_what_the_console_draws(clock):
    status = make_identifier(clock).status()
    for key in ("callsign", "seconds_until_due", "overdue", "owes", "count"):
        assert key in status


# ------------------------------------------------------------------ keying


def test_keying_and_unkeying_reach_the_backend():
    backend = NullPtt()
    controller = PttController(backend, lead_in_s=0, tail_s=0, realtime=False)
    controller.key()
    assert controller.keyed is True
    controller.unkey()
    assert controller.keyed is False
    assert [name for name, _ in backend.events] == ["key", "unkey"]
    controller.close()


def test_keying_twice_only_keys_once():
    backend = NullPtt()
    controller = PttController(backend, lead_in_s=0, tail_s=0, realtime=False)
    controller.key()
    controller.key()
    assert controller.key_count == 1
    controller.close()


def test_unkeying_when_not_keyed_is_harmless():
    controller = PttController(NullPtt(), lead_in_s=0, tail_s=0, realtime=False)
    controller.unkey()
    assert controller.keyed is False
    controller.close()


def test_the_context_manager_unkeys_even_when_the_body_raises():
    backend = NullPtt()
    controller = PttController(backend, lead_in_s=0, tail_s=0, realtime=False)
    with pytest.raises(RuntimeError):
        with controller.keyed_for():
            raise RuntimeError("the audio layer fell over")
    assert controller.keyed is False
    assert backend.events[-1][0] == "unkey"
    controller.close()


def test_the_watchdog_force_unkeys():
    backend = NullPtt()
    controller = PttController(
        backend, lead_in_s=0, tail_s=0, watchdog_s=0.05, realtime=False
    )
    controller.key()
    deadline = time.monotonic() + 3
    while controller.keyed and time.monotonic() < deadline:
        time.sleep(0.01)
    assert controller.keyed is False
    assert controller.watchdog_trips == 1
    controller.close()


def test_a_normal_transmission_never_trips_the_watchdog():
    controller = PttController(
        NullPtt(), lead_in_s=0, tail_s=0, watchdog_s=5.0, realtime=False
    )
    with controller.keyed_for():
        pass
    time.sleep(0.05)
    assert controller.watchdog_trips == 0
    controller.close()


def test_closing_unkeys():
    backend = NullPtt()
    controller = PttController(backend, lead_in_s=0, tail_s=0, realtime=False)
    controller.key()
    controller.close()
    assert backend.events[-1][0] == "unkey"


def test_vox_cannot_unkey_and_says_so():
    assert VoxPtt().can_unkey is False


def test_building_a_serial_backend_without_a_port_is_an_error():
    from netcontrol import config as configmod

    cfg = configmod.from_dict(
        {"mode": "test", "ptt": {"backend": "serial_rts", "port": ""}}
    )
    with pytest.raises(HardwareError):
        build_backend(cfg)


def test_building_an_unknown_backend_is_an_error():
    from netcontrol import config as configmod

    cfg = configmod.from_dict({})
    cfg.ptt.backend = "telepathy"
    with pytest.raises(HardwareError):
        build_backend(cfg)
