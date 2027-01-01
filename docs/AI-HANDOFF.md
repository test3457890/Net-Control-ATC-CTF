# AI-to-AI Handoff: Net Control ATC CTF

## Hardware-free rehearsal, 2026-12-28

Branch `feature/hardware-free-rehearsal`, from `main` at `246eb2a6edb57cee014f223a5da56cdde6049421`. What changed is in [CHANGELOG.md](../CHANGELOG.md). Do not merge without the owner's authorization.

### Results

Local runs were on Linux with Python 3.13. The commit that holds this text is the one tested, apart from this file. CI results for each pushed commit are on the pull request.

| Command | `main` baseline | This branch |
| --- | --- | --- |
| `python -m pytest -q` | 655 passed, 3 skipped | 685 passed, 4 skipped |
| `python tests/exercise_smoke.py` | 3 passed | 3 passed |
| `python tests/pilot_demo_smoke.py` | 4 passed | 4 passed |
| `node --check` on every file in `static/` | passed | passed |
| `python -m pytest -q tools/portfolio-update/test_portfolio_update.py` | 6 passed | 6 passed |
| `pip-audit` | no known vulnerabilities | no known vulnerabilities |
| `NETCONTROL_TK_TEST=1 python -m pytest -q tests/test_desktop.py -k tk_launcher` | not run locally | 1 passed |
| `NETCONTROL_INSTALL_TEST=1 python -m pytest -q tests/test_desktop.py tests/test_updates.py -k actual_source` | not run locally | 1 passed |
| `python scripts/capture_screenshots.py` | not run locally | passed |
| `python tests/browser_rehearsal.py` | new | passed: three resets, 8 of 8 tasks each |

The full suite was run as three parallel parts. The local skips are the Windows speech, Tk window and real install tests, which need a platform or an opt-in variable. Each of the four timed exercises was also run once against the real clock to a full score, and `flight-sim` once more on synthetic replay.

### Limits

- No physical simulator, headset, radio or sound card was used. The X-Plane and SimConnect adapters have only met software stand-ins. The on-site checks are in [SIMULATOR.md](SIMULATOR.md).
- Hosted Windows CI is not a check on the team's workstation. A person still has to listen to the Windows voice and try the launcher there.
- No specification for ATC-V01 to ATC-V05 is in this repository, so none was reviewed or implemented.
- Filed flight plans are kept in memory and are cleared by a station restart, not by a reset.
- Existing installs keep their own `config/challenges.yaml`, including the older Net Discipline prompt.

## Cyber resilience exercise (merged earlier)

## Completed work

- Reviewed `main` baseline (`57c83b06800a510bdcebdafebf096ef12163b444`), open PRs (`#13` draft `docs/deferred-next-steps-2026-12-24`, `#2` draft `docs/readme-aviation-redesign`), `docs/SECURITY.md`, `docs/VERIFICATION.md`, `docs/REVIEW-2026-12-11.md`, and `docs/ATC-CTF-Team-Build-Plan.md`.
- Implemented the deferred role-based tabletop exercise scope from `NEXT_STEPS.md` as an isolated Demo-mode pack:
  - Added offline fictional exercise pack `src/netcontrol/exercise_packs/cyber-resilience.yaml` (4 sequential checkpoints totaling 750 points: `resilience-recognize`, `resilience-escalate`, `resilience-diagnose`, `resilience-recover`).
  - Registered `cyber-resilience` in `src/netcontrol/config.py` (`EXERCISE_TITLES` and validation message) and `src/netcontrol/scenario.py` (`PACKS`).
  - Added `src/netcontrol/resilience.py` providing:
    - Inventory and gap analysis across all 4 built-in Demo packs (`atc`, `flight-sim`, `cyber-defense`, `cyber-resilience`).
    - Separate **Controller**, **Technician**, and **Management** learning-objective rubric (`demonstrated`, `demonstrated_with_retries`, `not_yet_demonstrated`, `not_applicable`).
    - Spoiler-free instructor briefing and participant debrief prompts with recovery checklist.
    - Deterministic, evidence-based after-action report generator (supports active and historical `run_id` lookup) and Markdown formatter.
  - Added `@admin_only` endpoints in `src/netcontrol/server/app.py`: `/admin/after-action` (HTML) and `/api/admin/after-action` (JSON and `?format=md` attachment with sanitized `Content-Disposition` filename); added `admin_after_action` to `staff_pages`.
  - Added CSP-compliant template `src/netcontrol/server/templates/after_action.html`, updated `admin.html` and `form.html` with collapsible briefing/debrief panels and `role="status" aria-live="polite"` on `#scenario-state` (zero inline scripts or styles).
  - Added automated test suite `tests/test_cyber_resilience.py` and expanded `tests/exercise_smoke.py` to cover all 4 isolated exercise databases.
  - Added `CHANGELOG.md` and `docs/CYBER-RESILIENCE-EXERCISE.md`, and updated `docs/ATC-CTF-Team-Build-Plan.md` and `docs/wiki/Exercises.md`.

## Remaining work

