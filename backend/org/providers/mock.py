"""Deterministic offline provider used for tests and keyless demos."""
from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from backend.org.providers.base import AIProvider, AnalysisResult, ModelTurn, ToolCall


class MockProvider(AIProvider):
    name = "mock"
    model = "mock"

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
        spoken = " ".join(p.get("text", "") for p in transcript).strip()
        kind = clip_kind or ("talking_head" if spoken else "broll")
        if kind == "talking_head":
            summary = (
                f"Talking-head clip from {event_name} ({event_date}). "
                + (spoken[:220] if spoken else "A speaker addresses the camera.")
            )
            uses = ["reel", "quote static post", "event recap"]
            keep_audio = True
            lines = [spoken[:140]] if spoken else []
        else:
            summary = (
                f"B-roll from {event_name} ({event_date}). Visual coverage useful as cutaway footage "
                f"for {filename}."
            )
            uses = ["b-roll reel", "static post background"]
            keep_audio = False
            lines = []
        duration = 0.0
        if transcript:
            duration = float(transcript[-1].get("end") or 0)
        elif frames:
            duration = float(frames[-1][0])
        segments = [
            {
                "start": 0.0,
                "end": max(duration, 1.0),
                "title": "Full clip",
                "description": summary,
            }
        ]
        return AnalysisResult(
            summary=summary,
            tags=[kind, event_name, "sample"],
            quality="usable",
            transcript=transcript,
            segments=segments,
            voiceover_lines=lines,
            keep_audio=keep_audio,
            suggested_uses=uses,
            video_type=kind,
        )

    def complete_with_tools(
        self,
        *,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        purpose: str,
    ) -> ModelTurn:
        called = _called_tools(messages)
        last_results = _last_tool_results(messages)
        goal = _goal_from_messages(messages)

        if purpose == "revise":
            return self._revise_turn(messages, called, last_results)

        if "list_events" not in called:
            return _call("list_events", {}, "I will start by listing the event folders in the library.")
        if "search_clip_summaries" not in called:
            return _call(
                "search_clip_summaries",
                {"query": "launch workshop walkthrough talking head b-roll"},
                "Next I will search stored clip summaries instead of reanalysing videos.",
            )
        if "check_usage_history" not in called:
            return _call("check_usage_history", {}, "I will check which clips have already been used.")
        if "save_weekly_calendar" not in called:
            calendar = _build_mock_calendar(last_results, goal)
            return _call(
                "save_weekly_calendar",
                calendar,
                "I have enough stored summaries to save a one-week calendar before creating anything.",
            )
        created = [n for n in called if n in {"create_reel", "create_static_post"}]
        if "create_static_post" not in called:
            item_id = _calendar_item_id(last_results, "static")
            return _call(
                "create_static_post",
                {"calendar_item_id": item_id} if item_id else {},
                "The calendar is saved. I will create one static post from an unused clip.",
            )
        if "create_reel" not in called:
            item_id = _calendar_item_id(last_results, "reel")
            return _call(
                "create_reel",
                {"calendar_item_id": item_id} if item_id else {},
                "I will create one short reel for the calendar.",
            )
        if "check_render_status" not in called and created:
            content_id = _latest_content_id(last_results)
            return _call(
                "check_render_status",
                {"content_id": content_id} if content_id else {},
                "I will check whether the requested reel has finished rendering.",
            )
        return ModelTurn(
            text=(
                "Plan complete. A weekly calendar is saved, one static post and one reel were created, "
                "and both are waiting for human approval. Nothing will be scheduled until a person approves it."
            )
        )

    def _revise_turn(
        self,
        messages: list[dict[str, Any]],
        called: list[str],
        last_results: list[dict[str, Any]],
    ) -> ModelTurn:
        if "search_clip_summaries" not in called:
            return _call(
                "search_clip_summaries",
                {"query": "unused alternate clip"},
                "The reviewer asked for a change. I will look for a different unused clip.",
            )
        if "revise_draft" not in called:
            content_id = ""
            comment = ""
            for msg in messages:
                if msg.get("role") == "user":
                    content_id = msg.get("content_id") or content_id
                    comment = msg.get("comment") or comment
                    text = str(msg.get("content") or "")
                    if "content_id=" in text:
                        content_id = text.split("content_id=", 1)[1].split()[0]
            replacement = _first_unused_media(last_results)
            args: dict[str, Any] = {"content_id": content_id, "comment": comment}
            if replacement and "different clip" in comment.lower():
                args["replacement_media_id"] = replacement
            import re
            quoted = re.search(r"[\"“](.+?)[\"”]", comment or "")
            if quoted and "headline" in comment.lower():
                args["new_headline"] = quoted.group(1)
            return _call(
                "revise_draft",
                args,
                "I will replace the rejected clip or rewrite the draft, then send it back for approval.",
            )
        return ModelTurn(text="The revised draft is ready and waiting for approval again.")

    def write_copy(self, prompt: str, purpose: str) -> tuple[str, int, int]:
        if "headline" in prompt.lower() or purpose == "static_headline":
            return "From the library, ready for review", 0, 0
        return "A short update from this week's event footage. Review before scheduling.", 0, 0


