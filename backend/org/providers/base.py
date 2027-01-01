"""Shared types for AI providers."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional


class ProviderError(RuntimeError):
    """User-facing provider failure."""


class RateLimitError(ProviderError):
    """Provider rate limit or quota exhaustion."""


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class ModelTurn:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    raw: Any = None


@dataclass
class AnalysisResult:
    summary: str
    tags: list[str]
    quality: str
    transcript: list[dict[str, Any]]
    segments: list[dict[str, Any]]
    voiceover_lines: list[str]
    keep_audio: bool
    suggested_uses: list[str]
    video_type: str
    input_tokens: int = 0
    output_tokens: int = 0


class AIProvider(ABC):
    name: str = "base"
    model: str = ""

    @abstractmethod
    def analyze_clip(
        self,
        *,
        video_path: Path,
        transcript: list[dict[str, Any]],
        frames: list[tuple[float, Path]],
        clip_kind: str,
        event_name: str,
        event_date: str,
        filename: str,
    ) -> AnalysisResult:
        raise NotImplementedError

    @abstractmethod
    def complete_with_tools(
        self,
        *,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        purpose: str,
    ) -> ModelTurn:
        raise NotImplementedError

    @abstractmethod
    def write_copy(self, prompt: str, purpose: str) -> tuple[str, int, int]:
        raise NotImplementedError

    def synthesize_speech(self, text: str, voice: str = "Kore") -> Optional[bytes]:
        return None
