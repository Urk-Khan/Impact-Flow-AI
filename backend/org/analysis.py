"""One-time clip analysis: transcript, frames or scenes, stored summary."""
from __future__ import annotations

import json
import logging
import shutil
import subprocess
from pathlib import Path
from typing import Optional

from backend.org import db
from backend.org.config import settings
from backend.org.library import media_abs
from backend.org.providers.factory import get_provider
from backend.org.spend import SpendCapExceeded
from backend.pipeline.analyze import extract_keyframes
from backend.pipeline.chunk import chunk_words
from backend.pipeline.probe import probe_video

logger = logging.getLogger("impactflow.analysis")


def _transcribe_if_needed(path: Path, has_audio: bool) -> list[dict]:
    if not has_audio:
        return []
    if settings.ai_provider == "mock":
        # Keep mock/offline analysis cheap and deterministic.
        sidecar = path.with_suffix(".transcript.json")
        if sidecar.exists():
            return json.loads(sidecar.read_text(encoding="utf-8"))
        return _mock_transcript_from_filename(path)
    try:
        from backend.pipeline.transcribe import transcribe

        transcript = transcribe(path=path, model=settings.whisper_model)
        phrases = chunk_words(words=transcript.words, duration=transcript.duration)
        return [
            {"start": round(p.start, 2), "end": round(p.end, 2), "text": p.text}
            for p in phrases
        ]
    except Exception as exc:  # noqa: BLE001
        logger.warning("Transcription failed for %s: %s", path, exc)
        return []


def _mock_transcript_from_filename(path: Path) -> list[dict]:
    scripts = {
        "talking_head_welcome.mp4": "Welcome to the launch briefing. Today we walk through the product story and the next steps for the team.",
        "talking_head_workshop.mp4": "In this workshop we practise the weekly workflow together and capture questions from the room.",
        "talking_head_walkthrough.mp4": "This walkthrough shows the main screens and how a weekly plan is reviewed before anything is scheduled.",
    }
    text = scripts.get(path.name)
    if text:
        return [{"start": 0.4, "end": 6.5, "text": text}]
    if "talking" in path.name.lower() or "head" in path.name.lower():
        return [{"start": 0.4, "end": 6.5, "text": f"Sample talking-head line from {path.stem.replace('_', ' ')}."}]
    return []


def detect_clip_kind(path: Path, transcript: list[dict], hinted: Optional[str]) -> str:
    if hinted in {"talking_head", "broll"}:
        # Filename hint is only a starting point; speech still wins.
        if transcript and hinted == "broll":
            words = sum(len((p.get("text") or "").split()) for p in transcript)
            if words >= 8:
                return "talking_head"
        return hinted
    words = sum(len((p.get("text") or "").split()) for p in transcript)
    return "talking_head" if words >= 6 else "broll"


def detect_scene_cuts(path: Path, duration: float) -> list[float]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return [0.0]
    cmd = [
        ffmpeg, "-i", str(path),
        "-filter:v", "select='gt(scene,0.3)',showinfo",
        "-f", "null", "-",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except Exception:  # noqa: BLE001
        return [0.0]
    times = [0.0]
    for line in (proc.stderr or "").splitlines():
        if "pts_time:" in line:
            try:
                ts = float(line.split("pts_time:")[1].split()[0])
                if 0.4 < ts < duration - 0.2:
                    times.append(round(ts, 2))
            except (IndexError, ValueError):
                continue
    return sorted(set(times))[:8]


def analyze_media(media_id: str, *, source: str = "live", force: bool = False) -> dict:
    media = db.query_one("SELECT * FROM media_files WHERE id = ?", (media_id,))
    if not media:
        raise ValueError("Media not found")
    existing = db.query_one("SELECT * FROM clip_analysis WHERE media_id = ?", (media_id,))
    if existing and not force:
        db.execute(
            "UPDATE media_files SET analysis_status = 'ready' WHERE id = ?",
            (media_id,),
        )
        from backend.org.library import serialize_analysis

        return {"media_id": media_id, "reused": True, "analysis": serialize_analysis(existing)}

    path = media_abs(media["rel_path"])
    if not path.exists():
        raise FileNotFoundError(f"Media file missing: {media['rel_path']}")

    db.execute("UPDATE media_files SET analysis_status = 'processing' WHERE id = ?", (media_id,))
    probe = probe_video(path) if media["media_type"] == "video" else None
    transcript = _transcribe_if_needed(path, bool(media.get("has_audio"))) if probe else []
    kind = detect_clip_kind(path, transcript, media.get("clip_kind"))
    frames_dir = settings.tmp_dir / f"frames_{media_id}"
    frames_dir.mkdir(parents=True, exist_ok=True)
    try:
        if kind == "broll" and probe:
            cuts = detect_scene_cuts(path, probe.duration or 1.0)
            frames = extract_keyframes(path, frames_dir, interval_sec=max(1.0, (probe.duration or 8) / 4), max_frames=6)
            if cuts and not frames:
                frames = extract_keyframes(path, frames_dir, max_frames=4)
        else:
            frames = extract_keyframes(path, frames_dir, interval_sec=2.0, max_frames=6) if probe else []

        provider = get_provider()
        result = provider.analyze_clip(
            video_path=path,
            transcript=transcript,
            frames=frames,
            clip_kind=kind,
            event_name=media.get("event_name") or "",
            event_date=media.get("event_date") or "",
            filename=media.get("filename") or path.name,
        )
        db.execute("DELETE FROM clip_analysis WHERE media_id = ?", (media_id,))
        db.execute(
            """INSERT INTO clip_analysis(
                media_id, summary, tags_json, quality, transcript_json, segments_json,
                voiceover_lines_json, keep_audio, suggested_uses_json, video_type, analyzed_at, provider
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                media_id,
                result.summary,
                db.dumps(result.tags),
                result.quality,
                db.dumps(result.transcript or transcript),
                db.dumps(result.segments),
                db.dumps(result.voiceover_lines),
                1 if result.keep_audio else 0,
                db.dumps(result.suggested_uses),
                result.video_type or kind,
                db.now(),
                provider.name,
            ),
        )
        db.execute(
            "UPDATE media_files SET analysis_status = 'ready', analysis_source = ?, clip_kind = ? WHERE id = ?",
            (source, result.video_type or kind, media_id),
        )
        stored = db.query_one("SELECT * FROM clip_analysis WHERE media_id = ?", (media_id,))
        from backend.org.library import serialize_analysis

        return {"media_id": media_id, "reused": False, "analysis": serialize_analysis(stored)}
    except SpendCapExceeded:
        db.execute("UPDATE media_files SET analysis_status = 'pending' WHERE id = ?", (media_id,))
        raise
    except Exception:
        db.execute("UPDATE media_files SET analysis_status = 'failed' WHERE id = ?", (media_id,))
        raise
    finally:
        shutil.rmtree(frames_dir, ignore_errors=True)


def preanalyse_library() -> dict:
    pending = db.query(
        "SELECT id FROM media_files WHERE folder = 'raw_data' AND media_type = 'video' AND analysis_status != 'ready'"
    )
    done = 0
    reused = 0
    for row in pending:
        result = analyze_media(row["id"], source="precomputed")
        if result.get("reused"):
            reused += 1
        else:
            done += 1
    # Mark already analysed sample files as precomputed if unset
    db.execute(
        """UPDATE media_files SET analysis_source = 'precomputed'
           WHERE folder = 'raw_data' AND analysis_status = 'ready' AND (analysis_source IS NULL OR analysis_source = '')"""
    )
    return {"analysed": done, "reused": reused}
