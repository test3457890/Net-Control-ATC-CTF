# Building the interface

The computer has to do two separate things: put audio into the radio's microphone
input, and key the transmitter. Those are two different circuits and they fail in
different ways.

Verify every pin against your own radio's manual with a meter before you connect
anything. Connector conventions vary between models and between production runs of
the same model, and a wrong guess puts a sound card output across a microphone
bias line.

## The programming cable is not an audio interface

Worth stating plainly, because it is the first thing everyone tries. A USB
programming cable presents a serial port and talks to the radio's configuration
memory. That is what CHIRP uses. It does not carry transmit audio and it does not
give you a push to talk line. It is the right cable for loading channels and the
wrong cable for this project.

## Option one: VOX, for the bench only

Plug the sound card output into the microphone input through a pad, turn VOX on in
the radio, and the radio keys itself when it hears audio.

Set `ptt.backend = "vox"`.

It works, it needs no electronics, and it is how to prove the pipeline in an
afternoon. It is also unacceptable for anything real:

- the first syllable is always clipped while VOX decides
- any sound the computer makes will transmit, including a notification
- the computer cannot stop the radio, so the software watchdog protects nothing
- VOX hang time adds dead air to the end of every transmission

Use it to hear the thing work. Do not run an event on it.

## Option two: serial keying

A USB serial adapter's request to send or data terminal ready line drives a small
transistor that grounds the radio's push to talk line.

```
  RTS  ----[ 4.7k ]----+---- base, NPN small signal transistor
                       |
                     [ 10k ]           collector ---- radio push to talk line
                       |               emitter ------ common ground
                      GND
```

Notes that matter:

- a real serial port swings negative on the idle line, so put a diode in series
  with the base, or clamp it, unless you are certain the adapter is 0 to 5 volts
- the 10k resistor from base to ground keeps the transistor off while the port is
  unopened
- the radio's ground and the computer's ground end up connected here, which is
  where hum comes from, see the isolation note below

```toml
[ptt]
backend = "serial_rts"   # or serial_dtr
port = "/dev/ttyUSB0"
```

Find the port with `netcontrol devices`.

## Option three: CM108 style sound card keying

This is what commercial digital mode interfaces do, and it is the cleanest answer.
Several USB audio chips expose a general purpose output pin, and the convention is
that pin 3 drives push to talk. One USB device then carries both the audio and the
keying, so there is one cable and one ground reference.

```toml
[ptt]
backend = "cm108"
port = "/dev/hidraw2"
cm108_bit = 3
```

Find the node with `netcontrol devices`, which lists every hidraw device and
whether it is writable. On Linux you need a rule so the node is writable without
root. Put this in `/etc/udev/rules.d/90-netcontrol.rules`, using the vendor
identifier your device actually reports:

```
SUBSYSTEM=="hidraw", ATTRS{idVendor}=="0d8c", MODE="0660", GROUP="plugdev"
```

Then `sudo udevadm control --reload-rules && sudo udevadm trigger`, and make sure
your user is in that group. If the program reports a permission error on the
hidraw node, this is the step that was missed.

The driver writes a five byte report where one byte selects the pin and the next
sets its level. That is the whole protocol.

## Option four: a single board computer pin

```toml
[ptt]
backend = "gpio"
gpio_pin = 23
```

Needs `gpiozero`. Same transistor circuit as the serial option. Convenient if the
station is already a Raspberry Pi.

## Audio into the radio

This is where most stations go wrong, and the failure is always the same.

A sound card output is on the order of a volt. A handheld microphone input expects
a few millivolts. Connecting them directly overdrives the modulator, and the
receiving station hears audio that is loud, buzzy, and hard to copy. That is over
deviation, and no amount of software gain fixes it because the distortion happens
in the radio.

Use a resistive pad. Something in this shape:

```
  sound card out ----[ 10k ]----+---- microphone input
                                |
                             [ 100R ]
                                |
                               GND ---- radio ground
```

That is roughly forty decibels of attenuation, which is the right neighbourhood.
Then set the rest by ear:

1. put a second receiver nearby, tuned to the frequency, volume low
2. run `netcontrol tone --seconds 10`
3. listen to the tone on the second receiver
4. lower `audio.output_gain` in the station file until the tone is clean
5. lower it a little more

The default of 0.35 is conservative on purpose. Speech is normalized before the
gain is applied, so this setting stays valid when you change voices.

A one to one isolation transformer between the sound card and the pad breaks the
ground loop and removes hum. Worth the few dollars.

## Audio out of the radio, for the receive path

Only needed if you enable the listening half. Take the radio's speaker output into
the sound card input, through a pad, because a speaker output is also far too hot
for a line input. Set `audio.input_backend = "sounddevice"`.

Turn the squelch up so the recognizer is not fed open channel noise for hours. The
transmission splitter in `netcontrol/speech/stt.py` assumes a hard squelch edge,
which is what makes silence gating work.

## A Kenwood style two plug connector

Many handhelds use two plugs on one moulded body, a 3.5 millimetre and a 2.5
millimetre, spaced so they land in the two jacks together. The larger one is
generally speaker audio and the smaller carries microphone audio and the push to
talk line, with the sleeves common.

Do not take that as a wiring diagram. Check your model's manual, then confirm with
a meter: identify ground, then find which contact keys the radio when you short it
to ground through a resistor of a couple of kilohms. Work with the antenna off and
the radio on a dummy load while you are probing.

## Parts that make the difference

- ferrite on both ends of the audio cable, because a transmitter sitting next to a
  laptop will get radio frequency energy back into the audio line
- keep the handheld and its antenna away from the computer, a metre helps a lot
- a dummy load for every bench test that involves keying
- a second receiver, which is the only way to know what you actually sound like

## Bench checklist before an event

1. `netcontrol doctor` and confirm the speech engine, the sound card, and the
   keying device are all found
2. antenna off, dummy load on
3. `netcontrol tone` and set the gain by ear on the second receiver
4. `netcontrol identify` and confirm the call sign is readable
5. `netcontrol selftest` and listen to the whole net from `var/transmissions`
6. unplug the sound card mid transmission and confirm the station recovers
7. hold the emergency stop while a transmission is in progress and confirm the
   radio drops immediately
