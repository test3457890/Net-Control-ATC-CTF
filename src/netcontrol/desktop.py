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

from . import audit, auth, config, updates

ROOT = Path(__file__).resolve().parents[2]
CONFIG = Path("config/station.toml")
POLL_MS = 200
CHECK_MS = 300_000

#: What the launcher offers, and the station file setting each one means. The
#: empty setting is the challenge file beside the station file.
EXERCISES = {
    "": "Communications challenge (self-paced)",
    "atc": "ATC",
    "flight-sim": "Flight Simulator",
    "cyber-defense": "Cyber Defense",
    "cyber-resilience": "Cyber Resilience",
}


def demo_config(root):
    cfg = config.load(root / CONFIG)
    if cfg.mode != "demo":
        raise updates.UpdateError("Select Demo mode before using the desktop launcher.")
    return cfg


def set_exercise(root, exercise):
    """Choose the exercise for the next start. The station has to be stopped."""
    import tomlkit

    if exercise not in EXERCISES:
        raise updates.UpdateError("Choose one of the listed exercises.")
    path = root / CONFIG
    with updates.exclusive(updates.station_lock(root)):
        demo_config(root)
        document = tomlkit.parse(path.read_text(encoding="utf-8"))
        document["exercise"] = exercise
        data = tomlkit.dumps(document)
        # Refuse a change the station could not start with, before saving it.
        checked = config.from_dict(tomlkit.parse(data).unwrap())
        if not exercise and not (path.parent / checked.challenges_file).is_file():
            raise updates.UpdateError(f"The challenge file was not found: {checked.challenges_file}")
        write_config(path, data)


def set_demo_password(root, password):
    import tomlkit

    path = root / CONFIG
    with updates.exclusive(updates.station_lock(root)):
        if demo_config(root).admin.admin_password_hash:
            raise updates.UpdateError("An administrator password is already configured.")
        document = tomlkit.parse(path.read_text(encoding="utf-8"))
        # An empty setting is a choice: it selects the communications challenge.
        if "exercise" not in document:
            document["exercise"] = "atc"
        if "admin" not in document:
            document["admin"] = tomlkit.table()
        document["admin"]["admin_password_hash"] = auth.hash_password(password)
        write_config(path, tomlkit.dumps(document))


