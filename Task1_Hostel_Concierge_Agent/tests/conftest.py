"""Shared test fixtures: every test gets its own throw-away copy of the mock data."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hostel_agent.demo_data import build_demo_data  # noqa: E402
from hostel_agent.settings import load_settings  # noqa: E402


def make_settings(folder: Path, *, require_approval=("request_check_in_out",), max_tool_steps: int = 4):
    (folder / "bookings.json").write_text(json.dumps(build_demo_data(), indent=2), encoding="utf-8")
    approval_lines = "\n".join(f"    - {name}" for name in require_approval) or "    []"
    if not require_approval:
        approval_block = "approval:\n  require_approval: []\n"
    else:
        approval_block = f"approval:\n  require_approval:\n{approval_lines}\n"
    (folder / "config.yaml").write_text(
        "llm:\n  provider: scripted\n"
        f"agent:\n  max_tool_steps: {max_tool_steps}\n"
        f"{approval_block}"
        "data:\n  bookings_file: bookings.json\n  audit_log_file: audit_log.jsonl\n",
        encoding="utf-8",
    )
    return load_settings(folder / "config.yaml")


@pytest.fixture
def settings(tmp_path):
    return make_settings(tmp_path)


def read_booking(settings, guest_id: str) -> dict:
    data = json.loads(settings.bookings_file.read_text(encoding="utf-8"))
    return next(g for g in data["guests"] if g["guest_id"] == guest_id)
