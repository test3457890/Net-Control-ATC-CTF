"""Local desktop supervisor. The training server cannot invoke the updater."""
from __future__ import annotations

import queue
import signal
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

from . import config, updates

ROOT = Path(__file__).resolve().parents[2]


class Launcher:
    def __init__(self, window):
        import tkinter as tk
        from tkinter import ttk
        self.window = window
        self.process = None
        self.log = None
        self.revision = None
        self.messages = queue.Queue()
        self.busy = False
        self.healthy = True
        self.start_deadline = None
        self.started_at = None
        window.title("Net Control | Workstation launcher")
        window.geometry("680x440")
        window.configure(bg="#10161c")
        style = ttk.Style(window)
        style.theme_use("clam")
        style.configure("TFrame", background="#10161c")
        style.configure("TLabel", background="#10161c", foreground="#dce6ec", font=("Segoe UI", 11))
        style.configure("TButton", font=("Segoe UI", 10), padding=9)
        frame = ttk.Frame(window, padding=24)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="NET CONTROL / ATC CTF", font=("Segoe UI", 19)).pack(anchor="w")
        ttk.Label(frame, text="Local training workstation", foreground="#8fe3b8").pack(anchor="w", pady=(4,20))
        self.status = tk.StringVar(value="Checking GitHub main for updates...")
        ttk.Label(frame, textvariable=self.status, wraplength=620).pack(anchor="w", pady=10)
        self.run_status = tk.StringVar(value="Station stopped")
        ttk.Label(frame, textvariable=self.run_status, foreground="#ffc964", wraplength=620).pack(anchor="w", pady=10)
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=12)
        self.check_button = ttk.Button(buttons, text="Check for updates", command=self.check)
        self.check_button.pack(side="left", padx=(0,8))
        self.update_button = ttk.Button(buttons, text="Install update and run", command=self.install, state="disabled")
        self.update_button.pack(side="left")
        self.start_button = ttk.Button(frame, text="Start station / open administration", command=self.start)
        self.start_button.pack(anchor="w", pady=6)
        ttk.Button(frame, text="Stop station", command=self.stop).pack(anchor="w", pady=6)
        ttk.Label(frame, text="Updates require a clean main checkout. Configuration and scores stay local.\nStop active exercises before installing. Python 3.11+ and Git are required.", wraplength=620).pack(anchor="w", pady=14)
        window.protocol("WM_DELETE_WINDOW", self.close)
        window.after(200, self.poll)
        window.after(300000, self.periodic)
        self.check()

    def worker(self, task):
        if self.busy:
            return
        self.busy = True
        self.check_button.configure(state="disabled")
        self.update_button.configure(state="disabled")
        self.start_button.configure(state="disabled")
        def run():
            try:
                self.messages.put(("ok", task()))
            except Exception as exc:
                self.messages.put(("error", str(exc)))
        threading.Thread(target=run, daemon=True).start()

    def check(self):
        self.status.set("Checking GitHub main...")
        self.worker(lambda: ("checked", updates.check(ROOT)))

    def periodic(self):
        if not self.busy:
            self.check()
        self.window.after(300000, self.periodic)

    def install(self):
        from tkinter import messagebox
        if self.busy or not self.revision or not self.revision.available:
            return
        try:
            cfg = config.load(ROOT / "config/station.toml")
        except Exception as exc:
            messagebox.showerror("Station configuration", str(exc))
            return
        if cfg.mode != "demo":
            messagebox.showerror("Station mode", "Stop the station and select Demo mode before using the desktop updater.")
            return
        if not messagebox.askokcancel("Install update", "End this training session, install the checked GitHub main revision, and start the station? Run state and transmitter arming will not resume."):
            return
        if not self.stop():
            return
        # Refuse an independently started server on the configured port.
        if self.port_open(cfg):
            messagebox.showerror("Station still running", "Close the separately started station before installing.")
            return
        self.status.set("Installing update and refreshing dependencies...")
        self.healthy = False
        revision = self.revision
        def task():
            updates.apply(ROOT, revision)
            subprocess.run([sys.executable, "-m", "pip", "install", "-e", str(ROOT / "src")],
                           cwd=ROOT, check=True, timeout=300)
            subprocess.run([sys.executable, "-m", "netcontrol", "validate", "--config",
                            str(ROOT / "config/station.toml")], cwd=ROOT, check=True, timeout=60)
            return ("installed", revision)
        self.worker(task)

    @staticmethod
    def port_open(cfg):
        host = "127.0.0.1" if cfg.server.host == "0.0.0.0" else cfg.server.host
        try:
            with socket.create_connection((host, cfg.server.port), timeout=.2):
                return True
        except OSError:
            return False

    def start(self):
        from tkinter import messagebox
        if self.busy or not self.healthy:
            return
        try:
            cfg = config.load(ROOT / "config/station.toml")
            if cfg.mode != "demo":
                raise RuntimeError("The desktop launcher supports Demo mode. Use the documented operator procedure for Test or Live mode.")
            if self.process is not None and self.process.poll() is None:
                if self.start_deadline is None:
                    webbrowser.open(self.url(cfg))
                return
            if self.port_open(cfg):
                raise RuntimeError("Another station is using the configured port. Stop it first.")
            (ROOT / "var").mkdir(exist_ok=True)
            self.log = (ROOT / "var/launcher.log").open("a", encoding="utf-8")
            kwargs = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if sys.platform == "win32" else {}
            self.process = subprocess.Popen([sys.executable, "-m", "netcontrol", "serve", "--config",
                                            str(ROOT / "config/station.toml")], cwd=ROOT,
                                           stdout=self.log, stderr=self.log, **kwargs)
            self.start_deadline = time.monotonic() + 20
            self.run_status.set("Starting Demo station...")
        except Exception as exc:
            messagebox.showerror("Cannot start station", str(exc))

    @staticmethod
    def url(cfg):
        host = "127.0.0.1" if cfg.server.host == "0.0.0.0" else cfg.server.host
        return f"http://{host}:{cfg.server.port}/admin"

    def stop(self):
        if self.busy:
            return False
        if self.process is not None and self.process.poll() is None:
            try:
                if sys.platform == "win32":
                    self.process.send_signal(signal.CTRL_BREAK_EVENT)
                else:
                    self.process.send_signal(signal.SIGINT)
                self.process.wait(timeout=12)
            except (OSError, subprocess.TimeoutExpired):
                self.run_status.set("Station did not stop. Close it manually before updating.")
                return False
        self.process = None
        self.start_deadline = None
        if self.log:
            self.log.close()
            self.log = None
        self.run_status.set("Station stopped")
        return True

    def poll(self):
        try:
            kind, result = self.messages.get_nowait()
            self.busy = False
            self.check_button.configure(state="normal")
            if kind == "error":
                self.status.set("Operation failed: " + result + (" Re-run install/bootstrap.py --upgrade before starting." if not self.healthy else ""))
                self.revision = None
            else:
                action, revision = result
                self.revision = revision
                if action == "installed":
                    self.healthy = True
                    self.revision = updates.Revision(revision.latest, revision.latest)
                    self.status.set("Installed " + revision.latest[:7] + ". Starting a fresh Demo session.")
                    self.start()
                else:
                    self.status.set(("Update available: " if revision.available else "Up to date: ") + revision.latest[:7])
            self.start_button.configure(state="normal" if self.healthy else "disabled")
            self.update_button.configure(state="normal" if self.revision and self.revision.available else "disabled")
        except queue.Empty:
            pass
        if self.process is not None:
            if self.process.poll() is not None:
                self.run_status.set("Station exited. See var/launcher.log for details.")
                self.process = None
                self.start_deadline = None
                if self.log:
                    self.log.close()
                    self.log = None
            elif self.start_deadline:
                cfg = config.load(ROOT / "config/station.toml")
                if self.port_open(cfg):
                    self.start_deadline = None
                    self.run_status.set("Demo station running. Updates will end the current run.")
                    webbrowser.open(self.url(cfg))
                elif time.monotonic() > self.start_deadline:
                    self.start_deadline = None
                    self.run_status.set("Startup timed out. See var/launcher.log.")
        self.window.after(200, self.poll)

    def close(self):
        if self.stop():
            self.window.destroy()


def main():
    import tkinter as tk
    root = tk.Tk()
    Launcher(root)
    root.mainloop()


if __name__ == "__main__":
    main()
