"""Create reels and simple static posts from library clips."""
from __future__ import annotations

import json
import logging
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Optional

from backend.org import db
from backend.org.config import settings
from backend.org.library import library_root, media_abs
from backend.org.providers.factory import get_provider
from backend.pipeline.clips import SocialPost, generate_smart_headline
from backend.pipeline.probe import probe_video

logger = logging.getLogger("impactflow.content")


class CalendarRequired(RuntimeError):
    pass


def require_calendar() -> dict:
    row = db.query_one("SELECT * FROM calendars ORDER BY created_at DESC LIMIT 1")
    if not row:
        raise CalendarRequired("Save a weekly calendar before creating any content.")
    row["items"] = db.loads(row["items_json"], [])
    return row


def _logo_path() -> Optional[Path]:
    assets = library_root() / "Assets"
    for name in ("logo.png", "logo.jpg", "logo.jpeg", "logo.webp"):
        p = assets / name
        if p.exists():
            return p
    images = list(assets.glob("*.png")) + list(assets.glob("*.jpg"))
    return images[0] if images else None


def _captions_for_media(media: dict) -> tuple[str, str, list[str]]:
    analysis = media.get("analysis") or {}
    transcript = analysis.get("transcript") or []
    phrases = [{"text": t.get("text", ""), "start": t.get("start", 0), "end": t.get("end", 0)} for t in transcript]
    full = " ".join(p["text"] for p in phrases) or (analysis.get("summary") or media.get("filename") or "")
    headline, summary, hashtags = generate_smart_headline(phrases or [{"text": full}], full)
    post = SocialPost(
        hook=headline.replace("🔥 ", ""),
        caption=summary,
        hashtags=hashtags,
    )
    return post.hook, post.caption, post.hashtags


def _calendar_item(calendar: dict, calendar_item_id: Optional[str], fmt: str) -> dict:
    items = calendar.get("items") or []
    if calendar_item_id:
        for item in items:
            if item.get("id") == calendar_item_id:
                return item
        raise ValueError(f"Calendar item '{calendar_item_id}' was not found.")
    for item in items:
        if item.get("format") == fmt and item.get("status", "planned") in {"planned", None, ""}:
            return item
    raise ValueError(f"No planned {fmt} item is available on the calendar.")


