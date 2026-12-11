# Net Control master guide

Everything in one place, front to back. Read this first.

---

## 1. What this is

The source research document describes a pipeline:

```
computer program -> text generation -> text to speech -> audio interface
    -> radio -> radio frequency -> receiving radio
```

This is that pipeline, built and working, with the parts the document identified
as open questions actually resolved:

| Question in the document | What was built |
| --- | --- |
| The programming cable is not an audio interface | Four keying backends and four audio backends, none of which is the programming cable, documented in `docs/HARDWARE.md` |
| VOX is a simpler first prototype | Supported and marked as bench only, with the reasons |
| Part 97 requires identification at set intervals | Identification is inside the transmit path with no way around it |
| Family Radio Service is unusable with this radio | Refused at configuration load with the citation |
| Keep the puzzle logic on the computer | Enforced by a content screen that blocks encoded material from going on the air |
| Two way mode is a future step | Receive loop written and tested, not yet started by `serve` |

It is a prototype and a proof of concept. It runs an event, and it is built to show
the pipeline works, not to be a product.

---

## 2. The idea that makes it a radio event

A challenge can carry a `radio_prompt`. That text is read on the air and does not
appear anywhere on the web page.

```yaml
  - id: phonetic-group
    title: Phonetic Group
    requires: [signal-report]
    prompt: >
      Net control will spell a group over the air. Copy it and submit what you
      heard.
    radio_prompt: >
      Copy the following group. I spell. Kilo, India, Lima, Oscar, Hotel,
      Echo, Romeo, Tango, Zulu.
    flag: "kilohertz"
```

A team that is not listening cannot solve that. Without this, a radio attached to a
capture the flag event is a sound effect. With it, the radio is the only channel
that carries part of the challenge, and the skills the event teaches are the ones a
radio actually demands: copy under noise, use the phonetic alphabet, wait your turn
on a directed net.

The example challenge file has eight tasks, five of them read on the air, with a
dependency chain so tasks are released in order.

---

## 3. Five minutes to a working demonstration

```bash
python -m pip install -e ./src
python -m netcontrol init .
python -m netcontrol validate --config config/station.toml
python -m netcontrol selftest --config config/station.toml
```

`selftest` runs a whole scripted net with no radio attached and writes every
transmission to `var/transmissions` as a WAV file. Play them. That is what the
event will sound like.

Then run it:

```bash
python -m netcontrol serve --config config/station.toml
```

Three links are printed. Open the message form in one window and the console in
another, submit an answer, and watch the announcement queue up.

With no speech engine installed you get the tone fallback, which beeps rather than
talks. Install `espeak-ng` for speech, or `piper` for speech that survives a narrow
band radio.

---

## 4. Going on the air

Four steps, in this order, and none of them is optional.

**Step one: build the interface.** See `docs/HARDWARE.md`. A resistive pad into the
microphone input, and a transistor or a CM108 pin for keying. The programming cable
does neither of these things.

**Step two: edit the station file.** Three edits, marked `GO ON THE AIR` in the
generated `config/station.toml`:

```toml
[station]
service  = "amateur"        # 1 of 3
callsign = "YOUR CALL"
operator = "Your Name"
frequency_label = "146.520 simplex"

[transmit]
enabled  = true             # 2 of 3

[ptt]
backend = "cm108"           # 3 of 3
port    = "/dev/hidraw2"
```

`netcontrol validate` will refuse the configuration if any of it is illegal for the
service you chose, with a citation for the rule.

**Step three: set deviation.** Antenna off, dummy load on, second receiver nearby.

```bash
netcontrol tone --seconds 10
```

Lower `audio.output_gain` until the tone is clean, then lower it a little more.
This is the step everyone skips and it is the one that makes the difference between
a station people can copy and one they cannot.

**Step four: arm it.** Even with everything above done, the station will not
transmit until the operator presses Arm on the console. Every session.

---

## 5. Safety and the reasoning behind it

A program that keys a transmitter can do things a normal program cannot: hold a
shared channel open, interfere with people who are not part of the event, and
damage the radio. So the design assumes it will fail and asks what happens then.

**Layered, so no single failure puts a signal out.** The master switch in the
station file, the run time arming, the interlock, the keying driver, and the
watchdog are five independent things.

**The default is inert.** A fresh configuration has null keying, so nothing can be
keyed. The full pipeline still runs and writes to files, which is what makes the
dry run a real rehearsal.

**Refusals are data, not exceptions.** Every refused transmission is recorded with
its reason and shown on the console. The net keeps running.

**The watchdog is in the driver, not the caller.** A timer thread inside
`PttController` force unkeys after a hard ceiling, and an interpreter exit hook
unkeys on the way out. If the audio layer hangs while keyed, the radio still drops.

**The interlocks:**

| Interlock | Default | What it prevents |
| --- | --- | --- |
| Master enable | off | Accidental transmission |
| Arming | required | An unattended station |
| Length ceiling | 60 s | A runaway announcement |
| Minimum gap | 1.5 s | Nobody being able to break in |
| Duty cycle | 30 percent of 10 minutes | Hogging the channel, cooking the finals |
| Emergency stop | latched | Everything, immediately |
| Watchdog | 90 s | A stuck key |

**Rate limited guesses are silent.** The first thing anyone writes at a capture the
flag event is a script that posts a wordlist at the submit endpoint. Over the air
that becomes a station transmitting continuously. So the scoreboard rate limits per
team, and a rate limited submission never produces a transmission at all.

---

## 6. Legality, in brief

Full treatment in `docs/LEGAL.md`. The three that shaped the code:

