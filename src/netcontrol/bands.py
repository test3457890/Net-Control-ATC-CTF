"""The band plan. This is the file that decides what may be tuned.

Two things have to be true before a transmission is lawful, and software can only
help with one of them.

    1. The frequency has to be one you are allowed to use.
    2. The radio has to be certified for the service that frequency belongs to.

This module enforces the first. Nothing in software can enforce the second,
because certification is a property of the hardware, not of the program driving
it. See docs/LEGAL.md, section "What software cannot do for you".

The tables below are the whole permitted set. There is no configuration path that
adds an entry, and none that edits one. A station file selects from this list by
channel name. It cannot supply a frequency.

VERIFY THESE AGAINST THE CURRENT CFR BEFORE AN EVENT. They were written from
47 CFR Part 95 as understood in 2026, and rules change. `netcontrol bands --verify`
prints them with their citations so they can be checked against the source.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

# --------------------------------------------------------------------- services

FRS = "frs"
GMRS = "gmrs"
MURS = "murs"
AMATEUR = "amateur"

#: Services an ordinary user may select. Amateur is deliberately absent.
PUBLIC_SERVICES = (FRS, GMRS, MURS)

#: Amateur is separate. It is not unlawful, it is the opposite: it is the one
#: service a common programmable handheld is actually certified for. It is kept
#: out of the public list because it requires an individual operator licence and
#: an examination, and most competitors will not hold one. An administrator can
#: enable it deliberately, with a call sign, and never by accident.
RESTRICTED_SERVICES = (AMATEUR,)


@dataclass(frozen=True)
class Service:
    """What a radio service demands of the people and the equipment using it."""

    name: str
    label: str
    licence: str
    licence_detail: str
    certification_part: str
    certification_detail: str
    max_ident_interval_s: int
    ident_citation: str
    screens_content: bool
    public: bool

    @property
    def needs_licence(self) -> bool:
        return self.licence != "none"


#: Every radiating service screens outbound content. Under Part 97 that is a
#: rule, 97.113(a)(4). Under Part 95 it is this program's policy rather than a
#: citation: keeping flag strings and encoded blocks off the air is the whole
#: reason the puzzle stays on the computer, and that reasoning does not change
#: with the service. Screening is off only for simulation, where nothing
#: radiates.
SERVICES: dict[str, Service] = {
    FRS: Service(
        name=FRS,
        label="Family Radio Service, 47 CFR Part 95 Subpart B",
        licence="none",
        licence_detail="No licence is required to operate an FRS radio.",
        certification_part="Part 95 Subpart B",
        certification_detail=(
            "47 CFR 95.587 requires an FRS transmitter to have a non removable "
            "integral antenna and to be incapable of operating outside the FRS "
            "channels. A radio with a detachable antenna cannot be an FRS radio, "
            "whatever frequency it is tuned to."
        ),
        max_ident_interval_s=0,  # no identification requirement
        ident_citation="No station identification is required on FRS.",
        screens_content=True,
        public=True,
    ),
    GMRS: Service(
        name=GMRS,
        label="General Mobile Radio Service, 47 CFR Part 95 Subpart E",
        licence="individual",
        licence_detail=(
            "47 CFR 95.1705 requires an individual FCC licence. One licence covers "
            "the holder and their immediate family. It does not cover unrelated "
            "team mates, so each unrelated operator needs their own. No examination "
            "is required. Apply through the FCC ULS."
        ),
        certification_part="Part 95 Subpart E",
        certification_detail=(
            "47 CFR 95.1761 requires type certified GMRS equipment. A handheld "
            "certified only for the amateur service does not qualify, even where "
            "it can be tuned to these frequencies."
        ),
        max_ident_interval_s=900,
        ident_citation="47 CFR 95.1751 requires identification at least every 15 minutes.",
        screens_content=True,
        public=True,
    ),
    MURS: Service(
        name=MURS,
        label="Multi Use Radio Service, 47 CFR Part 95 Subpart J",
        licence="none",
        licence_detail="No licence is required to operate a MURS radio.",
        certification_part="Part 95 Subpart J",
        certification_detail=(
            "47 CFR 95.2761 requires type certified MURS equipment. MURS also "
            "limits antenna height to 60 feet above ground or 20 feet above the "
            "structure it is mounted on, whichever is higher."
        ),
        max_ident_interval_s=0,
        ident_citation="No station identification is required on MURS.",
        screens_content=True,
        public=True,
    ),
    AMATEUR: Service(
        name=AMATEUR,
        label="Amateur service, 47 CFR Part 97",
        licence="examined",
        licence_detail=(
            "47 CFR 97.5 requires an operator licence obtained by examination. The "
            "control operator must hold one and is responsible for the station."
        ),
        certification_part="none required",
        certification_detail=(
            "The amateur service does not require type certified equipment, which "
            "is why a common programmable handheld is lawful here and nowhere else."
        ),
        max_ident_interval_s=600,
        ident_citation="47 CFR 97.119 requires identification at least every 10 minutes.",
        screens_content=True,
        public=False,
    ),
}


# --------------------------------------------------------------------- channels


@dataclass(frozen=True)
class Channel:
    """One permitted transmit frequency, with the limits that come with it."""

    key: str
    service: str
    label: str
    rx_mhz: float
    tx_mhz: float
    max_watts: float
    bandwidth_khz: float
    note: str = ""

    @property
    def is_repeater(self) -> bool:
        return abs(self.tx_mhz - self.rx_mhz) > 0.0001

    def describe(self) -> str:
        power = f"{self.max_watts:g} W"
        if self.is_repeater:
            return (
                f"{self.label}: receive {self.rx_mhz:.4f}, transmit "
                f"{self.tx_mhz:.4f} MHz, {power}, {self.bandwidth_khz:g} kHz"
            )
        return f"{self.label}: {self.tx_mhz:.4f} MHz, {power}, {self.bandwidth_khz:g} kHz"


def _frs_and_gmrs() -> list[Channel]:
    """The shared 462 and 467 MHz channel set.

    FRS and GMRS occupy the same 22 channels with different power limits, which is
    the single most confusing thing about these two services. Channels 8 to 14 are
    the low power interstitials and are capped at half a watt on both services.
    """
    simplex = [
        (1, 462.5625), (2, 462.5875), (3, 462.6125), (4, 462.6375),
        (5, 462.6625), (6, 462.6875), (7, 462.7125),
        (8, 467.5625), (9, 467.5875), (10, 467.6125), (11, 467.6375),
        (12, 467.6625), (13, 467.6875), (14, 467.7125),
        (15, 462.5500), (16, 462.5750), (17, 462.6000), (18, 462.6250),
        (19, 462.6500), (20, 462.6750), (21, 462.7000), (22, 462.7250),
    ]

    out: list[Channel] = []
    for number, mhz in simplex:
        if 1 <= number <= 7:
            frs_w, gmrs_w, bw = 2.0, 5.0, 12.5
        elif 8 <= number <= 14:
            frs_w, gmrs_w, bw = 0.5, 0.5, 12.5
        else:
            frs_w, gmrs_w, bw = 2.0, 50.0, 20.0

        out.append(
            Channel(
                key=f"FRS{number}",
                service=FRS,
                label=f"FRS channel {number}",
                rx_mhz=mhz,
                tx_mhz=mhz,
                max_watts=frs_w,
                bandwidth_khz=12.5,
                note="Low power interstitial channel." if 8 <= number <= 14 else "",
            )
        )
        out.append(
            Channel(
                key=f"GMRS{number}",
                service=GMRS,
                label=f"GMRS channel {number}",
                rx_mhz=mhz,
                tx_mhz=mhz,
                max_watts=gmrs_w,
                bandwidth_khz=bw,
                note="Low power interstitial channel." if 8 <= number <= 14 else "",
            )
        )

    # GMRS repeater pairs. Transmit 5 MHz above the output on channels 15 to 22.
    for number, output in [
        (15, 462.5500), (16, 462.5750), (17, 462.6000), (18, 462.6250),
        (19, 462.6500), (20, 462.6750), (21, 462.7000), (22, 462.7250),
    ]:
        out.append(
            Channel(
                key=f"GMRS-RPT{number}",
                service=GMRS,
                label=f"GMRS repeater {number}",
                rx_mhz=output,
                tx_mhz=round(output + 5.0, 4),
                max_watts=50.0,
                bandwidth_khz=20.0,
                note=(
                    "Repeater input. Do not use without the trustee's permission. "
                    "Nothing in software can verify that permission."
                ),
            )
        )
    return out


def _murs() -> list[Channel]:
    return [
        Channel("MURS1", MURS, "MURS channel 1", 151.8200, 151.8200, 2.0, 11.25),
        Channel("MURS2", MURS, "MURS channel 2", 151.8800, 151.8800, 2.0, 11.25),
        Channel("MURS3", MURS, "MURS channel 3", 151.9400, 151.9400, 2.0, 11.25),
        Channel(
            "MURS4", MURS, "MURS channel 4", 154.5700, 154.5700, 2.0, 20.0,
            note="Sometimes called the Blue Dot channel.",
        ),
        Channel(
            "MURS5", MURS, "MURS channel 5", 154.6000, 154.6000, 2.0, 20.0,
            note="Sometimes called the Green Dot channel.",
        ),
    ]


#: Every channel this program will ever permit. Frozen on purpose.
CHANNELS: tuple[Channel, ...] = tuple(_frs_and_gmrs() + _murs())

BY_KEY: dict[str, Channel] = {c.key.upper(): c for c in CHANNELS}


# -------------------------------------------------------------------- lookup


def channel(key: str) -> Channel | None:
    return BY_KEY.get(str(key).strip().upper())


def require_channel(key: str) -> Channel:
    found = channel(key)
    if found is None:
        raise KeyError(
            f"'{key}' is not a permitted channel. Run 'netcontrol bands' for the "
            f"list. Frequencies cannot be entered directly."
        )
    return found


def for_service(service: str) -> list[Channel]:
    return [c for c in CHANNELS if c.service == service.lower()]


def services_available(include_restricted: bool = False) -> tuple[str, ...]:
    return PUBLIC_SERVICES + (RESTRICTED_SERVICES if include_restricted else ())


def __iter__() -> Iterator[Channel]:  # pragma: no cover - module level convenience
    return iter(CHANNELS)


def is_permitted_frequency(mhz: float) -> bool:
    """True only if this exact frequency is a transmit frequency in the table."""
    return any(abs(c.tx_mhz - float(mhz)) < 0.00005 for c in CHANNELS)


def describe_frequency(mhz: float) -> str:
    """Explain what a frequency is, so a refusal can say why."""
    mhz = float(mhz)
    for c in CHANNELS:
        if abs(c.tx_mhz - mhz) < 0.00005:
            return f"{mhz:.4f} MHz is {c.label}."
    for low, high, what in _KNOWN_RANGES:
        if low <= mhz <= high:
            return f"{mhz:.4f} MHz is in {what}, which this program does not permit."
    return f"{mhz:.4f} MHz is not a channel this program permits."


#: Ranges named only so a refusal can be specific about what the operator hit.
#: Being in this list is not permission. Nothing here is selectable.
_KNOWN_RANGES: tuple[tuple[float, float, str], ...] = (
    (144.0, 148.0, "the 2 metre amateur band"),
    (222.0, 225.0, "the 1.25 metre amateur band"),
    (420.0, 450.0, "the 70 centimetre amateur band"),
    (118.0, 137.0, "the aeronautical band"),
    (156.0, 162.025, "the marine VHF band"),
    (162.4, 162.55, "the NOAA weather radio band"),
    (450.0, 470.0, "the land mobile band"),
    (806.0, 869.0, "the public safety band"),
)


# ------------------------------------------------------------------ integrity

#: Files whose contents decide what may go on the air. A change to any of them
#: changes the legal behaviour of the station, so their hashes are recorded in
#: the log at every start and shown on the console.
INTEGRITY_FILES = ("bands.py", "compliance.py", "config.py")


def file_digest(name: str) -> str:
    path = Path(__file__).resolve().parent / name
    if not path.exists():  # pragma: no cover - only if the install is broken
        return "missing"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def band_plan_digest() -> str:
    """A fingerprint of this table, so a modified band plan is visible."""
    payload = "|".join(
        f"{c.key}:{c.service}:{c.rx_mhz:.4f}:{c.tx_mhz:.4f}:{c.max_watts:g}"
        for c in CHANNELS
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def integrity_report() -> dict[str, str]:
    report = {name: file_digest(name) for name in INTEGRITY_FILES}
    report["band_plan"] = band_plan_digest()
    report["channel_count"] = str(len(CHANNELS))
    return report


def describe_frequency_safe(value: str) -> str:
    """Explain a rejected channel entry, whether it was a key or a number."""
    try:
        return describe_frequency(float(value))
    except (TypeError, ValueError):
        return (
            "Channels are selected by key, for example GMRS20 or MURS3. "
            "Frequencies cannot be entered."
        )
