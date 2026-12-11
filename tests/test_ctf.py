"""Challenge, scoring, and persistence tests."""

from __future__ import annotations

import pytest

from netcontrol.ctf import challenges as challenges_mod
from netcontrol.ctf import scoring
from netcontrol.ctf.challenges import Hint, sha256
from netcontrol.ctf.scoring import Scoreboard
from netcontrol.ctf.store import Store
from netcontrol.errors import ChallengeError


# ------------------------------------------------------------------- loading


def test_the_example_file_loads():
    from pathlib import Path

    here = Path(__file__).resolve().parent.parent
    challenges = challenges_mod.load(here / "config" / "challenges.example.yaml")
    assert len(challenges) >= 6
    assert challenges.on_air_count() >= 4
    assert challenges.total_points() > 0


def test_a_plaintext_flag_is_hashed_at_load(challenges):
    alpha = challenges.require("alpha")
    assert alpha.flag_sha256 == sha256("flag{alpha}")


def test_the_public_view_never_carries_the_flag(challenges):
    for c in challenges:
        rendered = str(c.public())
        assert "flag_sha256" not in rendered
        assert "flag_regex" not in rendered
        if c.flag_sha256:
            assert c.flag_sha256 not in rendered


def test_case_and_spacing_are_not_the_puzzle(challenges):
    assert challenges.require("alpha").matches("  FLAG{ALPHA}  ")


def test_a_regex_flag_accepts_several_answers(challenges):
    charlie = challenges.require("charlie")
    assert charlie.matches("charlie")
    assert charlie.matches("three")
    assert not charlie.matches("four")


def test_an_empty_answer_never_matches(challenges):
    assert not challenges.require("alpha").matches("   ")


def test_a_challenge_with_no_flag_is_refused():
    with pytest.raises(ChallengeError):
        challenges_mod.from_data({"challenges": [{"id": "x", "title": "X"}]})


def test_a_challenge_with_no_id_is_refused():
    with pytest.raises(ChallengeError):
        challenges_mod.from_data({"challenges": [{"title": "X", "flag": "y"}]})


def test_both_flag_and_flag_hash_is_refused():
    with pytest.raises(ChallengeError):
        challenges_mod.from_data(
            {"challenges": [{"id": "x", "flag": "a", "flag_sha256": "b"}]}
        )


def test_a_bad_regex_is_refused_at_load():
    with pytest.raises(ChallengeError):
        challenges_mod.from_data({"challenges": [{"id": "x", "flag_regex": "([a-"}]})


def test_an_unknown_key_is_refused():
    with pytest.raises(ChallengeError):
        challenges_mod.from_data(
            {"challenges": [{"id": "x", "flag": "y", "colour": "red"}]}
        )


def test_a_duplicate_id_is_refused():
    with pytest.raises(ChallengeError):
        challenges_mod.from_data(
            {"challenges": [{"id": "x", "flag": "a"}, {"id": "x", "flag": "b"}]}
        )


def test_a_dependency_on_something_missing_is_refused():
    with pytest.raises(ChallengeError):
        challenges_mod.from_data(
            {"challenges": [{"id": "x", "flag": "a", "requires": ["ghost"]}]}
        )


def test_a_dependency_loop_is_refused():
    with pytest.raises(ChallengeError) as exc:
        challenges_mod.from_data(
            {
                "challenges": [
                    {"id": "a", "flag": "1", "requires": ["b"]},
                    {"id": "b", "flag": "2", "requires": ["a"]},
                ]
            }
        )
    assert "loop" in str(exc.value)


def test_an_empty_file_is_refused():
    with pytest.raises(ChallengeError):
        challenges_mod.from_data({"challenges": []})


def test_a_missing_file_is_reported_clearly(tmp_path):
    with pytest.raises(ChallengeError):
        challenges_mod.load(tmp_path / "nothing.yaml")


def test_hints_can_be_plain_strings():
    challenges = challenges_mod.from_data(
        {"challenges": [{"id": "x", "flag": "y", "hints": ["look closer"]}]}
    )
    assert challenges.require("x").hints[0].cost == 0


# -------------------------------------------------------------------- graph


def test_availability_follows_the_dependency_graph(challenges):
    assert {c.id for c in challenges.available_to(set())} == {"alpha"}
    assert {c.id for c in challenges.available_to({"alpha"})} == {"alpha", "bravo"}


