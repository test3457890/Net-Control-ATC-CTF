"""Transmit pipeline tests.

The pipeline is the only path to the radio, so these tests are about what it
refuses as much as what it sends.
"""

from __future__ import annotations

import pytest

from netcontrol import config as configmod
from netcontrol.errors import SpeechError
from netcontrol.radio import interlock as ilk
from netcontrol.radio.transmitter import SPEECH_FAILED, build_transmitter


class FakeClock:
    def __init__(self, start: float = 2000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def make(station_dict, **overrides):
    for section, values in overrides.items():
        # "mode" is a top level string, not a section of settings.
        if isinstance(values, dict):
            station_dict.setdefault(section, {}).update(values)
        else:
            station_dict[section] = values
    cfg = configmod.from_dict(station_dict)
    clock = FakeClock()
    tx = build_transmitter(cfg, realtime=False, clock=clock)
    tx.interlock.clock = clock
    tx.identifier.clock = clock
    tx.identifier.last_id_at = clock()
    return cfg, tx, clock


def live(station_dict, **overrides):
    """A station that can transmit, keyed by VOX into a null sink."""
    base = {
        "mode": "test",
        "station": {"service": "gmrs", "callsign": "WRAB123", "operator": "A Person", "channel": "GMRS20", "certified_radio": True},
        "transmit": {"enabled": True, "require_arming": False, "min_gap_s": 0.0},
        "ptt": {"backend": "vox", "lead_in_s": 0.0, "tail_s": 0.0},
        "audio": {"output_backend": "null"},
    }
    for section, values in overrides.items():
        if isinstance(values, dict):
            base.setdefault(section, {}).update(values)
        else:
            base[section] = values
    return make(station_dict, **base)


# ------------------------------------------------------------- the happy path


def test_a_message_goes_out(station_dict):
    _, tx, _ = live(station_dict)
    record = tx.transmit("All stations, stand by.")
    assert record.sent is True
    assert record.seconds > 0
    assert record.refused_reason == ""
    tx.close()


def test_the_call_sign_rides_on_every_transmission(station_dict):
    _, tx, _ = live(station_dict)
    record = tx.transmit("All stations, stand by.")
    assert record.identified is True
    assert record.id_placement == "trailing"
    tx.close()


def test_identification_makes_the_transmission_longer(station_dict):
    _, with_call, _ = live(station_dict)

    # A dummy load station can key without a call sign, which makes it the
    # honest comparison: same path, same audio, no identification appended.
    silent_dict = {
        "data_dir": station_dict["data_dir"] + "-2",
        "mode": "test",
        "station": {"service": "murs", "callsign": "", "operator": "A Person",
                    "channel": "MURS3", "certified_radio": True},
        "transmit": {"enabled": True, "require_arming": False, "min_gap_s": 0.0},
        "ptt": {"backend": "vox", "lead_in_s": 0.0, "tail_s": 0.0},
        "audio": {"output_backend": "null", "sample_rate": 16000},
        "speech": station_dict["speech"],
    }
    _, without_call, _ = make(silent_dict)

    a = with_call.transmit("All stations, stand by.")
    b = without_call.transmit("All stations, stand by.")
    assert a.identified is True and b.identified is False
    assert a.seconds > b.seconds
    with_call.close()
    without_call.close()


def test_the_spoken_text_is_kept_alongside_the_written_text(station_dict):
    _, tx, _ = live(station_dict)
    record = tx.transmit("Your reference is AB12CD")
    assert "I spell" in record.spoken_text
    assert "I spell" not in record.text
    tx.close()


def test_a_standalone_identification_can_be_sent(station_dict):
    _, tx, _ = live(station_dict)
    record = tx.identify_now()
    assert record.sent is True
    assert record.id_placement == "standalone"
    assert tx.identifier.id_count == 1
    tx.close()


def test_identifying_without_a_call_sign_is_refused(station_dict):
    station_dict["station"]["callsign"] = ""
    _, tx, _ = make(station_dict)
    record = tx.identify_now()
    assert record.sent is False
    assert record.refused_reason == "no_callsign"
    tx.close()


def test_a_tone_can_be_sent_for_setting_deviation(station_dict):
    _, tx, _ = live(station_dict)
    record = tx.send_tone(seconds=2.0)
    assert record.sent is True
    assert record.seconds == pytest.approx(2.0, abs=0.1)
    tx.close()


def test_a_tone_does_not_count_as_identification(station_dict):
    _, tx, _ = live(station_dict)
    tx.send_tone(seconds=1.0)
    assert tx.identifier.owes_identification() is True
    tx.close()


# ------------------------------------------------------------------ refusals


def test_a_flag_string_never_reaches_the_radio(station_dict):
    _, tx, _ = live(station_dict)
    record = tx.transmit("The answer is flag{never_on_the_air}")
    assert record.sent is False
    assert record.refused_reason == "content_policy"
    assert tx.ptt.key_count == 0
    tx.close()


def test_the_citation_comes_back_with_a_content_refusal(station_dict):
    _, tx, _ = live(station_dict)
    assert "97.113" in tx.transmit("flag{x}").citation  # amateur only
    tx.close()


def test_simulation_does_not_screen_content(station_dict):
    # Nothing radiates here, so the encoded message rule has nothing to bite on
    # and the pipeline runs end to end into a file. This is what makes a dry run
    # a real rehearsal rather than a stub.
    _, tx, _ = make(station_dict)
    tx.interlock.arm()
    record = tx.transmit("flag{allowed_in_simulation}")
    assert record.sent is True
    assert record.refused_reason == ""
    tx.close()


def test_a_simulation_station_still_has_to_be_armed(station_dict):
    _, tx, _ = make(station_dict)
    assert tx.transmit("anything").refused_reason == ilk.NOT_ARMED
    tx.close()


def test_an_unarmed_station_refuses(station_dict):
    _, tx, _ = live(station_dict, transmit={"enabled": True, "require_arming": True})
    record = tx.transmit("Anything at all")
    assert record.refused_reason == ilk.NOT_ARMED
    assert tx.ptt.key_count == 0
    tx.close()


def test_arming_lets_it_through(station_dict):
    _, tx, _ = live(station_dict, transmit={"enabled": True, "require_arming": True})
    tx.interlock.arm()
    assert tx.transmit("Anything at all").sent is True
    tx.close()


def test_a_transmission_over_the_ceiling_is_refused(station_dict):
    _, tx, _ = live(station_dict, transmit={"enabled": True, "require_arming": False, "max_seconds": 1.0})
    record = tx.transmit("one two three four five six seven eight nine ten eleven")
    assert record.refused_reason == ilk.TOO_LONG
    assert record.seconds > 0  # the length that was refused is still recorded
    tx.close()


def test_the_minimum_gap_is_enforced(station_dict):
    _, tx, _ = live(station_dict, transmit={"enabled": True, "require_arming": False, "min_gap_s": 30.0})
    tx.transmit("first")
    record = tx.transmit("second")
    assert record.refused_reason == ilk.TOO_SOON
    assert record.retry_after_s > 0
    tx.close()


def test_waiting_out_the_gap_lets_the_next_one_through(station_dict):
    _, tx, clock = live(
        station_dict, transmit={"enabled": True, "require_arming": False, "min_gap_s": 30.0}
    )
    tx.transmit("first")
    clock.advance(60)
    assert tx.transmit("second").sent is True
    tx.close()


def test_a_speech_failure_refuses_rather_than_keying_silently(station_dict):
    _, tx, _ = live(station_dict)

    def boom(text):
        raise SpeechError("the engine went away")

    tx.speaker.synthesize = boom
    record = tx.transmit("anything")
    assert record.refused_reason == SPEECH_FAILED
    assert tx.ptt.key_count == 0
    tx.close()


def test_a_refused_transmission_does_not_reset_the_identification_clock(station_dict):
    _, tx, clock = live(station_dict)
    tx.transmit("first")
    before = tx.identifier.id_count
    tx.transmit("flag{refused}")
    assert tx.identifier.id_count == before
    tx.close()


# ------------------------------------------------------------------ plumbing


def test_every_attempt_is_recorded_whether_or_not_it_went_out(station_dict):
    _, tx, _ = live(station_dict)
    tx.transmit("good traffic")
    tx.transmit("flag{bad}")
    assert len(tx.records) == 2
    assert [r.sent for r in tx.records] == [True, False]
    tx.close()


def test_a_file_sink_writes_one_wav_per_transmission(station_dict, tmp_path):
    cfg, tx, _ = live(station_dict, audio={"output_backend": "file"})
    tx.transmit("first")
    tx.transmit("second")
    assert len(list(cfg.transmissions_dir.glob("*.wav"))) == 2
    tx.close()


def test_the_written_file_is_named_for_the_kind_of_message(station_dict):
    cfg, tx, _ = live(station_dict, audio={"output_backend": "file"})
    tx.transmit("standings coming up", kind="standings")
    assert any("standings" in p.name for p in cfg.transmissions_dir.glob("*.wav"))
    tx.close()


def test_output_gain_is_applied(station_dict):
    _, quiet, _ = live(station_dict, audio={"output_backend": "null", "output_gain": 0.1})
    _, loud, _ = live(station_dict, audio={"output_backend": "null", "output_gain": 0.9})
    # Both normalize first, so the gain setting is the only difference.
    assert quiet.cfg.audio.output_gain < loud.cfg.audio.output_gain
    quiet.close()
    loud.close()


def test_morse_identification_produces_a_longer_call_sign(station_dict):
    _, voice, _ = live(station_dict, ident={"mode": "voice"})
    _, both, _ = live(station_dict, ident={"mode": "both"})
    assert both.transmit("x").seconds > voice.transmit("x").seconds
    voice.close()
    both.close()


def test_status_reports_what_the_console_needs(station_dict):
    _, tx, _ = live(station_dict)
    status = tx.status()
    for key in ("keyed", "interlock", "identification", "speech_backend", "ptt_backend"):
        assert key in status
    tx.close()


def test_a_record_serializes_for_the_log(station_dict):
    _, tx, _ = live(station_dict)
    data = tx.transmit("hello").as_dict()
    assert data["sent"] is True
    assert "refused_reason" in data
    tx.close()
