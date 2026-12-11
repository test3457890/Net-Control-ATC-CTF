"""Configuration tests.

Anything that would make a transmission illegal has to be refused when the file
is read, not fifteen minutes into an event.
"""

from __future__ import annotations

import pytest

from netcontrol import config as configmod
from netcontrol.errors import ComplianceError, ConfigError


def live(**overrides):
    """A configuration that can actually transmit, for the rules that only bite then."""
    base = {
        "mode": "test",
        "station": {"service": "gmrs", "callsign": "WRAB123", "operator": "A Person", "channel": "GMRS20", "certified_radio": True},
        "transmit": {"enabled": True},
        "ptt": {"backend": "vox"},
        "audio": {"output_backend": "null"},
        "speech": {"tts_backend": "tone"},
    }
    for section, values in overrides.items():
        base.setdefault(section, {}).update(values)
    return base


# ------------------------------------------------------------------- defaults


def test_the_default_configuration_cannot_transmit():
    cfg = configmod.from_dict({})
    assert cfg.can_transmit is False
    assert cfg.transmit.enabled is False
    assert cfg.ptt.backend == "null"


def test_the_default_service_is_simulation():
    assert configmod.from_dict({}).profile.name == "simulation"
    assert configmod.from_dict({}).profile.radiates is False


def test_paths_hang_off_the_data_directory():
    cfg = configmod.from_dict({"data_dir": "/tmp/whatever"})
    assert str(cfg.transmissions_dir).endswith("transmissions")
    assert str(cfg.database_path).endswith("netcontrol.sqlite3")


# -------------------------------------------------------------------- refusals


def test_the_amateur_service_is_refused_by_default():
    with pytest.raises(ComplianceError) as exc:
        configmod.from_dict({"station": {"service": "amateur"}})
    assert "examination" in str(exc.value)


def test_an_administrator_can_unlock_the_amateur_service():
    cfg = configmod.from_dict(
        {"station": {"service": "amateur"}, "admin": {"allow_amateur": True}}
    )
    assert cfg.profile.name == "amateur"


def test_the_family_radio_service_is_selectable():
    # FRS is permitted here. What is not permitted is claiming an uncertified
    # radio is an FRS radio, which is checked separately.
    assert configmod.from_dict({"station": {"service": "frs"}}).profile.name == "frs"


def test_an_unknown_service_is_refused():
    with pytest.raises(ConfigError):
        configmod.from_dict({"station": {"service": "citizens band"}})


def test_an_unknown_section_is_refused():
    with pytest.raises(ConfigError):
        configmod.from_dict({"transmitter": {"enabled": True}})


def test_an_unknown_setting_is_refused():
    with pytest.raises(ConfigError) as exc:
        configmod.from_dict({"transmit": {"enabld": True}})
    assert "enabld" in str(exc.value)


def test_a_setting_of_the_wrong_type_is_refused():
    with pytest.raises(ConfigError):
        configmod.from_dict({"transmit": {"enabled": "yes please"}})


def test_an_unknown_keying_backend_is_refused():
    with pytest.raises(ConfigError):
        configmod.from_dict({"ptt": {"backend": "programming cable"}})


# ------------------------------------------------------------ identification


def test_an_identification_interval_above_the_gmrs_limit_is_refused():
    with pytest.raises(ComplianceError) as exc:
        configmod.from_dict(live(ident={"interval_s": 901}))
    assert "900" in str(exc.value)


def test_fifteen_minutes_exactly_is_allowed_on_gmrs():
    assert configmod.from_dict(live(ident={"interval_s": 900})).ident.interval_s == 900


def test_the_amateur_limit_is_ten_minutes_when_unlocked():
    with pytest.raises(ComplianceError):
        configmod.from_dict(
            live(
                station={"service": "amateur", "callsign": "KD7XYZ", "channel": "GMRS20"},
                admin={"allow_amateur": True},
                ident={"interval_s": 601},
            )
        )


def test_gmrs_gets_the_longer_interval():
    cfg = configmod.from_dict(
        live(
            station={
                "service": "gmrs",
                "callsign": "WRAB123",
                "certified_radio": True,
            },
            ident={"interval_s": 900},
        )
    )
    assert cfg.profile.max_ident_interval_s == 900


