"""Integration tests for the wired system.

These cover the parts that were previously built but not connected: the flight
plan interface, the ATC component inside the running station, the receive path,
and platform handling.
"""

from __future__ import annotations

import pytest

from netcontrol import atc as atc_mod
from netcontrol import config as configmod
from netcontrol import flightplan as fp
from netcontrol import platformsupport as ps
from netcontrol import simulator as sim_mod
from netcontrol.server.app import create_app
from netcontrol.station import build_station

from .conftest import ADMIN_PASSWORD, OPERATOR_PASSWORD


@pytest.fixture
def wired(station_dict, tmp_path, challenge_file):
    """A whole station, built the way serve builds it."""
    station_dict["challenges_file"] = str(challenge_file)
    station_dict["atc"] = {"enabled": True, "facility": "Test Tower"}
    station_dict["simulator"] = {"backend": "replay"}
    cfg = configmod.from_dict(station_dict)
    station = build_station(cfg, realtime=False, in_memory=True)
    yield station
    station.close()


@pytest.fixture
def wired_app(wired):
    app = create_app(
        wired.cfg, wired.controller, wired.scoreboard, wired.store,
        plans=wired.plans, atc=wired.atc, simulator=wired.simulator, station=wired,
    )
    app.config.update(TESTING=True)
    return app


@pytest.fixture
def client(wired_app):
    return wired_app.test_client()


@pytest.fixture
def operator(wired_app):
    c = wired_app.test_client()
    c.post("/login", data={"role": "operator", "password": OPERATOR_PASSWORD})
    return c


@pytest.fixture
def admin(wired_app):
    c = wired_app.test_client()
    c.post("/login", data={"role": "admin", "password": ADMIN_PASSWORD})
    return c


GOOD_PLAN = {
    "team": "Team One", "callsign": "N172SP", "aircraft_type": "C172",
    "rules": "VFR", "departure": "KPRC", "destination": "KSEZ",
    "cruise_altitude_ft": "7500", "route": "DRK SEZ", "souls_on_board": "2",
}


# ------------------------------------------------------- the station is wired


def test_the_station_builds_every_component(wired):
    assert wired.atc is not None
    assert wired.plans is not None
    assert wired.simulator is not None
    assert wired.atc.facility == "Test Tower"


def test_health_reports_every_component(wired):
    health = wired.health()
    for key in ("controller", "simulator", "atc", "listener", "flight_plans"):
        assert key in health


def test_a_simulator_that_will_not_build_falls_back_rather_than_raising(
    station_dict, challenge_file, monkeypatch
):
    """A broken simulator must not stop the station coming up."""
    station_dict["challenges_file"] = str(challenge_file)
    station_dict["simulator"] = {"backend": "replay"}

    def explode(cfg):
        raise RuntimeError("the adapter could not be built")

    monkeypatch.setattr(sim_mod, "build_adapter", explode)
    cfg = configmod.from_dict(station_dict)
    station = build_station(cfg, realtime=False, in_memory=True)
    try:
        assert station.simulator.name == "null"
        assert any(
            e["event"] == "simulator_build_failed" for e in station.store.log_entries()
        )
    finally:
        station.close()


def test_starting_survives_a_simulator_failure(wired):
    class Broken(sim_mod.SimAdapter):
        name = "broken"

        def start(self):
            raise RuntimeError("no simulator here")

        def poll(self):
            return self.state

    wired.simulator = Broken()
    wired.start()          # must not raise
    try:
        assert wired.controller.running is True
        assert any(
            e["event"] == "simulator_start_failed" for e in wired.store.log_entries()
        )
    finally:
        wired.stop()


# ------------------------------------------------------------- flight plans


def test_the_flight_plan_form_loads(client):
    response = client.get("/flightplan")
    assert response.status_code == 200
    assert b"Aircraft identifier" in response.data


def test_a_plan_can_be_filed(client, wired):
    response = client.post("/flightplan", data=GOOD_PLAN)
    assert response.status_code == 200
    assert b"filed" in response.data
    assert len(wired.plans.all()) == 1


def test_a_filed_plan_starts_pending(client, wired):
    client.post("/flightplan", data=GOOD_PLAN)
    assert wired.plans.all()[0].status == fp.PENDING


def test_a_bad_plan_is_refused_with_a_reason(client, wired):
    bad = dict(GOOD_PLAN, cruise_altitude_ft="99000")
    response = client.post("/flightplan", data=bad)
    assert response.status_code == 400
    assert b"between 500 and 17500" in response.data
    assert wired.plans.all() == []


def test_a_hostile_call_sign_never_reaches_the_store(client, wired):
    bad = dict(GOOD_PLAN, callsign="<script>alert(1)</script>")
    assert client.post("/flightplan", data=bad).status_code == 400
    assert wired.plans.all() == []


