# Logs

Empty on purpose. At run time the station writes here:

| Path | What it holds |
| --- | --- |
| `var/netcontrol.sqlite3` | Teams, solves, transmissions, flight plans, audit log |
| `var/transmissions/` | Every transmission as a WAV file |
| `var/session.key` | Cookie signing key, owner readable only |
| `var/integrity.key` | Manifest signing key, owner readable only |

Move the two key files where the station account cannot write them. On Windows
that is an `icacls` change, not `chmod`. See `docs/SECURITY.md` and
`docs/WINDOWS.md`. Export the full log from the admin portal at `/api/export`.
