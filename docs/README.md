# Net Control

A computer controlled radio voice for a capture the flag event.

The scoring program decides what to say, synthesizes it, keys a transmitter, and
speaks to participants who are holding handheld radios. Teams submit answers on a
web page. Results come back over the air.

The team build includes three Demo exercises with timed cues and a hardware-free
rehearsal path. See [Start Here](../START_HERE.md) for the supported quick start.

```
web form  ->  scoring  ->  message text  ->  content screen  ->  speech
                                                                   |
        radio  <-  push to talk  <-  interlocks  <-  station identification
```

## What makes it different from a text to speech toy

Three things, and they are the reason most of the code exists.

**The radio carries real information.** A challenge can have a `radio_prompt`,
which is read on the air and appears nowhere on the web page. A team that is not
listening cannot solve it. Without that, the radio is a sound effect.

**Identification is part of the transmit path, not a feature.** There is no code
path that keys the radio and skips the call sign. See `docs/LEGAL.md`.

**Nothing encoded goes on the air.** A capture the flag event runs on encoded
strings, and the amateur service prohibits messages encoded to obscure their
meaning. Every outbound message is screened, and flag strings, base64 blocks, and
long hexadecimal strings are refused. The puzzle stays on the computer.

## Safety posture

The default configuration cannot transmit. It synthesizes every announcement, times
it, screens it, logs it, and writes it to `var/transmissions` as a WAV file. Going
on the air takes three deliberate edits marked `GO ON THE AIR` in the station file,
plus arming the station at run time, every session.

Beyond that:

- a length ceiling on any single transmission
- a rolling duty cycle limit
- a minimum gap between transmissions so a person can break in
- an emergency stop that latches and drops the queue
- a watchdog thread inside the keying driver that force unkeys
- an interpreter exit hook that unkeys on the way out

## Quick start

```bash
python -m pip install -e ./src
python -m netcontrol init .
python -m netcontrol validate --config config/station.toml
python -m netcontrol selftest --config config/station.toml   # a whole net, no radio
python -m netcontrol serve --config config/station.toml
```

`serve` prints links for the message form, flight plans, standings, operator
console and administration. Console and admin access use role-based password sign-in.

## Commands

| Command | What it does |
| --- | --- |
| `validate` | Checks the station file and the challenge file, and runs the compliance preflight |
| `doctor` | Reports what this machine has: speech engines, sound cards, serial ports, hidraw nodes |
| `devices` | Bare listing of the same hardware |
| `say "text"` | Synthesizes and sends one message |
| `identify` | Sends the station identification now |
| `tone` | Sends a steady tone for setting deviation |
| `phonetics "text"` | Shows how text will be spoken on the air |
| `selftest` | Runs a scripted net into files, with no radio |
| `serve` | Runs the event |
| `init` | Writes starter configuration files |

Useful flags, which work before or after the subcommand: `--config` picks the
station file, `--arm` arms the transmitter without the console, `--fast` skips real
time waits when writing to files.

## Documentation

- [Install, update and launch](UPDATES.md)
- [Application screenshot gallery](SCREENSHOTS.md)
- [Controller workstation design](DESIGN.md)
- [Repository About and Wiki publication](PUBLISHING.md)
- [Independent software review](REVIEW-2026-12-11.md)


- `MASTER_GUIDE.md` is the full walkthrough, start to finish
- `docs/LEGAL.md` covers the rules this program enforces and why
- `docs/HARDWARE.md` covers building the audio and keying interface
- `docs/OPERATIONS.md` is the event day runbook
- `docs/ARCHITECTURE.md` is the module map and the transmit path

## Requirements

Python 3.11 or newer. Flask and PyYAML are the only required packages. Everything
else is optional and matches the hardware you actually have: `pyserial` for serial
keying, `sounddevice` for a real sound card, `espeak-ng` or `piper` for
intelligible speech. With none of it installed the program still runs, writes audio
to files, and passes its tests.

## Tests

```bash
python -m pytest -q
```

The software tests require no radio or simulator hardware. See the
[verification brief](VERIFICATION.md) for the review steps.
