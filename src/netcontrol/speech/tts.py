"""Turning text into audio.

Several engines, tried in order, and a fallback that always works. The tone
fallback beeps each word at a pitch derived from the word, at the configured
speaking rate. It is not intelligible, but it produces audio of roughly the
right duration, which is what the interlocks and the identification timer
actually care about. That is why the whole test suite runs on a machine with no
audio stack at all.
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from ..errors import SpeechError
from ..radio import wavtools
from ..radio.wavtools import Clip


class Speaker:
    """Base class. A speaker turns text into a Clip."""

    name = "base"
    available = False

    def __init__(self, sample_rate: int = 22050, wpm: int = 150, voice: str = "") -> None:
        self.sample_rate = sample_rate
        self.wpm = wpm
        self.voice = voice

    def synthesize(self, text: str) -> Clip:  # pragma: no cover - abstract
        raise NotImplementedError


class ToneSpeaker(Speaker):
    """Deterministic beeps. Always available, never intelligible."""

    name = "tone"
    available = True

    def synthesize(self, text: str) -> Clip:
        words = text.split() or ["."]
        per_word = 60.0 / max(1, self.wpm)
        parts: list[Clip] = []
        for word in words:
            pitch = 400 + (hash_word(word) % 500)
            speech_part = max(0.05, per_word * 0.75)
            parts.append(wavtools.tone(speech_part, self.sample_rate, pitch, 0.5))
            parts.append(wavtools.silence(per_word * 0.25, self.sample_rate))
        return wavtools.concat(parts)


def hash_word(word: str) -> int:
    """Stable across runs, unlike the built in hash for strings."""
    return int(hashlib.sha256(word.encode("utf-8")).hexdigest()[:8], 16)


class CommandSpeaker(Speaker):
    """Base for engines that are invoked as a command and write a WAV."""

    executable = ""

    @classmethod
    def found(cls) -> str | None:
        return shutil.which(cls.executable) if cls.executable else None

    def build_command(self, text: str, out_path: Path) -> list[str]:  # pragma: no cover
        raise NotImplementedError

    def synthesize(self, text: str) -> Clip:
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "speech.wav"
            command = self.build_command(text, out_path)
            try:
                subprocess.run(
                    command,
                    check=True,
                    capture_output=True,
                    timeout=60,
                    input=text.encode("utf-8"),
                )
            except (subprocess.SubprocessError, OSError) as exc:
                raise SpeechError(f"{self.name} failed: {exc}") from exc
            if not out_path.exists() or out_path.stat().st_size == 0:
                raise SpeechError(f"{self.name} produced no audio")
            return wavtools.read_wav(out_path, resample_to=self.sample_rate)


class EspeakSpeaker(CommandSpeaker):
    name = "espeak"
    executable = "espeak-ng"

    def build_command(self, text: str, out_path: Path) -> list[str]:
        command = [self.executable, "-s", str(self.wpm), "-w", str(out_path)]
        if self.voice:
            command += ["-v", self.voice]
        command.append(text)
        return command


class PiperSpeaker(CommandSpeaker):
    name = "piper"
    executable = "piper"

    def build_command(self, text: str, out_path: Path) -> list[str]:
        command = [self.executable, "--output_file", str(out_path)]
        if self.voice:
            command += ["--model", self.voice]
        return command


class SaySpeaker(CommandSpeaker):
    """macOS. Writes AIFF, so it is converted after the fact."""

    name = "say"
    executable = "say"

    def build_command(self, text: str, out_path: Path) -> list[str]:
        command = [
            self.executable,
            "--data-format=LEI16@22050",
            "-r",
            str(self.wpm),
            "-o",
            str(out_path),
        ]
        if self.voice:
            command += ["-v", self.voice]
        command.append(text)
        return command


class SapiSpeaker(CommandSpeaker):
    """The speech engine that ships with Windows, so a fresh install can talk.

    Runs in its own process, which keeps COM out of the transmit thread. The
    text goes in on standard input and is never part of the command.
    """

    name = "sapi"
    executable = "powershell.exe"

    @classmethod
    def found(cls) -> str | None:
        return shutil.which(cls.executable) if sys.platform == "win32" else None

    def build_command(self, text: str, out_path: Path) -> list[str]:
        def quoted(value) -> str:
            return "'" + str(value).replace("'", "''") + "'"

        rate = max(-10, min(10, round((self.wpm - 170) / 15)))
        script = (
            "$ErrorActionPreference='Stop';"
            "Add-Type -AssemblyName System.Speech;"
            "$r=New-Object IO.StreamReader([Console]::OpenStandardInput(),[Text.Encoding]::UTF8);"
            "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
            f"$s.Rate={rate};"
            + (f"$s.SelectVoice({quoted(self.voice)});" if self.voice else "")
            + f"$s.SetOutputToWaveFile({quoted(out_path)});"
            "$s.Speak($r.ReadToEnd());$s.Dispose()"
        )
        return [self.executable, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script]


class Pyttsx3Speaker(Speaker):
    name = "pyttsx3"

    @classmethod
    def found(cls) -> bool:
        try:
            import pyttsx3  # noqa: F401
        except Exception:
            return False
        return True

    def synthesize(self, text: str) -> Clip:
        try:
            import pyttsx3
        except Exception as exc:  # pragma: no cover - depends on environment
            raise SpeechError("pyttsx3 is not installed") from exc
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "speech.wav"
            engine = pyttsx3.init()
            engine.setProperty("rate", self.wpm)
            if self.voice:
                engine.setProperty("voice", self.voice)
            engine.save_to_file(text, str(out_path))
            engine.runAndWait()
            if not out_path.exists():  # pragma: no cover
                raise SpeechError("pyttsx3 produced no audio")
            return wavtools.read_wav(out_path, resample_to=self.sample_rate)


_COMMAND_ENGINES: list[type[CommandSpeaker]] = [
    PiperSpeaker,
    EspeakSpeaker,
    SaySpeaker,
    SapiSpeaker,
]


def available_backends() -> list[str]:
    """What this machine can actually do, best first. Tone is always last."""
    found = [cls.name for cls in _COMMAND_ENGINES if cls.found()]
    if Pyttsx3Speaker.found():
        found.append("pyttsx3")
    found.append("tone")
    return found


def build_speaker(
    backend: str, sample_rate: int, wpm: int = 150, voice: str = ""
) -> Speaker:
    """Make the speaker named, or pick the best one available for 'auto'."""
    if backend == "auto":
        backend = available_backends()[0]

    table: dict[str, type[Speaker]] = {
        "tone": ToneSpeaker,
        "espeak": EspeakSpeaker,
        "piper": PiperSpeaker,
        "say": SaySpeaker,
        "sapi": SapiSpeaker,
        "pyttsx3": Pyttsx3Speaker,
    }
    cls = table.get(backend)
    if cls is None:
        raise SpeechError(f"Unknown speech backend: {backend}")
    return cls(sample_rate=sample_rate, wpm=wpm, voice=voice)


class CachingSpeaker:
    """Wraps a speaker and remembers what it has already said.

    An event repeats itself constantly: the call sign, standings, task prompts.
    Caching by content hash means each one is synthesized once.
    """

    def __init__(self, speaker: Speaker, cache_dir: Path | str | None = None) -> None:
        self.speaker = speaker
        self.cache_dir = Path(cache_dir) if cache_dir else None
        if self.cache_dir:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.hits = 0
        self.misses = 0

    @property
    def name(self) -> str:
        return self.speaker.name

    @property
    def sample_rate(self) -> int:
        return self.speaker.sample_rate

    def key(self, text: str) -> str:
        seed = f"{self.speaker.name}|{self.speaker.voice}|{self.speaker.wpm}|" \
               f"{self.speaker.sample_rate}|{text}"
        return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:24]

    def synthesize(self, text: str) -> Clip:
        if not self.cache_dir:
            self.misses += 1
            return self.speaker.synthesize(text)

        path = self.cache_dir / f"{self.key(text)}.wav"
        if path.exists():
            try:
                clip = wavtools.read_wav(path, resample_to=self.speaker.sample_rate)
                self.hits += 1
                return clip
            except Exception:
                # A truncated cache file is not worth an outage.
                path.unlink(missing_ok=True)

        self.misses += 1
        clip = self.speaker.synthesize(text)
        try:
            clip.write(path)
        except OSError:
            pass
        return clip
