"""Drive-like sample library: folders, hashing, import, placeholder generation."""
from __future__ import annotations

import hashlib
import logging
import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Optional

from backend.org import db
from backend.org.config import settings
from backend.pipeline.probe import probe_video
from backend.pipeline.transcribe import compute_file_sha256

logger = logging.getLogger("impactflow.library")

VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv", ".m4v"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
EVENT_RE = re.compile(r"^(?P<name>.+?)\s+(?P<date>\d{4}-\d{2}-\d{2})$")

SAMPLE_EVENTS = [
    {
        "folder": "Launch Briefing 2026-12-15",
        "clips": [
            {
                "filename": "talking_head_welcome.mp4",
                "kind": "talking_head",
                "speech": "Welcome to the launch briefing. Today we walk through the product story and the next steps for the team.",
                "color": "0x1d4ed8",
            },
            {
                "filename": "broll_room.mp4",
                "kind": "broll",
                "speech": "",
                "color": "0x0f766e",
            },
        ],
    },
    {
        "folder": "Workshop Day 2026-12-18",
        "clips": [
            {
                "filename": "talking_head_workshop.mp4",
                "kind": "talking_head",
                "speech": "In this workshop we practise the weekly workflow together and capture questions from the room.",
                "color": "0x7c3aed",
            },
            {
                "filename": "broll_hands.mp4",
                "kind": "broll",
                "speech": "",
                "color": "0xb45309",
            },
        ],
    },
    {
        "folder": "Product Walkthrough 2026-12-22",
        "clips": [
            {
                "filename": "talking_head_walkthrough.mp4",
                "kind": "talking_head",
                "speech": "This walkthrough shows the main screens and how a weekly plan is reviewed before anything is scheduled.",
                "color": "0xbe123c",
            },
            {
                "filename": "broll_screens.mp4",
                "kind": "broll",
                "speech": "",
                "color": "0x334155",
            },
        ],
    },
]


def library_root() -> Path:
    root = settings.library_dir
    for name in ("Raw Data", "Assets", "Export"):
        (root / name).mkdir(parents=True, exist_ok=True)
    return root


def parse_event_folder(folder_name: str) -> tuple[str, str]:
    match = EVENT_RE.match(folder_name.strip())
    if match:
        return match.group("name").strip(), match.group("date")
    return folder_name.strip(), ""


def media_abs(rel_path: str) -> Path:
    return (library_root() / rel_path).resolve()


def disk_free_mb(path: Optional[Path] = None) -> float:
    usage = shutil.disk_usage(str(path or settings.data_dir))
    return usage.free / (1024 * 1024)


def ensure_disk() -> None:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    free = disk_free_mb()
    if free < settings.min_free_disk_mb:
        raise RuntimeError(
            f"Not enough free disk space ({free:.0f} MB left). Free space before uploading more media."
        )


def generate_logo(path: Path) -> None:
    from PIL import Image, ImageDraw, ImageFont

    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGBA", (512, 512), (15, 23, 42, 255))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((36, 36, 476, 476), radius=48, outline=(245, 158, 11, 255), width=10)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 72)
        small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 28)
    except OSError:
        font = ImageFont.load_default()
        small = font
    draw.text((256, 220), "IF", fill=(250, 250, 249, 255), font=font, anchor="mm")
    draw.text((256, 310), "ImpactFlow AI", fill=(245, 158, 11, 255), font=small, anchor="mm")
    img.save(path)


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg is required to generate sample clips")
    return exe


