# Security audit

Performed against the running application, not by reading the code hopefully.
Every finding below was demonstrated with a working exploit before it was fixed,
and each fix was verified independently afterwards.

## Findings

### 1. Predictable session signing key. CRITICAL. Fixed.

Earlier versions used a predictable fallback session signing key, which
undermined the integrity of operator and administrator sessions.

Fixed: there is no default key. It comes from `server.secret_key`, or from
`var/session.key`, generated at first start with `O_EXCL` and mode `0600`. A
configured key shorter than 32 characters is refused at startup.

Verified in the original audit: invalid sessions are denied.

### 2. Stored cross site scripting in the operator console. HIGH. Fixed.

`console.js` built the traffic list with `innerHTML` from message text. Message
text can contain anything a competitor typed into the submit form, and the
operator console is the one account that can key a transmitter, so this was a
competitor-to-operator script injection aimed at the highest privilege in the
system.

Fixed: the list is built with `createElement` and `textContent`, and
`replaceChildren` replaces the contents without parsing HTML. A Content Security
Policy of `script-src 'self'` was added as a second layer.

### 3. Unbounded participant input. MEDIUM. Fixed.

A 100,000 character team name was accepted, stored, and would have been read out
over the air. A 200,000 character answer was accepted and stored.

Fixed: `MAX_TEAM` 48, `MAX_ANSWER` 512, `MAX_SAY` 800, control characters
stripped, and `MAX_CONTENT_LENGTH` set so oversized requests are refused at 413
before reaching a handler.

Verified: a 100k name now stores as nothing; a 200k answer returns 413.

### 4. Session cookie missing SameSite. MEDIUM. Fixed.

`HttpOnly` was set, `SameSite` was not, so the cookie was eligible to be sent on
cross site requests.

Fixed: `SameSite=Strict`, `HttpOnly`, `Secure` when `server.https_only` is set,
and a session lifetime of `admin.session_minutes`, default 60.

### 5. No cross site request forgery protection. MEDIUM. Fixed.

A cross origin POST to `/api/stop` succeeded with a session cookie. That endpoint
latches the emergency stop and drops the queue, so a competitor who could get an
operator to load a page could stop the net.

Fixed: `SameSite=Strict` is the first layer. A `before_request` hook rejecting
any state changing request whose `Origin` is not this host is the second.

Verified: cross origin POST returns 403, same origin still returns 200.

### 6. Missing security response headers. LOW. Fixed.

Added `Content-Security-Policy`, `X-Content-Type-Options: nosniff`,
`X-Frame-Options: DENY`, `Referrer-Policy: same-origin`, `Cache-Control: no-store`.

## Checked and found sound

- **Flag disclosure.** No participant endpoint returns a flag or its hash. The
  public view is built by an allowlist, not by removing fields.
- **Rate limited submissions never transmit.** Confirmed: the station stays
  silent rather than announcing each refusal.
- **Role separation.** An operator session is refused at `/admin`,
  `/api/admin/state`, `/api/admin/bands`, and `/api/admin/channel`.
- **Open redirect.** `next=` on login only follows paths beginning with a single
  slash.
- **Passwords.** scrypt, per credential salt, constant time comparison, lockout.
  Never logged, never returned by an endpoint.
- **SQL injection.** Every query uses bound parameters. No string interpolation
  reaches SQL.

## Band restriction bypass attempts

All refused, over HTTP, as an authenticated administrator:

| Attempt | Result |
| --- | --- |
| `146.520` | refused, named as the 2 metre amateur band |
| `462.5625` | refused, not a key, identified as FRS channel 1 |
| `HAM1` | refused, channels are selected by key |
| `MURS1` under GMRS | refused, belongs to another service |
| `156.800` | refused, named as the marine VHF band |
| `frequency_mhz` in the station file | refused, unknown setting |

## AI sandbox

The ATC component is tested against a deliberately hostile backend. Refused:
invented phrases, free prose as an intent, script tags in slots, 500 character
slots, newline injection, reserved squawk codes, out of range headings, missing
slots, and extra slots carrying additional text. A backend that raises is caught
and the station keeps running.

The component has no attribute reaching the transmitter, the configuration, or
the store, which is asserted by test. It is handed a whitelisted context
dictionary of approved keys.

## Limits that remain

Unchanged from `SECURITY.md`, and worth repeating here:

**This does not stop somebody who owns the machine.** The integrity manifest
detects modification of 14 protected files and halts startup in test and live
mode. It is a tripwire, not a lock. The signing key must live where the station
account cannot write it, or the signature proves nothing.

**Software cannot verify equipment certification, licences, output power, or
repeater permission.** Those remain the operator's responsibility.