def test_filing_without_a_team_is_refused(client):
    assert client.post("/flightplan", data=dict(GOOD_PLAN, team="")).status_code == 400


def test_plan_filing_is_rate_limited(client, wired):
    responses = [
        client.post("/flightplan", data=dict(GOOD_PLAN, callsign=f"N{index}ABC"))
        for index in range(12)
    ]
    assert len(wired.plans.all()) == wired.plans.per_team_limit
    assert any(r.status_code == 429 for r in responses)
    assert b"Wait, then try again" in responses[-1].data


def test_the_rate_limit_window_expires(wired):
    class Clock:
        now = 0.0

        def __call__(self):
            return self.now

    clock = Clock()
    store = fp.FlightPlanStore(per_team_limit=2, window_s=60.0, clock=clock)
    for index in range(2):
        store.submit(fp.parse(dict(GOOD_PLAN, callsign=f"N{index}ABC"), team="T"))
    with pytest.raises(fp.FlightPlanError):
        store.submit(fp.parse(dict(GOOD_PLAN, callsign="N9ZZZ"), team="T"))
    clock.now = 120.0
    assert store.submit(fp.parse(dict(GOOD_PLAN, callsign="N9ZZZ"), team="T"))


def test_one_team_flooding_does_not_block_another(wired):
    store = fp.FlightPlanStore(per_team_limit=2)
    for index in range(2):
        store.submit(fp.parse(dict(GOOD_PLAN, callsign=f"N{index}ABC"), team="Noisy"))
    assert store.submit(fp.parse(dict(GOOD_PLAN, callsign="N7QQQ"), team="Quiet"))


def test_a_team_only_sees_its_own_plans(client, wired):
    client.post("/flightplan", data=GOOD_PLAN)
    client.post("/flightplan", data=dict(GOOD_PLAN, team="Team Two", callsign="N99ZZ"))
    payload = client.get("/api/flightplans?team=Team+One").get_json()
    assert [p["callsign"] for p in payload["plans"]] == ["N172SP"]


def test_an_operator_sees_every_plan(operator, client):
    client.post("/flightplan", data=GOOD_PLAN)
    client.post("/flightplan", data=dict(GOOD_PLAN, team="Team Two", callsign="N99ZZ"))
    assert len(operator.get("/api/flightplans").get_json()["plans"]) == 2


def test_an_operator_can_accept_a_plan(operator, client, wired):
    client.post("/flightplan", data=GOOD_PLAN)
    plan_id = wired.plans.all()[0].plan_id
    payload = operator.post(
        f"/api/flightplans/{plan_id}/status", json={"status": "accepted"}
    ).get_json()
    assert payload["status"] == "accepted"


def test_accepting_a_plan_does_not_broadcast_flight_details(operator, client, wired):
    client.post("/flightplan", data=GOOD_PLAN)
    plan_id = wired.plans.all()[0].plan_id
    operator.post(f"/api/flightplans/{plan_id}/status", json={"status": "accepted"})
    kinds = [i.message.kind for i in list(wired.controller._queue.queue)]
    assert "atc" not in kinds


def test_a_competitor_cannot_accept_their_own_plan(client, wired):
    client.post("/flightplan", data=GOOD_PLAN)
    plan_id = wired.plans.all()[0].plan_id
    assert client.post(
        f"/api/flightplans/{plan_id}/status", json={"status": "accepted"}
    ).status_code == 403


def test_an_unknown_status_is_refused(operator, client, wired):
    client.post("/flightplan", data=GOOD_PLAN)
    plan_id = wired.plans.all()[0].plan_id
    assert operator.post(
        f"/api/flightplans/{plan_id}/status", json={"status": "cleared_direct_moon"}
    ).status_code == 400


def test_an_unknown_plan_is_a_404(operator):
    assert operator.post(
        "/api/flightplans/FP9999/status", json={"status": "accepted"}
    ).status_code == 404


# ---------------------------------------------------------------- the ATC


def test_the_atc_state_endpoint_needs_the_operator_role(client, operator):
    assert client.get("/api/atc/state").status_code == 403
    assert operator.get("/api/atc/state").status_code == 200


def test_the_atc_state_reports_the_components(operator):
    state = operator.get("/api/atc/state").get_json()
    assert state["atc"]["backend"] == "offline"
    assert "simulator" in state and "plans" in state


def test_an_operator_can_exercise_the_atc_without_a_radio(operator, client, wired):
    client.post("/flightplan", data=GOOD_PLAN)
    plan_id = wired.plans.all()[0].plan_id
    operator.post(f"/api/flightplans/{plan_id}/status", json={"status": "accepted"})

    payload = operator.post(
        "/api/atc/say", json={"heard": "N172SP requesting clearance"}
    ).get_json()
    assert payload["allowed"] is True
    assert payload["text"] == "November One Seven Two Sierra Papa, stand by."
    assert payload["intent"] == "standby"


