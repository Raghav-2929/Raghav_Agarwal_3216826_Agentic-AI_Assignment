"""Optional extra provider adapter (official `anthropic` SDK, Messages API with tool use)."""

from __future__ import annotations

from .base import LLMError, LLMProvider, LLMResponse, ToolCall, ToolResult, ToolSpec


class AnthropicLLM(LLMProvider):
    name = "anthropic"
    DEFAULT_MODEL = "claude-opus-5-5"

    def __init__(self, model: str | None = None, max_tokens: int = 16000, effort: str = "medium",
                 refusal_fallback: bool = True, parallel_tool_calls: bool = False):
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover
            raise LLMError("The 'anthropic' package is not installed. Run: pip install -r requirements.txt") from exc
        self._sdk = anthropic
        self.client = anthropic.AsyncAnthropic()  # reads ANTHROPIC_API_KEY from the environment
        self.model = model or self.DEFAULT_MODEL
        self.max_tokens = max_tokens
        self.effort = effort
        self.refusal_fallback = refusal_fallback
        self.parallel_tool_calls = parallel_tool_calls

    async def generate(self, system: str, messages: list[dict], tools: list[ToolSpec]) -> LLMResponse:
        params = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": system,
            "messages": messages,
            "tools": [{"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools],
            "output_config": {"effort": self.effort},
            # auto = the model decides whether to call a tool; at most one call per turn when disabled
            "tool_choice": {"type": "auto", "disable_parallel_tool_use": not self.parallel_tool_calls},
        }
        sdk = self._sdk
        try:
            if self.refusal_fallback:
                # If a safety classifier declines, the API re-runs the request on a fallback model.
                response = await self.client.beta.messages.create(
                    **params, betas=["server-side-fallback-2026-07-01"], fallbacks="default")
            else:
                response = await self.client.messages.create(**params)
        except sdk.AuthenticationError as exc:
            raise LLMError("Anthropic rejected the API key (check ANTHROPIC_API_KEY in .env).") from exc
        except sdk.NotFoundError as exc:
            raise LLMError(f"Model '{self.model}' was not found for this API key.") from exc
        except sdk.RateLimitError as exc:
            raise LLMError("Anthropic rate limit reached - please wait a moment and try again.") from exc
        except sdk.APIStatusError as exc:
            raise LLMError(f"Anthropic API error {exc.status_code}: {exc.message}") from exc
        except sdk.APIConnectionError as exc:
            raise LLMError("Could not reach the Anthropic API (network problem).") from exc

        # Store every block (incl. thinking blocks) unchanged so the history can be replayed as-is.
        content = [block.to_dict(mode="json", exclude_none=True) for block in response.content]
        text = "".join(block.text for block in response.content if block.type == "text").strip()
        calls = [ToolCall(id=block.id, name=block.name, arguments=dict(block.input or {}))
                 for block in response.content if block.type == "tool_use"]

        if response.stop_reason == "refusal":
            text = text or "I'm sorry, I can't help with that request."
            calls = []
            content = [block for block in content if block.get("type") != "tool_use"]
        if not content:  # never store an empty assistant turn - the next request would be rejected
            content = [{"type": "text", "text": text or "(no reply)"}]

        usage = {"input_tokens": response.usage.input_tokens, "output_tokens": response.usage.output_tokens}
        return LLMResponse(text=text, tool_calls=calls, stop_reason=str(response.stop_reason),
                           assistant_message={"role": "assistant", "content": content}, usage=usage)

    def user_message(self, text: str) -> dict:
        return {"role": "user", "content": text}

    def tool_results_messages(self, results: list[ToolResult]) -> list[dict]:
        # All results for one assistant turn go back in ONE user message.
        return [{
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": r.call.id, "content": r.content, "is_error": r.is_error}
                        for r in results],
        }]

    def assistant_text_message(self, text: str) -> dict:
        return {"role": "assistant", "content": [{"type": "text", "text": text}]}
