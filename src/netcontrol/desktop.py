"""Local supervisor for an unarmed Demo station."""
from __future__ import annotations

from http.client import HTTPConnection, HTTPException
import argparse
import json
import os
import queue
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from pathlib import Path

from . import auth, config, updates

ROOT = Path(__file__).resolve().parents[2]
CONFIG = Path("config/station.toml")
POLL_MS = 200
CHECK_MS = 300_000


def demo_config(root):
    cfg = config.load(root / CONFIG)
    if cfg.mode != "demo":
        raise updates.UpdateError("Select Demo mode before using the desktop launcher.")
    return cfg


def set_demo_password(root, password):
    import tomlkit

    path = root / CONFIG
    with updates.exclusive(updates.station_lock(root)):
        if demo_config(root).admin.admin_password_hash:
            raise updates.UpdateError("An administrator password is already configured.")
        document = tomlkit.parse(path.read_text(encoding="utf-8"))
        if not document.get("exercise"):
            document["exercise"] = "atc"
        if "admin" not in document:
            document["admin"] = tomlkit.table()
        document["admin"]["admin_password_hash"] = auth.hash_password(password)
        data = tomlkit.dumps(document)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as output:
            temporary = Path(output.name)
            try:
                output.write(data)
                output.close()
                temporary.replace(path)
            finally:
                temporary.unlink(missing_ok=True)


class StationProcess:
    def __init__(self, root, python=sys.executable):
        self.root = root
        self.python = python
        self.child = None
        self.host = ""
        self.port = 0
        self.identity = ""

    @staticmethod
    def host_for(cfg):
        return {"0.0.0.0": "127.0.0.1", "::": "::1"}.get(cfg.server.host, cfg.server.host)

    @classmethod
    def port_open(cls, cfg):
        try:
            with socket.create_connection((cls.host_for(cfg), cfg.server.port), timeout=0.2):
                return True
        except OSError:
            return False

    @property
    def running(self):
        return self.child is not None and self.child.poll() is None

    @property
    def admin_url(self):
        host = f"[{self.host}]" if ":" in self.host else self.host
        return f"http://{host}:{self.port}/admin"

    @property
    def sign_in_url(self):
        return self.admin_url.removesuffix("/admin") + "/sign-in"

    def start(self):
        if self.running:
            raise updates.UpdateError("The launcher already owns a station.")
        if updates.recovery_marker(self.root).exists():
            raise updates.UpdateError("Repair the installation before starting.")
        cfg = demo_config(self.root)
        if self.port_open(cfg):
            raise updates.UpdateError("Another process is using the configured port. Stop it before starting the station.")
        self.host, self.port = self.host_for(cfg), cfg.server.port
        self.identity = secrets.token_hex(16)
        log = self.root / "var" / "launcher.log"
        log.parent.mkdir(exist_ok=True)
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
        with log.open("a", encoding="utf-8") as output:
            self.child = subprocess.Popen(
                [self.python, "-m", "netcontrol", "serve", "--desktop-demo",
                 "--config", str(self.root / CONFIG)],
                cwd=self.root, env=dict(os.environ, NETCONTROL_DESKTOP_INSTANCE=self.identity),
                stdin=subprocess.PIPE, text=True,
                stdout=output, stderr=subprocess.STDOUT, creationflags=flags,
            )

    def ready(self):
        if not self.running:
            return False
        connection = HTTPConnection(self.host, self.port, timeout=0.25)
        try:
            connection.request("GET", "/healthz")
            response = connection.getresponse()
            if response.status != 200:
                return False
            state = json.loads(response.read(4096))
            return isinstance(state, dict) and state.get("ok") is True and state.get("desktop_instance") == self.identity
        except (HTTPException, OSError, ValueError):
            return False
        finally:
            connection.close()

    def stop(self):
        if self.running:
            try:
                self.child.stdin.write("stop\n")
                self.child.stdin.flush()
                self.child.wait(timeout=12)
            except (OSError, subprocess.TimeoutExpired) as exc:
                if self.running:
                    raise updates.UpdateError("The station is still running. Close it before updating.") from exc
        if self.child is not None:
            self.child.stdin.close()
            self.child = None


