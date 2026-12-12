"""Check staff and competitor credentials.

Two levels, because they carry different risk:

    operator   can arm, hold, stop, and talk. Runs the event.
    admin      can additionally change the channel, the mode, and the station
               settings, and can read the integrity report.

Passwords and competitor access codes are stored as salted scrypt hashes. An
administrator sees a competitor code once when they issue it. Failed attempts
are counted and the account locks for a period, because
a four digit password on a laptop at a public event is otherwise a matter of
sitting down and typing.

Read the honest limits in docs/SECURITY.md. This keeps an ordinary participant out
of the back end. It does not keep out somebody who owns the machine.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
from dataclasses import dataclass, field
from functools import cache

OPERATOR = "operator"
ADMIN = "admin"
COMPETITOR = "competitor"
ROLES = (OPERATOR, ADMIN)

# scrypt parameters. n=2**15 takes roughly a tenth of a second on a laptop, which
# is unnoticeable to a person logging in and expensive to a script guessing.
_N = 2**15
_R = 8
_P = 1
_DKLEN = 32

# scrypt at these parameters needs 128 * n * r bytes, which is 32 MB, and that is
# exactly OpenSSL's default ceiling. Raise the ceiling rather than weakening the
# parameters, because the cost is the point.
_MAXMEM = 128 * _N * _R * 2


def hash_password(password: str, salt: bytes | None = None) -> str:
    """Produce a storable hash string: scrypt$salt$digest, both base64."""
    if not password:
        raise ValueError("An empty password cannot be hashed.")
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=_N, r=_R, p=_P, dklen=_DKLEN,
        maxmem=_MAXMEM,
    )
    return "scrypt${}${}".format(
        base64.b64encode(salt).decode(), base64.b64encode(digest).decode()
    )


def verify_password(password: str, stored: str) -> bool:
    """Constant time check of a password against a stored hash."""
    if not password or not stored:
        return False
    try:
        scheme, salt_b64, digest_b64 = stored.split("$")
    except ValueError:
        return False
    if scheme != "scrypt":
        return False
    try:
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
    except Exception:
        return False
    candidate = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=_N, r=_R, p=_P, dklen=_DKLEN,
        maxmem=_MAXMEM,
    )
    return hmac.compare_digest(candidate, expected)


def looks_hashed(value: str) -> bool:
    return isinstance(value, str) and value.startswith("scrypt$")


@cache
def _dummy_competitor_hash() -> str:
    return hash_password(secrets.token_urlsafe(32))


@dataclass
class Attempt:
    failures: int = 0
    locked_until: float = 0.0
    last_attempt: float = 0.0


@dataclass
class AuthResult:
    ok: bool
    role: str = ""
    reason: str = ""
    retry_after_s: float = 0.0
    busy: bool = False


class SessionGrants:
    """Revocable sessions for the local station process."""

    def __init__(self, lifetime_seconds: float):
        self._lifetime = lifetime_seconds
        self._sessions: dict[str, tuple[str, float]] = {}
        self._lock = threading.Lock()

    def issue(self, role: str) -> str:
        token = new_session_token()
        with self._lock:
            now = time.monotonic()
            self._sessions = {key: value for key, value in self._sessions.items() if value[1] > now}
            if len(self._sessions) >= 256:
                self._sessions.pop(next(iter(self._sessions)))
            self._sessions[token] = (role, now + self._lifetime)
        return token

    def role(self, token: str) -> str:
        with self._lock:
            grant = self._sessions.get(token)
            if grant is not None and grant[1] > time.monotonic():
                return grant[0]
            self._sessions.pop(token, None)
            return ""

    def revoke(self, token: str) -> None:
        with self._lock:
            self._sessions.pop(token, None)


@dataclass
class Authenticator:
    """Checks credentials and rate limits the checking."""

    operator_hash: str = ""
    admin_hash: str = ""
    max_failures: int = 5
    lockout_s: float = 300.0
    clock: object = field(default=time.monotonic)

    def __post_init__(self) -> None:
        self._lock = threading.RLock()
        self._password_slots = threading.BoundedSemaphore(2)
        self._attempts: dict[str, Attempt] = {}
        self.audit: list[tuple[float, str, str, bool]] = []

    # ------------------------------------------------------------- configured

    @property
    def operator_configured(self) -> bool:
        return looks_hashed(self.operator_hash)

    @property
    def admin_configured(self) -> bool:
        return looks_hashed(self.admin_hash)

    def missing(self) -> list[str]:
        out = []
        if not self.operator_configured:
            out.append(OPERATOR)
        if not self.admin_configured:
            out.append(ADMIN)
        return out

    # -------------------------------------------------------------- checking

    def authenticate(self, role: str, password: str, who: str = "console") -> AuthResult:
        role = str(role).strip().lower()
        if role not in ROLES:
            return AuthResult(False, reason=f"Unknown role '{role}'.")
        stored = self.admin_hash if role == ADMIN else self.operator_hash
        return self._check_password(role, password, who, stored)

    def authenticate_competitor(self, password: str, stored: str, who: str) -> AuthResult:
        # Equal work for registered and unregistered team names.
        return self._check_password(COMPETITOR, password, who, stored)

    def confirm_admin(self, password: str, who: str) -> AuthResult:
        return self._check_password(ADMIN, password, "confirm:" + who, self.admin_hash)

    def _check_password(self, role: str, password: str, who: str, stored: str) -> AuthResult:
        if not self._password_slots.acquire(blocking=False):
            return AuthResult(False, reason="Sign-in is busy. Try again shortly.", retry_after_s=1, busy=True)
        try:
            return self._verify_attempt(role, password, who, stored)
        finally:
            self._password_slots.release()

    def _verify_attempt(self, role: str, password: str, who: str, stored: str) -> AuthResult:
        with self._lock:
            key = f"{role}:{who}"
            now = float(self.clock())
            if key not in self._attempts and len(self._attempts) >= 4096:
                stale = now - max(self.lockout_s, 60)
                self._attempts = {name: attempt for name, attempt in self._attempts.items()
                                  if attempt.last_attempt > stale or attempt.locked_until > now}
            if key not in self._attempts and len(self._attempts) >= 4096:
                return AuthResult(False, reason="Sign-in is busy. Try again shortly.", retry_after_s=1, busy=True)
            state = self._attempts.setdefault(key, Attempt())
            state.last_attempt = now

            if state.locked_until > now:
                wait = state.locked_until - now
                self._record(role, who, False)
                return AuthResult(
                    False,
                    reason=(
                        f"Too many failed attempts. Locked for another "
                        f"{wait:.0f} seconds."
                    ),
                    retry_after_s=wait,
                )

            if role == COMPETITOR and not stored:
                stored = _dummy_competitor_hash()
            if not looks_hashed(stored):
                self._record(role, who, False)
                return AuthResult(
                    False,
                    reason=(
                        f"No {role} password is set. Run 'netcontrol passwd "
                        f"{role}' and put the hash in the station file."
                    ),
                )

            if verify_password(password, stored):
                self._attempts.pop(key, None)
                self._record(role, who, True)
                return AuthResult(True, role=role)

            state.failures += 1
            if state.failures >= self.max_failures:
                state.locked_until = now + self.lockout_s
                state.failures = 0
                self._record(role, who, False)
                return AuthResult(
                    False,
                    reason=(
                        f"Too many failed attempts. Locked for "
                        f"{self.lockout_s:.0f} seconds."
                    ),
                    retry_after_s=self.lockout_s,
                )

            remaining = self.max_failures - state.failures
            self._record(role, who, False)
            return AuthResult(
                False,
                reason=f"Incorrect password. {remaining} attempts before lockout.",
            )

    def _record(self, role: str, who: str, ok: bool) -> None:
        self.audit.append((float(self.clock()), role, who, ok))
        if len(self.audit) > 500:
            del self.audit[: len(self.audit) - 500]

    def failed_attempts(self) -> int:
        return sum(1 for _, _, _, ok in self.audit if not ok)


def build_authenticator(cfg) -> Authenticator:
    return Authenticator(
        operator_hash=cfg.admin.operator_password_hash,
        admin_hash=cfg.admin.admin_password_hash,
        max_failures=cfg.admin.max_failures,
        lockout_s=cfg.admin.lockout_s,
    )


def new_session_token() -> str:
    return secrets.token_urlsafe(24)