def test_solving_something_reports_what_it_unlocked(challenges):
    unlocked = challenges.unlocked_by("alpha", set())
    assert [c.id for c in unlocked] == ["bravo"]


def test_something_already_solved_is_not_reported_as_unlocked(challenges):
    assert challenges.unlocked_by("alpha", {"bravo"}) == []


def test_asking_for_a_challenge_that_does_not_exist_is_an_error(challenges):
    with pytest.raises(ChallengeError):
        challenges.require("delta")
    assert challenges.get("delta") is None


# ------------------------------------------------------------------ scoring


def test_a_correct_answer_scores(scoreboard):
    result = scoreboard.submit("Team One", "alpha", "flag{alpha}")
    assert result.status == scoring.CORRECT
    assert result.points == 100
    assert result.first_blood is True


def test_only_the_first_team_gets_first_blood(scoreboard):
    scoreboard.submit("Team One", "alpha", "flag{alpha}")
    second = scoreboard.submit("Team Two", "alpha", "flag{alpha}")
    assert second.correct is True
    assert second.first_blood is False


def test_a_wrong_answer_is_negative(scoreboard):
    assert scoreboard.submit("Team One", "alpha", "nope").status == scoring.INCORRECT


def test_a_locked_task_is_refused(scoreboard):
    assert scoreboard.submit("Team One", "bravo", "bravo answer").status == scoring.LOCKED


def test_solving_the_dependency_releases_the_next_task(scoreboard):
    scoreboard.submit("Team One", "alpha", "flag{alpha}")
    assert scoreboard.submit("Team One", "bravo", "bravo answer").correct is True


def test_solving_reports_what_was_released(scoreboard):
    result = scoreboard.submit("Team One", "alpha", "flag{alpha}")
    assert [c.id for c in result.unlocked] == ["bravo"]


def test_solving_twice_is_reported_rather_than_double_scored(scoreboard):
    scoreboard.submit("Team One", "alpha", "flag{alpha}")
    assert scoreboard.submit("Team One", "alpha", "flag{alpha}").status == scoring.ALREADY


def test_an_unknown_task_is_refused(scoreboard):
    assert scoreboard.submit("Team One", "ghost", "x").status == scoring.UNKNOWN


def test_a_submission_with_no_team_name_is_refused(scoreboard):
    assert scoreboard.submit("   ", "alpha", "flag{alpha}").status == scoring.UNKNOWN


def test_a_closed_net_takes_no_submissions(scoreboard):
    scoreboard.close()
    assert scoreboard.submit("Team One", "alpha", "flag{alpha}").status == scoring.CLOSED
    scoreboard.reopen()
    assert scoreboard.submit("Team One", "alpha", "flag{alpha}").correct is True


# ------------------------------------------------------- limits and silence


def test_per_challenge_attempt_limits_are_enforced(challenges, store):
    # The global rate limit is turned off here so the per challenge cap is the
    # only thing that can stop the team. Bravo allows three attempts.
    board = Scoreboard(challenges, store, attempt_limit=0)
    board.submit("Team One", "alpha", "flag{alpha}")
    for _ in range(3):
        board.submit("Team One", "bravo", "wrong")
    result = board.submit("Team One", "bravo", "wrong")
    assert result.status == scoring.NO_ATTEMPTS
    assert result.attempts_left == 0


def test_attempts_remaining_counts_down(challenges, store):
    board = Scoreboard(challenges, store, attempt_limit=0)
    board.submit("Team One", "alpha", "flag{alpha}")
    assert board.submit("Team One", "bravo", "wrong").attempts_left == 2


def test_a_rate_limited_team_is_told_to_wait(scoreboard):
    for _ in range(4):
        scoreboard.submit("Guessers", "alpha", "wrong")
    assert scoreboard.submit("Guessers", "alpha", "wrong").status == scoring.RATE_LIMITED


def test_a_rate_limited_submission_is_never_announced(scoreboard):
    for _ in range(6):
        result = scoreboard.submit("Guessers", "alpha", "wrong")
    assert result.announceable is False


def test_an_unknown_task_is_never_announced(scoreboard):
    assert scoreboard.submit("Team One", "ghost", "x").announceable is False


def test_a_wrong_answer_is_announced(scoreboard):
    assert scoreboard.submit("Team One", "alpha", "wrong").announceable is True


# -------------------------------------------------------------------- hints


