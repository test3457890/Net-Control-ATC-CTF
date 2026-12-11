"""Listening between transmissions.

Half duplex is the rule that shapes this. The station cannot hear while it is
keyed, so the loop never records while the transmitter is up, and it waits a
minimum gap after unkeying before it will reply. Without that gap an automated
station talks over the person it just answered.

Everything the loop generates goes through the ordinary transmit path, so a
generated reply is capped, screened, and identified exactly like any other
message.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

from ..ai import Generator
from ..radio.wavtools import Clip
from ..speech import stt
from . import messages as msg


@dataclass
class Heard:
    at: float
    text: str
    seconds: float
    replied: bool = False
    reply_text: str = ""
    refused_reason: str = ""


@dataclass
class ListenerConfig:
    chunk_s: float = 2.0
    silence_threshold: float = 0.02
    min_gap_s: float = 1.0
    reply: bool = False
    max_heard: int = 100


class Listener:
    """Captures radio audio, transcribes it, and optionally replies."""

    def __init__(
        self,
        source,
        recognizer: stt.Recognizer,
        controller,
        generator: Generator | None = None,
        settings: ListenerConfig | None = None,
        clock=time.monotonic,
    ) -> None:
        self.source = source
        self.recognizer = recognizer
        self.controller = controller
        self.generator = generator
        self.settings = settings or ListenerConfig()
        self.clock = clock

        #: Called with the transcribed text after each transmission. The ATC
        #: wiring uses this. Set by build_listener rather than by this class, so
        #: the listener itself stays unaware of what consumes what it hears.
        self.on_heard = None

        self.heard: list[Heard] = []
        self.skipped_while_keyed = 0
        self.skipped_silent = 0

        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._buffer: list[Clip] = field(default_factory=list)  # replaced below
        self._buffer = []

    # ------------------------------------------------------------- one pass

    def _tick(self) -> None:
        # Half duplex. Do not even record while the transmitter is up.
        if self.controller.tx.keyed:
            self.skipped_while_keyed += 1
            self._buffer.clear()
            return

        clip = self.source.record(self.settings.chunk_s)
        if stt.is_silent(clip, self.settings.silence_threshold):
            if self._buffer:
                self._flush()
            else:
                self.skipped_silent += 1
            return

        self._buffer.append(clip)

    def _flush(self) -> None:
        """Transcribe what has been collected, then decide whether to reply."""
        from ..radio import wavtools

        if not self._buffer:
            return
        clip = wavtools.concat(self._buffer)
        self._buffer.clear()

        text = self.recognizer.transcribe(clip).strip()
        if not text:
            return

        entry = Heard(self.clock(), text, clip.seconds)
        self.heard.append(entry)
        if len(self.heard) > self.settings.max_heard:
            del self.heard[: len(self.heard) - self.settings.max_heard]

        if self.on_heard is not None:
            try:
                self.on_heard(text)
            except Exception as exc:  # pragma: no cover - a consumer must not
                entry.refused_reason = f"consumer_error: {type(exc).__name__}"
            return

        if not (self.settings.reply and self.generator):
            return

        reply = self.generator.reply(text)
        if not reply:
            entry.refused_reason = reply.reason
            return

        entry.reply_text = reply.text
        entry.replied = self.controller.announce(msg.operator(reply.text))

    # ---------------------------------------------------------------- thread

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run, name="netcontrol-rx", daemon=True
        )
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
        self._thread = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self._tick()
            except Exception:  # pragma: no cover - a bad chunk is not an outage
                self._buffer.clear()
            self._stop.wait(self.settings.min_gap_s)

    def status(self) -> dict:
        return {
            "running": self.running,
            "recognizer": self.recognizer.name,
            "replying": bool(self.settings.reply and self.generator),
            "heard": len(self.heard),
            "skipped_while_keyed": self.skipped_while_keyed,
            "last": self.heard[-1].text if self.heard else "",
        }
