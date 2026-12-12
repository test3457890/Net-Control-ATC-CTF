# Application screenshots

These are captures of the running local Demo application using disposable data, the fictional Cedar Training Sector, Demo Crew, and SIM172. The browser job on [the workstation pull request](https://github.com/test3457890/Net-Control-ATC-CTF/pull/1/checks) regenerates all four captures in the `demo-screenshots` artifact for each reviewed revision. Use the artifact for revision-specific evidence.

## Exercise control

![Exercise controls, station state and flight progress strip](screenshots/01-exercise-control.png)

## Communications position

![Transmitter state, controls and transmission log](screenshots/02-communications.png)

## Crew messages

![Crew exercise cues and message submission](screenshots/03-crew-messages.png)

## Mobile crew view

![Narrow viewport crew messages](screenshots/04-crew-mobile.png)

To regenerate:

```sh
python -m pip install playwright
python -m playwright install chromium
python scripts/capture_screenshots.py
```

Use the project's activated virtual environment. `CHROMIUM_PATH` optionally selects an existing browser binary. The script creates a temporary local station with an ephemeral password, captures the application and checks keyboard entry, a sign-in error, navigation contrast, desktop and mobile routes, console errors, and overflow. It uses Demo fixtures. Inspect images for private data before publishing them.
