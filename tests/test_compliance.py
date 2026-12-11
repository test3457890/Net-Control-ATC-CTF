"""Content screening tests.

The screen exists because a capture the flag event is made of encoded strings
and 47 CFR 97.113(a)(4) prohibits messages encoded to obscure their meaning.
These tests are the line between the puzzle and the air.
"""

from __future__ import annotations

import pytest

from netcontrol import compliance
from netcontrol import config as configmod


# --------------------------------------------------------------- what passes


@pytest.mark.parametrize(
    "text",
    [
        "All stations, this is net control. The net is now open.",
        "Net control to Team One. Your answer is correct. 100 points.",
        "Copy the following group. I spell. Kilo, India, Lima, Oscar.",
        "Give net control a readability and strength report.",
        "Standings from net control. First, Team One, One Zero Zero points.",
        "The two metre calling frequency is one four six point five two zero.",
    ],
)
def test_ordinary_net_traffic_passes(text):
    assert compliance.screen(text)


def test_a_long_ordinary_word_is_not_a_payload():
    assert compliance.screen("This is an incomprehensibility of a sentence.")


def test_a_spelled_group_passes_even_though_it_is_long():
    assert compliance.screen(
        "I spell. Kilo, India, Lima, Oscar, Hotel, Echo, Romeo, Tango, Zulu."
    )


# --------------------------------------------------------------- what fails


def test_a_flag_string_is_refused():
    result = compliance.screen("The answer is flag{never_on_the_air}")
    assert not result
    assert result.reason == compliance.REASON
    assert "97.113" in result.citation


@pytest.mark.parametrize(
    "text",
    [
        "ctf{some_payload_here}",
        "netcontrol{abc}",
        "KEY{0123456789}",
    ],
)
def test_any_braced_token_is_refused(text):
    assert not compliance.screen(text)


def test_a_long_hexadecimal_run_is_refused():
    result = compliance.screen("The hash is 5f4dcc3b5aa765d61d8327deb882cf99")
    assert not result
    assert "hexadecimal" in result.detail.lower()


def test_a_base64_block_is_refused():
    result = compliance.screen("Decode this: VGhpcyBpcyBhIHNlY3JldCBtZXNzYWdl")
    assert not result


def test_an_empty_message_is_refused():
    assert not compliance.screen("   ")


def test_the_detail_redacts_the_payload_itself():
    result = compliance.screen("flag{this_is_the_actual_secret_value}")
    assert "this_is_the_actual_secret_value" not in result.detail


# --------------------------------------------------- when screening is off


def test_simulation_does_not_screen():
    assert compliance.screen("flag{anything}", service_screens=False)


# --------------------------------------------------------------- entropy


def test_entropy_of_a_single_repeated_character_is_zero():
    assert compliance.shannon_entropy("aaaaaaaa") == 0.0


def test_entropy_of_an_empty_string_is_zero():
    assert compliance.shannon_entropy("") == 0.0


def test_encoded_data_scores_higher_than_english():
    english = compliance.shannon_entropy("the quick brown fox jumps over")
    encoded = compliance.shannon_entropy("VGhpcyBpcyBhIHNlY3JldA9xZm")
    assert encoded > english


def test_a_short_token_is_never_treated_as_encoded():
    assert compliance.looks_encoded("abc123") is False


# --------------------------------------------------------------- preflight


def test_a_default_station_preflights_without_blocking():
    cfg = configmod.from_dict({})
    findings = compliance.preflight(cfg)
    assert compliance.blocking(findings) == []
    assert any("cannot transmit" in f.text for f in findings)


def test_preflight_says_when_a_station_can_transmit():
    cfg = configmod.from_dict(
        {
            "mode": "live",
            "station": {
                "service": "gmrs",
                "callsign": "WRAB123",
                "operator": "A Person",
                "channel": "GMRS20",
                "certified_radio": True,
            },
            "transmit": {"enabled": True},
            "ptt": {"backend": "vox"},
            "audio": {"output_backend": "null"},
        }
    )
    findings = compliance.preflight(cfg)
    assert any("configured to transmit" in f.text for f in findings)
    assert any("VOX" in f.text for f in findings)


def test_preflight_warns_when_nothing_will_identify():
    cfg = configmod.from_dict({"station": {"service": "simulation"}})
    assert any("Nothing will identify" in f.text for f in compliance.preflight(cfg))


def test_preflight_warns_about_a_high_output_gain():
    cfg = configmod.from_dict(
        {
            "mode": "test",
            "station": {"service": "gmrs", "callsign": "WRAB123", "operator": "A Person", "channel": "GMRS20", "certified_radio": True},
            "transmit": {"enabled": True},
            "ptt": {"backend": "vox"},
            "audio": {"output_backend": "null", "output_gain": 0.9},
        }
    )
    assert any("over deviation" in f.text.lower() for f in compliance.preflight(cfg))


def test_preflight_mentions_generated_replies_when_they_are_on():
    cfg = configmod.from_dict({"ai": {"enabled": True}})
    assert any("Generated replies" in f.text for f in compliance.preflight(cfg))


def test_the_shipped_example_challenges_would_all_pass_the_screen():
    from pathlib import Path

    from netcontrol.ctf import challenges as challenges_mod
    from netcontrol.speech import phonetics

    here = Path(__file__).resolve().parent.parent
    challenges = challenges_mod.load(here / "config" / "challenges.example.yaml")
    for challenge in challenges:
        if not challenge.on_the_air:
            continue
        result = compliance.screen(phonetics.readable(challenge.radio_prompt))
        assert result, f"{challenge.id} would be refused: {result.detail}"
