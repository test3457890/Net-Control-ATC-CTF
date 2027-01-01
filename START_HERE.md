# Start the Net Control ATC CTF

On x64 Windows 10 or 11, use [Install-Net-Control.cmd](Install-Net-Control.cmd). Choose **Download raw file** on GitHub and run the downloaded file while online. The Start menu shortcut opens the sign-in screen. On the first launch, create your local administrator password when prompted. Choose **Administrator** under **Staff sign-in** to set up the exercise, or use **Competitor sign-in** with a team access code. In Administration, choose **Timed rehearsal**, select **Start**, and open the crew view in a second browser window. Later, open **Net Control ATC CTF** from the Start menu.

The first-run setup selects ATC if no exercise is configured. To choose a different one, stop the station, open **Administrator maintenance** in the launcher, pick it under **Exercise** and select **Use this exercise**. You can also edit the top-level setting in `%LOCALAPPDATA%\NetControlATC\workstation\config\station.toml` using the table below. The launcher shows the current exercise above **Start station**.

## Run a session without any hardware

You need one computer. A second screen, or a second browser window, is enough for the crew.

**Instructor**

1. Select **Start station / open sign-in** and sign in as Administrator.
2. Open **Communications** and select **Arm transmitter**. In Demo mode this only turns on the simulated radio, which crews play on their own page. Do this before crews check in. It has to be done each time the station starts.
3. For a timed exercise, go to **Administration**, choose **Timed rehearsal** and select **Start**. The communications challenge is self-paced and has nothing to start.
4. Follow **Standings** during the session. Afterwards, open **Instructor briefing, rubric and after-action report** in Administration for each crew's results.

**Crew**

1. Open **Crew messages**, enter a team name and select **Check in**.
2. Play messages under **Simulated radio**. Select **Say again** on a task to hear it repeated.
3. Choose a task, type an answer and select **File message**. **Progress** shows what is complete, open and locked.

**Between sessions**

- Timed exercise: select **Stop**, enter the Administrator password and select **Reset**.
- Communications challenge: in Administration, enter the password under **Self-paced exercise** and select **Reset scores**. Crews then reload their page and check in.

A reset starts every crew at zero and clears queued and playable messages. Earlier runs stay in the local database and the after-action report. Filed flight plans stay until the station stops.

**To finish**, select **Stop station** in the launcher. Restarting the station resumes the communications challenge with its scores. A timed exercise returns to ready.

Windows uses its built-in speech engine. On Linux, install `espeak-ng`. Without a speech engine messages play as tones, the crew page says so, and the instructor reads them aloud from the transmission log in Communications.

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
| `exercise = "cyber-resilience"` | Role-based escalation, feed quarantine and recovery sign-off |
| `exercise = ""` | The eight-task communications challenge in `config/challenges.yaml` |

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
