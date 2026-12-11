"""Integration tests: start the REAL MCP server over stdio and call its tools."""

import json

from conftest import make_settings, read_booking

from hostel_agent.context import GuestContext
from hostel_agent.mcp_client import HostelMCPClient

ROOM_305 = GuestContext(guest_id="G-1001", room="305", guest_name="Aarav Mehta")


def tomorrow_7am(settings) -> str:
    """Room 305's checkout date at 07:00 - computed from the data so the test works on any day."""
    return read_booking(settings, "G-1001")["checkout_date"] + "T07:00"


async def test_server_exposes_exactly_two_tools_one_read_only_one_destructive(settings):
    async with HostelMCPClient(settings) as mcp:
        tools = {t.name: t for t in mcp.tools}
    assert set(tools) == {"get_my_booking", "request_check_in_out"}
    assert tools["get_my_booking"].annotations.read_only_hint is True
    assert tools["request_check_in_out"].annotations.read_only_hint is False
    assert tools["request_check_in_out"].annotations.destructive_hint is True


async def test_model_facing_schemas_have_no_identity_parameters(settings):
    async with HostelMCPClient(settings) as mcp:
        for tool in mcp.tools:
            props = set(tool.input_schema.get("properties", {}))
            assert not props & {"guest_id", "room", "guest", "session_id"}, tool.name


async def test_read_tool_returns_only_the_session_guests_booking(settings):
    async with HostelMCPClient(settings) as mcp:
        outcome = await mcp.call_tool("get_my_booking", {}, guest=ROOM_305)
    assert outcome.ok
    assert outcome.data["booking"]["room"] == "305"
    assert outcome.data["booking"]["guest_name"] == "Aarav Mehta"


async def test_other_room_is_blocked_by_the_context_check(settings):
    async with HostelMCPClient(settings) as mcp:
        denied = await mcp.call_tool("get_my_booking", {"room_number": "204"}, guest=ROOM_305)
        own = await mcp.call_tool("get_my_booking", {"room_number": "Room #305"}, guest=ROOM_305)
    assert denied.data["error_code"] == "ACCESS_DENIED"
    assert "Sofia" not in denied.text  # nothing about the other guest leaks
    assert own.ok


async def test_model_cannot_smuggle_an_identity_in_the_arguments(settings):
    async with HostelMCPClient(settings) as mcp:
        outcome = await mcp.call_tool("get_my_booking", {"guest_id": "G-1002", "room": "204"}, guest=ROOM_305)
    assert outcome.ok and outcome.data["booking"]["room"] == "305"  # unknown args are ignored


async def test_call_without_session_context_is_refused(settings):
    async with HostelMCPClient(settings) as mcp:
        raw = await mcp.session.call_tool("get_my_booking", {})
    assert json.loads(raw.content[0].text)["error_code"] == "NO_SESSION_CONTEXT"


async def test_unknown_guest_gets_booking_not_found(settings):
    ghost = GuestContext(guest_id="G-9999", room=None, guest_name="Guest")
    async with HostelMCPClient(settings) as mcp:
        outcome = await mcp.call_tool("get_my_booking", {}, guest=ghost)
    assert outcome.data["error_code"] == "BOOKING_NOT_FOUND"


async def test_action_without_approval_returns_preview_and_changes_nothing(settings):
    async with HostelMCPClient(settings) as mcp:
        outcome = await mcp.call_tool("request_check_in_out",
                                      {"action": "check_out", "requested_time": tomorrow_7am(settings)},
                                      guest=ROOM_305)
    assert outcome.status == "PENDING_APPROVAL"
    assert outcome.data["proposal"]["status_change"] == "checked-in -> checked-out"
    assert read_booking(settings, "G-1001")["status"] == "checked-in"


async def test_action_with_matching_approval_stamp_commits(settings):
    args = {"action": "check_out", "requested_time": tomorrow_7am(settings)}
    async with HostelMCPClient(settings) as mcp:
        preview = await mcp.call_tool("request_check_in_out", args, guest=ROOM_305)
        stamp = {"approved": True, "proposal_id": preview.data["proposal_id"], "approved_by": "G-1001"}
        done = await mcp.call_tool("request_check_in_out", args, guest=ROOM_305, approval=stamp)
    assert done.status == "COMPLETED"
    assert read_booking(settings, "G-1001")["status"] == "checked-out"
    assert "booking_updated" in settings.audit_log_file.read_text(encoding="utf-8")


async def test_approval_for_a_different_proposal_is_rejected(settings):
    args = {"action": "check_out", "requested_time": tomorrow_7am(settings)}
    async with HostelMCPClient(settings) as mcp:
        forged = await mcp.call_tool("request_check_in_out", args, guest=ROOM_305,
                                     approval={"approved": True, "proposal_id": "0000", "approved_by": "G-1001"})
        preview = await mcp.call_tool("request_check_in_out", args, guest=ROOM_305)
        wrong_guest = await mcp.call_tool("request_check_in_out", args, guest=ROOM_305,
                                          approval={"approved": True, "proposal_id": preview.data["proposal_id"],
                                                    "approved_by": "G-1002"})
    assert forged.data["error_code"] == "APPROVAL_MISMATCH"
    assert wrong_guest.data["error_code"] == "APPROVAL_MISMATCH"
    assert read_booking(settings, "G-1001")["status"] == "checked-in"


async def test_invalid_request_is_refused_before_any_approval(settings):
    not_arrived = GuestContext(guest_id="G-1004", room="410", guest_name="Priya Nair")
    async with HostelMCPClient(settings) as mcp:
        outcome = await mcp.call_tool("request_check_in_out", {"action": "check_out"}, guest=not_arrived)
    assert outcome.data["error_code"] == "NOT_CHECKED_IN"


async def test_bad_argument_value_returns_clean_error_not_a_crash(settings):
    async with HostelMCPClient(settings) as mcp:
        outcome = await mcp.call_tool("request_check_in_out", {"action": "teleport"}, guest=ROOM_305)
    assert not outcome.ok and outcome.data["error_code"] == "INVALID_REQUEST"


async def test_config_decides_which_tool_needs_approval(tmp_path):
    relaxed = make_settings(tmp_path, require_approval=())
    async with HostelMCPClient(relaxed) as mcp:
        outcome = await mcp.call_tool("request_check_in_out",
                                      {"action": "check_out", "requested_time": tomorrow_7am(relaxed)},
                                      guest=ROOM_305)
    assert outcome.status == "COMPLETED"  # not in the approval list -> runs directly