def create_static_post(
    calendar_item_id: Optional[str] = None,
    media_id: Optional[str] = None,
    headline: Optional[str] = None,
    caption: Optional[str] = None,
) -> dict:
    calendar = require_calendar()
    item = _calendar_item(calendar, calendar_item_id, "static")
    media_id = media_id or item.get("media_id")
    media_row = db.query_one("SELECT * FROM media_files WHERE id = ?", (media_id,))
    if not media_row:
        raise ValueError("Choose an existing library clip for the static post.")
    from backend.org.library import get_media

    media = get_media(media_id)
    src = media_abs(media["rel_path"])
    forced_headline = (headline or "").strip()
    forced_caption = (caption or "").strip()
    hook, generated_caption, hashtags = _captions_for_media(media)
    headline = forced_headline or item.get("headline") or hook
    if not forced_headline:
        try:
            provider = get_provider()
            written, _, _ = provider.write_copy(
                f"Write a short static-post headline (max 8 words) for this clip summary. "
                f"Do not invent facts.\nSummary: {(media.get('analysis') or {}).get('summary', '')}\n"
                f"Event: {media.get('event_name')}",
                purpose="static_headline",
            )
            if written:
                headline = written.splitlines()[0][:80]
        except Exception as exc:  # noqa: BLE001
            logger.warning("Headline generation fell back to caption helper: %s", exc)
    caption_text = forced_caption or item.get("caption") or generated_caption

    out_dir = settings.data_dir / "outputs"
    out_dir.mkdir(parents=True, exist_ok=True)
    content_id = f"post_{uuid.uuid4().hex[:10]}"
    out_path = out_dir / f"{content_id}.png"
    _compose_static(src, out_path, headline=headline, event_name=media.get("event_name") or "")
    now = db.now()
    db.execute(
        """INSERT INTO content_items(
            id, calendar_id, calendar_item_id, format, status, event_name, media_id, caption,
            hashtags_json, headline, reason, output_path, created_at, updated_at
        ) VALUES (?, ?, ?, 'static', 'awaiting_approval', ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            content_id, calendar["id"], item.get("id"), media.get("event_name"), media_id,
            caption_text, db.dumps(hashtags), headline, item.get("reason"),
            str(out_path), now, now,
        ),
    )
    _mark_calendar_item(calendar, item.get("id"), "awaiting_approval", content_id)
    db.execute(
        "INSERT INTO usage_history(media_id, content_id, action, created_at) VALUES (?, ?, 'drafted', ?)",
        (media_id, content_id, now),
    )
    return get_content(content_id)


def _compose_static(src: Path, dest: Path, headline: str, event_name: str) -> None:
    from PIL import Image, ImageDraw, ImageFont, ImageFilter

    canvas = Image.new("RGB", (1080, 1350), (15, 23, 42))
    frame = None
    if src.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
        frame = Image.open(src).convert("RGB")
    elif src.exists():
        tmp = settings.tmp_dir / f"frame_{uuid.uuid4().hex[:8]}.jpg"
        tmp.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["ffmpeg", "-y", "-ss", "1.0", "-i", str(src), "-vframes", "1", str(tmp)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        if tmp.exists():
            frame = Image.open(tmp).convert("RGB")
            tmp.unlink(missing_ok=True)
    if frame:
        frame = frame.resize((1080, 980))
        canvas.paste(frame, (0, 0))
    draw = ImageDraw.Draw(canvas)
    try:
        title_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 48)
        sub_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 28)
    except OSError:
        title_font = ImageFont.load_default()
        sub_font = title_font
    draw.rectangle((0, 980, 1080, 1350), fill=(10, 12, 18))
    _draw_wrapped(draw, headline, (64, 1020), title_font, fill=(250, 250, 249), width=28)
    draw.text((64, 1260), event_name or "ImpactFlow AI", fill=(245, 158, 11), font=sub_font)
    logo = _logo_path()
    if logo:
        mark = Image.open(logo).convert("RGBA").resize((96, 96))
        canvas.paste(mark, (940, 36), mark)
    canvas.save(dest, "PNG")


def _draw_wrapped(draw, text: str, xy: tuple[int, int], font, fill, width: int) -> None:
    words = (text or "").split()
    lines = []
    current = ""
    for word in words:
        trial = (current + " " + word).strip()
        if len(trial) <= width:
            current = trial
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    x, y = xy
    for line in lines[:4]:
        draw.text((x, y), line, fill=fill, font=font)
        y += 64


def create_reel(
    calendar_item_id: Optional[str] = None,
    media_id: Optional[str] = None,
    headline: Optional[str] = None,
    caption: Optional[str] = None,
) -> dict:
    calendar = require_calendar()
    item = _calendar_item(calendar, calendar_item_id, "reel")
    media_id = media_id or item.get("media_id")
    from backend.org.library import get_media

    media = get_media(media_id) if media_id else None
    if not media:
        raise ValueError("Choose an existing library clip for the reel.")
    src = media_abs(media["rel_path"])
    forced_headline = (headline or "").strip()
    forced_caption = (caption or "").strip()
    hook, generated_caption, hashtags = _captions_for_media(media)
    headline = forced_headline or item.get("headline") or hook
    caption_text = forced_caption or item.get("caption") or generated_caption
    content_id = f"reel_{uuid.uuid4().hex[:10]}"
    now = db.now()
    db.execute(
        """INSERT INTO content_items(
            id, calendar_id, calendar_item_id, format, status, event_name, media_id, caption,
            hashtags_json, headline, reason, created_at, updated_at
        ) VALUES (?, ?, ?, 'reel', 'rendering', ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            content_id, calendar["id"], item.get("id"), media.get("event_name"), media_id,
            caption_text, db.dumps(hashtags), headline, item.get("reason"),
            now, now,
        ),
    )
    _mark_calendar_item(calendar, item.get("id"), "rendering", content_id)
    try:
        output = _render_reel(src, content_id, headline=headline, media=media)
        db.execute(
            "UPDATE content_items SET status = 'awaiting_approval', output_path = ?, updated_at = ? WHERE id = ?",
            (str(output), db.now(), content_id),
        )
        _mark_calendar_item(calendar, item.get("id"), "awaiting_approval", content_id)
        db.execute(
            "INSERT INTO usage_history(media_id, content_id, action, created_at) VALUES (?, ?, 'drafted', ?)",
            (media_id, content_id, db.now()),
        )
    except Exception as exc:  # noqa: BLE001
        db.execute(
            "UPDATE content_items SET status = 'failed', rejection_comment = ?, updated_at = ? WHERE id = ?",
            (str(exc), db.now(), content_id),
        )
        raise
    return get_content(content_id)


