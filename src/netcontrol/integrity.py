"""Tamper detection.

A manifest of every file that decides what the station may do, each with its
SHA-256, and the whole manifest signed with an HMAC key held outside the
application directory. At startup the manifest is verified and the files are
re-hashed. A mismatch halts the program in live mode.

Read docs/SECURITY.md before relying on this. The honest summary:

    This detects tampering. It does not prevent it.

An attacker who can edit `bands.py` can usually also edit `integrity.py`. What
stops that is not this module, it is the operating system: run the station as a
user who owns nothing, make the install read only to that user, and keep the
signing key somewhere the station account cannot read. Then this module is what
notices. `netcontrol harden` sets those permissions up.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import stat
from dataclasses import dataclass, field
from pathlib import Path

MANIFEST_NAME = "integrity.json"
KEY_NAME = "integrity.key"

#: Files whose contents change what the station is allowed to do. A change to any
#: of these is a change to the legal behaviour of the station.
PROTECTED = (
    "bands.py",
    "modes.py",
    "compliance.py",
    "config.py",
    "auth.py",
    "integrity.py",
    "ai.py",
    "atc.py",
    "radio/interlock.py",
    "radio/station_id.py",
    "radio/transmitter.py",
    "radio/ptt.py",
    "net/controller.py",
    "server/app.py",
)

OK = "ok"
MODIFIED = "modified"
MISSING = "missing"
ADDED = "added"
UNSIGNED = "unsigned"
NO_MANIFEST = "no_manifest"
BAD_SIGNATURE = "bad_signature"


@dataclass
class Report:
    status: str
    checked: int = 0
    problems: list[tuple[str, str]] = field(default_factory=list)
    detail: str = ""

    @property
    def clean(self) -> bool:
        return self.status == OK

    def summary(self) -> str:
        if self.clean:
            return f"{self.checked} protected files verified."
        if self.status == NO_MANIFEST:
            return "No integrity manifest. Run: netcontrol integrity --sign"
        if self.status == BAD_SIGNATURE:
            return "The manifest signature does not verify. " + self.detail
        lines = [f"{len(self.problems)} protected file(s) differ from the manifest:"]
        for name, what in self.problems:
            lines.append(f"  {what:<9} {name}")
        return "\n".join(lines)


def package_root() -> Path:
    return Path(__file__).resolve().parent


def digest(path: Path) -> str:
    sha = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(65536), b""):
            sha.update(block)
    return sha.hexdigest()


# ---------------------------------------------------------------------- keys


def key_path(cfg=None) -> Path:
    """Where the signing key lives.

    Outside the package directory on purpose. If it sat beside the code, anyone
    who could edit the code could re-sign it and the check would prove nothing.
    """
    override = os.environ.get("NETCONTROL_INTEGRITY_KEY")
    if override:
        return Path(override)
    if cfg is not None and getattr(cfg.admin, "integrity_key_path", ""):
        return Path(cfg.admin.integrity_key_path)
    return package_root().parent / "var" / KEY_NAME


def load_key(cfg=None) -> bytes | None:
    path = key_path(cfg)
    if not path.exists():
        return None
    try:
        return path.read_bytes()
    except OSError:
        return None


def create_key(cfg=None, overwrite: bool = False) -> Path:
    import secrets

    path = key_path(cfg)
    if path.exists() and not overwrite:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    handle = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(handle, secrets.token_bytes(48))
    finally:
        os.close(handle)
    # On POSIX this is a chmod. On Windows it is an icacls call, because the mode
    # bits Python sets there do not control access. The result is returned so the
    # caller can tell the operator if the key could not be locked down.
    from . import platformsupport

    result = platformsupport.restrict_to_owner(path)
    if not result.restricted:
        import warnings

        warnings.warn(
            f"The integrity key at {path} could not be restricted to its owner. "
            f"{result.detail} {result.remedy}",
            stacklevel=2,
        )
    return path


# ------------------------------------------------------------------ manifest


def manifest_path() -> Path:
    return package_root() / MANIFEST_NAME


def build_manifest() -> dict:
    root = package_root()
    files = {}
    for name in PROTECTED:
        path = root / name
        files[name] = digest(path) if path.exists() else "missing"
    return {"version": 1, "files": files}


def sign(cfg=None) -> Path:
    """Write a signed manifest of the current files."""
    key = load_key(cfg)
    if key is None:
        create_key(cfg)
        key = load_key(cfg)
    if key is None:  # pragma: no cover - only if the filesystem refused
        raise OSError("Could not create an integrity key.")

    body = build_manifest()
    payload = json.dumps(body["files"], sort_keys=True, separators=(",", ":"))
    body["signature"] = hmac.new(key, payload.encode("utf-8"), hashlib.sha256).hexdigest()

    path = manifest_path()
    path.write_text(json.dumps(body, indent=2, sort_keys=True), encoding="utf-8")
    return path


def verify(cfg=None) -> Report:
    """Check every protected file against the signed manifest."""
    path = manifest_path()
    if not path.exists():
        return Report(NO_MANIFEST)

    try:
        body = json.loads(path.read_text(encoding="utf-8"))
        recorded = body["files"]
        signature = body.get("signature", "")
    except (OSError, ValueError, KeyError) as exc:
        return Report(BAD_SIGNATURE, detail=f"The manifest will not parse: {exc}")

    key = load_key(cfg)
    if key is None:
        return Report(
            UNSIGNED,
            detail=(
                f"No signing key at {key_path(cfg)}, so the manifest cannot be "
                f"trusted. Run: netcontrol integrity --sign"
            ),
        )

    payload = json.dumps(recorded, sort_keys=True, separators=(",", ":"))
    expected = hmac.new(key, payload.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        return Report(
            BAD_SIGNATURE,
            detail=(
                "Either the manifest was edited without the key, or it was "
                "signed with a different key."
            ),
        )

    root = package_root()
    problems: list[tuple[str, str]] = []
    for name, recorded_hash in sorted(recorded.items()):
        file_path = root / name
        if not file_path.exists():
            if recorded_hash != "missing":
                problems.append((name, MISSING))
            continue
        if recorded_hash == "missing":
            problems.append((name, ADDED))
        elif digest(file_path) != recorded_hash:
            problems.append((name, MODIFIED))

    # A protected file that exists but is not in the manifest is also a problem,
    # because otherwise a new file could be added without being noticed.
    for name in PROTECTED:
        if name not in recorded and (root / name).exists():
            problems.append((name, ADDED))

    if problems:
        return Report(MODIFIED, checked=len(recorded), problems=problems)
    return Report(OK, checked=len(recorded))


# -------------------------------------------------------------- the gate


class IntegrityError(Exception):
    """Raised when a mode that can transmit is started with modified files."""


def enforce(cfg, report: Report | None = None) -> Report:
    """Decide what a given report means for a given mode.

    Live mode halts. Test mode halts, because an administrator proving the
    system works should be proving the real system works. Demo mode warns and
    continues, because demo cannot key a radio and a student on a laptop should
    not be locked out by a missing signing key.
    """
    report = report or verify(cfg)
    if report.clean:
        return report

    if not cfg.mode_spec.may_key:
        return report

    raise IntegrityError(
        f"{report.summary()}\n\n"
        f"This station is in {cfg.mode_spec.label} mode, which can key a "
        f"transmitter, so it will not start with protected files in this state.\n"
        f"If you changed them on purpose: netcontrol integrity --sign\n"
        f"If you did not: reinstall from a known good copy. See docs/SECURITY.md."
    )
