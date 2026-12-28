# Running an event

For a session with no hardware, follow [Start Here](../START_HERE.md). The rest of
this page is mostly about events that use a real radio.

For the four built-in Demo exercises, use the
[team start-up and acceptance guide](ATC-CTF-Team-Build-Plan.md). These runs use
the Automatic exercise controls and the crew page cue display.

## The day before

Write the challenges. Decide which ones are read on the air, because that is the
decision that makes the radio matter. A good ratio is about half.

```bash
netcontrol validate
```

This checks the station file, runs the compliance preflight, and lists every
challenge with its dependencies and whether it has a `radio_prompt`. It warns if
no challenge uses one, because then the radio is decoration. It also screens every
`radio_prompt` and fails if one would be refused on the air, so that is found now
rather than fifteen minutes into the event.

Then listen to the whole net before anyone else hears it:

```bash
netcontrol selftest
```

Play the files in `var/transmissions`. This is where you find out that a task
prompt is ambiguous when spoken, that a team name is unintelligible over a handheld
speaker, or that an announcement is forty seconds long.

Rewrite anything that does not survive being heard once.

## Setting up

1. Radio on a dummy load, antenna off.
2. `netcontrol doctor`. Confirm the speech engine, the sound card, and the keying
   device are all present.
3. `netcontrol tone --seconds 10`, listen on a second receiver, and set
   `audio.output_gain` by ear. See `docs/HARDWARE.md`.
4. `netcontrol identify`. If you cannot copy the call sign on the second receiver,
   neither can anyone else.
5. Antenna on. Listen to the frequency before you use it.
6. `netcontrol serve`.

Give the printed Message form link to participants. Operators and administrators
sign in with their assigned role passwords.

## The console

Everything the operator needs is on one screen without scrolling.

**The lamp** is the only thing readable from across the table. Red means the
transmitter is keyed right now.

**The identification clock** drains toward zero. Amber under a minute, red when
overdue. If it goes red and stays red, the station is not identifying and you
should stop and find out why.

**Arm transmitter** is the switch that lets the station key the radio. It has to
be pressed every session. Nothing goes on the air before it.

**Hold net** stops transmissions without dropping anything. The queue keeps filling
and everything goes out when the hold is released. Use it when somebody else needs
the frequency, or when you want to talk on the microphone yourself.

**Emergency stop** latches the station off, unkeys immediately, and drops
everything queued. Recovering takes a deliberate re-arm. Use it and think
afterwards.

**Clear queue** drops pending traffic without stopping the station. Use it when the
queue has built up a backlog of results that are no longer interesting.

**Say something as net control** transmits typed text at control priority. This is
how you answer a question, correct something, or make an announcement the
challenges do not cover.

**Download the log** exports the whole event as JSON.

## The net script

The station opens the net, announces results as they come in, reads tasks to the
teams that unlock them, reads standings on request, and closes the net. Closing is
deliberately the lowest priority message in the system, so anything already queued
goes out first.

A workable shape for a two hour event:

| Time | What happens |
| --- | --- |
| Minus ten minutes | Arm the station, open the net, take check ins |
| Zero | First tasks released |
| Every twenty minutes | Read the standings |
| Minus fifteen minutes | Say that fifteen minutes remain |
| End | Close the net, then download the log |

## Voice procedure for participants

Put this on the briefing sheet:

- wait for your team name before you transmit
- say your team name, then your message, then "over"
- spell anything that must be copied exactly, using the phonetic alphabet
- if you did not copy it, ask for "say again"

`netcontrol phonetics "your text"` shows how any string will be spoken, which is
useful when writing the briefing.

## When something goes wrong

**The station is transmitting and will not stop.** Emergency stop on the console.
If that does not work, unplug the interface cable from the radio. If that does not
work, turn the radio off. Do that first and diagnose second.

**Nothing is going out.** Check the lamp caption on the console. It names the
reason: not armed, on hold, transmit disabled in the station file, or emergency
stop latched. The traffic list shows refusals with a reason beside each one.

**Everything is refused with "duty_cycle".** The station has been talking too much.
This limit applies in Test and Live only, because Demo has no transmitter to protect.
Wait, or raise `transmit.duty_max_ratio` if the channel and the radio can take it.
Consider whether the event is announcing too much.

**Everything is refused with "too_soon".** Traffic is arriving faster than
`transmit.min_gap_s` allows. These are retried automatically, so a short burst
sorts itself out. A sustained one means the event is generating more announcements
than the channel can carry.

**Audio is loud but nobody can copy it.** Over deviation. Lower
`audio.output_gain`. See `docs/HARDWARE.md`.

**A message was refused with "content_policy".** Something in a challenge prompt
looks like encoded material. Rewrite the prompt in plain language. The detail on
the console names which pattern matched.

**Speech has stopped working.** Check `netcontrol doctor`. If the engine has gone
away, the station keeps running and refuses transmissions with "speech_failed"
rather than keying up silently.

**A crew missed a task that is read on the air.** Anything sent before the station
was armed is dropped, not saved. Arm it, then have the crew select **Say again** on
the task, or check in again to hear every open task.

## After the event

Download the log from the console. It contains every team, every solve, and every
transmission attempt with a timestamp, a duration, and the refusal reason where
there is one. Keep the WAV files in `var/transmissions` too. Between the two you
can reconstruct exactly what the station did and when, which is worth having if
anyone ever asks.
