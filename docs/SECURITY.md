# Security, and what it can and cannot do

Read this before deciding how much to rely on the software.

## What is actually enforced

**The band plan is compiled in.** `netcontrol/bands.py` holds 57 channels across
FRS, GMRS, and MURS. There is no configuration field for a frequency, no admin
endpoint that adds a channel, and no code path that accepts a number. A station
file names a channel by key. Anything not in the table is refused with a message
saying what it was.

**No amateur, marine, aeronautical, or public safety frequency exists in the
table.** That is asserted by test, not by inspection, so it stays true as the file
changes.

**Channel and service have to agree.** A GMRS channel cannot be used under MURS,
and the other way round.

**Demo mode cannot key.** The mode is applied during validation and rewrites the
keying backend to null. Every keying backend is tested against it. No combination
of settings in demo mode reaches a transmitter.

**Roles are checked on the server.** Every request. The browser is never trusted
beyond the signed session cookie Flask manages. An operator who guesses the
`/api/admin/channel` URL gets a 403.

**Passwords are scrypt hashes.** Never plaintext, never in the station file,
never returned by any endpoint. Repeated failures lock the account.

**The files that decide legality are fingerprinted.** `bands.py`,
`compliance.py`, and `config.py` are hashed at every start. The hashes appear in
the log and on the admin portal.

## What is not enforced, and cannot be

Being straight about this matters more than the list above.

**This program cannot stop somebody who owns the machine.** It is Python source
on a computer the user controls. Anyone with file access can open `bands.py` in a
text editor and add a channel. No amount of hashing changes that, because the code
doing the checking is the code they can edit.

The integrity hashes make tampering **visible**, not impossible. They are a
tripwire, not a lock. If you need to know whether a station was modified, compare
the hashes on the admin portal against the ones you recorded when you set it up.

**Software cannot make an uncertified radio legal.** This is the important one.
FRS, GMRS, and MURS all require type-certified equipment under Part 95. Tuning a
radio to a legal frequency does not make the radio legal for that service. A
handheld certified only for the amateur service remains an amateur radio whatever
it is tuned to, and 47 CFR 95.587 goes further: an FRS radio must have a
non-removable antenna, so a radio with a detachable antenna cannot be an FRS radio
at all.

`station.certified_radio` is an assertion by the operator, not a check. The program
refuses to transmit until somebody sets it, which puts a person's decision in the
log. That is all it does.

**Nothing here measures your output power.** The channel table carries a limit
because it belongs in the record, not because the software can enforce it.

**Nothing verifies a licence.** GMRS call sign format is checked. Whether the call
sign is real, current, and yours is not.

**Nothing verifies repeater permission.** GMRS repeater inputs are in the table
because they are lawful channels. Using one without the trustee's agreement is not
something software can detect.

## Where the real enforcement lives

**In the radio.** A certified GMRS radio physically cannot transmit outside GMRS.
That is a hardware property, it holds whatever the computer does, and it is not
editable with a text editor.

The combination that is genuinely compliant:

> a type-certified radio for the service you are using, plus these software
> guardrails, plus an operator who understands the rules

The software alone is not, and should not be presented to anyone as though it
were.

## Deploying it where the guardrails matter

For a scored session, create competitor accounts before making the crew pages available. The first account starts enforcing sign-in for that exercise, and each signed-in team is limited to its own submissions, hints, and flight plans. Standings are public. Give access codes to crews privately and use HTTPS when sending credentials over a network.

If competitors will have access to the machine:

1. **Run the station on a machine competitors cannot log into.** Give participants
   only the crew web address and their team credentials. Keep exercise targets
   on a network isolated from the event workstation, with no participant access
   to its Windows account, files or GitHub repository.
2. **Use a certified radio.** Then the band limits hold in hardware.
3. **Keep staff access local.** The server accepts staff sign-ins
   and privileged requests from loopback clients by default. A
   workstation with a loopback listener also accepts only local hostnames
   and addresses in the Host header. If a reverse proxy accepts connections
   and forwards them from loopback, restrict Administration at the proxy.
   An existing `admin.bind_host` setting still loads. For a deployment with
   separately managed remote access, use %ALLOW_REMOTE% for Administrators or
   `admin.allow_remote_operator` for Operators.
4. **Set both passwords.** With none set, the portal refuses everyone rather than
   admitting anyone, but that also means nobody can run the event.
5. **Record the integrity hashes** when you finish configuring, and compare them
   before the event.
6. **Make the install read-only to the account running it** if the platform allows
   it. That raises the effort of editing `bands.py` from trivial to deliberate.

## Incident recovery

Open **Administration → Activity log** to review sign-in outcomes, rejected team selections, web action status, and launcher and station errors. A failed sign-in records the attempted role or known team and the source address. It cannot establish who was using that address. The activity log omits passwords, access codes, answers, cookies, and raw URLs. Routine successful background polls are skipped.

The workstation keeps the newest 20,000 events in `var/audit.sqlite3`. For a standalone server the file is in its configured data directory. Back it up with the station's data if you need longer retention. The log survives a restart and records unexpected station exits when the launcher can observe them. A sudden loss of power or disk access can prevent the final event from being written. Protect backups and use Windows account permissions to restrict file access.

Before a scored event, stop the station and back up its local configuration and data directory to storage controlled by event staff. The default Windows installation keeps these under `%LOCALAPPDATA%\NetControlATC\workstation` with `config` and `var` subdirectories. The backup contains credentials and station records, so restrict access to it. Make a separate copy after the event before starting another one.

If staff access is compromised, stop the station from the Windows launcher. Restarting clears all browser sign-ins. Replace any exposed staff password before restarting. For a compromised crew account, use **Competitor accounts** to replace its access code. This ends the old team sessions and retains scores. Account changes, rehearsal resets, and the full event export require the Administrator password again.

A rehearsal reset changes which run the live standings show. The records from the previous run remain in SQLite and in the station's event export.

## Reporting a problem

If you find a way to reach an unauthorized frequency through configuration, the
web interface, or the API without editing the source, that is a real bug in the
guardrail and worth fixing. A way to do it by editing the source is not a bug, it
is the documented limit above.
