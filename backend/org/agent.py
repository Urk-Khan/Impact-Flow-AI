"""Tool-calling agent loop with visible steps and hard limits."""
from __future__ import annotations

import json
import logging
import uuid
from pathlib import Path
from typing import Any, Optional

from backend.org import db
from backend.org.config import ROOT, settings
from backend.org.providers.base import ProviderError, RateLimitError
from backend.org.providers.factory import get_provider
from backend.org.spend import SpendCapExceeded
from backend.org.tools import TOOL_SPECS, execute_tool

logger = logging.getLogger("impactflow.agent")


def _prompt(name: str) -> str:
    path = ROOT / "backend" / "prompts" / name
    return path.read_text(encoding="utf-8")


def _save_run(run: dict) -> None:
    db.execute(
        """INSERT INTO agent_runs(id, goal, status, steps_json, calendar_id, error, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(id) DO UPDATE SET
             status=excluded.status, steps_json=excluded.steps_json, calendar_id=excluded.calendar_id,
             error=excluded.error, updated_at=excluded.updated_at""",
        (
            run["id"], run["goal"], run["status"], db.dumps(run["steps"]),
            run.get("calendar_id"), run.get("error"), run["created_at"], db.now(),
        ),
    )


def get_run(run_id: str) -> Optional[dict]:
    row = db.query_one("SELECT * FROM agent_runs WHERE id = ?", (run_id,))
    if not row:
        return None
    row["steps"] = db.loads(row["steps_json"], [])
    return row


def latest_run() -> Optional[dict]:
    row = db.query_one("SELECT id FROM agent_runs ORDER BY created_at DESC LIMIT 1")
    return get_run(row["id"]) if row else None


def _append(run: dict, kind: str, **payload: Any) -> None:
    step = {"kind": kind, "live": True, **payload}
    run["steps"].append(step)
    _save_run(run)


def run_agent(goal: str, run_id: Optional[str] = None) -> dict:
    run_id = run_id or f"run_{uuid.uuid4().hex[:10]}"
    run = {
        "id": run_id,
        "goal": goal,
        "status": "running",
        "steps": [],
        "calendar_id": None,
        "error": None,
        "created_at": db.now(),
    }
    _save_run(run)
    _append(run, "plan", text="Reading the goal and preparing to use library tools.")
    provider = get_provider()
    from datetime import date
    from backend.org.calendar import target_week

    today = date.today()
    week_start, week_end = target_week(today)
    dated_goal = (
        f"{goal}\n\n"
        f"Today is {today.isoformat()}. "
        f"Plan the target week {week_start.isoformat()} to {week_end.isoformat()} "
        f"(Monday to Sunday). Use those dates on the calendar. "
        f"Event dates in the library are historical context, not calendar slots."
    )
    messages: list[dict[str, Any]] = [{"role": "user", "content": dated_goal}]
    system = _prompt("agent_system.md")
    try:
        for step_idx in range(settings.agent_max_steps):
            turn = provider.complete_with_tools(
                system=system,
                messages=messages,
                tools=TOOL_SPECS,
                purpose="agent",
            )
            if turn.text:
                _append(run, "decision", text=turn.text)
            if not turn.tool_calls:
                run["status"] = "waiting_for_approval"
                _save_run(run)
                return get_run(run_id)
            assistant_calls = []
            tool_messages = []
            for call in turn.tool_calls:
                assistant_calls.append({"id": call.id, "name": call.name, "arguments": call.arguments})
                _append(run, "tool", name=call.name, arguments=call.arguments, text=f"Calling {call.name}")
                result = execute_tool(call.name, call.arguments, run_id=run_id)
                if call.name == "save_weekly_calendar" and result.get("calendar_id"):
                    run["calendar_id"] = result["calendar_id"]
                _append(
                    run,
                    "result",
                    name=call.name,
                    text=_short_result(call.name, result),
                    result=_public_result(result),
                )
                tool_messages.append(
                    {
                        "role": "tool",
                        "name": call.name,
                        "tool_call_id": call.id,
                        "content": json.dumps(_public_result(result), ensure_ascii=False),
                    }
                )
            messages.append(
                {
                    "role": "assistant",
                    "content": turn.text,
                    "tool_calls": assistant_calls,
                    "gemini_content": _gemini_content(turn),
                }
            )
            messages.extend(tool_messages)
        run["status"] = "stopped"
        run["error"] = f"Stopped after {settings.agent_max_steps} steps to prevent an endless loop."
        _append(run, "decision", text=run["error"])
        _save_run(run)
        return get_run(run_id)
    except SpendCapExceeded as exc:
        run["status"] = "failed"
        run["error"] = str(exc)
        _append(run, "error", text=str(exc))
        return get_run(run_id)
    except RateLimitError as exc:
        run["status"] = "failed"
        run["error"] = str(exc)
        _append(run, "error", text=str(exc))
        return get_run(run_id)
    except ProviderError as exc:
        run["status"] = "failed"
        run["error"] = str(exc)
        _append(run, "error", text=str(exc))
        return get_run(run_id)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Agent run failed")
        run["status"] = "failed"
        run["error"] = str(exc)
        _append(run, "error", text=str(exc))
        return get_run(run_id)


