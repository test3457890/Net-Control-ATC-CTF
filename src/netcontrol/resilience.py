"""Offline role-based cyber-resilience briefing, rubric, and after-action report.

All content is strictly fictional, non-operational training material intended
for Demo mode rehearsals. No operational readiness or official qualification
is claimed. Never exposes challenge answers or regular expressions.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

NON_OPERATIONAL_NOTICE = (
    "Fictional, offline training exercise only (Demo mode). No live ATC "
    "connectivity, operational procedures, RF transmission, or official "
    "qualification claims. External or international distribution requires "
    "separately approved legal and export-control review."
)

ROLE_ORDER = ("controller", "technician", "management")

ROLE_LABELS = {
    "controller": "Controller",
    "technician": "Technician",
    "management": "Management",
}

EXERCISE_INVENTORY: dict[str, dict[str, Any]] = {
    "atc": {
        "title": "Cedar Ground ATC",
        "hardware": "none (optional tabletop audio)",
        "focus": "Callsign disambiguation, hold readback verification, and simulated radio loss with tower light cue.",
        "roles_covered": ["controller"],
        "gaps": "Does not separately evaluate technical feed quarantine or management recovery sign-off.",
        "non_operational": True,
    },
    "flight-sim": {
        "title": "Cedar Ground Simulator",
        "hardware": "none in rehearsal; optional read-only simulator telemetry in linked mode",
        "focus": "Parked start briefing, simulated engine warning, ground radio silence with tower light, and stale telemetry recognition.",
        "roles_covered": ["controller", "technician"],
        "gaps": "Does not include explicit multi-role escalation or dual-role recovery sign-off.",
        "non_operational": True,
    },
    "cyber-defense": {
        "title": "Cedar Ground Cyber Defense",
        "hardware": "none",
        "focus": "Conflicting fictional tower transcript, inconsistent position overlay, dashboard outage recognition, and feed quarantine.",
        "roles_covered": ["controller", "technician", "management"],
        "gaps": "Original pack omits explicit role-to-role escalation handoff between Controller and Technician.",
        "non_operational": True,
    },
    "cyber-resilience": {
        "title": "Cedar Ground Cyber Resilience",
        "hardware": "none",
        "focus": "End-to-end fictional tabletop covering recognition of conflicting data, designated role escalation, synthetic feed integrity triage, and dual-role recovery verification.",
        "roles_covered": ["controller", "technician", "management"],
        "gaps": "Requires qualified human instructors to observe verbal escalation quality and lead debriefs; software scoring covers structured checkpoint submissions only.",
        "non_operational": True,
    },
}

ROLE_RUBRIC: dict[str, dict[str, Any]] = {
    "controller": {
        "label": "Controller",
        "objectives": [
            "Recognize conflicting fictional display or voice information without assuming clearance.",
            "Maintain independent paper-strip and voice-log state during display anomalies.",
            "Escalate technical discrepancies through designated training roles without ad-hoc troubleshooting.",
        ],
        "mastery_criteria": {
            "demonstrated": "All mapped controller tasks solved on the first submitted attempt.",
            "demonstrated_with_retries": "All mapped controller tasks solved, with one or more incorrect attempts requiring correction or review.",
            "not_yet_demonstrated": "One or more mapped controller tasks remain unsolved in the recorded run.",
        },
        "follow_up": "Have the instructor verify whether the crew held position and stated independent source checks clearly before escalating.",
    },
    "technician": {
        "label": "Technician",
        "objectives": [
            "Compare synthetic relay sequence and checksum indicators against independent expected values.",
            "Quarantine unverified or stale feeds rather than resuming trust prematurely.",
        ],
        "mastery_criteria": {
            "demonstrated": "All mapped technician tasks solved on the first submitted attempt.",
            "demonstrated_with_retries": "All mapped technician tasks solved, with one or more incorrect attempts requiring review.",
            "not_yet_demonstrated": "One or more mapped technician tasks remain unsolved in the recorded run.",
        },
        "follow_up": "Review exact discrepancy evidence (sequence, timestamp, checksum) documented before declaring the feed quarantined.",
    },
    "management": {
        "label": "Management",
        "objectives": [
            "Sustain manual fallback coordination across Controller and Technician roles.",
            "Require dual-role verification before closing manual fallback and recording verified recovery.",
            "Facilitate a blameless, evidence-based after-action debrief.",
        ],
        "mastery_criteria": {
            "demonstrated": "All mapped management tasks solved on the first submitted attempt.",
            "demonstrated_with_retries": "All mapped management tasks solved, with one or more incorrect attempts requiring review.",
            "not_yet_demonstrated": "One or more mapped management tasks remain unsolved in the recorded run.",
        },
        "follow_up": "Confirm both Controller and Technician concurrence was recorded in the exercise log before declaring recovery complete.",
    },
}

# Maps challenge IDs to one or more roles evaluated in the after-action report.
# Escalation bridges Controller recognition and Technician handoff, while
# management owns coordinated recovery verification.
ROLE_MAP: dict[str, tuple[str, ...]] = {
    "resilience-recognize": ("controller",),
    "resilience-escalate": ("controller", "management"),
    "resilience-diagnose": ("technician",),
    "resilience-recover": ("management",),
    "cyber-callsign": ("controller",),
    "cyber-position": ("controller",),
    "cyber-disruption": ("technician",),
    "cyber-recovery": ("management",),
    "atc-similar-callsigns": ("controller",),
    "atc-readback": ("controller",),
    "atc-light": ("controller",),
    "sim-briefing": ("controller",),
    "sim-engine-warning": ("controller",),
    "sim-radio-outage": ("controller",),
    "sim-telemetry": ("technician",),
}

_DEBRIEF_QUESTIONS: dict[str, list[str]] = {
    "controller": [
        "Which independent record did you check first when the fictional display or voice cue disagreed?",
        "What stopped an unverified message from becoming a movement assumption?",
        "When and how did you escalate to the designated technical role without interrupting manual tracking?",
    ],
    "technician": [
        "Which synthetic integrity signals (sequence number, timestamp, checksum) distinguished stale or conflicting data?",
        "What evidence did you record when placing the fictional feed in quarantine?",
        "What concrete checks confirmed two consecutive clean intervals before reporting readiness?",
    ],
    "management": [
        "How did you keep Controller and Technician roles aligned on manual fallback status?",
        "Did you verify dual-role concurrence before declaring recovery complete?",
        "Which documentation or escalation handoff should be clarified before the next rehearsal?",
    ],
}


def _roles_for_challenge(challenge) -> tuple[str, ...]:
    mapped = ROLE_MAP.get(challenge.id)
    if mapped:
        return mapped
    cat = (challenge.category or "").lower()
    inferred = [role for role in ROLE_ORDER if role in cat]
    if inferred:
        return tuple(inferred)
    if "escalat" in cat:
        return ("controller", "management")
    return ("controller",)


def get_briefing(exercise: str) -> dict[str, Any]:
    """Return spoiler-free instructor and crew briefing details."""
    info = EXERCISE_INVENTORY.get(exercise) or {
        "title": "Custom tabletop exercise",
        "hardware": "none (Demo mode recommended)",
        "focus": "Custom offline challenge pack loaded from station configuration.",
        "roles_covered": list(ROLE_ORDER),
        "gaps": "Custom pack learning objectives should be documented by the exercise director.",
        "non_operational": True,
    }
    return {
        "exercise": exercise or "custom",
        "title": info["title"],
        "safety_notice": NON_OPERATIONAL_NOTICE,
        "hardware": info["hardware"],
        "focus": info["focus"],
        "roles": [
            {
                "id": role,
                "label": ROLE_RUBRIC[role]["label"],
                "objectives": list(ROLE_RUBRIC[role]["objectives"]),
            }
            for role in ROLE_ORDER
        ],
        "escalation_protocol": (
            "1. Hold and verify against independent paper/voice records. "
            "2. Escalate persistent display or feed discrepancies to the Technician training role. "
            "3. Keep unverified feeds quarantined during triage. "
            "4. Require Management to confirm dual-role evidence before closing manual fallback."
        ),
        "reset_guidance": (
            "Use Stop then Reset (Administrator password required) between crews. "
            "Each Start creates a new run_id so returning crew names begin at zero while prior runs stay preserved in the local SQLite database."
        ),
        "gaps": info["gaps"],
    }


def get_debrief(exercise: str) -> dict[str, Any]:
    """Return spoiler-free participant debrief prompts and recovery checklist."""
    return {
        "exercise": exercise or "custom",
        "safety_notice": NON_OPERATIONAL_NOTICE,
        "roles": [
            {
                "id": role,
                "label": ROLE_RUBRIC[role]["label"],
                "questions": list(_DEBRIEF_QUESTIONS[role]),
            }
            for role in ROLE_ORDER
        ],
        "recovery_checklist": [
            "Independent paper/voice log remained coherent throughout fallback.",
            "Conflicting or stale synthetic feed was explicitly quarantined prior to restoration.",
            "Two consecutive matching synthetic checks were confirmed against independent observations.",
            "Both Controller and Technician concurred with Management before exiting fallback.",
            "After-action report exported and reviewed with a qualified instructor.",
        ],
    }


def _split_team_key(name: str) -> tuple[str, str]:
    if name.startswith("@") and "/" in name:
        prefix, crew = name.split("/", 1)
        return prefix[1:], crew
    return "", name


def _resolve_target_run(store, scenario, requested_run_id: str | None, practice_run: str = "") -> tuple[str, list[str]]:
    """Identify the run_id to report on and all known run_ids in the database."""
    known_runs: list[str] = []
    seen: set[str] = set()
    for team in store.teams():
        rid, _ = _split_team_key(team.name)
        if rid and rid not in seen:
            seen.add(rid)
            known_runs.append(rid)

    for entry in store.log_entries(limit=500):
        if str(entry.get("event", "")).startswith("scenario_") and entry.get("detail"):
            rid = str(entry["detail"]).split()[0]
            if rid and rid not in seen:
                seen.add(rid)
                known_runs.append(rid)

    if requested_run_id is not None:
        cleaned = requested_run_id.strip()
        if cleaned == "unscoped":
            return "", known_runs
        if cleaned:
            return cleaned, known_runs

    if scenario is not None:
        snap = scenario.snapshot()
        if snap.get("run_id"):
            return str(snap["run_id"]), known_runs
        if known_runs:
            return known_runs[-1], known_runs
        return "", known_runs

    return practice_run, known_runs


def _evaluate_role(
    role: str,
    role_challenges: list,
    solved_ids: set[str],
    attempts_by_chal: dict[str, list[dict]],
) -> dict[str, Any]:
    spec = ROLE_RUBRIC[role]
    if not role_challenges:
        return {
            "role": role,
            "label": spec["label"],
            "status": "not_applicable",
            "tasks_total": 0,
            "tasks_solved": 0,
            "first_attempt_solves": 0,
            "incorrect_attempts": 0,
            "tasks": [],
            "evidence_summary": "No tasks in this exercise pack map directly to this role.",
            "instructor_follow_up": spec["follow_up"],
        }

    tasks_out = []
    solved_count = 0
    first_try = 0
    wrong_total = 0
    for ch in role_challenges:
        subs = attempts_by_chal.get(ch.id, [])
        wrong = sum(1 for s in subs if not s.get("correct"))
        wrong_total += wrong
        is_solved = ch.id in solved_ids
        if is_solved:
            solved_count += 1
            if wrong == 0:
                first_try += 1
        tasks_out.append({
            "id": ch.id,
            "title": ch.title,
            "solved": is_solved,
            "attempts": len(subs),
            "incorrect_attempts": wrong,
        })

    if solved_count == len(role_challenges) and wrong_total == 0:
        status = "demonstrated"
    elif solved_count == len(role_challenges):
        status = "demonstrated_with_retries"
    else:
        status = "not_yet_demonstrated"

    summary = (
        f"{solved_count}/{len(role_challenges)} mapped tasks solved; "
        f"{first_try} first-attempt, {wrong_total} incorrect attempt(s)."
    )
    return {
        "role": role,
        "label": spec["label"],
        "status": status,
        "tasks_total": len(role_challenges),
        "tasks_solved": solved_count,
        "first_attempt_solves": first_try,
        "incorrect_attempts": wrong_total,
        "tasks": tasks_out,
        "evidence_summary": summary,
        "instructor_follow_up": spec["follow_up"],
    }


def build_after_action_report(
    cfg,
    store,
    scoreboard,
    scenario=None,
    *,
    run_id: str | None = None,
) -> dict[str, Any]:
    """Build an evidence-based, spoiler-free after-action report."""
    target_run, known_runs = _resolve_target_run(
        store, scenario, run_id, scoreboard.practice_run
    )
    prefix = f"@{target_run}/" if target_run else ""

    challenges = list(scoreboard.challenges)
    role_challenges: dict[str, list] = {r: [] for r in ROLE_ORDER}
    for ch in challenges:
        for role in _roles_for_challenge(ch):
            role_challenges[role].append(ch)

    all_solves = store.solves()
    all_subs = store.submissions(limit=10000)
    all_logs = store.log_entries(limit=10000)
    standings_raw = store.standings()

    score_by_key: dict[str, int] = dict(standings_raw)
    crews_keys: list[str] = []
    for team in store.teams():
        rid, _ = _split_team_key(team.name)
        if target_run:
            if rid == target_run:
                crews_keys.append(team.name)
        elif not rid:
            crews_keys.append(team.name)

    # Order crews by descending score then crew name.
    crews_keys.sort(key=lambda key: (-score_by_key.get(key, 0), _split_team_key(key)[1].lower()))

    solves_by_team: dict[str, list[dict]] = defaultdict(list)
    for row in all_solves:
        solves_by_team[row["team"]].append(row)

    subs_by_team: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for row in all_subs:
        subs_by_team[row["team"]][row["challenge"]].append(row)

    crews_out = []
    for key in crews_keys:
        _, display_name = _split_team_key(key)
        team_solves = solves_by_team.get(key, [])
        solved_ids = {r["challenge"] for r in team_solves}
        team_subs = subs_by_team.get(key, {})
        total_subs = sum(len(items) for items in team_subs.values())
        incorrect_subs = sum(
            1 for items in team_subs.values() for s in items if not s.get("correct")
        )
        hint_cost = store.hint_cost_total(key)
        earned = sum(int(r["points"]) for r in team_solves)
        roles_eval = {
            role: _evaluate_role(role, role_challenges[role], solved_ids, team_subs)
            for role in ROLE_ORDER
        }
        crews_out.append({
            "team": display_name,
            "score": earned - hint_cost,
            "points_earned": earned,
            "hint_cost_spent": hint_cost,
            "solved_count": len(solved_ids),
            "total_challenges": len(challenges),
            "solved_ids": sorted(solved_ids),
            "total_submissions": total_subs,
            "incorrect_attempts": incorrect_subs,
            "roles": roles_eval,
        })

    cue_logs = []
    for entry in reversed(all_logs):
        if entry.get("event") == "scenario_cue":
            detail = str(entry.get("detail", ""))
            if not target_run or detail.startswith(target_run + " "):
                cue_logs.append({"at": entry.get("at", ""), "detail": detail})

    snap = scenario.snapshot() if scenario is not None else None
    scenario_status = snap["status"] if snap and snap.get("run_id") == target_run else (
        "self-paced" if scenario is None and target_run == scoreboard.practice_run else
        "historical" if target_run else (snap["status"] if snap else "self-paced")
    )
    elapsed_s = int(snap["elapsed"]) if snap and snap.get("run_id") == target_run else None

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "synthetic_only": True,
        "operational_readiness_claimed": False,
        "qualified_instructor_review_required": True,
        "safety_notice": NON_OPERATIONAL_NOTICE,
        "exercise": cfg.exercise or "custom",
        "event_name": cfg.server.event_name,
        "mode": cfg.mode,
        "run_id": target_run,
        "available_run_ids": known_runs,
        "scenario_status": scenario_status,
        "elapsed_s": elapsed_s,
        "cue_log": cue_logs,
        "role_rubric": ROLE_RUBRIC,
        "crews": crews_out,
        "debrief": get_debrief(cfg.exercise),
    }


def format_after_action_markdown(report: dict[str, Any]) -> str:
    """Render an instructor-ready Markdown after-action report."""
    lines = [
        f"# After-Action Report: {report['event_name']}",
        "",
        f"> **Training boundary:** {report['safety_notice']}",
        "",
        f"- **Generated (UTC):** {report['generated_at']}",
        f"- **Exercise pack:** `{report['exercise']}`",
        f"- **Mode:** `{report['mode']}` (synthetic only: `{report['synthetic_only']}`)",
        f"- **Run ID:** `{report['run_id'] or 'unscoped'}`",
        f"- **Status:** `{report['scenario_status']}`",
    ]
    if report.get("elapsed_s") is not None:
        lines.append(f"- **Elapsed time:** {report['elapsed_s']}s")
    lines.extend([
        f"- **Operational readiness claimed:** `{report['operational_readiness_claimed']}`",
        f"- **Qualified instructor review required:** `{report['qualified_instructor_review_required']}`",
        "",
        "## Crew and Role Evaluations",
        "",
    ])

    crews = report.get("crews") or []
    if not crews:
        lines.append("No crew submissions are recorded for this run yet.")
        lines.append("")
    else:
        for crew in crews:
            lines.extend([
                f"### {crew['team']}",
                "",
                (
                    f"- Score: **{crew['score']}** (earned {crew['points_earned']}, "
                    f"hint cost {crew['hint_cost_spent']})"
                ),
                (
                    f"- Tasks solved: {crew['solved_count']}/{crew['total_challenges']} "
                    f"({', '.join(crew['solved_ids']) or 'none'})"
                ),
                (
                    f"- Submissions: {crew['total_submissions']} total, "
                    f"{crew['incorrect_attempts']} incorrect"
                ),
                "",
                "| Role | Status | Tasks Solved | First-Attempt | Incorrect | Evidence Summary |",
                "| --- | --- | --- | --- | --- | --- |",
            ])
            for role in ROLE_ORDER:
                ev = crew["roles"][role]
                lines.append(
                    f"| {ev['label']} | `{ev['status']}` | "
                    f"{ev['tasks_solved']}/{ev['tasks_total']} | "
                    f"{ev['first_attempt_solves']} | {ev['incorrect_attempts']} | "
                    f"{ev['evidence_summary']} |"
                )
            lines.append("")

    cue_log = report.get("cue_log") or []
    if cue_log:
        lines.extend(["## Released Cue Log", ""])
        for item in cue_log:
            lines.append(f"- `{item['at']}` — {item['detail']}")
        lines.append("")

    lines.extend(["## Recovery Verification Checklist", ""])
    for item in report["debrief"]["recovery_checklist"]:
        lines.append(f"- [ ] {item}")
    lines.append("")
    lines.append(
        "Note: Automated submission counts do not replace live observation by a "
        "qualified instructor. No credentials, tokens, or challenge answer keys "
        "are included in this report."
    )
    lines.append("")
    return "\n".join(lines)
