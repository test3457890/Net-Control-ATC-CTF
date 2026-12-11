"""Every error this program raises on purpose."""

from __future__ import annotations


class NetControlError(Exception):
    """Base class, so a caller can catch everything from this package."""


class ConfigError(NetControlError):
    """The station file cannot be used as written."""


class ComplianceError(NetControlError):
    """The configuration would put the station outside the rules."""


class ChallengeError(NetControlError):
    """The challenge file cannot be used as written."""


class HardwareError(NetControlError):
    """A keying or audio device did not do what it was asked."""


class SpeechError(NetControlError):
    """No usable speech engine, or synthesis failed."""