def _render_reel(src: Path, content_id: str, headline: str, media: dict) -> Path:
    out_dir = settings.data_dir / "outputs"
    out_dir.mkdir(parents=True, exist_ok=True)
    trimmed = settings.tmp_dir / f"{content_id}_trim.mp4"
    trimmed.parent.mkdir(parents=True, exist_ok=True)
    probe = probe_video(src)
    duration = min(10.0, max(8.0, min(probe.duration, 10.0))) if probe.duration >= 8 else max(1.0, probe.duration)
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(src), "-t", f"{duration:.2f}",
            "-c:v", "libx264", "-c:a", "aac", str(trimmed),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    output = out_dir / f"{content_id}.mp4"
    if settings.skip_remotion:
        _ffmpeg_vertical(trimmed, output, headline)
        return output
    try:
        stored = _render_from_stored_transcript(trimmed, output, content_id, headline, media)
        if stored:
            return stored
        from backend.api.runner import get_job_manager

        manager = get_job_manager()
        job = manager.submit_job(
            input_video_source=trimmed,
            preset="bold_creator",
            llm_provider="none",
            draft=False,
            aspect_ratio="9:16",
            video_layout="fill",
            headline_hook=headline[:80] if headline else None,
            watermark_text=None,
            concurrency=settings.render_concurrency,
        )
        db.execute("UPDATE content_items SET job_id = ? WHERE id = ?", (job.id, content_id))
        # Wait in this worker; the job queue itself is single-threaded for championship limits.
        import time

        deadline = time.time() + 240
        while time.time() < deadline:
            current = manager.get_job(job.id)
            if current and current.status == "completed" and current.output_file:
                shutil.copy2(current.output_file, output)
                _overlay_logo(output)
                return output
            if current and current.status == "failed":
                raise RuntimeError(current.error or "Reel render failed")
            time.sleep(1.0)
        raise RuntimeError("Reel render timed out")
    except Exception as exc:  # noqa: BLE001
        logger.warning("Remotion reel render failed, using FFmpeg fallback: %s", exc)
        _ffmpeg_vertical(trimmed, output, headline)
        return output
    finally:
        trimmed.unlink(missing_ok=True)


