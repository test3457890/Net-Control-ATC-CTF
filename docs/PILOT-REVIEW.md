# Cedar Ground pilot review

Start the station using [START_HERE.md](../START_HERE.md). Use Demo mode with the simulated aircraft parked. In the station TOML, set `mode = "demo"` and add or update this section.

For this standalone radio and readback check, omit `exercise` or set the top-level `timed_scenarios = false`. Use the [team guide](ATC-CTF-Team-Build-Plan.md) for the separate automatic exercise.

```toml
[atc]
enabled = true
backend = "offline"
facility = "Cedar Ground"
demo_ground_exercise = true
```

Submit two fictional exercise plans for N172SP and N127SP with sample airports such as ZCDA and ZPNB. In the admin panel, accept both plans under **Flight plans**. Under **ATC and simulator**, enter a transcript and select **Send to ATC**. For a listening review, use a speech engine supported by the station, set `roger_beep = false` in the existing `[audio]` section, and play the Demo WAV output. The tone backend is useful for software checks and produces beeps.

1. Say “Cedar Ground, N127SP or N172SP, ready to taxi.” Expect the station to ask for the callsign.
2. Say “N127SP, correction, November One Seven Two Sierra Papa, ready to taxi.” Expect instructions to hold position addressed to N172SP.
3. Say “N127SP, holding position.” Verify that the other callsign gets no acknowledgment of the hold. Try “N172SP, roger.” Expect a request to read back the hold instruction.
4. Say “N172SP, say again.” Expect the station to repeat the hold. Say “Holding position, November One Seven Two Sierra Papa.” Expect acknowledgment.
5. Start the next run with a fresh Demo station and a separate data directory. Re-enter the fictional plans and try a hold readback before any taxi request. Verify that no previous hold is acknowledged. Keep the aircraft parked throughout.

Have your pilot reviewers note where the pacing, pronunciation or phrasing feels off. Try the same exchange with a headset and speech recognition enabled separately. Compare the recorded transcript with the pilot's actual words. This exercise covers identification and holding position. A separate scenario is needed for aircraft movement, runway crossings, departure or arrival.

Run the automated walkthrough from the repository root with `PYTHONPATH=src python tests/pilot_demo_smoke.py`. On PowerShell, set `$env:PYTHONPATH = "src"` before the Python command.
