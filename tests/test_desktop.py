import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import venv
from pathlib import Path
from urllib.parse import urlencode

import pytest

from netcontrol import auth, desktop, updates
from netcontrol.desktop import CHECK_MS, Launcher, StationProcess


def wait_ready(station):
    for _ in range(150):
        if station.ready():
            return
        if not station.running:
            break
        time.sleep(0.1)
    pytest.fail((station.root / "var/launcher.log").read_text(encoding="utf-8"))


def request(station, method, path, body=None, *, cookie="", form=False):
    connection = http.client.HTTPConnection(station.host, station.port, timeout=3)
    headers = {"Accept": "application/json", "Origin": f"http://127.0.0.1:{station.port}"}
    if cookie:
        headers["Cookie"] = cookie
    if body is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
        body = urlencode(body) if form else json.dumps(body)
    try:
        connection.request(method, path, body, headers)
        response = connection.getresponse()
        return response.status, response.getheader("Set-Cookie"), response.read()
    finally:
        connection.close()


@pytest.fixture
def demo_checkout(tmp_path, monkeypatch):
    checkout = tmp_path / "disposable checkout"
    root = Path(__file__).resolve().parents[1]
    shutil.copytree(root / "src", checkout / "src")
    shutil.copyfile(root / "launch-windows.cmd", checkout / "launch-windows.cmd")
    monkeypatch.setenv("PYTHONPATH", str(checkout / "src"))
    folder = checkout / "config"
    folder.mkdir()
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    password = "disposable-demo-password"
    cfg = folder / "station.toml"
    cfg.write_text(
        'mode = "demo"\nexercise = "atc"\ndata_dir = "../var"\n'
        f'[server]\nport = {port}\n'
        f'[admin]\nadmin_password_hash = "{auth.hash_password(password)}"\n'
        '[audio]\noutput_backend = "null"\n[speech]\ntts_backend = "tone"\n',
        encoding="utf-8",
    )
    return checkout, cfg, password


def test_managed_demo_restart_preserves_local_records(demo_checkout):
    checkout, cfg, password = demo_checkout
    original_config = cfg.read_bytes()
    station = StationProcess(checkout)
    try:
        station.start()
        wait_ready(station)
        # Managed child owns the repository's process lock, regardless of port.
        with pytest.raises(updates.UpdateError, match="Another local process"):
            updates.prepare(checkout, sys.executable)
        with pytest.raises(updates.UpdateError, match="configured port"):
            StationProcess(checkout).start()

        status, cookie, _ = request(station, "POST", "/login",
                                    {"role": "admin", "password": password}, form=True)
        assert status == 302
        assert cookie
        cookie = cookie.split(";", 1)[0]
        status, _, payload = request(station, "POST", "/api/scenario", {"action": "start"}, cookie=cookie)
        assert status == 200
        run_id = json.loads(payload)["run_id"]
        status, _, payload = request(station, "POST", "/submit", {
            "team": "Demo Crew", "run_id": run_id, "challenge": "atc-similar-callsigns", "answer": "N172SP",
        }, form=True)
        assert status == 200 and json.loads(payload)["status"] == "correct"
        child = station.child
        station.stop()
        assert child.returncode == 0
        data = checkout / "var" / "atc"
        assert (data / "session.key").exists()
        credentials = (data / "session.key").read_bytes()
        log = (checkout / "var" / "launcher.log").read_bytes()

        station.start()
        wait_ready(station)
        assert json.loads(request(station, "GET", "/api/scenario")[2])["status"] == "ready"
        assert not json.loads(request(station, "GET", "/api/board?team=Demo%20Crew")[2])["standings"]
        assert cfg.read_bytes() == original_config
        assert (data / "session.key").read_bytes() == credentials
        assert (checkout / "var" / "launcher.log").read_bytes().startswith(log)
        from netcontrol.ctf.store import Store
        records = Store(data / "netcontrol.sqlite3")
        try:
            assert any(row["team"] == f"@{run_id}/Demo Crew" for row in records.solves())
        finally:
            records.close()
    finally:
        station.stop()


@pytest.mark.skipif(os.environ.get("NETCONTROL_TK_TEST") != "1",
                    reason="Requires a native or virtual desktop display")
