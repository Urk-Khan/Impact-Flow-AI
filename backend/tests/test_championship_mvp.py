"""Championship MVP flow tests. Always run in mock/offline AI mode."""
import io
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

os.environ["AI_PROVIDER"] = "mock"
os.environ["AI_MOCK"] = "1"
os.environ["SKIP_REMOTION"] = "1"
os.environ["GENERATE_SAMPLE_LIBRARY"] = "1"
os.environ["PREANALYSE_ON_STARTUP"] = "0"
os.environ["DATA_DIR"] = str(Path("/tmp/impactflow-mvp-test"))
os.environ.pop("APP_PASSWORD", None)

from backend.org.config import settings  # noqa: E402
from backend.org import db  # noqa: E402
from backend.org.bootstrap import bootstrap  # noqa: E402
from backend.org.content import CalendarRequired, create_static_post  # noqa: E402
from backend.org.review import ReviewError, schedule  # noqa: E402
from backend.org.spend import SpendCapExceeded, record_usage, total_spend_usd  # noqa: E402
from backend.api.app import app  # noqa: E402


@pytest.fixture(scope="module")
def prepared():
    data_dir = Path(os.environ["DATA_DIR"])
    if data_dir.exists():
        import shutil

        shutil.rmtree(data_dir)
    db.reset_connection()
    bootstrap()
    from backend.org.analysis import preanalyse_library

    preanalyse_library()
    return data_dir


@pytest.fixture
def client(prepared):
    return TestClient(app)


def test_library_labelled_and_analysed(client):
    res = client.get("/api/org/library")
    assert res.status_code == 200
    data = res.json()
    assert data["label"] == "Sample library - simulates Google Drive"
    videos = [m for m in data["media"] if m["folder"] == "raw_data" and m["media_type"] == "video"]
    assert len(videos) >= 6
    analysed = [m for m in videos if m.get("analysis")]
    assert len(analysed) == len(videos)
    assert all(m.get("analysis_source") == "precomputed" for m in analysed)


def test_duplicate_hash_skips_reanalysis(client, prepared):
    lib = client.get("/api/org/library").json()
    clip = next(m for m in lib["media"] if m["folder"] == "raw_data" and m["media_type"] == "video")
    path = Path(settings.library_dir) / clip["rel_path"]
    with path.open("rb") as fh:
        res = client.post(
            "/api/org/library/upload",
            files={"file": (clip["filename"], fh, "video/mp4")},
            data={"event_folder": "Live Upload 2026-12-31"},
        )
    assert res.status_code == 200
    body = res.json()
    assert body.get("duplicate") is True
    assert "already analysed" in (body.get("message") or "").lower() or body.get("analysis")


def test_calendar_required_before_content(prepared):
    from backend.org.review import reset_demo

    reset_demo()
    with pytest.raises(CalendarRequired):
        create_static_post()
    # restore calendar via agent in later test; recreate analysis state is kept
    bootstrap()
    from backend.org.analysis import preanalyse_library

    preanalyse_library()


def test_agent_calendar_create_review_schedule(client):
    goal = (
        "Plan next week's content for our launch event. Use mostly existing footage, "
        "include reels and static posts, and avoid repeating clips."
    )
    run = client.post("/api/org/agent/run", json={"goal": goal})
    assert run.status_code == 200, run.text
    body = run.json()
    assert body.get("id")
    busy = client.post("/api/org/agent/run", json={"goal": goal})
    assert busy.status_code in {200, 409}
    for _ in range(90):
        body = client.get(f"/api/org/agent/{body['id']}").json()
        if body.get("status") != "running":
            break
        import time
        time.sleep(0.5)
    assert body["status"] in {"waiting_for_approval", "stopped"}
    kinds = [s["kind"] for s in body["steps"]]
    assert "tool" in kinds
    assert "result" in kinds
    cal = client.get("/api/org/calendar").json()
    assert len(cal.get("items") or []) >= 5
    content = client.get("/api/org/content").json()["items"]
    assert any(i["format"] == "static" for i in content)
    assert any(i["format"] == "reel" for i in content)
    draft = next(i for i in content if i["status"] == "awaiting_approval")
    blocked = client.post(f"/api/org/content/{draft['id']}/schedule")
    assert blocked.status_code == 400
    rejected = client.post(
        f"/api/org/content/{draft['id']}/reject",
        json={"comment": "Use a different clip."},
    )
    assert rejected.status_code == 200, rejected.text
    revise_id = rejected.json()["run"]["id"]
    for _ in range(90):
        revise_run = client.get(f"/api/org/agent/{revise_id}").json()
        if revise_run.get("status") != "running":
            break
        import time
        time.sleep(0.5)
    items = client.get("/api/org/content").json()["items"]
    replacement = next(i for i in items if i["status"] == "awaiting_approval")
    approved = client.post(f"/api/org/content/{replacement['id']}/approve")
    assert approved.status_code == 200
    scheduled = client.post(f"/api/org/content/{replacement['id']}/schedule")
    assert scheduled.status_code == 200
    assert "not published" in scheduled.json().get("schedule_label", "").lower()


def test_reset_keeps_analysis(client):
    before = client.get("/api/org/library").json()
    analysed_before = [m["id"] for m in before["media"] if m.get("analysis")]
    res = client.post("/api/org/reset")
    assert res.status_code == 200
    after = client.get("/api/org/library").json()
    analysed_after = [m["id"] for m in after["media"] if m.get("analysis")]
    assert set(analysed_before) == set(analysed_after)
    assert client.get("/api/org/calendar").json().get("items") == []


def test_spend_cap_blocks_paid_calls(monkeypatch):
    monkeypatch.setenv("AI_SPEND_CAP_USD", "0.0000001")
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    record_usage("gemini", "gemini-3.5-flash-lite", "test", 1000, 1000)
    from backend.org.spend import assert_budget_available

    with pytest.raises(SpendCapExceeded):
        assert_budget_available("gemini")
    assert total_spend_usd() > 0


def test_password_protects_api(monkeypatch, prepared):
    monkeypatch.setenv("APP_PASSWORD", "judge-test-password")
    # settings reads env live
    client = TestClient(app)
    denied = client.get("/api/org/library")
    assert denied.status_code == 401
    login = client.post("/api/auth/login", json={"password": "judge-test-password"})
    assert login.status_code == 200
    ok = client.get("/api/org/library")
    assert ok.status_code == 200
    health = client.get("/api/health")
    assert health.status_code == 200


def test_dashboard_home(client):
    res = client.get("/")
    assert res.status_code == 200
    assert "ImpactFlow AI" in res.text
    assert "Sample library - simulates Google Drive" in res.text
    assert "Innoventix Hub team" in res.text
