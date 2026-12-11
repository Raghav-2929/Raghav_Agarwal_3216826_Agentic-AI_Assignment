"""Reads and writes the mock data file (data/bookings.json).

Only the MCP server writes to this file - the agent itself never touches data
directly; it can only ask the MCP server through the two tools.
"""

from __future__ import annotations

import json
import os
import tempfile
import time as _time
from datetime import datetime
from pathlib import Path

from .booking_rules import HostelPolicy


class BookingStore:
    def __init__(self, bookings_file: Path, audit_log_file: Path | None = None):
        self.bookings_file = Path(bookings_file)
        self.audit_log_file = Path(audit_log_file) if audit_log_file else None

    # ------------------------------------------------------------------ read
    def load(self) -> dict:
        if not self.bookings_file.exists():
            raise FileNotFoundError(f"Mock data file not found: {self.bookings_file}")
        with self.bookings_file.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        if not isinstance(data.get("guests"), list):
            raise ValueError("Mock data file must contain a 'guests' list")
        return data

    def policy(self) -> HostelPolicy:
        return HostelPolicy.from_dict(self.load().get("hostel"))

    def hostel_info(self) -> dict:
        return dict(self.load().get("hostel") or {})

    def find_by_guest_id(self, guest_id: str) -> dict | None:
        for guest in self.load()["guests"]:
            if guest.get("guest_id") == guest_id:
                return dict(guest)
        return None

    def find_by_room(self, room: str) -> dict | None:
        """Used ONLY by the app's simulated login screen - never by an agent tool."""
        for guest in self.load()["guests"]:
            if str(guest.get("room")) == str(room) and guest.get("status") != "checked-out":
                return dict(guest)
        for guest in self.load()["guests"]:  # fall back to a past stay in that room
            if str(guest.get("room")) == str(room):
                return dict(guest)
        return None

    def list_guests(self) -> list[dict]:
        return [dict(g) for g in self.load()["guests"]]

    # ----------------------------------------------------------------- write
    def save_booking(self, updated: dict) -> None:
        data = self.load()
        for index, guest in enumerate(data["guests"]):
            if guest.get("guest_id") == updated["guest_id"]:
                data["guests"][index] = updated
                break
        else:
            raise KeyError(f"No booking for guest {updated['guest_id']}")
        self._atomic_write(data)

    def write_all(self, data: dict) -> None:
        self._atomic_write(data)

    def append_audit(self, entry: dict) -> None:
        if not self.audit_log_file:
            return
        self.audit_log_file.parent.mkdir(parents=True, exist_ok=True)
        record = {"logged_at": datetime.now().isoformat(timespec="seconds"), **entry}
        with self.audit_log_file.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")

    def _atomic_write(self, data: dict) -> None:
        """Write to a temp file, then swap it in, so a crash never leaves half a file.
        Retries briefly because OneDrive/antivirus can hold a lock for a moment."""
        self.bookings_file.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".bookings-", suffix=".tmp", dir=self.bookings_file.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2)
                handle.write("\n")
            for attempt in range(10):
                try:
                    os.replace(tmp_name, self.bookings_file)
                    return
                except PermissionError:
                    if attempt == 9:
                        raise
                    _time.sleep(0.1)
        finally:
            if os.path.exists(tmp_name):
                os.remove(tmp_name)
