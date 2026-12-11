# Net Control ATC CTF

A local ATC communications and aviation cybersecurity training simulator. Crews work through timed exercises, file flight plans and submit answers while an operator manages communications and scoring from a dedicated console.

The three built-in Demo exercises cover ATC callsigns and readbacks, flight simulator incident cues, and cyber-defense verification. An optional read-only simulator feed can link the flight-sim exercise's timing to aircraft state. The instructor controls any native cockpit failures separately.

![Net Control exercise workstation](docs/screenshots/01-exercise-control.png)

[Start here](START_HERE.md) · [Install and updates](docs/UPDATES.md) · [Documentation](docs/README.md) · [Screenshots](docs/SCREENSHOTS.md) · [Pilot walkthrough](docs/PILOT-REVIEW.md)

## Install and run

Python 3.11+ is required. Git is required for updates.

```sh
git clone https://github.com/test3457890/Net-Control-ATC-CTF.git
cd Net-Control-ATC-CTF
python install/bootstrap.py
```

Follow [Start Here](START_HERE.md) to configure passwords and select an exercise. On Windows, double-click `launch-windows.cmd`; on Linux/macOS run `./launch.sh` with Tk installed. The desktop launcher checks GitHub main and offers an Install update and run button. See [update behavior and recovery](docs/UPDATES.md).

## What you can test

| Mode | Training focus |
| --- | --- |
| `atc` | Callsigns, hold-position readbacks, simulated radio loss and tower lights |
| `flight-sim` | Simulated fire, radio loss, stale position feed and phase-linked timing |
| `cyber-defense` | Conflicting fictional cues, independent verification and recovery |

The default ATC controller uses fixed phrases and asks the pilot to stand by when a request needs controller clearance or action. A filed or accepted flight plan never grants movement clearance. Demo mode cannot key a radio.

This is prototype training software, not operational ATC equipment or certified flight training. Physical simulator, headset, Windows workstation and pilot acceptance remain separate checks. Public source contains sample challenge answers; organizers should keep competition-specific packs private.

## Documentation and verification

- [Team setup and acceptance](docs/ATC-CTF-Team-Build-Plan.md)
- [Independent review brief](docs/VERIFICATION.md) and [software review results](docs/REVIEW-2026-12-11.md)
- [ATC behavior](docs/ATC.md), [flight plans](docs/FLIGHTPLANS.md), and [simulator integration](docs/SIMULATOR.md)
- [Security](docs/SECURITY.md) and [operating responsibilities](docs/LEGAL.md)
- [Interface design references](docs/DESIGN.md)
- [About description and wiki publication](docs/PUBLISHING.md)

```sh
python -m pytest -q
python -m pytest -q tests/exercise_smoke.py tests/pilot_demo_smoke.py
node --check src/netcontrol/server/static/scenario.js
```
