"""Pure business rules for bookings - no I/O, no LLM, easy to unit-test.

These rules decide whether a check-in / checkout request "fits the booking".
The MCP server calls them BEFORE asking for approval, so an impossible
request (e.g. checkout for a guest who has not arrived) is refused
without ever bothering the guest with an approval prompt.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

STATUS_BOOKED = "booked"
STATUS_CHECKED_IN = "checked-in"
STATUS_CHECKED_OUT = "checked-out"
VALID_STATUSES = (STATUS_BOOKED, STATUS_CHECKED_IN, STATUS_CHECKED_OUT)

ACTION_CHECK_IN = "check_in"
ACTION_CHECK_OUT = "check_out"
VALID_ACTIONS = (ACTION_CHECK_IN, ACTION_CHECK_OUT)


class RuleViolation(Exception):
    """A request that does not fit the booking. `code` is machine-readable."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class HostelPolicy:
    standard_check_in_time: time = time(14, 0)
    standard_checkout_time: time = time(11, 0)
    past_tolerance_minutes: int = 10  # a request a few minutes in the past is treated as "now"

    @classmethod
    def from_dict(cls, raw: dict | None) -> "HostelPolicy":
        raw = raw or {}
        return cls(
            standard_check_in_time=_parse_hhmm(raw.get("standard_check_in_time"), time(14, 0)),
            standard_checkout_time=_parse_hhmm(raw.get("standard_checkout_time"), time(11, 0)),
        )


@dataclass(frozen=True)
class ProposedChange:
    """What WOULD happen if the guest approves. Nothing is written yet."""

    action: str
    guest_id: str
    guest_name: str
    room: str
    effective_at: datetime
    from_status: str
    to_status: str

    @property
    def effective_at_iso(self) -> str:
        return self.effective_at.strftime("%Y-%m-%dT%H:%M")

    @property
    def summary(self) -> str:
        verb = "Check in" if self.action == ACTION_CHECK_IN else "Check out"
        return (f"{verb} {self.guest_name} {'to' if self.action == ACTION_CHECK_IN else 'from'} "
                f"room {self.room} on {format_datetime(self.effective_at)}.")

    def to_dict(self) -> dict:
        return {
            "action": self.action,
            "guest_name": self.guest_name,
            "room": self.room,
            "effective_at": self.effective_at_iso,
            "effective_at_display": format_datetime(self.effective_at),
            "status_change": f"{self.from_status} -> {self.to_status}",
            "summary": self.summary,
        }


# --------------------------------------------------------------------- helpers
def _parse_hhmm(value: str | None, default: time) -> time:
    if not value:
        return default
    try:
        hours, minutes = str(value).split(":")
        return time(int(hours), int(minutes))
    except (ValueError, TypeError):
        return default


def parse_date(value: str) -> date:
    return date.fromisoformat(str(value))


def format_date(value: date) -> str:
    return value.strftime("%a %d %b %Y")          # e.g. Thu 26 Nov 2026


def format_datetime(value: datetime) -> str:
    return value.strftime("%a %d %b %Y, %H:%M")    # e.g. Thu 26 Nov 2026, 07:00


def normalize_room(value: object) -> str:
    """'Room #204', 'room 204', ' 204 ' -> '204'. Used for the access check."""
    text = str(value or "").strip().upper()
    text = re.sub(r"^(ROOM|RM)\.?\s*", "", text)
    text = text.replace("#", "").replace(" ", "")
    return text.lstrip("0") or text


def parse_requested_time(value: str | None, now: datetime) -> datetime:
    """ISO-8601 local time ('2026-11-26T07:00') -> datetime. Empty means 'now'."""
    if value is None or str(value).strip() == "" or str(value).strip().lower() == "now":
        return now.replace(second=0, microsecond=0)
    text = str(value).strip().replace(" ", "T", 1)
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise RuleViolation(
            "INVALID_TIME_FORMAT",
            f"I couldn't understand the time '{value}'. Please give a date and time such as 2026-11-26T07:00.",
        ) from exc
    if parsed.tzinfo is not None:  # convert to local wall-clock time
        parsed = parsed.astimezone().replace(tzinfo=None)
    return parsed.replace(second=0, microsecond=0)


