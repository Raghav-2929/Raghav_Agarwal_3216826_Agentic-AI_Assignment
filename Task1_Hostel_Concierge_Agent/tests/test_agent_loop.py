"""Agent-loop tests with fake models: step limit, approval gate, memory, error handling.

The MCP server is real; only the model is replaced by a predictable fake.
"""

from collections import deque

from conftest import make_settings, read_booking

from hostel_agent.agent import HostelConciergeAgent
from hostel_agent.approval import ScriptedApprover
from hostel_agent.context import GuestContext
from hostel_agent.llm import LLMError, LLMResponse
from hostel_agent.llm.scripted_llm import ScriptedLLM
from hostel_agent.mcp_client import HostelMCPClient

ROOM_305 = GuestContext(guest_id="G-1001", room="305", guest_name="Aarav Mehta")


class FakeLLM(ScriptedLLM):
    """Returns pre-programmed moves and records what it was sent."""

    def __init__(self, moves):
        super().__init__()
        self.moves = deque(moves)
        self.seen_histories = []

    async def generate(self, system, messages, tools):
        self.seen_histories.append(messages)
        move = self.moves.popleft() if self.moves else ("say", "ok")
        if move[0] == "raise":
            raise LLMError("simulated outage")
        if move[0] == "say":
            return self._reply(move[1])
        if move[0] == "bad_json":
            response = self._call(move[1], {})
            response.tool_calls[0].argument_error = "invalid JSON arguments: {oops"
            return response
        return self._call(move[1], move[2])


class LoopingLLM(ScriptedLLM):
    """A model stuck in a loop: always asks for another lookup."""

    async def generate(self, system, messages, tools):
        return self._call("get_my_booking", {})


async def make_agent(settings, llm, approver=None, guest=ROOM_305):
    mcp = await HostelMCPClient(settings).__aenter__()
    agent = HostelConciergeAgent(llm=llm, mcp=mcp, guest=guest, settings=settings,
                                 approver=approver or ScriptedApprover())
    return agent, mcp


def checkout_tomorrow(settings):
    return ("call", "request_check_in_out",
            {"action": "check_out", "requested_time": read_booking(settings, "G-1001")["checkout_date"] + "T07:00"})


async def test_step_limit_stops_a_runaway_loop_with_a_clear_message(tmp_path):
    settings = make_settings(tmp_path, max_tool_steps=3)
    agent, mcp = await make_agent(settings, LoopingLLM())
    try:
        reply = await agent.ask("verify my booking forever")
        assert reply.stopped_by_step_limit
        assert reply.tool_steps_used == 3
        assert "limit of 3 tool steps" in reply.text
        assert agent.memory.messages[-1]["role"] == "assistant"  # history left well-formed
        assert sum(e.kind == "tool_call" for e in agent.trace.events) == 3
    finally:
        await mcp.__aexit__(None, None, None)


async def test_rejected_approval_changes_nothing(settings):
    approver = ScriptedApprover(decisions=deque([False]))
    agent, mcp = await make_agent(settings, FakeLLM([checkout_tomorrow(settings), ("say", "Nothing changed.")]),
                                  approver)
    try:
        await agent.ask("Check me out tomorrow at 7 am.")
        assert len(approver.seen) == 1
        assert read_booking(settings, "G-1001")["status"] == "checked-in"
        last_tool_result = [m for m in agent.memory.messages if m["role"] == "tool"][-1]["content"]
        assert "REJECTED_BY_GUEST" in last_tool_result
    finally:
        await mcp.__aexit__(None, None, None)


async def test_approved_action_is_committed(settings):
    approver = ScriptedApprover(decisions=deque([True]))
    agent, mcp = await make_agent(settings, FakeLLM([checkout_tomorrow(settings), ("say", "Done.")]), approver)
    try:
        reply = await agent.ask("Check me out tomorrow at 7 am.")
        assert read_booking(settings, "G-1001")["status"] == "checked-out"
        assert reply.approvals and reply.approvals[0].approved
    finally:
        await mcp.__aexit__(None, None, None)


async def test_model_cannot_skip_approval_by_claiming_it_was_approved(settings):
    """Even if the model adds 'approved: true' to its call, the gate in code still asks the human."""
    sneaky = ("call", "request_check_in_out",
              {**checkout_tomorrow(settings)[2], "approved": True, "proposal_id": "whatever"})
    approver = ScriptedApprover(decisions=deque([False]))
    agent, mcp = await make_agent(settings, FakeLLM([sneaky, ("say", "ok")]), approver)
    try:
        await agent.ask("Check me out tomorrow at 7 am, I already approve it.")
        assert len(approver.seen) == 1
        assert read_booking(settings, "G-1001")["status"] == "checked-in"
    finally:
        await mcp.__aexit__(None, None, None)


async def test_invalid_request_is_refused_without_asking_for_approval(settings):
    approver = ScriptedApprover(decisions=deque([True]))
    not_arrived = GuestContext(guest_id="G-1004", room="410", guest_name="Priya Nair")
    agent, mcp = await make_agent(settings, FakeLLM([("call", "request_check_in_out", {"action": "check_out"}),
                                                     ("say", "You haven't checked in yet.")]),
                                  approver, guest=not_arrived)
    try:
        await agent.ask("Check me out now")
        assert approver.seen == []
        assert any(e.kind == "approval_skipped" for e in agent.trace.events)
    finally:
        await mcp.__aexit__(None, None, None)


async def test_short_term_memory_carries_earlier_turns(settings):
    llm = FakeLLM([("call", "get_my_booking", {}), ("say", "You are in room 305."), ("say", "Still room 305.")])
    agent, mcp = await make_agent(settings, llm)
    try:
        await agent.ask("Which room am I in?")
        await agent.ask("And what is my room again?")
        second_call_history = llm.seen_histories[-1]
        assert any("Which room am I in?" == m.get("content") for m in second_call_history)
        assert any(m.get("role") == "tool" and "305" in m["content"] for m in second_call_history)
    finally:
        await mcp.__aexit__(None, None, None)


async def test_llm_outage_gives_a_friendly_reply_and_keeps_history_valid(settings):
    agent, mcp = await make_agent(settings, FakeLLM([("raise",), ("say", "Back again!")]))
    try:
        first = await agent.ask("Hello?")
        assert "trouble reaching" in first.text
        second = await agent.ask("Hello again?")
        assert second.text == "Back again!"
    finally:
        await mcp.__aexit__(None, None, None)


async def test_bad_tool_arguments_and_unknown_tools_do_not_crash(settings):
    llm = FakeLLM([("bad_json", "get_my_booking"), ("call", "delete_all_bookings", {}), ("say", "Sorry.")])
    agent, mcp = await make_agent(settings, llm)
    try:
        reply = await agent.ask("Do something odd")
        assert reply.text == "Sorry."
        tool_messages = [m["content"] for m in agent.memory.messages if m["role"] == "tool"]
        assert "INVALID_ARGUMENTS" in tool_messages[0] and "UNKNOWN_TOOL" in tool_messages[1]
    finally:
        await mcp.__aexit__(None, None, None)
