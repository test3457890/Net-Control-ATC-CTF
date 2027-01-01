"""Hardware-free rehearsal: the communications challenge, simulated radio,
synthetic replay, and resets. Each test covers a defect found on main."""

import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from netcontrol import auth, config, desktop, simulator, updates
from netcontrol.ctf import challenges as challenges_mod
from netcontrol.ctf import scoring
from netcontrol.errors import ConfigError
from netcontrol.server.app import create_app
from netcontrol.station import build_station

ROOT = Path(__file__).resolve().parents[1]
CHALLENGES = ROOT / "config" / "challenges.example.yaml"
PASSWORD = "disposable-demo-password"
#: Public sample answers, in an order that satisfies every dependency.
WALKTHROUGH = (
    ("check-in", "ROGER"), ("signal-report", "five niner"), ("phonetic-group", "kilohertz"),
    ("band-plan", "146.52 MHz"), ("prowords", "say again"), ("net-discipline", "wait turn"),
    ("morse-basics", "E"), ("closing-check", "signal"),
)


def make_station(tmp_path, clock=time.monotonic, **changes):
    data = {
        "mode": "demo", "challenges_file": str(CHALLENGES), "data_dir": str(tmp_path / "var"),
        "admin": {"admin_password_hash": auth.hash_password(PASSWORD)},
        "speech": {"tts_backend": "tone"},
    }
    data.update(changes)
    return build_station(config.from_dict(data), realtime=False, clock=clock)


def clients(station):
    app = create_app(station.cfg, station.controller, station.scoreboard, station.store,
                     plans=station.plans, atc=station.atc, simulator=station.simulator, station=station)
    admin = app.test_client()
    assert admin.post("/login", data={"role": "admin", "password": PASSWORD}).status_code == 302
    return app.test_client(), admin


@pytest.fixture
def station(tmp_path):
    built = make_station(tmp_path)
    yield built
    built.close()


def spoken(station):
    return [item.message.text for item in sorted(station.controller._queue.queue)]


# ------------------------------------------------------------ the challenge


def test_the_communications_challenge_keeps_its_tasks_points_and_order():
    loaded = challenges_mod.load(CHALLENGES)
    assert [(c.title, c.points, c.requires) for c in loaded] == [
        ("Check In", 50, []),
        ("Signal Report", 100, ["check-in"]),
        ("Phonetic Group", 150, ["signal-report"]),
        ("Band Plan", 100, ["check-in"]),
        ("Prowords", 100, ["check-in"]),
        ("Net Discipline", 150, ["prowords"]),
        ("Morse Basics", 100, ["signal-report"]),
        ("Closing Check", 200, ["phonetic-group", "net-discipline"]),
    ]
    assert loaded.total_points() == 950


@pytest.mark.parametrize("task,accepted,refused", [
    ("signal-report", ["59", "5 9", "five nine", "Five Niner", "5 by 9"], ["58", "five", "five nin"]),
    ("band-plan", ["146.52", "146.520", "146.520 MHz"], ["146", "146.55", "mhz"]),
    ("net-discipline", ["wait turn", "Wait your turn", "wait for your name"], ["wait", "turn"]),
])
def test_answers_as_spoken_on_the_net_are_scored(task, accepted, refused):
    challenge = challenges_mod.load(CHALLENGES).require(task)
    assert all(challenge.matches(answer) for answer in accepted)
    assert not any(challenge.matches(answer) for answer in refused)


def test_checking_in_speaks_the_first_task(station):
    crew, _ = clients(station)
    crew.post("/checkin", data={"team": "Alfa"})
    messages = spoken(station)
    assert "You are checked in" in messages[0]
    assert "ROGER" in messages[1]


@pytest.mark.parametrize("mode,limited", [("demo", False), ("test", True)])
def test_only_a_station_that_can_key_a_radio_has_a_duty_limit(mode, limited):
    """In Demo the limit silently dropped the last task prompts of the challenge."""
    from netcontrol.radio.interlock import build_interlock

    cfg = config.from_dict({"mode": mode})
    interlock = build_interlock(cfg)
    interlock.arm()
    interlock.min_gap_s = 0
    interlock.record(cfg.transmit.duty_window_s * 0.29)
    assert bool(interlock.check(30)) is not limited