def test_tk_launcher_starts_stops_and_closes_demo(demo_checkout, monkeypatch):
    import tkinter as tk
    from tkinter import messagebox, simpledialog

    checkout, _, password = demo_checkout
    responses = iter(["incorrect-maintenance-password", password])
    monkeypatch.setattr(simpledialog, "askstring", lambda *args, **kwargs: next(responses))
    warnings = []
    monkeypatch.setattr(messagebox, "showerror", lambda *args, **kwargs: warnings.append(args[0]))
    current = "a" * 40
    latest = "b" * 40
    revisions = iter([updates.Revision(current, current), updates.Revision(current, latest)])
    opened_urls = []
    monkeypatch.setattr(desktop, "ROOT", checkout)
    monkeypatch.setattr(updates, "check", lambda root: next(revisions))
    monkeypatch.setattr(desktop.webbrowser, "open", opened_urls.append)

    window = tk.Tk()
    launcher = None

    def wait_for(condition):
        deadline = time.monotonic() + 35
        while time.monotonic() < deadline:
            if condition():
                return
            window.update()
            time.sleep(0.02)
        pytest.fail(f"Launcher status: {launcher.status.get()} / {launcher.run_status.get()}")

    try:
        launcher = Launcher(window)
        wait_for(window.winfo_viewable)
        assert not launcher.update_card.winfo_viewable()
        assert launcher.check_button.instate(["disabled"])
        launcher.maintenance_button.invoke()
        assert warnings == ["Administrator maintenance"]
        assert not launcher.update_card.winfo_viewable()
        launcher.maintenance_button.invoke()
        wait_for(lambda: not launcher.checking and launcher.update_card.winfo_viewable())
        assert launcher.status.get() == "Up to date: " + current[:7]
        assert launcher.update_button.instate(["disabled"])
        assert launcher.stop_button.instate(["disabled"])
        assert launcher.start_button.winfo_viewable()

        scale = launcher.layout_scale
        for width, stacked in ((500, True), (1100, False)):
            window.geometry(f"{round(width * scale)}x{round(540 * scale)}")
            window.update()
            station = launcher.station_card
            github = launcher.update_card
            if stacked:
                assert github.winfo_y() >= station.winfo_y() + station.winfo_height()
            else:
                assert github.winfo_x() >= station.winfo_x() + station.winfo_width()
            assert github.winfo_rootx() + github.winfo_width() <= window.winfo_rootx() + window.winfo_width()
            wait_for(lambda: launcher.repair_button.winfo_rooty() + launcher.repair_button.winfo_height() <= (
                window.winfo_rooty() + window.winfo_height()
            ))

        for exercise, title in (("cyber-defense", "Cyber Defense"), ("atc", "ATC")):
            launcher.exercise_choice.set(title)
            launcher.exercise_button.invoke()
            assert desktop.demo_config(checkout).exercise == exercise
            assert launcher.exercise_label.cget("text") == "Exercise: " + title

        launcher.check_button.invoke()
        wait_for(lambda: launcher.update_button.instate(["!disabled"]))
        assert launcher.status.get() == "Update available: " + latest[:7]

        launcher.start_button.invoke()
        wait_for(lambda: len(opened_urls) == 1)
        assert not launcher.update_card.winfo_viewable()
        assert opened_urls == [launcher.station.sign_in_url]
        assert launcher.run_status.get() == "Demo station running."
        assert request(launcher.station, "GET", "/admin")[0] == 302
        status, cookie, _ = request(launcher.station, "POST", "/login",
                                    {"role": "admin", "password": password}, form=True)
        assert status == 302 and cookie
        assert request(launcher.station, "GET", "/admin", cookie=cookie.split(";", 1)[0])[0] == 200
        assert json.loads(request(launcher.station, "GET", "/api/scenario")[2])["status"] == "ready"

        assert launcher.exercise_button.instate(["disabled"])
        stopped_child = launcher.station.child
        launcher.stop_button.invoke()
        wait_for(lambda: launcher.station.child is None and not launcher.busy)
        assert stopped_child.returncode == 0
        assert launcher.stop_button.instate(["disabled"])

        launcher.start_button.invoke()
        wait_for(lambda: len(opened_urls) == 2)
        closed_child = launcher.station.child
        # Dispatch the same callback the window manager uses for its Close control.
        window.tk.call(window.protocol("WM_DELETE_WINDOW"))
        def window_closed():
            try:
                return not window.winfo_exists()
            except tk.TclError:
                return True

        wait_for(window_closed)
        assert launcher.station.child is None
        assert closed_child.returncode == 0
    finally:
        if launcher is not None:
            launcher.station.stop()
        try:
            window.destroy()
        except tk.TclError:
            pass


