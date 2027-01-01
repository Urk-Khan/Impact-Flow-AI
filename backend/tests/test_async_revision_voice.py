"""Async agent runs, headline revisions, and consent-gated cloning."""
import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

os.environ["AI_PROVIDER"] = "mock"
os.environ["AI_MOCK"] = "1"
os.environ["SKIP_REMOTION"] = "1"
os.environ["GENERATE_SAMPLE_LIBRARY"] = "1"
os.environ["PREANALYSE_ON_STARTUP"] = "0"
os.environ["DATA_DIR"] = str(Path("/tmp/impactflow-async-test"))
os.environ.pop("APP_PASSWORD", None)

from backend.api.app import app
from backend.org import db
from backend.org.bootstrap import bootstrap
from backend.org.analysis import preanalyse_library
from backend.org.tools import _quoted_text, _revise_draft


def _wait(client, run_id):
    body = {"id": run_id, "status": "running"}
    for _ in range(90):
        body = client.get(f"/api/org/agent/{run_id}").json()
        if body.get("status") != "running":
            return body
        time.sleep(0.4)
    return body


@pytest.fixture(scope="module")
def client():
    data_dir = Path(os.environ["DATA_DIR"])
    if data_dir.exists():
        import shutil
        shutil.rmtree(data_dir)
    db.reset_connection()
    bootstrap()
    preanalyse_library()
    return TestClient(app)


def test_agent_run_returns_immediately_and_blocks_duplicates(client):
    started = time.time()
    res = client.post("/api/org/agent/run", json={"goal": "Plan next week's content with reels and static posts."})
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "running" or body.get("id")
    assert time.time() - started < 5
    second = client.post("/api/org/agent/run", json={"goal": "Plan next week's content again please."})
    # The first mock run can finish quickly; a second start is allowed only after it stops.
    if body.get("status") == "running":
        assert second.status_code == 409
    done = _wait(client, body["id"])
    assert done["status"] in {"waiting_for_approval", "stopped", "failed"}


def test_revision_keeps_quoted_headline(client):
    items = client.get("/api/org/content").json()["items"]
    draft = next((i for i in items if i["status"] == "awaiting_approval"), None)
    if draft is None:
        run = client.post("/api/org/agent/run", json={"goal": "Plan next week's content with reels and static posts."}).json()
        _wait(client, run["id"])
        items = client.get("/api/org/content").json()["items"]
        draft = next(i for i in items if i["status"] == "awaiting_approval")
    comment = 'change the headline to exactly "Practice Your Workflow Together"'
    assert _quoted_text(comment) == "Practice Your Workflow Together"
    rejected = client.post(f"/api/org/content/{draft['id']}/reject", json={"comment": comment})
    assert rejected.status_code == 200, rejected.text
    _wait(client, rejected.json()["run"]["id"])
    revised = [i for i in client.get("/api/org/content").json()["items"] if i.get("revision_of") == draft["id"]]
    assert revised
    assert revised[-1]["headline"] == "Practice Your Workflow Together"


def test_clone_requires_consent(client):
    denied = client.post("/api/org/voice", json={"text": "Hello", "clone": True, "consent": False})
    assert denied.status_code == 403
    allowed = client.post("/api/org/voice", json={"text": "Hello", "clone": True, "consent": True, "media_id": "missing"})
    # Mock mode accepts consent and returns a labelled mock clone without calling Cartesia.
    assert allowed.status_code == 200
    assert allowed.json()["provider"] == "mock"
    assert "Mock clone" in allowed.json()["label"]
