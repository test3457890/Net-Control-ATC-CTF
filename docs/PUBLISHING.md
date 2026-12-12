# GitHub About, documentation and wiki

## Repository About description

The repository About section uses this description:

> Local ATC communications and aviation cybersecurity CTF simulator with crew scoring, timed exercises, simulator telemetry integration, and an operator console. For training and demonstration only.

Published topics: `atc`, `aviation`, `cybersecurity`, `ctf`, `flight-simulator`, `python`, `training`.

## Documentation and screenshots

The README links into versioned documentation under `docs/`. Commit PNG captures under `docs/screenshots/` and reference them with relative Markdown paths. The [screenshot gallery](SCREENSHOTS.md) contains captures of the running Demo application and a reproducible capture script.

Keep solutions, real participant records, credentials and local contact details out of screenshots and public guides. Training fixture answers in this public source repository are inspectable; competition organizers must use private custom challenge packs for scored events where answer secrecy matters.

## Native GitHub Wiki

The [native Wiki](https://github.com/test3457890/Net-Control-ATC-CTF/wiki) contains Home, Exercises, and a custom sidebar. The managed source pages are under `docs/wiki/`. The Wiki is stored separately from this checkout.

From an authenticated local Git environment, preview and then publish future changes to the managed pages:

```sh
python scripts/publish_wiki.py
python scripts/publish_wiki.py --apply
```

The script publishes only the filenames present under `docs/wiki`; it preserves other wiki pages. It commits and pushes through your existing Git credentials and does not create tokens. Review the Home page and sidebar after publishing. Main-repository documentation remains the canonical reference and is linked from the wiki; update it through PRs. Publish wiki pages from a reviewed checkout after merging.

The pinned reviewer and setup references in the Wiki lead back to the canonical repository or the pending workstation PR. Review those links whenever the workstation work is merged or moved to a different PR.
