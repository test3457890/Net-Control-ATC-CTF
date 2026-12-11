# ATC CTF Team Build Plan

## Exercise selection

The station has three built-in exercises. In the station TOML, set `mode = "demo"` and add one top-level `exercise` setting before any TOML section. For example, `exercise = "atc"`. Validate with `netcontrol validate --config config/station.toml`, then start with `netcontrol serve --config config/station.toml`. The built-in pack takes precedence over `challenges_file`. Omitting `exercise` uses your existing custom challenge file.

| Exercise | Setting | Opening sequence |
| --- | --- | --- |
| ATC only | `atc` | Similar callsigns, hold readback, then radio loss and a tower light cue |
| Flight simulator | `flight-sim` | Parked start, instructor-triggered engine fire indication, radio loss, then stale position data |
| Cyber defense | `cyber-defense` | Conflicting tower voice, false positional information, dashboard outage, then recovery verification |

Each pack has a separate score and session directory under the configured `data_dir`. For a clean rehearsal, set `data_dir` to a new directory for that run and restart the station. Later stages unlock when a team answers the preceding stage. The prompts and example answers are public practice material in the source repository. Use event-specific evidence and answers for a competition.

## Team roles for the first rehearsal

- **Exercise director** owns the scenario timeline, briefing, stop call and debrief. Start with parked aircraft, then validate one scenario in isolation before combining failures.
- **ATC reviewer** checks the callsigns, readback and timing with a pilot. Begin with the [Cedar Ground walkthrough](https://github.com/test3457890/Net-Control-ATC-CTF/blob/main/docs/PILOT-REVIEW.md). Use the FAA tower light table for the ground or airborne context shown in the exercise. [FAA Airport Operations](https://www.faa.gov/Air_traffic/publications/aim_html/chap4_section_3.html)
- **Simulator operator** confirms which simulator software and version the cabinet runs. Connect the matching read-only adapter, verify parked and moving readings in the admin panel, then deliberately stop the simulator stream in an approved bench rehearsal and check that the panel reports stale data. Use the native instructor controls for supported simulated failures and the applicable aircraft checklist for a fire scenario. [Simulator setup](https://github.com/test3457890/Net-Control-ATC-CTF/blob/main/docs/SIMULATOR.md)
- **Cyber exercise operator** plays the role of the adversary by presenting a fictional radio transcript or labeled dashboard evidence card. Use an independent instructor card or cockpit observation as the source to verify against. The exercise artifacts carry the misleading data. Keep real communications and simulator telemetry outside this role-play.

## What to test together

1. Run the ATC pack without the simulator. Verify the correct callsign and hold readback, then use a simulated visual tower cue. Score recognition and verification before speed.
2. Run the simulator pack on the bench. Compare the admin panel with cockpit indications and log the first stale status after the feed stops. Have the instructor trigger the scenario's cockpit cue separately, using the simulator's supported training controls. The CTF prompts advance when teams submit answers. The pack does not automatically detect aircraft failures or alter the simulator.
3. Run the cyber defense pack. Check whether the participant notices conflicting sources, confirms the instruction, and preserves the distinction between an outage and recovery. Use synthetic evidence only. Vary the ordering or wording across pilot runs after basic acceptance.
4. Record the software version, simulator version, operating mode, event ID, which cue was delivered, expected response, observed response, and reset result. Give each pilot a fresh run directory. Keep school names, real operators, real callsigns, and company references out of participant materials.

The first cabinet rehearsal is complete when the team observes connected telemetry matching the cockpit, stale telemetry when the feed stops, a clean reset, and an independent pilot walkthrough with no incorrect scoring. The built-in packs can also run as tabletop exercises while cabinet access is pending.
