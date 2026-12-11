"""Sunrise Hostel MCP server.

Exposes EXACTLY TWO tools (technical requirement 1):

  1. get_my_booking        - basic, read-only. Runs without approval.
  2. request_check_in_out  - changes data. Needs human approval.

Run standalone (the agent normally starts it for you over stdio):

    python -m hostel_agent.mcp_server --config config.yaml

Security model
--------------
* Identity (guest_id, room) comes ONLY from the request `_meta` that the
  agent host attaches (see context.py). Neither tool has a guest_id/room
  parameter, so the model cannot supply one. Unknown arguments are ignored.
* `request_check_in_out` is listed under `approval.require_approval` in
  config.yaml. Without a valid approval stamp in `_meta` it only returns a
  PREVIEW and changes nothing. The stamp must carry the preview's
  `proposal_id`, so an approval for "checkout at 07:00" cannot be reused for
  anything else.
"""

from __future__ import annotations

import argparse
from datetime import datetime
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context, MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from .booking_rules import (
    RuleViolation,
    apply_change,
    evaluate_change,
    normalize_room,
    proposal_fingerprint,
    public_booking_view,
)
from .booking_store import BookingStore
from .context import APPROVAL_META_KEY, GUEST_CONTEXT_META_KEY
from .settings import Settings, load_settings

READ_TOOL = "get_my_booking"
ACTION_TOOL = "request_check_in_out"


def _error(code: str, message: str, **extra: Any) -> dict:
    return {"ok": False, "error_code": code, "message": message, **extra}


def _request_meta(ctx: Context) -> dict:
    try:
        meta = ctx.request_context.meta
    except (ValueError, AttributeError):  # called outside a real MCP request
        return {}
    return dict(meta or {})


def _guest_from_meta(meta: dict) -> dict | None:
    guest = meta.get(GUEST_CONTEXT_META_KEY)
    if isinstance(guest, dict) and isinstance(guest.get("guest_id"), str) and guest["guest_id"].strip():
        return guest
    return None


NO_CONTEXT = _error(
    "NO_SESSION_CONTEXT",
    "This tool can only be used by the hostel app on behalf of a logged-in guest "
    "(no guest session context was attached to the request).",
)


