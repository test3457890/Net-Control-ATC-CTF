#!/usr/bin/env python3
"""One command setup, on Linux, Windows, or macOS.

Deliberately depends on nothing but the standard library, because it is the thing
that installs the dependencies. It checks the Python version, makes a virtual
environment, installs the package, writes starter configuration, and tells you
what to do next.

    python3 install/bootstrap.py

It never installs anything outside the project directory, and it never needs
administrator rights.
"""

from __future__ import annotations

import argparse
import os
import platform
import subprocess
import sys
import venv
from pathlib import Path

MINIMUM = (3, 11)
ROOT = Path(__file__).resolve().parent.parent


def say(mark: str, text: str) -> None:
    print(f"  {mark:<6} {text}")


def check_python() -> bool:
    version = sys.version_info[:2]
    if version < MINIMUM:
        say("stop", f"Python {MINIMUM[0]}.{MINIMUM[1]} or newer is required. "
                    f"This is {version[0]}.{version[1]}.")
        if platform.system() == "Windows":
            say("", "Install it from python.org and tick 'Add python.exe to PATH'.")
        else:
            say("", "Try: sudo apt install python3.11 python3.11-venv")
        return False
    say("ok", f"Python {version[0]}.{version[1]}")
    return True


def venv_python(env: Path) -> Path:
    if platform.system() == "Windows":
        return env / "Scripts" / "python.exe"
    return env / "bin" / "python"


def make_venv(env: Path) -> bool:
    if venv_python(env).exists():
        say("ok", f"Virtual environment already present at {env}")
        return True
    say("", f"Creating a virtual environment at {env}")
    try:
        venv.EnvBuilder(with_pip=True, clear=False).create(env)
    except Exception as exc:
        say("stop", f"Could not create it: {exc}")
        if platform.system() == "Linux":
            say("", "On Debian or Ubuntu: sudo apt install python3-venv")
        return False
    say("ok", "Virtual environment created")
    return True


def pip_install(env: Path, args: list[str]) -> bool:
    command = [str(venv_python(env)), "-m", "pip", "install", "--quiet", *args]
    try:
        subprocess.run(command, check=True, cwd=ROOT, timeout=600)
        return True
    except subprocess.CalledProcessError as exc:
        say("stop", f"pip failed: {exc}")
        say("", "If this machine has no internet access, see docs/INSTALL.md "
                "for the offline procedure.")
        return False
    except OSError as exc:
        say("stop", f"Could not run pip: {exc}")
        return False
    except subprocess.TimeoutExpired:
        say("stop", "Dependency installation timed out. Check connectivity and retry.")
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Set up Net Control.")
    parser.add_argument("--venv", default=str(ROOT / ".venv"))
    parser.add_argument("--upgrade", action="store_true",
                        help="update an existing installation")
    parser.add_argument("--dev", action="store_true",
                        help="also install the test dependencies")
    parser.add_argument("--no-config", action="store_true",
                        help="skip writing starter configuration")
    args = parser.parse_args(argv)

    print()
    print("Net Control setup")
    print(f"  {platform.system()} {platform.release()}")
    print()

    if not check_python():
        return 1

    env = Path(args.venv).resolve()
    if not make_venv(env):
        return 1

    say("", "Installing dependencies")
    target = str(ROOT / "src") + ("[dev]" if args.dev else "")
    flags = ["--upgrade"] if args.upgrade else []
    if not pip_install(env, [*flags, "-e", target]):
        return 1
    say("ok", "Dependencies installed")

    python = venv_python(env)

    config = ROOT / "config" / "station.toml"
    if not args.no_config:
        if config.exists():
            say("ok", f"Configuration already present at {config}")
        else:
            result = subprocess.run([str(python), "-m", "netcontrol", "init", str(ROOT)],
                                    cwd=ROOT)
            if result.returncode != 0:
                say("stop", "Starter configuration could not be created.")
                return 1
    elif not config.exists():
        say("ok", "Dependencies installed; local configuration was skipped.")
        return 0

    print()
    say("", "Checking the installation")
    result = subprocess.run(
        [str(python), "-m", "netcontrol", "validate",
         "--config", str(ROOT / "config" / "station.toml")],
        cwd=ROOT,
    )

    # Report what this platform can and cannot do, before the operator finds out
    # the hard way.
    try:
        sys.path.insert(0, str(ROOT / "src"))
        sys.path.insert(0, str(ROOT))
        from netcontrol import platformsupport as ps

        print()
        print("This platform")
        say("ok", f"Startup: {ps.startup_method()}")
        say("ok", f"Speech: {ps.speech_install_hint()}")
        unusable = [
            b for b in ("cm108", "gpio")
            if not ps.keying_support(b).supported
        ]
        if unusable:
            say("warn", f"Keying backends not available here: {', '.join(unusable)}")
            say("", ps.keying_support(unusable[0]).alternative)
        say("ok", ps.serial_port_hint())
        if not ps.permissions_are_meaningful():
            say("warn", "POSIX permissions do not control access on Windows. "
                        "The station uses icacls for key files. See docs/WINDOWS.md.")
    except Exception:
        pass

    print()
    print("Next steps")
    activate = (r".venv\Scripts\activate" if platform.system() == "Windows"
                else "source .venv/bin/activate")
    print(f"  1. Activate the environment:  {activate}")
    print("  2. Set passwords:             netcontrol passwd operator")
    print("                                netcontrol passwd admin")
    print("  3. Sign the manifest:         netcontrol integrity --sign")
    print("  4. See permitted channels:    netcontrol bands")
    print("  5. Check the radio:           netcontrol radiotest")
    print("  6. Hear a whole net:          netcontrol selftest")
    print("  7. Run it:                    netcontrol serve")
    print()
    print("  The station starts in DEMO mode, which cannot key a radio.")
    print("  Read docs/LEGAL.md before changing that.")
    print()
    return 0 if result.returncode == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
