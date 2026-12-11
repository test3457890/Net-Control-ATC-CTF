"""The only way audio reaches the radio.

Transmitter.transmit() does the same nine things in the same order, every time:
make the text readable, screen the content, synthesize, place the
identification, assemble and set level, check the interlock, key and play and
unkey, account for the emission, return a record.

Steps two, four, and six can refuse. A refusal is returned as data rather than
raised, because the console has to show the operator what did not go out and
why, and the net has to keep running.
"""

from __future__ import annotations

import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

from .. import compliance
from ..errors import SpeechError
from ..speech import phonetics
from ..speech.tts import CachingSpeaker, build_speaker
from . import wavtools
from .audio import AudioSink, FileSink, build_sink
from .interlock import Interlock, build_interlock
from .ptt import PttController, build_backend
from .station_id import StationIdentifier, build_identifier

SPEECH_FAILED = "speech_failed"


@dataclass
class TransmissionRecord:
    """Exactly what happened to one message."""

    text: str
    kind: str = "operator"
    at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )
    sent: bool = False
    seconds: float = 0.0
    identified: bool = False
    id_placement: str = "none"
    refused_reason: str = ""
    refused_detail: str = ""
    citation: str = ""
    retry_after_s: float = 0.0
    spoken_text: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


class Transmitter:
    """Owns the speaker, the sink, the keying line, and the interlocks."""

    def __init__(
        self,
        cfg,
        speaker,
        sink: AudioSink,
        ptt: PttController,
        interlock: Interlock,
        identifier: StationIdentifier,
    ) -> None:
        self.cfg = cfg
        self.speaker = speaker
        self.sink = sink
        self.ptt = ptt
        self.interlock = interlock
        self.identifier = identifier

        self.sample_rate = cfg.audio.sample_rate
        self.screens_content = cfg.profile.screens_content
        self._lock = threading.Lock()
        self.records: list[TransmissionRecord] = []

    # ------------------------------------------------------------- properties

    @property
    def keyed(self) -> bool:
        return self.ptt.keyed

    # ---------------------------------------------------------------- helpers

    def _callsign_clip(self) -> wavtools.Clip:
        """The call sign, in whichever mode the station file asked for."""
        call = self.identifier.callsign
        parts: list[wavtools.Clip] = []
        mode = self.identifier.mode
        if mode in ("voice", "both"):
            parts.append(self.speaker.synthesize(phonetics.callsign_spoken(call)))
            parts.append(wavtools.silence(0.2, self.sample_rate))
        if mode in ("morse", "both"):
            parts.append(
                wavtools.morse(call, self.sample_rate, self.cfg.ident.morse_wpm)
            )
            parts.append(wavtools.silence(0.2, self.sample_rate))
        if not parts:
            return wavtools.silence(0.0, self.sample_rate)
        return wavtools.concat(parts)

    # -------------------------------------------------------------- main path

    def transmit(self, text: str, kind: str = "operator", label: str = "") -> TransmissionRecord:
        with self._lock:
            return self._transmit_locked(text, kind, label)

    def _transmit_locked(self, text: str, kind: str, label: str) -> TransmissionRecord:
        record = TransmissionRecord(text=text, kind=kind)

        # 1. Readability.
        spoken = phonetics.readable(text)
        record.spoken_text = spoken

        # 2. Content screen.
        screened = compliance.screen(spoken, service_screens=self.screens_content)
        if not screened:
            record.refused_reason = screened.reason
            record.refused_detail = screened.detail
            record.citation = screened.citation
            self.records.append(record)
            return record

        # 3. Speech.
        try:
            voice = self.speaker.synthesize(spoken)
        except SpeechError as exc:
            record.refused_reason = SPEECH_FAILED
            record.refused_detail = str(exc)
            self.records.append(record)
            return record

        # 4. Identification placement.
        plan = self.identifier.plan(voice.seconds)
        record.id_placement = plan.placement

        # 5. Assembly.
        pieces: list[wavtools.Clip] = []
        if plan.leads:
            pieces.append(self._callsign_clip())
        pieces.append(voice)
        if self.cfg.audio.roger_beep:
            pieces.append(wavtools.roger_beep(self.sample_rate))
        if plan.trails:
            pieces.append(wavtools.silence(0.25, self.sample_rate))
            pieces.append(self._callsign_clip())

        assembled = wavtools.concat(pieces).normalized().gained(
            self.cfg.audio.output_gain
        )

        # 6. Interlock.
        decision = self.interlock.check(assembled.seconds)
        if not decision:
            record.refused_reason = decision.reason
            record.refused_detail = decision.detail
            record.retry_after_s = decision.retry_after_s
            record.seconds = round(assembled.seconds, 2)
            self.records.append(record)
            return record

        # 7. Keying. The context manager guarantees the unkey.
        if isinstance(self.sink, FileSink):
            self.sink.label = label or kind
        with self.ptt.keyed_for():
            self.sink.play(assembled)

        # 8. Accounting.
        self.interlock.record(assembled.seconds)
        self.identifier.note_transmission(plan.identifies)

        # 9. Record.
        record.sent = True
        record.seconds = round(assembled.seconds, 2)
        record.identified = plan.identifies
        self.records.append(record)
        return record

    def identify_now(self) -> TransmissionRecord:
        """Send the call sign on its own."""
        call = self.identifier.callsign
        if not call:
            record = TransmissionRecord(text="", kind="identification")
            record.refused_reason = "no_callsign"
            record.refused_detail = "No call sign is configured."
            self.records.append(record)
            return record

        with self._lock:
            record = TransmissionRecord(text=call, kind="identification")
            clip = self._callsign_clip().normalized().gained(self.cfg.audio.output_gain)
            decision = self.interlock.check(clip.seconds)
            if not decision:
                record.refused_reason = decision.reason
                record.refused_detail = decision.detail
                record.retry_after_s = decision.retry_after_s
                self.records.append(record)
                return record

            if isinstance(self.sink, FileSink):
                self.sink.label = "identification"
            with self.ptt.keyed_for():
                self.sink.play(clip)

            self.interlock.record(clip.seconds)
            self.identifier.note_transmission(True)
            record.sent = True
            record.identified = True
            record.id_placement = "standalone"
            record.seconds = round(clip.seconds, 2)
            self.records.append(record)
            return record

    def send_tone(self, seconds: float = 10.0, frequency: float = 1000.0):
        """A steady tone for setting deviation. Not speech, so not screened."""
        record = TransmissionRecord(text=f"{frequency:.0f} Hz tone", kind="tone")
        clip = wavtools.tone(seconds, self.sample_rate, frequency, 0.8).gained(
            self.cfg.audio.output_gain
        )
        with self._lock:
            decision = self.interlock.check(clip.seconds)
            if not decision:
                record.refused_reason = decision.reason
                record.refused_detail = decision.detail
                self.records.append(record)
                return record
            if isinstance(self.sink, FileSink):
                self.sink.label = "deviation-tone"
            with self.ptt.keyed_for():
                self.sink.play(clip)
            self.interlock.record(clip.seconds)
            self.identifier.note_transmission(False)
            record.sent = True
            record.seconds = round(clip.seconds, 2)
            self.records.append(record)
            return record

    def status(self) -> dict:
        return {
            "keyed": self.keyed,
            "key_count": self.ptt.key_count,
            "watchdog_trips": self.ptt.watchdog_trips,
            "interlock": self.interlock.status(),
            "identification": self.identifier.status(),
            "speech_backend": self.speaker.name,
            "ptt_backend": self.ptt.backend.name,
            "audio_backend": self.sink.name,
        }

    def close(self) -> None:
        self.ptt.close()
        self.sink.close()


def build_transmitter(cfg, realtime: bool = True, clock=time.monotonic) -> Transmitter:
    """Assemble a transmitter from a configuration."""
    speaker = CachingSpeaker(
        build_speaker(
            cfg.speech.tts_backend,
            cfg.audio.sample_rate,
            cfg.speech.words_per_minute,
            cfg.speech.voice,
        ),
        cache_dir=cfg.speech_cache_dir,
    )
    sink = build_sink(cfg, realtime=realtime)
    ptt = PttController(
        build_backend(cfg),
        lead_in_s=cfg.ptt.lead_in_s,
        tail_s=cfg.ptt.tail_s,
        watchdog_s=cfg.transmit.watchdog_s,
        realtime=realtime,
    )
    return Transmitter(
        cfg,
        speaker,
        sink,
        ptt,
        build_interlock(cfg, clock=clock),
        build_identifier(cfg, clock=clock),
    )
