"""Generated replies.

A station that answers automatically is the interesting part of this project
and the part most able to embarrass its operator, so the rules are strict:

- the default backend is offline and deterministic, and generates nothing new
- every reply is capped at a word count before it goes anywhere
- every reply passes the same content screen as any other outbound message
- a reply that fails either check is refused, not truncated into legality

The generator never touches the transmitter. It returns text, and the ordinary
transmit path decides whether that text may be said.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import compliance

REFUSED_LENGTH = "generated_too_long"
REFUSED_CONTENT = "generated_content_policy"
REFUSED_EMPTY = "generated_empty"


@dataclass(frozen=True)
class Reply:
    text: str
    allowed: bool
    reason: str = ""
    detail: str = ""
    backend: str = ""

    def __bool__(self) -> bool:
        return self.allowed


class Backend:
    """Base class. A backend turns a heard utterance into candidate text."""

    name = "base"

    def generate(self, heard: str, context: dict | None = None) -> str:  # pragma: no cover
        raise NotImplementedError


class OfflineBackend(Backend):
    """The default. Matches what was heard against a fixed table.

    Nothing is invented. Every possible output is written here in the source,
    which is what makes this safe to key a transmitter with.
    """

    name = "offline"

    RULES: list[tuple[str, str]] = [
        (r"\b(radio ?check|how do you (copy|read)|check)\b",
         "Net control copies you loud and clear."),
        (r"\b(say again|repeat|did not copy|negative copy)\b",
         "Net control acknowledges. Standing by to say again."),
        (r"\b(standings|score|scores|leaderboard)\b",
         "Net control will read the standings shortly. Stand by."),
        (r"\b(check ?in|checking in|reporting in)\b",
         "Net control copies your check in. Stand by for tasking."),
        (r"\b(emergency|urgent|break break|mayday)\b",
         "Net control acknowledges priority traffic. All other stations stand by."),
        (r"\b(out|clear|sign(ing)? off)\b",
         "Net control copies. Thank you."),
    ]

    DEFAULT = "Net control copies. Stand by."

    def generate(self, heard: str, context: dict | None = None) -> str:
        text = heard.lower()
        for pattern, reply in self.RULES:
            if re.search(pattern, text):
                return reply
        return self.DEFAULT


class EchoBackend(Backend):
    """Reads back what it heard. Useful for testing the receive path."""

    name = "echo"

    def generate(self, heard: str, context: dict | None = None) -> str:
        cleaned = " ".join(heard.split())
        if not cleaned:
            return ""
        return f"Net control copies the following. {cleaned}. Over."


BACKENDS: dict[str, type[Backend]] = {
    "offline": OfflineBackend,
    "echo": EchoBackend,
}


def build_backend(name: str) -> Backend:
    cls = BACKENDS.get(name)
    if cls is None:
        raise ValueError(
            f"Unknown ai backend '{name}'. Choose one of: " + ", ".join(sorted(BACKENDS))
        )
    return cls()


class Generator:
    """Wraps a backend with the cap and the screen. Nothing bypasses this."""

    def __init__(
        self,
        backend: Backend | str = "offline",
        max_words: int = 40,
        service_screens: bool = True,
    ) -> None:
        self.backend = build_backend(backend) if isinstance(backend, str) else backend
        self.max_words = max_words
        self.service_screens = service_screens
        self.refusals: dict[str, int] = {}

    def reply(self, heard: str, context: dict | None = None) -> Reply:
        text = (self.backend.generate(heard, context) or "").strip()

        if not text:
            return self._refuse("", REFUSED_EMPTY, "The generator produced nothing.")

        words = text.split()
        if len(words) > self.max_words:
            return self._refuse(
                text,
                REFUSED_LENGTH,
                f"{len(words)} words, cap is {self.max_words}.",
            )

        screened = compliance.screen(text, service_screens=self.service_screens)
        if not screened:
            return self._refuse(text, REFUSED_CONTENT, screened.detail)

        return Reply(text, True, backend=self.backend.name)

    def _refuse(self, text: str, reason: str, detail: str) -> Reply:
        self.refusals[reason] = self.refusals.get(reason, 0) + 1
        return Reply(text, False, reason, detail, backend=self.backend.name)


def build_generator(cfg) -> Generator:
    return Generator(
        backend=cfg.ai.backend,
        max_words=cfg.ai.max_words,
        service_screens=cfg.profile.screens_content,
    )
