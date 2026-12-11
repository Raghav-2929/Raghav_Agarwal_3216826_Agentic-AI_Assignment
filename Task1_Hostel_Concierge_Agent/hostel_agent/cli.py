"""Interactive terminal chat for the Sunrise Hostel concierge agent.

    python app.py                     # logged in as the guest in room 305
    python app.py --room 410          # a guest who has not arrived yet
    python app.py --guest-id G-9999   # an account with no booking ("not found")
    python app.py --max-steps 1       # make the step limit easy to hit
    python app.py --provider scripted # no API key needed (rule-based stand-in)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime

from dotenv import load_dotenv
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table

from .agent import HostelConciergeAgent
from .approval import ConsoleApprover
from .booking_store import BookingStore
from .context import LoginError, login
from .llm import LLMError, create_llm
from .mcp_client import HostelMCPClient
from .settings import PROJECT_ROOT, ConfigError, load_settings
from .tracing import ICONS, Trace, TraceEvent, describe

console = Console()

HELP = """[bold]Commands[/]
  /help            show this help
  /trace on|off    show or hide the live agent trace (tool calls, approvals, steps)
  /maxsteps N      change the tool-step limit for this session (e.g. /maxsteps 1)
  /history         show what is in short-term memory
  /save            save this session's trace to outputs/sessions/
  /reset           forget the conversation (clear short-term memory)
  /quit            exit"""

STYLE = {
    "llm_call": "dim", "llm_response": "cyan", "tool_call": "magenta", "tool_result": "green",
    "approval_required": "bold yellow", "approval_decision": "bold yellow", "approval_skipped": "yellow",
    "step_limit_reached": "bold red", "error": "bold red",
}


def make_live_printer(state: dict):
    def _print(event: TraceEvent) -> None:
        if not state["trace"] or event.kind in ("session_start", "user_message", "final_answer"):
            return
        style = STYLE.get(event.kind, "dim")
        line = escape(f"{ICONS.get(event.kind, event.kind)} {describe(event, limit=160)}")
        console.print(f"  [{style}]{line}[/]", highlight=False, soft_wrap=True)
    return _print


def summarize_message(message: dict) -> str:
    """One line per history entry, whatever the provider's message format."""
    parts = []
    content = message.get("content")
    if isinstance(content, str) and content:
        parts.append(content)
    elif isinstance(content, list):
        for block in content:
            kind = block.get("type")
            if kind == "text":
                parts.append(block.get("text", ""))
            elif kind == "tool_use":
                parts.append(f"<calls {block.get('name')}({json.dumps(block.get('input'))})>")
            elif kind == "tool_result":
                parts.append(f"<tool result: {str(block.get('content'))[:90]}>")
            elif kind == "thinking":
                parts.append("<thinking block>")
    for call in message.get("tool_calls") or []:
        fn = call.get("function", call)
        parts.append(f"<calls {fn.get('name')}({fn.get('arguments')})>")
    text = " ".join(p for p in parts if p) or "(empty)"
    return text if len(text) <= 150 else text[:147] + "..."


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Sunrise Hostel concierge agent (terminal chat)")
    who = parser.add_mutually_exclusive_group()
    who.add_argument("--room", default=None, help="Simulated login: the guest staying in this room (default 305)")
    who.add_argument("--guest-id", default=None, help="Simulated login by guest id (try G-9999 for 'not found')")
    parser.add_argument("--provider", default=None, help="auto | anthropic | azure | openai | scripted")
    parser.add_argument("--model", default=None, help="Override the model / Azure deployment name")
    parser.add_argument("--max-steps", type=int, default=None, help="Override agent.max_tool_steps")
    parser.add_argument("--config", default=None, help="Path to config.yaml")
    parser.add_argument("--no-trace", action="store_true", help="Hide the live agent trace")
    parser.add_argument("--list-guests", action="store_true", help="Show the demo logins and exit")
    return parser.parse_args(argv)


def show_guests(store: BookingStore) -> None:
    table = Table(title="Demo logins (mock data)")
    for col in ("guest_id", "name", "room", "check-in", "checkout", "status"):
        table.add_column(col)
    for g in store.list_guests():
        table.add_row(g["guest_id"], g["name"], g["room"], g["check_in_date"], g["checkout_date"], g["status"])
    console.print(table)


