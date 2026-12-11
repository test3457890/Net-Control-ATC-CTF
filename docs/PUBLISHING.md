# GitHub About, documentation and wiki

## Repository About description

Suggested description, ready to paste into the repository's About settings:

> Local ATC communications and aviation cybersecurity CTF simulator with crew scoring, timed exercises, simulator telemetry integration, and an operator console. For training and demonstration only.

Suggested topics: `atc`, `aviation`, `cybersecurity`, `ctf`, `flight-simulator`, `python`, `training`.

## Documentation and screenshots

The README links into versioned documentation under `docs/`. Commit PNG captures under `docs/screenshots/` and reference them with relative Markdown paths. The [screenshot gallery](SCREENSHOTS.md) contains captures of the running Demo application and a reproducible capture script.

Keep solutions, real participant records, credentials and local contact details out of screenshots and public guides. Training fixture answers in this public source repository are inspectable; competition organizers must use private custom challenge packs for scored events where answer secrecy matters.

## Native GitHub Wiki

The review branch contains ready-to-publish pages under `docs/wiki/`. GitHub stores its native Wiki in a separate Git repository, so merging this PR alone does not populate the Wiki tab.

1. Enable Wikis in repository Settings if necessary.
2. Open the repository Wiki tab, create the first Home page, and save it. This initializes the separate wiki repository.
3. From an authenticated local Git environment, preview and then publish the managed pages:

```sh
python scripts/publish_wiki.py
python scripts/publish_wiki.py --apply
```

The script publishes only the filenames present under `docs/wiki`; it preserves other wiki pages. It commits and pushes through your existing Git credentials and does not create tokens. Review the Home page and sidebar after publishing. Main-repository documentation remains the canonical reference and is linked from the wiki; update it through PRs. Publish wiki pages from a reviewed checkout after merging.

The current environment could read the main repository but could not clone the separate wiki repository. Native Wiki publication is therefore not verified or claimed complete.
