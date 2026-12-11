# Design Note: Sunrise Hostel Concierge Agent

**Raghav Agarwal (3216826)**: NAGP Agentic-AI, Band 2–3.1, Task 1

**Why this is an agent and not a chatbot.** A chatbot maps one message to one reply from what the model already knows. This agent works toward a goal: it decides for itself which tool to call (`get_my_booking` or `request_check_in_out`), runs it against live data, reads the result and decides what to do next, possibly over several tool rounds, before it answers. It can also change the world (a booking's status), so it has guardrails a chatbot doesn't need: a step limit, human approval, and identity it can't forge. The model makes the decisions, and the code decides what the model is allowed to do.

**Where the loop runs.** It runs in the agent host, `HostelConciergeAgent.ask()` in `hostel_agent/agent.py`, which is our own Python process. It doesn't run inside the LLM or inside the MCP server. On each pass it sends the session history and the tool schemas (discovered over MCP `tools/list`) to the model. If the model asks for tools, the host executes them through the MCP client and appends the results to memory. The loop ends when the model answers in plain text. Parallel tool calls are switched off, so each round is exactly one tool call. If the model still wants tools after `agent.max_tool_steps` rounds (set in `config.yaml`), the host doesn't execute them. It records "not executed" results so the history stays valid and replies with a clear stop message. Short-term memory is the per-session message list (`memory.py`), and that's why "what is my room again?" works.

**How approval is enforced in code.** `config.yaml → approval.require_approval` lists the tools that must pause. Before every tool call the loop checks that list (`ApprovalPolicy`). This check happens in code, so it holds even if the model "thinks" it's already approved. For a listed tool:
1. The host calls the MCP tool **without** an approval stamp. The server validates the request against the booking rules (an invalid request, such as a checkout before arrival, is refused here and the guest is never asked). It returns a **preview** and a `proposal_id` and changes nothing.
2. The host shows the preview, and the guest must type *approve* or *reject*.
3. Only after *approve* does the host call again with an approval stamp in the MCP `_meta` field. The server reads the **same** config and commits only if the stamp's `proposal_id` matches this exact change and guest. Rejections and forged or mismatched stamps change nothing.

The system prompt only *explains* approval. Two locks in code enforce it: the host gate and the server-side stamp check.

**Agent context (extra credit).** At login the app creates a `GuestContext(guest_id, room)`, and every MCP call carries it in `_meta`. No tool schema has an id or room parameter, so the model can't supply one. Typed claims like "I'm in room 204" are just text. In R3, `get_my_booking(room_number="204")` is compared with the context room (305) and returns `ACCESS_DENIED`.