async def run_chat(args: argparse.Namespace) -> int:
    load_dotenv(PROJECT_ROOT / ".env")
    try:
        settings = load_settings(args.config).with_overrides(
            provider=args.provider, model=args.model, max_tool_steps=args.max_steps)
    except ConfigError as exc:
        console.print(f"[red]Config error:[/] {exc}")
        return 2

    store = BookingStore(settings.bookings_file, settings.audit_log_file)
    if args.list_guests:
        show_guests(store)
        return 0

    try:
        guest = login(store, room=args.room, guest_id=args.guest_id)
        llm = create_llm(settings.llm)
    except (LoginError, LLMError, FileNotFoundError) as exc:
        console.print(f"[red]{exc}[/]")
        return 2

    state = {"trace": not args.no_trace}
    trace = Trace("Interactive session", started=datetime.now().isoformat(timespec="seconds"))
    trace.subscribe(make_live_printer(state))

    async with HostelMCPClient(settings) as mcp:
        agent = HostelConciergeAgent(llm=llm, mcp=mcp, guest=guest, settings=settings,
                                     approver=ConsoleApprover(console), trace=trace)
        banner = Table.grid(padding=(0, 2))
        banner.add_row("[bold]Logged in as[/]", f"{guest.guest_name}  [dim](app session context: guest_id="
                                                 f"{guest.guest_id}, room={guest.room})[/]")
        banner.add_row("[bold]Model[/]", f"{llm.name} / {llm.model}")
        banner.add_row("[bold]MCP tools[/]", ", ".join(mcp.tool_names))
        banner.add_row("[bold]Needs approval[/]", ", ".join(sorted(settings.require_approval)) or "(none)")
        banner.add_row("[bold]Step limit[/]", f"{agent.max_tool_steps} tool steps per request")
        console.print(Panel(banner, title="[bold]Sunrise Hostel - Concierge Agent[/]", border_style="blue"))
        if llm.name == "scripted":
            console.print("[yellow]Note: provider 'scripted' is a rule-based stand-in, not a real LLM.[/]")
        console.print("[dim]Type /help for commands. Ask about your booking, check-in or checkout.[/]\n")

        while True:
            try:
                text = (await asyncio.to_thread(console.input, "[bold blue]You › [/]")).strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not text:
                continue
            if text.startswith("/"):
                command, _, value = text.partition(" ")
                command = command.lower()
                if command in ("/quit", "/exit"):
                    break
                if command == "/help":
                    console.print(HELP)
                elif command == "/trace":
                    state["trace"] = value.strip().lower() != "off"
                    console.print(f"[dim]Live trace {'on' if state['trace'] else 'off'}.[/]")
                elif command == "/maxsteps":
                    try:
                        agent.max_tool_steps = max(1, int(value))
                        console.print(f"[dim]Step limit is now {agent.max_tool_steps}.[/]")
                    except ValueError:
                        console.print("[red]Usage: /maxsteps 2[/]")
                elif command == "/history":
                    console.print(f"[dim]{len(agent.memory)} messages in short-term memory "
                                  f"({agent.memory.user_turns()} guest turns).[/]")
                    for message in agent.memory.messages:
                        console.print(f"[dim]- {message.get('role')}: {escape(summarize_message(message))}[/]",
                                      highlight=False)
                elif command == "/save":
                    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    md, _ = trace.save(PROJECT_ROOT / "outputs" / "sessions", f"session_{stamp}")
                    console.print(f"[dim]Saved trace to {md}[/]")
                elif command == "/reset":
                    agent.reset_memory()
                    console.print("[dim]Short-term memory cleared.[/]")
                else:
                    console.print("[red]Unknown command. Type /help.[/]")
                continue

            with console.status("[dim]thinking...[/]", spinner="dots") if not state["trace"] else _nullctx():
                reply = await agent.ask(text)
            style = "red" if reply.stopped_by_step_limit else "green"
            console.print(Panel(reply.text, title="Concierge", border_style=style,
                                subtitle=f"tool steps used: {reply.tool_steps_used}/{agent.max_tool_steps}"))
    console.print("[dim]Goodbye![/]")
    return 0


class _nullctx:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def main(argv=None) -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        sys.exit(asyncio.run(run_chat(parse_args(argv))))
    except KeyboardInterrupt:
        console.print("\n[dim]Goodbye![/]")
