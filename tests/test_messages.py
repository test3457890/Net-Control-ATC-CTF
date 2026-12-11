"""Message tests.

The voice of the station lives in one file so the phrasing can be reviewed the
way a script is reviewed. These tests are that review, written down.
"""

from __future__ import annotations

from netcontrol.ctf import scoring
from netcontrol.net import messages as msg


# ---------------------------------------------------------------- priorities


def test_control_traffic_outranks_results_which_outrank_routine():
    assert msg.PRIORITY_CONTROL < msg.PRIORITY_RESULT < msg.PRIORITY_ROUTINE


def test_closing_the_net_is_the_lowest_priority_in_the_system():
    assert msg.PRIORITY_CLOSING > msg.PRIORITY_ROUTINE
    assert msg.net_close("Event", "KD7XYZ").priority == msg.PRIORITY_CLOSING


def test_opening_the_net_is_control_traffic():
    assert msg.net_open("Event", "KD7XYZ").priority == msg.PRIORITY_CONTROL


def test_a_team_waiting_for_an_answer_outranks_the_standings():
    assert msg.solved("Team One", "Task", 100).priority < msg.standings([]).priority


def test_equal_priority_sorts_by_arrival_not_by_text():
    first = msg.operator("zulu")
    second = msg.operator("alpha")
    assert first.sort_index < second.sort_index


# ------------------------------------------------------------------ content


def test_the_opening_spells_the_call_sign():
    text = msg.net_open("Test Net", "KD7XYZ", "146.520").text
    assert "Kilo" in text and "Zulu" in text
    assert "Test Net" in text
    assert "146.520" in text


def test_the_opening_works_without_a_frequency():
    with_freq = msg.net_open("Test Net", "KD7XYZ", "146.520").text
    without = msg.net_open("Test Net", "KD7XYZ").text
    assert "146.520" in with_freq
    assert "146.520" not in without
    assert "The net is now open." in without


def test_the_closing_signs_off():
    text = msg.net_close("Test Net", "KD7XYZ").text
    assert "closed" in text
    assert "clear" in text


def test_a_correct_answer_names_the_team_the_task_and_the_points():
    text = msg.solved("Team One", "Signal Report", 150).text
    assert "Team One" in text and "Signal Report" in text and "150" in text


def test_a_rejection_reports_attempts_remaining():
    assert "Two" in msg.rejected("Team One", "Task", 2).text


def test_one_attempt_left_is_singular():
    text = msg.rejected("Team One", "Task", 1).text
    assert "attempt remaining" in text


def test_no_attempts_left_says_so():
    assert "no attempts remaining" in msg.rejected("Team One", "Task", 0).text.lower()


def test_a_rejection_without_a_limit_says_nothing_about_attempts():
    assert "remaining" not in msg.rejected("Team One", "Task", None).text


def test_a_task_read_on_the_air_is_said_twice():
    text = msg.unlocked("Team One", "Task", "Copy the group Kilo India").text
    assert text.count("Copy the group Kilo India") == 2
    assert "I say again" in text


def test_a_hint_is_said_twice_as_well():
    text = msg.hint("Team One", "Task", "It is a unit of frequency").text
    assert text.count("It is a unit of frequency") == 2


def test_standings_are_read_in_order_with_ordinals():
    text = msg.standings([("Team One", 300), ("Team Two", 100)]).text
    assert text.index("First") < text.index("Second")
    assert "Team One" in text and "Team Two" in text


def test_scores_are_read_digit_by_digit():
    assert "One Zero Zero" in msg.standings([("Team One", 100)]).text


def test_empty_standings_say_so_rather_than_saying_nothing():
    assert "No scores" in msg.standings([]).text


def test_standings_are_capped_so_the_station_does_not_read_a_phone_book():
    table = [(f"Team {i}", i) for i in range(20)]
    assert "Team 19" not in msg.standings(table, limit=3).text


def test_time_remaining_is_singular_at_one_minute():
    assert "One minute remaining" in msg.time_remaining(1).text


def test_a_check_in_is_acknowledged_by_name():
    assert "Team Seven" in msg.check_in("Team Seven").text


# ------------------------------------------------------ turning results into speech


def _result(status, **kwargs):
    return scoring.Result(status=status, team="Team One", challenge_title="Alpha", **kwargs)


def test_a_correct_answer_produces_an_announcement():
    out = msg.for_result(_result(scoring.CORRECT, points=100))
    assert [m.kind for m in out] == ["solved"]


def test_first_blood_adds_a_second_announcement():
    out = msg.for_result(_result(scoring.CORRECT, points=100, first_blood=True))
    assert [m.kind for m in out] == ["solved", "first_blood"]


def test_an_unlocked_task_with_a_radio_prompt_is_read_out(challenges):
    result = _result(
        scoring.CORRECT, points=100, unlocked=[challenges.require("bravo")]
    )
    assert "unlocked" in [m.kind for m in msg.for_result(result)]


def test_an_unlocked_task_with_no_radio_prompt_is_not_read_out(challenges):
    result = _result(
        scoring.CORRECT, points=100, unlocked=[challenges.require("charlie")]
    )
    assert "unlocked" not in [m.kind for m in msg.for_result(result)]


def test_a_wrong_answer_produces_a_negative():
    assert [m.kind for m in msg.for_result(_result(scoring.INCORRECT))] == ["rejected"]


def test_a_locked_task_is_answered_on_the_air():
    assert [m.kind for m in msg.for_result(_result(scoring.LOCKED))] == ["locked"]


def test_a_rate_limited_submission_produces_silence():
    assert msg.for_result(_result(scoring.RATE_LIMITED)) == []


def test_an_unknown_task_produces_silence():
    assert msg.for_result(_result(scoring.UNKNOWN)) == []


def test_a_repeat_solve_produces_silence():
    assert msg.for_result(_result(scoring.ALREADY)) == []


# -------------------------------------------------------------------- retry


def test_a_retried_message_keeps_its_place_in_the_running_order():
    original = msg.operator("first")
    later = msg.operator("second")
    assert original.retried().sort_index < later.sort_index


def test_a_retried_message_counts_its_attempts():
    assert msg.operator("x").retried().retried().attempts == 2
