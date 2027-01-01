"""Command line tests.

These run main() the way a person would, with a station file on disk, because
the argument wiring and the file loading are exactly the parts that unit tests
of the library never touch.
"""

from __future__ import annotations

import tomllib

import pytest

from netcontrol.cli import main


@pytest.fixture
def station_file(tmp_path, challenge_file):
    path = tmp_path / "station.toml"
    path.write_text(
        f"""
challenges_file = "{challenge_file.as_posix()}"
data_dir = "{(tmp_path / 'var').as_posix()}"

[station]
service = "simulation"
callsign = "KD7XYZ"
operator = "Test Operator"

[transmit]
enabled = false
require_arming = false
min_gap_s = 0.0

[ptt]
backend = "null"
lead_in_s = 0.0
tail_s = 0.0

[audio]
output_backend = "file"
sample_rate = 16000

[speech]
tts_backend = "tone"
cache_dir = "{(tmp_path / 'cache').as_posix()}"

[ident]
interval_s = 540
""",
        encoding="utf-8",
    )
    return path


def run(args, station_file=None):
    argv = list(args)
    if station_file is not None:
        argv = ["--config", str(station_file)] + argv
    return main(argv)


# ------------------------------------------------------------------ validate


def test_validate_accepts_a_good_station(station_file, capsys):
    assert run(["validate"], station_file) == 0
    out = capsys.readouterr().out
    assert "Configuration is usable" in out
    assert "KD7XYZ" in out


def test_validate_reports_a_broken_station(tmp_path, capsys):
    bad = tmp_path / "bad.toml"
    bad.write_text('[station]\nservice = "amateur"\n', encoding="utf-8")
    assert run(["validate"], bad) == 1
    assert "examination" in capsys.readouterr().out


def test_validate_reports_a_missing_file(tmp_path, capsys):
    assert run(["validate"], tmp_path / "nothing.toml") == 1
    assert "not found" in capsys.readouterr().out


def test_validate_lists_the_challenges(station_file, capsys):
    run(["validate"], station_file)
    out = capsys.readouterr().out
    assert "Alpha Task" in out
    assert "read on the air" in out


def test_validate_warns_when_nothing_is_read_on_the_air(tmp_path, capsys, station_file):
    quiet = tmp_path / "quiet.yaml"
    quiet.write_text(
        "challenges:\n  - id: only\n    title: Only Task\n    flag: x\n", encoding="utf-8"
    )
    text = station_file.read_text().replace(
        station_file.read_text().split("\n")[1], f'challenges_file = "{quiet.as_posix()}"'
    )
    station_file.write_text(text, encoding="utf-8")
    run(["validate"], station_file)
    assert "decoration" in capsys.readouterr().out


# -------------------------------------------------------------- information


def test_doctor_runs_without_a_station_file(tmp_path, capsys):
    assert run(["doctor"], tmp_path / "absent.toml") == 0
    out = capsys.readouterr().out
    assert "Text to speech available" in out
    assert "tone" in out


def test_devices_never_raises(capsys):
    assert run(["devices"]) == 0
    out = capsys.readouterr().out
    assert "Serial" in out and "Audio" in out


def test_phonetics_shows_both_forms(capsys):
    assert run(["phonetics", "reference", "AB12CD"]) == 0
    out = capsys.readouterr().out
    assert "As written" in out
    assert "Alfa, Bravo" in out


# ---------------------------------------------------------------- one shots


def test_say_on_a_simulation_station_writes_a_file(station_file, tmp_path, capsys):
    # Nothing radiates, so the whole pipeline runs and the audio lands on disk
    # where it can be listened to.
    assert run(["--fast", "say", "All", "stations", "stand", "by"], station_file) == 0
    assert "sent" in capsys.readouterr().out
    assert list((tmp_path / "var" / "transmissions").glob("*.wav"))


def test_say_on_a_bench_station_sends(bench_file, tmp_path, capsys):
    assert run(["--fast", "say", "All", "stations"], bench_file) == 0
    out = capsys.readouterr().out
    assert "sent" in out
    assert list((tmp_path / "var").rglob("*.wav"))


