"""Station configuration.

Everything that could make a transmission illegal is checked here, when the
file is read, not later when the transmitter fires. If a Config object exists,
its operating parameters have already been checked against the profile for the
radio service in use.
"""

from __future__ import annotations

import re
import secrets
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import bands, modes, platformsupport
from .errors import ComplianceError, ConfigError

# --------------------------------------------------------------- service rules
#
# The service and channel tables live in bands.py, which is the single place that
# decides what may be tuned. This module only adapts them, so there is no second
# copy to drift.


@dataclass(frozen=True)
class ServiceProfile:
    """What a radio service demands, as this program needs to consult it."""

    name: str
    label: str
    radiates: bool
    max_ident_interval_s: int
    requires_callsign: bool
    requires_operator: bool
    requires_certified_radio: bool
    screens_content: bool
    callsign_pattern: str | None
    citation: str


SIMULATION = ServiceProfile(
    name="simulation",
    label="Simulation, nothing radiates",
    radiates=False,
    max_ident_interval_s=86400,
    requires_callsign=False,
    requires_operator=False,
    requires_certified_radio=False,
    screens_content=False,
    callsign_pattern=None,
    citation="No radio frequency output, so no service rules apply.",
)

_CALLSIGN_PATTERNS = {
    bands.GMRS: r"^W[A-Z]{3}[0-9]{3}$",
    bands.AMATEUR: r"^[A-Z]{1,2}[0-9][A-Z]{1,3}$",
}


def _profile_from_band(service: bands.Service) -> ServiceProfile:
    return ServiceProfile(
        name=service.name,
        label=service.label,
        radiates=True,
        # A service with no identification requirement still gets a large finite
        # ceiling, so an absurd value in a station file is still caught.
        max_ident_interval_s=service.max_ident_interval_s or 86400,
        requires_callsign=service.licence != "none",
        requires_operator=True,
        requires_certified_radio=service.certification_part != "none required",
        screens_content=service.screens_content,
        callsign_pattern=_CALLSIGN_PATTERNS.get(service.name),
        citation=f"{service.ident_citation} {service.certification_detail}",
    )


PROFILES: dict[str, ServiceProfile] = {"simulation": SIMULATION}
PROFILES.update(
    {name: _profile_from_band(svc) for name, svc in bands.SERVICES.items()}
)

#: What a station file may name without an administrator unlocking it.
PUBLIC_SERVICE_NAMES = ("simulation",) + bands.PUBLIC_SERVICES

AMATEUR_REFUSAL = (
    "The amateur service is not available to ordinary users of this program. It "
    "requires an operator licence obtained by examination, and most competitors "
    "will not hold one. An administrator who does hold one can enable it with "
    "admin.allow_amateur = true and a valid call sign. See docs/LEGAL.md."
)

# ------------------------------------------------------------------- sections


@dataclass
class StationSection:
    service: str = "simulation"
    callsign: str = ""
    operator: str = ""

    # A channel key from bands.py, for example "GMRS20" or "MURS3". There is
    # deliberately no field for a frequency. A number cannot be typed in, so a
    # number cannot be typed in wrong.
    channel: str = ""

    # The operator's assertion that the radio carries certification for the
    # service in use. Software cannot check this. It can only refuse to proceed
    # until somebody takes responsibility for the answer.
    certified_radio: bool = False
    radio_model: str = ""


@dataclass
class TransmitSection:
    enabled: bool = False
    require_arming: bool = True
    max_seconds: float = 60.0
    min_gap_s: float = 1.5
    duty_window_s: float = 600.0
    duty_max_ratio: float = 0.30
    max_queue_depth: int = 40
    watchdog_s: float = 90.0


@dataclass
class PttSection:
    backend: str = "null"
    port: str = ""
    gpio_pin: int = 23
    cm108_bit: int = 3
    lead_in_s: float = 0.35
    tail_s: float = 0.25
    invert: bool = False


@dataclass
class AudioSection:
    output_backend: str = "file"
    input_backend: str = "null"
    output_device: str = ""
    input_device: str = ""
    sample_rate: int = 22050
    output_gain: float = 0.35
    roger_beep: bool = False


@dataclass
class SpeechSection:
    tts_backend: str = "auto"
    voice: str = ""
    words_per_minute: int = 150
    cache_dir: str = ""
    stt_backend: str = "none"
    stt_model: str = "base.en"


@dataclass
class IdentSection:
    interval_s: int = 540
    mode: str = "voice"  # voice, morse, or both
    morse_wpm: int = 18
    margin_s: float = 30.0


