"""Short-term memory (technical requirement 4).

The whole message history of the current chat session lives here, in RAM:
guest messages, model replies, tool calls and tool results. Every model call
receives the full history, which is why a follow-up such as
"and what is my room again?" works.

It is append-only (earlier messages are never edited) and is cleared when the
session ends - it is *short-term* memory, not a database.
"""

from __future__ import annotations

import copy


class SessionMemory:
    def __init__(self) -> None:
        self._messages: list[dict] = []

    def add(self, *messages: dict) -> None:
        self._messages.extend(messages)

    @property
    def messages(self) -> list[dict]:
        """A copy, so callers can't accidentally rewrite history."""
        return copy.deepcopy(self._messages)

    def clear(self) -> None:
        self._messages.clear()

    def __len__(self) -> int:
        return len(self._messages)

    def user_turns(self) -> int:
        return sum(1 for m in self._messages if m.get("role") == "user" and isinstance(m.get("content"), str))
