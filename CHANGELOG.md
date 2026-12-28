# Changelog

Notable software engineering changes are recorded here. Entries distinguish implemented local Demo capabilities from external validation gates.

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