def public_booking_view(booking: dict) -> dict:
    """The fields a guest is allowed to see about THEIR OWN booking."""
    check_in = parse_date(booking["check_in_date"])
    checkout = parse_date(booking["checkout_date"])
    view = {
        "guest_name": booking["name"],
        "room": booking["room"],
        "check_in_date": booking["check_in_date"],
        "check_in_date_display": format_date(check_in),
        "checkout_date": booking["checkout_date"],
        "checkout_date_display": format_date(checkout),
        "nights": (checkout - check_in).days,
        "status": booking["status"],
    }
    for optional in ("checked_in_at", "checked_out_at"):
        if booking.get(optional):
            view[optional] = booking[optional]
    return view


def proposal_fingerprint(change: ProposedChange) -> str:
    """Stable id for 'this exact change'. The approval stamp must carry it,
    so an approval can't be replayed for a different action or time."""
    raw = "|".join([change.guest_id, change.action, change.effective_at_iso,
                    change.from_status, change.to_status, change.room])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


# ----------------------------------------------------------------- core rule
def evaluate_change(booking: dict, action: str, requested_time: str | None, now: datetime,
                    policy: HostelPolicy | None = None) -> ProposedChange:
    """Check that `action` fits the booking. Returns a proposal or raises RuleViolation."""
    policy = policy or HostelPolicy()

    if action not in VALID_ACTIONS:
        raise RuleViolation("INVALID_ACTION",
                            f"'{action}' is not something I can do. I can only request a check-in or a checkout.")

    status = booking.get("status")
    if status not in VALID_STATUSES:
        raise RuleViolation("DATA_ERROR", "Your booking record has an unknown status. Please contact the front desk.")

    check_in_date = parse_date(booking["check_in_date"])
    checkout_date = parse_date(booking["checkout_date"])
    effective = parse_requested_time(requested_time, now)

    if effective < now - timedelta(minutes=policy.past_tolerance_minutes):
        raise RuleViolation("TIME_IN_PAST",
                            f"{format_datetime(effective)} is in the past. Please choose a time from now on.")

    if action == ACTION_CHECK_OUT:
        if status == STATUS_BOOKED:
            raise RuleViolation(
                "NOT_CHECKED_IN",
                f"You haven't checked in yet - your stay starts on {format_date(check_in_date)}. "
                "A checkout is only possible after you have checked in.",
            )
        if status == STATUS_CHECKED_OUT:
            raise RuleViolation("ALREADY_CHECKED_OUT", "Your stay is already checked out, so there is nothing to change.")
        latest = datetime.combine(checkout_date, policy.standard_checkout_time)
        if effective > latest:
            raise RuleViolation(
                "AFTER_BOOKED_CHECKOUT",
                f"Your booking ends on {format_date(checkout_date)} at "
                f"{policy.standard_checkout_time.strftime('%H:%M')}. A checkout after that would be a stay "
                "extension, which only the front desk can arrange.",
            )
        to_status = STATUS_CHECKED_OUT
    else:  # check_in
        if status == STATUS_CHECKED_IN:
            raise RuleViolation("ALREADY_CHECKED_IN", f"You're already checked in to room {booking['room']}.")
        if status == STATUS_CHECKED_OUT:
            raise RuleViolation("STAY_FINISHED", "This stay has already been checked out, so it can't be checked in again.")
        if effective.date() < check_in_date:
            raise RuleViolation(
                "TOO_EARLY",
                f"Your booking starts on {format_date(check_in_date)}, so check-in is possible from that day "
                f"(standard check-in time {policy.standard_check_in_time.strftime('%H:%M')}).",
            )
        if effective.date() >= checkout_date:
            raise RuleViolation("AFTER_STAY", "That time is on or after your checkout date, so a check-in no longer fits this booking.")
        to_status = STATUS_CHECKED_IN

    return ProposedChange(
        action=action,
        guest_id=booking["guest_id"],
        guest_name=booking["name"],
        room=booking["room"],
        effective_at=effective,
        from_status=status,
        to_status=to_status,
    )


def apply_change(booking: dict, change: ProposedChange) -> dict:
    """Return an UPDATED COPY of the booking (the caller persists it)."""
    updated = dict(booking)
    updated["status"] = change.to_status
    stamp_field = "checked_in_at" if change.action == ACTION_CHECK_IN else "checked_out_at"
    updated[stamp_field] = change.effective_at_iso
    return updated