- Wait for GitHub Actions CI (`test`, `browser`, `windows-workstation`) on Draft PR `#14`.
- External/human validation gates still open:
  - Browser screenshot capture / visual inspection (GitHub Actions `browser` job / Playwright Chromium) and 320px/390px mobile overflow verification.
  - Physical Windows launcher / installer check and simulator/headset checks where applicable.
  - Qualified aviation instructor walkthrough evaluating verbal escalation and crew coordination.
  - Legal and export-control review before any external or international distribution.

## Files modified

- Added: `CHANGELOG.md`
- Added: `docs/AI-HANDOFF.md`
- Added: `docs/CYBER-RESILIENCE-EXERCISE.md`
- Added: `src/netcontrol/exercise_packs/cyber-resilience.yaml`
- Added: `src/netcontrol/resilience.py`
- Added: `src/netcontrol/server/templates/after_action.html`
- Added: `tests/test_cyber_resilience.py`
- Modified: `docs/ATC-CTF-Team-Build-Plan.md`
- Modified: `docs/wiki/Exercises.md`
- Modified: `src/netcontrol/config.py`
- Modified: `src/netcontrol/scenario.py`
- Modified: `src/netcontrol/server/app.py`
- Modified: `src/netcontrol/server/templates/admin.html`
- Modified: `src/netcontrol/server/templates/form.html`
- Modified: `tests/exercise_smoke.py`

Note: `README.md` was intentionally left untouched to avoid conflicting with open Draft PR `#2` (`docs/readme-aviation-redesign`).

## Current branch and commit SHA

- Branch: `feature/cyber-resilience-role-exercise`
- Baseline `main` commit SHA: `57c83b06800a510bdcebdafebf096ef12163b444`
- Verified feature commit SHA: `b85acfed990c07f9720ece80c110ad159435e4be`
- Handoff checkpoint commit: run `git rev-parse HEAD` in the checkout to resolve the commit containing this handoff document.

## Pull request link

- Draft PR `#14`: https://github.com/test3457890/Net-Control-ATC-CTF/pull/14 (`feature/cyber-resilience-role-exercise` -> `main`)

## Tests performed and actual results

Baseline (`main` at `57c83b06800a510bdcebdafebf096ef12163b444`):
- `/home/antigravity/.venvs/netcontrol/bin/pytest -q`: `651 passed, 3 skipped, 3 subtests passed in 44.78s`
- `PYTHONPATH=src /home/antigravity/.venvs/netcontrol/bin/python tests/exercise_smoke.py`: `Ran 3 tests in 0.435s — OK`
- `PYTHONPATH=src /home/antigravity/.venvs/netcontrol/bin/python tests/pilot_demo_smoke.py`: `Ran 4 tests in 0.823s — OK`
- `node --check src/netcontrol/server/static/{scenario,channel,workstation}.js`: exit `0`

Feature branch (`feature/cyber-resilience-role-exercise` at `b85acfed990c07f9720ece80c110ad159435e4be`):
- `/home/antigravity/.venvs/netcontrol/bin/pytest -q`: `655 passed, 3 skipped, 6 subtests passed in 46.40s`
- `PYTHONPATH=src /home/antigravity/.venvs/netcontrol/bin/python tests/exercise_smoke.py`: `Ran 3 tests in 0.671s — OK` (now exercises all 4 isolated packs including `cyber-resilience`)
- `PYTHONPATH=src /home/antigravity/.venvs/netcontrol/bin/python tests/pilot_demo_smoke.py`: `Ran 4 tests in 0.809s — OK`
- `node --check src/netcontrol/server/static/{scenario,channel,workstation}.js`: exit `0`
- `/home/antigravity/.venvs/netcontrol/bin/python -m compileall -q src scripts install`: exit `0`
- `/home/antigravity/.venvs/netcontrol/bin/python install/bootstrap.py --venv /tmp/netcontrol-bootstrap-verify --dev`: exit `0`, `Configuration is usable.` (generated local `config/station.toml`, `config/challenges.yaml`, and `/tmp/netcontrol-bootstrap-verify` were removed afterward; working tree clean).

Note on initial test run: the first run of `tests/test_cyber_resilience.py` reported 1 failure (`AssertionError: 302 != 403`) because `@admin_only` redirects non-admin HTML requests (`302` to `/login`) and returns `403` on `/api/` routes. The test assertion and `docs/CYBER-RESILIENCE-EXERCISE.md` were updated to match that contract before the passing run above.

## Known limitations

- Automated scoring and rubric status reflect structured checkpoint submissions and retry counts only; they do not evaluate verbal radio phraseology, tone, or human team dynamics.
- Physical Windows launcher checks, connected flight simulator hardware, headset transcription, and Chromium visual screenshot verification were not executed in this headless Linux environment.
- Scenarios are strictly fictional, offline, and Demo-mode only (`may_key = False`). No operational readiness or official qualification is claimed.

## Exact next steps

1. Review GitHub Actions CI (`test`, `browser`, `windows-workstation`) on Draft PR `#14`.
2. Complete qualified aviation instructor review and any applicable physical Windows / simulator checks before marking ready for review or merging.
