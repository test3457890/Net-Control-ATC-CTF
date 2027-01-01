<img src="docs/assets/net-control-banner.svg" alt="Net Control ATC / CTF: aviation communications and cyber defense training" width="100%">

# Net Control ATC CTF

**A local aviation communications and cybersecurity training workstation.** Crews respond to timed cues, file flight plans, and submit challenge answers. Instructors run the exercise, manage communications, and track crew scores from a separate controller position.

[Quick start](START_HERE.md) · [Windows setup and updates](docs/UPDATES.md) · [Screenshots](docs/SCREENSHOTS.md) · [Team checklist](docs/ATC-CTF-Team-Build-Plan.md) · [Verify the build](docs/VERIFICATION.md)

[![Communications workstation in the running Demo application](docs/screenshots/02-communications.png)](docs/SCREENSHOTS.md)

## Choose an exercise

| Mode | What crews practice |
| --- | --- |
| **ATC** · `atc` | Callsign identification, hold-position readbacks, simulated radio loss, and tower light cues. |
| **Flight Simulator** · `flight-sim` | Responding to simulated fire and radio loss. An optional read-only feed ties cue timing to aircraft state. |
| **Cyber Defense** · `cyber-defense` | Comparing fictional reports, spotting conflicting instructions, and verifying recovery after a simulated outage. |
| **Cyber Resilience** · `cyber-resilience` | Role-based escalation, quarantining a suspect feed, and signing off a recovery. |
| **Communications challenge** · no exercise set | Eight self-paced voice-net tasks worth 950 points. Several are explained by voice only. |

Run them all in **Demo** with fictional data and no radio hardware. The app presents exercise cues. The instructor uses the simulator's separate controls to mirror cockpit failures.

## Run it locally

On x64 Windows 10 or 11, open [Install-Net-Control.cmd](Install-Net-Control.cmd), choose **Download raw file**, and run the downloaded file. Setup needs internet access and installs Git and Python with Tk for your account. It opens the launcher and adds **Net Control ATC CTF** to the Start menu. The Start menu shortcut opens staff and competitor sign-in. Create a local administrator password when prompted on first launch. See the [first-run guide](START_HERE.md) for the other exercises.

For a manual checkout, install **Python 3.11 or newer with Tk** and **Git**.

```sh
git clone --branch main https://github.com/test3457890/Net-Control-ATC-CTF.git
cd Net-Control-ATC-CTF
```

1. On Windows, run `launch-windows.cmd`. On Linux or macOS, run `./launch.sh`. A fresh checkout gets a local virtual environment and starter configuration.
2. Choose **Start station / open sign-in** and create your local administrator password if prompted. Sign in, select **Timed rehearsal**, and click **Start**. Open the crew view in a second browser window.

The launcher checks official `main`. Installing an update requires an explicit click and a clean `main` checkout. See [recovery and update safeguards](docs/UPDATES.md).

## Verification and readiness

- **Hardware-free team rehearsal** uses the tested Demo workstation and fictional fixtures.
- **Windows** has hosted install, update, process-lifecycle, and launcher-window checks. Confirm the interactive launcher on the workstation the team will use.
- **External pilot and simulator sessions** need cabinet telemetry, headset, and pilot walkthrough checks. See the [acceptance checklist](docs/ATC-CTF-Team-Build-Plan.md).

A filed or accepted flight plan does not authorize movement. The public repository contains sample exercise answers. Keep competition-specific packs private.

## Contributors

- Brett Theuerkauf — project owner and lead developer
- Caleb Smith — contributor and radio communications collaborator
- Alexander Bieniek — contributor and UAS/drone communications collaborator

For training and demonstration only.

[Developer guide](docs/DEVELOPERS.md) · [Design notes](docs/DESIGN.md) · [Simulator setup](docs/SIMULATOR.md) · [Wiki](https://github.com/test3457890/Net-Control-ATC-CTF/wiki)