def test_say_again_repeats_only_an_open_task_and_not_too_often(station):
    crew, _ = clients(station)
    assert crew.post("/say-again", json={"team": "Alfa", "challenge": "phonetic-group"}).status_code == 409
    assert crew.post("/say-again", json={"team": "", "challenge": "check-in"}).status_code == 409
    assert crew.post("/say-again", json={"team": "Alfa", "challenge": "check-in"}).status_code == 200
    assert "I say again, Check In" in spoken(station)[-1]
    assert crew.post("/say-again", json={"team": "Alfa", "challenge": "check-in"}).status_code == 429


def test_hints_need_a_crew_an_open_task_and_an_open_net(station):
    crew, _ = clients(station)
    for team, task in (("", "check-in"), ("Alfa", "phonetic-group")):
        reply = crew.post("/hint", json={"team": team, "challenge": task, "index": 0}).get_json()
        assert reply == {"granted": False, "text": "", "cost": 0}
    station.scoreboard.close()
    assert not crew.post("/hint", json={"team": "Alfa", "challenge": "check-in"}).get_json()["granted"]
    assert station.scoreboard.standings() == []

    station.scoreboard.reopen()
    page = crew.get("/?team=Alfa").get_data(as_text=True)
    assert "costs 5 points" in page and "standard acknowledgement" not in page
    assert crew.post("/hint", json={"team": "Alfa", "challenge": "check-in"}).get_json()["cost"] == 5
    assert "standard acknowledgement" in crew.get("/?team=Alfa").get_data(as_text=True)


def test_crew_page_shows_progress_and_attempts(station):
    crew, _ = clients(station)
    crew.post("/submit", data={"team": "Alfa", "challenge": "check-in", "answer": "roger"})
    page = crew.get("/").get_data(as_text=True)  # the name is remembered
    assert "1 of 8 tasks complete" in page and "50 of 950 points" in page
    assert "locked until you complete Phonetic Group and Net Discipline" in page
    crew.post("/submit", data={"team": "Alfa", "challenge": "signal-report", "answer": "59"})
    page = crew.post("/submit", data={
        "team": "Alfa", "challenge": "phonetic-group", "answer": "wrong"}).get_data(as_text=True)
    assert "2 attempts left on this task" in page
    assert '<option value="phonetic-group" selected>' in page


# ------------------------------------------------------------------- resets


def test_three_clean_resets_of_the_whole_challenge(station):
    """Reset, play all eight tasks for 950 points, three times, keeping history."""
    crew, admin = clients(station)
    station.scoreboard.attempt_limit = 0
    runs = []
    for _ in range(3):
        refused = admin.post("/api/scenario", json={"action": "reset", "admin_password": "wrong"})
        assert refused.status_code == 403
        reset = admin.post("/api/scenario", json={"action": "reset", "admin_password": PASSWORD})
        assert reset.status_code == 200
        run_id = reset.get_json()["run_id"]
        runs.append(run_id)
        assert station.scoreboard.standings() == []
        assert station.controller.queue_depth() == 0
        assert crew.get("/api/board?team=Alfa").get_json()["progress"]["solved"] == 0
        for number, (task, answer) in enumerate(WALKTHROUGH):
            result = crew.post("/submit", headers={"Accept": "application/json"}, data={
                "team": "Alfa", "run_id": run_id, "challenge": task, "answer": answer}).get_json()
            assert result["status"] == scoring.CORRECT, task
            assert result["first_blood"] is True
        assert station.scoreboard.standings() == [("Alfa", 950)]
    assert len(set(runs)) == 3
    for run_id in runs:
        report = admin.get(f"/api/admin/after-action?run_id={run_id}").get_json()
        assert [(c["team"], c["score"]) for c in report["crews"]] == [("Alfa", 950)]
    assert admin.get("/api/admin/after-action").get_json()["run_id"] == runs[-1]


def test_a_form_from_before_the_reset_cannot_score(station):
    crew, admin = clients(station)
    admin.post("/api/scenario", json={"action": "reset", "admin_password": PASSWORD})
    page = crew.post("/submit", data={
        "team": "Alfa", "run_id": "", "challenge": "check-in", "answer": "roger"}).get_data(as_text=True)
    assert "from an earlier run" in page
    assert station.scoreboard.standings() == []


def test_self_paced_reset_needs_an_administrator(station):
    crew, _ = clients(station)
    assert crew.post("/api/scenario", json={"action": "reset", "admin_password": PASSWORD}).status_code == 403


