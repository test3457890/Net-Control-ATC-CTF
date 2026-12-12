"""Web front end tests.

The controller is never started here, so nothing transmits. Announcements pile
up in the queue instead, which is exactly what these tests want to look at: the
question is whether the right thing was handed to the radio, not what the radio
did with it.
"""

from __future__ import annotations

import json
import re

import pytest

from netcontrol.server.app import create_app

from .conftest import ADMIN_PASSWORD, OPERATOR_PASSWORD


@pytest.fixture
def app(station):
    application = create_app(
        station.cfg, station.controller, station.scoreboard, station.store
    )
    application.config.update(TESTING=True)
    return application


@pytest.fixture
def client(app):
    return app.test_client()


def sign_in(client, role, password):
    return client.post(
        "/login", data={"role": role, "password": password, "next": "/console"}
    )


@pytest.fixture
def console(app):
    """A client signed in as the operator."""
    c = app.test_client()
    sign_in(c, "operator", OPERATOR_PASSWORD)
    return c


@pytest.fixture
def admin(app):
    """A client signed in as the administrator."""
    c = app.test_client()
    sign_in(c, "admin", ADMIN_PASSWORD)
    return c


def queued_kinds(station):
    return [item.message.kind for item in list(station.controller._queue.queue)]


# -------------------------------------------------------------- participants