def write_config(path, data):
    """Replace the station file in one step, so a failure leaves the old one."""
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
        self.activity = audit.Journal(ROOT / "var")
        default_report = window.report_callback_exception

        def record_callback_error(kind, value, traceback):
            self.activity.record("error", "launcher callback", outcome=kind.__name__)
            default_report(kind, value, traceback)

        window.report_callback_exception = record_callback_error
        self.activity.record("launcher", "opened")
        self.revision = None
        self.messages = queue.Queue()
        self.busy = False
        self.checking = False
        self.maintenance_open = False
        self.maintenance_deadline = 0.0
        self.maintenance_auth = auth.Authenticator()
        self.restart = None
        self.start_deadline = None
        window.title("Net Control | Workstation launcher")
        scale = max(1.0, window.winfo_fpixels("1i") / 96)
        self.layout_scale = scale
        window.geometry(f"{round(800 * scale)}x{round(540 * scale)}")
        window.minsize(round(420 * scale), round(475 * scale))
        window.configure(bg="#10161c")
        style = ttk.Style(window)
        style.theme_use("clam")
        style.configure("TFrame", background="#10161c")
        style.configure("TLabel", background="#10161c", foreground="#dce6ec", font=("Segoe UI", 11))
        style.configure("Card.TFrame", background="#192630")
        style.configure("Card.TLabel", background="#192630", foreground="#dce6ec", font=("Segoe UI", 11))
        style.configure("TButton", font=("Segoe UI", 10), padding=8, background="#273945", foreground="#e2ecf1")
        style.map("TButton", background=[("active", "#365264")], foreground=[("disabled", "#9aaeb9")])
        style.configure("Primary.TButton", background="#226078", foreground="#ffffff")
        window.columnconfigure(0, weight=1)
        window.rowconfigure(0, weight=1)
        self.content = ttk.Frame(window, padding=18)
        self.content.grid()
        self.content.columnconfigure(0, weight=1)
        assets = Path(__file__).resolve().parent / "server" / "static"
        logo_width = 192 if scale >= 1.4 else 160 if scale >= 1.15 else 128
        self.logo = tk.PhotoImage(file=assets / f"launcher-logo-{logo_width}.png")
        window.iconphoto(True, self.logo)
        if sys.platform == "win32":
            window.iconbitmap(str(assets / "netcontrol-app.ico"))
        header = ttk.Frame(self.content)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 15))
        ttk.Label(header, image=self.logo).pack(side="left", padx=(0, 12))
        self.title_label = ttk.Label(header, text="Net Control ATC CTF", font=("Segoe UI", 19, "bold"))
        self.title_label.pack(side="left")
        self.cards = ttk.Frame(self.content)
        self.cards.grid(row=1, column=0, sticky="ew")
        self.station_card = ttk.Frame(self.cards, style="Card.TFrame", padding=14)
        self.update_card = ttk.Frame(self.cards, style="Card.TFrame", padding=14)
        ttk.Label(self.station_card, text="Station", style="Card.TLabel",
                  font=("Segoe UI", 13, "bold")).pack(anchor="w")
        ttk.Label(self.update_card, text="GitHub updates", style="Card.TLabel",
                  font=("Segoe UI", 13, "bold")).pack(anchor="w")
        self.status = tk.StringVar(value="Checking GitHub main for updates…")
        self.update_status_label = ttk.Label(self.update_card, textvariable=self.status, style="Card.TLabel")
        self.update_status_label.pack(anchor="w", pady=(4, 10))
        self.run_status = tk.StringVar(value="Station stopped")
        self.station_status_label = ttk.Label(self.station_card, textvariable=self.run_status,
                                              style="Card.TLabel", foreground="#ffc964")
        self.station_status_label.pack(anchor="w", pady=(4, 10))
        self.check_button = ttk.Button(self.update_card, text="Check for updates", command=self.check)
        self.update_button = ttk.Button(self.update_card, text="Install update and run", command=self.install)
        self.repair_button = ttk.Button(self.update_card, text="Repair installation", command=self.repair)
        self.start_button = ttk.Button(self.station_card, text="Start station / open sign-in",
                                       style="Primary.TButton", command=self.start)
        self.stop_button = ttk.Button(self.station_card, text="Stop station", command=self.stop)
        self.maintenance_button = ttk.Button(
            self.station_card, text="Administrator maintenance", command=self.toggle_maintenance,
        )
        for button in (self.check_button, self.update_button, self.repair_button, self.start_button, self.stop_button):
            button.pack(fill="x", pady=3)
        self.maintenance_button.pack(fill="x", pady=(12, 3))
        self.exercise_label = ttk.Label(self.station_card, style="Card.TLabel")
        self.exercise_label.pack(anchor="w", before=self.start_button, pady=(0, 8))
        ttk.Label(self.update_card, text="Exercise", style="Card.TLabel",
                  font=("Segoe UI", 13, "bold")).pack(anchor="w", pady=(14, 4))
        self.exercise_choice = ttk.Combobox(self.update_card, state="readonly",
                                            values=list(EXERCISES.values()))
        self.exercise_choice.pack(fill="x", pady=3)
        self.exercise_button = ttk.Button(self.update_card, text="Use this exercise",
                                          command=self.change_exercise)
        self.exercise_button.pack(fill="x", pady=3)
        self.show_exercise()
        self.layout(round(800 * scale))
        if updates.recovery_marker(ROOT).exists():
            self.run_status.set("Installation needs Administrator maintenance.")
        self.refresh_buttons()
        window.bind("<Configure>", self.resize, add="+")
        window.protocol("WM_DELETE_WINDOW", self.close)
        window.after(POLL_MS, self.poll)
        window.after(CHECK_MS, self.periodic)

    def show_exercise(self):
        try:
            title = EXERCISES[demo_config(ROOT).exercise]
        except (OSError, ValueError, RuntimeError, config.ConfigError):
            self.exercise_label.configure(text="Exercise: check config/station.toml")
            return
        self.exercise_label.configure(text="Exercise: " + title)
        self.exercise_choice.set(title)

    def change_exercise(self):
        from tkinter import messagebox

        if not self.maintenance_open or self.busy or self.station.running:
            return
        title = self.exercise_choice.get()
        exercise = next((key for key, name in EXERCISES.items() if name == title), None)
        try:
            set_exercise(ROOT, exercise)
        except (OSError, ValueError, RuntimeError, config.ConfigError) as exc:
            messagebox.showerror("Exercise", str(exc), parent=self.window)
        else:
            self.activity.record("launcher", "exercise selected", subject=exercise or "communications")
            self.run_status.set(f"{title} selected. Select Start station when ready.")
        self.show_exercise()

    def resize(self, event):
        if event.widget is self.window:
            self.layout(event.width)

    def layout(self, width):
        scale = self.layout_scale
        wide = self.maintenance_open and width >= round(690 * scale)
        arrangement = (wide, self.maintenance_open)
        if getattr(self, "layout_arrangement", None) != arrangement:
            self.layout_arrangement = arrangement
            self.window.after(50, self.fit_height)
        panel_width = min(width - round(90 * scale), round((880 if self.maintenance_open else 520) * scale))
        self.title_label.configure(wraplength=max(round(145 * scale), panel_width - self.logo.width() - 24))
        left = (panel_width - round(12 * scale)) // 2 if wide else panel_width
        self.cards.columnconfigure(0, minsize=left)
        self.cards.columnconfigure(1, minsize=panel_width - left if wide else 0)
        self.station_card.grid(row=0, column=0, sticky="nsew", padx=(0, 12 if wide else 0))
        if self.maintenance_open:
            self.update_card.grid(row=0 if wide else 1, column=1 if wide else 0,
                                  sticky="nsew", pady=(0 if wide else 12, 0))
        else:
            self.update_card.grid_remove()
        for label in (self.update_status_label, self.station_status_label, self.exercise_label):
            label.configure(wraplength=left - round(40 * scale))

    def fit_height(self):
        scale = self.layout_scale
        minimum = min(self.content.winfo_reqheight() + round(12 * scale),
                      self.window.winfo_screenheight() - round(100 * scale))
        self.window.minsize(round(420 * scale), minimum)
        if self.window.winfo_ismapped() and self.window.winfo_height() < minimum:
            self.window.geometry(f"{self.window.winfo_width()}x{minimum}")

    def refresh_buttons(self):
        pending = updates.recovery_marker(ROOT).exists()
        self.check_button.configure(
            state="disabled" if self.busy or self.checking or not self.maintenance_open else "normal",
        )
        self.maintenance_button.configure(state="disabled" if self.busy else "normal")
        actions = (
            # Offered during a repair too: when the installed revision is the
            # thing that is broken, a newer one is the only way out.
            (self.update_button, bool(self.maintenance_open and self.revision and self.revision.available)),
            (self.repair_button, self.maintenance_open and pending),
            (self.exercise_button, self.maintenance_open and not self.station.running),
            (self.start_button, not pending and self.start_deadline is None),
            (self.stop_button, self.station.running),
        )
        for button, enabled in actions:
            button.configure(state="normal" if enabled and not self.busy else "disabled")

    def lock_maintenance(self):
        if self.maintenance_open:
            self.maintenance_open = False
            self.revision = None
            self.maintenance_button.configure(text="Administrator maintenance")
            self.layout(self.window.winfo_width())
            self.refresh_buttons()

    def create_initial_password(self):
        from tkinter import simpledialog

        password = simpledialog.askstring(
            "First-run setup", "Create a local administrator password (8–256 characters).",
            show="*", parent=self.window,
        )
        if password is None:
            return None
        if not 8 <= len(password) <= 256:
            raise ValueError("Use 8–256 characters for the administrator password.")
        confirmation = simpledialog.askstring(
            "Confirm password", "Enter your administrator password again.",
            show="*", parent=self.window,
        )
        if confirmation is None:
            return None
        if confirmation != password:
            raise ValueError("The passwords did not match.")
        set_demo_password(ROOT, password)
        return password

    def toggle_maintenance(self):
        from tkinter import messagebox, simpledialog

        if self.busy:
            return
        if self.maintenance_open:
            self.lock_maintenance()
            return
        try:
            cfg = demo_config(ROOT)
            if cfg.admin.admin_password_hash:
                password = simpledialog.askstring(
                    "Administrator maintenance", "Enter the local Administrator password.",
                    show="*", parent=self.window,
                )
            else:
                password = self.create_initial_password()
                if password is not None:
                    cfg = demo_config(ROOT)
        except (OSError, ValueError, RuntimeError, config.ConfigError) as exc:
            messagebox.showerror("Administrator maintenance", str(exc), parent=self.window)
            return
        if password is None:
            return
        self.maintenance_auth.admin_hash = cfg.admin.admin_password_hash
        result = self.maintenance_auth.confirm_admin(password[:256], "local launcher")
        self.activity.record("launcher", "maintenance authentication", outcome="allowed" if result.ok else "denied")
        if not result.ok:
            messagebox.showerror("Administrator maintenance", result.reason, parent=self.window)
            return
        self.maintenance_open = True
        self.maintenance_deadline = time.monotonic() + CHECK_MS / 1000
        self.maintenance_button.configure(text="Lock maintenance")
        self.layout(self.window.winfo_width())
        self.check()

    def worker(self, task):
        if self.busy:
            return
        self.busy = True
        self.refresh_buttons()

        def run():
            try:
                self.messages.put(("ok", task()))
            except Exception as exc:
                self.activity.record("error", "launcher operation", outcome=type(exc).__name__)
                self.messages.put(("error", str(exc)))

        threading.Thread(target=run, daemon=True).start()

    def check(self):
        if not self.maintenance_open or self.busy or self.checking:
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
        if not self.maintenance_open or self.busy or not revision or not revision.available:
            return
        if not messagebox.askokcancel("Install update", "End the training session, install the checked revision, and start a fresh Demo station?"):
            return
        self.status.set("Installing the checked update…")
        self.activity.record("launcher", "update requested", subject=revision.latest)
        self.worker(lambda: self.prepare(revision))

    def repair(self):
        if self.maintenance_open and not self.busy and updates.recovery_marker(ROOT).exists():
            self.activity.record("launcher", "repair requested")
            self.status.set("Repairing dependencies and validating Demo configuration…")
            self.worker(self.prepare)

    def prepare(self, revision=None):
        cfg = demo_config(ROOT)
        self.station.stop()
        if self.station.port_open(cfg):
            raise updates.UpdateError("A separately started process is using the configured port. Stop it first.")
        updates.prepare(ROOT, sys.executable, revision)
        self.activity.record("launcher", "update installed" if revision else "installation repaired",
                             subject=revision.latest if revision else "")
        return ("installed" if revision else "repaired", None)

    def start(self):
        from tkinter import messagebox
        if self.busy:
            return
        self.lock_maintenance()
        if self.station.running:
            if self.station.ready():
                webbrowser.open(self.station.sign_in_url)
            return
        try:
            if not demo_config(ROOT).admin.admin_password_hash and self.create_initial_password() is None:
                return
            self.station.start()
            self.start_deadline = time.monotonic() + 30
            self.run_status.set("Starting Demo station…")
            self.refresh_buttons()
        except (OSError, ValueError, RuntimeError, config.ConfigError) as exc:
            self.activity.record("error", "launcher could not start station", outcome=type(exc).__name__)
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
        if self.maintenance_open and not self.busy and time.monotonic() >= self.maintenance_deadline:
            self.lock_maintenance()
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
                    self.activity.record("error", "GitHub update check failed")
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
                self.activity.record("error", "station exited unexpectedly",
                                     outcome=f"exit {self.station.child.poll()}")
                self.start_deadline = None
                self.station.stop()
                self.run_status.set("Station exited. See var/launcher.log for details.")
            elif self.start_deadline and self.station.ready():
                self.activity.record("station", "ready")
                self.start_deadline = None
                self.run_status.set("Demo station running.")
                webbrowser.open(self.station.sign_in_url)
            elif self.start_deadline and time.monotonic() > self.start_deadline:
                self.activity.record("error", "station readiness timed out")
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
            launcher.activity.record("launcher", "closed", outcome="restart requested" if launcher.restart else "closed")
        if launcher.restart:
            # Reload all application modules from the prepared checkout after releasing the launcher lock.
            command = [sys.executable, "-m", "netcontrol.desktop", launcher.restart]
            if sys.platform == "win32":
                subprocess.Popen(command, cwd=ROOT, creationflags=subprocess.CREATE_NEW_CONSOLE)
            else:
                os.execv(sys.executable, command)
    except ModuleNotFoundError as exc:
        audit.Journal(ROOT / "var").record("error", "launcher startup failed", outcome=type(exc).__name__)
        if exc.name in ("tkinter", "_tkinter"):
            print("The launcher window needs Python with Tk. On Debian or Ubuntu: sudo apt install "
                  "python3-tk. On Windows, run Install-Net-Control.cmd. You can also run the station "
                  "without the window: python -m netcontrol serve --config config/station.toml",
                  file=sys.stderr)
        else:
            print(f"The installation is missing {exc.name}. Run install/bootstrap.py to repair it.",
                  file=sys.stderr)
        return 1
    except Exception as exc:
        audit.Journal(ROOT / "var").record("error", "launcher startup failed", outcome=type(exc).__name__)
        print(f"Cannot open the workstation launcher: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
