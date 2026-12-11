"""Rewrite data/bookings.json with fresh dates relative to today.

Run this before a demo or recording:   python scripts/reset_demo_data.py

It also clears the audit log, undoing any check-ins/checkouts you approved earlier.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hostel_agent.booking_store import BookingStore  # noqa: E402
from hostel_agent.demo_data import build_demo_data  # noqa: E402
from hostel_agent.settings import load_settings  # noqa: E402


def main() -> None:
    settings = load_settings()
    data = build_demo_data()
    BookingStore(settings.bookings_file).write_all(data)
    if settings.audit_log_file.exists():
        settings.audit_log_file.unlink()
    print(f"Mock data reset for {data['generated_for_date']} -> {settings.bookings_file}")
    for g in data["guests"]:
        print(f"  {g['guest_id']}  room {g['room']:>3}  {g['name']:<15} {g['check_in_date']} -> "
              f"{g['checkout_date']}  {g['status']}")


if __name__ == "__main__":
    main()