def _render_from_stored_transcript(
    trimmed: Path,
    output: Path,
    content_id: str,
    headline: str,
    media: dict,
) -> Optional[Path]:
    """Render a captioned reel from the saved analysis transcript instead of re-transcribing."""
    phrases = ((media or {}).get("analysis") or {}).get("transcript") or []
    if not phrases:
        return None
    from backend.pipeline.render import prepare_video_asset, render
    from backend.schemas.timeline import Timeline, TimelineEvent, TimelineVideo, TimelineWord

    probe = probe_video(trimmed)
    duration = max(0.5, float(probe.duration or 1.0))
    words: list[TimelineWord] = []
    events: list[TimelineEvent] = []
    idx = 0
    for phrase in phrases:
        start = float(phrase.get("start") or 0.0)
        end = float(phrase.get("end") or start)
        if start >= duration:
            continue
        end = min(end, duration)
        tokens = [tok for tok in str(phrase.get("text") or "").split() if tok]
        if not tokens or end <= start:
            continue
        step = (end - start) / len(tokens)
        first = idx
        for j, tok in enumerate(tokens):
            words.append(
                TimelineWord(
                    i=idx,
                    text=tok,
                    start=round(start + j * step, 2),
                    end=round(min(duration, start + (j + 1) * step), 2),
                )
            )
            idx += 1
        events.append(
            TimelineEvent(
                id=f"cap_{len(events)+1}",
                style="hormozi_bold",
                start=round(start, 2),
                end=round(end, 2),
                zone="lower",
                wordRange=[first, idx - 1],
                text=" ".join(tokens),
            )
        )
    if not words:
        return None
    job_id = f"job_reel_{content_id}"
    rel_src = prepare_video_asset(trimmed, job_id=job_id)
    timeline = Timeline(
        video=TimelineVideo(
            src=rel_src,
            width=1080,
            height=1920,
            fps=round(probe.fps) or 30,
            durationSec=round(duration, 2),
            layout="fill",
            originalWidth=probe.width,
            originalHeight=probe.height,
        ),
        words=words,
        events=events,
        headlineHook=headline[:80] if headline else None,
        videoLayout="fill",
    )
    render(
        timeline_input=timeline,
        output_path=output,
        concurrency=settings.render_concurrency,
        draft=False,
    )
    _overlay_logo(output)
    return output


def _ffmpeg_vertical(src: Path, dest: Path, headline: str) -> None:
    safe = (headline or "ImpactFlow AI").replace(":", " ").replace("'", "")[:48]
    vf = (
        "scale=1080:1920:force_original_aspect_ratio=decrease,"
        "pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black,"
        f"drawtext=fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf:"
        f"text='{safe}':fontcolor=white:fontsize=42:x=(w-text_w)/2:y=h-220:box=1:boxcolor=black@0.45"
    )
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(src), "-vf", vf, "-c:v", "libx264", "-c:a", "aac", str(dest)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    _overlay_logo(dest)


def _overlay_logo(video: Path) -> None:
    logo = _logo_path()
    if not logo or not video.exists():
        return
    tmp = video.with_suffix(".logo.mp4")
    try:
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(video), "-i", str(logo),
                "-filter_complex", "[1:v]scale=96:96[logo];[0:v][logo]overlay=W-w-32:32",
                "-c:a", "copy", str(tmp),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        tmp.replace(video)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Logo overlay skipped: %s", exc)
        tmp.unlink(missing_ok=True)


def _mark_calendar_item(calendar: dict, item_id: Optional[str], status: str, content_id: str) -> None:
    if not item_id:
        return
    items = calendar.get("items") or db.loads(calendar.get("items_json"), [])
    for item in items:
        if item.get("id") == item_id:
            item["status"] = status
            item["content_id"] = content_id
    db.execute("UPDATE calendars SET items_json = ? WHERE id = ?", (db.dumps(items), calendar["id"]))
    calendar["items"] = items


def get_content(content_id: str) -> Optional[dict]:
    row = db.query_one("SELECT * FROM content_items WHERE id = ?", (content_id,))
    if not row:
        return None
    row["hashtags"] = db.loads(row.get("hashtags_json"), [])
    if row.get("output_path"):
        suffix = Path(row["output_path"]).suffix.lower()
        row["preview_url"] = f"/api/org/content/{content_id}/file"
        row["preview_kind"] = "image" if suffix in {".png", ".jpg", ".jpeg", ".webp"} else "video"
    return row


def list_content() -> list[dict]:
    rows = db.query("SELECT id FROM content_items ORDER BY created_at")
    return [get_content(r["id"]) for r in rows]


def check_render_status(content_id: str) -> dict:
    item = get_content(content_id)
    if not item:
        raise ValueError("Content item not found")
    return {
        "content_id": content_id,
        "status": item["status"],
        "job_id": item.get("job_id"),
        "output_ready": bool(item.get("output_path") and Path(item["output_path"]).exists()),
    }