@dataclass
class ServerSection:
    host: str = "127.0.0.1"
    port: int = 8000
    event_name: str = "Net Control"

    # Leave empty and a random key is generated at first start and stored with
    # owner only permissions. Never set this to something guessable: it signs
    # the session cookie that carries the admin role.
    secret_key: str = ""

    # Set true when serving behind TLS, so the session cookie is marked Secure.
    https_only: bool = False

    # A participant request never needs to be large.
    max_request_bytes: int = 64 * 1024


@dataclass
class AtcSection:
    enabled: bool = False
    backend: str = "offline"
    facility: str = "Cedar Ground"
    max_replies_per_minute: int = 20
    default_runway: str = "27"
    demo_ground_exercise: bool = False


@dataclass
class SimulatorSection:
    # null, replay, xplane, or simconnect. The TRC3000 runs X-Plane or Prepar3D
    # underneath, so pick the one matching your cabinet. See docs/SIMULATOR.md.
    backend: str = "null"
    host: str = "127.0.0.1"
    port: int = 49000
    listen_port: int = 49010
    rate_hz: int = 4
    stale_after_s: float = 5.0
    # Synthetic replay only: circuit, or dropout to rehearse a lost feed.
    replay_scenario: str = "circuit"


@dataclass
class AdminSection:
    # Hashes, never plaintext. Produced by: netcontrol passwd operator|admin
    operator_password_hash: str = ""
    admin_password_hash: str = ""
    max_failures: int = 5
    lockout_s: float = 300.0

    # Retained so existing station files continue to load.
    bind_host: str = "127.0.0.1"
    allow_remote: bool = False
    allow_remote_operator: bool = False

    # How long a console or admin session stays privileged before signing out.
    session_minutes: int = 60

    # Where the integrity signing key lives. Empty means var/integrity.key.
    # Put it somewhere the station account cannot write. See docs/SECURITY.md.
    integrity_key_path: str = ""

    # The one switch that makes the amateur service selectable. Off by default.
    allow_amateur: bool = False


@dataclass
class AiSection:
    backend: str = "offline"
    max_words: int = 40
    enabled: bool = False


@dataclass
class Config:
    station: StationSection = field(default_factory=StationSection)
    transmit: TransmitSection = field(default_factory=TransmitSection)
    ptt: PttSection = field(default_factory=PttSection)
    audio: AudioSection = field(default_factory=AudioSection)
    speech: SpeechSection = field(default_factory=SpeechSection)
    ident: IdentSection = field(default_factory=IdentSection)
    server: ServerSection = field(default_factory=ServerSection)
    ai: AiSection = field(default_factory=AiSection)
    admin: AdminSection = field(default_factory=AdminSection)
    atc: AtcSection = field(default_factory=AtcSection)
    simulator: SimulatorSection = field(default_factory=SimulatorSection)
    mode: str = modes.DEFAULT
    exercise: str = ""
    timed_scenarios: bool = True
    challenges_file: str = "config/challenges.yaml"
    data_dir: str = "var"
    source_path: str = ""

    # ---------------------------------------------------------- conveniences

    @property
    def profile(self) -> ServiceProfile:
        return PROFILES[self.station.service]

    @property
    def mode_spec(self) -> modes.Mode:
        return modes.get(self.mode)

    @property
    def channel(self) -> bands.Channel | None:
        return bands.channel(self.station.channel) if self.station.channel else None

    @property
    def frequency_label(self) -> str:
        """Derived from the channel, never typed in."""
        found = self.channel
        return found.describe() if found else ""

    @property
    def callsign(self) -> str:
        return self.station.callsign

    @callsign.setter
    def callsign(self, value: str) -> None:
        self.station.callsign = value

    @property
    def operator(self) -> str:
        return self.station.operator

    @property
    def can_transmit(self) -> bool:
        """True when this configuration is able to put energy into a radio.

        Demo mode is false here whatever else the file says, because the mode is
        applied before validation and forces the keying backend to null.
        """
        return bool(
            self.mode_spec.may_key
            and self.transmit.enabled
            and self.ptt.backend != "null"
        )

    @property
    def data_path(self) -> Path:
        return Path(self.data_dir)

    @property
    def transmissions_dir(self) -> Path:
        return self.data_path / "transmissions"

    @property
    def speech_cache_dir(self) -> Path:
        if self.speech.cache_dir:
            return Path(self.speech.cache_dir)
        return self.data_path / "speech-cache"

    @property
    def database_path(self) -> Path:
        return self.data_path / "netcontrol.sqlite3"


