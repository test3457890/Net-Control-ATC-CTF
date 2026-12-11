# For developers

## Getting a working checkout

```bash
python3 install/bootstrap.py --dev
source .venv/bin/activate
python -m pytest -q
```

The automated suite runs without hardware. Use the
[independent verification brief](VERIFICATION.md) to record results and separate
software checks from on-site simulator and headset checks.

## The shape of the code

See `docs/ARCHITECTURE.md` for the module map. The four things worth knowing
before changing anything:

**One thread owns the transmitter.** The web server, the console, and the command
line hand messages to `NetController` and never touch the radio. Do not add a
second path to the transmitter.

**`Transmitter.transmit()` is the only way audio reaches the radio.** It always
does the same nine steps in the same order. If you need audio to go out, route it
through there rather than around it.

**`bands.py` is the single source of truth for what may be tuned.** `config.py`
derives its service rules from it. There is no second table.

**Refusals are data, not exceptions.** A refused transmission returns a
`TransmissionRecord` with a reason. The net keeps running and the console shows
what did not go out.

## Changing the band plan

This is the part to be careful with, so it is deliberately awkward.

The channel table is compiled into `netcontrol/bands.py`. There is no
configuration file that adds channels, and adding one would defeat the purpose of
the design.

To add a channel that is genuinely lawful for a service already supported:

1. Add the `Channel` to the right builder function in `bands.py`.
2. Cite the rule in a comment.
3. Run `python -m pytest tests/test_bands_modes_auth.py`. The tests assert that no
   channel lands in an amateur, marine, or aeronautical band, and that per-service
   counts are what the CFR says. If your addition is wrong, they fail.
4. Update the expected counts in
   `test_the_channel_set_is_the_expected_size` **only if** you have verified the
   new count against the CFR. Changing that number to make a test pass is exactly
   the mistake the test exists to catch.
5. Record the new `netcontrol bands --verify` hash, because every deployment's
   integrity fingerprint changes.

To add a whole service, add a `Service` to `SERVICES`, decide whether it belongs in
`PUBLIC_SERVICES`, and add its channels. Think hard before putting anything
licence-by-examination into the public list.

**Do not add amateur channels.** The amateur service is enabled as a service by
`admin.allow_amateur`, but the band plan deliberately contains no amateur
frequencies, and `test_unlocking_amateur_does_not_unlock_amateur_frequencies`
asserts that. Amateur band edges are wide, band plans are local convention rather
than rule, and a table of them would give false confidence. An amateur operator
running this should use the amateur service knowingly, on a station they control.

## Testing conventions

- **No sleeps for timing.** Inject a clock. `FakeClock` in the test modules shows
  the pattern. Tests that sleep fail on loaded machines.
- **Drive the controller with `_tick()`.** One test covers the thread itself.
- **The web layer is tested with the controller stopped**, so announcements pile
  up in the queue where a test can inspect them.
- **Every hardware class has a null implementation.** Use it. No test should need
  a sound card.
- **Test the refusal, not just the success.** Most of the value in this codebase
  is in what it declines to do.

## Adding an announcement

Put the phrasing in `net/messages.py`, so the voice of the station stays in one
file and can be reviewed like a script. Give it a priority from the four constants
there. Then add a test asserting what it says.

Remember it will be heard once, over a handheld speaker, in a room with people
talking. `netcontrol phonetics "your text"` shows how it will sound.

## Adding a keying backend

Subclass `PttBackend` in `radio/ptt.py`, implement `key`, `unkey`, and `close`,
and register it in `build_backend`. Add its name to `PTT_BACKENDS` in `config.py`
or the loader will refuse it.

`PttController` already provides the watchdog and the exit hook, so a backend only
has to drive one line. Never let `unkey` raise.

## Releasing

1. `python -m pytest -q`
2. `netcontrol bands --verify` and check the table against the current CFR
3. `netcontrol validate` against a real station file
4. `netcontrol selftest` and **listen to the audio**
5. Bump the version in `pyproject.toml` and `netcontrol/__init__.py`
6. Record the integrity hashes in the release notes so deployments can compare

## Things deliberately not done

- No plugin system for band plans. A plugin system would be a supported path to
  unauthorized frequencies.
- No remote administration beyond loopback by default.
- No participant authentication. A team name is right for a room where everyone
  can see each other and wrong for anything else.
- No attempt at tamper-proofing. See `docs/SECURITY.md` for why that would be a
  claim the software cannot back.
