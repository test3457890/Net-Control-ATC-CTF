# Rules this program enforces

Written by an engineer, not a lawyer. This describes what the software does and
which rule each behaviour is aimed at. The control operator remains responsible
for the station. Read the actual rule parts before an event, and check whether
anything has changed since this was written.

## The short version

| Rule | What the program does |
| --- | --- |
| 47 CFR 97.119 | Refuses an identification interval above 600 seconds on the amateur service, and puts the call sign on every transmission |
| 47 CFR 97.113(a)(4) | Screens every outbound message and blocks flag strings, base64 blocks, and long hexadecimal strings |
| 47 CFR 95.1751 | Refuses an interval above 900 seconds on the General Mobile Radio Service |
| 47 CFR 95 Subpart E and J | Refuses to enable transmit unless the operator asserts the radio is certified for that service |
| 47 CFR 95.587 | Refuses the Family Radio Service outright |

## Identification

Section 97.119 requires an amateur station to transmit its assigned call sign at
the end of each communication, and at least every ten minutes during one. An
automated announcer is close to the situation that rule was written for, so
identification here is not optional and not configurable away.

The program handles it three ways:

**Trailing.** The call sign rides on the end of a transmission. This is the
default for every announcement, because each announcement is a short, complete
communication.

**Leading.** When a transmission is long enough that it would carry the station
past the interval, the call sign is moved to the front so the deadline is met
before the transmission rather than after it. There is a thirty second margin on
this by default, in `StationIdentifier.margin_s`.

**Standalone.** When the station has transmitted since its last identification
and the net then goes quiet, the controller sends the call sign on its own
before the clock runs out.

The configured interval defaults to 540 seconds, which leaves a minute of margin
against the ten minute limit. The configuration loader refuses anything above the
limit for the service in use, so an illegal interval cannot be started rather
than being caught later.

Identification can be voice, Morse, or both. Morse copies through noise that a
synthesized voice will not, and it is the traditional method for an automatic
station.

## Encoded content

Section 97.113(a)(4) prohibits messages encoded to obscure their meaning. This
matters more here than in most projects, because a capture the flag event is made
of encoded strings. Reading a base64 blob over an amateur frequency is close to
the centre of what that rule addresses.

The resolution is the one the source research document arrived at: the puzzle and
the scoring stay on the computer, and the radio carries plain language about the
state of the net. `netcontrol/compliance.py` enforces that split. It screens every
outbound message and refuses:

- anything shaped like `word{...}`, which is the usual flag format
- base64 looking runs of twenty or more characters with high entropy
- hexadecimal runs of twenty four or more characters
- cipher vocabulary sitting next to a high entropy token

A refusal is logged with the reason and shown on the operator console. The message
is dropped rather than retried, because time will not make it legal.

This screening is off for the simulation and dummy load profiles, where nothing
radiates.

## The Family Radio Service

The source document raised this and reached the right conclusion, so the program
does not offer the option at all. Selecting `service = "frs"` raises an error that
quotes the reason.

Section 95.587 requires a Family Radio Service transmitter to have a non-removable
integral antenna and to be incapable of transmitting outside the FRS channels. A
programmable amateur handheld with a detachable antenna, driven through an external
audio interface, does not meet either requirement. The fact that a radio can be
tuned to those frequencies is not the same as being certified to transmit on them.

The alternatives the program does support: the amateur service with a licensed
control operator, the General Mobile Radio Service with a radio actually certified
for it, or simulation, where nothing radiates.

## The General Mobile Radio Service

Supported, with two conditions. The call sign has to match the format the FCC
issues, and `station.certified_radio` has to be set to true, which is an assertion
by the operator that the radio carries Part 95 Subpart E certification. A common
amateur handheld does not. Identification is required at the end of transmissions
and at least every fifteen minutes under 95.1751.

## Control operator

For any service that radiates, the program refuses to start unless
`station.operator` names a person. That field exists so the log says who was
responsible, and so that starting an automated station is a deliberate act by
somebody rather than a background process nobody owns.

Automatic control of an amateur station has its own rules in Part 97. This program
is built for local control: an operator is present at the console, can see what the
station is doing, and can stop it in one click. Running it any other way is a
decision that needs its own reading of the rules.

## Generated replies

The receive path can generate a reply and put it on the air. Everything above
still applies to that reply, and two more limits are added: a word cap, and the
same content screen. A reply that fails either is refused rather than trimmed
into legality. The default backend is offline and deterministic, and every string
it can produce is written in the source of `netcontrol/ai.py`.

A station that answers automatically needs an operator who can hear what triggered
each reply. That is a judgement about how you run the event, not something the
software can decide.

## Things this program does not check

- whether your licence is current, or covers the frequency in use
- whether the frequency is in an amateur allocation at all
- whether a repeater trustee has agreed to your using their machine
- band plans, coordination, and local practice
- power limits
- anything outside the United States

The station file has a `frequency_label` field. It is a free text note that lands
in the log. Nothing validates it, and nothing can.

## What to keep after an event

The console has a download link that exports the whole event as JSON: every team,
every solve, and every transmission attempt with its timestamp, duration, whether
it was sent, and if not, why it was refused. That file is the record of what the
automated station did, and it is worth keeping.