@pytest.mark.parametrize("failed_phase", ["pip", "netcontrol"])
def test_repair_marker_survives_failed_preparation(monkeypatch, tmp_path, failed_phase):
    def fail_given_phase(args, **kwargs):
        if args[2] == failed_phase:
            raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(updates.subprocess, "run", fail_given_phase)
    with pytest.raises(updates.UpdateError, match="Repair installation"):
        updates.prepare(tmp_path, sys.executable)
    assert updates.recovery_marker(tmp_path).exists()
    with pytest.raises(updates.UpdateError, match="Repair the installation"):
        StationProcess(tmp_path).start()
    monkeypatch.setattr(updates.subprocess, "run", lambda *args, **kwargs: None)
    updates.prepare(tmp_path, sys.executable)
    assert not updates.recovery_marker(tmp_path).exists()


def test_startup_checks_the_identity_of_the_managed_child(monkeypatch, tmp_path):
    station = StationProcess(tmp_path)
    station.identity = "expected identity"
    station.child = type("Child", (), {"poll": lambda self: None})()

    class ForeignServer:
        status = 200

        def __init__(self, *args, **kwargs):
            pass

        def request(self, method, path):
            assert (method, path) == ("GET", "/healthz")

        def getresponse(self):
            return self

        def read(self, _):
            return b'{"ok": true, "desktop_instance": "independent process"}'

        def close(self):
            pass

    monkeypatch.setattr("netcontrol.desktop.HTTPConnection", ForeignServer)
    assert not station.ready()


def test_manual_and_periodic_checks_leave_station_controls_available(monkeypatch):
    revision = updates.Revision("a" * 40, "b" * 40)
    workers = []
    timers = []
    launcher = Launcher.__new__(Launcher)
    launcher.busy = False
    launcher.checking = False
    launcher.maintenance_open = False
    launcher.messages = desktop.queue.Queue()
    launcher.status = type("Status", (), {"set": lambda self, value: None})()
    launcher.window = type(
        "Window", (), {"after": lambda self, delay, action: timers.append((delay, action))}
    )()
    launcher.refresh_buttons = lambda: None
    class DeferredThread:
        def __init__(self, target, daemon):
            self.target = target

        def start(self):
            workers.append(self.target)

    monkeypatch.setattr(desktop.threading, "Thread", DeferredThread)
    monkeypatch.setattr(updates, "check", lambda root: revision)
    launcher.check()
    assert not workers
    launcher.maintenance_open = True
    launcher.check()
    launcher.periodic()
    assert launcher.checking and not launcher.busy
    assert len(workers) == 1
    workers[0]()
    assert launcher.messages.get_nowait() == ("checked", revision)
    launcher.checking = False
    launcher.periodic()
    launcher.busy = True
    launcher.periodic()
    assert len(workers) == 2
    assert timers == [(CHECK_MS, launcher.periodic)] * 3


@pytest.mark.parametrize("exercise", [None, "flight-sim"])
def test_first_run_sets_demo_password_and_preserves_local_settings(tmp_path, exercise):
    path = tmp_path / desktop.CONFIG
    path.parent.mkdir()
    exercise_setting = f'exercise = "{exercise}"\n' if exercise else ""
    path.write_text(
        '# Local settings\nmode = "demo"\n' + exercise_setting +
        '[server]\nport = 8765\n[admin]\noperator_password_hash = ""\n',
        encoding="utf-8",
    )
    password = "first workstation password"
    desktop.set_demo_password(tmp_path, password)
    cfg = desktop.demo_config(tmp_path)
    assert cfg.exercise == (exercise or "atc")
    assert cfg.server.port == 8765
    assert auth.verify_password(password, cfg.admin.admin_password_hash)
    contents = path.read_text(encoding="utf-8")
    assert contents.startswith("# Local settings\n")
    assert password not in contents
    with pytest.raises(updates.UpdateError, match="already configured"):
        desktop.set_demo_password(tmp_path, "do not replace")
    assert path.read_text(encoding="utf-8") == contents


@pytest.mark.skipif(sys.platform != "win32" or os.environ.get("NETCONTROL_INSTALL_TEST") != "1",
                    reason="Requires Windows and downloads the private setup runtimes")
