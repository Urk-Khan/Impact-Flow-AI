"""Fixed tool set for the content agent."""
from __future__ import annotations

import json
from typing import Any, Callable

from backend.org import db
from backend.org.calendar import save_weekly_calendar
from backend.org.content import (
    CalendarRequired,
    check_render_status,
    create_reel,
    create_static_post,
    get_content,
)
from backend.org.library import get_media, list_events, list_media
from backend.org.review import ReviewError

TOOL_SPECS = [
    {
        "name": "list_events",
        "description": "List event folders in the sample library with dates and clip counts.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "search_clip_summaries",
        "description": "Search stored clip summaries, tags and suggested uses. Does not reanalyse video.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "event_name": {"type": "string"},
            },
        },
    },
    {
        "name": "check_usage_history",
        "description": "Show which clips have already been drafted or scheduled.",
        "parameters": {
            "type": "object",
            "properties": {"media_id": {"type": "string"}},
        },
    },
    {
        "name": "save_weekly_calendar",
        "description": "Save the one-week content calendar. Required before any content is created.",
        "parameters": {
            "type": "object",
            "properties": {
                "week_start": {"type": "string"},
                "goal": {"type": "string"},
                "items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "day_offset": {"type": "integer"},
                            "date": {"type": "string"},
                            "format": {"type": "string"},
                            "event_name": {"type": "string"},
                            "media_id": {"type": "string"},
                            "caption": {"type": "string"},
                            "reason": {"type": "string"},
                        },
                    },
                },
            },
            "required": ["items"],
        },
    },
    {
        "name": "create_reel",
        "description": "Create a short captioned reel for a calendar item. Calendar must already be saved.",
        "parameters": {
            "type": "object",
            "properties": {
                "calendar_item_id": {"type": "string"},
                "media_id": {"type": "string"},
            },
        },
    },
    {
        "name": "create_static_post",
        "description": "Create a simple static post image from a library frame or branded background.",
        "parameters": {
            "type": "object",
            "properties": {
                "calendar_item_id": {"type": "string"},
                "media_id": {"type": "string"},
            },
        },
    },
    {
        "name": "check_render_status",
        "description": "Check whether a created reel or post is ready for review.",
        "parameters": {
            "type": "object",
            "properties": {"content_id": {"type": "string"}},
            "required": ["content_id"],
        },
    },
    {
        "name": "revise_draft",
        "description": "Revise a rejected draft by swapping the clip or rewriting the caption, then return it to approval.",
        "parameters": {
            "type": "object",
            "properties": {
                "content_id": {"type": "string"},
                "comment": {"type": "string"},
                "replacement_media_id": {"type": "string"},
                "new_caption": {"type": "string"},
                "new_headline": {"type": "string"},
            },
            "required": ["content_id"],
        },
    },
]


def _search_clip_summaries(query: str = "", event_name: str = "") -> dict:
    q = (query or "").lower()
    clips = []
    used_ids = {r["media_id"] for r in db.query("SELECT DISTINCT media_id FROM usage_history")}
    for media in list_media("raw_data"):
        if media.get("media_type") != "video":
            continue
        if event_name and event_name.lower() not in (media.get("event_name") or "").lower():
            continue
        analysis = media.get("analysis") or {}
        blob = " ".join(
            [
                media.get("filename") or "",
                media.get("event_name") or "",
                analysis.get("summary") or "",
                " ".join(analysis.get("tags") or []),
                " ".join(analysis.get("suggested_uses") or []),
            ]
        ).lower()
        if q and not any(token in blob for token in q.split() if len(token) > 2):
            # still include if query is broad
            if q not in blob:
                continue
        clips.append(
            {
                "media_id": media["id"],
                "filename": media["filename"],
                "event_name": media.get("event_name"),
                "event_date": media.get("event_date"),
                "clip_kind": media.get("clip_kind"),
                "summary": analysis.get("summary"),
                "suggested_uses": analysis.get("suggested_uses") or [],
                "segments": analysis.get("segments") or [],
                "used": media["id"] in used_ids,
                "analysis_source": media.get("analysis_source"),
            }
        )
    if not clips and q:
        return _search_clip_summaries("", event_name)
    return {"clips": clips, "count": len(clips)}


def _check_usage_history(media_id: str = "") -> dict:
    if media_id:
        rows = db.query("SELECT * FROM usage_history WHERE media_id = ? ORDER BY created_at", (media_id,))
    else:
        rows = db.query("SELECT * FROM usage_history ORDER BY created_at")
    return {"usage": rows, "count": len(rows)}


