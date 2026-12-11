"""Explicit source updates for the local launcher. No web install endpoint."""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

REPOSITORY = "test3457890/Net-Control-ATC-CTF"
ORIGINS = {
    f"https://github.com/{REPOSITORY}", f"https://github.com/{REPOSITORY}.git",
    f"git@github.com:{REPOSITORY}.git", f"ssh://git@github.com/{REPOSITORY}.git",
}


class UpdateError(RuntimeError):
    pass


def git(root: Path, *args: str) -> str:
    try:
        result = subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                                text=True, timeout=90, check=True)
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
