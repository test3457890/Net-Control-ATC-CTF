"""Is the radio actually connected, and does it work?

Two separate questions that people conflate, so this module keeps them apart:

    detection   what is plugged in, and is it the right kind of thing
    verification does keying, audio out, and audio in actually work

On a Baofeng UV-5R and its relatives these are *two different cables*, and that
is the single most common setup mistake:

    the programming cable  is a serial device that talks to the radio's
                           configuration memory. CHIRP uses it. It carries no
                           transmit audio and gives no push to talk line.
    the audio interface    is a sound device plus a keying line. This is what
                           actually puts voice on the air.

A programming cable alone cannot run this station. The detector says so by name
when it finds one, because "no audio device" is a much less useful message than
"that is a programming cable, you need the other one".
"""

from __future__ import annotations

import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import bands
from .radio import wavtools

# Vendor and product identifiers seen on the usual cables. Advisory only: a match
# is a strong hint, and no match is not a refusal.
PROGRAMMING_CABLE_IDS = {
    ("067b", "2303"): "Prolific PL2303, the usual Baofeng programming cable",
    ("10c4", "ea60"): "Silicon Labs CP210x, often a programming cable",
    ("1a86", "7523"): "QinHeng CH340, often a programming cable",
}

AUDIO_INTERFACE_IDS = {
    ("0d8c", "0012"): "C-Media CM108, a sound card with a keying pin",
    ("0d8c", "013c"): "C-Media CM108AH",
    ("08bb", "2901"): "Texas Instruments PCM2901, common in audio interfaces",
}

PASS = "pass"
FAIL = "fail"
WARN = "warn"
SKIP = "skip"


@dataclass
class Check:
    name: str
    status: str
    detail: str = ""
    remedy: str = ""

    @property
    def ok(self) -> bool:
        return self.status in (PASS, SKIP)


@dataclass
class RadioReport:
    checks: list[Check] = field(default_factory=list)

    def add(self, name, status, detail="", remedy="") -> Check:
        check = Check(name, status, detail, remedy)
        self.checks.append(check)
        return check

    @property
    def passed(self) -> bool:
        return all(c.ok for c in self.checks)

    @property
    def failures(self) -> list[Check]:
        return [c for c in self.checks if c.status == FAIL]

    def as_dict(self) -> dict:
        return {
            "passed": self.passed,
            "checks": [
                {"name": c.name, "status": c.status, "detail": c.detail,
                 "remedy": c.remedy}
                for c in self.checks
            ],
        }


# --------------------------------------------------------------- detection


@dataclass
class Device:
    kind: str
    path: str
    description: str
    likely_programming_cable: bool = False


def detect_serial() -> list[Device]:
    try:
        from serial.tools import list_ports
    except Exception:
        return []
    out = []
    for port in list_ports.comports():  # pragma: no cover - depends on hardware
        vid = f"{port.vid:04x}" if port.vid else ""
        pid = f"{port.pid:04x}" if port.pid else ""
        note = PROGRAMMING_CABLE_IDS.get((vid, pid), "")
        out.append(
            Device(
                kind="serial",
                path=port.device,
                description=note or (port.description or "serial port"),
                likely_programming_cable=bool(note),
            )
        )
    return out


def detect_hidraw() -> list[Device]:
    directory = Path("/dev")
    if not directory.exists():
        return []
    return [
        Device(kind="hidraw", path=str(node), description="human interface device")
        for node in sorted(directory.glob("hidraw*"))
    ]


def detect_audio() -> list[Device]:
    try:
        import sounddevice
    except Exception:
        return []
    out = []
    try:  # pragma: no cover - depends on hardware
        for index, device in enumerate(sounddevice.query_devices()):
            directions = []
            if device.get("max_output_channels"):
                directions.append("out")
            if device.get("max_input_channels"):
                directions.append("in")
            out.append(
                Device(
                    kind="audio",
                    path=str(index),
                    description=f"{device['name']} ({'/'.join(directions) or 'none'})",
                )
            )
    except Exception:
        return []
    return out


def detect_all() -> dict[str, list[Device]]:
    return {
        "serial": detect_serial(),
        "hidraw": detect_hidraw(),
        "audio": detect_audio(),
    }


# ------------------------------------------------------------ the radio test