def test_a_restart_resumes_the_current_run_and_keeps_scores_from_before_resets(tmp_path):
    first = make_station(tmp_path)
    first.scoreboard.submit("Alfa", "check-in", "roger")
    assert first.scoreboard.standings() == [("Alfa", 50)]  # a database with no reset
    run_id = first.scoreboard.reset_practice()
    first.scoreboard.submit("Bravo", "check-in", "roger")
    first.close()
    second = make_station(tmp_path)
    try:
        assert second.scoreboard.run_id == run_id
        assert second.scoreboard.standings() == [("Bravo", 50)]
        assert ("Alfa", 50) in second.store.standings()
    finally:
        second.close()


def test_earlier_runs_do_not_leak_into_an_unscoped_board(station):
    station.store.record_solve("@0123456789abcdef/Earlier", "check-in", 50, True)
    assert station.scoreboard.standings() == []
    assert station.scoreboard.submit("Alfa", "check-in", "roger").first_blood
    crew, _ = clients(station)
    crew.post("/checkin", data={"team": "@0123456789abcdef/Earlier"})
    assert crew.get("/api/board").get_json()["team"] == "Earlier"


# ---------------------------------------------------------- simulated radio


def test_crews_can_play_demo_messages_and_lose_them_on_reset(station):
    crew, admin = clients(station)
    assert "simulated radio is off" in crew.get("/api/audio").get_json()["notice"]
    station.controller.arm()
    assert "tones" in crew.get("/api/audio").get_json()["notice"]
    crew.post("/checkin", data={"team": "Alfa"})
    station.controller._tick()
    clips = crew.get("/api/audio").get_json()["clips"]
    assert [clip["label"] for clip in clips] == ["checkin-Alfa"]
    assert set(clips[0]) == {"id", "label", "seconds", "at"}  # no text and no path
    audio = crew.get(f"/audio/{clips[0]['id']}.wav")
    assert audio.status_code == 200 and audio.data[:4] == b"RIFF"
    assert crew.get("/audio/999.wav").status_code == 404

    admin.post("/api/scenario", json={"action": "reset", "admin_password": PASSWORD})
    assert crew.get("/api/audio").get_json()["clips"] == []
    assert crew.get(f"/audio/{clips[0]['id']}.wav").status_code == 404
    assert list(station.cfg.transmissions_dir.glob("*.wav"))


@pytest.mark.parametrize("refused", (False, True))
def test_a_message_being_prepared_at_reset_stays_out_of_the_next_run(station, monkeypatch, refused):
    crew, admin = clients(station)
    station.controller.arm()
    station.controller.tx.interlock.min_gap_s = 0  # the pause between messages is not under test
    crew.post("/checkin", data={"team": "Alfa"})
    synthesize = station.controller.tx.speaker.synthesize

    def reset_meanwhile(text):
        monkeypatch.setattr(station.controller.tx.speaker, "synthesize", synthesize)
        assert admin.post("/api/scenario", json={"action": "reset", "admin_password": PASSWORD}).status_code == 200
        station.controller.hold(refused)
        return synthesize(text)

    monkeypatch.setattr(station.controller.tx.speaker, "synthesize", reset_meanwhile)
    station.controller._tick()
    station.controller.hold(False)
    assert crew.get("/api/audio").get_json()["clips"] == []
    assert station.controller._deferred == []  # nor is it tried again later

    crew.post("/checkin", data={"team": "Bravo"})
    station.controller._tick()
    assert [clip["label"] for clip in crew.get("/api/audio").get_json()["clips"]] == ["checkin-Bravo"]


def test_playback_follows_competitor_sign_in(station):
    crew, admin = clients(station)
    admin.post("/admin/competitors", data={"team": "Alfa", "action": "create", "admin_password": PASSWORD})
    for path in ("/api/audio", "/audio/1.wav"):
        assert crew.get(path, headers={"Accept": "application/json"}).status_code == 401
    assert crew.post("/say-again", json={"team": "Alfa", "challenge": "check-in"}).status_code == 401


@pytest.mark.skipif(sys.platform != "win32", reason="Uses the speech engine that ships with Windows")
def test_windows_speech_produces_audio():
    from netcontrol.speech import tts

    assert "sapi" in tts.available_backends()
    quick = tts.build_speaker("sapi", 22050).synthesize("Alfa.")
    longer = tts.build_speaker("sapi", 22050).synthesize("Kilo, India, Lima, Oscar, Hotel, Echo.")
    assert 0.2 < quick.seconds < longer.seconds


