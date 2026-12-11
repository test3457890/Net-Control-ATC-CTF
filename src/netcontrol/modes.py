"""Demo, Test, and Live.

The mode is the first thing the program decides and the loudest thing it displays,
because every other question ("can this key a radio?", "is this real?") follows
from it.

    Demo   Nothing can key a radio. Ever. Not by configuration, not by mistake.
           Audio goes to files so a learner hears exactly what an event sounds
           like. Safe to hand to a competitor who has never seen the system.

    Test   Keying is permitted, but the mode expects a dummy load rather than an
           antenna, and it says so continuously. For developers and
           administrators proving the interface works.

    Live   The real thing. Requires the most from the operator: an explicit
           attestation about the radio, a named control operator, and arming at
           run time.

Demo is the default. A program that keys a transmitter should require somebody to
say so on purpose.
"""

from __future__ import annotations

from dataclasses import dataclass

DEMO = "demo"
TEST = "test"
LIVE = "live"


@dataclass(frozen=True)
class Mode:
    name: str
    label: str
    banner: str
    may_key: bool
    requires_attestation: bool
    requires_operator: bool
    requires_arming: bool
    expects_dummy_load: bool
    description: str


MODES: dict[str, Mode] = {
    DEMO: Mode(
        name=DEMO,
        label="DEMO",
        banner="DEMO MODE. Nothing can reach a radio. Audio is written to files.",
        may_key=False,
        requires_attestation=False,
        requires_operator=False,
        requires_arming=False,
        expects_dummy_load=False,
        description=(
            "For learning the system. The whole pipeline runs, every announcement "
            "is synthesized, timed, screened and logged, and the audio lands in "
            "var/transmissions where it can be played. The keying backend is "
            "forced to null and cannot be changed from the station file, so no "
            "combination of settings in demo mode can key a transmitter."
        ),
    ),
    TEST: Mode(
        name=TEST,
        label="TEST",
        banner="TEST MODE. Keying is live. Antenna off, dummy load on.",
        may_key=True,
        requires_attestation=True,
        requires_operator=True,
        requires_arming=True,
        expects_dummy_load=True,
        description=(
            "For proving the interface. Keying works, so the transistor, the "
            "CM108 pin, the audio pad and the deviation setting can all be "
            "checked for real. The mode assumes a dummy load and reminds the "
            "operator of that on every screen. Nothing in software can tell "
            "whether an antenna is actually attached."
        ),
    ),
    LIVE: Mode(
        name=LIVE,
        label="LIVE",
        banner="LIVE MODE. This station is on the air.",
        may_key=True,
        requires_attestation=True,
        requires_operator=True,
        requires_arming=True,
        expects_dummy_load=False,
        description=(
            "For an actual event. Everything Test mode requires, plus the "
            "expectation that a licensed and responsible operator is at the "
            "console and can stop the station in one click."
        ),
    ),
}

DEFAULT = DEMO


def get(name: str) -> Mode:
    key = str(name).strip().lower()
    if key not in MODES:
        raise ValueError(
            f"Unknown mode '{name}'. Choose one of: " + ", ".join(MODES)
        )
    return MODES[key]


def names() -> tuple[str, ...]:
    return (DEMO, TEST, LIVE)
