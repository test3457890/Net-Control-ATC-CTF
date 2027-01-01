# Connecting the simulator

## What the TRC3000 actually is

TRC Simulators do not publish an API for the TRC3000. Their product pages
describe the fixed base cabinets as running **X-Plane 11 Pro or Prepar3D**, with
the panel hardware appearing to the computer as USB HID controllers driving that
software, and TRC's own Touch Instructor software on top.

So the integration point is not "the TRC3000". It is **whichever flight simulator
your cabinet runs**. Confirm which before configuring anything: ask your
supplier, or look at what is actually running on the simulator computer.

Every adapter here is **read only**. None of them can move the aircraft, change
the weather, or fail a system. An ATC component able to reposition an aircraft
mid-flight is a much larger safety question than one that can only watch, and
this program does not open that door.

## X-Plane 11 and X-Plane 12

Both are supported, with **nothing to choose between them in configuration**.

X-Plane 11 and 12 share the RREF protocol, and almost all the dataref names, but
a few moved between versions. Rather than asking which one you have, the station
subscribes to **every candidate name for every field**. X-Plane silently ignores a
dataref it does not recognise, so the unused subscriptions cost one packet each
and nothing after that. Whichever name resolves is the one that arrives.

The admin portal reports which dataref actually answered for each field, so you
can see what your simulator resolved rather than guessing.

This is the usual case, and it works over a network, so the station does not have
to be the simulator computer.

In X-Plane: **Settings, Data Output**, and make sure network output is enabled.
The station subscribes with `RREF` rather than relying on the checkbox rows,
because `RREF` names each dataref explicitly and does not change meaning when
somebody ticks a different box.

```toml
[simulator]
backend = "xplane"
host = "192.168.1.50"   # the simulator computer
port = 49000            # X-Plane's receive port
listen_port = 49010     # a free port on this machine
rate_hz = 4
stale_after_s = 5.0
```

Datarefs subscribed, in preference order. Where two are listed, both are
subscribed and whichever the simulator recognises answers:

| Field | Preferred | Fallback |
| --- | --- | --- |
| latitude | `sim/flightmodel/position/latitude` | |
| longitude | `sim/flightmodel/position/longitude` | |
| altitude_ft | `sim/cockpit2/gauges/indicators/altitude_ft_pilot` | `sim/flightmodel/misc/h_ind` |
| heading_deg | `sim/cockpit2/gauges/indicators/heading_electric_deg_mag_pilot` | `sim/flightmodel/position/mag_psi` |
| groundspeed_kt | `sim/flightmodel/position/groundspeed` | |
| vertical_speed_fpm | `sim/cockpit2/gauges/indicators/vvi_fpm_pilot` | `sim/flightmodel/position/vh_ind_fpm` |
| on_ground | `sim/flightmodel/failures/onground_any` | |

Groundspeed arrives in metres per second and is converted to knots here.

If a future X-Plane version moves one of these again, add the new name to the
front of that field's tuple in `simulator.py`. Nothing else has to change.

## Prepar3D and Microsoft Flight Simulator

```toml
[simulator]
backend = "simconnect"
```

Windows only. Needs the SimConnect SDK and `pip install SimConnect`, and the
station has to run on the simulator computer. Only simulation variables are
requested; no event is ever transmitted.

## No simulator

```toml
[simulator]
backend = "null"      # reports disconnected honestly
# or
backend = "replay"    # a scripted fictional flight, Demo mode only
replay_scenario = "circuit"   # or "dropout"
```

`null` reports disconnected rather than inventing a plausible aircraft state,
which matters: an ATC component that thinks it knows the altitude when it does
not is worse than one that knows it does not know.

`replay` flies a fictional circuit that repeats about every 95 seconds: parked,
taxi, climb, cruise, descent, taxi. It lets a team rehearse **Simulator phase and
timing** in the flight exercise with no simulator. `dropout` also silences the
feed for fifteen seconds in the cruise, so a crew sees the data go stale, the cue
timeline freeze, and both recover. Test and Live refuse to load it.

Replay data is labelled **SYNTHETIC REPLAY** on the Administration page and in the
exercise state that crews see. It says nothing about whether a cabinet will connect.

## What the ATC component sees

Only this, and nothing else:

```json
{"latitude": 34.65, "longitude": -112.42, "altitude_ft": 5200,
 "heading_deg": 310, "groundspeed_kt": 105,
 "vertical_speed_fpm": 650, "on_ground": false, "age_s": 0.2}
```

Plus a coarse phase derived from it: `parked`, `taxi`, `climb`, `cruise`, or
`descent`.

## Before the first session on a real cabinet

The adapters have been tested against software stand-ins only. **None of this has
been tried on a physical simulator.** Work through these on site and record the
simulator and version:

1. With the cabinet off, confirm the page says it is waiting, not connected.
2. Parked, compare every value on the Administration page with the cockpit.
3. Repeat while taxiing and in flight. Confirm the ground state changes at takeoff and landing.
4. Stop the feed. Confirm the page says stale and the exercise timeline freezes.
5. Restore the feed, then restart the simulator, and confirm the data returns both times.
6. Run the flight exercise from start to reset with an instructor.

## Checking the connection

`netcontrol validate` checks configuration. Start the station and check the
simulator status and aircraft display in the admin panel for the actual connection.
Confirm that a live sample matches the cockpit before starting a linked exercise.

**Status meanings:**

| Status | What it means |
| --- | --- |
| `waiting` | The adapter is listening and has received nothing yet. This is not a connection. |
| `connected` | Samples are arriving. Confirm the update count advances and the values match the cockpit. |
| `stale` | Connected once, nothing recent. Check the simulator is still running. |
| `disconnected` | Nothing configured, or stopped |
| `error` | The adapter failed. The reason is in `last_error` and the log. |

## Troubleshooting

**Status stays `waiting` with X-Plane.** The station can be started before X-Plane, and
asks for data again whenever the feed has been silent for `stale_after_s`. The `RREF` subscription goes to
`host:port`, and X-Plane replies to the port the packet came from. Check the
firewall on both machines, and check `listen_port` is not in use.

**Status goes `stale` during a flight.** Check the simulator and its connection.
The linked scenario waits for fresh ground-state data before advancing, even if
other telemetry fields are still arriving. The [team guide](ATC-CTF-Team-Build-Plan.md)
describes the airborne and ground cue checks.

**Which X-Plane version am I actually talking to?** The admin portal shows
`resolved_datarefs`. A `sim/cockpit2/...` name means the modern dataref answered.
A `sim/flightmodel/misc/h_ind` means the older one did.

**Altitude looks wrong.** Indicated altitude, which follows the
altimeter setting. That is usually what you want for ATC. Use
`sim/flightmodel/position/elevation` if you want true altitude instead.

**SimConnect will not import.** It is Windows only and needs the SDK. Use
`xplane` if the cabinet runs X-Plane, which is the more common case.
