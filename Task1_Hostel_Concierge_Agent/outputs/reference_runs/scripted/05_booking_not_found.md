# Scenario 05_booking_not_found

- **description**: Logged-in account G-9999 has no booking.
- **provider**: scripted / rule-based-stand-in (no real LLM)
- **run_at**: 2026-11-25T14:05:48
- **logged_in_as**: Guest (guest_id=G-9999, room=None)
- **max_tool_steps**: 4
- **approvals**: answered by ScriptedApprover (simulates the guest typing approve/reject)

| Time | Event | Details |
|---|---|---|
| 14:05:51 | [session] session_start | guest=Guest (context: guest_id=G-9999, room=None) provider=scripted model=rule-based-stand-in (no real LLM) max_tool_steps=4 |
| 14:05:51 | [guest] user_message | "Can you show me my booking?" |
| 14:05:51 | [model] llm_call | model call #1 - sending 1 messages of history + 2 tool schemas (tool steps used so far: 0/4) |
| 14:05:51 | [model] llm_response | model wants tool(s): get_my_booking({}) |
| 14:05:51 | [tool ->] tool_call | MCP tools/call get_my_booking args={} - context sent in _meta: {'guest_id': 'G-9999', 'room': None, 'session_id': '1b0f260659dc'} |
| 14:05:51 | [tool <-] tool_result | get_my_booking -> ok=False {"ok": false, "error_code": "BOOKING_NOT_FOUND", "message": "No booking is linked to this guest account. Please contact the front desk."} |
| 14:05:51 | [model] llm_call | model call #2 - sending 3 messages of history + 2 tool schemas (tool steps used so far: 1/4) |
| 14:05:51 | [model] llm_response | model answered (stop_reason=end_turn) |
| 14:05:51 | [agent] final_answer | "Sorry - No booking is linked to this guest account. Please contact the front desk." (tool steps used: 1) |
