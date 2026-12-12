"""Shared fixtures.

Nothing here touches hardware. The tone speech backend produces beeps of
accurate duration, so the interlocks and the identification timer are exercised
for real on a machine with no audio stack.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from netcontrol import auth
from netcontrol import config as configmod
from netcontrol.ctf import challenges as challenges_mod
from netcontrol.ctf.scoring import Scoreboard
from netcontrol.ctf.store import Store
from netcontrol.net.controller import NetController
from netcontrol.radio.transmitter import build_transmitter

OPERATOR_PASSWORD = "operator-pass"
ADMIN_PASSWORD = "admin-pass"

# Hashed once for the whole session. scrypt is deliberately slow, so hashing it
# per test would dominate the run time.
OPERATOR_HASH = auth.hash_password(OPERATOR_PASSWORD)
ADMIN_HASH = auth.hash_password(ADMIN_PASSWORD)

CHALLENGE_YAML = """
challenges:
  - id: alpha
    title: Alpha Task
    points: 100
    prompt: The first task.
    flag: "flag{alpha}"
  - id: bravo
    title: Bravo Task
    points: 200
    requires: [alpha]
    prompt: The second task.
    radio_prompt: Copy the following group. I spell. Bravo, Oscar.
    flag: "bravo answer"
    max_attempts: 3
  - id: charlie
    title: Charlie Task
    points: 300
    requires: [bravo]
    prompt: The third task.
    flag_regex: "charlie|three"
"""


@pytest.fixture
def challenge_file(tmp_path):
    path = tmp_path / "challenges.yaml"
    path.write_text(CHALLENGE_YAML, encoding="utf-8")
    return path


@pytest.fixture
def challenges(challenge_file):
    return challenges_mod.load(challenge_file)


@pytest.fixture
def store():
    s = Store(None)
    yield s
    s.close()


@pytest.fixture
def scoreboard(challenges, store):
    return Scoreboard(challenges, store, attempt_limit=4)


@pytest.fixture
def station_dict(tmp_path):
    """A station that cannot transmit, writing audio to files."""
    return {
        "data_dir": str(tmp_path / "var"),
        "station": {"service": "simulation", "callsign": "KD7XYZ", "operator": "Tester"},
        "transmit": {"enabled": False, "require_arming": True, "min_gap_s": 0.0},
        "ptt": {"backend": "null", "lead_in_s": 0.0, "tail_s": 0.0},
        "audio": {"output_backend": "file", "sample_rate": 16000},
        "speech": {"tts_backend": "tone", "cache_dir": str(tmp_path / "cache")},
        "ident": {"interval_s": 540},
        "server": {"event_name": "Test Net"},
        "admin": {
            "operator_password_hash": OPERATOR_HASH,
            "admin_password_hash": ADMIN_HASH,
        },
    }


@dataclass
class StationBundle:
    cfg: object
    challenges: object
    store: object
    scoreboard: object
    transmitter: object
    controller: object


@pytest.fixture
def station(station_dict, challenges, store):
    """A whole station with the controller stopped, so nothing transmits."""
    cfg = configmod.from_dict(station_dict)
    transmitter = build_transmitter(cfg, realtime=False)
    board = Scoreboard(challenges, store, attempt_limit=4)
    controller = NetController(cfg, transmitter, store=store)
    bundle = StationBundle(cfg, challenges, store, board, transmitter, controller)
    yield bundle
    controller.stop()
    transmitter.close()


@pytest.fixture
def bench_file(tmp_path, challenge_file):
    """A dummy load station: real keying, into a load, so nothing radiates.

    This is the configuration for timing the net on the bench, and it is what
    the one shot command line tests need in order to actually send anything.
    """
    path = tmp_path / "bench.toml"
    path.write_text(
        f"""
challenges_file = "{challenge_file.as_posix()}"
data_dir = "{(tmp_path / 'var').as_posix()}"

mode = "test"

[station]
service = "murs"
callsign = ""
operator = "Test Operator"
channel = "MURS3"
certified_radio = true

[transmit]
enabled = true
require_arming = false
min_gap_s = 0.0

[ptt]
backend = "vox"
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
