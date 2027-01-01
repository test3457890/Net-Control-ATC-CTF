"""Tests for the role-based cyber-resilience exercise, rubric, and after-action report."""

from __future__ import annotations

from contextlib import ExitStack
from importlib.util import find_spec
import re
from tempfile import TemporaryDirectory
import unittest

from netcontrol import config, resilience
from netcontrol.ctf.scoring import CLOSED, CORRECT, INCORRECT, LOCKED
from netcontrol.errors import ConfigError
from netcontrol.scenario import PACKS, ScenarioRun
from netcontrol.station import build_station


class Clock:
    now = 0.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class CyberResilienceTest(unittest.TestCase):
    def test_inventory_covers_all_builtin_exercises(self):
        self.assertEqual(set(resilience.EXERCISE_INVENTORY), set(config.EXERCISE_TITLES))
        self.assertEqual(set(config.EXERCISE_TITLES), set(PACKS))
        for key, item in resilience.EXERCISE_INVENTORY.items():
            self.assertTrue(item["non_operational"], key)
            self.assertTrue(item["roles_covered"], key)

    def test_pack_requires_demo_mode_and_releases_cues_deterministically(self):
        for mode in ("test", "live"):
            with self.subTest(mode=mode), self.assertRaisesRegex(ConfigError, "require Demo"):
                config.from_dict({"mode": mode, "exercise": "cyber-resilience"})

        clock = Clock()
        with TemporaryDirectory() as directory, ExitStack() as cleanup:
            cfg = config.from_dict({
                "mode": "demo",
                "exercise": "cyber-resilience",
                "data_dir": directory,
                "audio": {"output_backend": "null"},
                "speech": {"tts_backend": "tone"},
            })
            station = build_station(cfg, realtime=False, clock=clock)
            cleanup.callback(station.close)
            self.assertFalse(cfg.mode_spec.may_key)

            run = station.scoreboard.scenario
            board = station.scoreboard
            cues = PACKS["cyber-resilience"]
            self.assertEqual(len(cues), 4)

            self.assertEqual(board.submit("Crew Alpha", cues[0].challenge, "verify").status, CLOSED)
            run_id = board.scenario_command("start", "rehearsal")["run_id"]
            self.assertEqual(board.submit("Crew Alpha", cues[1].challenge, "technician", run_id).status, LOCKED)

            # First attempt wrong to test demonstrated_with_retries on controller role.
            self.assertEqual(board.submit("Crew Alpha", cues[0].challenge, "clear it", run_id).status, INCORRECT)
            self.assertEqual(board.submit("Crew Alpha", cues[0].challenge, "verify", run_id).status, CORRECT)

            clock.advance(cues[1].after)
            self.assertEqual(board.submit("Crew Alpha", cues[1].challenge, "technician", run_id).status, CORRECT)

            clock.advance(cues[2].after)
            self.assertEqual(board.submit("Crew Alpha", cues[2].challenge, "quarantined", run_id).status, CORRECT)

            clock.advance(cues[3].after)
            self.assertEqual(board.submit("Crew Alpha", cues[3].challenge, "verified recovery", run_id).status, CORRECT)

            self.assertEqual(run.snapshot()["status"], "complete")
            self.assertFalse(run.radio_unavailable())

            report = resilience.build_after_action_report(cfg, station.store, board, run)
            self.assertTrue(report["synthetic_only"])
            self.assertFalse(report["operational_readiness_claimed"])
            self.assertTrue(report["qualified_instructor_review_required"])
            self.assertEqual(report["run_id"], run_id)
            self.assertEqual(len(report["cue_log"]), 4)
            self.assertEqual(len(report["crews"]), 1)

            crew = report["crews"][0]
            self.assertEqual(crew["team"], "Crew Alpha")
            self.assertEqual(crew["score"], 750)
            self.assertEqual(crew["incorrect_attempts"], 1)
            self.assertEqual(crew["roles"]["controller"]["status"], "demonstrated_with_retries")
            self.assertEqual(crew["roles"]["technician"]["status"], "demonstrated")
            self.assertEqual(crew["roles"]["management"]["status"], "demonstrated")

            # Reset starts next crew at zero while historical run stays retrievable.
            board.scenario_command("stop", "")
            board.scenario_command("reset", "")
            new_run_id = board.scenario_command("start", "rehearsal")["run_id"]
            self.assertNotEqual(new_run_id, run_id)
            self.assertEqual(board.standings(), [])
            self.assertEqual(
                board.submit("Crew Alpha", cues[0].challenge, "verify", run_id).status,
                CLOSED,
            )

            historical = resilience.build_after_action_report(
                cfg, station.store, board, run, run_id=run_id
            )
            self.assertEqual(historical["run_id"], run_id)
            self.assertEqual(historical["scenario_status"], "historical")
            self.assertEqual(historical["crews"][0]["score"], 750)
            self.assertIn(run_id, historical["available_run_ids"])

            # Partial crew in new run evaluates unfinished roles separately.
            self.assertEqual(
                board.submit("Crew Alpha", cues[0].challenge, "verify", new_run_id).status,
                CORRECT,
            )
            current = resilience.build_after_action_report(cfg, station.store, board, run)
            self.assertEqual(current["run_id"], new_run_id)
            cur_crew = current["crews"][0]
            self.assertEqual(cur_crew["score"], 150)
            self.assertEqual(cur_crew["roles"]["controller"]["status"], "not_yet_demonstrated")
            self.assertEqual(cur_crew["roles"]["technician"]["status"], "not_yet_demonstrated")
            self.assertEqual(cur_crew["roles"]["management"]["status"], "not_yet_demonstrated")

            md = resilience.format_after_action_markdown(historical)
            self.assertIn("# After-Action Report: Cedar Ground Cyber Resilience", md)
            self.assertIn("`demonstrated_with_retries`", md)
            self.assertIn("`demonstrated`", md)
            self.assertNotIn("flag_regex", md)

    def test_briefing_and_debrief_exclude_answers(self):
        briefing = resilience.get_briefing("cyber-resilience")
        debrief = resilience.get_debrief("cyber-resilience")
        blob = repr(briefing) + repr(debrief)
        self.assertNotIn("flag_regex", blob)
        self.assertNotIn("resilience-diagnose", blob)
        self.assertEqual([r["id"] for r in briefing["roles"]], ["controller", "technician", "management"])
        self.assertEqual([r["id"] for r in debrief["roles"]], ["controller", "technician", "management"])

    @unittest.skipUnless(find_spec("flask"), "Flask is required for web route tests")
    def test_after_action_routes_auth_csp_and_spoiler_isolation(self):
        from netcontrol.auth import hash_password
        from netcontrol.server.app import create_app

        clock = Clock()
        with TemporaryDirectory() as directory:
            cfg = config.from_dict({
                "mode": "demo",
                "exercise": "cyber-resilience",
                "data_dir": directory,
                "admin": {
                    "admin_password_hash": hash_password("resilience-admin-pass"),
                    "operator_password_hash": hash_password("resilience-operator-pass"),
                },
                "audio": {"output_backend": "null"},
                "speech": {"tts_backend": "tone"},
            })
            station = build_station(cfg, realtime=False, clock=clock)
            try:
                app = create_app(
                    cfg, station.controller, station.scoreboard, station.store,
                    atc=station.atc, simulator=station.simulator, station=station,
                )
                with app.test_client() as anon:
                    self.assertIn(anon.get("/admin/after-action").status_code, (302, 403))
                    self.assertIn(anon.get("/api/admin/after-action").status_code, (302, 401, 403))

                    crew_html = anon.get("/?team=Crew%20One").get_data(as_text=True)
                    self.assertIn("Role briefing and participant debrief", crew_html)
                    self.assertNotIn("flag_regex", crew_html)
                    self.assertNotIn("resilience-admin-pass", crew_html)
                    self.assertIsNone(re.search(r'\sstyle\s*=', crew_html, re.IGNORECASE))
                    self.assertIsNone(re.search(r'<script(?![^>]*\bsrc=)', crew_html, re.IGNORECASE))

                    board_json = anon.get("/api/board?team=Crew%20One").get_data(as_text=True)
                    self.assertNotIn("flag_regex", board_json)
                    self.assertNotIn("flag_sha256", board_json)

                with app.test_client() as operator:
                    operator.post("/login", data={"role": "operator", "password": "resilience-operator-pass"})
                    html_denied = operator.get("/admin/after-action")
                    self.assertEqual(html_denied.status_code, 302)
                    self.assertIn("/login", html_denied.headers.get("Location", ""))
                    self.assertEqual(operator.get("/api/admin/after-action").status_code, 403)

                with app.test_client() as admin:
                    self.assertEqual(
                        admin.post("/login", data={"role": "admin", "password": "resilience-admin-pass"}).status_code,
                        302,
                    )
                    started = admin.post("/api/scenario", json={"action": "start"}).get_json()
                    run_id = started["run_id"]
                    admin.post("/submit", data={
                        "team": "Crew One",
                        "run_id": run_id,
                        "challenge": "resilience-recognize",
                        "answer": "verify",
                    })

                    admin_html = admin.get("/admin").get_data(as_text=True)
                    self.assertIn("Open after-action report", admin_html)
                    self.assertIn('aria-live="polite"', admin_html)
                    self.assertIsNone(re.search(r'\sstyle\s*=', admin_html, re.IGNORECASE))
                    self.assertIsNone(re.search(r'<script(?![^>]*\bsrc=)', admin_html, re.IGNORECASE))

                    aar_resp = admin.get("/admin/after-action")
                    self.assertEqual(aar_resp.status_code, 200)
                    aar_html = aar_resp.get_data(as_text=True)
                    self.assertIn("Crew One", aar_html)
                    self.assertIn("Training boundary", aar_html)
                    self.assertIsNone(re.search(r'\sstyle\s*=', aar_html, re.IGNORECASE))
                    self.assertIsNone(re.search(r'<script(?![^>]*\bsrc=)', aar_html, re.IGNORECASE))

                    api_json = admin.get("/api/admin/after-action").get_json()
                    self.assertEqual(api_json["run_id"], run_id)
                    self.assertEqual(api_json["crews"][0]["team"], "Crew One")
                    self.assertEqual(api_json["crews"][0]["score"], 150)

                    md_resp = admin.get("/api/admin/after-action?format=md")
                    self.assertEqual(md_resp.status_code, 200)
                    self.assertIn("attachment", md_resp.headers.get("Content-Disposition", ""))
                    md_text = md_resp.get_data(as_text=True)
                    self.assertIn("Crew One", md_text)
                    self.assertNotIn("resilience-admin-pass", md_text)

                    # Header-injection resilience check on run_id filename.
                    evil_md = admin.get('/api/admin/after-action?format=md&run_id=bad"name;x')
                    self.assertEqual(evil_md.status_code, 200)
                    cd = evil_md.headers.get("Content-Disposition", "")
                    self.assertIn('filename="after-action-cyber-resilience-badnamex.md"', cd)
            finally:
                station.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
