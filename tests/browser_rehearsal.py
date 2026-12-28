"""Drive the communications challenge in a real browser, three times over.

Starts a disposable Demo station and works through it as an Administrator and a
crew would, using only what the pages offer. No hardware, and no data outside a
temporary directory. Needs Playwright with Chromium, or CHROMIUM_PATH.

    python tests/browser_rehearsal.py
"""
import os
import secrets
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]


def serve(path):
    from netcontrol import config
    from netcontrol.server.app import create_app
    from netcontrol.station import build_station

    cfg = config.load(path)
    station = build_station(cfg, realtime=False)
    # Crews may file six answers a minute. Three whole runs would spend most of
    # their time waiting on that, and tests/test_ctf.py covers the limit.
    station.scoreboard.attempt_limit = 0
    station.start()
    app = create_app(cfg, station.controller, station.scoreboard, station.store, plans=station.plans,
                     atc=station.atc, simulator=station.simulator, station=station)
    app.run(host=cfg.server.host, port=cfg.server.port, threaded=True)


def start(folder, password, extra):
    from netcontrol import auth

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    folder.mkdir()
    path = folder / "station.toml"
    path.write_text(
        f'mode = "demo"\nchallenges_file = "{(ROOT / "config/challenges.example.yaml").as_posix()}"\n'
        f'data_dir = "var"\n{extra}\n[server]\nport = {port}\n'
        f'[admin]\nadmin_password_hash = "{auth.hash_password(password)}"\n'
        # Beeps exercise the same playback path as speech on every machine.
        '[transmit]\nmin_gap_s = 0.1\n[speech]\ntts_backend = "tone"\n', encoding="utf-8")
    log = (folder / "station.log").open("w", encoding="utf-8")
    child = subprocess.Popen([sys.executable, __file__, "--serve", str(path)],
                             stdout=log, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}"
    for _ in range(150):
        try:
            urllib.request.urlopen(base + "/healthz", timeout=0.2)
            return child, base
        except OSError:
            time.sleep(0.1)
    child.kill()
    raise RuntimeError((folder / "station.log").read_text(encoding="utf-8"))


def sign_in(page, base, password):
    page.goto(base + "/sign-in")
    page.fill("#password", password)
    page.get_by_role("button", name="Sign in", exact=True).click()
    page.wait_for_url(base + "/admin")


def fits(page):
    return page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")


def challenge(browser, base, password, errors):
    from playwright.sync_api import expect

    from tests.test_rehearsal import WALKTHROUGH

    # Separate profiles, as on two workstations.
    admin = browser.new_context().new_page()
    crew = browser.new_context(viewport={"width": 390, "height": 844}).new_page()
    for page in (admin, crew):
        page.set_default_timeout(10_000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)

    sign_in(admin, base, password)
    crew.goto(base + "/")
    expect(crew.get_by_text("How this works")).to_be_visible()
    expect(crew.locator("#radio-notice")).to_contain_text("simulated radio is off")
    admin.goto(base + "/console")
    admin.get_by_role("button", name="Arm transmitter").click()
    expect(admin.locator("#lamp-caption")).to_contain_text("standing by")
    expect(crew.locator("#radio-notice")).to_contain_text("tones")

    for run in range(1, 4):
        admin.goto(base + "/admin")
        expect(admin.locator("#sim-label")).to_have_text("No simulator connected")
        if run == 1:
            admin.locator("#practice-reset").click()
            expect(admin.locator("#practice-feedback")).to_contain_text("Enter the Administrator password")
        admin.fill("#practice-admin-password", password)
        admin.locator("#practice-reset").click()
        expect(admin.locator("#practice-feedback")).to_contain_text("Every crew starts at zero")

        crew.goto(base + "/")
        if run == 1:
            crew.fill("#checkin-team", "Alfa")
        expect(crew.locator("#checkin-team")).to_have_value("Alfa")
        crew.get_by_role("button", name="Check in", exact=True).click()
        expect(crew.locator("#progress-text")).to_contain_text("0 of 8 tasks complete")
        expect(crew.locator("#radio-clips li")).to_have_count(2)  # the acknowledgement and the first task
        if run == 1:
            crew.locator("[data-say-again=check-in]").click()
            expect(crew.locator("#radio-clips li")).to_have_count(3)
            length = crew.locator("#radio-clips audio").first.evaluate(
                "async (player) => { await player.play(); return player.duration }")
            assert length > 0
        if run == 2:
            crew.locator("[data-hint]").click()
            expect(crew.get_by_text("Hint: It is the standard acknowledgement")).to_be_visible()

        for number, (task, answer) in enumerate(WALKTHROUGH, 1):
            crew.select_option("#challenge", task)
            if (run, number) == (1, 1):
                crew.fill("#answer", "not this")
                crew.get_by_role("button", name="File message").click()
                expect(crew.locator("#answer-result")).to_contain_text("Negative")
            crew.fill("#answer", answer)
            crew.get_by_role("button", name="File message").click()
            expect(crew.locator("#answer-result")).to_contain_text("Correct.")
            expect(crew.locator("#progress-text")).to_contain_text(f"{number} of 8 tasks complete")
            assert fits(crew), f"{task} overflows at 390 px"
        expect(crew.get_by_text("All tasks complete")).to_be_visible()
        expect(crew.locator("#progress-text")).to_contain_text(f"{945 if run == 2 else 950} of 950 points")
        print(f"run {run}: 8 of 8 tasks, clean start and full score")

    crew.set_viewport_size({"width": 320, "height": 700})
    for path in ("/", "/scoreboard", "/flightplan", "/sign-in"):
        crew.goto(base + path)
        assert fits(crew), f"{path} overflows at 320 px"


def replay(browser, base, password, errors):
    from playwright.sync_api import expect

    page = browser.new_context(viewport={"width": 1280, "height": 900}).new_page()
    page.on("pageerror", lambda error: errors.append(str(error)))
    sign_in(page, base, password)
    expect(page.locator("#sim-label")).to_contain_text("SYNTHETIC REPLAY")
    expect(page.locator("#sim-state")).to_contain_text("Synthetic:")
    page.select_option("#scenario-source", "simulator")
    page.locator('[data-scenario-action="start"]').click()
    expect(page.locator("#scenario-state")).to_contain_text("SYNTHETIC REPLAY")
    page.locator('[data-scenario-action="stop"]').click()
    expect(page.locator("#scenario-state")).to_contain_text("Scoring has ended")
    print("synthetic replay is labelled on every state display")


def main():
    from playwright.sync_api import sync_playwright

    password, errors, children = secrets.token_urlsafe(24), [], []
    with TemporaryDirectory() as temporary:
        try:
            options = {"executable_path": os.environ["CHROMIUM_PATH"]} if os.environ.get("CHROMIUM_PATH") else {}
            with sync_playwright() as pw:
                browser = pw.chromium.launch(args=["--no-sandbox", "--autoplay-policy=no-user-gesture-required"], **options)
                child, base = start(Path(temporary) / "replay", password,
                                    'exercise = "flight-sim"\n[simulator]\nbackend = "replay"')
                children.append(child)
                replay(browser, base, password, errors)
                child, base = start(Path(temporary) / "challenge", password, "")
                children.append(child)
                challenge(browser, base, password, errors)
                browser.close()
        finally:
            for child in children:
                child.terminate()
                child.wait(timeout=15)
    if errors:
        raise SystemExit("Browser errors: " + "; ".join(errors))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--serve"]:
        serve(sys.argv[2])
    else:
        main()
