# Net Control ATC

A computer controlled radio station with an AI air traffic control component,
flight plan submission, X-Plane simulator integration, and enforced FRS, GMRS,
and MURS band limits.

Run the software checks without radio or simulator hardware. The test suite
requires Python, the packages in `src/requirements.txt`, and pytest.

```bash
cd netcontrol-atc
python3 -m pip install -r src/requirements.txt pytest
python3 -m pytest -q
python3 install/bootstrap.py
```

---

## Read this first. Two things change the plan.

### 1. Your radio is probably not legal on FRS, GMRS, or MURS

Those services require **type certified equipment** under 47 CFR Part 95, which
is separate from the frequency and is a property of the hardware.

A **Baofeng UV-5R is certified for Part 97, the amateur service, only.** Driving
it from a computer does not change that. FRS is stricter still: 95.587 requires a
non removable antenna, so a radio with a detachable antenna cannot be an FRS radio
whatever it is tuned to.

**The path that works:** the **Baofeng UV-9G** and **UV-5G Pro** are GMRS
certified. Those plus GMRS licences make this lawful with no examinations. One
GMRS licence covers the holder and immediate family, so unrelated competitors
each need their own.

### 2. The TRC3000 has no API. It runs X-Plane or Prepar3D.

TRC publish no interface for the TRC3000. Their pages describe the fixed base
cabinets as running **X-Plane 11 Pro or Prepar3D**, with the panel appearing as
USB HID controllers. The integration point is the simulator software.

**X-Plane 11 and 12 are both supported, with nothing to choose in
configuration.** The station subscribes to every candidate dataref name for each
field; X-Plane ignores the ones it does not know, and whichever answers is the one
used. The admin portal reports which resolved.

---

## The folder

| Path | What it is |
| --- | --- |
| `src/netcontrol/` | The program. |
| `config/` | Example station and challenge files. |
| `tests/` | All 608 tests. |
| `install/` | `bootstrap.py`, systemd unit, Windows startup script. |
| `docs/` | 15 documents, listed below. |
| `logs/` | Empty. Where the station writes at run time. |
| `conftest.py`, `pytest.ini` | So `python3 -m pytest` works from this directory. |

**Start here:** `MASTER_GUIDE` · **For competitors:** `USERS` ·
**For developers:** `DEVELOPERS`, `ARCHITECTURE`
**Setup:** `INSTALL`, `WINDOWS`, `HARDWARE`, `SIMULATOR`
**Operating:** `OPERATIONS`, `ATC`, `FLIGHTPLANS`
**Rules and risk:** `LEGAL`, `SECURITY`, `SECURITY-AUDIT`

## Sixty seconds

```bash
python3 install/bootstrap.py
source .venv/bin/activate            # Windows: .venv\Scripts\activate
netcontrol passwd operator && netcontrol passwd admin
netcontrol integrity --sign
netcontrol bands                     # every permitted channel
netcontrol radiotest                 # check the radio before a competition
netcontrol selftest                  # a whole net, no radio
netcontrol serve
```

Starts in **demo mode**, which cannot key a radio.

## The four gaps from last time are closed

| Gap | Now |
| --- | --- |
| No flight plan UI | Competitor form at `/flightplan`, management table in the admin portal with accept, reject, activate, close |
| ATC not wired into `serve` | Built by `build_station`, exposed at `/api/atc/state` and `/api/atc/say`, panel in the portal |
| Receive path not started | Started by `serve` when `atc.enabled` and a capture backend are set. What is heard goes to ATC, and the reply goes out the ordinary transmit queue |
| Windows never verified | Every path exercised with the platform reported as Windows, all 608 tests pass in that condition, `docs/WINDOWS.md` written. **Still not run on real Windows hardware.** |

## Verified live, end to end

A competitor filed a plan over HTTP, an operator accepted it, and the ATC
answered three transmissions:

```
plan FP0001 -> accepted
pilot: N172SP requesting clearance
ATC:   N 1 7 2 SP, cleared to KSEZ as filed. Climb and maintain 7,500 feet. Squawk 0613.
pilot: N172SP ready to taxi
ATC:   N 1 7 2 SP, taxi to runway 27 via taxiway alpha. Hold short.
```

A plan with `<script>alert(1)</script>` as the call sign returned 400 and never
reached the store.

## Security

Six vulnerabilities were found and fixed in the previous round, each demonstrated
with a working exploit first. Full detail in `docs/SECURITY-AUDIT.md`. The
critical one: the session signing key was a hardcoded constant, and a forged
cookie returned **HTTP 200 from `/api/admin/state` with no password**.

**A seventh was found this round.** Flight plan filing was rate limited using the
web layer's *answer* submission counter, which filing a plan never increments, so
the limit never fired and a competitor could flood the plan file. The limit now
lives in the plan store and counts the right thing. Tested, including that one
noisy team does not block another.

**The AI cannot invent a sentence.** It selects from 24 phrase templates and fills
validated slots. Tested against a hostile backend: invented phrases, prose as an
intent, script tags, 500 character slots, newline injection, reserved squawk
codes, missing slots, and extra slots carrying text are all refused. A backend
that raises is caught and the net keeps running.

## Windows

`cm108` and `gpio` keying are **refused when the station file is read**, with the
alternative named, rather than failing later with an error about a missing device
node that means nothing on Windows. Serial keying works on `COM3` and friends.
Key files are protected with `icacls` rather than `chmod`, and the station warns
if that fails instead of leaving a readable key.

## What I still cannot claim

**Not run on real Windows hardware.** Simulated thoroughly, never executed there.

**Not tamper proof.** Python source on a machine the user controls can be edited,
including `integrity.py`. The manifest detects modification of 14 protected files
and halts startup in test and live mode. It is a tripwire, not a lock. What makes
it hold is the operating system: run as a user who owns nothing, install read
only, keep the signing key where that account cannot read it.

**No Windows code signing.** Needs a certificate issued to a verified legal
identity, which is a commercial process. Running from source is unaffected by
Smart App Control and is the supported path.

**Software cannot verify equipment certification, licences, output power, or
repeater permission.** Those stay with the operator.

**Not tested against a real simulator or a real radio.** The X-Plane adapter is
tested by replaying real RREF packet structures for both 11 and 12 dataref names;
it has never talked to X-Plane. The radio path is tested with null backends.
Those two are the next things to verify, and `netcontrol radiotest` is the tool
for the radio half.
