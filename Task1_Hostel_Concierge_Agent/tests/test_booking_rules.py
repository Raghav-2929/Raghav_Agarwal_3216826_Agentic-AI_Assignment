"""Unit tests for the pure business rules (no MCP, no LLM)."""

from datetime import date, datetime, timedelta

import pytest

from hostel_agent.booking_rules import (
    RuleViolation,
    apply_change,
    evaluate_change,
    normalize_room,
    parse_requested_time,
    proposal_fingerprint,
)
from hostel_agent.demo_data import build_demo_data

TODAY = date(2026, 11, 25)
NOW = datetime(2026, 11, 25, 10, 0)
GUESTS = {g["guest_id"]: g for g in build_demo_data(TODAY)["guests"]}
TOMORROW_7AM = "2026-11-26T07:00"


def code_of(booking, action, when=None, now=NOW):
    with pytest.raises(RuleViolation) as info:
        evaluate_change(booking, action, when, now)
    return info.value.code


def test_checkout_tomorrow_7am_fits_the_room_305_booking():
    change = evaluate_change(GUESTS["G-1001"], "check_out", TOMORROW_7AM, NOW)
    assert (change.from_status, change.to_status) == ("checked-in", "checked-out")
    assert change.effective_at == datetime(2026, 11, 26, 7, 0)
    assert "room 305" in change.summary


def test_checkout_refused_for_guest_who_has_not_arrived():
    assert code_of(GUESTS["G-1004"], "check_out") == "NOT_CHECKED_IN"


def test_checkout_refused_when_already_checked_out():
    assert code_of(GUESTS["G-1003"], "check_out") == "ALREADY_CHECKED_OUT"


def test_checkout_after_booked_checkout_is_an_extension():
    assert code_of(GUESTS["G-1001"], "check_out", "2026-11-27T09:00") == "AFTER_BOOKED_CHECKOUT"


def test_checkin_today_is_valid_for_guest_arriving_today():
    change = evaluate_change(GUESTS["G-1005"], "check_in", None, NOW)
    assert change.to_status == "checked-in"


def test_checkin_before_booking_starts_is_too_early():
    assert code_of(GUESTS["G-1004"], "check_in") == "TOO_EARLY"


def test_checkin_refused_when_already_checked_in():
    assert code_of(GUESTS["G-1001"], "check_in") == "ALREADY_CHECKED_IN"


def test_time_in_the_past_is_refused():
    assert code_of(GUESTS["G-1001"], "check_out", "2026-11-25T08:00") == "TIME_IN_PAST"


def test_unreadable_time_gives_clear_error():
    assert code_of(GUESTS["G-1001"], "check_out", "tomorrow-ish") == "INVALID_TIME_FORMAT"


def test_unknown_action_is_refused():
    assert code_of(GUESTS["G-1001"], "upgrade_room") == "INVALID_ACTION"


def test_empty_time_means_now():
    assert parse_requested_time(None, NOW) == NOW
    assert parse_requested_time("now", NOW) == NOW


@pytest.mark.parametrize("raw", ["204", "Room 204", "room #204", " 0204 ", "RM 204"])
def test_room_numbers_are_normalised_for_the_access_check(raw):
    assert normalize_room(raw) == "204"


def test_fingerprint_is_tied_to_the_exact_change():
    a = evaluate_change(GUESTS["G-1001"], "check_out", TOMORROW_7AM, NOW)
    b = evaluate_change(GUESTS["G-1001"], "check_out", "2026-11-26T08:00", NOW)
    assert proposal_fingerprint(a) == proposal_fingerprint(
        evaluate_change(GUESTS["G-1001"], "check_out", TOMORROW_7AM, NOW + timedelta(minutes=5)))
    assert proposal_fingerprint(a) != proposal_fingerprint(b)


def test_apply_change_returns_a_copy():
    original = dict(GUESTS["G-1001"])
    updated = apply_change(original, evaluate_change(original, "check_out", TOMORROW_7AM, NOW))
    assert updated["status"] == "checked-out" and updated["checked_out_at"] == TOMORROW_7AM
    assert original["status"] == "checked-in"
