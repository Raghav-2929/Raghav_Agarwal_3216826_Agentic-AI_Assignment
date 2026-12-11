"""MCP client used by the agent host.

* Starts the hostel MCP server as a child process and talks to it over stdio.
* Discovers the tools with `tools/list` (the agent does not hard-code them).
* Attaches the guest context (and, when approved, the approval stamp) to every
  `tools/call` request in the protocol's `_meta` field.
"""

from __future__ import annotations

import json
import sys
from contextlib import AsyncExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters, stdio_client

from .context import APPROVAL_META_KEY, GUEST_CONTEXT_META_KEY, GuestContext
from .settings import PROJECT_ROOT, Settings


@dataclass
class ToolOutcome:
    """Result of one MCP tool call, in a form the agent loop can reason about."""

    name: str
    arguments: dict
    ok: bool
    data: dict | None
    text: str          # what the LLM will read
    is_error: bool

    @property
    def status(self) -> str | None:
        return (self.data or {}).get("status")


class HostelMCPClient:
    def __init__(self, settings: Settings, server_log: Path | None = None):
        self.settings = settings
        self.server_log = server_log or (PROJECT_ROOT / "outputs" / "logs" / "mcp_server.log")
        self.session: ClientSession | None = None
        self.tools: list = []
        self._stack = AsyncExitStack()

    async def __aenter__(self) -> "HostelMCPClient":
        self.server_log.parent.mkdir(parents=True, exist_ok=True)
        errlog = self._stack.enter_context(self.server_log.open("a", encoding="utf-8"))
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "hostel_agent.mcp_server", "--config", str(self.settings.config_path)],
            cwd=str(PROJECT_ROOT),
        )
        try:
            read, write = await self._stack.enter_async_context(stdio_client(params, errlog=errlog))
            self.session = await self._stack.enter_async_context(ClientSession(read, write))
            await self.session.initialize()
            self.tools = list((await self.session.list_tools()).tools)
        except BaseException:
            await self._stack.aclose()
            raise
        return self

    async def __aexit__(self, *exc_info: Any) -> None:
        await self._stack.aclose()

    @property
    def tool_names(self) -> list[str]:
        return [tool.name for tool in self.tools]

    async def call_tool(self, name: str, arguments: dict, *, guest: GuestContext,
                        approval: dict | None = None) -> ToolOutcome:
        if self.session is None:
            raise RuntimeError("MCP client is not connected")

        meta: dict[str, Any] = {GUEST_CONTEXT_META_KEY: guest.to_meta()}
        if approval is not None:
            meta[APPROVAL_META_KEY] = approval

        try:
            result = await self.session.call_tool(name, arguments, read_timeout_seconds=30, meta=meta)
        except Exception as exc:  # transport problems must not crash the agent
            payload = {"ok": False, "error_code": "TOOL_CALL_FAILED",
                       "message": f"The booking system did not respond ({exc.__class__.__name__}). Nothing was changed."}
            return ToolOutcome(name, arguments, False, payload, json.dumps(payload), True)

        text = "\n".join(getattr(block, "text", "") for block in result.content
                         if getattr(block, "type", None) == "text").strip()
        data: dict | None = None
        if isinstance(result.structured_content, dict) and "ok" in result.structured_content:
            data = result.structured_content
        else:
            try:
                parsed = json.loads(text) if text else None
                data = parsed if isinstance(parsed, dict) else None
            except json.JSONDecodeError:
                data = None

        if result.is_error:
            # e.g. pydantic validation of bad arguments - turn into a clean, readable error
            payload = {"ok": False, "error_code": "INVALID_REQUEST", "message": text or "The tool rejected the request."}
            return ToolOutcome(name, arguments, False, payload, json.dumps(payload), True)

        ok = bool(data and data.get("ok"))
        return ToolOutcome(name, arguments, ok, data, json.dumps(data) if data else text, not ok)
