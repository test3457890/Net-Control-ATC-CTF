"""Audio helpers built on the standard library only.

Mono, 16 bit signed, one sample rate throughout. That is all a voice net needs,
and it means the whole program runs on a machine with no audio stack at all.
"""

from __future__ import annotations

import array
import io
import math
import wave
from dataclasses import dataclass
from pathlib import Path

FULL_SCALE = 32767


@dataclass
class Clip:
    """A block of mono 16 bit audio."""

    samples: array.array
    sample_rate: int

    def __post_init__(self) -> None:
        if self.samples.typecode != "h":
            raise ValueError("samples should be an array of signed 16 bit ints")

    @property
    def seconds(self) -> float:
        return len(self.samples) / self.sample_rate if self.sample_rate else 0.0

    def __len__(self) -> int:
        return len(self.samples)

    def peak(self) -> int:
        return max((abs(s) for s in self.samples), default=0)

    # ------------------------------------------------------------- operations

    def gained(self, factor: float) -> "Clip":
        """Scale amplitude, clipping at full scale rather than wrapping."""
        out = array.array("h", bytes(len(self.samples) * 2))
        for i, s in enumerate(self.samples):
            v = int(s * factor)
            out[i] = FULL_SCALE if v > FULL_SCALE else (-FULL_SCALE if v < -FULL_SCALE else v)
        return Clip(out, self.sample_rate)

    def normalized(self, target: float = 0.9) -> "Clip":
        """Bring the loudest sample to a known level, so gain settings stay valid."""
        peak = self.peak()
        if peak == 0:
            return Clip(array.array("h", self.samples), self.sample_rate)
        return self.gained((target * FULL_SCALE) / peak)

    def to_bytes(self) -> bytes:
        return self.samples.tobytes()

    def write(self, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(path), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(self.sample_rate)
            handle.writeframes(self.to_bytes())
        return path

    def to_wav_bytes(self) -> bytes:
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(self.sample_rate)
            handle.writeframes(self.to_bytes())
        return buffer.getvalue()


# ---------------------------------------------------------------- constructors


def silence(seconds: float, sample_rate: int) -> Clip:
    count = max(0, int(seconds * sample_rate))
    return Clip(array.array("h", bytes(count * 2)), sample_rate)


def tone(
    seconds: float,
    sample_rate: int,
    frequency: float = 1000.0,
    amplitude: float = 0.5,
    ramp_s: float = 0.005,
) -> Clip:
    """A sine tone with short ramps, so it does not click at the edges."""
    count = max(0, int(seconds * sample_rate))
    samples = array.array("h", bytes(count * 2))
    ramp = max(1, int(ramp_s * sample_rate))
    peak = amplitude * FULL_SCALE
    for i in range(count):
        envelope = 1.0
        if i < ramp:
            envelope = i / ramp
        elif i > count - ramp:
            envelope = max(0.0, (count - i) / ramp)
        samples[i] = int(peak * envelope * math.sin(2 * math.pi * frequency * i / sample_rate))
    return Clip(samples, sample_rate)


def concat(clips: list[Clip]) -> Clip:
    """Join clips. They must share a sample rate, which is checked."""
    usable = [c for c in clips if c is not None]
    if not usable:
        raise ValueError("nothing to join")
    rate = usable[0].sample_rate
    for clip in usable:
        if clip.sample_rate != rate:
            raise ValueError(
                f"sample rate mismatch: {clip.sample_rate} against {rate}"
            )
    out = array.array("h")
    for clip in usable:
        out.extend(clip.samples)
    return Clip(out, rate)


def read_wav(path: str | Path, resample_to: int | None = None) -> Clip:
    """Read a WAV file down to mono 16 bit, optionally resampling."""
    with wave.open(str(path), "rb") as handle:
        channels = handle.getnchannels()
        width = handle.getsampwidth()
        rate = handle.getframerate()
        frames = handle.readframes(handle.getnframes())

    if width == 1:
        raw = array.array("h", (int((b - 128) * 256) for b in frames))
    elif width == 2:
        raw = array.array("h")
        raw.frombytes(frames)
    elif width == 4:
        wide = array.array("i")
        wide.frombytes(frames)
        raw = array.array("h", (v >> 16 for v in wide))
    else:
        raise ValueError(f"unsupported sample width: {width} bytes")

    if channels > 1:
        mono = array.array("h", bytes((len(raw) // channels) * 2))
        for i in range(len(raw) // channels):
            total = sum(raw[i * channels + c] for c in range(channels))
            mono[i] = int(total / channels)
        raw = mono

    clip = Clip(raw, rate)
    if resample_to and resample_to != rate:
        clip = resample(clip, resample_to)
    return clip


def resample(clip: Clip, target_rate: int) -> Clip:
    """Nearest neighbour resampling. Crude, and fine for narrow band voice."""
    if clip.sample_rate == target_rate or not len(clip.samples):
        return Clip(array.array("h", clip.samples), target_rate)
    ratio = clip.sample_rate / target_rate
    count = int(len(clip.samples) / ratio)
    out = array.array("h", bytes(count * 2))
    for i in range(count):
        out[i] = clip.samples[min(len(clip.samples) - 1, int(i * ratio))]
    return Clip(out, target_rate)


# ----------------------------------------------------------------------- Morse

MORSE: dict[str, str] = {
    "A": ".-", "B": "-...", "C": "-.-.", "D": "-..", "E": ".", "F": "..-.",
    "G": "--.", "H": "....", "I": "..", "J": ".---", "K": "-.-", "L": ".-..",
    "M": "--", "N": "-.", "O": "---", "P": ".--.", "Q": "--.-", "R": ".-.",
    "S": "...", "T": "-", "U": "..-", "V": "...-", "W": ".--", "X": "-..-",
    "Y": "-.--", "Z": "--..",
    "0": "-----", "1": ".----", "2": "..---", "3": "...--", "4": "....-",
    "5": ".....", "6": "-....", "7": "--...", "8": "---..", "9": "----.",
    "/": "-..-.", ".": ".-.-.-", ",": "--..--", "?": "..--..",
}


def morse(text: str, sample_rate: int, wpm: int = 18, frequency: float = 700.0) -> Clip:
    """Render text as Morse code audio at the given speed.

    Speed uses the PARIS standard: a dit is 1.2 seconds divided by words per
    minute.
    """
    dit = 1.2 / max(1, wpm)
    parts: list[Clip] = []
    words = text.upper().split()
    for w_index, word in enumerate(words):
        for c_index, char in enumerate(word):
            pattern = MORSE.get(char)
            if not pattern:
                continue
            for s_index, symbol in enumerate(pattern):
                length = dit if symbol == "." else dit * 3
                parts.append(tone(length, sample_rate, frequency, 0.6, ramp_s=dit / 8))
                if s_index < len(pattern) - 1:
                    parts.append(silence(dit, sample_rate))
            if c_index < len(word) - 1:
                parts.append(silence(dit * 3, sample_rate))
        if w_index < len(words) - 1:
            parts.append(silence(dit * 7, sample_rate))
    if not parts:
        return silence(0.0, sample_rate)
    return concat(parts)


def roger_beep(sample_rate: int) -> Clip:
    """A short courtesy tone at the end of a transmission."""
    return tone(0.12, sample_rate, 1200.0, 0.35)
