"""Offline tests for the provider adapters: feed them real SDK response objects
(no network, no API key) and check they turn them into the agent's neutral types."""

from anthropic.types.beta import BetaMessage
from openai.types.chat import ChatCompletion

from hostel_agent.llm import ToolResult, ToolSpec
from hostel_agent.llm.anthropic_llm import AnthropicLLM
from hostel_agent.llm.openai_llm import OpenAICompatibleLLM

TOOLS = [ToolSpec("get_my_booking", "Read-only lookup", {"type": "object", "properties": {}})]


async def test_anthropic_adapter_parses_tool_use_and_keeps_thinking_blocks(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    llm = AnthropicLLM()
    sent = {}

    async def fake_create(**kwargs):
        sent.update(kwargs)
        return BetaMessage.model_validate({
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
            "stop_reason": "tool_use", "stop_sequence": None,
            "usage": {"input_tokens": 50, "output_tokens": 20},
            "content": [
                {"type": "thinking", "thinking": "", "signature": "sig-abc"},
                {"type": "text", "text": "Let me look that up."},
                {"type": "tool_use", "id": "toolu_1", "name": "get_my_booking", "input": {}},
            ],
        })

    monkeypatch.setattr(llm.client.beta.messages, "create", fake_create)
    response = await llm.generate("system prompt", [llm.user_message("Which room?")], TOOLS)

    assert sent["model"] == "claude-opus-5-5"
    assert sent["tools"][0]["input_schema"] == {"type": "object", "properties": {}}
    assert sent["output_config"] == {"effort": "medium"} and sent["fallbacks"] == "default"
    assert sent["tool_choice"] == {"type": "auto", "disable_parallel_tool_use": True}  # one tool call per step
    assert [c.name for c in response.tool_calls] == ["get_my_booking"]
    blocks = response.assistant_message["content"]
    assert blocks[0] == {"type": "thinking", "thinking": "", "signature": "sig-abc"}  # replayed unchanged

    results = llm.tool_results_messages([ToolResult(response.tool_calls[0], '{"ok": true}')])
    assert results == [{"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_1",
                                                     "content": '{"ok": true}', "is_error": False}]}]


async def test_anthropic_refusal_becomes_a_plain_reply(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    llm = AnthropicLLM(refusal_fallback=False)

    async def fake_create(**kwargs):
        from anthropic.types import Message
        return Message.model_validate({
            "id": "msg_2", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
            "stop_reason": "refusal", "stop_sequence": None, "content": [],
            "usage": {"input_tokens": 5, "output_tokens": 0},
        })

    monkeypatch.setattr(llm.client.messages, "create", fake_create)
    response = await llm.generate("s", [llm.user_message("x")], TOOLS)
    assert response.tool_calls == [] and response.text
    assert response.assistant_message["content"]  # never an empty assistant turn


async def test_openai_adapter_parses_function_calls(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    llm = OpenAICompatibleLLM("openai", temperature=0)
    sent = {}

    async def fake_create(**kwargs):
        sent.update(kwargs)
        return ChatCompletion.model_validate({
            "id": "chatcmpl-1", "object": "chat.completion", "created": 0, "model": "gpt-4.1-mini",
            "usage": {"prompt_tokens": 40, "completion_tokens": 10, "total_tokens": 50},
            "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
                "role": "assistant", "content": None,
                "tool_calls": [
                    {"id": "call_1", "type": "function",
                     "function": {"name": "get_my_booking", "arguments": "{\"room_number\": \"204\"}"}},
                    {"id": "call_2", "type": "function",
                     "function": {"name": "get_my_booking", "arguments": "{not json"}},
                ]}}],
        })

    monkeypatch.setattr(llm.client.chat.completions, "create", fake_create)
    response = await llm.generate("system prompt", [llm.user_message("Room 204?")], TOOLS)

    assert sent["messages"][0] == {"role": "system", "content": "system prompt"}
    assert sent["tools"][0]["function"]["name"] == "get_my_booking" and sent["temperature"] == 0
    assert sent["parallel_tool_calls"] is False  # one tool call per step
    assert response.tool_calls[0].arguments == {"room_number": "204"}
    assert response.tool_calls[1].argument_error  # bad JSON is flagged, not crashed on
    assert llm.tool_results_messages([ToolResult(response.tool_calls[0], "x")]) == [
        {"role": "tool", "tool_call_id": "call_1", "content": "x"}]


async def test_openai_adapter_retries_without_temperature_for_reasoning_models(monkeypatch):
    import openai

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    llm = OpenAICompatibleLLM("openai", temperature=0)
    calls = []

    def bad_request(message: str) -> Exception:
        # Build the SDK's 400 error without an HTTP response object.
        exc = openai.BadRequestError.__new__(openai.BadRequestError)
        Exception.__init__(exc, message)
        return exc

    async def fake_create(**kwargs):
        calls.append(dict(kwargs))
        if "temperature" in kwargs:
            raise bad_request("Unsupported value: 'temperature' does not support 0 with this model.")
        return ChatCompletion.model_validate({
            "id": "c", "object": "chat.completion", "created": 0, "model": "gpt-5.1",
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "Hi"}}]})

    monkeypatch.setattr(llm.client.chat.completions, "create", fake_create)
    response = await llm.generate("s", [llm.user_message("hello")], TOOLS)
    assert response.text == "Hi"
    assert "temperature" in calls[0] and "temperature" not in calls[1]
    assert llm.temperature is None  # remembered for the rest of the session