def run_checks(cfg, transmitter=None, *, interactive: bool = False,
               tone_seconds: float = 3.0) -> RadioReport:
    """The pre competition radio check.

    Runs without hardware and says honestly what it could not verify, rather
    than passing checks it did not actually perform.
    """
    report = RadioReport()
    mode = cfg.mode_spec

    # 1. Mode
    report.add(
        "Operating mode",
        PASS if mode.may_key else WARN,
        mode.banner,
        "" if mode.may_key else "Demo mode cannot key. Use test mode to check the radio.",
    )

    # 2. Service, channel, and the legal gate
    channel = cfg.channel
    if channel is None:
        report.add(
            "Channel", FAIL, "No channel is selected.",
            "Run 'netcontrol bands' and set station.channel.",
        )
    elif channel.service != cfg.profile.name:
        report.add(
            "Channel", FAIL,
            f"{channel.label} does not belong to {cfg.profile.label}.",
            "Pick a channel for the service in use.",
        )
    else:
        report.add(
            "Channel", PASS,
            f"{channel.describe()} under {cfg.profile.label}.",
        )
        report.add(
            "Power limit", WARN,
            f"This channel is limited to {channel.max_watts:g} W.",
            "Nothing here can measure output. Check the radio's own setting.",
        )

    # 3. Certification, which is the gate software cannot check
    service = bands.SERVICES.get(cfg.profile.name)
    if service and service.certification_part != "none required":
        report.add(
            "Equipment certification",
            PASS if cfg.station.certified_radio else FAIL,
            (
                f"Operator asserts certified: "
                f"{cfg.station.radio_model or 'model not stated'}"
                if cfg.station.certified_radio
                else "station.certified_radio is false."
            ),
            "" if cfg.station.certified_radio else service.certification_detail,
        )

    # 4. Licence
    if service and service.needs_licence:
        report.add(
            "Licence",
            PASS if cfg.callsign else FAIL,
            f"Call sign {cfg.callsign}" if cfg.callsign else "No call sign set.",
            "" if cfg.callsign else service.licence_detail,
        )

    # 5. Hardware detection
    devices = detect_all()
    programming_only = (
        any(d.likely_programming_cable for d in devices["serial"])
        and not devices["audio"]
        and not devices["hidraw"]
    )
    if programming_only:
        names = ", ".join(
            d.description for d in devices["serial"] if d.likely_programming_cable
        )
        report.add(
            "Radio interface", FAIL,
            f"Found what looks like a programming cable and nothing else: {names}.",
            "A programming cable carries no transmit audio and no push to talk "
            "line. You need an audio interface as well. See docs/HARDWARE.md.",
        )
    elif devices["audio"] or devices["hidraw"] or devices["serial"]:
        found = []
        for kind, items in devices.items():
            if items:
                found.append(f"{len(items)} {kind}")
        report.add("Radio interface", PASS, "Found " + ", ".join(found) + ".")
    else:
        report.add(
            "Radio interface", WARN,
            "No serial, hidraw, or audio devices were found.",
            "Expected on a machine with no interface attached. Audio will be "
            "written to files.",
        )

    # 6. Keying backend
    if cfg.ptt.backend == "null":
        report.add(
            "Keying", SKIP if not mode.may_key else WARN,
            "The keying backend is null, so nothing will be keyed.",
            "" if not mode.may_key else "Set ptt.backend for a real check.",
        )
    elif cfg.ptt.backend == "vox":
        report.add(
            "Keying", WARN, "VOX keying.",
            "The computer cannot unkey the radio, so the watchdog protects "
            "nothing. Bench use only.",
        )
    elif cfg.ptt.port and not Path(cfg.ptt.port).exists():
        report.add(
            "Keying", FAIL, f"{cfg.ptt.port} does not exist.",
            "Run 'netcontrol devices' to see what is actually attached.",
        )
    else:
        report.add("Keying", PASS, f"Backend {cfg.ptt.backend}, port {cfg.ptt.port or 'n/a'}.")

    # 7. Speech
    from .speech import tts

    backends = tts.available_backends()
    report.add(
        "Speech", PASS if backends != ["tone"] else WARN,
        "Available: " + ", ".join(backends),
        "" if backends != ["tone"] else "Only the tone fallback. Install espeak-ng.",
    )

    # 8. Audio output path, actually exercised
    if transmitter is not None:
        try:
            clip = transmitter.speaker.synthesize("Radio check, one two three.")
            report.add(
                "Audio output", PASS,
                f"Synthesized {clip.seconds:.1f} s at {clip.sample_rate} Hz.",
            )
        except Exception as exc:
            report.add(
                "Audio output", FAIL, f"{type(exc).__name__}: {exc}",
                "Check the speech backend and the sound device.",
            )

        # 9. Keying and transmit, only where it is permitted
        if mode.may_key and cfg.can_transmit:
            was_armed = transmitter.interlock.armed
            transmitter.interlock.arm()
            try:
                record = transmitter.send_tone(seconds=tone_seconds)
                if record.sent:
                    report.add(
                        "Push to talk and transmit", PASS,
                        f"Keyed and sent a {record.seconds:.1f} s tone. "
                        f"Key count {transmitter.ptt.key_count}.",
                        "Listen on a second receiver and set audio.output_gain.",
                    )
                else:
                    report.add(
                        "Push to talk and transmit", FAIL,
                        f"Refused: {record.refused_reason}. {record.refused_detail}",
                    )
                if transmitter.ptt.keyed:
                    report.add(
                        "Unkey", FAIL, "The transmitter is still keyed after the test.",
                        "Stop the station and check the keying wiring immediately.",
                    )
                else:
                    report.add("Unkey", PASS, "The transmitter released cleanly.")
            except Exception as exc:
                report.add("Push to talk and transmit", FAIL, f"{type(exc).__name__}: {exc}")
            finally:
                if not was_armed:
                    transmitter.interlock.disarm()
        else:
            report.add(
                "Push to talk and transmit", SKIP,
                "Not attempted: this configuration cannot key a radio.",
            )

    # 10. Audio input
    if cfg.audio.input_backend == "null":
        report.add("Audio input", SKIP, "No capture backend is configured.")
    else:
        try:
            from .radio.audio import build_source

            source = build_source(cfg)
            clip = source.record(1.0)
            level = _rms(clip)
            report.add(
                "Audio input", PASS if level > 0.0005 else WARN,
                f"Captured {clip.seconds:.1f} s, level {level:.4f}.",
                "" if level > 0.0005 else "Silence. Check the cable and the squelch.",
            )
        except Exception as exc:
            report.add("Audio input", FAIL, f"{type(exc).__name__}: {exc}")

    return report


def _rms(clip) -> float:
    from .speech.stt import rms

    return rms(clip.samples)
