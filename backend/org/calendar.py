"""Weekly calendar persistence. Content creation requires a saved calendar."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any, Optional

from backend.org import db


def next_monday(today: Optional[date] = None) -> date:
    today = today or date.today()
    days = (7 - today.weekday()) % 7
    if days == 0:
        days = 7
    return today + timedelta(days=days)


def target_week(today: Optional[date] = None) -> tuple[date, date]:
    start = next_monday(today)
    return start, start + timedelta(days=6)


def normalize_format(value: Any) -> str:
    raw = str(value or "").strip().lower()
    if raw in {"reel", "reels", "video", "videos"}:
        return "reel"
    if raw in {"static", "post", "posts", "image", "images", "static post", "static_post"}:
        return "static"
    return "static"


def _parse_date(value: Any) -> Optional[date]:
    if not value:
        return None
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def save_weekly_calendar(payload: dict[str, Any], run_id: Optional[str] = None) -> dict:
    today = date.today()
    default_start, default_end = target_week(today)
    start = _parse_date(payload.get("week_start")) or default_start
    if start < today:
        start = default_start
    week_start = start.isoformat()
    week_end = start + timedelta(days=6)
    items_in = payload.get("items") or []
    if not items_in:
        raise ValueError("A weekly calendar needs at least one content item.")
    items = []
    for idx, raw in enumerate(items_in[:7]):
        offset = int(raw.get("day_offset") if raw.get("day_offset") is not None else idx)
        offset = max(0, min(6, offset))
        parsed = _parse_date(raw.get("date"))
        item_day = parsed or (start + timedelta(days=offset))
        if item_day < today:
            raise ValueError(
                f"Calendar dates cannot be in the past. Today is {today.isoformat()}; "
                f"use the target week {default_start.isoformat()} to {default_end.isoformat()}."
            )
        if item_day < start or item_day > week_end:
            item_day = start + timedelta(days=offset)
        items.append(
            {
                "id": raw.get("id") or f"cal_{uuid.uuid4().hex[:8]}",
                "date": item_day.isoformat(),
                "format": normalize_format(raw.get("format")),
                "event_name": raw.get("event_name") or "",
                "media_id": raw.get("media_id") or "",
                "caption": raw.get("caption") or "",
                "reason": raw.get("reason") or "",
                "headline": raw.get("headline") or "",
                "status": "planned",
            }
        )
    cal_id = f"week_{uuid.uuid4().hex[:10]}"
    db.execute(
        "INSERT INTO calendars(id, week_start, goal, items_json, run_id, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (cal_id, week_start, payload.get("goal") or "", db.dumps(items), run_id, db.now()),
    )
    return get_calendar(cal_id)


def get_calendar(calendar_id: Optional[str] = None) -> Optional[dict]:
    if calendar_id:
        row = db.query_one("SELECT * FROM calendars WHERE id = ?", (calendar_id,))
    else:
        row = db.query_one("SELECT * FROM calendars ORDER BY created_at DESC LIMIT 1")
    if not row:
        return None
    row["items"] = db.loads(row["items_json"], [])
    # Attach live content status
    for item in row["items"]:
        cid = item.get("content_id")
        if cid:
            content = db.query_one("SELECT status, output_path FROM content_items WHERE id = ?", (cid,))
            if content:
                item["status"] = content["status"]
                item["output_path"] = content["output_path"]
    return row


def latest_calendar() -> Optional[dict]:
    return get_calendar(None)
