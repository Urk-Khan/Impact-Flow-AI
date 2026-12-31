"""Select the configured AI provider."""
from __future__ import annotations

from backend.org.config import settings
from backend.org.providers.base import AIProvider, ProviderError
from backend.org.providers.mock import MockProvider


def get_provider() -> AIProvider:
    name = settings.ai_provider
    if name == "mock":
        return MockProvider()
    if name == "gemini":
        from backend.org.providers.gemini import GeminiProvider

        return GeminiProvider()
    if name == "openai":
        from backend.org.providers.openai_provider import OpenAIProvider

        return OpenAIProvider()
    raise ProviderError(f"Unknown AI_PROVIDER '{name}'. Use mock, gemini, or openai.")