def _call(name: str, arguments: dict[str, Any], plan: str) -> ModelTurn:
    return ModelTurn(
        text=plan,
        tool_calls=[ToolCall(id=f"mock_{uuid.uuid4().hex[:8]}", name=name, arguments=arguments)],
    )


def _called_tools(messages: list[dict[str, Any]]) -> list[str]:
    names: list[str] = []
    for msg in messages:
        for call in msg.get("tool_calls") or []:
            names.append(call.get("name") if isinstance(call, dict) else call.name)
        if msg.get("role") == "tool" and msg.get("name"):
            names.append(msg["name"])
    # unique preserve order
    seen = set()
    out = []
    for n in names:
        if n not in seen:
            seen.add(n)
            out.append(n)
    return out


def _last_tool_results(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    results = []
    for msg in messages:
        if msg.get("role") == "tool":
            payload = msg.get("content")
            if isinstance(payload, str):
                try:
                    payload = json.loads(payload)
                except json.JSONDecodeError:
                    payload = {"raw": payload}
            results.append({"name": msg.get("name"), "result": payload})
    return results


def _goal_from_messages(messages: list[dict[str, Any]]) -> str:
    for msg in messages:
        if msg.get("role") == "user":
            return str(msg.get("content") or "")
    return ""


def _calendar_item_id(results: list[dict[str, Any]], fmt: str) -> str:
    for item in reversed(results):
        payload = item.get("result") or {}
        items = payload.get("items") or payload.get("calendar", {}).get("items") or []
        for cal in items:
            if cal.get("format") == fmt and cal.get("id"):
                return cal["id"]
    return ""


def _latest_content_id(results: list[dict[str, Any]]) -> str:
    for item in reversed(results):
        payload = item.get("result") or {}
        if payload.get("content_id"):
            return payload["content_id"]
        if payload.get("id") and payload.get("format"):
            return payload["id"]
    return ""


def _first_unused_media(results: list[dict[str, Any]]) -> str:
    for item in results:
        payload = item.get("result") or {}
        clips = payload.get("clips") or payload.get("results") or []
        for clip in clips:
            if clip.get("media_id") and not clip.get("used"):
                return clip["media_id"]
            if clip.get("id"):
                return clip["id"]
    return ""


def _build_mock_calendar(results: list[dict[str, Any]], goal: str) -> dict[str, Any]:
    clips: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    for item in results:
        payload = item.get("result") or {}
        clips.extend(payload.get("clips") or payload.get("results") or [])
        events.extend(payload.get("events") or [])
    unused = [c for c in clips if not c.get("used")] or clips
    talking = [c for c in unused if (c.get("clip_kind") or c.get("video_type")) == "talking_head"] or unused
    broll = [c for c in unused if (c.get("clip_kind") or c.get("video_type")) == "broll"] or unused

    def pick(pool: list[dict[str, Any]], idx: int) -> dict[str, Any]:
        if not pool:
            return {}
        return pool[idx % len(pool)]

    week_start = ""
    items = []
    plan = [
        (0, "static", talking, "Open the week with a still from a talking-head clip."),
        (1, "reel", talking, "Use a talking-head clip that has not been used yet."),
        (2, "static", broll, "A B-roll frame works as a simple static post."),
        (4, "reel", broll or talking, "A second reel keeps the mix of formats."),
        (5, "static", talking, "Close the week with another unused clip if one remains."),
    ]
    for i, (day, fmt, pool, reason) in enumerate(plan):
        clip = pick(pool, i)
        event_name = clip.get("event_name") or (events[0]["name"] if events else "Sample event")
        items.append(
            {
                "day_offset": day,
                "format": fmt,
                "event_name": event_name,
                "media_id": clip.get("media_id") or clip.get("id") or "",
                "caption": f"{event_name}: {clip.get('summary', 'Library clip selected for this slot.')[:140]}",
                "reason": reason + " Chosen from stored summaries.",
            }
        )
    return {"week_start": week_start, "goal": goal, "items": items}
