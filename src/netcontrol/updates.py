"""Explicit source updates for the local launcher. No web install endpoint."""
from __future__ import annotations

import os
import re
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

REPOSITORY = "test3457890/Net-Control-ATC-CTF"
ORIGINS = {
    f"https://github.com/{REPOSITORY}", f"https://github.com/{REPOSITORY}.git",
    f"git@github.com:{REPOSITORY}.git", f"ssh://git@github.com/{REPOSITORY}.git",
}


class UpdateError(RuntimeError):
    pass


@contextmanager
def exclusive(path: Path):
    """Hold a process lock; the OS releases it even if the process exits unexpectedly."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        # Lock one byte. On Windows a lock may span beyond the end of a file.
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise UpdateError(f"Another local process holds {path.name}. Close it and retry.") from exc
        yield


def recovery_marker(root: Path) -> Path:
    return root / "var" / "update-pending"


def station_lock(root: Path) -> Path:
    return root / "var" / "station.lock"


def git(root: Path, *args: str) -> str:
    executable = "git"
    if os.name == "nt" and root.name == "workstation":
        bundled_git = root.parent / "runtime" / "git" / "cmd" / "git.exe"
        if bundled_git.is_file():
            executable = str(bundled_git)
    try:
        result = subprocess.run([executable, "-C", str(root), *args], capture_output=True,
                                env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="Never"),
                                text=True, timeout=15 if args[0] == "ls-remote" else 90,
                                check=True)
        return result.stdout.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        # Do not echo arbitrary remote output, which can include credentials.
        raise UpdateError(f"Git {args[0]} failed. Check Git, connectivity and repository access.") from exc


@dataclass(frozen=True)
class Revision:
    current: str
    latest: str

    @property
    def available(self) -> bool:
        return self.current != self.latest


def validate_checkout(root: Path) -> None:
    if Path(git(root, "rev-parse", "--show-toplevel")).resolve() != root.resolve():
        raise UpdateError("Use the original Git checkout, not a ZIP download.")
    if git(root, "remote", "get-url", "origin") not in ORIGINS:
        raise UpdateError("Only the official Net-Control-ATC-CTF origin is supported.")


def check(root: Path) -> Revision:
    validate_checkout(root)
    current = git(root, "rev-parse", "HEAD")
    advertised = git(root, "ls-remote", "--exit-code", "origin", "refs/heads/main")
    match = re.fullmatch(r"([a-f0-9]{40})\s+refs/heads/main", advertised)
    if not match:
        raise UpdateError("GitHub did not return a valid main revision.")
    return Revision(current, match[1])


def apply(root: Path, revision: Revision) -> None:
    """Fast forward a stopped checkout. Never stash, reset, or force overwrite."""
    validate_checkout(root)
    if not all(re.fullmatch(r"[a-f0-9]{40}", ref) for ref in (revision.current, revision.latest)):
        raise UpdateError("The checked revisions are invalid. Check again.")
    if not revision.available:
        return

    def unchanged():
        if git(root, "branch", "--show-current") != "main":
            raise UpdateError("Switch to main before updating.")
        if git(root, "rev-parse", "HEAD") != revision.current:
            raise UpdateError("The checkout changed. Check again.")
        if git(root, "status", "--porcelain", "--untracked-files=all"):
            raise UpdateError("Commit or move local changes before updating.")

    unchanged()
    git(root, "fetch", "--no-tags", "origin", "refs/heads/main")
    if git(root, "rev-parse", "FETCH_HEAD") != revision.latest:
        raise UpdateError("GitHub main moved. Check again before installing.")
    unchanged()
    # merge refuses divergence, local edits, and ignored files it would replace.
    git(root, "merge", "--ff-only", "--no-overwrite-ignore", revision.latest)


def prepare(root: Path, python: str, revision: Revision | None = None) -> None:
    """Install and validate in place; a failed preparation requires local repair."""
    marker = recovery_marker(root)
    with exclusive(station_lock(root)):
        had_marker = marker.exists()
        marker.touch()
        if revision is not None:
            try:
                apply(root, revision)
            except UpdateError:
                # A refusal before changing source doesn't require a repair.
                if not had_marker:
                    try:
                        if git(root, "rev-parse", "HEAD") == revision.current:
                            marker.unlink(missing_ok=True)
                    except UpdateError:
                        pass
                raise
        for label, args, timeout in (
            ("Dependency installation", ["pip", "install", "-e", str(root / "src")], 300),
            ("Demo configuration validation", ["netcontrol", "validate", "--desktop-demo",
                                               "--config", str(root / "config/station.toml")], 60),
        ):
            try:
                subprocess.run([python, "-m", *args], cwd=root, check=True, timeout=timeout)
            except (OSError, subprocess.SubprocessError) as exc:
                raise UpdateError(f"{label} failed. See the launcher terminal, fix the issue, and select Repair installation.") from exc
        marker.unlink(missing_ok=True)
