<p align="center">
  <img src="docs/assets/net-control-banner.svg" alt="Net Control ATC / CTF: aviation communications and cyber defense training" width="100%">
</p>

<h1 align="center">Net Control ATC CTF</h1>

<p align="center">Air traffic communications, flight simulation and aviation cybersecurity exercises in a local training environment.</p>

<p align="center">
  <a href="https://github.com/test3457890/Net-Control-ATC-CTF/actions/workflows/tests.yml"><img src="https://github.com/test3457890/Net-Control-ATC-CTF/actions/workflows/tests.yml/badge.svg?branch=main" alt="Automated tests on main"></a>
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB" alt="Python 3.11 or newer">
  <img src="https://img.shields.io/badge/Exercises-3-16745B" alt="Three built-in exercises">
  <img src="https://img.shields.io/badge/Status-In_development-475569" alt="In development">
  <img src="https://img.shields.io/badge/Demo-No_hardware_required-16745B" alt="Demo does not require hardware">
</p>

<p align="center">
  <a href="START_HERE.md">Get started</a> ·
  <a href="docs/PILOT-REVIEW.md">Pilot walkthrough</a> ·
  <a href="docs/ATC-CTF-Team-Build-Plan.md">Team exercises</a> ·
  <a href="docs/README.md">Documentation</a> ·
  <a href="docs/VERIFICATION.md">Verification</a>
</p>

## Mission

Net Control ATC is a local radio and air traffic communications simulator with a separate capture-the-flag (CTF) workflow. It brings pilot communications, instructor-led scenarios and defensive cybersecurity exercises together in one environment.

The objective is to practice clear communication, sound decision-making and independent verification of information when simulated systems fail or conflicting information appears. It is intended for educational and controlled lab use, not operational air traffic control.

Start with Demo mode and the fictional Cedar Ground station. No radio or flight simulator hardware is needed for the first walkthrough.

## Three exercise environments

| Environment | What participants practice | Configuration |
| :--- | :--- | :--- |
| Air traffic control | Callsign recognition, radio checks, readbacks, simulated radio loss and tower-light cues | `atc` |
| Flight simulation | Flight-phase awareness, simulated emergency cues, radio loss and stale position data | `flight-sim` |
| Cyber defense | Recognizing fictional conflicting instructions and misleading reports, investigating outages and verifying recovery | `cyber-defense` |

All three built-in exercises run in Demo mode. Choose timed rehearsal for a hardware-free tabletop exercise, or use simulator-linked timing with a verified read-only telemetry feed.

## Capabilities

- Browser-based administration, participant message form and scoreboard.
- Instructor controls for starting, pausing, stopping and resetting exercises.
- Timed or simulator-linked scenario cues, prerequisites and per-run scoring.
- Fixed-phrase automated ATC responses and flight-plan handling.
- Optional speech, audio and radio interfaces with documented operating restrictions.
- Local SQLite storage for scoring and station logs.

The default controller asks the pilot to stand by when a request requires controller clearance or action. A flight plan is not a movement clearance. Simulated cockpit failures appear as exercise cues; any corresponding native simulator failure is set separately by the instructor.

## System overview

```mermaid
flowchart TD
    I["Instructor / admin console"] --> E["Demo scenario engine"]
    F["Flight simulator (optional)"] -->|Read-only telemetry| E
    E --> C["Exercise cues and released challenges"]
    C --> P["Participant message form"]
    P --> S["CTF scoring and run scope"]
    S --> D[("Local SQLite store")]
    S --> B["Scoreboard"]
    P --> A["ATC response handling"]
    A --> P
```

This diagram describes the logical Demo exercise workflow, not a live radar feed or an operational ATC system. The radio transmission subsystem is documented separately in [Architecture](docs/ARCHITECTURE.md). Native cockpit controls remain outside the exercise engine.

## Get started

Requirements: Python 3.11 or newer. Run from a fresh checkout in an isolated virtual environment.

