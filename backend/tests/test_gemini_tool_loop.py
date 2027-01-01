"""Gemini tool-loop payload and retry behaviour. No live API key required."""
from types import SimpleNamespace

from google.genai import types

from backend.org.providers.gemini import _to_gemini_contents
from backend.org.providers.retry import is_transient, with_backoff
from backend.org.providers.base import RateLimitError


def test_gemini_contents_use_user_and_model_roles_only():
    thought = b"sig-keep-me"
    model_content = types.Content(
        role="model",
        parts=[
            types.Part(
                function_call=types.FunctionCall(id="call_1", name="list_events", args={}),
                thought_signature=thought,
            )
        ],
    )
    messages = [
        {"role": "user", "content": "Plan next week's content."},
        {
            "role": "assistant",
            "content": "I will list events.",
            "tool_calls": [{"id": "call_1", "name": "list_events", "arguments": {}}],
            "gemini_content": model_content,
        },
        {
            "role": "tool",
            "name": "list_events",
            "tool_call_id": "call_1",
            "content": '{"events":[{"name":"Launch Briefing"}]}',
        },
    ]

    contents = _to_gemini_contents(messages)
    roles = [c.role for c in contents]
    assert roles == ["user", "model", "user"]
    assert "tool" not in roles

    model_part = contents[1].parts[0]
    assert model_part.function_call.name == "list_events"
    assert model_part.thought_signature == thought

    response_part = contents[2].parts[0]
    assert response_part.function_response is not None
    assert response_part.function_response.name == "list_events"
    assert response_part.function_response.id == "call_1"
    assert response_part.function_response.response["events"][0]["name"] == "Launch Briefing"


def test_reconstructed_model_turn_keeps_function_call_id():
    messages = [
        {"role": "user", "content": "Plan the week."},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"id": "abc123", "name": "search_clip_summaries", "arguments": {"query": "launch"}}],
        },
        {
            "role": "tool",
            "name": "search_clip_summaries",
            "tool_call_id": "abc123",
            "content": '{"clips":[]}',
        },
    ]
    contents = _to_gemini_contents(messages)
    assert [c.role for c in contents] == ["user", "model", "user"]
    assert contents[1].parts[0].function_call.id == "abc123"
    assert contents[2].parts[0].function_response.id == "abc123"


def test_backoff_retries_503_then_succeeds(monkeypatch):
    sleeps = []
    monkeypatch.setattr("backend.org.providers.retry.time.sleep", lambda s: sleeps.append(s))
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise RuntimeError("503 UNAVAILABLE: This model is currently experiencing high demand")
        return "ok"

    assert with_backoff(flaky, attempts=4, purpose="agent") == "ok"
    assert calls["n"] == 3
    assert sleeps == [2.0, 4.0]


def test_backoff_raises_friendly_error_after_503(monkeypatch):
    monkeypatch.setattr("backend.org.providers.retry.time.sleep", lambda s: None)

    def always_down():
        raise RuntimeError("503 UNAVAILABLE: This model is currently experiencing high demand")

    try:
        with_backoff(always_down, attempts=3, purpose="agent")
        assert False, "expected RateLimitError"
    except RateLimitError as exc:
        assert "temporarily unavailable" in str(exc).lower()


def test_fallback_model_used_after_primary_503(monkeypatch):
    from backend.org.providers.gemini import GeminiProvider

    monkeypatch.setattr("backend.org.providers.retry.time.sleep", lambda s: None)
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "gemini-3.1-flash-lite")

    calls = []

    class FakeModels:
        def generate_content(self, model, contents, config):
            calls.append(model)
            if model == "gemini-3.5-flash-lite":
                raise RuntimeError("503 UNAVAILABLE: This model is currently experiencing high demand")
            return SimpleNamespace(text="fallback-ok")

    provider = GeminiProvider.__new__(GeminiProvider)
    provider.client = SimpleNamespace(models=FakeModels())
    provider.model = "gemini-3.5-flash-lite"
    response, used = provider._generate(contents="hi", config=None, purpose="agent")
    assert used == "gemini-3.1-flash-lite"
    assert response.text == "fallback-ok"
    assert calls.count("gemini-3.5-flash-lite") == 4
    assert calls[-1] == "gemini-3.1-flash-lite"
