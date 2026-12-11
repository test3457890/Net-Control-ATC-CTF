"""What may go on the air, and whether this station may start at all.

The awkward part of putting a capture the flag event on an amateur frequency is
that the event is made of encoded strings and 47 CFR 97.113(a)(4) prohibits
messages encoded to obscure their meaning. The resolution is a split: the
puzzle stays on the computer, and the radio carries plain language about the
state of the net. This module enforces that split.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from . import bands
from .config import Config

# A flag is conventionally word{payload}. That shape is the clearest signal
# that something belongs on the screen rather than on the air.
_FLAG = re.compile(r"[A-Za-z0-9_]{2,}\{[^}]{1,200}\}")

# Long hexadecimal runs: hashes, keys, encoded blobs.
_HEX = re.compile(r"\b[0-9a-fA-F]{24,}\b")

# Base64 looking runs. Length alone is not enough, ordinary words can be long,
# so entropy is checked as well.
_B64 = re.compile(r"\b[A-Za-z0-9+/]{20,}={0,2}\b")

_CIPHER_WORDS = re.compile(
    r"\b(cipher|ciphertext|base64|rot13|decode|decrypt|encrypt|payload|hash|"
    r"xor|hex ?dump|steg|steganograph\w*)\b",
    re.IGNORECASE,
)

REASON = "content_policy"


@dataclass(frozen=True)
class ScreenResult:
    allowed: bool
    reason: str = ""
    detail: str = ""
    citation: str = ""

    def __bool__(self) -> bool:
        return self.allowed


ALLOWED = ScreenResult(True)


def shannon_entropy(text: str) -> float:
    """Bits per character. Ordinary English sits near 3 to 4, encoded data higher."""
    if not text:
        return 0.0
    counts: dict[str, int] = {}
    for ch in text:
        counts[ch] = counts.get(ch, 0) + 1
    total = len(text)
    return -sum((n / total) * math.log2(n / total) for n in counts.values())


def looks_encoded(token: str) -> bool:
    """A token that carries more information per character than words do."""
    if len(token) < 20:
        return False
    if token.isalpha() and token.islower():
        # A long lowercase word is a long word, not a payload.
        return shannon_entropy(token) > 4.2
    return shannon_entropy(token) > 3.6


def screen(text: str, *, service_screens: bool = True) -> ScreenResult:
    """Decide whether a message may be transmitted.

    service_screens is false for simulation and the dummy load, where nothing
    radiates and therefore no message rule applies.
    """
    if not service_screens:
        return ALLOWED

    stripped = text.strip()
    if not stripped:
        return ScreenResult(False, REASON, "The message is empty.")

    match = _FLAG.search(stripped)
    if match:
        return ScreenResult(
            False,
            REASON,
            f"Looks like a flag string: {_redact(match.group(0))}",
            "47 CFR 97.113(a)(4)",
        )

    match = _HEX.search(stripped)
    if match:
        return ScreenResult(
            False,
            REASON,
            f"Long hexadecimal run: {_redact(match.group(0))}",
            "47 CFR 97.113(a)(4)",
        )

    for candidate in _B64.finditer(stripped):
        token = candidate.group(0)
        if looks_encoded(token):
            return ScreenResult(
                False,
                REASON,
                f"High entropy block: {_redact(token)}",
                "47 CFR 97.113(a)(4)",
            )

    if _CIPHER_WORDS.search(stripped):
        for token in re.findall(r"\S{12,}", stripped):
            if looks_encoded(token):
                return ScreenResult(
                    False,
                    REASON,
                    f"Cipher vocabulary beside a high entropy token: {_redact(token)}",
                    "47 CFR 97.113(a)(4)",
                )

    return ALLOWED


def _redact(token: str) -> str:
    if len(token) <= 12:
        return token
    return f"{token[:6]}...{token[-4:]}"


# ------------------------------------------------------------------ preflight


@dataclass(frozen=True)
class Finding:
    level: str  # ok, warn, stop
    text: str

    @property
    def blocking(self) -> bool:
        return self.level == "stop"


def preflight(cfg: Config) -> list[Finding]:
    """Everything worth saying about this station before it starts.

    Configuration that is outright illegal has already been refused by the
    loader. What is left here is advice, plus a small number of conditions that
    should stop an event even though they parse.
    """
    profile = cfg.profile
    mode = cfg.mode_spec
    out: list[Finding] = [
        Finding("ok" if not mode.may_key else "warn", mode.banner),
        Finding("ok", f"Service: {profile.label}"),
    ]

    if profile.radiates and cfg.can_transmit:
        service = bands.SERVICES.get(profile.name)
        if service is not None:
            out.append(Finding("warn", f"Licence: {service.licence_detail}"))
            out.append(
                Finding(
                    "warn",
                    "Equipment: " + service.certification_detail,
                )
            )
            out.append(
                Finding(
                    "ok" if cfg.station.certified_radio else "stop",
                    (
                        f"Operator asserts the radio is certified: "
                        f"{cfg.station.radio_model or 'model not stated'}"
                    )
                    if cfg.station.certified_radio
                    else "station.certified_radio is false. This station may not transmit.",
                )
            )

    if not cfg.can_transmit:
        out.append(
            Finding(
                "ok",
                "This station cannot transmit. Announcements are synthesized, "
                "timed, screened, logged, and written to files.",
            )
        )
    else:
        out.append(Finding("warn", "This station is configured to transmit."))
        out.append(
            Finding(
                "ok",
                f"Control operator: {cfg.station.operator or 'not named'}",
            )
        )
        found = cfg.channel
        if found is None:
            out.append(Finding("stop", "No channel selected."))
        else:
            out.append(Finding("ok", f"Channel: {found.describe()}"))
            out.append(
                Finding(
                    "warn",
                    f"Power limit {found.max_watts:g} W. Nothing in software can "
                    f"measure your output. Check the radio.",
                )
            )
            if found.is_repeater:
                out.append(Finding("warn", found.note))
        if cfg.ptt.backend == "vox":
            out.append(
                Finding(
                    "warn",
                    "VOX keying is a bench arrangement. The computer cannot "
                    "unkey the radio, so the watchdog protects nothing.",
                )
            )

    if cfg.callsign:
        out.append(Finding("ok", f"Call sign: {cfg.callsign}"))
        out.append(
            Finding(
                "ok",
                f"Identification every {cfg.ident.interval_s} s, limit "
                f"{profile.max_ident_interval_s} s. Mode: {cfg.ident.mode}.",
            )
        )
    elif profile.radiates:
        out.append(Finding("stop", "No call sign, and this service requires one."))
    else:
        out.append(
            Finding("warn", "No call sign configured. Nothing will identify.")
        )

    if profile.screens_content:
        out.append(
            Finding("ok", "Outbound messages are screened for encoded content.")
        )
    else:
        out.append(
            Finding(
                "warn",
                "Content screening is off for this service. Nothing radiates, "
                "or the service has no equivalent rule.",
            )
        )

    if cfg.audio.output_gain > 0.6 and cfg.can_transmit:
        out.append(
            Finding(
                "warn",
                f"audio.output_gain is {cfg.audio.output_gain}. That is high. "
                "Over deviation is the usual cause of audio nobody can copy.",
            )
        )

    if cfg.ai.enabled:
        out.append(
            Finding(
                "warn",
                "Generated replies are enabled. Every one is capped and "
                "screened before it can reach the transmitter.",
            )
        )

    return out


def blocking(findings: list[Finding]) -> list[Finding]:
    return [f for f in findings if f.blocking]
