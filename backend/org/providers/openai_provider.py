"""OpenAI provider. Video is analysed from frames plus transcript."""
from __future__ import annotations

import base64
import json
import uuid
from pathlib import Path
from typing import Any

import httpx

from backend.org.config import settings
from backend.org.providers.base import AIProvider, AnalysisResult, ModelTurn, ProviderError, ToolCall
from backend.org.providers.gemini import ANALYSIS_PROMPT, _parse_json
from backend.org.providers.retry import with_backoff
from backend.org.spend import assert_budget_available, record_usage


class OpenAIProvider(AIProvider):
    name = "openai"

    def __init__(self) -> None:
        if not settings.openai_api_key:
            raise ProviderError("OPENAI_API_KEY is not set.")
        self.model = settings.openai_model
        self._headers = {
            "Authorization": f"Bearer {settings.openai_api_key}",
            "Content-Type": "application/json",
        }

    def analyze_clip(
        self,
        *,
        video_path: Path,
        transcript: list[dict[str, Any]],
        frames: list[tuple[float, Path]],
        clip_kind: str,
        event_name: str,
        event_date: str,
        filename: str,
    ) -> AnalysisResult:
        assert_budget_available(self.name)
        prompt = ANALYSIS_PROMPT.format(
            event_name=event_name,
            event_date=event_date,
            filename=filename,
            clip_kind=clip_kind,
            transcript=json.dumps(transcript[:80], ensure_ascii=False),
        )
        content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        for _ts, frame in frames[:8]:
            b64 = base64.b64encode(frame.read_bytes()).decode("ascii")
            content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})
        data, usage = self._chat([{"role": "user", "content": content}], purpose="analyze_clip")
        parsed = _parse_json(data)
        return AnalysisResult(
            summary=str(parsed.get("summary") or "No summary returned."),
            tags=list(parsed.get("tags") or []),
            quality=str(parsed.get("quality") or "usable"),
            transcript=transcript,
            segments=list(parsed.get("segments") or []),
            voiceover_lines=list(parsed.get("voiceover_lines") or []),
            keep_audio=bool(parsed.get("keep_audio", clip_kind == "talking_head")),
            suggested_uses=list(parsed.get("suggested_uses") or []),
            video_type=str(parsed.get("video_type") or clip_kind or "other"),
            input_tokens=usage[0],
            output_tokens=usage[1],
        )

    def complete_with_tools(
        self,
        *,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        purpose: str,
    ) -> ModelTurn:
        assert_budget_available(self.name)
        oa_messages = [{"role": "system", "content": system}]
        for msg in messages:
            role = msg.get("role")
            if role == "tool":
                oa_messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": msg.get("tool_call_id") or msg.get("id") or "tool",
                        "content": msg.get("content") if isinstance(msg.get("content"), str) else json.dumps(msg.get("content")),
                    }
                )
            elif role == "assistant" and msg.get("tool_calls"):
                oa_messages.append(
                    {
                        "role": "assistant",
                        "content": msg.get("content") or None,
                        "tool_calls": [
                            {
                                "id": c.get("id"),
                                "type": "function",
                                "function": {
                                    "name": c.get("name"),
                                    "arguments": json.dumps(c.get("arguments") or {}),
                                },
                            }
                            for c in msg["tool_calls"]
                        ],
                    }
                )
            else:
                oa_messages.append({"role": role, "content": msg.get("content") or ""})
        oa_tools = [
            {
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t.get("description", ""),
                    "parameters": t.get("parameters") or {"type": "object", "properties": {}},
                },
            }
            for t in tools
        ]
        payload = {
            "model": self.model,
            "messages": oa_messages,
            "tools": oa_tools,
            "temperature": 0.3,
            "max_tokens": settings.max_output_tokens,
        }
        body = self._post(payload, purpose)
        choice = (body.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        usage = body.get("usage") or {}
        inp = int(usage.get("prompt_tokens") or 0)
        out = int(usage.get("completion_tokens") or 0)
        record_usage(self.name, self.model, purpose, inp, out)
        calls = []
        for tc in message.get("tool_calls") or []:
            fn = tc.get("function") or {}
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            calls.append(ToolCall(id=tc.get("id") or uuid.uuid4().hex[:10], name=fn.get("name") or "", arguments=args))
        return ModelTurn(text=(message.get("content") or "").strip(), tool_calls=calls, input_tokens=inp, output_tokens=out)

    def write_copy(self, prompt: str, purpose: str) -> tuple[str, int, int]:
        text, usage = self._chat([{"role": "user", "content": prompt}], purpose=purpose)
        return text, usage[0], usage[1]

    def _chat(self, messages: list[dict[str, Any]], purpose: str) -> tuple[str, tuple[int, int]]:
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.3,
            "max_tokens": settings.max_output_tokens,
        }
        body = self._post(payload, purpose)
        usage = body.get("usage") or {}
        inp = int(usage.get("prompt_tokens") or 0)
        out = int(usage.get("completion_tokens") or 0)
        record_usage(self.name, self.model, purpose, inp, out)
        text = ((body.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        return text, (inp, out)

    def _post(self, payload: dict[str, Any], purpose: str) -> dict[str, Any]:
        def _call():
            with httpx.Client(timeout=90.0) as client:
                res = client.post("https://api.openai.com/v1/chat/completions", headers=self._headers, json=payload)
                if res.status_code == 429:
                    raise RuntimeError("429 rate limit")
                if res.status_code >= 400:
                    raise RuntimeError(f"OpenAI HTTP {res.status_code}: {res.text[:300]}")
                return res.json()

        return with_backoff(_call, purpose=purpose)
