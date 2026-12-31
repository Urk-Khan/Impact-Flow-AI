"""TTS provider interface. Voice cloning requires explicit consent."""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import Optional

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


class KokoroTTS(TTSProvider):
    name = "kokoro"

    def synthesize(self, text: str) -> Optional[bytes]:
        try:
            import kokoro  # type: ignore  # noqa: F401
        except Exception:
            logger.info("Kokoro is not installed; local fallback is unavailable.")
            return None
        logger.info("Kokoro is installed but the championship build uses Gemini TTS first.")
        return None


class CartesiaCloneTTS(TTSProvider):
    name = "cartesia"

    def synthesize(self, text: str) -> Optional[bytes]:
        raise RuntimeError("Voice cloning is only available through clone_voice() with consent.")


def synthesize_with_fallback(text: str) -> dict:
    """Gemini TTS first, then Kokoro if Gemini fails or quota is exhausted."""
    gemini = GeminiTTS()
    audio = None
    used = None
    try:
        audio = gemini.synthesize(text)
        if audio:
            used = "gemini"
    except Exception as exc:  # noqa: BLE001
        logger.warning("Gemini TTS failed: %s", exc)
    if not audio:
        audio = KokoroTTS().synthesize(text)
        if audio:
            used = "kokoro"
    return {"provider": used, "ok": bool(audio), "bytes": len(audio or b"")}


def clone_voice(text: str, consent: bool) -> dict:
    if not consent:
        raise PermissionError("Voice cloning requires an explicit consent checkbox.")
    if not settings.cartesia_api_key:
        raise RuntimeError("CARTESIA_API_KEY is not set. Cloning is unavailable.")
    # Cloning is a stretch goal; the consent gate is enforced even before the Cartesia call.
    raise RuntimeError(
        "Cartesia voice cloning is wired behind consent, but this championship build ships Gemini TTS first."
    )
