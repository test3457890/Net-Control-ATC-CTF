"""Hardware-free pilot acceptance checks. Run this file directly."""

from tempfile import TemporaryDirectory
import unittest

from netcontrol import atc, config, flightplan
from netcontrol.errors import ConfigError
from netcontrol.net.messages import atc as atc_message
from netcontrol.radio.transmitter import build_transmitter


class PilotDemoTest(unittest.TestCase):
    def setUp(self):
        self.directory = self.enterContext(TemporaryDirectory())
        self.settings = {
            "mode": "demo",
            "data_dir": self.directory,
            "speech": {"tts_backend": "tone"},
            "audio": {"output_backend": "null", "roger_beep": False},
            "transmit": {"min_gap_s": 0, "require_arming": False},
            "atc": {"enabled": True, "demo_ground_exercise": True},
        }
        self.plans = flightplan.FlightPlanStore()
        for callsign in ("N172SP", "N127SP"):
            plan = self.plans.submit(flightplan.parse({
                "callsign": callsign,
                "aircraft_type": "C172",
                "rules": "VFR",
                "departure": "ZCDA",
                "destination": "ZPNB",
                "cruise_altitude_ft": 7500,
                "souls_on_board": 2,
            }))
            self.plans.set_status(plan.plan_id, flightplan.ACCEPTED)

    def test_callsign_correction_and_hold_through_demo_audio(self):
        cfg = config.from_dict(self.settings)
        controller = atc.build_controller(cfg, self.plans)
        tx = build_transmitter(cfg, realtime=False)
        self.addCleanup(tx.close)
        pilot = "November One Seven Two Sierra Papa"
        other = "November One Two Seven Sierra Papa"
        exchanges = (
            ("Cedar Ground, N127SP or N172SP, ready to taxi", "Cedar Ground, say call sign."),
            (f"N127SP, correction, {pilot}, ready to taxi", f"{pilot}, hold position."),
            ("N127SP, holding position", f"{other}, say again."),
            ("N172SP, roger", f"{pilot}, read back hold instructions."),
            ("N172SP, holding position then crossing", f"{pilot}, read back hold instructions."),
            ("N172SP, say again", f"{pilot}, hold position."),
            (f"Holding position, {pilot}", f"{pilot}, Cedar Ground, roger."),
            ("N172SP, holding position", f"{pilot}, say again."),
        )
        for heard, expected in exchanges:
            with self.subTest(heard=heard):
                reply = controller.respond(heard)
                self.assertTrue(reply.allowed)
                self.assertEqual(reply.text, expected)
                message = atc_message(reply.text)
                record = tx.transmit(message.text, kind=message.kind)
                self.assertTrue(record.sent, record)
                self.assertEqual(record.spoken_text, expected)
                self.assertGreater(record.seconds, 0)
                self.assertFalse(cfg.mode_spec.may_key)
                self.assertFalse(tx.keyed)

    def test_fresh_station_drops_pending_readback(self):
        cfg = config.from_dict(self.settings)
        controller = atc.build_controller(cfg, self.plans)
        self.assertEqual(controller.respond("N172SP ready to taxi").intent, "hold_position")
        with TemporaryDirectory() as fresh_directory:
            fresh_cfg = config.from_dict({**self.settings, "data_dir": fresh_directory})
            fresh = atc.build_controller(fresh_cfg, self.plans)
            self.assertEqual(fresh.respond("N172SP holding position").intent, "say_again")

    def test_default_controller_stands_by(self):
        cfg = config.from_dict({"mode": "demo", "data_dir": self.directory})
        self.assertEqual(
            atc.build_controller(cfg, self.plans).respond("N172SP ready to taxi").intent,
            "standby",
        )

    def test_other_modes_reject_ground_exercise(self):
        for mode in ("test", "live"):
            with self.subTest(mode=mode), self.assertRaisesRegex(ConfigError, "requires Demo"):
                config.from_dict({**self.settings, "mode": mode})


if __name__ == "__main__":
    unittest.main(verbosity=2)
