# Application screenshots

These are captures of the running local Demo application using disposable data, the fictional Cedar Training Sector, Demo Crew, and SIM172. They are not design mockups, live ATC traffic, or hardware acceptance evidence.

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

Use the project's activated virtual environment. `CHROMIUM_PATH` optionally selects an existing browser binary. The script creates a temporary local station, generates an ephemeral password, captures the application and checks desktop and mobile routes for browser errors and horizontal overflow. It does not connect to a simulator or radio. Inspect the images for private data before committing new captures.
