"""TTS provider interface. Voice cloning requires explicit consent."""
from __future__ import annotations

import io
import logging
import math
import struct
import uuid
import wave
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

import httpx

from backend.org.config import settings
from backend.org.providers.factory import get_provider

logger = logging.getLogger("impactflow.tts")


class TTSProvider(ABC):
    name: str = "base"

    @abstractmethod
    def synthesize(self, text: str) -> Optional[bytes]:
        raise NotImplementedError


class GeminiTTS(TTSProvider):
    name = "gemini"

    def synthesize(self, text: str) -> Optional[bytes]:
        provider = get_provider()
        return provider.synthesize_speech(text)


class CartesiaTTS(TTSProvider):
    name = "cartesia"

    def synthesize(self, text: str) -> Optional[bytes]:
        if not settings.cartesia_api_key or not settings.cartesia_voice_id:
            logger.info("Cartesia TTS fallback needs CARTESIA_API_KEY and CARTESIA_VOICE_ID.")
            return None
        try:
            with httpx.Client(timeout=60.0) as client:
                response = client.post(
                    "https://api.cartesia.ai/tts/bytes",
                    headers={
                        "Authorization": f"Bearer {settings.cartesia_api_key}",
                        "Cartesia-Version": "2026-08-14",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model_id": settings.cartesia_model,
                        "transcript": text,
                        "voice": settings.cartesia_voice_id,
                        "output_format": {
                            "container": "wav",
                            "encoding": "pcm_s16le",
                            "sample_rate": 44100,
                        },
                        "language": "en",
                    },
                )
            if response.status_code >= 400:
                logger.warning("Cartesia TTS failed: HTTP %s %s", response.status_code, response.text[:200])
                return None
            return response.content or None
        except Exception as exc:  # noqa: BLE001
            logger.warning("Cartesia TTS failed: %s", exc)
            return None


