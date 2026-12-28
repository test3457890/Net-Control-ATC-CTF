"""The web front end.

Two audiences, two designs. Participants get a message blank, because the task
is filing a message and the form should look like the thing it is. The operator
gets a front panel, because the only question that matters at a glance is
whether the station is keyed right now.
"""

from __future__ import annotations

import functools
import hmac
import ipaddress
import os
import secrets
import sqlite3
import stat
import threading
import time
from datetime import timedelta
from pathlib import Path

from flask import (
    Flask,
    Response,
    g,
    got_request_exception,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)

from .. import auth as authmod
from .. import audit, bands, modes, resilience
from .. import flightplan as fp
from ..ctf import scoring
from ..ctf.store import RUN_KEY
from ..net import messages as msg
from ..radio.audio import FileSink
from ..simulator import CONNECTED

ROLE_KEY = "netcontrol_role"


def _is_loopback(host: str | None) -> bool:
    if not host:
        return False
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return (getattr(address, "ipv4_mapped", None) or address).is_loopback


def _session_key(cfg) -> bytes:
    """The signing key for session cookies.

    Order: the station file, then a generated file beside the database. Never a
    constant, because a constant here is an authentication bypass.
    """
    configured = (cfg.server.secret_key or "").strip()
    if configured:
        if len(configured) < 32:
            raise ValueError(
                "server.secret_key is too short to sign sessions with. Use at "
                "least 32 characters, or leave it empty and let one be generated."
            )
        return configured.encode("utf-8")

    path = cfg.data_path / "session.key"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        return path.read_bytes()

    key = secrets.token_bytes(48)
    # Create it unreadable to anyone but the owner, before anything is written.
    handle = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(handle, key)
    finally:
        os.close(handle)
    from .. import platformsupport

    platformsupport.restrict_to_owner(path)
    return key


#: Nothing a participant sends needs to be long. These caps stop a single
#: request filling the database, and stop a 100,000 character team name being
#: read out over the air.
MAX_TEAM = 48
MAX_ANSWER = 512
MAX_SAY = 800


def clean(value, limit: int) -> str:
    """Trim, cap, and strip control characters from anything a user sent."""
    text = str(value or "").strip()[:limit]
    return "".join(ch for ch in text if ch.isprintable() or ch == " ").strip()


