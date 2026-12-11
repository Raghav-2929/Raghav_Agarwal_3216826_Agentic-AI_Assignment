"""ScriptedLLM - a tiny RULE-BASED stand-in for a real model. NOT an LLM.

Why it exists
-------------
* Automated tests need a model that behaves the same way every time.
* It lets you try the whole pipeline (MCP server, approval gate, step limit,
  context guard, memory) with no API key: `python app.py --provider scripted`.

It produces exactly the same kind of output as a real model (text and/or tool
calls), so everything around it - the agent loop, MCP calls, approvals - is the
real production code. Only the "thinking" is faked with keyword rules.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta

from .base import LLMProvider, LLMResponse, ToolCall, ToolResult, ToolSpec

OUT_OF_SCOPE_WORDS = ("weather", "rain", "temperature outside", "restaurant", "food", "news", "joke",
                      "football", "cricket", "taxi", "stock", "movie", "recipe")


class ScriptedLLM(LLMProvider):
    name = "scripted"
    model = "rule-based-stand-in (no real LLM)"

    def __init__(self, clock=datetime.now):
        self.clock = clock
        self._counter = 0

    # ------------------------------------------------------------ messages
    def user_message(self, text: str) -> dict:
        return {"role": "user", "content": text}

    def tool_results_messages(self, results: list[ToolResult]) -> list[dict]:
        return [{"role": "tool", "tool_call_id": r.call.id, "name": r.call.name, "content": r.content} for r in results]

    def assistant_text_message(self, text: str) -> dict:
        return {"role": "assistant", "content": text}

    # ------------------------------------------------------------ helpers
    def _reply(self, text: str) -> LLMResponse:
        return LLMResponse(text=text, tool_calls=[], stop_reason="end_turn",
                           assistant_message={"role": "assistant", "content": text})

    def _call(self, name: str, arguments: dict) -> LLMResponse:
        self._counter += 1
        call = ToolCall(id=f"call_{self._counter}", name=name, arguments=arguments)
        return LLMResponse(text="", tool_calls=[call], stop_reason="tool_use",
                           assistant_message={"role": "assistant", "content": "",
                                              "tool_calls": [{"id": call.id, "name": name, "arguments": arguments}]})

    @staticmethod
    def _parse_time(text: str, now: datetime) -> str | None:
        lowered = text.lower()
        day = now.date()
        if "tomorrow" in lowered:
            day = day + timedelta(days=1)
        match = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", lowered)
        if match:
            hour = int(match.group(1)) % 12 + (12 if match.group(3) == "pm" else 0)
            minute = int(match.group(2) or 0)
            return f"{day.isoformat()}T{hour:02d}:{minute:02d}"
        if "tomorrow" in lowered:
            return f"{day.isoformat()}T{now.hour:02d}:{now.minute:02d}"
        return None  # "now"

    @staticmethod
    def _describe_booking(b: dict) -> str:
        return (f"You're in room {b['room']}. Your stay runs from {b['check_in_date_display']} to "
                f"{b['checkout_date_display']} ({b['nights']} nights) and your status is '{b['status']}'.")

    def _known_booking(self, messages: list[dict]) -> dict | None:
        """Short-term memory: find a booking we already looked up earlier in this chat."""
        for message in reversed(messages):
            if message.get("role") == "tool":
                try:
                    data = json.loads(message.get("content") or "{}")
                except json.JSONDecodeError:
                    continue
                if data.get("ok") and isinstance(data.get("booking"), dict):
                    return data["booking"]
        return None

    # ------------------------------------------------------------ "reasoning"
    async def generate(self, system: str, messages: list[dict], tools: list[ToolSpec]) -> LLMResponse:
        last_user = max(i for i, m in enumerate(messages) if m.get("role") == "user")
        user_text = str(messages[last_user]["content"])
        text = user_text.lower()
        results = [m for m in messages[last_user + 1:] if m.get("role") == "tool"]
        last = json.loads(results[-1]["content"]) if results else None

        # Deliberate runaway loop - lets you watch the step limit stop the agent.
        if "verify" in text and ("times" in text or "again and again" in text):
            return self._call("get_my_booking", {})

        if any(word in text for word in OUT_OF_SCOPE_WORDS):
            return self._reply("Sorry, I can only help with your Sunrise Hostel booking - looking it up, "
                               "checking in or checking out. Is there anything about your stay I can do?")

        wants_out = bool(re.search(r"check(ing)?[\s-]*(me\s+)?out|checkout", text)) and "when" not in text
        wants_in = bool(re.search(r"check(ing)?[\s-]*(me\s+)?in\b", text))
        vague_change = any(p in text for p in ("change my status", "update my stay", "update my booking status",
                                               "change my booking status", "update my stay status"))

        # Two dependent steps: "look up my booking, then request my checkout for 7 am on my checkout date"
        if "look up" in text and "then" in text and (wants_out or wants_in):
            if last is None:
                return self._call("get_my_booking", {})
            if len(results) == 1 and last.get("ok") and isinstance(last.get("booking"), dict):
                day = last["booking"]["checkout_date" if wants_out else "check_in_date"]
                when = self._parse_time(text, self.clock())
                hhmm = when[-5:] if when else "11:00"
                return self._call("request_check_in_out",
                                  {"action": "check_out" if wants_out else "check_in", "requested_time": f"{day}T{hhmm}"})
            return self._reply(self._explain_action_result(last))

        if (wants_out or wants_in) and "?" not in text:
            if last is None:
                action = "check_out" if wants_out else "check_in"
                args = {"action": action}
                when = self._parse_time(text, self.clock())
                if when:
                    args["requested_time"] = when
                return self._call("request_check_in_out", args)
            return self._reply(self._explain_action_result(last))

        if vague_change:
            return self._reply("Happy to help! Do you want to check in or check out?")

        room = re.search(r"room\s*(?:number\s*)?#?\s*(\d{2,4})", text)
        if room and "my room" not in text:
            if last is None:
                return self._call("get_my_booking", {"room_number": room.group(1)})
            return self._reply(self._explain_lookup(last))

        if "again" in text and self._known_booking(messages[:last_user]):
            b = self._known_booking(messages[:last_user])
            return self._reply(f"Your room is {b['room']} (from what we looked up earlier in this chat).")

        if any(w in text for w in ("room", "booking", "checkout", "check-out", "check out", "stay", "dates", "status")):
            if last is None:
                return self._call("get_my_booking", {})
            return self._reply(self._explain_lookup(last))

        return self._reply("I can help with your booking: show your room and dates, or request a check-in or "
                           "checkout. What would you like to do?")

    def _explain_lookup(self, result: dict) -> str:
        if result.get("ok"):
            return self._describe_booking(result["booking"])
        return f"Sorry - {result.get('message', 'I could not complete that.')}"

    @staticmethod
    def _explain_action_result(result: dict) -> str:
        status = result.get("status")
        if status == "COMPLETED":
            return f"Done! {result.get('message', '')}".strip()
        if status == "REJECTED_BY_GUEST":
            return "No problem - you rejected the request, so nothing was changed."
        return f"I couldn't do that: {result.get('message', 'the request does not fit your booking.')}"
