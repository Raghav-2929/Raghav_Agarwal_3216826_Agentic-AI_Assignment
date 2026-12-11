"""The agent loop - this is where the "agent" lives.

    guest message
        |
        v
    +-> ask the model (full history + tool list) ------------+
    |       |                                                |
    |   model wants tools?  -- no -->  final answer, done    |
    |       | yes                                            |
    |   step limit reached? -- yes --> stop with a message   |
    |       | no                                             |
    |   for each tool call:                                  |
    |       needs approval (config)? -- yes --> preview,     |
    |           ask the human, commit only if approved       |
    |       else: call the MCP tool                          |
    |       add the result to memory                         |
    +-------------------------------------------------------+

The loop runs here, in the agent host (our Python process) - not inside the
model and not inside the MCP server.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime

from .approval import ApprovalDecision, ApprovalPolicy, ApprovalRequest, Approver
from .context import GuestContext
from .llm import LLMError, LLMProvider, ToolCall, ToolResult, ToolSpec
from .mcp_client import HostelMCPClient, ToolOutcome
from .memory import SessionMemory
from .prompts import build_system_prompt
from .settings import Settings
from .tracing import Trace


@dataclass
class AgentReply:
    text: str
    tool_steps_used: int
    stopped_by_step_limit: bool = False
    approvals: list[ApprovalDecision] = field(default_factory=list)


def step_limit_message(limit: int) -> str:
    steps = "tool step" if limit == 1 else "tool steps"
    return (f"I've stopped here because I reached my limit of {limit} {steps} for a single request, "
            "and I don't want to keep going round in circles. Nothing else was changed. "
            "Could you ask again, one thing at a time?")


class HostelConciergeAgent:
    def __init__(self, *, llm: LLMProvider, mcp: HostelMCPClient, guest: GuestContext, settings: Settings,
                 approver: Approver, trace: Trace | None = None, clock=datetime.now):
        self.llm = llm
        self.mcp = mcp
        self.guest = guest                      # set by the app at login - never by the model
        self.settings = settings
        self.max_tool_steps = settings.max_tool_steps
        self.policy = ApprovalPolicy(settings.require_approval)
        self.approver = approver
        self.memory = SessionMemory()
        self.trace = trace or Trace()
        self.clock = clock
        # Tools are DISCOVERED from the MCP server, not hard-coded.
        self.tools = [ToolSpec(t.name, t.description or "", t.input_schema) for t in mcp.tools]
        self.trace.add("session_start", guest_name=guest.guest_name, guest_id=guest.guest_id, room=guest.room,
                       provider=llm.name, model=llm.model, max_tool_steps=self.max_tool_steps,
                       tools=[t.name for t in self.tools], approval_required=sorted(self.policy.tools))

    # ================================================================ loop
    async def ask(self, user_text: str) -> AgentReply:
        self.trace.add("user_message", text=user_text)
        self.memory.add(self.llm.user_message(user_text))
        system = build_system_prompt(self.guest.guest_name, self.clock())
        tool_steps = 0
        model_calls = 0
        approvals: list[ApprovalDecision] = []

        while True:
            model_calls += 1
            self.trace.add("llm_call", call=model_calls, messages=len(self.memory), tools=len(self.tools),
                           tool_steps=tool_steps, max_tool_steps=self.max_tool_steps)
            try:
                response = await self.llm.generate(system, self.memory.messages, self.tools)
            except LLMError as exc:
                return self._fail(f"Sorry, I'm having trouble reaching my language model right now ({exc}). "
                                  "Your booking was not changed.", tool_steps)

            self.trace.add("llm_response", text=response.text, stop_reason=response.stop_reason,
                           usage=response.usage,
                           tool_calls=[{"name": c.name, "arguments": c.arguments} for c in response.tool_calls])
            self.memory.add(response.assistant_message)

            # 1) No tool calls -> the model has its final answer.
            if not response.tool_calls:
                text = response.text or "Sorry, I don't have an answer for that."
                self.trace.add("final_answer", text=text, tool_steps=tool_steps)
                return AgentReply(text, tool_steps, approvals=approvals)

            # 2) Step limit: the model wants MORE tools but the budget is used up -> stop.
            if tool_steps >= self.max_tool_steps:
                pending = [c.name for c in response.tool_calls]
                skipped = [ToolResult(c, json.dumps({"ok": False, "error_code": "STEP_LIMIT_REACHED",
                                                     "message": "Not executed: tool step limit reached."}), True)
                           for c in response.tool_calls]
                # Answer every pending call so the history stays valid for the next turn.
                self.memory.add(*self.llm.tool_results_messages(skipped))
                text = step_limit_message(self.max_tool_steps)
                self.memory.add(self.llm.assistant_text_message(text))
                self.trace.add("step_limit_reached", max_tool_steps=self.max_tool_steps, pending=pending)
                self.trace.add("final_answer", text=text, tool_steps=tool_steps)
                return AgentReply(text, tool_steps, stopped_by_step_limit=True, approvals=approvals)

            # 3) Run this round of tool calls.
            tool_steps += 1
            results = []
            for call in response.tool_calls:
                result, decision = await self._run_tool(call)
                if decision is not None:
                    approvals.append(decision)
                results.append(result)
            self.memory.add(*self.llm.tool_results_messages(results))

    # ========================================================== tool calls
    async def _run_tool(self, call: ToolCall) -> tuple[ToolResult, ApprovalDecision | None]:
        if call.argument_error:
            return self._error_result(call, "INVALID_ARGUMENTS", call.argument_error), None
        if call.name not in {t.name for t in self.tools}:
            return self._error_result(call, "UNKNOWN_TOOL", f"There is no tool called '{call.name}'."), None

        if self.policy.requires_approval(call.name):
            return await self._run_with_approval(call)

        outcome = await self._call_mcp(call)
        return self._to_result(call, outcome), None

    async def _run_with_approval(self, call: ToolCall) -> tuple[ToolResult, ApprovalDecision | None]:
        """Human approval, enforced in code:
        preview (no stamp) -> show the guest -> approve? -> commit WITH a stamp for that exact preview."""
        preview = await self._call_mcp(call, requires_approval=True)

        if preview.status != "PENDING_APPROVAL":
            # The server refused (e.g. checkout before arrival) - don't bother the guest with an approval.
            if not preview.ok:
                self.trace.add("approval_skipped", error_code=(preview.data or {}).get("error_code"))
            return self._to_result(call, preview), None

        proposal = preview.data["proposal"]
        request = ApprovalRequest(call.name, call.arguments, proposal, preview.data["proposal_id"])
        self.trace.add("approval_required", tool=call.name, summary=proposal.get("summary"),
                       proposal_id=request.proposal_id, proposal=proposal)
        decision = await self.approver.decide(request)
        self.trace.add("approval_decision", approved=decision.approved, decided_by=decision.decided_by)

        if not decision.approved:
            payload = {"ok": False, "status": "REJECTED_BY_GUEST",
                       "message": "The guest rejected the proposed action. Nothing was changed."}
            return ToolResult(call, json.dumps(payload), is_error=False), decision

        stamp = {
            "approved": True,
            "proposal_id": request.proposal_id,
            "approved_by": self.guest.guest_id,
            "approved_at": self.clock().isoformat(timespec="seconds"),
            "decided_by": decision.decided_by,
        }
        final = await self._call_mcp(call, approval=stamp)
        return self._to_result(call, final), decision

    async def _call_mcp(self, call: ToolCall, *, approval: dict | None = None,
                        requires_approval: bool = False) -> ToolOutcome:
        self.trace.add("tool_call", name=call.name, arguments=call.arguments,
                       context=self.guest.to_meta(), requires_approval=requires_approval,
                       with_approval_stamp=approval is not None)
        outcome = await self.mcp.call_tool(call.name, call.arguments, guest=self.guest, approval=approval)
        self.trace.add("tool_result", name=call.name, ok=outcome.ok, result=outcome.data or outcome.text)
        return outcome

    # ============================================================ helpers
    @staticmethod
    def _to_result(call: ToolCall, outcome: ToolOutcome) -> ToolResult:
        return ToolResult(call, outcome.text, is_error=outcome.is_error)

    def _error_result(self, call: ToolCall, code: str, message: str) -> ToolResult:
        payload = {"ok": False, "error_code": code, "message": message}
        self.trace.add("tool_result", name=call.name, ok=False, result=payload)
        return ToolResult(call, json.dumps(payload), is_error=True)

    def _fail(self, text: str, tool_steps: int) -> AgentReply:
        # Keep the history well-formed (user -> assistant) even after a failure.
        self.memory.add(self.llm.assistant_text_message(text))
        self.trace.add("error", message=text)
        self.trace.add("final_answer", text=text, tool_steps=tool_steps)
        return AgentReply(text, tool_steps)

    def reset_memory(self) -> None:
        self.memory.clear()
