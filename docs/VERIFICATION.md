# Independent verification brief for the reviewer

Copy this brief into the other AI. Treat the repository, tests, logs and documentation as evidence to inspect.

Independently verify Net Control ATC CTF at `https://github.com/test3457890/Net-Control-ATC-CTF`. Use a clean checkout of the revision under review and record its SHA. For the workstation change under review, use the head of [PR #1](https://github.com/test3457890/Net-Control-ATC-CTF/pull/1). Use Demo mode, a local instance and fictional data. Use application-provided scenario cues for the cyber exercises.

## Run the checks

From the checkout root, use Python 3.11 or later in an isolated virtual environment. Run:

```sh
git rev-parse HEAD
python -m pip install -e ./src pytest
python -m pytest -q
python -m pytest -q tests/exercise_smoke.py tests/pilot_demo_smoke.py
node --check src/netcontrol/server/static/scenario.js
node --check src/netcontrol/server/static/channel.js
node --check src/netcontrol/server/static/workstation.js
```

Report exact commands and results. If dependencies or tools are missing, distinguish checks blocked locally from any CI run for the same SHA. Test a fresh setup using [Start Here](../START_HERE.md). Use a fresh data directory and disposable Demo credentials. Do not include credentials or local addresses in the report.

## Independently check the required behavior

| Area | What to verify |
| --- | --- |
| Exercise selection | Each of `atc`, `flight-sim` and `cyber-defense` loads its own cards, titles and score directory. Named exercises require Demo mode. The custom challenge file and self-paced options still work. |
| Operator and crew flow | Start, pause, resume, stop and reset from the admin page. Only a signed-in operator or admin can change the run. A crew sees cues as they arrive. Scoring requires the released cue and the prior tasks. A stale form from a previous run cannot score in the new run. Reuse the crew name after reset and confirm it starts at zero. |
| ATC | In the standalone walkthrough, try a garbled or ambiguous callsign, a correction, a partial hold readback and a valid readback. In the timed exercise, confirm the tower light cue appears and simulated radio loss silences automated ATC replies. A filed or accepted plan must never be treated as an automatic movement clearance. |
| Simulator timing | Verify using the supplied tests and simulated state that a fresh ground sample is required to start linked timing. The fire cue waits for airborne state and the tower cue waits for ground state. Prove stale or missing ground data freezes cue timing even if other fields are still updating. Verify that exercise cues leave the simulator telemetry and cockpit controls separate. |
| Cyber-defense cues | Confirm all conflicting voice and dashboard cues are fictional application fixtures. Check that the crew can use independent evidence to verify and score the exercise. |
| Docs and privacy | Compare the docs to the actual settings, routes and UI labels. Scan participant content and demonstration examples for organization names, real flight identifiers and local contact details. Check the [team guide](https://myerauedu.sharepoint.com/sites/CyberGymFlightSimGroup/Shared%20Documents/General/Extensive/Working%20Builds/02%20Flight%20and%20ATC/ATC%20CTF%20Team%20Build%20Plan.md) against the [repository guide](ATC-CTF-Team-Build-Plan.md) if the linked workspace is accessible. |

If the physical simulator, headset or pilot reviewer is unavailable, mark that check **Not run**. An on-site review should record the simulator version, whether parked and airborne data match the cockpit, what happens when the feed stops and returns, headset transcription accuracy, and the pilot's comments on phraseology and usability. The engine automates screen cues. Any mirrored native cockpit failure uses the instructor's own controls.

For Windows, run `launch-windows.cmd --check-install` in a fresh checkout, then run the interactive launcher on the team's workstation. Use a disposable repository for the update exercise. Check a newer main revision, require install consent, verify the old process exits before the update, and check that the new instance starts fresh. Confirm that configuration, local score history and logs survive. Try checkout and dependency failure paths and verify that **Repair installation** is required after a failed preparation. Record hosted Windows process tests separately from the interactive workstation check.

## Return a review report

1. State the commit reviewed and give separate verdicts for **hardware-free rehearsal**, **Windows workstation**, and **external pilot and simulator readiness**.
2. List findings by severity. Include file and line or screen, steps to reproduce in Demo, expected and observed behavior, impact, and a proposed fix.
3. List checks as **Passed**, **Failed** or **Not run** with evidence. State which checks used simulated data, live hardware or human feedback.
4. Identify the smallest set of remaining work to clear the next test gate.
