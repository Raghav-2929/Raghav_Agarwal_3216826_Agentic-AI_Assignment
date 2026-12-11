"""Chooses the LLM provider from config.yaml / command line / .env."""

from __future__ import annotations

import os

from ..settings import LLMSettings
from .base import LLMError, LLMProvider, LLMResponse, ToolCall, ToolResult, ToolSpec

__all__ = ["LLMError", "LLMProvider", "LLMResponse", "ToolCall", "ToolResult", "ToolSpec",
           "create_llm", "detect_provider"]


def detect_provider() -> str | None:
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    if os.environ.get("AZURE_OPENAI_API_KEY"):
        return "azure"
    if os.environ.get("OPENAI_API_KEY"):
        return "openai"
    return None


def create_llm(cfg: LLMSettings) -> LLMProvider:
    provider = cfg.provider
    if provider == "auto":
        provider = detect_provider()
        if provider is None:
            raise LLMError(
                "No LLM API key found. Copy .env.example to .env and add ANTHROPIC_API_KEY, "
                "AZURE_OPENAI_API_KEY (+ endpoint/deployment) or OPENAI_API_KEY. "
                "To try the plumbing without a key, run with --provider scripted."
            )

    if provider == "anthropic":
        from .anthropic_llm import AnthropicLLM
        return AnthropicLLM(model=cfg.model, max_tokens=cfg.max_output_tokens, effort=cfg.anthropic_effort,
                            refusal_fallback=cfg.anthropic_refusal_fallback,
                            parallel_tool_calls=cfg.parallel_tool_calls)
    if provider in ("openai", "azure"):
        from .openai_llm import OpenAICompatibleLLM
        return OpenAICompatibleLLM(flavour=provider, model=cfg.model, temperature=cfg.temperature,
                                   parallel_tool_calls=cfg.parallel_tool_calls)
    if provider == "scripted":
        from .scripted_llm import ScriptedLLM
        return ScriptedLLM()
    raise LLMError(f"Unknown provider '{provider}'. Use auto, anthropic, azure, openai or scripted.")
