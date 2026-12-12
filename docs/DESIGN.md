# Controller workstation design

The interface uses fixed work areas, restrained charcoal surfaces, readable monospace operational data, compact controls, and bordered flight-progress rows. It groups information by task: crew messages, flight plans, standings, communications and administration. Demo or operating-mode information stays visible on every page, including sign-in.

References consulted on 11 December 2026:

- [FAA STARS overview](https://www.faa.gov/air_traffic/technology/tamr): terminal automation and controller workstation context.
- [EUROCONTROL ITWP baseline HMI description](https://www.eurocontrol.int/publication/integrated-tower-working-position-itwp-human-machine-interface-hmi-description): controller work areas and electronic flight-strip organization.
- Equity Lens and AI Photo Defense source updater scripts: explicit checked updates, trusted origin, clean main and fast-forward guards. The ATC implementation adapts those ideas to a Python local launcher; their source code was not copied.
- The related engineering workstations separate operational controls, evidence and status. This app applies the same principle through a compact navigation bar, distinct crew and controller screens, and visible Demo status.

The result is an original training interface. No agency logos, proprietary screenshots, endorsement claims, surveillance tracks, or operational certifications are included. Net Control is not STARS, an operational radar system, or certified ATC training software. A plan marked accepted remains a filed plan, not a movement clearance.

Keyboard focus is visible, pages provide a skip link and labelled navigation, inputs retain explicit labels, statuses include words rather than color alone, and tables scroll inside their own region on narrow screens. These are implemented improvements, not an accessibility conformance certification. Human keyboard and assistive-technology review remains part of the release checklist.

The browser check tab-selects the skip link, verifies focus moves into the workspace, exercises a sign-in error, checks one navigation foreground/background contrast pair, and verifies the channel and crew flows at desktop and narrow widths.
