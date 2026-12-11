# The AI ATC component

## What it is, and what it deliberately is not

The default controller supports a limited fictional radio exercise. It
recognizes registered call signs, responds to radio checks, and confirms
whether an accepted plan is on file when asked. It asks pilots to stand by
for taxi, takeoff, approach, landing and clearance requests. Those actions
require a scenario with controller authority, airport routing and traffic
information. Flight-plan status changes belong to the operator interface.

The default controller selects from fixed phrase templates written in
`atc.py` and fills named slots. Every slot is validated
against a pattern before the phrase is built. There is no path from a
competitor's input to the words that go on the air.

That is the whole security model, and it is stronger than a sandbox around a
freer component would be, because the capability is never granted rather than
being granted and then restrained.

## The sandbox

| Capability | Status |
| --- | --- |
| Filesystem | none. It is passed values, never paths. |
| Network | none. It is passed values, never a client. |
| Subprocess, `eval`, `exec` | none. No code path executes anything. |
| Configuration | none. It cannot read or change bands, modes, or keys. |
| Transmitter | none. It returns text. It does not key anything. |
| Output | fixed vocabulary, validated slots. |

Asserted by test: the controller has no attribute named `tx`, `transmitter`,
`ptt`, `cfg`, `config`, or `store`. The context it receives is a copy limited to
eight shared keys. The built-in offline controller also receives a boolean
indicating whether the transcript identified a known aircraft.

Everything it returns still goes through the ordinary transmit path afterwards,
so it is capped, content screened, and identified like any other message. Two
independent checks, because the interesting failure is the one that gets past the
first.

## Failure behaviour

| Situation | What happens |
| --- | --- |
| Backend proposes an unknown phrase | refused, `not_in_vocabulary` |
| A slot fails its pattern | refused, `slot_failed_validation` |
| A required slot is missing | refused, nothing is left blank |
| Extra slots are supplied | discarded, not appended |
| A reserved squawk is requested | refused |
| Emergency phraseology appears | refused, `emergency_phraseology` |
| The backend raises | caught, `backend_error`, the station keeps running |
| Too many replies in a minute | refused, `rate_limited` |

Every refusal is counted and logged. None of them stops the net.

**Emergency phraseology is never emitted.** No template contains it, and a
pattern check runs on the built sentence as well. A simulated event has no
business putting distress phraseology on a shared channel where somebody outside
the event might hear it.

## Configuring it

```toml
[atc]
enabled = true
backend = "offline"          # offline, or external
facility = "Cedar Ground"    # fictional ground position
max_replies_per_minute = 20
default_runway = "27"
```

The [standalone Cedar Ground walkthrough](PILOT-REVIEW.md) can enable
`demo_ground_exercise` for callsign correction and holding-position readbacks.
In the [automatic exercises](ATC-CTF-Team-Build-Plan.md), simulated radio loss
silences the automated ATC path and presents the tower light on the crew page.

## Using a language model

`ExternalBackend` shows the shape. The model's output is a **proposal** of an
intent name and slot values, and the controller validates that proposal against
the same vocabulary before anything is returned. A proposal that does not match
is discarded, not trimmed into shape.

The model is never handed a file handle, a socket, the configuration, or the
transmitter. If you wire one up, keep it that way. The moment the model produces
prose that goes on the air directly, everything above stops being true.

## The phrases

The vocabulary includes templates for future scripted scenarios. The default
controller only uses radio check, identify, say again, standby, and flight-plan
status replies.

Reference for U.S. examples and ground communications:
[FAA Aeronautical Information Manual, chapter 4, section 3](https://www.faa.gov/Air_traffic/publications/aim_html/chap4_section_3.html).

To add one, add the template to `PHRASES`, add a validator for any new slot to
`SLOTS`, and add a test. A template with a slot that has no validator is refused
at run time and caught by `test_every_template_slot_has_a_validator`.

## Squawk codes

Derived from the call sign, so a given aircraft always gets the same code. Octal
digits only, and never 7500, 7600, 7700, 7777, or 0000. Asserted by test, and
checked again at run time even if a backend explicitly asks for a reserved code.
