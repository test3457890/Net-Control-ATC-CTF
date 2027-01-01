# ATC CTF Team Build Plan

## Exercise selection

The station has four built-in exercises. From the checkout, install the station using [the local setup guide](https://github.com/test3457890/Net-Control-ATC-CTF/blob/main/START_HERE.md). On a fresh setup, run `netcontrol init`, generate an admin password hash with `netcontrol passwd admin`, and put the hash in the local station configuration under `[admin]`. Keep local credentials out of source control.

In the station TOML, set `mode = "demo"` and add one top-level `exercise` setting before any TOML section. For example, `exercise = "atc"`. Validate with `netcontrol validate --config config/station.toml`, then start with `netcontrol serve --config config/station.toml`. Open the printed **Administration** link and sign in as admin. Open the printed **Message form** link in a separate crew window.

| Exercise | Setting | Opening sequence |
| --- | --- | --- |
| ATC only | `atc` | Similar callsigns, hold readback, then radio loss and a tower light cue |
| Flight simulator | `flight-sim` | Parked start, automatic simulated engine fire cue, ground radio loss and tower light, then stale position data |
| Cyber defense | `cyber-defense` | Conflicting tower voice, false positional information, dashboard outage, then recovery verification |
| Cyber resilience | `cyber-resilience` | Conflicting strip overlay, role-based escalation, relay sequence integrity triage, then dual-role recovery sign-off |

Under **Automatic exercise**, choose **Timed rehearsal** for a tabletop test, or **Simulator phase and timing** for a connected flight exercise. Select **Start**. The crew page updates as cues arrive. A stage becomes scoreable after its cue is released and the crew meets the previous-stage requirement. **Pause** freezes the timeline, **Stop** ends scoring, and **Reset** clears the exercise display. **Start** creates a fresh score scope even if the next crew uses the same team name. Prior submissions stay in the local database. Set `timed_scenarios = false` for a self-paced tabletop, or omit `exercise` for the self-paced communications challenge. With no cabinet, set `backend = "replay"` under `[simulator]` to rehearse simulator timing on synthetic data.

In the flight exercise, the first timed cue requires fresh data and an aircraft on the ground at **Start**. The fire cue waits for the aircraft to become airborne. The light cue waits until the aircraft is on the ground again. Lost or stale ground-state data freezes the timeline until the connection recovers. The app displays the fire, radio failure and tower light on its exercise screen. Simulated radio loss also silences automated ATC replies until the run stops or resets. Use the cabinet's instructor controls if you want a corresponding cockpit failure in the simulator itself.

The sample questions and solutions are public practice material. Use event-specific evidence and answers for a competition.

## Team roles for the first rehearsal

- **Exercise director** owns the scenario timeline, briefing, stop call and debrief. Start with parked aircraft, then validate one scenario in isolation before combining failures.
- **ATC reviewer** checks the callsigns, readback and timing with a pilot. Begin with the [Cedar Ground walkthrough](https://github.com/test3457890/Net-Control-ATC-CTF/blob/main/docs/PILOT-REVIEW.md). Use the FAA tower light table for the ground or airborne context shown in the exercise. [FAA Airport Operations](https://www.faa.gov/Air_traffic/publications/aim_html/chap4_section_3.html)
- **Simulator operator** confirms which simulator software and version the cabinet runs. Connect the matching read-only adapter, verify parked and moving readings in the admin panel, then deliberately stop the simulator stream in an approved bench rehearsal and check that the panel reports stale data. Use the native instructor controls for supported simulated failures and the applicable aircraft checklist for a fire scenario. [Simulator setup](https://github.com/test3457890/Net-Control-ATC-CTF/blob/main/docs/SIMULATOR.md)
- **Cyber exercise operator** observes how crews handle the automatic fictional transcript and dashboard cues. Provide an independent instructor card or cockpit observation to verify against. Keep real communications and simulator telemetry outside the role-play.

## What to test together

1. Run the ATC pack without the simulator. Verify the correct callsign and hold readback, then use a simulated visual tower cue. Score recognition and verification before speed.
2. Run the simulator pack on the bench. Compare the admin panel with cockpit indications. Check that the fire cue waits until airborne, the light cue waits for the ground phase, and stale telemetry freezes cue timing. If desired, mirror the software fire cue using the native instructor interface after an instructor has verified the setup.
3. Run the cyber defense pack. Check whether the participant notices conflicting sources, confirms the instruction, and preserves the distinction between an outage and recovery. Use synthetic evidence only. Vary the ordering or wording across pilot runs after basic acceptance.
4. Record the revision, simulator version, exercise and timing modes, run ID, cue, expected response, observed response, and reset result. Retest with the same crew name and confirm it starts at zero. Keep participant materials fictional and free of real organization, operator and flight identifiers.

The first cabinet rehearsal is complete when the team observes connected telemetry matching the cockpit, stale telemetry when the feed stops, a clean reset, and an independent pilot walkthrough with no incorrect scoring. The built-in packs can also run as tabletop exercises while cabinet access is pending.

For bug reports, include the scenario mode and run ID, the elapsed time, the last cue, and the steps from a clean reset. Remove local passwords, machine addresses and real crew information from attachments. Run `python -m pytest -q` before submitting a fix. The focused scenario smoke test runs with `PYTHONPATH=src python tests/test_scenario.py` on a shell that supports inline environment variables. On PowerShell, set `$env:PYTHONPATH = "src"` before running the Python command.

Use the [independent verification brief](https://github.com/test3457890/Net-Control-ATC-CTF/blob/main/docs/VERIFICATION.md) for a separate code, test and documentation review.
