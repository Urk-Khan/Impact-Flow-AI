"""Championship MVP API routes."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from backend.org.agent import AgentBusy, get_run, latest_run, start_agent, start_revision
from backend.org.analysis import analyze_media
from backend.org.calendar import latest_calendar
from backend.org.content import CalendarRequired, list_content
from backend.org.library import library_snapshot, save_upload, get_media, media_abs, import_library
from backend.org.review import ReviewError, approve, reject, reset_demo, schedule
from backend.org.spend import SpendCapExceeded, spend_status
from backend.org.tts import clone_voice, synthesize_with_fallback, voice_file
from backend.org.config import settings

router = APIRouter(prefix="/api/org", tags=["organisation-agent"])


class GoalPayload(BaseModel):
    goal: str = Field(..., min_length=4)


class RejectPayload(BaseModel):
    comment: str


class VoicePayload(BaseModel):
    text: str
    consent: bool = False
    clone: bool = False
    media_id: Optional[str] = None
    use_existing_voice: bool = False


@router.get("/status")
def org_status():
    return {
        "product": "ImpactFlow AI",
        "library_label": "Sample library - simulates Google Drive",
        "provider": settings.ai_provider,
        "spend": spend_status(),
        "auth_enabled": settings.auth_enabled,
        "mock": settings.ai_provider == "mock",
    }


@router.get("/library")
def get_library():
    return library_snapshot()


@router.post("/library/import")
def import_drive_layout():
    return import_library()


@router.get("/library/{media_id}")
def media_detail(media_id: str):
    media = get_media(media_id)
    if not media:
        raise HTTPException(404, "Media not found")
    return media


@router.get("/library/{media_id}/file")
def media_file(media_id: str):
    media = get_media(media_id)
    if not media:
        raise HTTPException(404, "Media not found")
    path = media_abs(media["rel_path"])
    if not path.exists():
        raise HTTPException(404, "File missing")
    return FileResponse(path)


@router.post("/library/upload")
async def upload_clip(
    file: UploadFile = File(...),
    event_folder: str = Form("Live Upload 2026-12-31"),
):
    data = await file.read()
    try:
        media = save_upload(file.filename or "upload.mp4", data, event_folder)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(507, str(exc)) from exc
    if media.get("duplicate") and media.get("analysis"):
        media["message"] = "This file was already analysed. Showing the saved result."
        return media
    import threading

    def _analyse():
        try:
            analyze_media(media["id"], source="live")
        except Exception:
            pass

    threading.Thread(target=_analyse, daemon=True, name=f"analyse-{media['id']}").start()
    media = get_media(media["id"]) or media
    media["message"] = "Live analysis started. Refresh the library to see the saved result."
    media["analysis_status"] = media.get("analysis_status") or "processing"
    return media


@router.post("/agent/run")
def start_agent_run(payload: GoalPayload):
    try:
        return start_agent(payload.goal.strip())
    except AgentBusy as exc:
        raise HTTPException(409, str(exc)) from exc
    except SpendCapExceeded as exc:
        raise HTTPException(402, str(exc)) from exc


@router.get("/agent/latest")
def agent_latest():
    return latest_run() or {"status": "idle", "steps": []}


@router.get("/agent/{run_id}")
def agent_run(run_id: str):
    run = get_run(run_id)
    if not run:
        raise HTTPException(404, "Run not found")
    return run


@router.get("/calendar")
def calendar():
    return latest_calendar() or {"items": []}


@router.get("/content")
def content_list():
    return {"items": list_content()}


@router.get("/content/{content_id}/file")
def content_file(content_id: str):
    from backend.org.content import get_content

    item = get_content(content_id)
    if not item or not item.get("output_path"):
        raise HTTPException(404, "Output not found")
    path = Path(item["output_path"])
    if not path.exists():
        raise HTTPException(404, "Output file missing")
    return FileResponse(path)


@router.post("/content/{content_id}/approve")
def approve_item(content_id: str):
    try:
        return approve(content_id)
    except ReviewError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/content/{content_id}/reject")
def reject_item(content_id: str, payload: RejectPayload):
    try:
        reject(content_id, payload.comment)
        run = start_revision(content_id, payload.comment)
        return {"rejected": content_id, "run": run, "items": list_content()}
    except AgentBusy as exc:
        raise HTTPException(409, str(exc)) from exc
    except ReviewError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/content/{content_id}/schedule")
def schedule_item(content_id: str):
    try:
        return schedule(content_id)
    except ReviewError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/reset")
def reset():
    return reset_demo()


@router.post("/voice")
def voice(payload: VoicePayload):
    try:
        if payload.clone or payload.use_existing_voice:
            return clone_voice(
                payload.text,
                payload.consent,
                media_id=payload.media_id,
                use_existing_voice=payload.use_existing_voice,
            )
        return synthesize_with_fallback(payload.text)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, str(exc)) from exc


@router.post("/voice/clone")
async def voice_clone_upload(
    text: str = Form(...),
    consent: bool = Form(False),
    clip: UploadFile = File(...),
):
    data = await clip.read()
    try:
        return clone_voice(text, consent, clip_bytes=data, clip_name=clip.filename or "clip.wav")
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, str(exc)) from exc


@router.get("/voice/{voice_id}/file")
def voice_audio(voice_id: str):
    try:
        path = voice_file(voice_id)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    return FileResponse(path, media_type="audio/wav", filename=path.name)