def test_the_message_form_loads(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"Station calling" in response.data


def test_browser_tab_icon_is_public(client):
    response = client.get("/favicon.ico")
    assert response.status_code == 200
    assert response.mimetype.startswith("image/")
    assert response.data.startswith(b"\x00\x00\x01\x00")


def test_maintenance_instructions_are_only_in_administration(client, admin, console):
    for route in ("/", "/sign-in", "/competitor/login"):
        page = client.get(route)
        assert b"Administrator maintenance" not in page.data
        assert b"github.com" not in page.data.lower()
    assert console.get("/admin").status_code == 302
    page = admin.get("/admin")
    assert b"Workstation maintenance" in page.data
    assert b"Administrator maintenance" in page.data
    assert b"github.com" not in page.data.lower()


def test_activity_is_private_and_records_failures_without_credentials(app, station):
    def fail():
        raise RuntimeError("exception-private-detail")

    app.add_url_rule("/test-error", view_func=fail)
    app.config["PROPAGATE_EXCEPTIONS"] = False
    admin, guest = app.test_client(), app.test_client()
    sign_in(admin, "admin", ADMIN_PASSWORD)
    code = issue_competitor_code(admin, "Bravo")
    assert guest.post("/competitor/login", data={"team": "Bravo", "code": "wrong-private-code"}).status_code == 401
    assert guest.get("/admin/activity").status_code == 302
    assert guest.get("/test-error").status_code == 500
    assert admin.get("/admin/activity?category=error").status_code == 200
    activity = admin.get("/admin/activity").data.decode()
    assert "Bravo" in activity and "HTTP 401" in activity and "RuntimeError" in activity
    assert not any(secret in activity for secret in (code, ADMIN_PASSWORD, "wrong-private-code", "exception-private-detail"))
    assert "HTTP 500" not in admin.get("/admin/activity?category=sign-in").data.decode()


def test_activity_retention_and_paging(tmp_path, monkeypatch):
    from netcontrol import audit

    monkeypatch.setattr(audit, "EVENT_LIMIT", 3)
    journal = audit.Journal(tmp_path)
    for entry in range(6):
        journal.record("station", "test entry", subject=str(entry))
    recent = journal.recent()
    assert [event["subject"] for event in recent] == ["5", "4", "3"]
    assert [event["subject"] for event in journal.recent(before=recent[0]["id"])] == ["4", "3"]


def test_loopback_listener_restricts_hostnames(client):
    assert client.get("/healthz", base_url="http://127.0.0.1:8000").status_code == 200
    assert client.get("/healthz", base_url="http://unexpected.example").status_code == 400


def test_sign_in_rejects_cross_origin_form_submissions(client):
    login = {"role": "admin", "password": ADMIN_PASSWORD, "next": "/admin"}
    response = client.post("/login", data=login, headers={"Origin": "https://unrelated.example"})
    assert response.status_code == 403
    assert client.get("/admin").status_code == 302


def test_sign_out_revokes_the_server_side_staff_session(app, admin):
    original = admin.get_cookie("session")
    assert original is not None
    admin.post("/logout")
    other = app.test_client()
    other.set_cookie("session", original.value)
    assert other.get("/api/admin/state").status_code == 403


def test_operator_sign_in_is_local_unless_enabled(app, station):
    remote = {"REMOTE_ADDR": "192.0.2.10"}
    login = {"role": "operator", "password": OPERATOR_PASSWORD}
    client = app.test_client()
    assert client.post("/login", data=login, environ_overrides=remote).status_code == 403
    station.cfg.admin.allow_remote_operator = True
    assert client.post("/login", data=login, environ_overrides=remote).status_code == 302
    assert client.get("/api/state", environ_overrides=remote).status_code == 200
    assert client.get("/api/admin/state", environ_overrides=remote).status_code == 403


def test_the_form_lists_only_unlocked_tasks(client):
    body = client.get("/?team=Team+One").data.decode()
    assert "Alpha Task" in body
    assert 'value="bravo"' not in body


def test_a_correct_answer_is_accepted(client, station):
    response = client.post(
        "/submit", data={"team": "Team One", "challenge": "alpha", "answer": "flag{alpha}"}
    )
    assert response.status_code == 200
    assert b"correct" in response.data.lower()
    assert station.store.solved_ids("Team One") == {"alpha"}


def test_a_correct_answer_is_announced_on_the_air(client, station):
    client.post(
        "/submit", data={"team": "Team One", "challenge": "alpha", "answer": "flag{alpha}"}
    )
    kinds = queued_kinds(station)
    assert "solved" in kinds
    assert "first_blood" in kinds


def test_unlocking_a_task_with_a_radio_prompt_queues_it(client, station):
    client.post(
        "/submit", data={"team": "Team One", "challenge": "alpha", "answer": "flag{alpha}"}
    )
    assert "unlocked" in queued_kinds(station)


def test_a_wrong_answer_is_announced_as_a_negative(client, station):
    client.post("/submit", data={"team": "Team One", "challenge": "alpha", "answer": "wrong"})
    assert queued_kinds(station) == ["rejected"]


def test_a_rate_limited_team_never_makes_the_station_transmit(client, station):
    for _ in range(8):
        client.post(
            "/submit", data={"team": "Guessers", "challenge": "alpha", "answer": "wrong"}
        )
    kinds = queued_kinds(station)
    # Four attempts are allowed by the fixture, and only those are announced.
    assert len(kinds) == 4
    assert set(kinds) == {"rejected"}


def test_a_json_client_gets_a_json_answer(client):
    payload = client.post(
        "/submit",
        data={"team": "Team One", "challenge": "alpha", "answer": "flag{alpha}"},
        headers={"Accept": "application/json"},
    ).get_json()
    assert payload["status"] == "correct"
    assert payload["points"] == 100
    assert payload["unlocked"] == ["Bravo Task"]


def test_checking_in_logs_the_team_and_announces_it(client, station):
    response = client.post("/checkin", data={"team": "Team Seven"})
    assert response.status_code == 302
    assert [t.name for t in station.store.teams()] == ["Team Seven"]
    assert queued_kinds(station) == ["check_in"]


def test_checking_in_with_no_name_does_nothing(client, station):
    client.post("/checkin", data={"team": "  "})
    assert station.store.teams() == []
    assert queued_kinds(station) == []


def test_a_hint_is_released_and_read_on_the_air(client, station):
    from netcontrol.ctf.challenges import Hint

    station.challenges.require("alpha").hints.append(Hint("look at the briefing", 10))
    payload = client.post(
        "/hint", data={"team": "Team One", "challenge": "alpha", "index": "0"}
    ).get_json()
    assert payload["granted"] is True
    assert payload["cost"] == 10
    assert queued_kinds(station) == ["hint"]


def test_a_hint_that_does_not_exist_is_refused(client, station):
    payload = client.post(
        "/hint", data={"team": "Team One", "challenge": "alpha", "index": "9"}
    ).get_json()
    assert payload["granted"] is False
    assert queued_kinds(station) == []


def test_the_scoreboard_page_renders(client, station):
    station.store.ensure_team("Team One")
    station.store.record_solve("Team One", "alpha", 100, True)
    body = client.get("/scoreboard").data.decode()
    assert "Team One" in body
    assert "Standings" in body


def test_the_board_endpoint_returns_json(client):
    payload = client.get("/api/board?team=Team+One").get_json()
    assert {c["id"] for c in payload["board"]} == {"alpha", "bravo", "charlie"}
    assert payload["team"] == "Team One"


def test_the_board_endpoint_never_returns_a_flag(client):
    body = client.get("/api/board?team=Team+One").data.decode().lower()
    assert "flag{alpha}" not in body
    assert "flag_sha256" not in body


def test_health_needs_no_token(client):
    assert client.get("/healthz").get_json()["ok"] is True


# ------------------------------------------------------------------- console


def test_the_console_redirects_to_login_when_signed_out(client):
    response = client.get("/console")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_a_wrong_password_is_refused(client):
    response = sign_in(client, "operator", "guess")
    assert response.status_code == 401
    assert b"Incorrect password" in response.data


def test_the_console_opens_after_signing_in(console):
    response = console.get("/console")
    assert response.status_code == 200
    assert b"Arm transmitter" in response.data


def test_the_role_persists_for_the_session(console):
    assert console.get("/api/state").status_code == 200


def test_signing_out_closes_the_session(console):
    console.post("/logout")
    assert console.get("/console").status_code == 302


def test_the_state_api_is_refused_when_signed_out(client):
    response = client.get("/api/state")
    assert response.status_code == 403
    assert response.get_json()["error"]


def test_an_operator_cannot_reach_the_admin_portal(console):
    assert console.get("/admin").status_code == 302
    assert console.get("/api/admin/state").status_code == 403


def test_an_admin_can_reach_the_admin_portal(admin):
    assert admin.get("/admin").status_code == 200


def test_an_admin_also_holds_the_operator_role(admin):
    assert admin.get("/api/state").status_code == 200


def test_the_admin_state_reports_the_channel_and_integrity(admin):
    state = admin.get("/api/admin/state").get_json()
    for key in ("mode", "service", "channel", "integrity", "can_transmit"):
        assert key in state


def test_the_band_plan_endpoint_says_it_is_not_editable(admin):
    payload = admin.get("/api/admin/bands").get_json()
    assert payload["editable"] is False
    assert len(payload["channels"]) == 57


def test_the_band_plan_endpoint_is_refused_to_an_operator(console):
    assert console.get("/api/admin/bands").status_code == 403


def test_the_state_api_reports_the_station(console):
    state = console.get("/api/state").get_json()
    for key in ("keyed", "interlock", "identification", "queue_depth", "standings"):
        assert key in state


def test_arming_from_the_console_reaches_the_interlock(console, station):
    console.post("/api/arm")
    assert station.transmitter.interlock.armed is True
    console.post("/api/disarm")
    assert station.transmitter.interlock.armed is False


def test_hold_from_the_console(console, station):
    console.post("/api/hold", json={"on": True})
    assert station.transmitter.interlock.held is True
    console.post("/api/hold", json={"on": False})
    assert station.transmitter.interlock.held is False


def test_the_emergency_stop_latches_the_station(console, station):
    console.post("/api/arm")
    console.post("/api/stop")
    assert station.transmitter.interlock.stopped is True
    assert station.transmitter.interlock.armed is False


def test_clearing_the_queue_reports_what_was_removed(console, station, client):
    client.post("/submit", data={"team": "Team One", "challenge": "alpha", "answer": "no"})
    assert console.post("/api/clear").get_json()["removed"] == 1


def test_the_operator_can_say_something(console, station):
    assert console.post("/api/say", json={"text": "All stations, stand by."}).get_json()["queued"]
    assert queued_kinds(station) == ["operator"]


def test_an_empty_operator_message_is_refused(console):
    assert console.post("/api/say", json={"text": "   "}).status_code == 400


def test_opening_the_net_queues_the_opening_announcement(console, station):
    console.post("/api/net", json={"action": "open"})
    assert queued_kinds(station) == ["net_open"]
    assert station.controller.net_open is True


def test_closing_the_net_stops_submissions(console, station, client):
    console.post("/api/net", json={"action": "close"})
    assert station.scoreboard.open is False
    payload = client.post(
        "/submit",
        data={"team": "Team One", "challenge": "alpha", "answer": "flag{alpha}"},
        headers={"Accept": "application/json"},
    ).get_json()
    assert payload["status"] == "closed"


def test_reading_the_standings_queues_a_routine_message(console, station):
    console.post("/api/net", json={"action": "standings"})
    assert queued_kinds(station) == ["standings"]


def test_a_time_check_queues_a_routine_message(console, station):
    console.post("/api/net", json={"action": "time", "minutes": 15})
    assert queued_kinds(station) == ["time_remaining"]


def test_an_unknown_net_action_is_refused(console):
    assert console.post("/api/net", json={"action": "sing"}).status_code == 400


def test_identifying_on_demand_transmits(console, station):
    station.transmitter.interlock.enabled = True
    station.transmitter.interlock.arm()
    payload = console.post("/api/identify").get_json()
    assert payload["sent"] is True
    assert station.transmitter.identifier.id_count == 1


def test_identifying_before_the_operator_arms_is_refused(console, station):
    payload = console.post("/api/identify").get_json()
    assert payload["sent"] is False
    assert payload["refused_reason"] == "not_armed"


def test_the_log_endpoint_returns_both_tables(console):
    payload = console.get("/api/log").get_json()
    assert "transmissions" in payload and "log" in payload


def test_the_export_requires_an_administrator_password(admin, console, station):
    station.store.ensure_team("Team One")
    assert console.post("/api/export", data={"admin_password": ADMIN_PASSWORD}).status_code == 403
    assert admin.post("/api/export").status_code == 403
    response = admin.post("/api/export", data={"admin_password": ADMIN_PASSWORD})
    assert response.headers["Content-Disposition"].endswith("net-log.json")
    assert json.loads(response.data)["teams"][0]["name"] == "Team One"


def test_the_static_assets_are_served(client):
    for asset in ("form.css", "panel.css", "console.js"):
        assert client.get(f"/static/{asset}").status_code == 200


# ------------------------------------------------- the channel cannot be widened


def test_an_admin_can_move_to_another_permitted_channel(admin, station):
    station.cfg.station.service = "gmrs"
    station.cfg.station.channel = "GMRS20"
    payload = admin.post("/api/admin/channel", json={"channel": "GMRS19"}).get_json()
    assert payload["channel"] == "GMRS19"
    assert station.cfg.station.channel == "GMRS19"


@pytest.mark.parametrize(
    "attempt", ["146.520", "462.5625", "HAM1", "2M-CALL", "", "156.800"]
)
def test_the_channel_endpoint_refuses_anything_outside_the_plan(admin, station, attempt):
    station.cfg.station.service = "gmrs"
    station.cfg.station.channel = "GMRS20"
    response = admin.post("/api/admin/channel", json={"channel": attempt})
    assert response.status_code == 400
    assert station.cfg.station.channel == "GMRS20"  # unchanged


def test_the_channel_endpoint_refuses_a_channel_from_another_service(admin, station):
    station.cfg.station.service = "gmrs"
    station.cfg.station.channel = "GMRS20"
    response = admin.post("/api/admin/channel", json={"channel": "MURS1"})
    assert response.status_code == 400
    assert "belongs to" in response.get_json()["error"]


def test_an_amateur_frequency_is_refused_with_an_explanation(admin, station):
    station.cfg.station.service = "gmrs"
    station.cfg.station.channel = "GMRS20"
    payload = admin.post("/api/admin/channel", json={"channel": "146.520"}).get_json()
    assert "amateur" in payload["detail"]


def test_an_operator_cannot_change_the_channel(console, station):
    assert console.post("/api/admin/channel", json={"channel": "GMRS19"}).status_code == 403


def test_a_channel_change_is_logged(admin, station):
    station.cfg.station.service = "gmrs"
    station.cfg.station.channel = "GMRS20"
    admin.post("/api/admin/channel", json={"channel": "GMRS18"})
    assert any(e["event"] == "channel_changed" for e in station.store.log_entries())


def test_failed_sign_ins_are_logged(client, station):
    sign_in(client, "admin", "guess")
    assert any(e["event"] == "auth_failed" for e in station.store.log_entries())


def test_network_crew_can_use_the_workstation_without_remote_administration(client, station):
    station.cfg.server.host = "0.0.0.0"
    remote = {"REMOTE_ADDR": "192.0.2.10"}
    login = {"role": "admin", "password": ADMIN_PASSWORD, "next": "/admin"}
    assert client.get("/", environ_overrides=remote).status_code == 200
    assert client.post("/login", data=login, environ_overrides=remote).status_code == 403
    assert client.post("/login", data=login).status_code == 302
    assert client.get("/admin", environ_overrides=remote).status_code == 403
    assert client.get("/api/admin/state", environ_overrides=remote).status_code == 403
    assert client.get("/admin").status_code == 200


def test_remote_administration_requires_explicit_configuration(client, station):
    station.cfg.admin.allow_remote = True
    remote = {"REMOTE_ADDR": "192.0.2.10"}
    login = {"role": "admin", "password": ADMIN_PASSWORD, "next": "/admin"}
    assert client.post("/login", data=login, environ_overrides=remote).status_code == 302
    assert client.get("/admin", environ_overrides=remote).status_code == 200


def test_sign_in_suggests_the_destination_role_and_retains_the_submitted_role(client):
    assert b'value="operator" selected' in client.get("/console", follow_redirects=True).data
    assert b'value="admin" selected' in client.get("/admin", follow_redirects=True).data
    failed = sign_in(client, "admin", "guess")
    assert failed.status_code == 401
    assert b'value="admin" selected' in failed.data


def test_startup_sign_in_offers_both_roles_and_routes_staff_to_their_workspace(app):
    for role, password, expected in (
        ("admin", ADMIN_PASSWORD, "/admin"),
        ("operator", OPERATOR_PASSWORD, "/console"),
    ):
        client = app.test_client()
        page = client.get("/sign-in")
        assert page.status_code == 200
        assert b"Staff sign-in" in page.data
        assert b"Competitor sign-in" in page.data
        result = client.post("/login", data={"startup": "1", "role": role, "password": password})
        assert result.headers["Location"] == expected


def test_an_admin_only_station_defaults_to_its_configured_role(station):
    station.cfg.admin.operator_password_hash = ""
    app = create_app(station.cfg, station.controller, station.scoreboard, station.store)
    body = app.test_client().get("/login").data
    assert b'value="admin" selected' in body
    assert b'netcontrol passwd' not in body


def test_the_login_page_says_which_passwords_are_unset(station):
    from netcontrol.server.app import create_app

    station.cfg.admin.operator_password_hash = ""
    station.cfg.admin.admin_password_hash = ""
    app = create_app(station.cfg, station.controller, station.scoreboard, station.store)
    body = app.test_client().get("/login").data.decode()
    assert "netcontrol passwd" in body


def issue_competitor_code(admin, team, action="create"):
    response = admin.post("/admin/competitors", data={
        "team": team, "action": action, "admin_password": ADMIN_PASSWORD,
    })
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    return re.search(rb'id="issued-crew-code">([a-zA-Z0-9_-]+)<', response.data)[1].decode("ascii")


def test_competitor_identity_controls_submissions_and_flight_plans(app, admin, console, station):
    client = app.test_client()
    assert client.get("/").status_code == 200
    assert console.post("/admin/competitors", data={"team": "Crew A", "action": "create"}).status_code == 302
    code = issue_competitor_code(admin, "Crew A")
    issue_competitor_code(admin, "Crew B")
    assert client.get("/").headers["Location"].startswith("/competitor/login")
    assert client.get("/scoreboard").status_code == 200
    assert client.get("/api/board").status_code == 401
    assert client.get("/api/flightplans").status_code == 401
    assert client.post("/hint", json={"team": "Crew A", "challenge": "alpha"}).status_code == 401
    assert client.post("/competitor/login", data={"team": "Crew B", "code": code}).status_code == 401
    assert client.post("/competitor/login", data={"team": "Crew A", "code": code}).status_code == 302
    assert client.get("/api/admin/state").status_code == 403
    assert client.get("/api/state").status_code == 403
    assert client.get("/api/board?team=Crew+B").get_json()["team"] == "Crew A"
    client.post("/submit", data={"team": "Crew B", "challenge": "alpha", "answer": "flag{alpha}"})
    assert station.store.solved_ids("Crew A") == {"alpha"}
    assert not station.store.solved_ids("Crew B")
    plan = client.post("/flightplan", data={
        "team": "Crew B", "callsign": "SIM172", "aircraft_type": "C172", "rules": "VFR",
        "departure": "ZCDA", "destination": "ZPNB", "cruise_altitude_ft": 7500, "souls_on_board": 1,
    }, headers={"Accept": "application/json"})
    assert plan.status_code == 200
    assert plan.get_json()["team"] == "Crew A"
    assert client.get("/api/flightplans?team=Crew+B").get_json()["plans"][0]["team"] == "Crew A"
    assert console.get("/api/flightplans").get_json()["plans"][0]["team"] == "Crew A"
    assert client.post("/logout").headers["Location"] == "/competitor/login"
    assert client.get("/api/board").status_code == 401


def test_replacing_a_competitor_code_preserves_scores_and_ends_old_sessions(app, admin, station):
    client = app.test_client()
    station.store.record_solve("Existing Crew", "alpha", 100, False)
    original = issue_competitor_code(admin, "Existing Crew")
    assert admin.post("/admin/competitors", data={
        "team": "Existing Crew", "action": "replace",
    }).status_code == 403
    assert admin.post("/admin/competitors", data={
        "team": "Existing Crew", "action": "replace", "admin_password": "incorrect",
    }).status_code == 403
    assert admin.post("/admin/competitors", data={
        "team": "Existing Crew", "action": "create", "admin_password": ADMIN_PASSWORD,
    }).status_code == 409
    assert client.post("/competitor/login", data={"team": "Existing Crew", "code": original}).status_code == 302
    replacement = issue_competitor_code(admin, "Existing Crew", action="replace")
    assert client.get("/api/board").status_code == 401
    assert client.post("/competitor/login", data={"team": "Existing Crew", "code": original}).status_code == 401
    assert client.post("/competitor/login", data={"team": "Existing Crew", "code": replacement}).status_code == 302
    assert station.store.standings() == [("Existing Crew", 100)]
    assert original not in station.store.export_json()
    assert replacement not in station.store.export_json()
    stored_hash, _ = station.store.competitor_credentials("Existing Crew")
    assert stored_hash.startswith("scrypt$")
    assert replacement not in stored_hash


def test_competitor_sign_in_rate_limits_failures(app, admin):
    code = issue_competitor_code(admin, "Crew A")
    client = app.test_client()
    for _ in range(app.config["AUTHENTICATOR"].max_failures):
        assert client.post("/competitor/login", data={"team": "Crew A", "code": "wrong"}).status_code == 401
    refused = client.post("/competitor/login", data={"team": "Crew A", "code": code})
    assert refused.status_code == 401
    assert b"Wait a few minutes" in refused.data
