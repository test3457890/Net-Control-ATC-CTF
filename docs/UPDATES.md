# Install, update and launch

Install Python 3.11 or newer and Git. Clone the official repository rather than downloading a ZIP:

```sh
git clone https://github.com/test3457890/Net-Control-ATC-CTF.git
cd Net-Control-ATC-CTF
python install/bootstrap.py
```

Set operator and administrator password hashes as described in [Start Here](../START_HERE.md). Select `exercise = "atc"`, `"flight-sim"` or `"cyber-defense"` in the top-level station settings. Keep `mode = "demo"` for this launcher.

On Windows, double-click `launch-windows.cmd`. On Linux or macOS, run `./launch.sh`; Tk support may need a separate OS package such as `python3-tk` on Debian/Ubuntu. The launcher installs into `.venv` on first use and opens a desktop window. It does not require administrator rights.

The launcher checks the official GitHub `main` branch at startup and every five minutes while it is open. It also has a manual Check for updates button. When an update is available:

1. End the exercise and select Install update and run.
2. Confirm that the current training session can end.
3. The launcher stops its own Demo process, refuses a separately running server on the configured port, checks the checkout again, and applies only a fast-forward update to the checked commit.
4. It runs pip against `./src`, validates the local station configuration, and starts a fresh Demo session. Transmitter arming and exercise run state do not resume automatically.

Configuration, credentials, local scores and logs are ignored by Git and preserved. An update can change application behavior or database interpretation, so back up `config` and `var` before an event. The updater never resets, stashes, switches branches, or force-overwrites local work. Modified files, untracked source files, divergence, an unofficial origin, or a moving remote revision stop installation.

This is a source updater, not a packaged executable installer. It follows commits merged to `main`, not every feature branch or draft PR. It requires internet access and installs the Python dependencies declared by that revision. GitHub HTTPS and the configured repository origin establish the source; there is no additional signed release verification. A private fork needs separate authentication and is intentionally not accepted as this updater's source.

If dependency installation or validation fails, the launcher keeps the station stopped. Review the terminal error, repair connectivity or configuration, then run `python install/bootstrap.py --upgrade` and reopen the launcher. Source files may already be at the new revision. There is no automatic rollback or re-signing of integrity manifests. Test and Live deployments use the existing operator update and integrity review procedure.

Server output is in the local `var/launcher.log`. The web app has no update/install endpoint. Windows process shutdown and an actual update on the team's workstation still require the on-site acceptance check.
