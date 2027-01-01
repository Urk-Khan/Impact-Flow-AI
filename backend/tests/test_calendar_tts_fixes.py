"""Calendar date/format guards and TTS request shape."""
import os
from datetime import date, timedelta
from pathlib import Path

import pytest

os.environ.setdefault("AI_PROVIDER", "mock")
os.environ.setdefault("DATA_DIR", str(Path("/tmp/impactflow-calendar-tts")))

from backend.org.calendar import normalize_format, save_weekly_calendar, target_week
from backend.org import db
from backend.org.providers.gemini import GeminiProvider
from backend.org.tts import synthesize_with_fallback


@pytest.fixture(autouse=True)
def _db(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    db.reset_connection()
    db.connect()
    yield
    db.reset_connection()


def test_normalize_format_case_insensitive():
    assert normalize_format("Reel") == "reel"
    assert normalize_format("REELS") == "reel"
    assert normalize_format("video") == "reel"
    assert normalize_format("Static") == "static"
    assert normalize_format("post") == "static"
    assert normalize_format("image") == "static"


def test_calendar_rejects_past_dates():
    past = (date.today() - timedelta(days=10)).isoformat()
    with pytest.raises(ValueError, match="past"):
        save_weekly_calendar(
            {
                "week_start": past,
                "items": [{"date": past, "format": "Reel", "caption": "old"}],
            }
        )


def test_calendar_defaults_to_next_week_and_normalizes_reel():
    start, end = target_week()
    cal = save_weekly_calendar(
        {
            "items": [
                {"day_offset": 0, "format": "Reel", "caption": "one"},
                {"day_offset": 1, "format": "static post", "caption": "two"},
            ]
        }
    )
    assert cal["week_start"] == start.isoformat()
    assert cal["items"][0]["format"] == "reel"
    assert cal["items"][1]["format"] == "static"
    assert cal["items"][0]["date"] >= date.today().isoformat()
    assert cal["items"][0]["date"] <= end.isoformat()


def test_gemini_tts_client_uses_v1beta(monkeypatch):
    calls = []

    class FakeClient:
        def __init__(self, api_key=None, http_options=None):
            calls.append(http_options)

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import google.genai as genai

    monkeypatch.setattr(genai, "Client", FakeClient)
    GeminiProvider()
    assert {"api_version": "v1beta"} in calls


def test_mock_voice_endpoint_saves_playable_wav(monkeypatch, tmp_path):
    monkeypatch.setenv("AI_PROVIDER", "mock")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    result = synthesize_with_fallback("Hello from the sample library.")
    assert result["ok"] is True
    assert result["provider"] == "mock"
    assert result["url"].startswith("/api/org/voice/")
    wav = tmp_path / "voice" / f"{result['voice_id']}.wav"
    assert wav.exists() and wav.stat().st_size > 44
