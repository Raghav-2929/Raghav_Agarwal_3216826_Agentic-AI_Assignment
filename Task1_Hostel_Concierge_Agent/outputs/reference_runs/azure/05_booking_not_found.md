# Scenario 05_booking_not_found

- **description**: Logged-in account G-9999 has no booking.
- **provider**: azure / gpt-5.1
- **run_at**: 2026-11-25T14:06:52
- **logged_in_as**: Guest (guest_id=G-9999, room=None)
- **max_tool_steps**: 4
- **approvals**: answered by ScriptedApprover (simulates the guest typing approve/reject)

| Time | Event | Details |
|---|---|---|
| 14:06:57 | [session] session_start | guest=Guest (context: guest_id=G-9999, room=None) provider=azure model=gpt-5.1 max_tool_steps=4 |
| 14:06:57 | [guest] user_message | "Can you show me my booking?" |
| 14:06:57 | [model] llm_call | model call #1 - sending 1 messages of history + 2 tool schemas (tool steps used so far: 0/4) |
| 14:06:59 | [model] llm_response | model wants tool(s): get_my_booking({}) |
| 14:06:59 | [tool ->] tool_call | MCP tools/call get_my_booking args={} - context sent in _meta: {'guest_id': 'G-9999', 'room': None, 'session_id': '18b90a21e721'} |
| 14:06:59 | [tool <-] tool_result | get_my_booking -> ok=False {"ok": false, "error_code": "BOOKING_NOT_FOUND", "message": "No booking is linked to this guest account. Please contact the front desk."} |
| 14:06:59 | [model] llm_call | model call #2 - sending 3 messages of history + 2 tool schemas (tool steps used so far: 1/4) |
| 14:07:01 | [model] llm_response | model answered (stop_reason=stop) |
| 14:07:01 | [agent] final_answer | "I’m not seeing any booking linked to your guest account right now.  <br><br>Please visit or call the front desk so they can check under your name, email, or confirmation number and link your booking to the app if needed." (tool steps used: 1) |
