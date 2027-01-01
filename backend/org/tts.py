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


def clone_voice(text: str, consent: bool) -> dict:
    if not consent:
        raise PermissionError("Voice cloning requires an explicit consent checkbox.")
    if not settings.cartesia_api_key:
        raise RuntimeError("CARTESIA_API_KEY is not set. Cloning is unavailable.")
    raise RuntimeError(
        "Cartesia voice cloning is wired behind consent, but this championship build ships Gemini TTS first."
    )
