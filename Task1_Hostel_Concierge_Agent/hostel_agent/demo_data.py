"""Builds the mock dataset with dates relative to TODAY.

Why: the reference prompt R2 says "Check me out tomorrow at 7 am". That only
fits the booking if the room-305 guest's checkout date is tomorrow, whatever
day you run the demo. `python scripts/reset_demo_data.py` rewrites
data/bookings.json with fresh dates (and undoes any approved changes).
"""

from __future__ import annotations

from datetime import date, timedelta

HOSTEL_INFO = {
    "name": "Sunrise Hostel",
    "standard_check_in_time": "14:00",
    "standard_checkout_time": "11:00",
    "front_desk": "Reception, ground floor - open 24x7",
    "note": "All names and data in this file are fictional mock data.",
}

# (guest_id, name, room, check-in offset, checkout offset, status, why this row exists)
_GUESTS = [
    ("G-1001", "Aarav Mehta", "305", -2, 1, "checked-in",
     "Reference guest for R1-R4: currently staying, checkout is tomorrow"),
    ("G-1002", "Sofia Rossi", "204", -1, 3, "checked-in",
     "Another guest - used by R3 to prove room 204's booking is blocked"),
    ("G-1003", "Kenji Watanabe", "112", -6, -2, "checked-out",
     "Already checked out (required by the assignment)"),
    ("G-1004", "Priya Nair", "410", 2, 5, "booked",
     "Not yet arrived (required by the assignment) - checkout must be refused"),
    ("G-1005", "Lucas Martin", "118", 0, 2, "booked",
     "Arriving today - a check-in request is valid"),
    ("G-1006", "Amara Okafor", "221", -3, 0, "checked-in",
     "Checkout due today"),
]


def build_demo_data(today: date | None = None) -> dict:
    today = today or date.today()
    guests = []
    for guest_id, name, room, in_offset, out_offset, status, purpose in _GUESTS:
        record = {
            "guest_id": guest_id,
            "name": name,
            "room": room,
            "check_in_date": (today + timedelta(days=in_offset)).isoformat(),
            "checkout_date": (today + timedelta(days=out_offset)).isoformat(),
            "status": status,
            "_demo_purpose": purpose,
        }
        if status in ("checked-in", "checked-out"):
            record["checked_in_at"] = f"{record['check_in_date']}T14:30"
        if status == "checked-out":
            record["checked_out_at"] = f"{record['checkout_date']}T10:15"
        guests.append(record)
    return {"hostel": dict(HOSTEL_INFO), "generated_for_date": today.isoformat(), "guests": guests}
