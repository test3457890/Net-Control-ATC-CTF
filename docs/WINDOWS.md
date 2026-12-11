# Windows

## Honest status

Every code path has been exercised with the platform reported as Windows, and all
608 tests pass in that condition. Platform specific behaviour, the keying
backends, the speech order, the audio backends, the permission model, and the
device scan, is decided in one file, `platformsupport.py`, and is covered by
tests that pin the platform.

**It has not been run on a real Windows machine.** I have no Windows host. What
follows is written from the documented behaviour of these APIs, and the first
person to run it on Windows should expect to find something. Report what you
find rather than assuming it is your setup.

## Installing

Install Python 3.11 or newer from python.org and tick **Add python.exe to PATH**.

```powershell
cd $env:LOCALAPPDATA\NetControl
python install\bootstrap.py
.venv\Scripts\activate
netcontrol passwd operator
netcontrol passwd admin
netcontrol integrity --sign
netcontrol bands
netcontrol radiotest
```

## What is different on Windows

### Keying

| Backend | Windows | Why |
| --- | --- | --- |
| `serial_rts`, `serial_dtr` | **works** | pyserial drives COM ports natively |
| `vox` | works | bench only, as everywhere |
| `null` | works | the default |
| `cm108` | **refused at load** | writes to a Linux hidraw node, which Windows has no equivalent of |
| `gpio` | **refused at load** | needs a single board computer running Linux |

`cm108` is the cleanest option on Linux and simply does not exist on Windows.
The station refuses it when the file is read, and names the alternative, rather
than failing later with an error about a missing device that means nothing here.

Ports are named `COM3`, `COM4`, and so on:

```toml
[ptt]
backend = "serial_rts"
port = "COM3"
```

`netcontrol devices` lists what is attached, and flags anything that looks like a
programming cable by name.

### Speech

Install `pyttsx3`, which drives the SAPI5 voices already on the machine:

```powershell
pip install pyttsx3
```

With nothing installed the station falls back to tones, which beep rather than
talk. It still runs, and every timing is still correct.

### Audio

`audio.output_backend = "command"` is **refused at load** on Windows, because
Windows has no standard command line audio player. Use `sounddevice` for a real
sound card, or `file` to write WAV files.

```powershell
pip install sounddevice
```

### File permissions

This is the one that matters for security. POSIX mode bits do not control access
on Windows, so `chmod` there is close to meaningless. The station uses `icacls`
instead for the two key files:

- `var\session.key`, which signs the admin session cookie
- `var\integrity.key`, which signs the tamper manifest

If `icacls` fails, the station **warns** rather than silently leaving a
world readable key. Check it by hand:

```powershell
icacls var\integrity.key
```

You want only your account listed. To fix it:

```powershell
icacls var\integrity.key /inheritance:r /grant:r "$env:USERNAME:F"
```

### Automatic startup

```powershell
powershell -ExecutionPolicy Bypass -File install\install-windows.ps1
```

This registers a **Scheduled Task** at logon, not a Windows Service. A service
runs in session 0, which has no audio device, so a service could not make a
sound. That is a Windows design fact, not a shortcut.

```powershell
Start-ScheduledTask -TaskName NetControl
Stop-ScheduledTask  -TaskName NetControl
.\install\install-windows.ps1 -Remove
```

### Smart App Control and SmartScreen

Running from source under an installed Python is **not affected**. Smart App
Control and SmartScreen apply to distributed executables. `python -m netcontrol`
from a checkout is ordinary script execution, and for machines you control this
is the supported path.

Packaging a signed `.exe` needs a certificate issued to a verified legal
identity, which is a commercial process. `docs/INSTALL.md` covers the routes,
the costs, and why a newly signed binary still gets warnings until it builds
reputation.

## The simulator on Windows

If the TRC3000 cabinet runs **Prepar3D or MSFS**, SimConnect is Windows only and
the station has to run on the simulator machine:

```powershell
pip install SimConnect
```

```toml
[simulator]
backend = "simconnect"
```

If it runs **X-Plane 11 or 12**, use the `xplane` backend instead. That works
over the network, so the station can be a different machine, which is usually
easier. See `docs/SIMULATOR.md`.

## Troubleshooting

**`python` is not recognised.** Python was installed without Add to PATH.
Reinstall and tick the box, or use the full path.

**`Cannot open serial port COM3`.** Another program has it, usually CHIRP or a
terminal. Close it. Check the number in Device Manager under Ports.

**`running scripts is disabled on this system`.** PowerShell execution policy.
Use `-ExecutionPolicy Bypass` on that one command, as shown above.

**No audio.** `pip install sounddevice`, then `netcontrol devices` to see what
Windows reports, then set `audio.output_device`.

**The Scheduled Task runs but nothing happens.** It starts at logon, in your
session. Check Task Scheduler's History tab, and confirm the paths in the task
match where you installed.

**`netcontrol integrity` warns that the key could not be restricted.** Run the
`icacls` command above as the file's owner.