class Launcher:
    def __init__(self, window):
        import tkinter as tk
        from tkinter import ttk

        self.window = window
        self.station = StationProcess(ROOT)
        self.revision = None
        self.messages = queue.Queue()
        self.busy = False
        self.checking = False
        self.restart = None
        self.start_deadline = None
        window.title("Net Control | Workstation launcher")
        window.geometry("680x550")
        window.minsize(620, 520)
        window.configure(bg="#10161c")
        style = ttk.Style(window)
        style.theme_use("clam")
        style.configure("TFrame", background="#10161c")
        style.configure("TLabel", background="#10161c", foreground="#dce6ec", font=("Segoe UI", 11))
        style.configure("TButton", font=("Segoe UI", 10), padding=9)
        frame = ttk.Frame(window, padding=24)
        frame.pack(fill="both", expand=True)
        assets = Path(__file__).resolve().parent / "server" / "static"
        original = tk.PhotoImage(file=assets / "flight-sim-cyber-team.png")
        self.logo = original.subsample(13)
        window.iconphoto(True, self.logo)
        if sys.platform == "win32":
            window.iconbitmap(str(assets / "favicon.ico"))
        ttk.Label(frame, text="  NET CONTROL / ATC CTF", image=self.logo, compound="left",
                  font=("Segoe UI", 19)).pack(anchor="w")
        self.status = tk.StringVar(value="Checking GitHub main for updates…")
        ttk.Label(frame, textvariable=self.status, wraplength=550).pack(anchor="w", pady=10)
        self.run_status = tk.StringVar(value="Station stopped")
        ttk.Label(frame, textvariable=self.run_status, foreground="#ffc964", wraplength=550).pack(anchor="w", pady=10)
        self.check_button = ttk.Button(frame, text="Check for updates", command=self.check)
        self.update_button = ttk.Button(frame, text="Install update and run", command=self.install)
        self.repair_button = ttk.Button(frame, text="Repair installation", command=self.repair)
        self.start_button = ttk.Button(frame, text="Start station / open sign-in", command=self.start)
        self.stop_button = ttk.Button(frame, text="Stop station", command=self.stop)
        for button in (self.check_button, self.update_button, self.repair_button, self.start_button, self.stop_button):
            button.pack(anchor="w", pady=3)
        ttk.Label(frame, text="Create your local administrator password when you first start the Demo station.",
                  wraplength=550).pack(anchor="w", pady=12)
        window.protocol("WM_DELETE_WINDOW", self.close)
        window.after(POLL_MS, self.poll)
        window.after(CHECK_MS, self.periodic)
        self.check()

    def refresh_buttons(self):
        pending = updates.recovery_marker(ROOT).exists()
        self.check_button.configure(state="disabled" if self.busy or self.checking else "normal")
        actions = (
            (self.update_button, bool(self.revision and self.revision.available and not pending)),
            (self.repair_button, pending),
            (self.start_button, not pending and self.start_deadline is None),
            (self.stop_button, self.station.running),
        )
        for button, enabled in actions:
            button.configure(state="normal" if enabled and not self.busy else "disabled")

    def worker(self, task):
        if self.busy:
            return
        self.busy = True
        self.refresh_buttons()

        def run():
            try:
                self.messages.put(("ok", task()))
            except Exception as exc:
                self.messages.put(("error", str(exc)))

        threading.Thread(target=run, daemon=True).start()

    def check(self):
        if self.busy or self.checking:
            return
        self.checking = True
        self.revision = None
        self.status.set("Checking GitHub main…")
        self.refresh_buttons()

        def run():
            try:
                self.messages.put(("checked", updates.check(ROOT)))
            except updates.UpdateError as exc:
                self.messages.put(("check-error", str(exc)))

        threading.Thread(target=run, daemon=True).start()

    def periodic(self):
        self.check()
        self.window.after(CHECK_MS, self.periodic)

    def install(self):
        from tkinter import messagebox
        revision = self.revision
        if self.busy or not revision or not revision.available or updates.recovery_marker(ROOT).exists():
            return
        if not messagebox.askokcancel("Install update", "End the training session, install the checked revision, and start a fresh Demo station?"):
            return
        self.status.set("Installing the checked update…")
        self.worker(lambda: self.prepare(revision))

    def repair(self):
        if not self.busy and updates.recovery_marker(ROOT).exists():
            self.status.set("Repairing dependencies and validating Demo configuration…")
            self.worker(self.prepare)

    def prepare(self, revision=None):
        cfg = demo_config(ROOT)
        self.station.stop()
        if self.station.port_open(cfg):
            raise updates.UpdateError("A separately started process is using the configured port. Stop it first.")
        updates.prepare(ROOT, sys.executable, revision)
        return ("installed" if revision else "repaired", None)

    def start(self):
        from tkinter import messagebox, simpledialog
        if self.busy:
            return
        if self.station.running:
            if self.station.ready():
                webbrowser.open(self.station.sign_in_url)
            return
        try:
            if not demo_config(ROOT).admin.admin_password_hash:
                password = simpledialog.askstring(
                    "First-run setup", "Create a local administrator password (at least 8 characters).",
                    show="*", parent=self.window,
                )
                if password is None:
                    return
                if len(password) < 8:
                    raise ValueError("Use at least 8 characters for the administrator password.")
                confirmation = simpledialog.askstring(
                    "Confirm password", "Enter your administrator password again.",
                    show="*", parent=self.window,
                )
                if confirmation is None:
                    return
                if confirmation != password:
                    raise ValueError("The passwords did not match.")
                set_demo_password(ROOT, password)
            self.station.start()
            self.start_deadline = time.monotonic() + 30
            self.run_status.set("Starting Demo station…")
            self.refresh_buttons()
        except (OSError, ValueError, RuntimeError, config.ConfigError) as exc:
            self.run_status.set("Station stopped.")
            messagebox.showerror("Cannot start station", str(exc))

    def stop(self, close=False):
        if not self.busy:
            if not self.station.running and close:
                self.window.destroy()
                return
            self.run_status.set("Stopping station…")

            def task():
                self.station.stop()
                return ("closed" if close else "stopped", None)

            self.worker(task)

    def poll(self):
        try:
            kind, result = self.messages.get_nowait()
        except queue.Empty:
            pass
        else:
            if kind in ("checked", "check-error"):
                self.checking = False
                if kind == "checked":
                    self.revision = result
                    self.status.set(("Update available: " if result.available else "Up to date: ") + result.latest[:7])
                else:
                    self.status.set(result)
            elif kind == "error":
                self.busy = False
                self.revision = None
                self.status.set(result)
                if not self.station.running:
                    self.start_deadline = None
                    self.run_status.set("Station stopped. Check var/launcher.log if startup failed.")
            else:
                self.busy = False
                action, _ = result
                if action == "closed":
                    self.window.destroy()
                    return
                if action == "installed":
                    self.restart = "--start"
                    self.window.destroy()
                    return
                elif action == "repaired":
                    self.restart = "--repaired"
                    self.window.destroy()
                    return
                else:
                    self.start_deadline = None
                    self.run_status.set("Station stopped.")
        if not self.busy and self.station.child is not None:
            if not self.station.running:
                self.start_deadline = None
                self.station.stop()
                self.run_status.set("Station exited. See var/launcher.log for details.")
            elif self.start_deadline and self.station.ready():
                self.start_deadline = None
                self.run_status.set("Demo station running.")
                webbrowser.open(self.station.sign_in_url)
            elif self.start_deadline and time.monotonic() > self.start_deadline:
                self.start_deadline = None
                self.status.set("Startup could not be verified. See var/launcher.log.")
                self.stop()
        self.refresh_buttons()
        self.window.after(POLL_MS, self.poll)

    def close(self):
        self.stop(close=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-install", action="store_true", help="validate dependencies and Demo configuration without opening the window")
    parser.add_argument("--start", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--repaired", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    try:
        import tkinter as tk

        if args.check_install:
            import flask
            import tomlkit
            import yaml
            tk.Tcl()
            demo_config(ROOT)
            print(f"Launcher dependencies available (Tk {tk.TkVersion:g}); Demo configuration loads.")
            return 0
        with updates.exclusive(ROOT / "var" / "launcher.lock"):
            root = tk.Tk()
            launcher = Launcher(root)
            if args.start:
                root.after_idle(launcher.start)
            if args.repaired:
                launcher.run_status.set("Installation repaired. Select Start station when ready.")
            root.mainloop()
        if launcher.restart:
            # Reload all application modules from the prepared checkout after releasing the launcher lock.
            command = [sys.executable, "-m", "netcontrol.desktop", launcher.restart]
            if sys.platform == "win32":
                subprocess.Popen(command, cwd=ROOT, creationflags=subprocess.CREATE_NEW_CONSOLE)
            else:
                os.execv(sys.executable, command)
    except (ImportError, OSError, ValueError, RuntimeError, config.ConfigError) as exc:
        print(f"Cannot open the workstation launcher: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