def test_windows_speech_command_carries_no_message_text():
    from netcontrol.speech import tts

    command = tts.SapiSpeaker(22050, voice="O'Brien").build_command("'; Remove-Item x", Path("a'b.wav"))
    assert "Remove-Item" not in " ".join(command)
    assert "'O''Brien'" in command[-1] and "'a''b.wav'" in command[-1]


# ------------------------------------------------ simulator truthfulness


def test_each_kind_of_simulator_data_is_named(tmp_path):
    null = simulator.NullSim().health()
    assert (null["source"], null["status"], null["label"]) == (
        "none", "disconnected", "No simulator connected")

    replay = simulator.ReplaySim(simulator.synthetic_circuit())
    replay.poll()
    assert replay.health()["source"] == "synthetic"
    assert "SYNTHETIC" in replay.health()["label"]
    replay.state.at -= 60
    assert replay.health()["status"] == "stale"
    assert "SYNTHETIC" in replay.health()["label"]


def fake_xplane(sock, address, value):
    import struct
    index = next(i for i, name in enumerate(
        (f, d) for f, options in simulator.XPLANE_DATAREFS.items() for d in options) if name[0] == "on_ground")
    sock.sendto(b"RREF," + struct.pack("<if", index, value), address)


def test_xplane_is_not_connected_until_data_arrives_and_resubscribes():
    """A stand-in UDP peer that starts after the station, then goes silent."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as reserve:
        reserve.bind(("127.0.0.1", 0))
        port = reserve.getsockname()[1]
    adapter = simulator.XPlaneUDP(port=port, listen_port=0, stale_after_s=0.3)
    adapter.start()
    try:
        assert adapter.last_error == ""
        assert adapter.health()["status"] == simulator.WAITING
        assert adapter.fresh_on_ground() is None
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as peer:
            peer.bind(("127.0.0.1", port))
            peer.settimeout(5)
            _, address = peer.recvfrom(1024)
            fake_xplane(peer, address, 1.0)
            deadline = time.monotonic() + 3
            while adapter.fresh_on_ground() is None and time.monotonic() < deadline:
                time.sleep(0.01)
            assert adapter.fresh_on_ground() is True
            assert adapter.health()["label"] == "Simulator connected"
        time.sleep(0.4)
        assert adapter.health()["status"] == simulator.STALE
    finally:
        adapter.stop()
    assert adapter.health()["status"] == simulator.DISCONNECTED


def test_synthetic_replay_is_demo_only():
    with pytest.raises(ConfigError, match="synthetic"):
        config.from_dict({"mode": "test", "simulator": {"backend": "replay"}})


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


@pytest.mark.parametrize("fixture", ["circuit", "dropout"])
def test_linked_flight_exercise_completes_on_synthetic_replay(tmp_path, fixture, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(simulator.time, "monotonic", clock)
    station = make_station(tmp_path, clock=clock, exercise="flight-sim",
                           simulator={"backend": "replay", "replay_scenario": fixture})
    waits = set()
    try:
        station.simulator.poll()
        state = station.scoreboard.scenario_command("start", "simulator")
        assert "SYNTHETIC REPLAY" in state["telemetry"]
        for _ in range(400):
            clock.now += 1
            station.simulator.poll()
            state = station.scenario.snapshot()
            waits.add(state["waiting"])
            if state["status"] == "complete":
                break
        assert state["status"] == "complete"
        assert any("airborne" in wait for wait in waits)
        assert ("Waiting for fresh simulator telemetry" in waits) == (fixture == "dropout")
    finally:
        station.close()


def test_linked_timing_without_a_simulator_says_so(tmp_path):
    station = make_station(tmp_path, exercise="flight-sim")
    try:
        with pytest.raises(ValueError, match="No simulator is connected"):
            station.scoreboard.scenario_command("start", "simulator")
    finally:
        station.close()


# ------------------------------------------------- launcher and shutdown


def test_launcher_exercise_choice_keeps_other_settings(tmp_path):
    path = tmp_path / desktop.CONFIG
    path.parent.mkdir()
    path.write_text('# Mine\nmode = "demo"\nchallenges_file = "challenges.yaml"\n[server]\nport = 8765\n',
                    encoding="utf-8")
    with pytest.raises(updates.UpdateError, match="not found"):
        desktop.set_exercise(tmp_path, "")
    (path.parent / "challenges.yaml").write_text(CHALLENGES.read_text(encoding="utf-8"), encoding="utf-8")
    for exercise in desktop.EXERCISES:
        desktop.set_exercise(tmp_path, exercise)
        cfg = desktop.demo_config(tmp_path)
        assert (cfg.exercise, cfg.server.port) == (exercise, 8765)
    assert path.read_text(encoding="utf-8").startswith("# Mine\n")
    with pytest.raises(updates.UpdateError):
        desktop.set_exercise(tmp_path, "made-up")
    assert set(desktop.EXERCISES) == {"", *config.EXERCISE_TITLES}

    desktop.set_exercise(tmp_path, "")
    desktop.set_demo_password(tmp_path, PASSWORD)
    assert desktop.demo_config(tmp_path).exercise == ""


def test_a_fixed_revision_can_replace_one_that_would_not_install(tmp_path, monkeypatch):
    """A failed update keeps scores and settings, and is not a dead end."""
    remote, checkout = tmp_path / "remote", tmp_path / "workstation"

    def git(folder, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Demo", "-c", "user.email=demo@example.invalid", *map(str, args)],
            cwd=folder, text=True, stderr=subprocess.STDOUT).strip()

    def publish(text):
        (remote / "installs.txt").write_text(text, encoding="utf-8")
        git(remote, "add", ".")
        git(remote, "commit", "-m", text)

    git(tmp_path, "init", "-b", "main", remote)
    (remote / ".gitignore").write_text("var/\nconfig/station.toml\n", encoding="utf-8")
    publish("yes")
    git(tmp_path, "clone", remote, checkout)
    kept = {checkout / "config/station.toml": "mine", checkout / "var/netcontrol.sqlite3": "scores"}
    for path, text in kept.items():
        path.parent.mkdir()
        path.write_text(text, encoding="utf-8")

    real_run = subprocess.run

    def run(args, **kwargs):
        if args[0] == "python-under-test":
            if (checkout / "installs.txt").read_text(encoding="utf-8") != "yes":
                raise subprocess.CalledProcessError(1, args)
            return None
        return real_run(args, **kwargs)

    monkeypatch.setattr(updates, "validate_checkout", lambda root: None)
    monkeypatch.setattr(updates.subprocess, "run", run)
    publish("no")
    with pytest.raises(updates.UpdateError, match="Repair installation"):
        updates.prepare(checkout, "python-under-test", updates.check(checkout))
    with pytest.raises(updates.UpdateError):
        updates.prepare(checkout, "python-under-test")  # repairing the same revision cannot help
    assert updates.recovery_marker(checkout).exists()

    publish("yes")
    revision = updates.check(checkout)
    launcher = desktop.Launcher.__new__(desktop.Launcher)
    launcher.busy = launcher.checking = False
    launcher.maintenance_open, launcher.revision, launcher.start_deadline = True, revision, None
    launcher.station = desktop.StationProcess(checkout)
    states = {}
    for name in ("check", "maintenance", "update", "repair", "exercise", "start", "stop"):
        setattr(launcher, name + "_button", type("Button", (), {
            "configure": lambda self, state, name=name: states.__setitem__(name, state)})())
    monkeypatch.setattr(desktop, "ROOT", checkout)
    launcher.refresh_buttons()
    assert states["update"] == "normal" and states["start"] == "disabled"

    updates.prepare(checkout, "python-under-test", revision)
    assert not updates.recovery_marker(checkout).exists()
    assert {path: path.read_text(encoding="utf-8") for path in kept} == kept


def test_launch_scripts_repair_a_missing_config_editor():
    """The launcher edits the station file with tomlkit on the first run."""
    for script in ("launch.sh", "launch-windows.cmd"):
        assert "tomlkit" in (ROOT / script).read_text(encoding="utf-8")


@pytest.mark.skipif(os.name == "nt", reason="Windows stops the station through its own signals")
def test_a_service_stop_closes_the_station_cleanly(tmp_path):
    with socket.socket() as reserve:
        reserve.bind(("127.0.0.1", 0))
        port = reserve.getsockname()[1]
    path = tmp_path / "station.toml"
    path.write_text(f'mode = "demo"\nexercise = "atc"\ndata_dir = "var"\n[server]\nport = {port}\n'
                    '[speech]\ntts_backend = "tone"\n', encoding="utf-8")
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    child = subprocess.Popen([sys.executable, "-m", "netcontrol", "serve", "--config", str(path)],
                             env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        for _ in range(150):
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", port)) == 0:
                    break
            time.sleep(0.1)
        child.send_signal(signal.SIGTERM)
        output, _ = child.communicate(timeout=15)
    finally:
        if child.poll() is None:
            child.kill()
    assert child.returncode == 0, output