def test_a_hint_is_released(scoreboard):
    scoreboard.challenges.require("alpha").hints.append(Hint("try harder", 10))
    granted, text, cost = scoreboard.take_hint("Team One", "alpha", 0)
    assert granted is True
    assert text == "try harder"
    assert cost == 10


def test_a_hint_is_charged_once(scoreboard):
    scoreboard.challenges.require("alpha").hints.append(Hint("try harder", 10))
    scoreboard.take_hint("Team One", "alpha", 0)
    _, _, cost = scoreboard.take_hint("Team One", "alpha", 0)
    assert cost == 0


def test_a_hint_that_does_not_exist_is_refused(scoreboard):
    assert scoreboard.take_hint("Team One", "alpha", 9)[0] is False


def test_hint_costs_come_off_the_score(scoreboard):
    scoreboard.challenges.require("alpha").hints.append(Hint("try harder", 30))
    scoreboard.submit("Team One", "alpha", "flag{alpha}")
    scoreboard.take_hint("Team One", "alpha", 0)
    assert scoreboard.standings()[0] == ("Team One", 70)


# ---------------------------------------------------------------- standings


def test_standings_are_ordered_by_score(scoreboard):
    scoreboard.submit("Team One", "alpha", "flag{alpha}")
    scoreboard.submit("Team Two", "alpha", "flag{alpha}")
    scoreboard.submit("Team Two", "bravo", "bravo answer")
    assert [name for name, _ in scoreboard.standings()][0] == "Team Two"


def test_a_team_that_has_solved_nothing_still_appears(scoreboard):
    scoreboard.submit("Nobody", "alpha", "wrong")
    assert ("Nobody", 0) in scoreboard.standings()


# ---------------------------------------------------------------- the board


def test_the_board_marks_locked_tasks_rather_than_hiding_them(scoreboard):
    board = scoreboard.board_for("Team One")
    assert {entry["id"] for entry in board} == {"alpha", "bravo", "charlie"}
    bravo = next(e for e in board if e["id"] == "bravo")
    assert bravo["available"] is False
    assert bravo["prompt"] == ""


def test_a_locked_prompt_is_withheld_until_it_is_released(scoreboard):
    scoreboard.submit("Team One", "alpha", "flag{alpha}")
    bravo = next(e for e in scoreboard.board_for("Team One") if e["id"] == "bravo")
    assert bravo["available"] is True
    assert bravo["prompt"] != ""


def test_available_for_excludes_what_is_already_solved(scoreboard):
    scoreboard.submit("Team One", "alpha", "flag{alpha}")
    assert {c.id for c in scoreboard.available_for("Team One")} == {"bravo"}


# -------------------------------------------------------------------- store


def test_a_team_is_only_created_once(store):
    store.ensure_team("Team One")
    store.ensure_team("Team One")
    assert len(store.teams()) == 1


def test_a_solve_is_recorded_once(store):
    assert store.record_solve("Team One", "alpha", 100, True) is True
    assert store.record_solve("Team One", "alpha", 100, False) is False


def test_attempts_are_counted_per_challenge(store):
    store.record_submission("Team One", "alpha", "a", False)
    store.record_submission("Team One", "alpha", "b", False)
    store.record_submission("Team One", "bravo", "c", False)
    assert store.attempt_count("Team One", "alpha") == 2


def test_the_log_keeps_what_happened(store):
    store.log("armed", "by the operator")
    assert store.log_entries()[0]["event"] == "armed"


def test_a_transmission_record_is_stored(store):
    from netcontrol.radio.transmitter import TransmissionRecord

    store.record_transmission(TransmissionRecord(text="hello", kind="operator", sent=True))
    assert store.transmissions()[0]["text"] == "hello"


def test_the_export_carries_the_whole_event(store):
    store.ensure_team("Team One")
    store.record_solve("Team One", "alpha", 100, True)
    data = store.export()
    for key in ("teams", "standings", "solves", "submissions", "transmissions", "log"):
        assert key in data
    assert data["teams"][0]["name"] == "Team One"


def test_the_export_is_valid_json(store):
    import json

    store.ensure_team("Team One")
    assert json.loads(store.export_json())["teams"][0]["name"] == "Team One"


def test_a_store_on_disk_persists(tmp_path):
    path = tmp_path / "event.sqlite3"
    first = Store(path)
    first.ensure_team("Team One")
    first.close()
    second = Store(path)
    assert [t.name for t in second.teams()] == ["Team One"]
    second.close()
