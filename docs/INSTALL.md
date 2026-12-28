# Installing, updating, and recovering

## The short version

```bash
python3 install/bootstrap.py
```

That checks the Python version, makes a virtual environment, installs everything,
writes starter configuration, and validates it. It needs no administrator rights
and touches nothing outside the project directory.

Then:

```bash
source .venv/bin/activate          # Windows: .venv\Scripts\activate
netcontrol passwd operator
netcontrol passwd admin
netcontrol bands
netcontrol selftest
netcontrol serve
```

The station starts in **demo mode**, which cannot key a radio.
For the automatic exercises, see the [current first-run walkthrough](../START_HERE.md).

## Requirements

Python 3.11 or newer. The bootstrap installs the required packages declared in [pyproject.toml](../src/pyproject.toml).

Everything else is optional and depends on the hardware you actually have:

| You want | Install |
| --- | --- |
| Intelligible speech | Linux: `espeak-ng` or `piper` from your package manager. Windows and macOS: built in |
| Serial keying | `pip install pyserial` |
| A real sound card | `pip install sounddevice`, plus PortAudio |
| Raspberry Pi keying | `pip install gpiozero` |
| The receive path | `pip install faster-whisper` |

With none of them, the program still runs, writes audio to files, and passes its
tests. The speech falls back to tones, which beep rather than talk.

## Linux

```bash
sudo apt install python3 python3-venv espeak-ng
git clone <your repository> /opt/netcontrol
cd /opt/netcontrol
python3 install/bootstrap.py
```

For serial or CM108 keying the account needs access to the device. Add a udev
rule rather than running as root, see `docs/HARDWARE.md`.

**Automatic startup:**

```bash
sudo cp install/netcontrol.service /etc/systemd/system/
sudo nano /etc/systemd/system/netcontrol.service   # check User and paths
sudo systemctl daemon-reload
sudo systemctl enable --now netcontrol
sudo journalctl -u netcontrol -f
```

The unit runs as an unprivileged user, restarts on failure, and stops with
SIGTERM so the interpreter exit hook runs and unkeys the transmitter. Do not
change `KillSignal` to SIGKILL: that would leave a keyed radio.

## Windows

For the Demo workstation on x64 Windows 10 or 11, use the [double-click setup](UPDATES.md). It installs its own Python and Git and adds a Start menu shortcut.

### Manual checkout

Install Python 3.11 or newer from python.org and tick **Add python.exe to PATH**.

```powershell
git clone <your repository> $env:LOCALAPPDATA\NetControl
cd $env:LOCALAPPDATA\NetControl
python install\bootstrap.py
```

**Automatic startup:**

```powershell
powershell -ExecutionPolicy Bypass -File install\install-windows.ps1
```

This registers a Scheduled Task that runs at logon. A Scheduled Task is used
rather than a Windows Service on purpose: a service runs in session 0, which has
no audio device, so a service could not produce sound.

## Windows code signing and Smart App Control

Being direct about this, because it is the part most likely to be misunderstood.

**Nothing here is signed, and nothing in this repository can sign it.** Code
signing requires a certificate issued to a verified legal identity. That is a
commercial and legal process, not a build step, and it costs money and takes time.

**Smart App Control is stricter than most people expect.** It is on only for clean
installs of Windows 11, it cannot be turned back on once off without reinstalling
Windows, and it blocks unsigned and unknown-reputation binaries outright. A
freshly signed executable from a new publisher still has no reputation, so it may
be blocked until reputation accumulates.

What this means in practice:

**Running from source, as documented above, is not affected.** Smart App Control
and SmartScreen apply to distributed executables. `python -m netcontrol` running
from a checkout under an installed Python is ordinary script execution. For an
event on machines you control, this is the path to take, and it needs no
certificate at all.

**If you package a `.exe` and distribute it,** you will need:

1. **A code signing certificate.** For a new publisher, Azure Trusted Signing is
   currently the cheapest realistic route (roughly a few dollars a month, with
   identity verification). A traditional OV certificate from a certificate
   authority runs a few hundred dollars a year. EV certificates on hardware tokens
   historically gained SmartScreen reputation faster.