def test_windows_setup_installs_and_reopens_without_tools_on_path(tmp_path):
    root = Path(__file__).resolve().parents[1]
    fixture = tmp_path / "setup source"
    revision = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
    subprocess.run(["git", "clone", "--no-checkout", "--no-hardlinks", str(root), str(fixture)], check=True)
    subprocess.run(["git", "-C", str(fixture), "checkout", "-B", "main", revision], check=True)

    install = tmp_path / "setup install"
    system = Path(os.environ["SystemRoot"])
    cmd = system / "System32/cmd.exe"
    env = dict(os.environ, PATH=os.pathsep.join([str(cmd.parent), str(system)]),
               NETCONTROL_INSTALL_ROOT=str(install))
    # Point the installer's official clone URL at the exact revision under test.
    rewritten = dict(env, GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0=f"url.{fixture}.insteadOf",
                     GIT_CONFIG_VALUE_0=f"https://github.com/{updates.REPOSITORY}.git")
    command = [str(cmd), "/d", "/c", "Install-Net-Control.cmd", "--check-install"]
    subprocess.run(command, cwd=root, env=rewritten, check=True, timeout=600)
    workstation = install / "workstation"
    cfg = workstation / desktop.CONFIG
    with cfg.open("a", encoding="utf-8") as file:
        file.write("\n# Keep this on reinstall\n")
    before = cfg.read_bytes()
    subprocess.run(command, cwd=root, env=env, check=True, timeout=90)
    assert cfg.read_bytes() == before

    # The installed launcher also finds its own Git outside the setup process.
    python = workstation / ".venv/Scripts/python.exe"
    bundled = (
        "import sys; from pathlib import Path; from netcontrol import updates; "
        "print(updates.git(Path.cwd(), 'rev-parse', 'HEAD')); print(sys.base_prefix)"
    )
    sha, base_python = subprocess.check_output(
        [str(python), "-c", bundled], cwd=workstation, env=env, text=True, timeout=30,
    ).splitlines()
    assert sha == revision
    assert Path(base_python) == install / "runtime/python"


@pytest.mark.skipif(os.environ.get("NETCONTROL_INSTALL_TEST") != "1",
                    reason="This disposable checkout test installs Python packages")
def test_actual_source_update_installs_and_validates(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    remote, checkout = tmp_path / "fixture-main", tmp_path / "workstation"

    def git(folder, *args):
        return subprocess.check_output(["git", *map(str, args)], cwd=folder, text=True).strip()

    git(tmp_path, "init", "-b", "main", remote)
    git(remote, "config", "user.name", "Demo Reviewer")
    git(remote, "config", "user.email", "demo@example.invalid")
    shutil.copytree(root / "src", remote / "src",
                    ignore=shutil.ignore_patterns("__pycache__", "*.egg-info", "integrity.json"))
    shutil.copyfile(root / ".gitignore", remote / ".gitignore")
    git(remote, "add", ".")
    git(remote, "commit", "-m", "Start fixture")
    git(tmp_path, "clone", remote, checkout)
    (checkout / "config").mkdir()
    config_path = checkout / "config" / "station.toml"
    config_path.write_text('mode = "demo"\nexercise = "atc"\n', encoding="utf-8")
    (checkout / "var").mkdir()
    history = checkout / "var" / "launcher.log"
    history.write_text("Previous Demo log\n", encoding="utf-8")
    (remote / "version.txt").write_text("Next fixture version\n", encoding="utf-8")
    git(remote, "add", "version.txt")
    git(remote, "commit", "-m", "Advance fixture main")
    environment = tmp_path / "isolated-python"
    venv.EnvBuilder(with_pip=True).create(environment)
    python = environment / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    # Only the origin predicate is replaced; fetch, merge, pip and validate are real.
    monkeypatch.setattr(updates, "validate_checkout", lambda folder: None)
    revision = updates.check(checkout)
    assert revision.available
    updates.prepare(checkout, str(python), revision)
    assert git(checkout, "rev-parse", "HEAD") == revision.latest
    assert git(checkout, "status", "--porcelain") == ""
    assert config_path.read_text(encoding="utf-8") == 'mode = "demo"\nexercise = "atc"\n'
    assert history.read_text(encoding="utf-8") == "Previous Demo log\n"
    assert not updates.recovery_marker(checkout).exists()
