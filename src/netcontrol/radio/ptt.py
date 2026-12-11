"""Keying the transmitter.

The watchdog lives here rather than in the caller. If the audio layer hangs
while the radio is keyed, nothing upstream is running to notice, so the timer
that force unkeys has to be inside the driver. An interpreter exit hook unkeys
on the way out as well, because a stuck key is the worst failure this program
has.
"""

from __future__ import annotations

import atexit
import threading
import time
from contextlib import contextmanager

from ..errors import HardwareError


class PttBackend:
    """Base class. A backend knows how to assert and release one line."""

    name = "base"
    can_unkey = True

    def key(self) -> None:  # pragma: no cover - abstract
        raise NotImplementedError

    def unkey(self) -> None:  # pragma: no cover - abstract
        raise NotImplementedError

    def close(self) -> None:
        pass


class NullPtt(PttBackend):
    """Records what it would have done. The default."""

    name = "null"

    def __init__(self) -> None:
        self.events: list[tuple[str, float]] = []

    def key(self) -> None:
        self.events.append(("key", time.time()))

    def unkey(self) -> None:
        self.events.append(("unkey", time.time()))


class VoxPtt(PttBackend):
    """The radio keys itself when it hears audio.

    Bench only. The computer cannot stop the radio, so the watchdog protects
    nothing, the first syllable is clipped while VOX decides, and any sound the
    machine makes goes on the air.
    """

    name = "vox"
    can_unkey = False

    def key(self) -> None:
        pass

    def unkey(self) -> None:
        pass


class SerialPtt(PttBackend):
    """A USB serial adapter's RTS or DTR line driving a transistor."""

    name = "serial"

    def __init__(self, port: str, line: str = "rts", invert: bool = False) -> None:
        if line not in ("rts", "dtr"):
            raise HardwareError("Serial keying line should be rts or dtr.")
        self.line = line
        self.invert = invert
        try:
            import serial
        except Exception as exc:
            raise HardwareError(
                "pyserial is not installed. pip install pyserial"
            ) from exc
        try:
            self.port = serial.Serial(port)
        except Exception as exc:
            raise HardwareError(f"Cannot open serial port {port}: {exc}") from exc
        self.name = f"serial_{line}"
        self.unkey()

    def _set(self, on: bool) -> None:  # pragma: no cover - needs hardware
        value = (not on) if self.invert else on
        if self.line == "rts":
            self.port.rts = value
        else:
            self.port.dtr = value

    def key(self) -> None:  # pragma: no cover - needs hardware
        self._set(True)

    def unkey(self) -> None:  # pragma: no cover - needs hardware
        self._set(False)

    def close(self) -> None:  # pragma: no cover - needs hardware
        try:
            self.unkey()
            self.port.close()
        except Exception:
            pass


class Cm108Ptt(PttBackend):
    """A CM108 style USB audio chip's general purpose output pin.

    One USB device carries both the audio and the keying, so there is one cable
    and one ground reference. This is what commercial digital mode interfaces
    do and it is the cleanest answer.
    """

    name = "cm108"

    def __init__(self, path: str, bit: int = 3, invert: bool = False) -> None:
        if not 1 <= bit <= 8:
            raise HardwareError("cm108_bit should be between 1 and 8.")
        self.bit = bit
        self.invert = invert
        try:
            self.handle = open(path, "wb", buffering=0)
        except PermissionError as exc:
            raise HardwareError(
                f"No permission on {path}. A udev rule is needed. "
                "See docs/HARDWARE.md."
            ) from exc
        except OSError as exc:
            raise HardwareError(f"Cannot open {path}: {exc}") from exc
        self.unkey()

    def _report(self, on: bool) -> bytes:
        value = (not on) if self.invert else on
        mask = 1 << (self.bit - 1)
        return bytes([0, 0, mask, mask if value else 0, 0])

    def key(self) -> None:  # pragma: no cover - needs hardware
        self.handle.write(self._report(True))

    def unkey(self) -> None:  # pragma: no cover - needs hardware
        self.handle.write(self._report(False))

    def close(self) -> None:  # pragma: no cover - needs hardware
        try:
            self.unkey()
            self.handle.close()
        except Exception:
            pass


