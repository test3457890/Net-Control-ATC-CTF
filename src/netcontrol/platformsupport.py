"""What differs between Windows, Linux, and macOS.

Kept in one file so the differences are stated rather than discovered. The rule
throughout: when a capability does not exist on this platform, say so by name and
say what to use instead. "No hidraw devices found" is a useless message on
Windows, where hidraw has never existed.
"""

from __future__ import annotations

import os
import platform
import shutil
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path

WINDOWS = "Windows"
LINUX = "Linux"
MACOS = "Darwin"


def system() -> str:
    return platform.system()


def is_windows() -> bool:
    return system() == WINDOWS


def is_linux() -> bool:
    return system() == LINUX


def is_macos() -> bool:
    return system() == MACOS


# ------------------------------------------------------------------- keying


@dataclass(frozen=True)
class BackendSupport:
    supported: bool
    reason: str = ""
    alternative: str = ""


def keying_support(backend: str, on: str | None = None) -> BackendSupport:
    """Whether a keying backend can work on this platform at all."""
    host = on or system()

    if backend in ("null", "vox"):
        return BackendSupport(True)

    if backend in ("serial_rts", "serial_dtr"):
        # pyserial works everywhere. Only the port naming differs.
        return BackendSupport(True)

    if backend == "cm108":
        if host == WINDOWS:
            return BackendSupport(
                False,
                "CM108 keying writes to a Linux hidraw node, and Windows has no "
                "such device.",
                "On Windows use serial_rts or serial_dtr with a USB serial "
                "adapter, or a commercial interface that presents a COM port.",
            )
        if host == MACOS:
            return BackendSupport(
                False,
                "macOS does not expose hidraw nodes either.",
                "Use serial_rts or serial_dtr.",
            )
        return BackendSupport(True)

    if backend == "gpio":
        if host != LINUX:
            return BackendSupport(
                False,
                f"GPIO keying needs a single board computer running Linux, not {host}.",
                "Use serial_rts or serial_dtr.",
            )
        return BackendSupport(True)

    return BackendSupport(False, f"Unknown keying backend '{backend}'.")


def serial_port_hint() -> str:
    if is_windows():
        return "On Windows a serial port is named COM3, COM4, and so on."
    if is_macos():
        return "On macOS a serial port looks like /dev/cu.usbserial-0001."
    return "On Linux a serial port looks like /dev/ttyUSB0."


# -------------------------------------------------------------------- speech


def preferred_speech_order() -> list[str]:
    """Best speech engine first, for this platform.

    On Windows pyttsx3 drives SAPI5, which is present on every installation, so
    it goes first there. Elsewhere piper and espeak-ng are better over a narrow
    band radio.
    """
    if is_windows():
        return ["piper", "espeak", "pyttsx3"]
    if is_macos():
        return ["piper", "say", "espeak", "pyttsx3"]
    return ["piper", "espeak", "pyttsx3"]


def speech_install_hint() -> str:
    if is_windows():
        return (
            "On Windows: pip install pyttsx3, which uses the SAPI5 voices "
            "already installed. For better narrow band audio, install piper."
        )
    if is_macos():
        return "On macOS the built in 'say' command is used automatically."
    return "On Debian or Ubuntu: sudo apt install espeak-ng"


# --------------------------------------------------------------------- audio


def audio_player() -> str:
    """A command line audio player, if this platform has one."""
    candidates = ["afplay", "aplay", "paplay", "play"] if not is_windows() else []
    for candidate in candidates:
        found = shutil.which(candidate)
        if found:
            return candidate
    return ""


def audio_backend_support(backend: str) -> BackendSupport:
    if backend != "command":
        return BackendSupport(True)
    if is_windows():
        return BackendSupport(
            False,
            "Windows has no standard command line audio player.",
            "Use audio.output_backend = \"sounddevice\", or \"file\" to write "
            "WAV files instead.",
        )
    if not audio_player():
        return BackendSupport(
            False,
            "No command line audio player was found.",
            "Install alsa-utils, or use the sounddevice backend.",
        )
    return BackendSupport(True)


# --------------------------------------------------------------- permissions


@dataclass
class PermissionResult:
    restricted: bool
    detail: str
    remedy: str = ""


def restrict_to_owner(path: Path) -> PermissionResult:
    """Make a file readable only by its owner, on whichever platform this is.

    On POSIX that is a chmod. On Windows it needs an ACL change, because the
    POSIX mode bits Python sets there do not control access. Reporting honestly
    matters: a key file that silently stayed world readable is worse than one
    that said it could not be locked down.
    """
    path = Path(path)
    if not path.exists():
        return PermissionResult(False, f"{path} does not exist.")

    if not is_windows():
        try:
            os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
            return PermissionResult(True, f"{path} is mode 0600.")
        except OSError as exc:
            return PermissionResult(
                False, f"Could not change permissions on {path}: {exc}",
                f"chmod 600 {path}",
            )

    # Windows. icacls is present on every supported version.
    user = os.environ.get("USERNAME", "")
    if not user:
        return PermissionResult(
            False, "Could not determine the current user.",
            f'icacls "{path}" /inheritance:r /grant:r "%USERNAME%:F"',
        )
    try:
        subprocess.run(
            ["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:F"],
            check=True, capture_output=True, timeout=20,
        )
        return PermissionResult(True, f"{path} is restricted to {user}.")
    except (subprocess.SubprocessError, OSError) as exc:
        return PermissionResult(
            False,
            f"Could not restrict {path} with icacls: {exc}",
            f'Run as the owner: icacls "{path}" /inheritance:r /grant:r "{user}:F"',
        )


def permissions_are_meaningful() -> bool:
    """True where POSIX mode bits actually control access."""
    return not is_windows()


# ------------------------------------------------------------------ devices


def device_scan_note(kind: str) -> str:
    """Why a device kind found nothing, when the reason is the platform."""
    if kind == "hidraw" and is_windows():
        return (
            "Windows has no hidraw devices. CM108 keying is a Linux arrangement. "
            "Use a USB serial adapter and serial_rts or serial_dtr instead."
        )
    if kind == "hidraw" and is_macos():
        return "macOS has no hidraw devices. Use serial keying."
    return ""


def startup_method() -> str:
    if is_windows():
        return "a Scheduled Task, registered by install/install-windows.ps1"
    if is_macos():
        return "a launchd agent, see docs/INSTALL.md"
    return "a systemd unit, install/netcontrol.service"


def summary() -> dict:
    """What this machine is, for the log and the admin portal."""
    return {
        "system": system(),
        "release": platform.release(),
        "python": platform.python_version(),
        "machine": platform.machine(),
        "permissions_meaningful": permissions_are_meaningful(),
        "speech_order": preferred_speech_order(),
        "audio_player": audio_player() or "none",
        "startup": startup_method(),
    }