# -------------------------------------------------------------------- loading

_SECTIONS: dict[str, type] = {
    "station": StationSection,
    "transmit": TransmitSection,
    "ptt": PttSection,
    "audio": AudioSection,
    "speech": SpeechSection,
    "ident": IdentSection,
    "server": ServerSection,
    "ai": AiSection,
    "admin": AdminSection,
    "atc": AtcSection,
    "simulator": SimulatorSection,
}

_TOP_LEVEL = {"challenges_file", "data_dir", "mode", "exercise", "timed_scenarios"}

EXERCISE_TITLES = {
    "atc": "Cedar Ground ATC",
    "flight-sim": "Cedar Ground Simulator",
    "cyber-defense": "Cedar Ground Cyber Defense",
    "cyber-resilience": "Cedar Ground Cyber Resilience",
}

PTT_BACKENDS = {"null", "vox", "serial_rts", "serial_dtr", "cm108", "gpio"}
AUDIO_OUTPUTS = {"null", "file", "sounddevice", "command"}
AUDIO_INPUTS = {"null", "sounddevice"}
TTS_BACKENDS = {"auto", "tone", "espeak", "piper", "say", "sapi", "pyttsx3"}
IDENT_MODES = {"voice", "morse", "both"}


def _build_section(name: str, values: Any) -> Any:
    cls = _SECTIONS[name]
    if not isinstance(values, dict):
        raise ConfigError(f"Section [{name}] should be a table of settings.")
    allowed = {f.name for f in cls.__dataclass_fields__.values()}
    unknown = set(values) - allowed
    if unknown:
        raise ConfigError(
            f"Section [{name}] has settings this program does not know: "
            + ", ".join(sorted(unknown))
        )
    section = cls()
    for key, value in values.items():
        current = getattr(section, key)
        if isinstance(current, bool) and not isinstance(value, bool):
            raise ConfigError(f"{name}.{key} should be true or false.")
        if isinstance(current, int) and not isinstance(current, bool):
            if not isinstance(value, (int, float)):
                raise ConfigError(f"{name}.{key} should be a number.")
            value = int(value)
        elif isinstance(current, float):
            if not isinstance(value, (int, float)):
                raise ConfigError(f"{name}.{key} should be a number.")
            value = float(value)
        elif isinstance(current, str) and not isinstance(value, str):
            raise ConfigError(f"{name}.{key} should be text.")
        setattr(section, key, value)
    return section


def from_dict(data: dict[str, Any]) -> Config:
    """Build a Config from a plain dictionary, validating as it goes."""
    if not isinstance(data, dict):
        raise ConfigError("The station file should be a table of settings.")

    unknown = set(data) - set(_SECTIONS) - _TOP_LEVEL
    if unknown:
        raise ConfigError(
            "The station file has sections this program does not know: "
            + ", ".join(sorted(unknown))
        )

    cfg = Config()
    for name in _SECTIONS:
        if name in data:
            setattr(cfg, name, _build_section(name, data[name]))
    if "challenges_file" in data:
        cfg.challenges_file = str(data["challenges_file"])
    if "data_dir" in data:
        cfg.data_dir = str(data["data_dir"])
    if "mode" in data:
        cfg.mode = str(data["mode"])
    if "exercise" in data:
        if not isinstance(data["exercise"], str):
            raise ConfigError("exercise should be text.")
        cfg.exercise = data["exercise"]
    if "timed_scenarios" in data:
        if not isinstance(data["timed_scenarios"], bool):
            raise ConfigError("timed_scenarios should be true or false.")
        cfg.timed_scenarios = data["timed_scenarios"]

    _validate(cfg)
    if cfg.exercise:
        cfg.challenges_file = str(Path(__file__).with_name("exercise_packs") / f"{cfg.exercise}.yaml")
        cfg.data_dir = str(Path(cfg.data_dir) / cfg.exercise)
        if "event_name" not in data.get("server", {}):
            cfg.server.event_name = EXERCISE_TITLES[cfg.exercise]
    return cfg