2. **To sign the binary**, typically with `signtool` or the Azure Trusted Signing
   task, and to timestamp the signature so it stays valid after the certificate
   expires.
3. **To build reputation**, which accrues over time and downloads. Expect
   SmartScreen warnings on a new certificate regardless of correctness.

A sketch, once you hold a certificate:

```powershell
pip install pyinstaller
pyinstaller --onefile --name netcontrol `
    --add-data "netcontrol\server\templates;netcontrol/server/templates" `
    --add-data "netcontrol\server\static;netcontrol/server/static" `
    netcontrol\__main__.py

signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 `
    /a dist\netcontrol.exe
signtool verify /pa /v dist\netcontrol.exe
```

**Verify the current requirements with Microsoft before spending money.** Signing
requirements and Smart App Control behaviour have changed repeatedly, and this
section was written in 2026.

If a machine blocks the program and you need it working now, running from source
under an installed Python is the answer, and it is the supported path.

## Updating

```bash
git pull
python3 install/bootstrap.py --upgrade
netcontrol validate
```

Then check the integrity hashes on the admin portal against what you recorded, so
you know what changed. Run `netcontrol bands --verify` and confirm the channel
table still matches the current CFR.

## Offline installation

On a machine with internet and the same platform and Python version:

```bash
pip download -d wheels Flask PyYAML
```

Copy `wheels/` across, then:

```bash
python3 -m venv .venv
.venv/bin/pip install --no-index --find-links wheels Flask PyYAML
.venv/bin/pip install --no-index --no-deps -e .
```

## Troubleshooting

**`python3: command not found`.** Try `python`. On Windows, reinstall Python with
Add to PATH ticked.

**`ensurepip is not available`.** `sudo apt install python3-venv`.

**`No module named netcontrol`.** The virtual environment is not active, or the
install step failed. Activate it and re-run the bootstrap.

**Only the tone backend is available.** No speech engine was found. On Linux, install
`espeak-ng`. The program works either way, it just beeps.

**Permission denied on `/dev/hidraw2` or `/dev/ttyUSB0`.** A udev rule is missing.
See `docs/HARDWARE.md`.

**The console redirects to a login page and no password works.** No password is
set. Run `netcontrol passwd operator` and `netcontrol passwd admin`, and put the
hashes in the `[admin]` section.

**Locked out after failed attempts.** Wait for `admin.lockout_s`, five minutes by
default, or restart the station, which clears the counters.

**`station.channel is required`.** A station that can transmit has to name a
channel. Run `netcontrol bands` for the list. Frequencies cannot be typed in.

**`is not a channel in the band plan`.** You entered a frequency or an invented
key. Only the keys `netcontrol bands` prints will be accepted.

**The service refuses to start under systemd.** `sudo journalctl -u netcontrol -n
50`. Usually the `User` or `WorkingDirectory` in the unit does not match reality.

## Recovery

**Lost the admin password.** Nothing can recover it, which is the point. Run
`netcontrol passwd admin` and replace the hash in the station file.

**Configuration is broken and will not load.** The example files are always at
`config/station.example.toml` and `config/challenges.example.yaml`. Copy one over
and start again. `netcontrol validate` names the offending line.

**The database is corrupt.** Stop the station, move `var/netcontrol.sqlite3`
aside, and restart. A fresh one is created. The old file and the WAV files in
`var/transmissions` are still the record of what happened.

**The station transmitted something it should not have.** Stop it. The console
emergency stop unkeys immediately and drops the queue. If that fails, unplug the
interface cable from the radio, then turn the radio off. Diagnose afterwards. The
log and the WAV files will show exactly what went out.

**You suspect the software was modified.** Compare the integrity hashes on the
admin portal against the ones you recorded. If they differ, reinstall from a clean
copy. See `docs/SECURITY.md` for what those hashes do and do not prove.
