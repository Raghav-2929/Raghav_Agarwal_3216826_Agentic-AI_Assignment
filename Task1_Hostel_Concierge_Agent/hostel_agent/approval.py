"""Human-in-the-loop approval (technical requirement 3).

`ApprovalPolicy` is built from config.yaml -> approval.require_approval.
The agent loop asks the policy BEFORE running any tool. If the tool is listed,
the loop pauses and an `Approver` (a human) must say approve or reject.
This happens in code, so it works even if the model "forgets" to ask.
"""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass, field
from typing import Iterable


@dataclass(frozen=True)
class ApprovalRequest:
    tool_name: str
    arguments: dict
    proposal: dict         # human-readable preview from the MCP server
    proposal_id: str       # fingerprint of this exact change


@dataclass(frozen=True)
class ApprovalDecision:
    approved: bool
    decided_by: str        # who/what made the decision (for the audit trail)
    note: str = ""


class ApprovalPolicy:
    def __init__(self, tools_requiring_approval: Iterable[str]):
        self.tools = frozenset(tools_requiring_approval)

    def requires_approval(self, tool_name: str) -> bool:
        return tool_name in self.tools


class Approver(ABC):
    @abstractmethod
    async def decide(self, request: ApprovalRequest) -> ApprovalDecision:
        ...


APPROVE_WORDS = {"approve", "approved", "a", "yes", "y"}
REJECT_WORDS = {"reject", "rejected", "r", "no", "n", "cancel"}


class ConsoleApprover(Approver):
    """Shows the proposal in the terminal and waits for the guest to type approve/reject."""

    def __init__(self, console=None):
        from rich.console import Console
        self.console = console or Console()

    async def decide(self, request: ApprovalRequest) -> ApprovalDecision:
        from rich.panel import Panel
        from rich.table import Table

        proposal = request.proposal
        table = Table.grid(padding=(0, 2))
        table.add_row("[bold]Action[/]", proposal.get("action", "").replace("_", " ").upper())
        table.add_row("[bold]Guest[/]", f"{proposal.get('guest_name')} - room {proposal.get('room')}")
        table.add_row("[bold]When[/]", str(proposal.get("effective_at_display")))
        table.add_row("[bold]Change[/]", str(proposal.get("status_change")))
        table.add_row("[bold]Proposal id[/]", request.proposal_id)
        self.console.print(Panel(table, title="[bold yellow]APPROVAL NEEDED - nothing has changed yet[/]",
                                 subtitle=proposal.get("summary", ""), border_style="yellow"))
        while True:
            answer = (await asyncio.to_thread(self.console.input,
                                              "[bold yellow]Type 'approve' or 'reject' › [/]")).strip().lower()
            if answer in APPROVE_WORDS:
                return ApprovalDecision(True, decided_by="guest (typed in console)")
            if answer in REJECT_WORDS:
                return ApprovalDecision(False, decided_by="guest (typed in console)")
            self.console.print("[dim]Please type approve or reject.[/]")


@dataclass
class ScriptedApprover(Approver):
    """Pre-set decisions - used by tests and by run_reference_prompts.py.
    Every request it receives is recorded so tests can assert on it."""

    decisions: deque = field(default_factory=deque)
    default: bool = False  # used when the queue is empty - safe default is REJECT
    seen: list = field(default_factory=list)
    label: str = "scripted approver (simulates the guest's click)"

    @classmethod
    def always(cls, approve: bool) -> "ScriptedApprover":
        return cls(default=approve)

    async def decide(self, request: ApprovalRequest) -> ApprovalDecision:
        self.seen.append(request)
        approved = bool(self.decisions.popleft()) if self.decisions else self.default
        return ApprovalDecision(approved, decided_by=self.label)