class GpioPtt(PttBackend):
    """A single board computer pin driving the same transistor circuit."""

    name = "gpio"

    def __init__(self, pin: int, invert: bool = False) -> None:
        self.invert = invert
        try:
            from gpiozero import DigitalOutputDevice
        except Exception as exc:
            raise HardwareError("gpiozero is not installed.") from exc
        self.device = DigitalOutputDevice(pin, active_high=not invert)

    def key(self) -> None:  # pragma: no cover - needs hardware
        self.device.on()

    def unkey(self) -> None:  # pragma: no cover - needs hardware
        self.device.off()

    def close(self) -> None:  # pragma: no cover - needs hardware
        try:
            self.device.off()
            self.device.close()
        except Exception:
            pass


def build_backend(cfg) -> PttBackend:
    """Make the keying backend named in the configuration."""
    backend = cfg.ptt.backend
    if backend == "null":
        return NullPtt()
    if backend == "vox":
        return VoxPtt()
    if backend in ("serial_rts", "serial_dtr"):
        if not cfg.ptt.port:
            raise HardwareError("ptt.port is required for serial keying.")
        return SerialPtt(cfg.ptt.port, backend.split("_")[1], cfg.ptt.invert)
    if backend == "cm108":
        if not cfg.ptt.port:
            raise HardwareError("ptt.port is required for cm108 keying.")
        return Cm108Ptt(cfg.ptt.port, cfg.ptt.cm108_bit, cfg.ptt.invert)
    if backend == "gpio":
        return GpioPtt(cfg.ptt.gpio_pin, cfg.ptt.invert)
    raise HardwareError(f"Unknown ptt backend: {backend}")


class PttController:
    """Owns the keying line, the timing around it, and the watchdog."""

    def __init__(
        self,
        backend: PttBackend,
        lead_in_s: float = 0.35,
        tail_s: float = 0.25,
        watchdog_s: float = 90.0,
        realtime: bool = True,
    ) -> None:
        self.backend = backend
        self.lead_in_s = lead_in_s
        self.tail_s = tail_s
        self.watchdog_s = watchdog_s
        self.realtime = realtime

        self.keyed = False
        self.key_count = 0
        self.watchdog_trips = 0
        self._lock = threading.RLock()
        self._timer: threading.Timer | None = None
        atexit.register(self._panic_unkey)

    # ------------------------------------------------------------- primitives

    def key(self) -> None:
        with self._lock:
            if self.keyed:
                return
            self.backend.key()
            self.keyed = True
            self.key_count += 1
            self._start_watchdog()
        if self.realtime and self.lead_in_s:
            time.sleep(self.lead_in_s)

    def unkey(self) -> None:
        if self.realtime and self.tail_s and self.keyed:
            time.sleep(self.tail_s)
        with self._lock:
            self._cancel_watchdog()
            if not self.keyed:
                return
            self.backend.unkey()
            self.keyed = False

    @contextmanager
    def keyed_for(self):
        """Key, run the body, and unkey no matter how the body ends."""
        self.key()
        try:
            yield self
        finally:
            self.unkey()

    # -------------------------------------------------------------- watchdog

    def _start_watchdog(self) -> None:
        self._cancel_watchdog()
        if self.watchdog_s <= 0:
            return
        self._timer = threading.Timer(self.watchdog_s, self._watchdog_fired)
        self._timer.daemon = True
        self._timer.start()

    def _cancel_watchdog(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _watchdog_fired(self) -> None:
        with self._lock:
            if not self.keyed:
                return
            self.watchdog_trips += 1
            try:
                self.backend.unkey()
            finally:
                self.keyed = False

    def _panic_unkey(self) -> None:
        try:
            if self.keyed:
                self.backend.unkey()
                self.keyed = False
        except Exception:
            pass

    def close(self) -> None:
        self._cancel_watchdog()
        self._panic_unkey()
        self.backend.close()
        try:
            atexit.unregister(self._panic_unkey)
        except Exception:  # pragma: no cover
            pass