def load(path: str | Path) -> Config:
    """Read a station file from disk."""
    path = Path(path)
    if not path.exists():
        raise ConfigError(f"Station file not found: {path}")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"Station file will not parse: {exc}") from exc
    cfg = from_dict(data)
    cfg.source_path = str(path)

    # Relative paths in a station file mean relative to that file, not to
    # wherever the operator happened to be standing when they ran the command.
    # Without this, a generated config only works from one directory.
    base = path.resolve().parent
    if not Path(cfg.challenges_file).is_absolute():
        cfg.challenges_file = str((base / cfg.challenges_file).resolve())
    if not Path(cfg.data_dir).is_absolute():
        # Normalized so the paths printed to the operator read as real paths
        # rather than event/config/../var.
        cfg.data_dir = str((base / cfg.data_dir).resolve())
    return cfg


# ----------------------------------------------------------------- validation


def _validate(cfg: Config) -> None:
    # The mode is settled first, because it constrains everything after it.
    try:
        mode = modes.get(cfg.mode)
    except ValueError as exc:
        raise ConfigError(str(exc)) from exc
    cfg.mode = mode.name
    if cfg.exercise and cfg.exercise not in EXERCISE_TITLES:
        raise ConfigError("exercise should be atc, flight-sim, cyber-defense, or cyber-resilience.")
    if cfg.exercise and mode.name != modes.DEMO:
        raise ConfigError("Built-in exercises require Demo mode.")

    service = cfg.station.service.lower().strip()

    if service == bands.AMATEUR and not cfg.admin.allow_amateur:
        raise ComplianceError(AMATEUR_REFUSAL)
    if service not in PROFILES:
        allowed = list(PUBLIC_SERVICE_NAMES)
        if cfg.admin.allow_amateur:
            allowed.append(bands.AMATEUR)
        raise ConfigError(
            f"Unknown service '{cfg.station.service}'. Choose one of: "
            + ", ".join(allowed)
        )
    cfg.station.service = service
    profile = PROFILES[service]

    if cfg.ptt.backend not in PTT_BACKENDS:
        raise ConfigError(
            f"Unknown ptt.backend '{cfg.ptt.backend}'. Choose one of: "
            + ", ".join(sorted(PTT_BACKENDS))
        )
    if cfg.audio.output_backend not in AUDIO_OUTPUTS:
        raise ConfigError(
            f"Unknown audio.output_backend '{cfg.audio.output_backend}'."
        )
    if cfg.audio.input_backend not in AUDIO_INPUTS:
        raise ConfigError(f"Unknown audio.input_backend '{cfg.audio.input_backend}'.")
    if cfg.speech.tts_backend not in TTS_BACKENDS:
        raise ConfigError(f"Unknown speech.tts_backend '{cfg.speech.tts_backend}'.")
    if cfg.ident.mode not in IDENT_MODES:
        raise ConfigError("ident.mode should be voice, morse, or both.")

    if cfg.atc.backend not in ("offline", "external"):
        raise ConfigError("atc.backend should be offline or external.")
    if cfg.atc.demo_ground_exercise and (cfg.mode_spec.may_key or cfg.atc.backend != "offline"):
        raise ConfigError("The ground exercise requires Demo mode and the offline ATC backend.")
    if cfg.simulator.backend not in ("null", "replay", "xplane", "simconnect"):
        raise ConfigError(
            "simulator.backend should be null, replay, xplane, or simconnect."
        )
    if cfg.simulator.backend == "replay" and mode.name != modes.DEMO:
        raise ConfigError("simulator.backend = \"replay\" is synthetic data and requires Demo mode.")
    if cfg.simulator.replay_scenario not in ("circuit", "dropout"):
        raise ConfigError("simulator.replay_scenario should be circuit or dropout.")
    if not 1 <= cfg.atc.max_replies_per_minute <= 120:
        raise ConfigError("atc.max_replies_per_minute should be between 1 and 120.")
    if not 1 <= cfg.simulator.rate_hz <= 30:
        raise ConfigError("simulator.rate_hz should be between 1 and 30.")

    # A keying backend that cannot work on this platform is refused at load with
    # the alternative named, rather than failing later with an error about a
    # missing device node that means nothing on Windows.
    if cfg.ptt.backend not in ("null", "vox"):
        support = platformsupport.keying_support(cfg.ptt.backend)
        if not support.supported:
            raise ConfigError(
                f"ptt.backend = \"{cfg.ptt.backend}\" cannot work here. "
                f"{support.reason} {support.alternative} "
                f"{platformsupport.serial_port_hint()}"
            )

    audio_support = platformsupport.audio_backend_support(cfg.audio.output_backend)
    if not audio_support.supported:
        raise ConfigError(
            f"audio.output_backend = \"{cfg.audio.output_backend}\" cannot work "
            f"here. {audio_support.reason} {audio_support.alternative}"
        )

    if not mode.may_key:
        # Demo mode is enforced here rather than trusted to the rest of the file.
        # Whatever the station file asked for, nothing in demo mode can key a
        # radio, and the settings are rewritten so every later check sees that.
        #
        # This happens after the names above are checked, not before. Coercing
        # first would silently swallow a typo in ptt.backend, and the operator
        # would discover it only when they switched to test mode.
        cfg.ptt.backend = "null"
        cfg.transmit.enabled = False

    if cfg.ident.interval_s <= 0:
        raise ConfigError("ident.interval_s should be a positive number of seconds.")
    if cfg.ident.interval_s > profile.max_ident_interval_s:
        raise ComplianceError(
            f"ident.interval_s of {cfg.ident.interval_s} seconds is above the "
            f"{profile.max_ident_interval_s} second limit for the "
            f"{profile.label}. {profile.citation}"
        )

    if cfg.transmit.max_seconds <= 0:
        raise ConfigError("transmit.max_seconds should be a positive number.")
    if not 0 < cfg.transmit.duty_max_ratio <= 1:
        raise ConfigError("transmit.duty_max_ratio should be above 0 and at most 1.")
    if cfg.transmit.min_gap_s < 0:
        raise ConfigError("transmit.min_gap_s cannot be negative.")
    if not 0 < cfg.audio.output_gain <= 1:
        raise ConfigError("audio.output_gain should be above 0 and at most 1.")
    if cfg.audio.sample_rate < 8000:
        raise ConfigError("audio.sample_rate should be at least 8000.")

    callsign = cfg.station.callsign.upper().strip()
    cfg.station.callsign = callsign

    # This one is checked before the guard below, because it is precisely the
    # case the guard would skip: enabled is true, so the operator believes the
    # station can transmit, but nothing can key the radio.
    if cfg.transmit.enabled and cfg.ptt.backend == "null":
        raise ConfigError(
            "transmit.enabled is true but ptt.backend is null, so nothing can "
            "key the radio. Pick a keying backend or turn transmit off."
        )

    # Rules below only bite when the station is actually able to radiate.
    if not (profile.radiates and cfg.can_transmit):
        if callsign and profile.callsign_pattern:
            _check_callsign(callsign, profile)
        return

    if profile.requires_callsign and not callsign:
        raise ComplianceError(
            f"The {profile.label} requires a call sign before this station may "
            f"transmit. Set station.callsign. {profile.citation}"
        )
    if callsign and profile.callsign_pattern:
        _check_callsign(callsign, profile)

    if profile.requires_operator and not cfg.station.operator.strip():
        raise ComplianceError(
            "station.operator has to name the control operator responsible for "
            "this station before it may transmit."
        )
    # ---------------------------------------------------------------- channel
    # A station that can radiate has to name a channel, that channel has to exist
    # in the band plan, and it has to belong to the service in use. There is no
    # path here that accepts a frequency, so there is no path that accepts a
    # frequency outside the plan.
    if not cfg.station.channel:
        raise ComplianceError(
            f"station.channel is required before this station may transmit. "
            f"Run 'netcontrol bands --service {service}' for the permitted "
            f"channels. Frequencies cannot be entered directly."
        )

    found = bands.channel(cfg.station.channel)
    if found is None:
        raise ComplianceError(
            f"'{cfg.station.channel}' is not a channel in the band plan. "
            f"Run 'netcontrol bands' for the permitted list."
        )
    cfg.station.channel = found.key

    if found.service != service:
        raise ComplianceError(
            f"{found.label} belongs to the {bands.SERVICES[found.service].label}, "
            f"but station.service is '{service}'. A channel cannot be used under "
            f"a service it does not belong to."
        )

    if profile.requires_certified_radio and not cfg.station.certified_radio:
        raise ComplianceError(
            f"The {profile.label} requires type certified equipment. Set "
            f"station.certified_radio = true only if the radio actually carries "
            f"that certification. {profile.citation}"
        )


def _check_callsign(callsign: str, profile: ServiceProfile) -> None:
    assert profile.callsign_pattern
    if not re.match(profile.callsign_pattern, callsign):
        raise ComplianceError(
            f"'{callsign}' does not look like a call sign issued for the "
            f"{profile.label}."
        )


def new_console_token() -> str:
    """A token for the operator console link."""
    return secrets.token_urlsafe(16)