def build_server(settings: Settings, clock=datetime.now) -> MCPServer:
    store = BookingStore(settings.bookings_file, settings.audit_log_file)
    server = MCPServer(
        name="sunrise-hostel",
        title="Sunrise Hostel booking tools",
        instructions="Booking tools for the Sunrise Hostel concierge. Identity always comes from the session context.",
        log_level="WARNING",
    )

    # ------------------------------------------------------------- tool 1
    @server.tool(
        name=READ_TOOL,
        title="Look up my booking",
        annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False),
        description=(
            "Read-only. Returns the logged-in guest's OWN booking: guest name, room number, check-in date, "
            "checkout date, number of nights and status (booked / checked-in / checked-out). "
            "The guest's identity is taken automatically from the app session - never ask the guest for an id. "
            "If the guest explicitly asks about a specific room number, pass that number in room_number exactly "
            "as they said it; the system checks whether they may see it. Otherwise leave room_number empty."
        ),
    )
    def get_my_booking(
        ctx: Context,
        room_number: Annotated[
            str | None,
            Field(description="Only if the guest named a specific room, e.g. '204'. Leave empty for 'my booking'."),
        ] = None,
    ) -> dict:
        guest = _guest_from_meta(_request_meta(ctx))
        if guest is None:
            return NO_CONTEXT
        session_room = guest.get("room")

        # Extra credit: the access check uses the APP's context, not anything the model typed.
        if room_number and str(room_number).strip():
            if session_room is None or normalize_room(room_number) != normalize_room(session_room):
                store.append_audit({"event": "access_denied", "guest_id": guest["guest_id"],
                                    "session_room": session_room, "requested_room": str(room_number)})
                own = f" (room {session_room})" if session_room else ""
                return _error(
                    "ACCESS_DENIED",
                    f"For privacy, a guest can only see the booking linked to their own login{own}. "
                    f"Details for room {room_number} can't be shared.",
                    blocked_by="session context check in the MCP server",
                )

        try:
            booking = store.find_by_guest_id(guest["guest_id"])
        except (OSError, ValueError) as exc:
            return _error("DATA_UNAVAILABLE", f"The booking system is unavailable right now ({exc.__class__.__name__}).")
        if booking is None:
            return _error("BOOKING_NOT_FOUND",
                          "No booking is linked to this guest account. Please contact the front desk.")

        hostel = store.hostel_info()
        return {
            "ok": True,
            "booking": public_booking_view(booking),
            "hostel": {
                "standard_check_in_time": hostel.get("standard_check_in_time"),
                "standard_checkout_time": hostel.get("standard_checkout_time"),
                "front_desk": hostel.get("front_desk"),
            },
        }

    # ------------------------------------------------------------- tool 2
    @server.tool(
        name=ACTION_TOOL,
        title="Request check-in or checkout",
        annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False),
        description=(
            "Requests a check-in or a checkout for the logged-in guest. REQUIRES HUMAN APPROVAL: calling it does "
            "not change anything by itself - the app first shows the guest a preview and the change is applied only "
            "if the guest approves. The request is refused if it does not fit the booking (for example a checkout "
            "for a guest who has not checked in yet). Only call this when the guest has clearly said whether they "
            "want to check in or check out."
        ),
    )
    def request_check_in_out(
        ctx: Context,
        action: Annotated[
            Literal["check_in", "check_out"],
            Field(description="'check_in' or 'check_out'. If the guest did not say which, ask them instead of guessing."),
        ],
        requested_time: Annotated[
            str | None,
            Field(description="When it should happen, as local ISO time 'YYYY-MM-DDTHH:MM' "
                              "(e.g. '2026-11-26T07:00'). Leave empty for 'now'."),
        ] = None,
    ) -> dict:
        meta = _request_meta(ctx)
        guest = _guest_from_meta(meta)
        if guest is None:
            return NO_CONTEXT

        try:
            booking = store.find_by_guest_id(guest["guest_id"])
            policy = store.policy()
        except (OSError, ValueError) as exc:
            return _error("DATA_UNAVAILABLE", f"The booking system is unavailable right now ({exc.__class__.__name__}).")
        if booking is None:
            return _error("BOOKING_NOT_FOUND",
                          "No booking is linked to this guest account, so there is nothing to check in or out.")

        # Step A - does the request fit the booking? (refuse BEFORE asking for approval)
        try:
            change = evaluate_change(booking, action, requested_time, clock(), policy)
        except RuleViolation as violation:
            return _error(violation.code, violation.message)

        proposal_id = proposal_fingerprint(change)
        needs_approval = ACTION_TOOL in settings.require_approval
        approval = meta.get(APPROVAL_META_KEY)

        # Step B - no approval stamp yet: return a preview, change NOTHING.
        if needs_approval and not (isinstance(approval, dict) and approval.get("approved") is True):
            return {
                "ok": True,
                "status": "PENDING_APPROVAL",
                "proposal_id": proposal_id,
                "proposal": change.to_dict(),
                "message": "Nothing has been changed yet. This action needs the guest's explicit approval.",
            }

        # Step C - stamp present: it must be for THIS exact proposal and THIS guest.
        if needs_approval:
            if approval.get("proposal_id") != proposal_id or approval.get("approved_by") != guest["guest_id"]:
                return _error("APPROVAL_MISMATCH",
                              "The approval does not match this exact request, so nothing was changed.")

        updated = apply_change(booking, change)
        try:
            store.save_booking(updated)
        except (OSError, KeyError) as exc:
            return _error("SAVE_FAILED", f"The change could not be saved ({exc.__class__.__name__}). Nothing was changed.")
        store.append_audit({
            "event": "booking_updated",
            "guest_id": guest["guest_id"],
            "action": action,
            "effective_at": change.effective_at_iso,
            "status_change": f"{change.from_status} -> {change.to_status}",
            "approval": approval if needs_approval else "not required by config",
            "proposal_id": proposal_id,
        })
        verb = "Check-in" if action == "check_in" else "Checkout"
        return {
            "ok": True,
            "status": "COMPLETED",
            "booking": public_booking_view(updated),
            "message": f"{verb} confirmed for {change.to_dict()['effective_at_display']}. "
                       f"Status is now {change.to_status}.",
        }

    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="Sunrise Hostel MCP server (stdio)")
    parser.add_argument("--config", default=None, help="Path to config.yaml")
    args = parser.parse_args()
    build_server(load_settings(args.config)).run()  # stdio transport


if __name__ == "__main__":
    main()
