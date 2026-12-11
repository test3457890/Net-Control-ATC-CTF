"""The receive half.

The splitter assumes a hard squelch edge, which is why docs/HARDWARE.md says to
turn the squelch up. Feeding open channel noise to a recognizer for two hours
produces a transcript of nothing at considerable cost.
"""

from __future__ import annotations

import array
import math
from dataclasses import dataclass

from ..radio.wavtools import Clip


@dataclass(frozen=True)
class Segment:
    """A stretch of audio between two silences."""

    start_s: float
    end_s: float
    clip: Clip

    @property
    def seconds(self) -> float:
        return self.end_s - self.start_s


def rms(samples: array.array) -> float:
    """Root mean square level, 0 to 1."""
    if not len(samples):
        return 0.0
    total = 0.0
    for s in samples:
        total += float(s) * float(s)
    return math.sqrt(total / len(samples)) / 32767.0


def frame_levels(clip: Clip, frame_ms: int = 30) -> list[float]:
    size = max(1, int(clip.sample_rate * frame_ms / 1000))
    out: list[float] = []
    for start in range(0, len(clip.samples), size):
        out.append(rms(clip.samples[start : start + size]))
    return out


def split_transmissions(
    clip: Clip,
    threshold: float = 0.02,
    min_speech_s: float = 0.4,
    min_silence_s: float = 0.5,
    frame_ms: int = 30,
) -> list[Segment]:
    """Cut a recording into the transmissions it contains.

    A short gap inside one transmission should not split it, which is what
    min_silence_s is for. A brief noise burst should not become a transmission,
    which is what min_speech_s is for.
    """
    levels = frame_levels(clip, frame_ms)
    if not levels:
        return []

    frame_s = frame_ms / 1000.0
    silence_frames = max(1, int(min_silence_s / frame_s))

    segments: list[Segment] = []
    in_speech = False
    start_frame = 0
    quiet_run = 0

    def close(end_frame: int) -> None:
        start_s = start_frame * frame_s
        end_s = end_frame * frame_s
        if (end_s - start_s) < min_speech_s:
            return
        a = int(start_s * clip.sample_rate)
        b = min(len(clip.samples), int(end_s * clip.sample_rate))
        segments.append(
            Segment(start_s, end_s, Clip(array.array("h", clip.samples[a:b]), clip.sample_rate))
        )

    for index, level in enumerate(levels):
        loud = level >= threshold
        if loud:
            if not in_speech:
                in_speech = True
                start_frame = index
            quiet_run = 0
        elif in_speech:
            quiet_run += 1
            if quiet_run >= silence_frames:
                close(index - quiet_run + 1)
                in_speech = False
                quiet_run = 0

    if in_speech:
        close(len(levels))
    return segments


def is_silent(clip: Clip, threshold: float = 0.02) -> bool:
    return rms(clip.samples) < threshold


# ------------------------------------------------------------- recognizers


class Recognizer:
    name = "base"

    def transcribe(self, clip: Clip) -> str:  # pragma: no cover - abstract
        raise NotImplementedError


class NullRecognizer(Recognizer):
    """Returns queued text. The whole receive path is testable through this."""

    name = "none"

    def __init__(self) -> None:
        self.queued: list[str] = []
        self.calls = 0

    def transcribe(self, clip: Clip) -> str:
        self.calls += 1
        return self.queued.pop(0) if self.queued else ""


class WhisperRecognizer(Recognizer):  # pragma: no cover - needs the package
    name = "whisper"

    def __init__(self, model: str = "base.en") -> None:
        from faster_whisper import WhisperModel

        self.model = WhisperModel(model, device="cpu", compute_type="int8")

    def transcribe(self, clip: Clip) -> str:
        import numpy

        data = numpy.frombuffer(clip.to_bytes(), dtype="<i2").astype("float32") / 32768.0
        segments, _ = self.model.transcribe(data, language="en")
        return " ".join(s.text.strip() for s in segments).strip()


class VoskRecognizer(Recognizer):  # pragma: no cover - needs the package
    name = "vosk"

    def __init__(self, model: str = "model") -> None:
        import json

        from vosk import KaldiRecognizer, Model

        self._json = json
        self._KaldiRecognizer = KaldiRecognizer
        self.model = Model(model)

    def transcribe(self, clip: Clip) -> str:
        recognizer = self._KaldiRecognizer(self.model, clip.sample_rate)
        recognizer.AcceptWaveform(clip.to_bytes())
        result = self._json.loads(recognizer.FinalResult())
        return str(result.get("text", "")).strip()


def build_recognizer(backend: str, model: str = "base.en") -> Recognizer:
    if backend in ("none", ""):
        return NullRecognizer()
    if backend == "whisper":
        return WhisperRecognizer(model)
    if backend == "vosk":
        return VoskRecognizer(model)
    raise ValueError(f"Unknown speech to text backend: {backend}")