def revise_with_agent(content_id: str, comment: str) -> dict:
    goal = (
        f"A reviewer rejected content_id={content_id} with this comment: {comment}. "
        "Choose a replacement clip or rewrite the item, then call revise_draft."
    )
    run_id = f"run_{uuid.uuid4().hex[:10]}"
    run = {
        "id": run_id,
        "goal": goal,
        "status": "running",
        "steps": [],
        "calendar_id": None,
        "error": None,
        "created_at": db.now(),
    }
    _save_run(run)
    provider = get_provider()
    messages: list[dict[str, Any]] = [
        {"role": "user", "content": goal, "content_id": content_id, "comment": comment}
    ]
    system = _prompt("revise_system.md")
    try:
        for _ in range(min(8, settings.agent_max_steps)):
            turn = provider.complete_with_tools(
                system=system,
                messages=messages,
                tools=TOOL_SPECS,
                purpose="revise",
            )
            if turn.text:
                _append(run, "decision", text=turn.text)
            if not turn.tool_calls:
                run["status"] = "waiting_for_approval"
                _save_run(run)
                return get_run(run_id)
            assistant_calls = []
            tool_messages = []
            for call in turn.tool_calls:
                args = dict(call.arguments)
                if call.name == "revise_draft":
                    args.setdefault("content_id", content_id)
                    args.setdefault("comment", comment)
                assistant_calls.append({"id": call.id, "name": call.name, "arguments": args})
                _append(run, "tool", name=call.name, arguments=args, text=f"Calling {call.name}")
                result = execute_tool(call.name, args, run_id=run_id)
                _append(run, "result", name=call.name, text=_short_result(call.name, result), result=_public_result(result))
                tool_messages.append(
                    {
                        "role": "tool",
                        "name": call.name,
                        "tool_call_id": call.id,
                        "content": json.dumps(_public_result(result), ensure_ascii=False),
                    }
                )
            messages.append(
                {
                    "role": "assistant",
                    "content": turn.text,
                    "tool_calls": assistant_calls,
                    "gemini_content": _gemini_content(turn),
                }
            )
            messages.extend(tool_messages)
        run["status"] = "waiting_for_approval"
        _save_run(run)
        return get_run(run_id)
    except Exception as exc:  # noqa: BLE001
        run["status"] = "failed"
        run["error"] = str(exc)
        _append(run, "error", text=str(exc))
        return get_run(run_id)


def _gemini_content(turn) -> Any:
    raw = getattr(turn, "raw", None)
    try:
        return raw.candidates[0].content
    except Exception:  # noqa: BLE001
        return None


def _short_result(name: str, result: dict) -> str:
    if result.get("error"):
        return f"{name} failed: {result['error']}"
    if name == "list_events":
        return f"Found {len(result.get('events') or [])} event folders."
    if name == "search_clip_summaries":
        return f"Found {result.get('count', 0)} stored clip summaries."
    if name == "save_weekly_calendar":
        return f"Saved a weekly calendar with {len(result.get('items') or [])} items."
    if name in {"create_reel", "create_static_post", "revise_draft"}:
        return f"Created {result.get('format', 'item')} {result.get('id', '')} and set it to awaiting approval."
    if name == "check_render_status":
        return f"Render status: {result.get('status')}."
    return f"{name} finished."


def _public_result(result: dict) -> dict:
    # Drop bulky filesystem paths from the model-facing payload.
    cleaned = json.loads(json.dumps(result, default=str))
    if isinstance(cleaned, dict):
        cleaned.pop("output_path", None)
        cal = cleaned.get("calendar")
        if isinstance(cal, dict):
            cal.pop("items_json", None)
    return cleaned
