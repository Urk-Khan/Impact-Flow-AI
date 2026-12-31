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


def save_weekly_calendar(payload: dict[str, Any], run_id: Optional[str] = None) -> dict:
    week_start = payload.get("week_start") or next_monday().isoformat()
    try:
        start = datetime.strptime(week_start, "%Y-%m-%d").date()
    except ValueError:
        start = next_monday()
        week_start = start.isoformat()
    items_in = payload.get("items") or []
    if not items_in:
        raise ValueError("A weekly calendar needs at least one content item.")
    items = []
    for idx, raw in enumerate(items_in[:7]):
        offset = int(raw.get("day_offset") if raw.get("day_offset") is not None else idx)
        offset = max(0, min(6, offset))
        item_date = (start + timedelta(days=offset)).isoformat()
        fmt = raw.get("format") if raw.get("format") in {"reel", "static"} else "static"
        items.append(
            {
                "id": raw.get("id") or f"cal_{uuid.uuid4().hex[:8]}",
                "date": raw.get("date") or item_date,
                "format": fmt,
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