def create_app(cfg, controller, scoreboard, store, authenticator=None,
               plans=None, atc=None, simulator=None, station=None, desktop_instance=None,
               activity=None) -> Flask:
    app = Flask(__name__)
    scenario = scoreboard.scenario
    repeated_at: dict[str, float] = {}
    repeat_lock = threading.Lock()
    journal = activity if activity is not None else audit.Journal(cfg.data_path)

    @app.get("/favicon.ico")
    def favicon():
        return app.send_static_file("netcontrol-app.ico")

    # The session cookie is what carries the admin role, so a predictable key is
    # a full authentication bypass: anyone who knows it can mint an admin
    # session without a password. There is no default. The key comes from the
    # station file, or from a file created at first start with owner only
    # permissions, and is never a constant in the source.
    app.secret_key = _session_key(cfg)

    app.config.update(
        EVENT_NAME=cfg.server.event_name,
        # Signed cookies only, not readable by script, not sent cross site, and
        # short lived so an unattended console does not stay privileged.
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_SECURE=cfg.server.https_only,
        PERMANENT_SESSION_LIFETIME=timedelta(minutes=cfg.admin.session_minutes),
        MAX_CONTENT_LENGTH=cfg.server.max_request_bytes,
    )
    host = cfg.server.host
    if _is_loopback(host) or host.lower() == "localhost":
        address = f"[{host}]" if ":" in host else host
        app.config["TRUSTED_HOSTS"] = ["localhost", "127.0.0.1", "[::1]", address]

    @app.context_processor
    def workstation_context():
        return {"station_mode": cfg.mode_spec, "station_exercise": cfg.exercise,
                "competitor_team": competitor_team()}

    # --------------------------------------------------------- access control
    #
    # Two roles. The operator runs the net. The admin can additionally change the
    # channel, the mode, and the station settings. Both are checked on the server
    # for every request. Nothing here trusts a value sent by the browser beyond
    # the signed session cookie Flask itself manages.

    auth = authenticator or authmod.build_authenticator(cfg)
    crew_auth = authmod.Authenticator(max_failures=auth.max_failures, lockout_s=auth.lockout_s)
    staff_sessions = authmod.SessionGrants(cfg.admin.session_minutes * 60)
    crew_sessions = authmod.SessionGrants(cfg.admin.session_minutes * 60)
    plans = plans if plans is not None else fp.FlightPlanStore(store=store)
    app.config["AUTHENTICATOR"] = auth

    def current_role() -> str:
        if session.get(ROLE_KEY) == authmod.COMPETITOR:
            return crew_sessions.role(session.get("crew_token", ""))
        return staff_sessions.role(session.get("staff_token", ""))

    def end_session():
        staff_sessions.revoke(session.get("staff_token", ""))
        crew_sessions.revoke(session.get("crew_token", ""))
        session.clear()

    def competitor_team() -> str:
        if "competitor_team" not in g:
            g.competitor_team = ""
            if current_role() == authmod.COMPETITOR:
                team = session.get("team", "")
                credentials = store.competitor_credentials(team)
                if credentials and hmac.compare_digest(session.get("credential_id", ""), credentials[1]):
                    g.competitor_team = team
                else:
                    session.clear()
        return g.competitor_team

    def has_role(required: str) -> bool:
        role = current_role()
        if role == authmod.ADMIN and not staff_client_allowed(authmod.ADMIN):
            return False
        if role == authmod.OPERATOR and not staff_client_allowed(authmod.OPERATOR):
            return False
        if required == authmod.OPERATOR:
            return role in (authmod.OPERATOR, authmod.ADMIN)
        return role == authmod.ADMIN

    def staff_client_allowed(role) -> bool:
        remote_enabled = cfg.admin.allow_remote if role == authmod.ADMIN else cfg.admin.allow_remote_operator
        return remote_enabled or _is_loopback(request.remote_addr)

    def refuse_remote_admin():
        message = "Administration is available from this workstation."
        if request.path.startswith("/api/"):
            return jsonify(error=message), 403
        return message, 403

    def requires(required: str):
        def decorate(view):
            @functools.wraps(view)
            def wrapper(*args, **kwargs):
                if required == authmod.ADMIN and not staff_client_allowed(authmod.ADMIN):
                    return refuse_remote_admin()
                if has_role(required):
                    return view(*args, **kwargs)
                if request.path.startswith("/api/"):
                    return (
                        jsonify(
                            {
                                "error": f"This needs the {required} role.",
                                "role": current_role() or "none",
                            }
                        ),
                        403,
                    )
                return redirect(url_for("login", next=request.path))

            return wrapper

        return decorate

    console_only = requires(authmod.OPERATOR)
    admin_only = requires(authmod.ADMIN)

    @app.get("/competitor/login")
    def competitor_login():
        destination = url_for("flightplan_form") if request.args.get("next") == "/flightplan" else url_for("form")
        if competitor_team():
            return redirect(destination)
        return render_template("competitor_login.html", destination=destination)

    @app.post("/competitor/login")
    def sign_in_competitor():
        team = clean(request.form.get("team"), MAX_TEAM)
        g.audit_sign_in = True
        g.audit_subject = "unknown team"
        code = str(request.form.get("code", ""))[:256]
        destination = url_for("flightplan_form") if request.form.get("next") == "/flightplan" else url_for("form")
        credentials = store.competitor_credentials(team)
        if credentials:
            g.audit_subject = team
        result = crew_auth.authenticate_competitor(code, credentials[0] if credentials else "",
                                                   request.remote_addr or "?")
        if not credentials or not result.ok:
            message = result.reason if result.busy else (
                "Wait a few minutes and try again." if result.retry_after_s else "Incorrect team name or access code."
            )
            status = 429 if result.busy else 401
            if request.form.get("startup") == "1":
                return render_login(url_for("admin_portal"), startup=True, crew_error=message, team=team), status
            return render_template("competitor_login.html", destination=destination, team=team, error=message), status
        end_session()
        session.update({ROLE_KEY: authmod.COMPETITOR, "team": team, "credential_id": credentials[1],
                        "crew_token": crew_sessions.issue(authmod.COMPETITOR)})
        return redirect(destination)

    @app.route("/admin/competitors", methods=["GET", "POST"])
    @admin_only
    def admin_competitors():
        team = code = error = ""
        status = 200
        if request.method == "POST":
            team = clean(request.form.get("team"), MAX_TEAM)
            action = request.form.get("action")
            if not team or action not in ("create", "replace"):
                error, status = "Enter a team name and choose an account action.", 400
            elif (denied := confirm_admin(request.form)) is not None:
                error, status = denied
            else:
                new_code = secrets.token_urlsafe(18)
                saved = store.set_competitor_credentials(
                    team, authmod.hash_password(new_code), authmod.new_session_token(),
                    replace=action == "replace",
                )
                if saved:
                    code = new_code
                    store.log("competitor_code_issued", team)
                    g.audit_action = "competitor account " + action
                    g.audit_subject = team
                else:
                    error, status = "That account already exists." if action == "create" else "That account was not found.", 409
        return render_template("competitor_accounts.html", teams=store.competitor_teams(),
                               team=team, code=code, error=error), status

    def confirm_admin(data):
        password = data.get("admin_password")
        if not isinstance(password, str) or not password or len(password) > 256:
            return "Enter the Administrator password to confirm this change.", 403
        result = auth.confirm_admin(password, request.remote_addr or "?")
        if result.ok:
            return None
        return ("Administrator confirmation is temporarily unavailable. Try again shortly.", 429) if (
            result.retry_after_s
        ) else ("Administrator password confirmation failed.", 403)

    def render_login(next_path, role=None, error="", startup=False, crew_error="", team=""):
        missing = auth.missing()
        if role not in authmod.ROLES:
            admin_only_configured = authmod.OPERATOR in missing and authmod.ADMIN not in missing
            role = authmod.ADMIN if next_path == url_for("admin_portal") or admin_only_configured else authmod.OPERATOR
        return render_template(
            "login.html",
            event=cfg.server.event_name,
            mode=cfg.mode_spec,
            missing=missing,
            selected_role=role,
            error=error,
            next_path=next_path,
            startup=startup,
            crew_error=crew_error,
            team=team,
            competitor_required=startup and store.competitor_sign_in_required(),
        )

    @app.get("/sign-in")
    def sign_in():
        return render_login(url_for("admin_portal"), startup=True)

    @app.get("/login")
    def login():
        return render_login(request.args.get("next", "/console"))

    @app.post("/login")
    def do_login():
        role = (request.form.get("role") or authmod.OPERATOR).strip().lower()
        g.audit_sign_in = True
        g.audit_subject = role if role in authmod.ROLES else "invalid staff role"
        if role in authmod.ROLES and not staff_client_allowed(role):
            if role == authmod.ADMIN:
                return refuse_remote_admin()
            return "Operator sign-in is available from this workstation.", 403
        password = str(request.form.get("password") or "")[:256]
        next_path = request.form.get("next") or "/console"
        startup = request.form.get("startup") == "1"
        if startup:
            next_path = url_for("admin_portal" if role == authmod.ADMIN else "console")
        result = auth.authenticate(role, password, who=request.remote_addr or "?")

        if not result.ok:
            store.log("auth_failed", f"{role} from {request.remote_addr}")
            return render_login(next_path, role=role, error=result.reason, startup=startup), (429 if result.busy else 401)

        end_session()
        session["staff_token"] = staff_sessions.issue(result.role)
        store.log("auth_ok", f"{result.role} from {request.remote_addr}")
        staff_pages = {url_for(endpoint) for endpoint in ("admin_portal", "admin_activity", "admin_competitors", "admin_after_action", "console")}
        if next_path not in staff_pages or (result.role == authmod.OPERATOR and next_path != url_for("console")):
            next_path = url_for("console")
        return redirect(next_path)

    @app.post("/logout")
    def logout():
        was_competitor = current_role() == authmod.COMPETITOR
        end_session()
        return redirect(url_for("competitor_login" if was_competitor else "login"))

    def wants_json() -> bool:
        return "application/json" in (request.headers.get("Accept") or "")

    def restrict_crew_access():
        if competitor_team() or not store.competitor_sign_in_required():
            return None
        if request.path.startswith("/api/") or request.is_json or wants_json():
            return jsonify(error="Sign in as a competitor first."), 401
        return redirect(url_for("competitor_login", next=request.path))

    def crew_access(view):
        @functools.wraps(view)
        def wrapper(*args, **kwargs):
            denied = restrict_crew_access()
            return denied if denied is not None else view(*args, **kwargs)
        return wrapper

    def crew_name(request_data):
        team = competitor_team()
        # A name shaped like a stored run key would score into that run.
        supplied = RUN_KEY.sub("", clean(request_data.get("team"), MAX_TEAM)).strip()
        if team and supplied and supplied != team:
            g.audit_action = "team selection refused"
            g.audit_subject = supplied if store.competitor_credentials(supplied) else "unknown team"
            g.audit_denial = True
        if supplied and request.method == "POST":
            # Only a convenience, so the name survives moving between pages.
            session["guest_team"] = supplied
        remembered = session.get("guest_team", "") if request.method == "GET" else ""
        return team or supplied or remembered

    @app.before_request
    def capture_actor():
        g.audit_actor = competitor_team() or current_role() or "guest"

    @got_request_exception.connect_via(app)
    def record_web_exception(sender, exception, **extra):
        g.audit_exception = True
        journal.record("error", request.endpoint or "web request", actor=g.get("audit_actor", "guest"),
                       source=request.remote_addr or "", outcome=type(exception).__name__)

    @app.after_request
    def record_web_activity(response):
        status = response.status_code
        endpoint = request.endpoint or "unknown route"
        # Routine successful polling and asset requests would crowd out the activity.
        if g.get("audit_exception") or (status < 400 and not g.get("audit_denial") and request.method in ("GET", "HEAD") and
                (request.path.startswith("/api/") or endpoint in {"healthz", "static", "favicon"})):
            return response
        if g.get("audit_sign_in"):
            category = "sign-in"
        elif status in (401, 403, 429) or g.get("audit_denial"):
            category = "denial"
        elif status >= 500:
            category = "error"
        else:
            category = "web"
        if endpoint in {"do_login", "sign_in_competitor"}:
            category = "sign-in"
        outcome = "Refused team selection" if g.get("audit_denial") else f"HTTP {status}"
        journal.record(category, g.get("audit_action", f"{request.method} {endpoint.replace('_', ' ')}"),
                       actor=g.get("audit_actor", "guest"), subject=g.get("audit_subject", ""),
                       source=request.remote_addr or "", outcome=outcome)
        return response

    @app.before_request
    def same_origin_only():
        """Reject cross site state changing requests.

        The session cookie is SameSite=Strict, which already stops a browser
        sending it from another site. This is the second layer, for anything
        that reaches the server another way.
        """
        if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
            return None
        origin = request.headers.get("Origin")
        if origin is None:
            return None
        allowed = {request.host_url.rstrip("/")}
        if origin.rstrip("/") not in allowed:
            return jsonify({"error": "Cross site request refused."}), 403
        return None

    @app.after_request
    def security_headers(response):
        # No inline script is used anywhere, so the policy can be strict.
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; form-action 'self'; frame-ancestors 'none'; "
            "base-uri 'none'; object-src 'none'",
        )
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        # Keep same-origin form navigation origins intact. Chromium can send
        # Origin: null for POST forms under no-referrer, breaking login and
        # crew submissions against the strict origin check above.
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    # ------------------------------------------------------- simulated radio
    #
    # In Demo mode the station writes each transmission to a file. A crew with
    # no radio hears the net by playing those files here. Test and Live crews
    # have a radio, so nothing is offered to them.

    def demo_sink():
        sink = getattr(getattr(controller, "tx", None), "sink", None)
        return sink if isinstance(sink, FileSink) and not cfg.mode_spec.may_key else None

    def radio_notice() -> str:
        interlock = controller.tx.interlock
        if demo_sink() is None:
            return "Audio playback is turned off for this station. Your instructor will read the messages aloud."
        if interlock.stopped or not interlock.armed:
            return ("The simulated radio is off. Ask your instructor to select Arm transmitter in "
                    "Communications, then use Say again on your task.")
        if interlock.held:
            return "The net is on hold. New messages will play when the instructor releases it."
        if controller.tx.speaker.name == "tone":
            return ("The station has no speech engine, so messages play as tones. "
                    "Your instructor will read them aloud.")
        return ""

    @app.get("/api/audio")
    @crew_access
    def api_audio():
        sink = demo_sink()
        return jsonify(
            notice="" if cfg.mode_spec.may_key else radio_notice(),
            clips=[{key: clip[key] for key in ("id", "label", "seconds", "at")}
                   for clip in (sink.clips() if sink else [])],
        )

    @app.get("/audio/<int:clip_id>.wav")
    @crew_access
    def audio_clip(clip_id):
        sink = demo_sink()
        for clip in sink.clips() if sink else []:
            if clip["id"] == clip_id and clip["path"].is_file():
                return send_file(clip["path"].resolve(), mimetype="audio/wav", conditional=True)
        return "That message is no longer available.", 404

    def speak_open_tasks(team):
        for challenge in scoreboard.available_for(team) if scoreboard.open else []:
            if challenge.on_the_air:
                controller.announce(msg.unlocked(team, challenge.title, challenge.radio_prompt))

    def clear_radio():
        """Nothing said in one run should be heard in the next."""
        controller.clear_queue()
        sink = demo_sink()
        if sink:
            sink.forget_clips()

    # ---------------------------------------------------------- participants

    def crew_page(team, result=None):
        available = scoreboard.available_for(team)
        return render_template(
            "form.html",
            event=cfg.server.event_name,
            team=team,
            challenges=available,
            board=scoreboard.board_for(team) if team else [],
            hints={c.id: scoreboard.hints_for(team, c) for c in available} if team else {},
            progress=scoreboard.progress(team),
            run_id=scoreboard.run_id,
            frequency=cfg.frequency_label,
            open=scoreboard.open,
            result=result,
            simulated_radio=not cfg.mode_spec.may_key,
            radio_notice="" if cfg.mode_spec.may_key else radio_notice(),
            scenario=scenario.snapshot() if scenario else None,
            briefing=resilience.get_briefing(cfg.exercise) if cfg.exercise else None,
            debrief=resilience.get_debrief(cfg.exercise) if cfg.exercise else None,
        )

    @app.get("/")
    @crew_access
    def form():
        team = crew_name(request.args)
        return crew_page(team)

    @app.post("/submit")
    @crew_access
    def submit():
        team = crew_name(request.form)
        challenge_id = clean(request.form.get("challenge"), 64)
        answer = clean(request.form.get("answer"), MAX_ANSWER)

        run_id = clean(request.form.get("run_id"), 24) if scenario or "run_id" in request.form else None
        result = scoreboard.submit(team, challenge_id, answer, run_id=run_id)
        controller.announce_all(msg.for_result(result))

        if wants_json():
            return jsonify(result.as_dict())

        return crew_page(team, result)

    @app.post("/checkin")
    @crew_access
    def checkin():
        team = crew_name(request.form)
        if team:
            scoreboard.check_in(team)
            controller.announce(msg.check_in(team))
            speak_open_tasks(team)
        return redirect(url_for("form", team=team))

    @app.post("/say-again")
    @crew_access
    def say_again():
        payload = request.get_json(silent=True) or request.form
        team = crew_name(payload)
        challenge_id = clean(payload.get("challenge"), 64)
        challenge = next((c for c in scoreboard.available_for(team)
                          if c.id == challenge_id and c.on_the_air), None) if team else None
        if challenge is None or not scoreboard.open:
            return jsonify(error="That task has nothing to repeat right now."), 409
        now = time.monotonic()
        with repeat_lock:
            wait = 10 - (now - repeated_at.get(team, float("-inf")))
            if wait > 0:
                return jsonify(error=f"Stand by. Ask again in {int(wait) + 1} seconds."), 429
            if len(repeated_at) > 500:
                repeated_at.clear()
            repeated_at[team] = now
        if not controller.announce(msg.say_again(team, challenge.title, challenge.radio_prompt)):
            return jsonify(error="Net control is busy. Try again shortly."), 503
        return jsonify(queued=True)

    @app.post("/hint")
    @crew_access
    def hint():
        payload = request.get_json(silent=True) or request.form
        team = crew_name(payload)
        challenge_id = clean(payload.get("challenge"), 64)
        try:
            index = int(payload.get("index", 0))
        except (TypeError, ValueError):
            index = 0

        run_id = clean(payload.get("run_id"), 24) if scenario or "run_id" in payload else None
        granted, text, cost = scoreboard.take_hint(team, challenge_id, index, run_id=run_id)
        if granted:
            challenge = scoreboard.challenges.require(challenge_id)
            controller.announce(msg.hint(team, challenge.title, text))
        return jsonify({"granted": granted, "text": text, "cost": cost})

    @app.get("/scoreboard")
    def scoreboard_page():
        return render_template(
            "scoreboard.html",
            event=cfg.server.event_name,
            standings=scoreboard.standings(),
            total=scoreboard.challenges.total_points(),
        )

    @app.get("/api/board")
    @crew_access
    def api_board():
        team = crew_name(request.args)
        return jsonify(
            {
                "team": team,
                "open": scoreboard.open,
                "board": scoreboard.board_for(team),
                "progress": scoreboard.progress(team),
                "scenario": scenario.snapshot() if scenario else None,
                "standings": [
                    {"team": n, "score": s} for n, s in scoreboard.standings()
                ],
            }
        )

    @app.get("/healthz")
    def healthz():
        state = {"ok": True, "event": cfg.server.event_name}
        if desktop_instance:
            # A per-child identifier for readiness, never an authorization token.
            state["desktop_instance"] = desktop_instance
        return jsonify(state)

    # --------------------------------------------------------------- console

    @app.get("/console")
    @console_only
    def console():
        return render_template(
            "console.html",
            event=cfg.server.event_name,
            callsign=cfg.callsign or "no call sign",
            frequency=cfg.frequency_label,
            service=cfg.profile.label,
            can_transmit=cfg.can_transmit,
            mode=cfg.mode_spec,
            role=current_role(),
        )

    @app.get("/api/state")
    @console_only
    def api_state():
        state = controller.status()
        state["standings"] = [
            {"team": n, "score": s} for n, s in scoreboard.standings()
        ]
        state["net_accepting"] = scoreboard.open
        return jsonify(state)

    @app.post("/api/arm")
    @console_only
    def api_arm():
        controller.arm()
        return jsonify({"armed": True})

    @app.post("/api/disarm")
    @console_only
    def api_disarm():
        controller.disarm()
        return jsonify({"armed": False})

    @app.post("/api/hold")
    @console_only
    def api_hold():
        payload = request.get_json(silent=True) or {}
        on = bool(payload.get("on", True))
        controller.hold(on)
        return jsonify({"held": on})

    @app.post("/api/stop")
    @console_only
    def api_stop():
        payload = request.get_json(silent=True) or {}
        controller.emergency_stop(str(payload.get("reason", "console")))
        return jsonify({"stopped": True})

    @app.post("/api/clear")
    @console_only
    def api_clear():
        return jsonify({"removed": controller.clear_queue()})

    @app.post("/api/say")
    @console_only
    def api_say():
        payload = request.get_json(silent=True) or request.form
        text = clean(payload.get("text"), MAX_SAY)
        if not text:
            return jsonify({"error": "Nothing to say."}), 400
        return jsonify({"queued": controller.announce(msg.operator(text))})

    @app.post("/api/net")
    @console_only
    def api_net():
        payload = request.get_json(silent=True) or request.form
        action = (payload.get("action") or "").strip()

        if action == "open":
            scoreboard.reopen()
            return jsonify({"queued": controller.open_net(), "open": True})
        if action == "close":
            scoreboard.close()
            return jsonify({"queued": controller.close_net(), "open": False})
        if action == "standings":
            return jsonify(
                {"queued": controller.announce(msg.standings(scoreboard.standings()))}
            )
        if action == "time":
            try:
                minutes = int(payload.get("minutes", 15))
            except (TypeError, ValueError):
                minutes = 15
            return jsonify({"queued": controller.announce(msg.time_remaining(minutes))})
        return jsonify({"error": f"Unknown net action: {action or 'none'}"}), 400

    @app.post("/api/identify")
    @console_only
    def api_identify():
        record = controller.tx.identify_now()
        controller._record(record)
        return jsonify(record.as_dict())

    # ----------------------------------------------------------- admin portal

    @app.get("/admin")
    @admin_only
    def admin_portal():
        return render_template(
            "admin.html",
            event=cfg.server.event_name,
            cfg=cfg,
            mode=cfg.mode_spec,
            modes=[modes.get(n) for n in modes.names()],
            service=bands.SERVICES.get(cfg.profile.name),
            channel=cfg.channel,
            channels=bands.for_service(cfg.profile.name),
            integrity=bands.integrity_report(),
            auth_failures=auth.failed_attempts() + crew_auth.failed_attempts(),
            scenario_enabled=scenario is not None,
            practice_run=scoreboard.practice_run,
            tasks=len(scoreboard.challenges),
            points=scoreboard.challenges.total_points(),
            scenario_linked_available=bool(scenario and scenario.exercise == "flight-sim"),
            briefing=resilience.get_briefing(cfg.exercise),
        )

    @app.get("/admin/after-action")
    @admin_only
    def admin_after_action():
        run_id = clean(request.args.get("run_id"), 24) if "run_id" in request.args else None
        report = resilience.build_after_action_report(
            cfg, store, scoreboard, scenario, run_id=run_id
        )
        return render_template(
            "after_action.html",
            report=report,
            briefing=resilience.get_briefing(cfg.exercise),
        )

    @app.get("/api/admin/after-action")
    @admin_only
    def api_admin_after_action():
        run_id = clean(request.args.get("run_id"), 24) if "run_id" in request.args else None
        report = resilience.build_after_action_report(
            cfg, store, scoreboard, scenario, run_id=run_id
        )
        if request.args.get("format") == "md":
            safe_ex = "".join(c for c in report["exercise"] if c.isalnum() or c in "-_") or "custom"
            safe_run = "".join(c for c in (report["run_id"] or "unscoped") if c.isalnum() or c in "-_") or "unscoped"
            filename = f"after-action-{safe_ex}-{safe_run}.md"
            return Response(
                resilience.format_after_action_markdown(report),
                mimetype="text/markdown; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="{filename}"'},
            )
        return jsonify(report)

    @app.get("/admin/activity")
    @admin_only
    def admin_activity():
        categories = ("sign-in", "denial", "error", "station", "launcher", "web")
        category = request.args.get("category", "")
        if category not in categories:
            category = ""
        before = request.args.get("before", type=int)
        if before is not None and not 0 < before < 2**63:
            before = None
        try:
            events = journal.recent(category, before=before)
        except (OSError, sqlite3.Error):
            return render_template("activity.html", categories=categories, category=category,
                                   events=[], older=None, unavailable=True), 503
        older = events[99]["id"] if len(events) > 100 else None
        return render_template("activity.html", categories=categories, category=category,
                               events=events[:100], older=older)

    @app.get("/api/scenario")
    def api_scenario():
        return jsonify(scenario.snapshot() if scenario else {"status": "disabled"})

    @app.post("/api/scenario")
    @console_only
    def api_scenario_command():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"error": "Send an exercise action."}), 400
        action = clean(payload.get("action"), 16)
        if scenario is None and action != "reset":
            return jsonify({"error": "This station has no automatic exercise."}), 404
        if action == "reset":
            if not has_role(authmod.ADMIN):
                return jsonify(error="Only an Administrator can reset the rehearsal."), 403
            if (denied := confirm_admin(payload)) is not None:
                error, status = denied
                return jsonify(error=error), status
        try:
            if scenario is None:
                state = {"status": "self-paced", "run_id": scoreboard.reset_practice()}
            else:
                state = scoreboard.scenario_command(action, clean(payload.get("source", "rehearsal"), 16))
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 409
        if action == "reset":
            clear_radio()
        store.log("scenario_" + action, state["run_id"])
        g.audit_action = f"exercise {action}"
        return jsonify(state)

    @app.get("/api/admin/state")
    @admin_only
    def api_admin_state():
        return jsonify(
            {
                "mode": cfg.mode,
                "mode_banner": cfg.mode_spec.banner,
                "service": cfg.profile.name,
                "service_label": cfg.profile.label,
                "channel": cfg.station.channel,
                "channel_detail": cfg.frequency_label,
                "callsign": cfg.callsign,
                "operator": cfg.station.operator,
                "radio_model": cfg.station.radio_model,
                "certified_radio": cfg.station.certified_radio,
                "can_transmit": cfg.can_transmit,
                "integrity": bands.integrity_report(),
                "auth_failures": auth.failed_attempts(),
            }
        )

    @app.get("/api/admin/bands")
    @admin_only
    def api_admin_bands():
        """The permitted plan, read only. There is no endpoint that adds to it."""
        return jsonify(
            {
                "services": [
                    {
                        "name": s.name,
                        "label": s.label,
                        "licence": s.licence_detail,
                        "equipment": s.certification_detail,
                        "public": s.public,
                    }
                    for s in bands.SERVICES.values()
                ],
                "channels": [
                    {
                        "key": c.key,
                        "service": c.service,
                        "label": c.label,
                        "rx_mhz": c.rx_mhz,
                        "tx_mhz": c.tx_mhz,
                        "max_watts": c.max_watts,
                        "repeater": c.is_repeater,
                        "note": c.note,
                    }
                    for c in bands.CHANNELS
                ],
                "editable": False,
                "note": (
                    "This plan is compiled into the program. There is no endpoint "
                    "that adds, edits, or removes a channel."
                ),
            }
        )

    @app.post("/api/admin/channel")
    @admin_only
    def api_admin_channel():
        """Change the channel at run time, within the plan and within the service.

        This is the only setting the portal can change while the station is up,
        and it can only ever move to another channel that is already permitted.
        """
        payload = request.get_json(silent=True) or request.form
        key = (payload.get("channel") or "").strip()

        found = bands.channel(key)
        if found is None:
            return (
                jsonify(
                    {
                        "error": f"'{key}' is not in the band plan.",
                        "detail": bands.describe_frequency_safe(key),
                    }
                ),
                400,
            )
        if found.service != cfg.profile.name:
            return (
                jsonify(
                    {
                        "error": (
                            f"{found.label} belongs to "
                            f"{bands.SERVICES[found.service].label}, but this "
                            f"station is operating under {cfg.profile.label}."
                        )
                    }
                ),
                400,
            )

        previous = cfg.station.channel
        cfg.station.channel = found.key
        store.log("channel_changed", f"{previous or 'none'} -> {found.key}")
        return jsonify({"channel": found.key, "detail": found.describe()})

    # ------------------------------------------------------- flight plans

    @app.get("/flightplan")
    @crew_access
    def flightplan_form():
        team = crew_name(request.args)
        return render_template(
            "flightplan.html",
            event=cfg.server.event_name,
            team=team,
            plans=plans.for_team(team) if team else [],
            types=fp.TYPES,
            rules=fp.RULES,
            error="",
            filed=None,
        )

    @app.post("/flightplan")
    @crew_access
    def file_flightplan():
        team = crew_name(request.form)
        if not team:
            return _plan_page(team, "Put your team name in first."), 400

        raw = {
            "callsign": clean(request.form.get("callsign"), 16),
            "aircraft_type": clean(request.form.get("aircraft_type"), 8),
            "rules": clean(request.form.get("rules"), 4),
            "departure": clean(request.form.get("departure"), 8),
            "destination": clean(request.form.get("destination"), 8),
            "cruise_altitude_ft": clean(request.form.get("cruise_altitude_ft"), 8),
            "route": clean(request.form.get("route"), 120),
            "souls_on_board": clean(request.form.get("souls_on_board"), 4),
            "remarks": clean(request.form.get("remarks"), fp.MAX_REMARKS),
        }
        try:
            parsed = fp.parse(raw, team=team)
            filed = plans.submit(parsed)
        except fp.FlightPlanError as exc:
            # The store rate limits filing, so a flood comes back as 429 rather
            # than 400. A competitor gets told to wait, not that they got the
            # form wrong.
            status = 429 if "Too many" in str(exc) else 400
            return _plan_page(team, str(exc)), status

        store.ensure_team(team)
        if wants_json():
            return jsonify(filed.as_dict())
        return _plan_page(team, "", filed)

    def _plan_page(team, error, filed=None):
        return render_template(
            "flightplan.html",
            event=cfg.server.event_name,
            team=team,
            plans=plans.for_team(team) if team else [],
            types=fp.TYPES,
            rules=fp.RULES,
            error=error,
            filed=filed,
        )

    @app.get("/api/flightplans")
    def api_flightplans():
        """A team sees only its own plans. An operator sees all of them."""
        if has_role(authmod.OPERATOR):
            return jsonify({"plans": [p.as_dict() for p in plans.all()]})
        denied = restrict_crew_access()
        if denied is not None:
            return denied
        team = crew_name(request.args)
        if not team:
            return jsonify({"plans": []})
        return jsonify({"plans": [p.as_dict() for p in plans.for_team(team)]})

    @app.post("/api/flightplans/<plan_id>/status")
    @console_only
    def api_plan_status(plan_id):
        payload = request.get_json(silent=True) or request.form
        status = clean(payload.get("status"), 16).lower()
        reason = clean(payload.get("reason"), 120)

        if status not in (fp.ACCEPTED, fp.REJECTED, fp.ACTIVE, fp.CLOSED, fp.PENDING):
            return jsonify({"error": f"Unknown status '{status}'."}), 400

        plan = plans.set_status(clean(plan_id, 16), status, reason)
        if plan is None:
            return jsonify({"error": "No such flight plan."}), 404

        return jsonify(plan.as_dict())

    @app.get("/api/atc/state")
    @console_only
    def api_atc_state():
        state = {
            "atc": atc.status() if atc else {"backend": "not running"},
            "simulator": simulator.health() if simulator else {"status": "not running"},
            "plans": [p.as_dict() for p in plans.all()],
        }
        if station is not None:
            state["health"] = station.health()
        return jsonify(state)

    @app.post("/api/atc/say")
    @console_only
    def api_atc_say():
        """Ask the ATC component for a reply, as if a pilot had said this.

        The operator can exercise the ATC path without a radio, which is what
        test mode is for. The reply goes through the same validation.
        """
        if atc is None:
            return jsonify({"error": "The ATC component is not running."}), 400
        if scenario and scenario.radio_unavailable():
            return jsonify({
                "allowed": False, "intent": "", "text": "",
                "reason": "exercise_radio_unavailable",
                "detail": "The simulated exercise radio is silent. Watch for the tower cue.",
            })
        heard = clean((request.get_json(silent=True) or request.form).get("heard"), 200)
        state = simulator.current() if simulator else None
        context = {"runway": cfg.atc.default_runway}
        # A stale or absent feed says nothing about where the aircraft is now.
        if state is not None and simulator.health()["status"] == CONNECTED:
            context.update(
                {"phase": state.phase(), "altitude_ft": state.altitude_ft,
                 "heading_deg": state.heading_deg,
                 "groundspeed_kt": state.groundspeed_kt,
                 "on_ground": state.on_ground}
            )
        reply = atc.respond(heard, context)
        if reply.allowed:
            controller.announce(msg.atc(reply.text))
            store.log("atc_reply", f"{reply.intent}: {reply.text[:120]}")
        else:
            store.log("atc_refused", f"{reply.reason}: {reply.detail[:160]}")
        return jsonify(
            {"allowed": reply.allowed, "intent": reply.intent,
             "text": reply.text, "reason": reply.reason, "detail": reply.detail}
        )

    @app.get("/api/admin/radiotest")
    @admin_only
    def api_radiotest():
        from .. import radiotest

        transmitter = getattr(controller, "tx", None)
        return jsonify(radiotest.run_checks(cfg, transmitter).as_dict())

    @app.get("/api/admin/platform")
    @admin_only
    def api_platform():
        from .. import platformsupport

        return jsonify(platformsupport.summary())

    @app.get("/api/log")
    @console_only
    def api_log():
        return jsonify(
            {
                "transmissions": store.transmissions(limit=200),
                "log": store.log_entries(limit=200),
            }
        )

    @app.post("/api/export")
    @admin_only
    def api_export():
        if (denied := confirm_admin(request.form)) is not None:
            error, status = denied
            return error, status
        return Response(
            store.export_json(),
            mimetype="application/json",
            headers={"Content-Disposition": "attachment; filename=net-log.json"},
        )

    return app
