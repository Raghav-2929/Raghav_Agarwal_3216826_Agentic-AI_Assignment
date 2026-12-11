"""Loads config.yaml into typed settings objects.

Both the agent host and the MCP server read the SAME config file, so the
"which tool needs approval" rule can never drift between them.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config.yaml"


class ConfigError(ValueError):
    """Raised when config.yaml is missing or has an invalid value."""


@dataclass(frozen=True)
class LLMSettings:
    provider: str = "auto"
    model: str | None = None
    max_output_tokens: int = 16000
    anthropic_effort: str = "medium"
    anthropic_refusal_fallback: bool = True
    temperature: float | None = 0.0
    parallel_tool_calls: bool = False


@dataclass(frozen=True)
class Settings:
    config_path: Path
    llm: LLMSettings
    max_tool_steps: int
    require_approval: frozenset[str]
    bookings_file: Path
    audit_log_file: Path

    def with_overrides(self, *, provider: str | None = None, model: str | None = None,
                       max_tool_steps: int | None = None) -> "Settings":
        """Return a copy with command-line overrides applied."""
        llm = self.llm
        if provider or model:
            llm = LLMSettings(
                provider=provider or llm.provider,
                model=model or llm.model,
                max_output_tokens=llm.max_output_tokens,
                anthropic_effort=llm.anthropic_effort,
                anthropic_refusal_fallback=llm.anthropic_refusal_fallback,
                temperature=llm.temperature,
                parallel_tool_calls=llm.parallel_tool_calls,
            )
        steps = self.max_tool_steps if max_tool_steps is None else _positive_int(max_tool_steps, "max_tool_steps")
        return Settings(
            config_path=self.config_path,
            llm=llm,
            max_tool_steps=steps,
            require_approval=self.require_approval,
            bookings_file=self.bookings_file,
            audit_log_file=self.audit_log_file,
        )


def _positive_int(value: Any, name: str) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"'{name}' must be a whole number, got {value!r}") from exc
    if number < 1:
        raise ConfigError(f"'{name}' must be at least 1, got {number}")
    return number


def load_settings(config_path: str | Path | None = None) -> Settings:
    """Read config.yaml (or the file named by HOSTEL_CONFIG_FILE)."""
    path = Path(config_path or os.environ.get("HOSTEL_CONFIG_FILE") or DEFAULT_CONFIG_PATH).resolve()
    if not path.exists():
        raise ConfigError(f"Config file not found: {path}")

    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    llm_raw = raw.get("llm") or {}
    agent_raw = raw.get("agent") or {}
    approval_raw = raw.get("approval") or {}
    data_raw = raw.get("data") or {}

    base_dir = path.parent

    def _resolve(value: str, default: str) -> Path:
        candidate = Path(value or default)
        return candidate if candidate.is_absolute() else (base_dir / candidate).resolve()

    temperature = llm_raw.get("temperature", 0.0)
    llm = LLMSettings(
        provider=str(llm_raw.get("provider") or "auto").lower(),
        model=llm_raw.get("model") or None,
        max_output_tokens=_positive_int(llm_raw.get("max_output_tokens", 16000), "max_output_tokens"),
        anthropic_effort=str(llm_raw.get("anthropic_effort") or "medium"),
        anthropic_refusal_fallback=bool(llm_raw.get("anthropic_refusal_fallback", True)),
        temperature=None if temperature is None else float(temperature),
        parallel_tool_calls=bool(llm_raw.get("parallel_tool_calls", False)),
    )

    approval_list = approval_raw.get("require_approval") or []
    if not isinstance(approval_list, list):
        raise ConfigError("'approval.require_approval' must be a list of tool names")

    return Settings(
        config_path=path,
        llm=llm,
        max_tool_steps=_positive_int(agent_raw.get("max_tool_steps", 4), "max_tool_steps"),
        require_approval=frozenset(str(name) for name in approval_list),
        bookings_file=_resolve(data_raw.get("bookings_file"), "data/bookings.json"),
        audit_log_file=_resolve(data_raw.get("audit_log_file"), "data/audit_log.jsonl"),
    )