def _quoted_text(comment: str) -> str:
    import re

    match = re.search(r"[\"“](.+?)[\"”]", comment or "")
    return match.group(1).strip() if match else ""


def _revise_draft(
    content_id: str,
    comment: str = "",
    replacement_media_id: str = "",
    new_caption: str = "",
    new_headline: str = "",
) -> dict:
    item = get_content(content_id)
    if not item:
        raise ValueError("Draft not found")
    media_id = replacement_media_id or item.get("media_id")
    if replacement_media_id and not get_media(replacement_media_id):
        raise ValueError("Replacement clip was not found in the library.")
    quoted = _quoted_text(comment)
    comment_l = (comment or "").lower()
    headline = (new_headline or "").strip()
    caption = (new_caption or "").strip()
    if quoted and "headline" in comment_l and not headline:
        headline = quoted
    if quoted and "caption" in comment_l and not caption:
        caption = quoted
    if quoted and not headline and not caption and "headline" not in comment_l:
        # Exact quoted text with no field named still belongs on the visible headline.
        headline = quoted
    from backend.org.content import create_reel, create_static_post

    if item["format"] == "reel":
        created = create_reel(
            calendar_item_id=item.get("calendar_item_id"),
            media_id=media_id,
            headline=headline or None,
            caption=caption or None,
        )
    else:
        created = create_static_post(
            calendar_item_id=item.get("calendar_item_id"),
            media_id=media_id,
            headline=headline or None,
            caption=caption or None,
        )
    final_caption = caption or created.get("caption") or item.get("caption") or ""
    final_headline = headline or created.get("headline") or item.get("headline") or ""
    db.execute(
        "UPDATE content_items SET caption = ?, headline = ?, revision_of = ?, reason = ? WHERE id = ?",
        (
            final_caption,
            final_headline,
            content_id,
            f"Replacement after rejection: {comment or 'reviewer asked for a change'}",
            created["id"],
        ),
    )
    db.execute(
        "UPDATE content_items SET status = 'revised', updated_at = ? WHERE id = ?",
        (db.now(), content_id),
    )
    return get_content(created["id"])


HANDLERS: dict[str, Callable[..., Any]] = {
    "list_events": lambda **_: {"events": list_events()},
    "search_clip_summaries": lambda **kw: _search_clip_summaries(kw.get("query", ""), kw.get("event_name", "")),
    "check_usage_history": lambda **kw: _check_usage_history(kw.get("media_id", "")),
    "save_weekly_calendar": lambda **kw: save_weekly_calendar(kw, run_id=kw.get("_run_id")),
    "create_reel": lambda **kw: create_reel(kw.get("calendar_item_id"), kw.get("media_id")),
    "create_static_post": lambda **kw: create_static_post(kw.get("calendar_item_id"), kw.get("media_id")),
    "check_render_status": lambda **kw: check_render_status(kw.get("content_id") or ""),
    "revise_draft": lambda **kw: _revise_draft(
        kw.get("content_id") or "",
        kw.get("comment") or "",
        kw.get("replacement_media_id") or "",
        kw.get("new_caption") or "",
        kw.get("new_headline") or "",
    ),
}


def execute_tool(name: str, arguments: dict[str, Any], run_id: str | None = None) -> dict[str, Any]:
    if name not in HANDLERS:
        return {"error": f"Unknown tool '{name}'"}
    args = dict(arguments or {})
    if name == "save_weekly_calendar":
        args["_run_id"] = run_id
        # save_weekly_calendar signature uses payload dict
        try:
            result = save_weekly_calendar(args, run_id=run_id)
            return {"calendar": result, "items": result.get("items"), "calendar_id": result.get("id")}
        except Exception as exc:  # noqa: BLE001
            return {"error": str(exc)}
    try:
        result = HANDLERS[name](**{k: v for k, v in args.items() if k != "_run_id"})
        if isinstance(result, dict):
            return result
        return {"result": result}
    except CalendarRequired as exc:
        return {"error": str(exc), "calendar_required": True}
    except ReviewError as exc:
        return {"error": str(exc)}
    except TypeError:
        # Handler may not accept unexpected kwargs from the model.
        try:
            result = HANDLERS[name]()
            return result if isinstance(result, dict) else {"result": result}
        except Exception as exc:  # noqa: BLE001
            return {"error": str(exc)}
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)}