```bash
git clone https://github.com/test3457890/Net-Control-ATC-CTF.git
cd Net-Control-ATC-CTF
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ./src pytest
python -m netcontrol init
python -m netcontrol passwd admin
```

For Windows PowerShell, use `& ./.venv/Scripts/Activate.ps1` instead of the Bash activation command.

Follow [Start Here](START_HERE.md) to place the generated password hash in the existing local `[admin]` configuration section. Keep credentials and local configuration out of source control. Set the top-level `mode = "demo"` and `exercise = "atc"` settings in `config/station.toml` before any TOML section.

```bash
python -m netcontrol validate --config config/station.toml
python -m netcontrol serve --config config/station.toml
```

Open the printed Administration link and select Timed rehearsal under Automatic exercise. Start the exercise and open the Message form in another window for the participant. See the full [installation guide](docs/INSTALL.md) for additional setup options.

## Documentation

| Audience | Resources |
| :--- | :--- |
| First-time users | [Start here](START_HERE.md) · [User guide](docs/USERS.md) · [Pilot walkthrough](docs/PILOT-REVIEW.md) |
| Exercise directors and operators | [Team build plan](docs/ATC-CTF-Team-Build-Plan.md) · [Operations](docs/OPERATIONS.md) · [ATC behavior](docs/ATC.md) · [Flight plans](docs/FLIGHTPLANS.md) |
| Simulator and hardware teams | [Simulator setup](docs/SIMULATOR.md) · [Hardware](docs/HARDWARE.md) · [Windows](docs/WINDOWS.md) |
| Developers | [Architecture](docs/ARCHITECTURE.md) · [Developer guide](docs/DEVELOPERS.md) · [Master guide](docs/MASTER_GUIDE.md) |
| Reviewers | [Verification brief](docs/VERIFICATION.md) · [Security](docs/SECURITY.md) · [Security audit](docs/SECURITY-AUDIT.md) · [Legal and operating restrictions](docs/LEGAL.md) |

## Development and validation

| Area | Status |
| :--- | :--- |
| Built-in Demo exercises | Implemented; software verification required on each revision |
| Instructor and crew workflow | Implemented; rehearse before an event |
| Automated software tests | See [GitHub Actions](https://github.com/test3457890/Net-Control-ATC-CTF/actions/workflows/tests.yml) for current results |
| Physical simulator integration | Requires on-site verification |
| Headset input and pilot phraseology | Requires on-site testing and independent pilot review |

Next validation milestones: run a hardware-free rehearsal of each exercise, check the actual simulator cabinet and stale-data behavior, and collect independent pilot feedback before external demonstrations.

To run the software checks (with the virtual environment active):

```bash
python -m pytest -q
PYTHONPATH=src python tests/exercise_smoke.py
PYTHONPATH=src python tests/pilot_demo_smoke.py
node --check src/netcontrol/server/static/scenario.js
```

The smoke-script environment syntax above is for Bash. See the [team build plan](docs/ATC-CTF-Team-Build-Plan.md) and [verification brief](docs/VERIFICATION.md) for Windows and review instructions. Passing software tests do not establish hardware readiness, regulatory compliance or suitability for real-world aviation operations.

## Safety, security and scope

- Use fictional flight identifiers and synthetic exercise evidence in an authorized local training environment.
- Demo mode does not require live radio transmission. Keep training separate from real aviation communications.
- Any real radio hardware use must follow applicable authorization, equipment and operating requirements; read [Legal](docs/LEGAL.md) and [Security](docs/SECURITY.md) first.
- Do not expose local credentials, participant information or machine addresses in public issues or logs.
- This is a development project, not certified aviation software or a replacement for an instructor or air traffic controller.

## Contributing

Review the [developer guide](docs/DEVELOPERS.md) and [independent verification brief](docs/VERIFICATION.md). For issues, include the exercise mode, revision, run ID, reproduction steps and expected versus observed behavior. Remove sensitive local data before sharing any evidence.

---

<p align="center">Net Control ATC CTF | Aviation communications and cybersecurity training</p>
