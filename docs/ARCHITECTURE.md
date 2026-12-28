# Architecture

## The shape of it

```
  netcontrol/
    config.py          station file, service profiles, load time validation
    compliance.py      content screening and the session preflight
    ai.py              generated replies, capped and screened
    station.py         builds the object graph
    scenario.py        Demo cue timing, operator controls, release and run IDs
    exercise_packs/    fictional challenge sets for the three Demo exercises
    cli.py             command line
    errors.py

    ctf/
      challenges.py    challenge model, YAML loading, dependency graph
      scoring.py       judges submissions, rate limits, hints
      store.py         SQLite: teams, solves, submissions, station log

    speech/
      phonetics.py     phonetic alphabet, voice procedure, readability
      tts.py           text to speech, five engines and a fallback
      stt.py           speech to text and silence gating, optional

    radio/
      wavtools.py      standard library audio: gain, concat, tones, Morse
      audio.py         output sinks and capture
      ptt.py           keying drivers, watchdog, exit hook
      interlock.py     arming, emergency stop, length, duty cycle, spacing
      station_id.py    identification timer and placement
      transmitter.py   the transmit pipeline

    net/
      messages.py      what net control says, and message priorities
      controller.py    queue, worker thread, retries, identification watchdog
      listener.py      the receive loop and the half duplex interlock

    server/
      app.py           Flask: participant form, scoreboard, console API
      templates/       message blank for participants, panel for the operator
      static/
```

## The rule that shapes everything

One thread owns the transmitter. The web server, the console, and the command line
hand messages to the controller and never touch the radio. That is why two
announcements cannot key at once, and why the interlock only has to reason about a
single caller.

Every score belongs to a run. Inside a run a team is stored as `@<run id>/<name>`.
The timed runner makes an ID at each Start. A self-paced exercise keeps its ID in
the database, so a restart resumes it and a reset replaces it. A database that has
never been reset has no ID and keeps its plain team names.

In Demo mode `FileSink` numbers its recent WAV files and the crew page plays them by
number. Test and Live stations offer nothing to play.

The automatic exercise runner reads simulator state through the adapter and
publishes screen cues on its own timeline. It uses fresh ground-state data for
linked flight-phase transitions. The scoreboard gates cards by both the
released cue and prerequisites, and stores standings under the current run ID.
The instructor uses the cabinet's native controls for cockpit changes.

## The transmit path

`Transmitter.transmit(message)` is the only way audio reaches the radio. It does
the same nine things in the same order, every time.

1. **Readability.** `phonetics.readable()` finds tokens a listener could not copy
   by ear and adds "I spell" plus the phonetic spelling.
2. **Content screen.** `compliance.screen()` checks the text against the rules of
   the service in use. Flag strings and encoded blocks are refused here.
3. **Speech.** The synthesizer produces a WAV, cached by content hash.
4. **Identification placement.** `StationIdentifier.plan()` decides whether the
   call sign leads, trails, or both.
5. **Assembly.** Identification, voice, optional roger beep, and silences are
   concatenated, normalized, then the output gain is applied.
6. **Interlock.** `Interlock.check()` decides whether a transmission of that length
   may start now.
7. **Keying.** Key, wait for the transmitter to settle, play, wait, unkey. The
   context manager guarantees the unkey.
8. **Accounting.** The emission is recorded for the duty cycle window, and the
   identification clock is reset if the call sign went out.
9. **Record.** A `TransmissionRecord` describes exactly what happened.

Steps two, four, and six can refuse. A refusal is returned as data rather than
raised, because the console has to show the operator what did not go out and why,
and the net has to keep running.

## Refusals

The controller treats them in two groups.

**Retryable**, because time alone fixes them: `too_soon`, `duty_cycle`, `held`.
These go on a deferred list with a delay and come back. Six attempts, then the
message is dropped and logged.

**Terminal**, because retrying changes nothing: `content_policy`, `too_long`,
`speech_failed`, `not_armed`, `emergency_stop`, `not_enabled`. Dropped immediately
and logged.

The two sets are asserted disjoint in the tests, because a reason that fell into
both would either loop forever or be dropped when it should not be.

## Why validation happens at load time

Anything that would make a transmission illegal is checked when the configuration
is read, not when the transmitter fires. If a `Config` object exists, its operating
parameters have already been checked against the profile for the radio service in
use.

That means an identification interval above the limit, a missing call sign, a
missing control operator, or an uncertified radio on a service that requires one,
are all startup errors with a citation attached, rather than runtime surprises
fifteen minutes into an event.

Relative paths in a station file resolve against that file, not against the
working directory, so a generated configuration works from anywhere.

## Why the default configuration is inert

`transmit.enabled` is false, the keying backend is `null`, and audio goes to files.

The master switch guards radiating. A station whose keying backend is `null` cannot
key anything, so the pipeline is allowed to run and write audio to disk: that is
what makes the dry run a real rehearsal rather than a stub. The moment the keying
backend is anything that can actually key a radio, `transmit.enabled` has to be set
by hand, and the operator still has to arm the station at run time.

## Hardware abstraction

Every hardware touching class has a null implementation that records what it would
have done:

| Interface | Real | Null |
| --- | --- | --- |
| `PttBackend` | serial, CM108, GPIO | `NullPtt`, `VoxPtt` |
| `AudioSink` | sounddevice, command | `FileSink`, `NullSink` |
| `AudioSource` | sounddevice | `NullSource` |
| `Speaker` | piper, espeak, say, pyttsx3 | `tone` |
| `Recognizer` | whisper, vosk | `NullRecognizer` |

The tone speech backend deserves a note. It beeps each word at a pitch derived from
the word, at the configured words per minute. It is not intelligible, but it
produces audio of roughly the right duration, which is what the interlocks and the
identification timer actually care about. That is why the whole test suite runs on
a machine with no audio stack at all.

## Testing approach

The automated suite runs without hardware.

- timing is tested with an injected clock, not with sleeps, so the suite does not
  fail on a loaded machine
- the controller is driven by calling `_tick()` by hand, with one test for the
  thread itself
- the web layer is tested with the controller stopped, so announcements pile up in
  the queue where a test can inspect them
- the example challenge file is checked to make sure no `radio_prompt` would be
  refused by the content screen
- the shipped example station file is loaded and asserted inert

## Things left undone

- the receive loop is written and tested but is not started by `serve`, so the two
  way version in the source document is a next step rather than a finished feature
- participants need only a team name until an administrator creates the first
  competitor account, after which every crew signs in
- the scoreboard polls rather than pushing, which is fine at this scale
- `init` copies the example files from the checkout, so an installed wheel would
  need the examples packaged as data files
