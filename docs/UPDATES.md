# Install, update and launch

For x64 Windows 10 or 11, download [Install-Net-Control.cmd](../Install-Net-Control.cmd) using GitHub's **Download raw file** button and run it while online. Setup downloads SHA-256-verified copies of MinGit and Python with Tk, creates the local Python environment, and clones official `main`. It installs under `%LOCALAPPDATA%\NetControlATC` for the current user and adds **Net Control ATC CTF** to the Start menu. The first time you start the station, the launcher asks you to create an administrator password and defaults to ATC if you have no exercise selected.

For a manual install, install Python 3.11 or newer with Tk support and Git on PATH. Clone the official repository.

```sh
git clone https://github.com/test3457890/Net-Control-ATC-CTF.git
cd Net-Control-ATC-CTF
python install/bootstrap.py
```

An update never changes `config/challenges.yaml`, because you may have edited it. To take a corrected example, compare it with `config/challenges.example.yaml` and copy what you want.

Set operator and administrator password hashes as described in [Start Here](../START_HERE.md). Select `exercise = "atc"`, `"flight-sim"`, `"cyber-defense"`, `"cyber-resilience"`, or `""` for the communications challenge in the top-level station settings. The launcher can also change it under **Administrator maintenance** while the station is stopped. Keep `mode = "demo"` for this launcher.

On Windows, double-click `launch-windows.cmd` or run it from Command Prompt to retain the terminal output. The first launch creates `.venv` and starter configuration. For a noninteractive setup check, run `launch-windows.cmd --check-install`. On Linux or macOS, run `./launch.sh`; Tk support may need a separate OS package such as `python3-tk` on Debian/Ubuntu. The launcher does not require administrator rights.

In the desktop launcher, choose **Administrator maintenance** and enter your local Administrator password. The launcher checks the official GitHub `main` branch when maintenance opens. Use **Check for updates** to retry or refresh. Maintenance locks after five minutes, when you start or open the station, or when you choose **Lock maintenance**. The Demo station is available while GitHub is unreachable.

When an update is available, follow these steps.

1. End the exercise and select Install update and run.
2. Confirm that the current training session can end.
3. The launcher asks its own Demo child to shut down through the private process pipe and waits for it to exit. An occupied port or a running station from the same checkout blocks installation, even if that station uses another port.
4. It applies only a fast-forward update to the checked commit, installs dependencies from `./src`, and validates Demo configuration. The launcher reopens with the updated code and opens sign-in when the new station is ready. Sign in as Administrator to start the next exercise.

Configuration, credentials, local scores and logs are ignored by Git and preserved. An update can change application behavior or database interpretation, so back up `config` and `var` before an event. The updater never resets, stashes, switches branches, or force-overwrites local work. Modified files, untracked source files, divergence, an unofficial origin, or a moving remote revision stop installation.

Updates follow commits merged to official `main` and install the Python dependencies declared by that revision. GitHub and the package index must be reachable for updates. GitHub HTTPS and the configured repository origin establish the application source. The private Git and Python versions are pinned in the setup file.

If dependency installation or validation fails, the launcher keeps the station stopped and records a local repair marker. The marker survives closing the launcher. Review the terminal error, fix connectivity or the configuration, reopen the launcher if necessary, and choose **Repair installation**. Repair installs dependencies and validates the checked-out code without fetching another revision. After repair succeeds, choose **Start station**. Startup failures after validation appear in `var/launcher.log`; correct the problem and retry. If the new revision itself is what will not install, **Install update and run** is available during a repair as soon as a newer revision is published. Source files may already be at the new revision. Test and Live deployments require the separate operator update and integrity procedure.

Server output is in the local `var/launcher.log`. The web app has no update/install endpoint. The Windows CI job exercises the batch setup check, child process shutdown and restart, and an isolated source update. The team's Windows desktop still needs its own visible-launcher and network acceptance check.