def test_gmrs_still_has_a_ceiling():
    with pytest.raises(ComplianceError):
        configmod.from_dict(
            live(
                station={
                    "service": "gmrs",
                    "callsign": "WRAB123",
                    "certified_radio": True,
                },
                ident={"interval_s": 901},
            )
        )


def test_a_zero_interval_is_refused():
    with pytest.raises(ConfigError):
        configmod.from_dict({"ident": {"interval_s": 0}})


# ------------------------------------------------- rules that need a live station


def test_a_transmitting_amateur_station_needs_a_call_sign():
    with pytest.raises(ComplianceError) as exc:
        configmod.from_dict(live(station={"callsign": ""}))
    assert "call sign" in str(exc.value)


def test_a_transmitting_station_needs_a_control_operator():
    with pytest.raises(ComplianceError) as exc:
        configmod.from_dict(live(station={"operator": ""}))
    assert "control operator" in str(exc.value)


def test_a_malformed_call_sign_is_refused():
    with pytest.raises(ComplianceError):
        configmod.from_dict(live(station={"callsign": "NOTACALL1"}))


def test_gmrs_requires_certified_equipment():
    with pytest.raises(ComplianceError) as exc:
        configmod.from_dict(
            live(station={"service": "gmrs", "callsign": "WRAB123", "certified_radio": False})
        )
    assert "certified" in str(exc.value)


def test_transmit_enabled_with_null_keying_is_refused():
    with pytest.raises(ConfigError):
        configmod.from_dict(live(ptt={"backend": "null"}))


def test_a_simulation_station_needs_none_of_it():
    cfg = configmod.from_dict({"station": {"service": "simulation"}, "ident": {"interval_s": 3600}})
    assert cfg.callsign == ""
    assert cfg.can_transmit is False


def test_a_call_sign_is_upper_cased():
    cfg = configmod.from_dict({"station": {"callsign": "kd7xyz"}})
    assert cfg.callsign == "KD7XYZ"


# ------------------------------------------------------------------- numbers


def test_a_silly_output_gain_is_refused():
    with pytest.raises(ConfigError):
        configmod.from_dict({"audio": {"output_gain": 1.5}})


def test_a_silly_duty_ratio_is_refused():
    with pytest.raises(ConfigError):
        configmod.from_dict({"transmit": {"duty_max_ratio": 0}})


def test_a_negative_gap_is_refused():
    with pytest.raises(ConfigError):
        configmod.from_dict({"transmit": {"min_gap_s": -1}})


def test_a_low_sample_rate_is_refused():
    with pytest.raises(ConfigError):
        configmod.from_dict({"audio": {"sample_rate": 4000}})


# -------------------------------------------------------------------- loading


def test_a_missing_file_is_reported_clearly(tmp_path):
    with pytest.raises(ConfigError) as exc:
        configmod.load(tmp_path / "nothing.toml")
    assert "not found" in str(exc.value)


def test_a_broken_file_is_reported_clearly(tmp_path):
    path = tmp_path / "broken.toml"
    path.write_text("[station\n", encoding="utf-8")
    with pytest.raises(ConfigError) as exc:
        configmod.load(path)
    assert "parse" in str(exc.value)


def test_a_good_file_loads(tmp_path):
    path = tmp_path / "station.toml"
    path.write_text(
        '[station]\nservice = "simulation"\ncallsign = "KD7XYZ"\n', encoding="utf-8"
    )
    cfg = configmod.load(path)
    assert cfg.callsign == "KD7XYZ"
    assert cfg.source_path == str(path)


def test_the_shipped_example_file_is_valid():
    from pathlib import Path

    here = Path(__file__).resolve().parent.parent
    cfg = configmod.load(here / "config" / "station.example.toml")
    assert cfg.can_transmit is False
    assert cfg.profile.name == "simulation"


def test_console_tokens_are_not_predictable():
    assert configmod.new_console_token() != configmod.new_console_token()
    assert len(configmod.new_console_token()) >= 16
