# Independent verification brief for the reviewer

Copy this file into the reviewing AI. Perform an independent, read-only review. Provide evidence and findings before recommending that the team use the build.

Independently verify Net Control ATC CTF at `https://github.com/test3457890/Net-Control-ATC-CTF`. Fetch the current `main` branch and record its SHA and the SHA you actually test. Use a specific commit when the review request names one. Use a clean, disposable checkout, Demo mode, and fictional data. Leave the PR, repository, Wiki, shared files and running stations untouched. Use application-provided scenario cues for the cyber exercises.

## Run the checks

From the checkout root, use Python 3.11 or later in an isolated virtual environment. Run:

```sh
git rev-parse HEAD
python -m pip install -e ./src pytest
python -m pytest -q
python -m pytest -q tests/exercise_smoke.py tests/pilot_demo_smoke.py
for script in src/netcontrol/server/static/*.js; do node --check "$script"; done
python -m pip install playwright && python -m playwright install chromium
python scripts/capture_screenshots.py    # rewrites docs/screenshots
python tests/browser_rehearsal.py        # the 950-point challenge, reset and replayed three times
```

Report exact commands and results. Open the GitHub Actions run for the tested commit and verify the Linux, browser and hosted Windows jobs. CI on an older SHA is historical evidence. Test a fresh setup using [Start Here](../START_HERE.md). Use a fresh data directory and disposable Demo credentials. Keep credentials, local addresses and real participant data out of the report.

## Independently check the required behavior

| Area | What to verify |
| --- | --- |
| Exercise selection | Each of `atc`, `flight-sim`, `cyber-defense` and `cyber-resilience` loads its own cards, titles and score directory. Named exercises require Demo mode. The custom challenge file and self-paced options still work. |
| Operator and crew flow | Start, pause, resume, stop and reset from the admin page. Only a signed-in operator or admin can change the run. A crew sees cues as they arrive. Scoring requires the released cue and the prior tasks. A stale form from a previous run cannot score in the new run. Reuse the crew name after reset and confirm it starts at zero. |
| Communications challenge | With `exercise = ""`, solve all eight tasks from the crew page alone: 950 points before hint costs. Play the spoken tasks, use **Say again**, then reset with the administrator password three times. Each run must start at zero with only the starting tasks open, and earlier runs must stay in the database. |
| Data labels | Confirm the Administration page tells apart no simulator, a waiting adapter, synthetic replay, stale data and a live feed. Synthetic data must never carry a live label. |
| ATC | In the standalone walkthrough, try a garbled or ambiguous callsign, a correction, a partial hold readback and a valid readback. In the timed exercise, confirm the tower light cue appears and simulated radio loss silences automated ATC replies. A filed or accepted plan must never be treated as an automatic movement clearance. |
| Simulator timing | Verify using the supplied tests and simulated state that a fresh ground sample is required to start linked timing. The fire cue waits for airborne state and the tower cue waits for ground state. Prove stale or missing ground data freezes cue timing even if other fields are still updating. Verify that exercise cues leave the simulator telemetry and cockpit controls separate. |
| Cyber-defense cues | Confirm all conflicting voice and dashboard cues are fictional application fixtures. Check that the crew can use independent evidence to verify and score the exercise. |
| Updater and launcher | In disposable checkouts, verify the official-origin, branch, clean tree, checked revision, divergence and separate-process guards. Confirm a newer fixture main can fast-forward, install and validate. Check that a failed install requires repair across launcher relaunches, that a foreign service cannot satisfy readiness, and that a successful restart preserves records and starts unarmed with no exercise in progress. |
| Browser and publishing | Open the real Demo UI at desktop and narrow widths. Check keyboard skip and focus, labelled inputs, channel and login feedback, readable contrast, and the crew flow. Compare the screenshots with the rendered UI. Verify the repository About description and topics, Wiki Home and Exercises, sidebar navigation both ways, and the readiness wording in the README. |
| Docs and privacy | Compare the docs to the actual settings, routes and UI labels. Scan participant content and demonstration examples for organization names, real flight identifiers, local contact details and private workspace links. If you have authorized access to the team's internal copy, compare it with the [repository guide](ATC-CTF-Team-Build-Plan.md). Keep internal links out of public reports. |

If the physical simulator, headset or pilot reviewer is unavailable, mark that check **Not run**. An on-site review should record the simulator version, whether parked and airborne data match the cockpit, what happens when the feed stops and returns, headset transcription accuracy, and the pilot's comments on phraseology and usability. The engine automates screen cues. Any mirrored native cockpit failure uses the instructor's own controls.

For Windows, run `launch-windows.cmd --check-install` in a fresh checkout, then run the interactive launcher on the team's workstation. Use a disposable repository for the update exercise. Check a newer main revision, require install consent, verify the old process exits before the update, and check that the new instance starts fresh. Confirm that configuration, local score history and logs survive. Try checkout and dependency failure paths and verify that **Repair installation** is required after a failed preparation. Record hosted Windows process and launcher-window tests separately from the interactive workstation check.

## Return a review report

1. State the commit reviewed and give separate verdicts for **hardware-free rehearsal**, **Windows workstation**, and **external pilot and simulator readiness**.
2. List findings by severity. Include file and line or screen, steps to reproduce in Demo, expected and observed behavior, impact, and a proposed fix.
3. List checks as **Passed**, **Failed** or **Not run** with evidence. State which checks used simulated data, live hardware or human feedback.
4. Identify the smallest set of remaining work to clear the next test gate.

Use **Ready**, **Blocked**, or **Not run** for each readiness verdict. A passing software fixture supports hardware-free rehearsal only. Report physical simulator, headset, Windows desktop and human pilot checks according to what you directly observed.
