# Start the Net Control ATC CTF

On x64 Windows 10 or 11, use [Install-Net-Control.cmd](Install-Net-Control.cmd). Choose **Download raw file** on GitHub and run the downloaded file while online. The Start menu shortcut opens the sign-in screen. On the first launch, create your local administrator password when prompted. Choose **Administrator** under **Staff sign-in** to set up the exercise, or use **Competitor sign-in** with a team access code. In Administration, choose **Timed rehearsal**, select **Start**, and open the crew view in a second browser window. Later, open **Net Control ATC CTF** from the Start menu.

The first-run setup selects ATC if no exercise is configured. To choose a different exercise, stop the station and edit the top-level setting in `%LOCALAPPDATA%\NetControlATC\workstation\config\station.toml` using the table below.

## Competitor sign-in

Sign in as Administrator and open **Competitor accounts**. Create one account per team and share its team name and one-time-displayed access code privately. Crews choose **Competitor sign-in** in their own browser profile. Creating the first account requires crews to sign in for that exercise. Use the exact team name already on the standings to keep its scores. Replacing a code signs out that team and preserves its scores.

## Manual setup

Install Python 3.11 or later and run these commands from the repository root in a fresh checkout.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ./src pytest
python -m netcontrol init
python -m netcontrol passwd admin
```

On Windows PowerShell, activate with `& ./.venv/Scripts/Activate.ps1`. The last command prints a password hash. Copy the generated setting into the existing `[admin]` section of `config/station.toml`. Generate an operator hash as well if the team uses separate console accounts. Keep local configuration and credentials out of source control.

Set `mode = "demo"` and choose one top-level exercise in `config/station.toml`.

| Setting | Exercise |
| --- | --- |
| `exercise = "atc"` | Callsigns, readbacks, simulated radio loss and tower light |
| `exercise = "flight-sim"` | Simulated fire, radio loss and position-feed interruption |
| `exercise = "cyber-defense"` | Fictional conflicting instructions, misleading reports and recovery checks |

```sh
python -m netcontrol validate --config config/station.toml
python -m netcontrol serve --config config/station.toml
```

Open the printed **Administration** link. Under **Automatic exercise**, choose **Timed rehearsal**, then select **Start**. Open the **Message form** in a separate window for the crew. Timed rehearsal works without simulator or radio hardware. For connected flight practice, use **Simulator phase and timing** after confirming the read-only feed is current. The app displays exercise cues while the instructor uses the cabinet's separate controls for any native cockpit failures.

## Desktop launcher and updates

After configuring credentials and selecting a Demo exercise, double-click `launch-windows.cmd` on Windows or run `./launch.sh` on Linux/macOS. Open **Administrator maintenance** in the launcher to check for updates, install them, or repair the installation. See [installation, update safeguards and recovery](docs/UPDATES.md).

## Guides

- [Team setup and acceptance checklist](docs/ATC-CTF-Team-Build-Plan.md)
- [Independent verification brief](docs/VERIFICATION.md)
- [Cedar Ground pilot walkthrough](docs/PILOT-REVIEW.md)
- [Installation](docs/INSTALL.md), [Windows](docs/WINDOWS.md), and [simulator setup](docs/SIMULATOR.md)
- [Operations](docs/OPERATIONS.md), [ATC behavior](docs/ATC.md), and [flight-plan handling](docs/FLIGHTPLANS.md)
- [Architecture](docs/ARCHITECTURE.md) and [developer setup](docs/DEVELOPERS.md)

## Verify software changes

```sh
python -m pytest -q
python -m pytest -q tests/exercise_smoke.py tests/pilot_demo_smoke.py
node --check src/netcontrol/server/static/scenario.js
```

These checks cover the software path. The team's Windows workstation, actual simulator connection, headset input and pilot feedback need separate on-site verification.
