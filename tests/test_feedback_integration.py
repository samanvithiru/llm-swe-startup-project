"""Feedback API storage, conflicts and retry behavior in the active process."""
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from app.server import app


def test_feedback_survives_new_clients_and_rejects_conflicting_reasons(tmp_path, monkeypatch):
    monkeypatch.setenv("FORMATIONRESCUE_FEEDBACK_DB", str(tmp_path / "nested" / "feedback.sqlite3"))
    payload = {"request_id": "g1", "candidate_id": "c1", "decision": "approved", "reason": "Clear spacing"}
    with TestClient(app) as client:
        first = client.post("/api/feedback", json=payload)
        assert first.status_code == 201
        conflict = client.post("/api/feedback", json={**payload, "reason": "Different reason"})
        assert conflict.status_code == 409
    with TestClient(app) as client:
        repeated = client.post("/api/feedback", json=payload)
        assert repeated.status_code == 200
        assert repeated.json() == first.json()


def test_simultaneous_feedback_retries_create_only_one_record(tmp_path, monkeypatch):
    monkeypatch.setenv("FORMATIONRESCUE_FEEDBACK_DB", str(tmp_path / "feedback.sqlite3"))
    payload = {"request_id": "g1", "candidate_id": "c1", "decision": "rejected"}

    def submit(_):
        with TestClient(app) as client:
            response = client.post("/api/feedback", json=payload)
            return response.status_code, response.json()

    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(submit, range(4)))
    assert [status for status, _ in responses].count(201) == 1
    assert [status for status, _ in responses].count(200) == 3
    assert len({body["feedback_id"] for _, body in responses}) == 1
