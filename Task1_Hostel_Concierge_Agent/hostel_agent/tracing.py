"""Trace of everything the agent does - the evidence for the reference prompts.

The agent loop records events (model call, tool call, approval, result ...).
Listeners can print them live (the CLI does), and the whole trace can be saved
as Markdown (for humans) and JSON (for machines).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

ICONS = {
    "session_start": "[session]",
    "user_message": "[guest]",
    "llm_call": "[model]",
    "llm_response": "[model]",
    "tool_call": "[tool ->]",
    "tool_result": "[tool <-]",
    "approval_required": "[PAUSE]",
    "approval_decision": "[decision]",
    "approval_skipped": "[refused early]",
    "step_limit_reached": "[STEP LIMIT]",
    "final_answer": "[agent]",
    "error": "[error]",
}


@dataclass
class TraceEvent:
    kind: str
    data: dict
    at: str = field(default_factory=lambda: datetime.now().strftime("%H:%M:%S"))


class Trace:
    def __init__(self, title: str = "Agent trace", **info):
        self.title = title
        self.info = info
        self.events: list[TraceEvent] = []
        self._listeners: list[Callable[[TraceEvent], None]] = []

    def subscribe(self, listener: Callable[[TraceEvent], None]) -> None:
        self._listeners.append(listener)

    def add(self, kind: str, **data) -> TraceEvent:
        event = TraceEvent(kind=kind, data=data)
        self.events.append(event)
        for listener in self._listeners:
            listener(event)
        return event

    # ------------------------------------------------------------- export
    def to_json(self) -> str:
        return json.dumps({"title": self.title, "info": self.info,
                           "events": [asdict(e) for e in self.events]}, indent=2, default=str)

    def to_markdown(self) -> str:
        lines = [f"# {self.title}", ""]
        for key, value in self.info.items():
            lines.append(f"- **{key}**: {value}")
        lines += ["", "| Time | Event | Details |", "|---|---|---|"]
        for event in self.events:
            lines.append(f"| {event.at} | {ICONS.get(event.kind, event.kind)} {event.kind} | "
                         f"{_md_cell(describe(event))} |")
        return "\n".join(lines) + "\n"

    def save(self, folder: Path, stem: str) -> tuple[Path, Path]:
        folder.mkdir(parents=True, exist_ok=True)
        md_path, json_path = folder / f"{stem}.md", folder / f"{stem}.json"
        md_path.write_text(self.to_markdown(), encoding="utf-8")
        json_path.write_text(self.to_json(), encoding="utf-8")
        return md_path, json_path


def _md_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", "<br>")


def _short(value, limit: int = 400) -> str:
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def describe(event: TraceEvent, limit: int = 400) -> str:
    """One readable line per event (used by Markdown export and the live CLI view)."""
    d = event.data
    k = event.kind
    if k == "session_start":
        return (f"guest={d.get('guest_name')} (context: guest_id={d.get('guest_id')}, room={d.get('room')}) "
                f"provider={d.get('provider')} model={d.get('model')} max_tool_steps={d.get('max_tool_steps')}")
    if k == "user_message":
        return f'"{d.get("text")}"'
    if k == "llm_call":
        return (f"model call #{d.get('call')} - sending {d.get('messages')} messages of history + "
                f"{d.get('tools')} tool schemas (tool steps used so far: {d.get('tool_steps')}/{d.get('max_tool_steps')})")
    if k == "llm_response":
        calls = ", ".join(f"{c['name']}({json.dumps(c['arguments'])})" for c in d.get("tool_calls", []))
        if calls:
            return f"model wants tool(s): {calls}" + (f' - said: "{_short(d["text"], 120)}"' if d.get("text") else "")
        return f'model answered (stop_reason={d.get("stop_reason")})'
    if k == "tool_call":
        approval = ""
        if d.get("requires_approval"):
            approval = " <needs approval: asking the server for a PREVIEW only - nothing changes>"
        elif d.get("with_approval_stamp"):
            approval = " <approval stamp attached in _meta: COMMIT>"
        return (f"MCP tools/call {d.get('name')} args={json.dumps(d.get('arguments'))}{approval} "
                f"- context sent in _meta: {d.get('context')}")
    if k == "tool_result":
        return f"{d.get('name')} -> ok={d.get('ok')} {_short(d.get('result'), limit)}"
    if k == "approval_required":
        return f"paused for human approval: {d.get('summary')} (proposal_id={d.get('proposal_id')})"
    if k == "approval_decision":
        verdict = "APPROVED" if d.get("approved") else "REJECTED"
        return f"{verdict} by {d.get('decided_by')}"
    if k == "approval_skipped":
        return f"request does not fit the booking ({d.get('error_code')}) - refused without asking for approval"
    if k == "step_limit_reached":
        return f"limit of {d.get('max_tool_steps')} tool steps reached; model still wanted: {d.get('pending')} - loop stopped"
    if k == "final_answer":
        return f'"{d.get("text")}" (tool steps used: {d.get("tool_steps")})'
    if k == "error":
        return str(d.get("message"))
    return _short(d)
