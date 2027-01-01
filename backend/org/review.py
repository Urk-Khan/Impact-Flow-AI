"""Approval, rejection with revision, in-app scheduling, and demo reset."""
from __future__ import annotations

import shutil
from pathlib import Path

from backend.org import db
from datetime import date, datetime

from backend.org.calendar import get_calendar
from backend.org.content import get_content
from backend.org.library import library_root


class ReviewError(RuntimeError):
    pass


def approve(content_id: str) -> dict:
    item = get_content(content_id)
    if not item:
        raise ReviewError("Content item not found")
    if item["status"] not in {"awaiting_approval", "rejected"}:
        raise ReviewError(f"Cannot approve an item in status '{item['status']}'.")
    db.execute(
        "UPDATE content_items SET status = 'approved', updated_at = ? WHERE id = ?",
        (db.now(), content_id),
    )
    return get_content(content_id)


def reject(content_id: str, comment: str) -> dict:
    item = get_content(content_id)
    if not item:
        raise ReviewError("Content item not found")
    if item["status"] not in {"awaiting_approval", "approved"}:
        raise ReviewError("Only drafts awaiting approval can be rejected.")
    comment = (comment or "").strip()
    if not comment:
        raise ReviewError("Add a short comment so the agent can revise the draft.")
    db.execute(
        "UPDATE content_items SET status = 'rejected', rejection_comment = ?, updated_at = ? WHERE id = ?",
        (comment, db.now(), content_id),
    )
    return get_content(content_id)


def schedule(content_id: str) -> dict:
    item = get_content(content_id)
    if not item:
        raise ReviewError("Content item not found")
    if item["status"] != "approved":
        raise ReviewError("Only approved items can be marked Scheduled. Unapproved content stays in review.")
    calendar = get_calendar(item.get("calendar_id"))
    scheduled_date = None
    if calendar:
        for cal_item in calendar.get("items") or []:
            if cal_item.get("id") == item.get("calendar_item_id") or cal_item.get("content_id") == content_id:
                scheduled_date = cal_item.get("date")
                cal_item["status"] = "scheduled"
    if scheduled_date:
        try:
            scheduled_day = datetime.strptime(str(scheduled_date)[:10], "%Y-%m-%d").date()
        except ValueError as exc:
            raise ReviewError("Scheduled date is invalid.") from exc
        if scheduled_day < date.today():
            raise ReviewError("Cannot schedule an item on a past date.")
        db.execute("UPDATE calendars SET items_json = ? WHERE id = ?", (db.dumps(calendar["items"]), calendar["id"]))
    export_dir = library_root() / "Export"
    export_dir.mkdir(parents=True, exist_ok=True)
    if item.get("output_path") and Path(item["output_path"]).exists():
        dest = export_dir / Path(item["output_path"]).name
        shutil.copy2(item["output_path"], dest)
    db.execute(
        "UPDATE content_items SET status = 'scheduled', scheduled_date = ?, updated_at = ? WHERE id = ?",
        (scheduled_date, db.now(), content_id),
    )
    if item.get("media_id"):
        db.execute(
            "INSERT INTO usage_history(media_id, content_id, action, created_at) VALUES (?, ?, 'scheduled', ?)",
            (item["media_id"], content_id, db.now()),
        )
    result = get_content(content_id)
    result["schedule_label"] = "Scheduled in app — not published to social media"
    return result


def reset_demo() -> dict:
    """Restore demo working state while keeping stored analysis."""
    db.execute("DELETE FROM content_items")
    db.execute("DELETE FROM calendars")
    db.execute("DELETE FROM agent_runs")
    db.execute("DELETE FROM usage_history")
    export_dir = library_root() / "Export"
    if export_dir.exists():
        for child in export_dir.iterdir():
            if child.is_file():
                child.unlink()
    outputs = Path(db.db_path()).parent / "outputs"
    if outputs.exists():
        shutil.rmtree(outputs, ignore_errors=True)
    return {"status": "reset", "kept_analysis": True}