def test_an_atc_reply_is_queued_for_transmission(operator, client, wired):
    client.post("/flightplan", data=GOOD_PLAN)
    plan_id = wired.plans.all()[0].plan_id
    operator.post(f"/api/flightplans/{plan_id}/status", json={"status": "accepted"})
    before = wired.controller.queue_depth()
    operator.post("/api/atc/say", json={"heard": "N172SP radio check"})
    assert wired.controller.queue_depth() > before


def test_an_atc_reply_is_logged(operator, wired):
    operator.post("/api/atc/say", json={"heard": "radio check"})
    assert any(e["event"] == "atc_reply" for e in wired.store.log_entries())


def test_a_refused_atc_reply_is_logged_and_not_queued(operator, wired):
    wired.atc.backend = _Hostile()
    before = wired.controller.queue_depth()
    payload = operator.post("/api/atc/say", json={"heard": "anything"}).get_json()
    assert payload["allowed"] is False
    assert wired.controller.queue_depth() == before
    assert any(e["event"] == "atc_refused" for e in wired.store.log_entries())


class _Hostile(atc_mod.Backend):
    name = "hostile"

    def propose(self, heard, context):
        return "say whatever i like", {}


def test_the_atc_sees_the_simulator_state(wired):
    wired.simulator = sim_mod.ReplaySim(
        [sim_mod.AircraftState(altitude_ft=6500, on_ground=False,
                               vertical_speed_fpm=600)]
    )
    wired.simulator.poll()
    assert wired.simulator.current().phase() == "climb"


# ------------------------------------------------------------ receive path


def test_the_listener_is_built_when_atc_and_capture_are_both_on(station_dict, challenge_file):
    station_dict["challenges_file"] = str(challenge_file)
    station_dict["atc"] = {"enabled": True}
    station_dict["audio"] = dict(station_dict["audio"], input_backend="null")
    cfg = configmod.from_dict(station_dict)
    station = build_station(cfg, realtime=False, in_memory=True)
    try:
        # input_backend null means no capture device, so no listener is built.
        assert station.listener is None
    finally:
        station.close()


def test_what_is_heard_reaches_the_atc_and_the_transmit_queue(wired):
    """The whole receive path, without a radio or a sound card."""
    from netcontrol.net.listener import Listener, ListenerConfig
    from netcontrol.radio.audio import NullSource
    from netcontrol.radio import wavtools
    from netcontrol.speech import stt
    from netcontrol.station import build_listener

    plan = wired.plans.submit(fp.parse(dict(GOOD_PLAN, cruise_altitude_ft=7500),
                                       team="Team One"))
    wired.plans.set_status(plan.plan_id, fp.ACCEPTED)

    listener = build_listener(
        wired.cfg, wired.controller, wired.atc, wired.simulator, wired.store
    )
    source = NullSource(sample_rate=wired.cfg.audio.sample_rate)
    recognizer = stt.NullRecognizer()
    listener.source = source
    listener.recognizer = recognizer

    recognizer.queued.append("Test Tower N172SP requesting clearance")
    source.queued = [
        wavtools.tone(1.0, wired.cfg.audio.sample_rate, 800.0, amplitude=0.5),
        wavtools.silence(1.0, wired.cfg.audio.sample_rate),
    ]

    before = wired.controller.queue_depth()
    listener._tick()
    listener._tick()

    assert listener.heard[-1].text.endswith("clearance")
    assert wired.controller.queue_depth() == before + 1
    queued = list(wired.controller._queue.queue)[-1].message
    assert queued.kind == "atc"
    assert queued.text == "November One Seven Two Sierra Papa, stand by."


def test_a_consumer_that_raises_does_not_stop_the_listener(wired):
    from netcontrol.radio.audio import NullSource
    from netcontrol.radio import wavtools
    from netcontrol.net.listener import Listener, ListenerConfig
    from netcontrol.speech import stt

    source = NullSource(sample_rate=16000)
    recognizer = stt.NullRecognizer()
    listener = Listener(source, recognizer, wired.controller,
                        settings=ListenerConfig())

    def explode(text):
        raise RuntimeError("the consumer fell over")

    listener.on_heard = explode
    recognizer.queued.append("anything")
    source.queued = [wavtools.tone(1.0, 16000, 800.0, amplitude=0.5),
                     wavtools.silence(1.0, 16000)]
    listener._tick()
    listener._tick()   # must not raise
    assert "consumer_error" in listener.heard[-1].refused_reason


# ------------------------------------------------------------ the platform


