"""Hardware-free checks for exercise packs, scoring and simulator health."""

from tempfile import TemporaryDirectory
import time
import unittest

from netcontrol import config, simulator
from netcontrol.ctf.scoring import CORRECT, LOCKED
from netcontrol.errors import ConfigError
from netcontrol.station import build_station


class ExerciseTest(unittest.TestCase):
    def test_all_packs_unlock_in_order_with_isolated_scores(self):
        answers = {
            "atc": ("n172sp", "hold position", "stop"),
            "flight-sim": ("parked", "engine fire", "stop", "stale"),
            "cyber-defense": ("verify", "stand a", "stale", "quarantine"),
            "cyber-resilience": ("verify", "technician", "quarantined", "verified recovery"),
        }
        with TemporaryDirectory() as directory:
            databases = set()
            for name, expected_answers in answers.items():
                with self.subTest(exercise=name):
                    cfg = config.from_dict({
                        "mode": "demo", "exercise": name, "data_dir": directory,
                        "timed_scenarios": False,
                        "audio": {"output_backend": "null"},
                        "speech": {"tts_backend": "tone"},
                    })
                    databases.add(cfg.database_path)
                    station = build_station(cfg, realtime=False)
                    try:
                        self.assertFalse(cfg.mode_spec.may_key)
                        cards = list(station.challenges)
                        self.assertEqual(len(cards), len(expected_answers))
                        self.assertEqual(station.scoreboard.available_for("Crew"), cards[:1])
                        self.assertEqual(
                            station.scoreboard.submit("Crew", cards[-1].id, "early").status, LOCKED
                        )
                        for card, answer in zip(cards, expected_answers):
                            self.assertFalse(card.on_the_air)
                            self.assertEqual(
                                station.scoreboard.submit("Crew", card.id, answer).status, CORRECT
                            )
                        self.assertEqual(station.store.solved_ids("Crew"), {card.id for card in cards})
                        self.assertEqual(station.scoreboard.available_for("Other Crew"), cards[:1])
                    finally:
                        station.close()
            self.assertEqual(len(databases), 4)

    def test_named_exercises_require_demo_and_known_name(self):
        for mode in ("test", "live"):
            with self.subTest(mode=mode), self.assertRaisesRegex(ConfigError, "require Demo"):
                config.from_dict({"mode": mode, "exercise": "atc"})
        with self.assertRaisesRegex(ConfigError, "exercise should be atc"):
            config.from_dict({"exercise": "../unexpected"})
        self.assertEqual(config.from_dict({"challenges_file": "custom.yaml"}).challenges_file, "custom.yaml")

    def test_replay_health_distinguishes_fresh_and_stale(self):
        replay = simulator.ReplaySim([simulator.AircraftState(on_ground=True, groundspeed_kt=0)])
        self.assertEqual(replay.poll().phase(), "parked")
        self.assertEqual(replay.health()["status"], simulator.CONNECTED)
        replay.current().at = time.monotonic() - 10
        self.assertEqual(replay.health()["status"], simulator.STALE)
        self.assertEqual(simulator.NullSim().health()["status"], simulator.DISCONNECTED)


if __name__ == "__main__":
    unittest.main(verbosity=2)
