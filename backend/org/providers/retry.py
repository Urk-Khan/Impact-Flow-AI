"""Retry helpers for free-tier rate limits."""
from __future__ import annotations

import logging
import time
from typing import Callable, TypeVar

from backend.org.providers.base import ProviderError, RateLimitError

logger = logging.getLogger("impactflow.providers")
T = TypeVar("T")


def is_rate_limit(exc: Exception) -> bool:
    text = str(exc).lower()
    markers = ("429", "rate limit", "resource exhausted", "quota", "too many requests")
    return any(m in text for m in markers)


def is_transient(exc: Exception) -> bool:
    text = str(exc).lower()
    markers = (
        "429",
        "503",
        "rate limit",
        "resource exhausted",
        "quota",
        "too many requests",
        "unavailable",
        "high demand",
        "try again",
    )
    return any(m in text for m in markers)


def with_backoff(fn: Callable[[], T], *, attempts: int = 4, purpose: str = "ai") -> T:
    delay = 2.0
    last: Exception | None = None
    for i in range(attempts):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001
            last = exc
            if is_transient(exc) and i < attempts - 1:
                logger.warning("Transient AI error during %s (attempt %s/%s): %s", purpose, i + 1, attempts, exc)
                time.sleep(delay)
                delay *= 2
                continue
            if is_rate_limit(exc):
                raise RateLimitError(
                    "The AI provider hit a free-tier rate limit. Wait a minute and try again. "
                    "No fake result was substituted."
                ) from exc
            if is_transient(exc):
                raise RateLimitError(
                    "The AI provider is temporarily unavailable. Wait a minute and try again. "
                    "No fake result was substituted."
                ) from exc
            raise ProviderError(f"AI provider error during {purpose}: {exc}") from exc
    raise ProviderError(f"AI provider error during {purpose}: {last}")