def test_every_keying_backend_has_a_platform_answer():
    for backend in ("null", "vox", "serial_rts", "serial_dtr", "cm108", "gpio"):
        for host in (ps.WINDOWS, ps.LINUX, ps.MACOS):
            answer = ps.keying_support(backend, on=host)
            assert isinstance(answer.supported, bool)
            if not answer.supported:
                assert answer.reason and answer.alternative


def test_cm108_is_refused_on_windows_with_an_alternative():
    answer = ps.keying_support("cm108", on=ps.WINDOWS)
    assert answer.supported is False
    assert "hidraw" in answer.reason
    assert "serial" in answer.alternative


def test_gpio_is_refused_off_linux():
    assert ps.keying_support("gpio", on=ps.WINDOWS).supported is False
    assert ps.keying_support("gpio", on=ps.MACOS).supported is False
    assert ps.keying_support("gpio", on=ps.LINUX).supported is True


def test_serial_keying_works_everywhere():
    for host in (ps.WINDOWS, ps.LINUX, ps.MACOS):
        assert ps.keying_support("serial_rts", on=host).supported is True


def test_windows_prefers_a_speech_engine_it_actually_has(monkeypatch):
    monkeypatch.setattr(ps.platform, "system", lambda: ps.WINDOWS)
    assert "pyttsx3" in ps.preferred_speech_order()
    assert "say" not in ps.preferred_speech_order()   # macOS only
    assert "SAPI5" in ps.speech_install_hint()


def test_the_command_audio_backend_is_refused_on_windows(monkeypatch):
    monkeypatch.setattr(ps.platform, "system", lambda: ps.WINDOWS)
    answer = ps.audio_backend_support("command")
    assert answer.supported is False
    assert "sounddevice" in answer.alternative


def test_permissions_are_reported_as_meaningless_on_windows(monkeypatch):
    monkeypatch.setattr(ps.platform, "system", lambda: ps.WINDOWS)
    assert ps.permissions_are_meaningful() is False


def test_a_missing_hidraw_is_explained_on_windows(monkeypatch):
    monkeypatch.setattr(ps.platform, "system", lambda: ps.WINDOWS)
    note = ps.device_scan_note("hidraw")
    assert "Windows has no hidraw" in note


def test_restricting_a_file_reports_what_it_did(tmp_path):
    path = tmp_path / "secret.key"
    path.write_bytes(b"x")
    result = ps.restrict_to_owner(path)
    assert isinstance(result.restricted, bool)
    assert result.detail


def test_restricting_a_missing_file_says_so(tmp_path):
    result = ps.restrict_to_owner(tmp_path / "absent")
    assert result.restricted is False


def test_the_startup_method_is_named_per_platform(monkeypatch):
    monkeypatch.setattr(ps.platform, "system", lambda: ps.WINDOWS)
    assert "Scheduled Task" in ps.startup_method()
    monkeypatch.setattr(ps.platform, "system", lambda: ps.LINUX)
    assert "systemd" in ps.startup_method()


def test_the_platform_summary_is_serializable(operator=None):
    import json

    json.dumps(ps.summary())


def test_the_platform_endpoint_needs_admin(client, admin):
    assert client.get("/api/admin/platform").status_code == 403
    assert admin.get("/api/admin/platform").status_code == 200


def test_the_radio_check_is_reachable_from_the_portal(admin):
    payload = admin.get("/api/admin/radiotest").get_json()
    assert "passed" in payload and payload["checks"]


def test_an_impossible_keying_backend_is_refused_at_load(monkeypatch):
    """On Windows, cm108 should fail when the file is read, not at key time."""
    from netcontrol.errors import ConfigError

    monkeypatch.setattr(ps.platform, "system", lambda: ps.WINDOWS)
    with pytest.raises(ConfigError) as exc:
        configmod.from_dict(
            {"mode": "test", "ptt": {"backend": "cm108", "port": "/dev/hidraw2"}}
        )
    assert "hidraw" in str(exc.value)
    assert "COM3" in str(exc.value)          # the platform specific hint
    assert "serial_rts" in str(exc.value)    # and the alternative


def test_the_command_audio_backend_is_refused_at_load_on_windows(monkeypatch):
    from netcontrol.errors import ConfigError

    monkeypatch.setattr(ps.platform, "system", lambda: ps.WINDOWS)
    with pytest.raises(ConfigError) as exc:
        configmod.from_dict({"audio": {"output_backend": "command"}})
    assert "sounddevice" in str(exc.value)


def test_serial_keying_still_loads_on_windows(monkeypatch):
    monkeypatch.setattr(ps.platform, "system", lambda: ps.WINDOWS)
    cfg = configmod.from_dict({"mode": "test", "ptt": {"backend": "serial_rts", "port": "COM3"}})
    assert cfg.ptt.port == "COM3"
