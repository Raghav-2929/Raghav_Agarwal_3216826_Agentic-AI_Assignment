"""OpenAI / Azure OpenAI adapter (Chat Completions API with function calling).

Also works with any OpenAI-compatible endpoint (set OPENAI_BASE_URL).
"""

from __future__ import annotations

import json
import os

from .base import LLMError, LLMProvider, LLMResponse, ToolCall, ToolResult, ToolSpec


class OpenAICompatibleLLM(LLMProvider):
    DEFAULT_MODEL = "gpt-4.1-mini"
    DEFAULT_AZURE_API_VERSION = "2025-04-01-preview"  # supports gpt-4.1 and the gpt-5 reasoning family

    def __init__(self, flavour: str = "openai", model: str | None = None, temperature: float | None = 0.0,
                 parallel_tool_calls: bool = False):
        try:
            import openai
        except ImportError as exc:  # pragma: no cover
            raise LLMError("The 'openai' package is not installed. Run: pip install -r requirements.txt") from exc
        self._sdk = openai
        self.name = flavour
        self.temperature = temperature
        self.parallel_tool_calls = parallel_tool_calls

        if flavour == "azure":
            endpoint = os.environ.get("AZURE_OPENAI_ENDPOINT")
            deployment = model or os.environ.get("AZURE_OPENAI_DEPLOYMENT")
            if not endpoint or not deployment or not os.environ.get("AZURE_OPENAI_API_KEY"):
                raise LLMError("Azure OpenAI needs AZURE_OPENAI_API_KEY, AZURE_OPENAI_ENDPOINT and "
                               "AZURE_OPENAI_DEPLOYMENT in .env")
            self.client = openai.AsyncAzureOpenAI(
                azure_endpoint=endpoint,
                api_key=os.environ["AZURE_OPENAI_API_KEY"],
                # `or` (not a .get default) so an EMPTY value in .env also falls back
                api_version=os.environ.get("AZURE_OPENAI_API_VERSION") or self.DEFAULT_AZURE_API_VERSION,
            )
            self.model = deployment  # on Azure the "model" is your deployment name
        else:
            self.client = openai.AsyncOpenAI(base_url=os.environ.get("OPENAI_BASE_URL") or None)
            self.model = model or os.environ.get("OPENAI_MODEL") or self.DEFAULT_MODEL

    async def generate(self, system: str, messages: list[dict], tools: list[ToolSpec]) -> LLMResponse:
        kwargs = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, *messages],
            "tools": [{"type": "function",
                       "function": {"name": t.name, "description": t.description, "parameters": t.input_schema}}
                      for t in tools],
            "tool_choice": "auto",
            "parallel_tool_calls": self.parallel_tool_calls,
        }
        if self.temperature is not None:
            kwargs["temperature"] = self.temperature
        sdk = self._sdk
        try:
            response = None
            for _ in range(3):
                try:
                    response = await self.client.chat.completions.create(**kwargs)
                    break
                except sdk.BadRequestError as exc:
                    # Some models reject optional parameters (e.g. reasoning models only accept the
                    # default temperature). Drop the one named in the error and retry once.
                    message = str(exc).lower()
                    if "temperature" in kwargs and "temperature" in message:
                        self.temperature = None  # remember for the rest of the session
                        kwargs.pop("temperature")
                    elif "parallel_tool_calls" in kwargs and "parallel_tool_calls" in message:
                        kwargs.pop("parallel_tool_calls")
                    else:
                        raise
            if response is None:
                raise LLMError(f"{self.name} rejected the request parameters.")
        except sdk.AuthenticationError as exc:
            raise LLMError(f"{self.name} rejected the API key (check .env).") from exc
        except sdk.NotFoundError as exc:
            raise LLMError(f"Model/deployment '{self.model}' was not found.") from exc
        except sdk.RateLimitError as exc:
            raise LLMError("Rate limit reached - please wait a moment and try again.") from exc
        except sdk.APIStatusError as exc:
            raise LLMError(f"{self.name} API error {exc.status_code}: {exc.message}") from exc
        except sdk.APIConnectionError as exc:
            raise LLMError(f"Could not reach the {self.name} API (network problem).") from exc

        choice = response.choices[0]
        message = choice.message
        calls: list[ToolCall] = []
        native_calls = []
        for tc in message.tool_calls or []:
            raw_args = tc.function.arguments or "{}"
            try:
                args = json.loads(raw_args)
                error = None if isinstance(args, dict) else "arguments must be a JSON object"
                args = args if isinstance(args, dict) else {}
            except json.JSONDecodeError:
                args, error = {}, f"invalid JSON arguments: {raw_args[:200]}"
            calls.append(ToolCall(id=tc.id, name=tc.function.name, arguments=args, argument_error=error))
            native_calls.append({"id": tc.id, "type": "function",
                                 "function": {"name": tc.function.name, "arguments": raw_args}})

        assistant: dict = {"role": "assistant", "content": message.content or ""}
        if native_calls:
            assistant["tool_calls"] = native_calls
        usage = {}
        if response.usage:
            usage = {"input_tokens": response.usage.prompt_tokens, "output_tokens": response.usage.completion_tokens}
        return LLMResponse(text=(message.content or "").strip(), tool_calls=calls,
                           stop_reason=str(choice.finish_reason), assistant_message=assistant, usage=usage)

    def user_message(self, text: str) -> dict:
        return {"role": "user", "content": text}

    def tool_results_messages(self, results: list[ToolResult]) -> list[dict]:
        return [{"role": "tool", "tool_call_id": r.call.id, "content": r.content} for r in results]

    def assistant_text_message(self, text: str) -> dict:
        return {"role": "assistant", "content": text}
