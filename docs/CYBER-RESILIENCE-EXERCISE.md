# Cyber-Resilience Role-Based Exercise Guide

Status: offline, fictional Demo-mode training pack (`exercise = "cyber-resilience"`). Not an operational aviation system, procedure manual, or official qualification instrument. External or international distribution requires separately approved legal and export-control review.

## Exercise inventory and gap analysis

| Pack setting | Title | Hardware | Roles directly evaluated | Primary gaps / review needs |
| --- | --- | --- | --- | --- |
| `atc` | Cedar Ground ATC | None (optional tabletop audio) | Controller | Does not test technical feed quarantine or management recovery sign-off. |
| `flight-sim` | Cedar Ground Simulator | Optional read-only sim telemetry | Controller, Technician | Does not include explicit multi-role escalation or dual-role recovery sign-off. |
| `cyber-defense` | Cedar Ground Cyber Defense | None | Controller, Technician, Management | Omits explicit Controller-to-Technician escalation handoff. |
| `cyber-resilience` | Cedar Ground Cyber Resilience | None | Controller, Technician, Management | Software checks structured checkpoint submissions only; qualified instructors must evaluate live verbal communication and lead debriefs. |

## Scenario sequence (`cyber-resilience`)

Configure `mode = "demo"` and top-level `exercise = "cyber-resilience"` in `config/station.toml`. Named exercises refuse `test` and `live` modes and never key a transmitter.

1. **Conflicting strip and display (`resilience-recognize`, 150 pts, Controller):** Fictional aircraft `N418TR` appears cleared on an unverified digital overlay while independent paper strip and voice logs show it holding short at Spot 3.
2. **Role-based escalation (`resilience-escalate`, 175 pts, Controller & Management):** Discrepancy persists across two refreshes while manual strip tracking continues; participant identifies the designated technical training role for escalation.
3. **Feed integrity triage (`resilience-diagnose`, 200 pts, Technician):** Fictional relay sequence is frozen at `SEQ 0418` (`14:12Z`, `Spot 1`) against expected synthetic fixture check `SEQ 0425` (`Spot 3`); participant decides whether to quarantine or trust the feed.
4. **Coordinated recovery sign-off (`resilience-recover`, 225 pts, Management):** Clean synthetic fixture (`SEQ 0426`, valid checksum) matches the independent paper log across two intervals; participant records dual-role verified recovery before leaving manual fallback.

Total points: **750**. Timed cues release at `0s`, `25s`, `30s`, and `35s` in Demo rehearsal mode. Set `timed_scenarios = false` for self-paced tabletop use.

## Instructor briefing and rubric

Open **Administration** -> **Instructor briefing, rubric and after-action report** or visit `/admin/after-action` (Administrator role required; unauthenticated or non-admin sessions redirect to `/login` on `/admin/after-action` and receive `403` on `/api/admin/after-action`).

Each role is evaluated **separately** in the generated after-action report:

- **Controller:** recognizes conflicting fictional cues without assuming clearance, maintains independent paper/voice state, escalates technical discrepancies through designated roles.
- **Technician:** compares synthetic sequence/checksum indicators against independent checks, quarantines unverified or stale feeds.
- **Management:** sustains manual fallback alignment, requires dual-role concurrence before declaring verified recovery, leads blameless debrief.

Automated statuses per role:

- `demonstrated`: all mapped tasks solved on the first submitted attempt.
- `demonstrated_with_retries`: all mapped tasks solved, with one or more incorrect attempts requiring review.
- `not_yet_demonstrated`: one or more mapped tasks remain unsolved in the run.
- `not_applicable`: no tasks in the selected pack map directly to this role.

## Participant debrief and reset

Crew stations see a collapsible, spoiler-free **Role briefing and participant debrief** section on `/` when a built-in exercise is active. It never contains challenge answers or matching regexes.

After **Stop**, an Administrator can select **Reset** (password required) to clear the display and assign a new `run_id` at the next **Start**. Returning crew names begin at zero while prior runs stay preserved in SQLite and remain selectable in `/admin/after-action?run_id=<id>`.

## Exports and safety boundaries

- `/admin/after-action` — HTML instructor review page (CSP-compliant, no inline scripts or styles).
- `/api/admin/after-action` — JSON export (supports optional `?run_id=<id>`).
- `/api/admin/after-action?format=md` — downloadable Markdown report with sanitized filename.

Validation with qualified aviation instructors, physical simulator cabinets, headset transcription, and legal/export-control review remain external gates before any broader distribution or live-event claims.