def _make_speech(text: str, wav_path: Path) -> None:
    espeak = shutil.which("espeak-ng") or shutil.which("espeak")
    if espeak:
        subprocess.run(
            [espeak, "-w", str(wav_path), "-s", "140", text],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return
    # Fallback tone if no TTS binary is available
    subprocess.run(
        [
            _ffmpeg(), "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
            str(wav_path),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def generate_placeholder_clip(dest: Path, *, kind: str, speech: str, color: str, label: str) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = settings.tmp_dir
    tmp_dir.mkdir(parents=True, exist_ok=True)
    wav = tmp_dir / f"{uuid.uuid4().hex}.wav"
    duration = 10
    vf = (
        f"drawtext=fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf:"
        f"text='{label}':fontcolor=white:fontsize=36:x=(w-text_w)/2:y=(h-text_h)/2"
    )
    try:
        if kind == "talking_head" and speech:
            _make_speech(speech, wav)
            cmd = [
                _ffmpeg(), "-y",
                "-f", "lavfi", "-i", f"color=c={color}:s=1280x720:d={duration}:r=25",
                "-i", str(wav),
                "-vf", vf,
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-t", str(duration),
                str(dest),
            ]
        else:
            cmd = [
                _ffmpeg(), "-y",
                "-f", "lavfi", "-i", f"testsrc2=size=1280x720:rate=25:duration={duration}",
                "-f", "lavfi", "-i", f"sine=frequency=220:duration={duration}",
                "-vf", vf,
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-t", str(duration),
                str(dest),
            ]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    finally:
        if wav.exists():
            wav.unlink()


def generate_sample_library_if_needed() -> None:
    root = library_root()
    raw = root / "Raw Data"
    existing_videos = list(raw.rglob("*"))
    has_video = any(p.suffix.lower() in VIDEO_EXTS for p in existing_videos if p.is_file())
    logo = root / "Assets" / "logo.png"
    if not logo.exists():
        generate_logo(logo)
    if has_video or not settings.generate_sample_library:
        return
    logger.info("Generating placeholder sample library (no client footage present).")
    for event in SAMPLE_EVENTS:
        folder = raw / event["folder"]
        folder.mkdir(parents=True, exist_ok=True)
        for clip in event["clips"]:
            dest = folder / clip["filename"]
            if dest.exists():
                continue
            generate_placeholder_clip(
                dest,
                kind=clip["kind"],
                speech=clip["speech"],
                color=clip["color"],
                label=clip["filename"].replace("_", " ").replace(".mp4", ""),
            )


def _clip_kind_guess(path: Path, event_name: str) -> str:
    name = path.name.lower()
    if path.suffix.lower() in IMAGE_EXTS:
        return "logo" if "logo" in name else "image"
    if "broll" in name or "b-roll" in name or "b_roll" in name:
        return "broll"
    if "talk" in name or "head" in name:
        return "talking_head"
    return "talking_head"


def import_library() -> dict:
    """Scan the Drive-like folders and register new files by hash."""
    root = library_root()
    added = 0
    skipped = 0
    files: list[Path] = []
    raw = root / "Raw Data"
    if raw.exists():
        files.extend([p for p in raw.rglob("*") if p.is_file()])
    assets = root / "Assets"
    if assets.exists():
        files.extend([p for p in assets.rglob("*") if p.is_file()])
    export = root / "Export"
    if export.exists():
        files.extend([p for p in export.rglob("*") if p.is_file()])

    for path in files:
        ext = path.suffix.lower()
        if ext not in VIDEO_EXTS | IMAGE_EXTS:
            continue
        rel = str(path.relative_to(root)).replace("\\", "/")
        sha = compute_file_sha256(path)
        existing = db.query_one("SELECT id FROM media_files WHERE sha256 = ?", (sha,))
        if existing:
            skipped += 1
            continue
        folder = "raw_data"
        event_name, event_date = "", ""
        if rel.startswith("Assets/"):
            folder = "assets"
        elif rel.startswith("Export/"):
            folder = "export"
        else:
            parts = Path(rel).parts
            if len(parts) >= 3:
                event_name, event_date = parse_event_folder(parts[1])
        media_type = "image" if ext in IMAGE_EXTS else "video"
        duration = width = height = None
        has_audio = 0
        if media_type == "video":
            try:
                probe = probe_video(path)
                duration, width, height = probe.duration, probe.width, probe.height
                has_audio = 1 if probe.has_audio else 0
            except Exception as exc:  # noqa: BLE001
                logger.warning("Probe failed for %s: %s", path, exc)
        media_id = f"media_{uuid.uuid4().hex[:10]}"
        db.execute(
            """INSERT INTO media_files(
                id, sha256, rel_path, folder, event_name, event_date, filename, media_type,
                clip_kind, duration, width, height, has_audio, analysis_status, analysis_source, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                media_id, sha, rel, folder, event_name, event_date, path.name, media_type,
                _clip_kind_guess(path, event_name), duration, width, height, has_audio,
                "pending" if media_type == "video" and folder == "raw_data" else "ready",
                None, db.now(),
            ),
        )
        added += 1
    return {"added": added, "skipped_duplicates": skipped, "total": len(list_media())}


def list_media(folder: Optional[str] = None) -> list[dict]:
    if folder:
        rows = db.query("SELECT * FROM media_files WHERE folder = ? ORDER BY event_date, filename", (folder,))
    else:
        rows = db.query("SELECT * FROM media_files ORDER BY folder, event_date, filename")
    out = []
    for row in rows:
        item = dict(row)
        analysis = db.query_one("SELECT * FROM clip_analysis WHERE media_id = ?", (row["id"],))
        if analysis:
            item["analysis"] = serialize_analysis(analysis)
        out.append(item)
    return out


def serialize_analysis(row: dict) -> dict:
    return {
        "summary": row.get("summary"),
        "tags": db.loads(row.get("tags_json"), []),
        "quality": row.get("quality"),
        "transcript": db.loads(row.get("transcript_json"), []),
        "segments": db.loads(row.get("segments_json"), []),
        "voiceover_lines": db.loads(row.get("voiceover_lines_json"), []),
        "keep_audio": bool(row.get("keep_audio")),
        "suggested_uses": db.loads(row.get("suggested_uses_json"), []),
        "video_type": row.get("video_type"),
        "analyzed_at": row.get("analyzed_at"),
        "provider": row.get("provider"),
    }


def list_events() -> list[dict]:
    rows = db.query(
        """SELECT event_name, event_date, COUNT(*) AS clip_count
           FROM media_files
           WHERE folder = 'raw_data' AND event_name IS NOT NULL AND event_name != ''
           GROUP BY event_name, event_date
           ORDER BY event_date"""
    )
    return [
        {"name": r["event_name"], "date": r["event_date"], "clip_count": r["clip_count"]}
        for r in rows
    ]


def get_media(media_id: str) -> Optional[dict]:
    row = db.query_one("SELECT * FROM media_files WHERE id = ?", (media_id,))
    if not row:
        return None
    analysis = db.query_one("SELECT * FROM clip_analysis WHERE media_id = ?", (media_id,))
    if analysis:
        row["analysis"] = serialize_analysis(analysis)
    used = db.query("SELECT * FROM usage_history WHERE media_id = ? ORDER BY created_at", (media_id,))
    row["usage"] = used
    return row


def save_upload(filename: str, data: bytes, event_folder: str) -> dict:
    ensure_disk()
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise ValueError(f"File is larger than {settings.max_upload_mb} MB.")
    safe_event = re.sub(r"[^A-Za-z0-9 ._-]", "", event_folder).strip() or "Live Upload 2026-12-31"
    dest_dir = library_root() / "Raw Data" / safe_event
    dest_dir.mkdir(parents=True, exist_ok=True)
    suffix = Path(filename).suffix.lower() or ".mp4"
    if suffix not in VIDEO_EXTS:
        raise ValueError("Upload a short video clip.")
    dest = dest_dir / Path(filename).name
    dest.write_bytes(data)
    sha = compute_file_sha256(dest)
    existing = db.query_one("SELECT * FROM media_files WHERE sha256 = ?", (sha,))
    if existing:
        # Keep original file; drop the duplicate copy if it is a new path
        if Path(existing["rel_path"]).name != dest.name or existing["rel_path"] != str(dest.relative_to(library_root())).replace("\\", "/"):
            try:
                dest.unlink()
            except OSError:
                pass
        media = get_media(existing["id"])
        media["duplicate"] = True
        return media
    probe = probe_video(dest)
    if probe.duration > settings.live_upload_max_sec + 0.5:
        dest.unlink(missing_ok=True)
        raise ValueError(f"Live analysis uploads must be {settings.live_upload_max_sec:.0f} seconds or shorter.")
    import_library()
    row = db.query_one("SELECT * FROM media_files WHERE sha256 = ?", (sha,))
    return get_media(row["id"]) if row else {"sha256": sha}


def library_snapshot() -> dict:
    return {
        "label": "Sample library - simulates Google Drive",
        "root": str(library_root()),
        "events": list_events(),
        "media": list_media(),
        "assets": list_media("assets"),
        "export": list_media("export"),
    }
