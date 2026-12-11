"""Provider-neutral interface between the agent loop and any LLM.

The agent loop (agent.py) only knows these small types. Each provider adapter
translates them to its own API format, so the loop, the approval gate and the
step limit are identical whichever model you use.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


class LLMError(RuntimeError):
    """The model could not be reached or returned something unusable."""


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict
    argument_error: str | None = None  # set when the model produced invalid JSON


@dataclass
class LLMResponse:
    text: str
    tool_calls: list[ToolCall]
    stop_reason: str
    assistant_message: dict              # provider-native message to store in memory
    usage: dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolResult:
    call: ToolCall
    content: str
    is_error: bool = False


class LLMProvider(ABC):
    name: str = "base"
    model: str = ""

    @abstractmethod
    async def generate(self, system: str, messages: list[dict], tools: list[ToolSpec]) -> LLMResponse:
        """One model call: read the history, return text and/or tool calls."""

    @abstractmethod
    def user_message(self, text: str) -> dict:
        ...

    @abstractmethod
    def tool_results_messages(self, results: list[ToolResult]) -> list[dict]:
        ...

    @abstractmethod
    def assistant_text_message(self, text: str) -> dict:
        ...
