import json

import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch

from jobhunt.app import create_app


@pytest.fixture
def client(tmp_path):
    app = create_app(data_dir=tmp_path)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def app_id(client):
    client.put("/api/profile", json={
        "basics": {"name": "Test User"},
        "experiences": [], "education": [], "skills": [],
    })
    from jobhunt.core.scanner import JobService
    job = JobService(client.app.state.db).create_job({
        "title": "Dev", "company": "Co", "jd_text": "Python dev", "source": "manual",
    })
    resp = client.post("/api/apply/applications", json={"job_id": job["id"]})
    return resp.json()["id"]


class FakeStreamLLM:
    def __init__(self, chunks):
        self._chunks = chunks

    async def complete(self, messages, model=None):
        return "".join(self._chunks)

    async def stream(self, messages, model=None):
        for c in self._chunks:
            yield c


def _parse_sse(text):
    events = []
    for frame in text.strip().split("\n\n"):
        lines = frame.split("\n")
        events.append((lines[0].removeprefix("event: "),
                       json.loads(lines[1].removeprefix("data: "))))
    return events


def test_generate_stream_resume(client, app_id):
    latex_chunks = ["\\documentclass{article}", "\\begin{document}Hi\\end{document}"]
    with patch("jobhunt.api.apply.get_provider") as mock_get:
        mock_get.return_value = FakeStreamLLM(latex_chunks)
        resp = client.post(
            f"/api/apply/applications/{app_id}/generate/resume",
            json={"stream": True},
        )

    assert resp.status_code == 200
    events = _parse_sse(resp.text)
    deltas = "".join(d["text"] for ev, d in events if ev == "delta")
    assert deltas == "".join(latex_chunks)
    done = [d for ev, d in events if ev == "done"][0]
    assert done["document"]["doc_type"] == "resume"
    # document persisted
    detail = client.get(f"/api/apply/applications/{app_id}").json()
    assert len(detail["documents"]) == 1
    assert detail["documents"][0]["latex_source"] == "".join(latex_chunks)


def test_generate_non_stream_unchanged(client, app_id):
    with patch("jobhunt.api.apply.get_provider") as mock_get:
        mock_get.return_value = FakeStreamLLM(["\\documentclass{article}X"])
        resp = client.post(
            f"/api/apply/applications/{app_id}/generate/cover_letter", json={},
        )
    assert resp.status_code == 200
    assert resp.json()["doc_type"] == "cover_letter"


def test_generate_stream_invalid_doc_type(client, app_id):
    resp = client.post(
        f"/api/apply/applications/{app_id}/generate/portfolio",
        json={"stream": True},
    )
    assert resp.status_code == 400
