"""Acceptance tests for the automatic exercise, including run isolation."""

from contextlib import ExitStack
from tempfile import TemporaryDirectory
from importlib.util import find_spec
import unittest

from netcontrol import config, simulator
from netcontrol.ctf.scoring import CLOSED, CORRECT, LOCKED
from netcontrol.scenario import PACKS, ScenarioRun
from netcontrol.station import build_station


class Clock:
    now = 0.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class SimFeed:
    ground = True

    def fresh_on_ground(self):
        return self.ground


class ScenarioTest(unittest.TestCase):
    def test_all_rehearsal_tracks_release_each_cue_once(self):
        for exercise, cues in PACKS.items():
            with self.subTest(exercise=exercise):
                clock = Clock()
                run = ScenarioRun(exercise, simulator.NullSim(), clock=clock)
                self.assertEqual(run.snapshot()["cues"], [])
                run.command("start")
                for index, cue in enumerate(cues, 1):
                    if index > 1:
                        clock.advance(cue.after - 1)
                        self.assertEqual(len(run.snapshot()["cues"]), index - 1)
                        clock.advance(1)
                    self.assertEqual(len(run.snapshot()["cues"]), index)
                    self.assertEqual(run.snapshot()["cues"][-1]["title"], cue.title)
                self.assertEqual(run.snapshot()["status"], "complete")
                self.assertEqual(run.radio_unavailable(), exercise in ("atc", "flight-sim"))
                run.command("stop")
                self.assertFalse(run.radio_unavailable())

    def test_linked_cues_wait_for_airborne_ground_and_freshness(self):
        clock = Clock()
        feed = SimFeed()
        run = ScenarioRun("flight-sim", feed, clock=clock)
        feed.ground = None
        with self.assertRaisesRegex(ValueError, "fresh simulator"):
            run.command("start", "simulator")
        feed.ground = True
        run.command("start", "simulator")
        clock.advance(20)
        self.assertIn("airborne", run.snapshot()["waiting"])
        feed.ground = None
        clock.advance(120)
        self.assertIn("fresh", run.snapshot()["waiting"])
        self.assertEqual(run.snapshot()["elapsed"], 20)
        feed.ground = False
        self.assertEqual(len(run.snapshot()["cues"]), 2)
        clock.advance(30)
        self.assertIn("on the ground", run.snapshot()["waiting"])
        feed.ground = True
        self.assertEqual(run.snapshot()["cues"][-1]["signal"], "Steady red")

    def test_scores_pause_stop_and_reset_are_isolated(self):
        clock = Clock()
        with TemporaryDirectory() as directory, ExitStack() as cleanup:
            cfg = config.from_dict({
                "exercise": "atc", "data_dir": directory,
                "audio": {"output_backend": "null"},
                "speech": {"tts_backend": "tone"},
            })
            station = build_station(cfg, realtime=False, clock=clock)
            cleanup.callback(station.close)
            board = station.scoreboard
            run = board.scenario
            start = PACKS["atc"][0].challenge
            later = PACKS["atc"][1].challenge
            self.assertEqual(board.submit("Crew", start, "N172SP").status, CLOSED)
            run_id = board.scenario_command("start", "rehearsal")["run_id"]
            self.assertEqual(board.submit("Crew", start, "N172SP", run_id).status, CORRECT)
            self.assertEqual(board.submit("Crew", later, "hold position", run_id).status, LOCKED)
            self.assertEqual([row["id"] for row in board.board_for("Crew")], [start])
            board.scenario_command("pause", "")
            clock.advance(300)
            self.assertEqual(run.snapshot()["elapsed"], 0)
            self.assertEqual(board.submit("Crew", later, "hold position", run_id).status, CLOSED)
            board.scenario_command("resume", "")
            run.tick()
            clock.advance(20)
            self.assertEqual(board.submit("Crew", later, "hold position", run_id).status, CORRECT)
            board.scenario_command("stop", "")
            self.assertEqual(board.standings(), [("Crew", 250)])
            board.scenario_command("reset", "")
            new_id = board.scenario_command("start", "rehearsal")["run_id"]
            self.assertNotEqual(new_id, run_id)
            self.assertEqual(board.standings(), [])
            self.assertEqual(board.submit("Crew", start, "N172SP", run_id).status, CLOSED)
            self.assertTrue(board.submit("Crew", start, "N172SP", new_id).first_blood)

    def test_partial_simulator_updates_do_not_restore_stale_ground_signal(self):
        adapter = simulator.XPlaneUDP()
        adapter.status = simulator.CONNECTED
        adapter.updates = 1
        self.assertIsNone(adapter.fresh_on_ground())
        adapter._ground_sample = (0.0, True)
        self.assertIsNone(adapter.fresh_on_ground())

    @unittest.skipUnless(find_spec("flask"), "Flask is required for the web smoke test")
    def test_web_workflow_requires_operator_and_updates_board(self):
        from netcontrol.auth import hash_password
        from netcontrol.server.app import create_app

        clock = Clock()
        with TemporaryDirectory() as directory:
            cfg = config.from_dict({
                "exercise": "atc", "data_dir": directory,
                "admin": {"admin_password_hash": hash_password("scenario-test-admin"),
                          "operator_password_hash": hash_password("scenario-test-operator")},
                "audio": {"output_backend": "null"},
                "speech": {"tts_backend": "tone"},
            })
            station = build_station(cfg, realtime=False, clock=clock)
            try:
                app = create_app(
                    cfg, station.controller, station.scoreboard, station.store,
                    atc=station.atc, simulator=station.simulator, station=station,
                )
                with app.test_client() as client:
                    self.assertEqual(client.post("/api/scenario", json={"action": "start"}).status_code, 403)
                    self.assertEqual(client.get("/api/board").get_json()["board"], [])
                    self.assertEqual(client.post("/login", data={
                        "role": "admin", "password": "scenario-test-admin",
                    }).status_code, 302)
                    state = client.post("/api/scenario", json={"action": "start"}).get_json()
                    self.assertEqual(state["status"], "running")
                    self.assertEqual(len(client.get("/api/board?team=Crew").get_json()["board"]), 1)
                    self.assertIn(b"Automatic exercise", client.get("/admin").data)
                    self.assertIn(b"Exercise cues", client.get("/?team=Crew").data)
                    self.assertEqual(client.post("/submit", data={
                        "team": "Crew", "run_id": state["run_id"], "challenge": PACKS["atc"][0].challenge,
                        "answer": "N172SP",
                    }, headers={"Accept": "application/json"}).get_json()["status"], CORRECT)
                    clock.advance(20)
                    self.assertEqual(len(client.get("/api/scenario").get_json()["cues"]), 2)
                    clock.advance(30)
                    self.assertEqual(client.get("/api/scenario").get_json()["status"], "complete")
                    self.assertEqual(client.post("/api/atc/say", json={"heard": "radio check"}).get_json()["reason"],
                                     "exercise_radio_unavailable")
                    self.assertEqual(client.post("/api/scenario", json={"action": "stop"}).status_code, 200)
                    operator = app.test_client()
                    operator.post("/login", data={"role": "operator", "password": "scenario-test-operator"})
                    self.assertEqual(operator.post("/api/scenario", json={"action": "reset"}).status_code, 403)
                    self.assertEqual(client.post("/api/scenario", json={"action": "reset"}).status_code, 403)
                    reset = client.post("/api/scenario", json={
                        "action": "reset", "admin_password": "scenario-test-admin",
                    })
                    self.assertEqual(reset.status_code, 200)
                    self.assertEqual(station.store.solves()[0]["points"], 100)
            finally:
                station.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
