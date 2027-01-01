"""The command line.

Every command here works with no radio attached, which is what makes it
possible to rehearse a whole event before anyone hears it.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import time
from pathlib import Path

from . import __version__, auth, bands, compliance, integrity, modes, radiotest
from . import config as configmod
from .ctf import challenges as challenges_mod
from .errors import NetControlError
from .net import messages as msg
from .speech import phonetics, tts
from .station import build_station

_TTY = sys.stdout.isatty()

BOLD = "\033[1m" if _TTY else ""
DIM = "\033[2m" if _TTY else ""
RED = "\033[31m" if _TTY else ""
GREEN = "\033[32m" if _TTY else ""
AMBER = "\033[33m" if _TTY else ""
OFF = "\033[0m" if _TTY else ""


def _color(text: str, code: str) -> str:
    return f"{code}{text}{OFF}" if _TTY else text


def ok(text: str) -> str:
    return _color(f"  ok    {text}", GREEN)


def warn(text: str) -> str:
    return _color(f"  warn  {text}", AMBER)


def stop(text: str) -> str:
    return _color(f"  stop  {text}", RED)


def heading(text: str) -> str:
    return _color(text, BOLD)


def _load(args) -> configmod.Config:
    return configmod.load(args.config)


# ------------------------------------------------------------------ commands



def cmd_bands(args) -> int:
    """The whole permitted band plan. This is the list, and there is no other."""
    wanted = (args.service or "").strip().lower()
    if wanted and wanted not in bands.SERVICES:
        print(stop(f"Unknown service '{wanted}'. Choose one of: "
                   + ", ".join(bands.PUBLIC_SERVICES)))
        return 1

    services = [wanted] if wanted else list(bands.PUBLIC_SERVICES)
    for name in services:
        service = bands.SERVICES[name]
        print(heading(service.label))
        print(f"  Licence:   {service.licence_detail}")
        print(f"  Equipment: {service.certification_detail}")
        if service.max_ident_interval_s:
            print(f"  Identify:  {service.ident_citation}")
        print()
        channels = bands.for_service(name)
        if not channels:
            print(warn("  No channels are defined for this service."))
        for channel in channels:
            line = f"  {channel.key:<14} {channel.describe()}"
            print(ok(line) if not channel.is_repeater else warn(line))
            if channel.note:
                print(_color(f"                 {channel.note}", DIM))
        print()

    print(heading("How to use one"))
    print('  Put the channel key in the station file: channel = "GMRS20"')
    print("  There is no setting for a frequency. See docs/LEGAL.md.")

    if args.verify:
        print()
        print(heading("Integrity"))
        for key, value in bands.integrity_report().items():
            print(f"  {key:<16} {value}")
        print()
        print(warn("Check these channel numbers against the current CFR before an "
                   "event. Rules change, and this table is a copy."))
    return 0


def cmd_modes(args) -> int:
    print(heading("Operating modes"))
    for name in modes.names():
        mode = modes.get(name)
        marker = "  (default)" if name == modes.DEFAULT else ""
        print()
        print(f"  {mode.label}{marker}")
        print(f"    {mode.banner}")
        for line in _wrap(mode.description, 68):
            print(f"    {line}")
    print()
    print('  Set it at the top of the station file: mode = "demo"')
    return 0


def _wrap(text: str, width: int) -> list[str]:
    words, lines, current = text.split(), [], ""
    for word in words:
        if len(current) + len(word) + 1 > width:
            lines.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    if current:
        lines.append(current)
    return lines


def cmd_passwd(args) -> int:
    """Hash a password for the station file. The plaintext is never stored."""
    import getpass

    role = args.role
    if role not in auth.ROLES:
        print(stop(f"Role should be one of: {', '.join(auth.ROLES)}"))
        return 1

    first = getpass.getpass(f"New {role} password: ")
    if len(first) < 8:
        print(stop("Use at least 8 characters."))
        return 1
    if first != getpass.getpass("Repeat: "):
        print(stop("Those did not match."))
        return 1

    hashed = auth.hash_password(first)
    print()
    print(ok(f"Put this in the [admin] section of your station file:"))
    print()
    print(f"  {role}_password_hash = \"{hashed}\"")
    print()
    print(_color("  The password itself is not stored anywhere. If it is lost, "
                 "run this again.", DIM))
    return 0


def cmd_validate(args) -> int:
    cfg = _load(args)
    if getattr(args, "desktop_demo", False) and cfg.mode != "demo":
        print(stop("Select Demo mode before using the desktop launcher."))
        return 1
    print(heading("Station"))
    for finding in compliance.preflight(cfg):
        print({"ok": ok, "warn": warn, "stop": stop}[finding.level](finding.text))

    print()
    print(heading("Challenges"))
    try:
        challenges = challenges_mod.load(cfg.challenges_file)
    except NetControlError as exc:
        print(stop(str(exc)))
        return 1

    for challenge in challenges:
        air = " [read on the air]" if challenge.on_the_air else ""
        needs = f" requires {', '.join(challenge.requires)}" if challenge.requires else ""
        print(ok(f"{challenge.id}: {challenge.title}, {challenge.points} points{air}{needs}"))

    print(
        ok(
            f"{len(challenges)} challenges, {challenges.total_points()} points, "
            f"{challenges.on_air_count()} read on the air"
        )
    )
    if challenges.on_air_count() == 0:
        print(
            warn(
                "No challenge has a radio_prompt, so the radio is decoration. "
                "See MASTER_GUIDE.md section 2."
            )
        )

    # A prompt the content screen would refuse is a problem found now, not
    # fifteen minutes into the event.
    refused = 0
    for challenge in challenges:
        if not challenge.on_the_air:
            continue
        result = compliance.screen(
            phonetics.readable(challenge.radio_prompt),
            service_screens=cfg.profile.screens_content,
        )
        if not result:
            refused += 1
            print(stop(f"{challenge.id}: radio_prompt would be refused. {result.detail}"))
    if refused:
        return 1

    print()
    blocking = compliance.blocking(compliance.preflight(cfg))
    if blocking:
        print(stop("Configuration cannot be used as written."))
        return 1
    print(_color("Configuration is usable.", GREEN))
    if cfg.callsign:
        print(f"  Call sign {cfg.callsign}. Service {cfg.profile.label}.")
    return 0


def cmd_doctor(args) -> int:
    print(heading("Speech"))
    backends = tts.available_backends()
    print(ok("Text to speech available: " + ", ".join(backends)))
    if backends == ["tone"]:
        print(
            warn(
                "Only the tone fallback is present, which beeps rather than "
                "talks. Install espeak-ng or piper for intelligible speech."
            )
        )

    print()
    print(heading("Sound devices"))
    _print_sound_devices()

    print()
    print(heading("Serial ports"))
    _print_serial_ports()

    print()
    print(heading("Human interface devices"))
    _print_hidraw()

    print()
    print(heading("Station"))
    try:
        cfg = _load(args)
    except NetControlError as exc:
        print(warn(f"No usable station file: {exc}"))
        return 0
    for finding in compliance.preflight(cfg):
        print({"ok": ok, "warn": warn, "stop": stop}[finding.level](finding.text))
    return 0


def _print_sound_devices() -> None:
    try:
        import sounddevice
    except Exception:
        print(warn("sounddevice is not installed, so no sound cards can be listed."))
        for candidate in ("aplay", "paplay", "afplay", "play"):
            if shutil.which(candidate):
                print(ok(f"Command line player found: {candidate}"))
                return
        print(warn("No command line audio player found either. Audio goes to files."))
        return
    try:  # pragma: no cover - depends on the machine
        for index, device in enumerate(sounddevice.query_devices()):
            direction = []
            if device.get("max_output_channels"):
                direction.append("out")
            if device.get("max_input_channels"):
                direction.append("in")
            print(ok(f"{index}: {device['name']} ({'/'.join(direction) or 'none'})"))
    except Exception as exc:  # pragma: no cover
        print(warn(f"Could not query sound devices: {exc}"))


def _print_serial_ports() -> None:
    try:
        from serial.tools import list_ports
    except Exception:
        print(warn("pyserial is not installed, so serial keying is unavailable."))
        return
    ports = list(list_ports.comports())
    if not ports:  # pragma: no cover - depends on the machine
        print(warn("No serial ports found."))
    for port in ports:  # pragma: no cover
        print(ok(f"{port.device}: {port.description}"))


def _print_hidraw() -> None:
    directory = Path("/dev")
    nodes = sorted(directory.glob("hidraw*")) if directory.exists() else []
    if not nodes:
        print(warn("No hidraw nodes found, so CM108 keying is unavailable here."))
        return
    for node in nodes:  # pragma: no cover - depends on the machine
        writable = "writable" if _writable(node) else "not writable, see docs/HARDWARE.md"
        print(ok(f"{node}: {writable}"))


def _writable(path: Path) -> bool:  # pragma: no cover - depends on the machine
    try:
        with open(path, "wb"):
            return True
    except OSError:
        return False


def cmd_integrity(args) -> int:
    """Sign or verify the manifest of protected files."""
    try:
        cfg = _load(args)
    except NetControlError:
        cfg = None

    if args.sign:
        path = integrity.sign(cfg)
        print(ok(f"Signed {path}"))
        print(ok(f"Key at {integrity.key_path(cfg)}"))
        print()
        print(warn("Keep that key where the station account cannot write it, "
                   "or the signature proves nothing. See docs/SECURITY.md."))
        return 0

    report = integrity.verify(cfg)
    print(heading("Integrity"))
    if report.clean:
        print(ok(report.summary()))
        return 0
    print(stop(report.summary()))
    if report.status == integrity.NO_MANIFEST:
        print()
        print("  Create one with: netcontrol integrity --sign")
    return 1


def cmd_radiotest(args) -> int:
    """Check the radio before a competition."""
    cfg = _load(args)
    transmitter = None
    try:
        from .radio.transmitter import build_transmitter

        transmitter = build_transmitter(cfg, realtime=not args.fast)
        report = radiotest.run_checks(cfg, transmitter, tone_seconds=args.tone_seconds)
    finally:
        if transmitter is not None:
            transmitter.close()

    print(heading("Radio check"))
    marks = {
        radiotest.PASS: ok,
        radiotest.FAIL: stop,
        radiotest.WARN: warn,
        radiotest.SKIP: lambda text: _color(f"  skip  {text}", DIM),
    }
    for check in report.checks:
        print(marks[check.status](f"{check.name}: {check.detail}"))
        if check.remedy:
            print(_color(f"          {check.remedy}", DIM))

    print()
    if report.passed:
        print(_color("  Radio check passed.", GREEN))
        return 0
    print(stop(f"{len(report.failures)} check(s) failed."))
    return 1


def cmd_devices(args) -> int:
    """What radio hardware is attached, named rather than merely counted."""
    for kind, items in radiotest.detect_all().items():
        print(heading(kind.title()))
        if not items:
            print(warn(f"No {kind} devices found."))
        for device in items:
            line = f"{device.path:<20} {device.description}"
            print(warn(line) if device.likely_programming_cable else ok(line))
            if device.likely_programming_cable:
                print(_color("          A programming cable carries no transmit "
                             "audio and no push to talk line.", DIM))
        print()
    return 0


def cmd_phonetics(args) -> int:
    text = " ".join(args.text)
    print(heading("As written"))
    print(f"  {text}")
    print()
    print(heading("As spoken"))
    print(f"  {phonetics.readable(text)}")
    print()
    print(heading("Spelled out"))
    print(f"  {phonetics.spell(text)}")
    return 0


def _one_shot(args, action) -> int:
    """Build a station, do one thing, tear it down."""
    cfg = _load(args)
    station = build_station(cfg, realtime=not args.fast, in_memory=True)
    try:
        if args.arm or not cfg.transmit.require_arming:
            station.controller.arm()
        else:
            station.controller.arm()
        return action(cfg, station)
    finally:
        station.close()


def cmd_say(args) -> int:
    text = " ".join(args.text)

    def action(cfg, station) -> int:
        record = station.transmitter.transmit(text, "operator", "operator")
        _report(record)
        return 0 if record.sent else 1

    return _one_shot(args, action)


def cmd_identify(args) -> int:
    def action(cfg, station) -> int:
        record = station.transmitter.identify_now()
        _report(record)
        return 0 if record.sent else 1

    return _one_shot(args, action)


def cmd_tone(args) -> int:
    def action(cfg, station) -> int:
        record = station.transmitter.send_tone(args.seconds, args.frequency)
        _report(record)
        return 0 if record.sent else 1

    return _one_shot(args, action)


def _report(record) -> None:
    if record.sent:
        print(ok(f"sent, {record.seconds} s: {record.text[:80]}"))
        if record.identified:
            print(ok(f"carried the call sign, placement {record.id_placement}"))
    else:
        print(stop(f"refused, {record.refused_reason}: {record.refused_detail}"))


def cmd_selftest(args) -> int:
    cfg = _load(args)

    if cfg.can_transmit:
        print(
            stop(
                "This station is configured to transmit, and the self test is "
                "meant to run into files with no radio attached. Set "
                "transmit.enabled to false, or point --config at a bench file."
            )
        )
        return 1

    _prepare_selftest(cfg)
    return _run_selftest(cfg, args)


def _prepare_selftest(cfg) -> None:
    if not cfg.callsign:
        # The self test exists to prove the pipeline, and identification is the
        # most important part of it, so borrow the conventional placeholder call
        # sign rather than skipping half the test. This configuration cannot
        # transmit, which is checked above.
        cfg.callsign = "N0CALL"
        print(warn("No call sign configured, using N0CALL for this test only."))
        print()


class _VirtualClock:
    """Lets the self test move time by hand when nothing is sleeping."""

    def __init__(self) -> None:
        self.now = 10000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _run_selftest(cfg, args) -> int:
    clock = _VirtualClock() if args.fast else time.monotonic
    station = build_station(
        cfg, realtime=not args.fast, in_memory=True, clock=clock
    )
    station.controller.arm()

    script = [
        msg.net_open(cfg.server.event_name, cfg.callsign, cfg.frequency_label),
        msg.check_in("Team One"),
        msg.solved("Team One", "Signal Report", 100),
        msg.first_blood("Team One", "Signal Report"),
        msg.rejected("Team Two", "Signal Report", 2),
        msg.standings([("Team One", 100), ("Team Two", 0)]),
        msg.time_remaining(15),
        msg.net_close(cfg.server.event_name, cfg.callsign),
    ]

    print(heading("Running a scripted net"))
    try:
        station.controller.announce_all(script)
        # Every message has to actually clear, including any that the interlock
        # defers. Without the deferred list in this condition the test would
        # report a clean run while messages sat waiting.
        guard = 0
        while (station.controller.queue_depth() or station.controller._deferred) and guard < 200:
            guard += 1
            station.controller._requeue_ready()
            station.controller._tick()
            if args.fast:
                # In fast mode nothing sleeps, so the clock has to be moved by
                # hand. Otherwise the minimum gap between transmissions can
                # never be satisfied and the whole net is refused as too soon.
                last = station.controller.recent[-1] if station.controller.recent else None
                clock.advance((last.seconds if last else 0.0) + cfg.transmit.min_gap_s + 0.5)
    finally:
        sent = [r for r in station.controller.recent if r.sent]
        refused = [r for r in station.controller.recent if not r.sent]
        seconds = sum(r.seconds for r in sent)
        identified = sum(1 for r in sent if r.identified)
        station.close()

    for record in sent:
        print(ok(f"{record.kind}: {record.seconds} s"))
    for record in refused:
        print(stop(f"{record.kind}: {record.refused_reason} {record.refused_detail}"))

    print()
    print(f"  {len(sent)} transmissions, {seconds:.1f} s of audio.")
    print(f"  {identified} of them carried the call sign.")
    if cfg.audio.output_backend == "file":
        print(f"  Written to {cfg.transmissions_dir}. Play them before the event.")
    return 1 if refused else 0


def cmd_serve(args) -> int:
    from . import audit, updates
    cfg = _load(args)
    desktop = getattr(args, "desktop_demo", False)
    root = Path(__file__).resolve().parents[2]
    checkout = (root / "launch-windows.cmd").is_file()
    activity = audit.Journal(Path(cfg.source_path).resolve().parent.parent / "var" if desktop else cfg.data_path)
    if desktop and (cfg.mode != "demo" or args.arm):
        print(stop("The desktop launcher starts only unarmed Demo sessions."))
        return 1
    try:
        lock = updates.station_lock(root) if checkout else cfg.data_path / "station.lock"
        with updates.exclusive(lock):
            if checkout and updates.recovery_marker(root).exists():
                print(stop("The installation needs repair. Open the desktop launcher and select Repair installation."))
                return 1
            activity.record("station", "startup", outcome="starting")
            try:
                result = _serve(args, cfg, activity)
            except Exception as exc:
                activity.record("error", "station exception", outcome=type(exc).__name__)
                raise
            activity.record("station", "exit", outcome=f"exit {result}")
            return result
    except (OSError, updates.UpdateError) as exc:
        activity.record("error", "station startup refused", outcome=type(exc).__name__)
        print(stop(str(exc)))
        return 1


def _serve(args, cfg, activity) -> int:
    import os
    from .server.app import create_app

    if args.port:
        cfg.server.port = args.port

    print(heading(cfg.mode_spec.banner))
    print()

    report = integrity.verify(cfg)
    try:
        integrity.enforce(cfg, report)
    except integrity.IntegrityError as exc:
        print(stop(str(exc)))
        return 1
    if not report.clean:
        print(warn(report.summary()))
        print()

    for finding in compliance.preflight(cfg):
        print({"ok": ok, "warn": warn, "stop": stop}[finding.level](finding.text))
    if compliance.blocking(compliance.preflight(cfg)):
        return 1

    station = build_station(cfg, realtime=True)
    if args.arm:
        station.controller.arm()
    station.start()

    app = create_app(
        cfg, station.controller, station.scoreboard, station.store,
        plans=station.plans, atc=station.atc, simulator=station.simulator,
        station=station,
        activity=activity,
        desktop_instance=os.environ.get("NETCONTROL_DESKTOP_INSTANCE")
        if getattr(args, "desktop_demo", False) else None,
    )
    base = f"http://{cfg.server.host}:{cfg.server.port}"

    print()
    print(heading("Links"))
    print(f"  Message form   {base}/")
    print(f"  Flight plans   {base}/flightplan")
    print(f"  Standings      {base}/scoreboard")
    print(f"  Operator       {base}/console")
    print(f"  Administration {base}/admin")
    print()

    missing = auth.build_authenticator(cfg).missing()
    if missing:
        print(stop("No password is set for: " + ", ".join(missing)))
        print("  Nobody can sign in until you run: netcontrol passwd <role>")
        print()

    print(heading("Integrity"))
    for key, value in bands.integrity_report().items():
        print(f"  {key:<16} {value}")
    print(_color("  Record these. See docs/SECURITY.md.", DIM))
    print()

    # Interactive console shutdown, and a service manager's stop, use the same
    # close path.
    import signal

    def break_handler(signum, frame):
        raise KeyboardInterrupt

    for name in ("SIGBREAK", "SIGTERM"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), break_handler)
    try:
        if getattr(args, "desktop_demo", False):
            import threading
            from werkzeug.serving import make_server

            with make_server(cfg.server.host, cfg.server.port, app, threaded=True) as server:
                def stop_from_supervisor():
                    if sys.stdin.readline() in ("stop\n", ""):
                        server.shutdown()

                threading.Thread(target=stop_from_supervisor, daemon=True).start()
                server.serve_forever()
        else:
            app.run(host=cfg.server.host, port=cfg.server.port, threaded=True)
    except KeyboardInterrupt:  # pragma: no cover
        pass
    finally:
        station.close()
    return 0


def cmd_init(args) -> int:
    target = Path(args.directory)
    (target / "config").mkdir(parents=True, exist_ok=True)

    # Look next to the package first, then in the working directory, so this
    # works from a checkout and from an unpacked release folder.
    roots = [Path(__file__).resolve().parent.parent, Path.cwd()]

    def find(name: str) -> Path:
        for root in roots:
            candidate = root / "config" / name
            if candidate.exists():
                return candidate
        return roots[0] / "config" / name

    pairs = [
        (find("station.example.toml"), target / "config" / "station.toml"),
        (find("challenges.example.yaml"), target / "config" / "challenges.yaml"),
    ]

    for source, destination in pairs:
        if destination.exists():
            print(warn(f"{destination} already exists, left alone."))
            continue
        if not source.exists():
            print(stop(f"Cannot find the example file {source}."))
            return 1
        destination.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
        print(ok(f"wrote {destination}"))

    print()
    print("  Next:")
    print("    netcontrol passwd operator     set the console password")
    print("    netcontrol passwd admin        set the administration password")
    print("    netcontrol bands               see the permitted channels")
    print("    netcontrol validate            check the configuration")
    print("    netcontrol selftest            hear a whole net, with no radio")
    print()
    print("  The station starts in DEMO mode, which cannot key a radio.")
    return 0


# -------------------------------------------------------------------- parser


def build_parser() -> argparse.ArgumentParser:
    # The global flags are also attached to every subcommand, because
    # "netcontrol validate --config x" is what people type, and argparse only
    # accepts flags before the subcommand unless you do this. SUPPRESS means the
    # subcommand copy stays out of the namespace unless it was actually given,
    # so it cannot quietly overwrite the value from the global position.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", default=argparse.SUPPRESS)
    common.add_argument("--arm", action="store_true", default=argparse.SUPPRESS)
    common.add_argument("--fast", action="store_true", default=argparse.SUPPRESS)

    parser = argparse.ArgumentParser(
        prog="netcontrol",
        description="A computer controlled radio voice for a capture the flag event.",
    )
    parser.add_argument("--version", action="version", version=f"netcontrol {__version__}")
    parser.add_argument(
        "--config", default="config/station.toml", help="the station file to use"
    )
    parser.add_argument(
        "--arm", action="store_true", help="arm the transmitter without the console"
    )
    parser.add_argument(
        "--fast", action="store_true", help="skip real time waits when writing to files"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    def sub(name, help_text):
        return subparsers.add_parser(name, help=help_text, parents=[common])

    validate = sub("validate", "check the station and challenge files")
    validate.add_argument("--desktop-demo", action="store_true", help=argparse.SUPPRESS)
    validate.set_defaults(func=cmd_validate)

    band = sub("bands", "list every permitted channel")
    band.add_argument("--service", default="", help="frs, gmrs, or murs")
    band.add_argument("--verify", action="store_true", help="show integrity hashes")
    band.set_defaults(func=cmd_bands)

    sub("modes", "explain demo, test, and live").set_defaults(func=cmd_modes)

    integ = sub("integrity", "verify or sign the protected file manifest")
    integ.add_argument("--sign", action="store_true", help="re-sign after a change")
    integ.set_defaults(func=cmd_integrity)

    rt = sub("radiotest", "check the radio before a competition")
    rt.add_argument("--tone-seconds", type=float, default=3.0)
    rt.set_defaults(func=cmd_radiotest)

    pw = sub("passwd", "hash an operator or admin password")
    pw.add_argument("role", choices=list(auth.ROLES))
    pw.set_defaults(func=cmd_passwd)
    sub("doctor", "report what this machine has").set_defaults(func=cmd_doctor)
    sub("devices", "list sound, serial, and hidraw devices").set_defaults(func=cmd_devices)

    phon = sub("phonetics", "show how text will be spoken")
    phon.add_argument("text", nargs="+")
    phon.set_defaults(func=cmd_phonetics)

    say = sub("say", "synthesize and send one message")
    say.add_argument("text", nargs="+")
    say.set_defaults(func=cmd_say)

    sub("identify", "send the station identification now").set_defaults(func=cmd_identify)

    tone = sub("tone", "send a steady tone for setting deviation")
    tone.add_argument("--seconds", type=float, default=10.0)
    tone.add_argument("--frequency", type=float, default=1000.0)
    tone.set_defaults(func=cmd_tone)

    sub("selftest", "run a scripted net with no radio").set_defaults(func=cmd_selftest)

    serve = sub("serve", "run the event")
    serve.add_argument("--port", type=int, default=0)
    serve.add_argument("--desktop-demo", action="store_true", help=argparse.SUPPRESS)
    serve.set_defaults(func=cmd_serve)

    init = sub("init", "write starter configuration files")
    init.add_argument("directory", nargs="?", default=".")
    init.set_defaults(func=cmd_init)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except NetControlError as exc:
        print(stop(str(exc)))
        return 1
    except KeyboardInterrupt:  # pragma: no cover
        print()
        return 130


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
