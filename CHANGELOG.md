# Changelog

Notable software engineering changes are recorded here. Entries distinguish implemented local Demo capabilities from external validation gates.

## Unreleased — `feature/hardware-free-rehearsal`

### Added
- Simulated radio on the crew page (Demo only): play what net control said, with **Say again** for each task.
- Progress, hints with their cost shown first, and a remembered team name on the crew page.
- Password-protected reset for the self-paced communications challenge. Each run has its own scores and earlier runs are kept.
- Exercise selection in the launcher, under **Administrator maintenance**.
- Synthetic replay for Demo mode (`[simulator] backend = "replay"`), always labelled as synthetic, with a `dropout` scenario for rehearsing stale data.
- Built-in Windows speech, so a fresh Windows install talks without extra packages.
- `tests/test_rehearsal.py` and `tests/browser_rehearsal.py`, both run in CI.

### Fixed
- The X-Plane adapter failed to start yet reported itself connected. It now starts, reports `waiting` until data arrives, and asks again when the feed goes quiet.
- Check In could not be solved as instructed because its task was never spoken. Net Discipline did not give enough to derive its answer.
- The transmit duty-cycle limit silently dropped spoken tasks in Demo mode, where there is no transmitter. Test and Live keep the limit.
- Hints could be taken for locked tasks, on a closed net, or by a crew with no name.
- An update that would not install could not be replaced by a newer one from the launcher.
- Stopping the service with SIGTERM skipped the clean shutdown. A missing Tk or `tomlkit` gave a raw error.
- A message being prepared when an instructor reset could appear in the next run.
- The Communications page kept showing old readings after the sign-in expired.

### Upgrade notes
- Updates do not change your `config/challenges.yaml`. Compare it with `config/challenges.example.yaml` to pick up the corrected Net Discipline prompt.
- Points, dependencies and the 950-point maximum are unchanged.

## Unreleased — `feature/cyber-resilience-role-exercise`

### Added
- Built-in fictional Demo-mode exercise pack `cyber-resilience` (`src/netcontrol/exercise_packs/cyber-resilience.yaml`, registered in `config.EXERCISE_TITLES` and `scenario.PACKS`).
- Offline `src/netcontrol/resilience.py` module providing:
  - Structured inventory and gap summary across all four built-in Demo packs (`atc`, `flight-sim`, `cyber-defense`, `cyber-resilience`).
  - Separate Controller, Technician, and Management learning-objective rubric.
  - Spoiler-free instructor briefing and participant debrief prompts with recovery checklist.
  - Deterministic, evidence-based after-action report generator (with historical `run_id` lookup and Markdown formatter).
- Admin-only `/admin/after-action` HTML page and `/api/admin/after-action` JSON/Markdown export endpoints (`Content-Disposition` filename sanitized).
- Accessible collapsible **Instructor briefing, rubric and after-action report** section on `/admin`, spoiler-free **Role briefing and participant debrief** section on `/`, and `role="status" aria-live="polite"` on `#scenario-state`.
- Automated tests in `tests/test_cyber_resilience.py` and expanded `tests/exercise_smoke.py`.
- Documentation: `docs/CYBER-RESILIENCE-EXERCISE.md`, `docs/AI-HANDOFF.md`, updated `docs/ATC-CTF-Team-Build-Plan.md` and `docs/wiki/Exercises.md`.

### Boundaries
- All scenarios remain strictly fictional, offline, and Demo-only (`may_key = False`). No operational readiness, RF transmission, or official qualification is claimed.
