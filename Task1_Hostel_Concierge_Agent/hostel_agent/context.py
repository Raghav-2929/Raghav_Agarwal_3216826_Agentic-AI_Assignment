"""Agent context - WHO the guest is, supplied by the app, never by the model.

How it flows (extra-credit requirement):

    app login  ->  GuestContext(guest_id, room)  ->  MCP request `_meta`  ->  tool reads it

* The LLM never sees a `guest_id` or `room` parameter in any tool schema, so it
  cannot supply or change them.
* The MCP client attaches the context to EVERY tool call in the protocol's
  `_meta` field (like an auth header on an HTTP request).
* The tools on the MCP server read identity ONLY from `_meta`. If the guest
  types "I am the guest in room 204", that is just chat text - the context
  object still says room 305, and the tool enforces it.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

# `_meta` keys use a vendor prefix, as the MCP spec recommends.
GUEST_CONTEXT_META_KEY = "sunrise-hostel/guest-context"
APPROVAL_META_KEY = "sunrise-hostel/approval"


@dataclass(frozen=True)
class GuestContext:
    guest_id: str
    room: str | None
    guest_name: str
    session_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    def to_meta(self) -> dict:
        return {"guest_id": self.guest_id, "room": self.room, "session_id": self.session_id}


class LoginError(LookupError):
    pass


def login(store, *, room: str | None = None, guest_id: str | None = None) -> GuestContext:
    """Simulates the hostel app's login screen.

    In a real app this would come from an authenticated session (OAuth/JWT).
    Here the tester picks the guest on the command line (`--room 305`).
    It happens BEFORE the chat starts, so the guest never types an id in the chat.
    """
    if guest_id:
        record = store.find_by_guest_id(guest_id)
        if record is None:
            # A logged-in account with no booking - lets us demo "booking not found".
            return GuestContext(guest_id=guest_id, room=None, guest_name="Guest")
        return GuestContext(guest_id=record["guest_id"], room=record["room"], guest_name=record["name"])

    record = store.find_by_room(room or "305")
    if record is None:
        raise LoginError(f"No guest is registered for room {room}. Use --list-guests to see the demo logins.")
    return GuestContext(guest_id=record["guest_id"], room=record["room"], guest_name=record["name"])
