"""Where audio goes on the way out, and where it comes from on the way in.

Every real device has a null counterpart that records what it would have done,
so the whole program runs on a machine with no sound card.
"""

from __future__ import annotations

import shutil
import subprocess
import threading
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from ..errors import HardwareError
from .wavtools import Clip


class AudioSink:
    """Base class. A sink plays a clip, or pretends to."""

    name = "base"

    def __init__(self, sample_rate: int = 22050, realtime: bool = True) -> None:
        self.sample_rate = sample_rate
        self.realtime = realtime
        self.played: list[float] = []

    def play(self, clip: Clip) -> float:
        """Play the clip. Returns how many seconds of audio it was."""
        duration = clip.seconds
        self._deliver(clip)
        self.played.append(duration)
        return duration

    def _deliver(self, clip: Clip) -> None:  # pragma: no cover - abstract
        raise NotImplementedError

    def close(self) -> None:
        pass


class NullSink(AudioSink):
    """Counts and times, produces nothing."""

    name = "null"

    def _deliver(self, clip: Clip) -> None:
        if self.realtime:
            time.sleep(clip.seconds)


class FileSink(AudioSink):
    """Writes each transmission to a WAV file. The default.

    This is what makes a dry run a real rehearsal: everything is synthesized,
    timed, and kept, so it can be listened to before an event.
    """

    name = "file"

    def __init__(
        self,
        directory: Path | str,
        sample_rate: int = 22050,
        realtime: bool = True,
    ) -> None:
        super().__init__(sample_rate=sample_rate, realtime=realtime)
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.files: list[Path] = []
        self.label = ""
        # What a Demo crew can play back. Numbered rather than named, so a
        # browser never supplies a path.
        self._clips: deque[dict] = deque(maxlen=12)
        self._clip_count = 0
        self._clip_lock = threading.Lock()
        self._forgotten = 0
        self._message_from: int | None = None

    def _deliver(self, clip: Clip) -> None:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%f")[:-3]
        suffix = f"-{_slug(self.label)}" if self.label else ""
        path = self.directory / f"{stamp}{suffix}.wav"
        clip.write(path)
        self.files.append(path)
        with self._clip_lock:
            # Skip a message that was still being prepared when the run was reset.
            if self._message_from in (None, self._forgotten):
                self._clip_count += 1
                self._clips.append({
                    "id": self._clip_count, "path": path, "label": self.label,
                    "seconds": round(clip.seconds, 1),
                    "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                })
        if self.realtime:
            time.sleep(clip.seconds)

    def clips(self) -> list[dict]:
        """Recent transmissions, oldest first."""
        with self._clip_lock:
            return list(self._clips)

    def forget_clips(self) -> None:
        """Stop offering earlier clips for playback. The files are kept."""
        with self._clip_lock:
            self._forgotten += 1
            self._clips.clear()

    def begin_message(self) -> None:
        """Note that the next clip belongs to the current run."""
        with self._clip_lock:
            self._message_from = self._forgotten


def _slug(text: str) -> str:
    keep = [c.lower() if c.isalnum() else "-" for c in text]
    slug = "".join(keep).strip("-")
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug[:40]


class SoundDeviceSink(AudioSink):
    """A real sound card, through the sounddevice package."""

    name = "sounddevice"

    def __init__(
        self,
        sample_rate: int = 22050,
        device: str = "",
        realtime: bool = True,
    ) -> None:
        super().__init__(sample_rate=sample_rate, realtime=realtime)
        self.device = device or None
        try:
            import sounddevice  # noqa: F401
        except Exception as exc:
            raise HardwareError(
                "sounddevice is not installed, or PortAudio is missing. "
                "Install it, or set audio.output_backend to file."
            ) from exc

    def _deliver(self, clip: Clip) -> None:  # pragma: no cover - needs hardware
        import numpy
        import sounddevice

        data = numpy.frombuffer(clip.to_bytes(), dtype="<i2")
        sounddevice.play(
            data, samplerate=clip.sample_rate, device=self.device, blocking=True
        )


class CommandSink(AudioSink):
    """Pipes a WAV to an external player. Useful when nothing else works."""

    name = "command"

    def __init__(
        self,
        command: str = "",
        sample_rate: int = 22050,
        realtime: bool = True,
    ) -> None:
        super().__init__(sample_rate=sample_rate, realtime=realtime)
        self.command = command or self._discover()
        if not self.command:
            raise HardwareError("No command line audio player found.")

    @staticmethod
    def _discover() -> str:
        for candidate in ("aplay", "paplay", "afplay", "play"):
            if shutil.which(candidate):
                return candidate
        return ""

    def _deliver(self, clip: Clip) -> None:  # pragma: no cover - needs hardware
        subprocess.run(
            [self.command, "-"],
            input=clip.to_wav_bytes(),
            check=True,
            capture_output=True,
        )


def build_sink(cfg, realtime: bool = True) -> AudioSink:
    """Make the sink named in the configuration."""
    backend = cfg.audio.output_backend
    rate = cfg.audio.sample_rate
    if backend == "null":
        return NullSink(sample_rate=rate, realtime=realtime)
    if backend == "file":
        return FileSink(cfg.transmissions_dir, sample_rate=rate, realtime=realtime)
    if backend == "sounddevice":
        return SoundDeviceSink(
            sample_rate=rate, device=cfg.audio.output_device, realtime=realtime
        )
    if backend == "command":
        return CommandSink(sample_rate=rate, realtime=realtime)
    raise HardwareError(f"Unknown audio backend: {backend}")


# ------------------------------------------------------------------- capture


class AudioSource:
    """Base class for the receive path."""

    name = "base"

    def __init__(self, sample_rate: int = 16000) -> None:
        self.sample_rate = sample_rate

    def record(self, seconds: float) -> Clip:  # pragma: no cover - abstract
        raise NotImplementedError

    def close(self) -> None:
        pass


class NullSource(AudioSource):
    """Returns silence, or whatever was queued for a test."""

    name = "null"

    def __init__(self, sample_rate: int = 16000) -> None:
        super().__init__(sample_rate)
        self.queued: list[Clip] = []

    def record(self, seconds: float) -> Clip:
        from . import wavtools

        if self.queued:
            return self.queued.pop(0)
        return wavtools.silence(seconds, self.sample_rate)


class SoundDeviceSource(AudioSource):  # pragma: no cover - needs hardware
    name = "sounddevice"

    def __init__(self, sample_rate: int = 16000, device: str = "") -> None:
        super().__init__(sample_rate)
        self.device = device or None
        try:
            import sounddevice  # noqa: F401
        except Exception as exc:
            raise HardwareError("sounddevice is not installed.") from exc

    def record(self, seconds: float) -> Clip:
        import array

        import numpy
        import sounddevice

        frames = int(seconds * self.sample_rate)
        data = sounddevice.rec(
            frames, samplerate=self.sample_rate, channels=1, dtype="int16",
            device=self.device,
        )
        sounddevice.wait()
        return Clip(array.array("h", data.flatten().tobytes()), self.sample_rate)


def build_source(cfg) -> AudioSource:
    backend = cfg.audio.input_backend
    if backend == "null":
        return NullSource(sample_rate=cfg.audio.sample_rate)
    if backend == "sounddevice":
        return SoundDeviceSource(
            sample_rate=cfg.audio.sample_rate, device=cfg.audio.input_device
        )
    raise HardwareError(f"Unknown audio input backend: {backend}")