class MockTTS(TTSProvider):
    name = "mock"

    def synthesize(self, text: str) -> Optional[bytes]:
        buf = io.BytesIO()
        rate = 16000
        duration = min(2.0, max(0.6, len(text) / 40.0))
        frames = int(rate * duration)
        with wave.open(buf, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(rate)
            for i in range(frames):
                sample = int(8000 * math.sin(2 * math.pi * 440 * (i / rate)))
                wav.writeframes(struct.pack("<h", sample))
        return buf.getvalue()


def _voice_dir() -> Path:
    path = settings.data_dir / "voice"
    path.mkdir(parents=True, exist_ok=True)
    return path


def synthesize_with_fallback(text: str) -> dict:
    """Gemini TTS first, then Cartesia TTS if Gemini fails or quota is exhausted."""
    audio = None
    used = None
    label = None
    if settings.ai_provider == "mock":
        audio = MockTTS().synthesize(text)
        used = "mock"
        label = "Mock tone — not a real voice model"
    else:
        try:
            audio = GeminiTTS().synthesize(text)
            if audio:
                used = "gemini"
                label = "Gemini TTS"
        except Exception as exc:  # noqa: BLE001
            logger.warning("Gemini TTS failed: %s", exc)
        if not audio:
            audio = CartesiaTTS().synthesize(text)
            if audio:
                used = "cartesia"
                label = "Cartesia TTS fallback"
    if not audio:
        return {
            "provider": None,
            "ok": False,
            "bytes": 0,
            "label": "No TTS provider produced audio. Check Gemini TTS, or set CARTESIA_API_KEY and CARTESIA_VOICE_ID.",
        }
    voice_id = f"voice_{uuid.uuid4().hex[:10]}"
    path = _voice_dir() / f"{voice_id}.wav"
    path.write_bytes(audio)
    return {
        "provider": used,
        "ok": True,
        "bytes": len(audio),
        "label": label,
        "voice_id": voice_id,
        "url": f"/api/org/voice/{voice_id}/file",
    }


def voice_file(voice_id: str) -> Path:
    path = _voice_dir() / f"{voice_id}.wav"
    if not path.exists():
        raise FileNotFoundError("Voice file not found")
    return path


def _extract_wav(src: Path, dest: Path) -> Path:
    import subprocess

    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(src), "-t", "30", "-ac", "1", "-ar", "44100", str(dest)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return dest


def _cartesia_clone(clip_path: Path, name: str = "ImpactFlow consent clone") -> str:
    with clip_path.open("rb") as fh:
        with httpx.Client(timeout=90.0) as client:
            response = client.post(
                "https://api.cartesia.ai/voices/clone",
                headers={
                    "Authorization": f"Bearer {settings.cartesia_api_key}",
                    "Cartesia-Version": "2026-08-14",
                },
                data={
                    "name": name[:60],
                    "language": "en",
                    "access": "private",
                    "description": "Cloned only after an explicit consent checkbox.",
                },
                files={"clip": (clip_path.name, fh, "audio/wav")},
            )
    if response.status_code >= 400:
        raise RuntimeError(f"Cartesia clone failed: HTTP {response.status_code} {response.text[:240]}")
    voice_id = (response.json() or {}).get("id")
    if not voice_id:
        raise RuntimeError("Cartesia clone did not return a voice id.")
    return voice_id


def _save_voice(audio: bytes, provider: str, label: str) -> dict:
    voice_id = f"voice_{uuid.uuid4().hex[:10]}"
    path = _voice_dir() / f"{voice_id}.wav"
    path.write_bytes(audio)
    return {
        "provider": provider,
        "ok": True,
        "bytes": len(audio),
        "label": label,
        "voice_id": voice_id,
        "url": f"/api/org/voice/{voice_id}/file",
    }


def clone_voice(
    text: str,
    consent: bool,
    media_id: Optional[str] = None,
    clip_bytes: Optional[bytes] = None,
    clip_name: str = "clip.wav",
    use_existing_voice: bool = False,
) -> dict:
    if use_existing_voice and not consent:
        if not settings.cartesia_api_key or not settings.cartesia_voice_id:
            raise RuntimeError("CARTESIA_API_KEY and CARTESIA_VOICE_ID are required to use the existing Cartesia voice.")
        audio = CartesiaTTS().synthesize(text)
        if not audio:
            raise RuntimeError("Cartesia TTS with the existing voice id failed.")
        return _save_voice(audio, "cartesia", "Cartesia TTS with the configured CARTESIA_VOICE_ID")
    if not consent:
        raise PermissionError("Voice cloning requires an explicit consent checkbox.")
    if settings.ai_provider == "mock":
        audio = MockTTS().synthesize(text)
        return _save_voice(audio, "mock", "Mock clone — not a real Cartesia clone")
    if not settings.cartesia_api_key:
        raise RuntimeError("CARTESIA_API_KEY is not set. Cloning is unavailable.")

    clip_path = None
    tmp = _voice_dir() / f"clone_src_{uuid.uuid4().hex[:8]}"
    if clip_bytes:
        raw = tmp.with_suffix(Path(clip_name).suffix or ".wav")
        raw.write_bytes(clip_bytes)
        clip_path = _extract_wav(raw, tmp.with_suffix(".wav"))
    elif media_id:
        from backend.org.library import get_media, media_abs

        media = get_media(media_id)
        if not media:
            raise RuntimeError("Choose an analysed library clip to clone from.")
        clip_path = _extract_wav(media_abs(media["rel_path"]), tmp.with_suffix(".wav"))
    else:
        raise RuntimeError("Upload a short reference clip or pick an analysed library clip.")

    cloned_id = _cartesia_clone(clip_path)
    tts = CartesiaTTS()
    # Synthesize with the newly cloned voice id.
    original = settings.cartesia_voice_id
    try:
        # CartesiaTTS reads settings; call the API directly with the cloned id.
        with httpx.Client(timeout=60.0) as client:
            response = client.post(
                "https://api.cartesia.ai/tts/bytes",
                headers={
                    "Authorization": f"Bearer {settings.cartesia_api_key}",
                    "Cartesia-Version": "2026-08-14",
                    "Content-Type": "application/json",
                },
                json={
                    "model_id": settings.cartesia_model,
                    "transcript": text,
                    "voice": cloned_id,
                    "output_format": {
                        "container": "wav",
                        "encoding": "pcm_s16le",
                        "sample_rate": 44100,
                    },
                    "language": "en",
                },
            )
        if response.status_code >= 400 or not response.content:
            raise RuntimeError(f"Cartesia synthesis with the cloned voice failed: HTTP {response.status_code}")
        return _save_voice(response.content, "cartesia-clone", "Cartesia cloned voice")
    finally:
        _ = original
        _ = tts