**Identification.** 47 CFR 97.119 requires the call sign at the end of each
communication and at least every ten minutes during one. Identification is part of
the transmit path here, not a feature. It trails every transmission, it moves to
the front when a transmission would cross the deadline, and a standalone
identification goes out when the net is quiet and the clock runs down. The
configuration loader refuses an interval above the limit for the service.

**Encoded content.** 47 CFR 97.113(a)(4) prohibits messages encoded to obscure
their meaning. A capture the flag event is made of encoded strings, so this is a
real tension rather than a theoretical one. It is resolved the way the source
document proposed: the puzzle stays on the computer and the radio carries plain
language. `compliance.py` enforces it by screening every outbound message and
refusing flag strings, base64 blocks, and long hexadecimal strings.

**Family Radio Service.** Refused outright. 47 CFR 95.587 requires an integral non
removable antenna and a transmitter incapable of operating outside the FRS
channels. A programmable handheld on an external interface is neither.

---

## 7. How the code is organised

Detail in `docs/ARCHITECTURE.md`. The short version:

One background thread owns the transmitter. The web server, the console, and the
command line hand it messages and never touch the radio. That is why two
announcements cannot key at once.

`Transmitter.transmit()` is the only path to the radio, and it always does the same
nine things: make the text readable, screen the content, synthesize, place the
identification, assemble and set level, check the interlock, key and play and
unkey, account for the emission, return a record.

Every hardware touching class has a null implementation, which is why the whole
test suite runs on a machine with no sound card, no serial port, and no speech
engine.

---

## 8. Writing challenges

```yaml
challenges:
  - id: signal-report          # unique, used in dependencies
    title: Signal Report       # spoken on the air, keep it short
    category: procedure
    points: 100
    requires: [check-in]       # released only after this is solved
    unlocks: [phonetic-group]  # optional, documents the chain
    prompt: >                  # shown on the web page
      Net control will read this task over the air.
    radio_prompt: >            # read on the air, never shown
      Give me a readability and strength report ...
    flag: "57"                 # hashed at load, never held in plaintext
    max_attempts: 0            # 0 means unlimited
    hints:
      - text: Readability runs one to five.
        cost: 10
```

Use `flag_regex` instead of `flag` when several answers should count. Use
`flag_sha256` to keep the plaintext out of the repository entirely.

Three rules for anything that goes on the air:

1. Say it once, then say it again. People are copying by hand.
2. Keep it under about twenty seconds. Attention over a handheld is short.
3. Never put a flag value in a `radio_prompt`. The content screen will refuse it,
   and reading it aloud would hand it to every team at once.

`netcontrol validate` screens every `radio_prompt` for you and fails if one would
be refused. Then run `netcontrol selftest` and listen. Anything that does not
survive being heard once needs rewriting.

---

## 9. The two interfaces

Two audiences, two designs, on purpose.

**Participants get a message blank.** Manila card, ruled boxes with small legends,
typed in monospace, with a result that lands like an ink stamp. It is modelled on
the printed form an operator fills in by hand, because that is what the task
actually is: filing a message. It shows nothing about the transmitter, because a
participant uses the briefing to decide when to listen for an announcement and
when to watch the crew page for a Demo cue.

**The operator gets a front panel.** Dark housing, engraved legends, a backlit
display, and one lamp that dominates everything else. The lamp answers the only
question that matters at a glance, which is whether the station is keyed right now.
Under it, the identification clock drains toward zero and turns amber then red.
Every control is reachable without scrolling, because the moment you need the
emergency stop is not the moment to go looking for it.

---

## 10. Verification

```bash
python -m pytest -q
```

The suite requires no hardware and covers configuration and compliance rules, audio
helpers, phonetics, content screening, interlocks, the identification timer, keying
and the watchdog, the transmit pipeline, challenge loading and scoring, message
construction and priorities, generated replies and their guards, the receive loop,
the controller queue and its retry behaviour, the web layer, and the command line.

Timing is tested with an injected clock rather than sleeps, so the suite does not
fail on a loaded machine.

---

## 11. Where to take it next

**Close the loop.** `net/listener.py` has the receive loop, the half duplex
interlock, and the minimum gap, and all of it is tested against a null audio source
and a null recognizer. What is missing is starting it from `serve` and pointing it
at a real sound card. That is the two way mode the source document sketched, and it
is the obvious next piece. It also raises a question worth answering before
switching it on: a station that answers automatically needs an operator who can
hear what triggered each reply.

**Morse and digital challenges.** `wavtools.morse()` already generates code audio
at any speed. A challenge that sends a group in Morse and asks for the plaintext is
a few lines away.

**Direction finding.** A second low power transmitter and a hidden location turns
this into a fox hunt with the scoring already built.

**Multiple stations.** Nothing in the design assumes one transmitter. Two stations
on different frequencies, with tasks that require both, would be a larger event
without much new code.

---

## 12. Quick reference

```bash
netcontrol validate                    # is it legal and does it parse
netcontrol doctor                      # what does this machine have
netcontrol devices                     # sound cards, serial ports, hidraw nodes
netcontrol phonetics "text"            # how will this sound
netcontrol say "text"                  # send one message
netcontrol identify                    # send the call sign now
netcontrol tone --seconds 10           # set deviation
netcontrol selftest                    # whole net, no radio
netcontrol serve                       # run the event
netcontrol init .                      # starter configuration files
```

Flags: `--config` picks the station file, `--arm` arms without the console,
`--fast` skips real time waits. All three work before or after the subcommand.

| File | What it holds |
| --- | --- |
| `config/station.toml` | The station: service, call sign, keying, audio, limits |
| `config/challenges.yaml` | The event |
| `var/netcontrol.sqlite3` | Teams, solves, submissions, station log |
| `var/transmissions/` | Every transmission as a WAV file |
| `var/speech-cache/` | Synthesized audio, cached by content |