def test_identify_transmits_the_call_sign(bench_file, capsys):
    assert run(["--fast", "identify"], bench_file) == 1
    # MURS has no call sign, so there is nothing to identify with.
    assert "no_callsign" in capsys.readouterr().out


def test_tone_writes_a_test_tone(bench_file, tmp_path, capsys):
    assert run(["--fast", "tone", "--seconds", "1"], bench_file) == 0
    assert list((tmp_path / "var" / "transmissions").glob("*deviation-tone.wav"))


# ----------------------------------------------------------------- selftest


def test_selftest_runs_a_whole_net(station_file, capsys):
    assert run(["--fast", "selftest"], station_file) == 0
    out = capsys.readouterr().out
    assert "transmissions" in out
    assert "carried the call sign" in out


def test_selftest_borrows_a_placeholder_call_sign_when_there_is_none(
    station_file, capsys
):
    station_file.write_text(
        station_file.read_text().replace('callsign = "KD7XYZ"', 'callsign = ""'),
        encoding="utf-8",
    )
    assert run(["--fast", "selftest"], station_file) == 0
    assert "N0CALL" in capsys.readouterr().out


def test_selftest_refuses_a_station_that_can_transmit(tmp_path, challenge_file, capsys):
    path = tmp_path / "live.toml"
    path.write_text(
        f"""
challenges_file = "{challenge_file.as_posix()}"
data_dir = "{(tmp_path / 'var').as_posix()}"

mode = "live"

[station]
service = "gmrs"
callsign = "WRAB123"
operator = "Test Operator"
channel = "GMRS20"
certified_radio = true

[transmit]
enabled = true

[ptt]
backend = "vox"

[audio]
output_backend = "null"

[speech]
tts_backend = "tone"
cache_dir = "{(tmp_path / 'cache').as_posix()}"
""",
        encoding="utf-8",
    )
    assert run(["selftest"], path) == 1
    assert "configured to transmit" in capsys.readouterr().out


# --------------------------------------------------------------------- init


def test_init_writes_starter_files(tmp_path, capsys):
    assert run(["init", str(tmp_path / "event")]) == 0
    station = tmp_path / "event" / "config" / "station.toml"
    assert station.exists()
    assert (tmp_path / "event" / "config" / "challenges.yaml").exists()
    # The generated file has to parse, and a console token has to be filled in.
    data = tomllib.loads(station.read_text(encoding="utf-8"))
    assert data["station"]["service"] == "simulation"
    assert data["transmit"]["enabled"] is False
    assert data["mode"] == "demo"
    assert data["station"]["channel"] == ""
    assert data["admin"]["allow_amateur"] is False


def test_init_leaves_existing_files_alone(tmp_path, capsys):
    target = tmp_path / "event"
    run(["init", str(target)])
    (target / "config" / "station.toml").write_text("# edited", encoding="utf-8")
    run(["init", str(target)])
    assert (target / "config" / "station.toml").read_text() == "# edited"


def test_what_init_writes_then_validates(tmp_path, capsys):
    target = tmp_path / "event"
    run(["init", str(target)])
    capsys.readouterr()
    assert run(["validate"], target / "config" / "station.toml") == 0


# ------------------------------------------------------------------ parsing


def test_the_version_flag_works(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert "netcontrol" in capsys.readouterr().out


def test_no_command_is_an_error(capsys):
    with pytest.raises(SystemExit):
        main([])


# --------------------------------------------- the flags work in either position


def test_config_works_before_the_subcommand(station_file, capsys):
    assert main(["--config", str(station_file), "validate"]) == 0
    assert "Configuration is usable" in capsys.readouterr().out


def test_config_works_after_the_subcommand(station_file, capsys):
    # This is the order people actually type.
    assert main(["validate", "--config", str(station_file)]) == 0
    assert "Configuration is usable" in capsys.readouterr().out


def test_fast_works_after_the_subcommand(bench_file, capsys):
    assert main(["say", "--config", str(bench_file), "--fast", "hello"]) == 0
    assert "sent" in capsys.readouterr().out
