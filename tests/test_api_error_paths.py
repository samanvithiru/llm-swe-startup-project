"""HTTP behavior for malformed routines and failed AI responses."""
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from app.ai_requirements import validate_ai_requirements
from app.gemini_request import get_gemini_requirements
import app.openai_request as openai_request
import app.server as server


def source():
    return {"stage": {"width": 12, "height": 8}, "formations": [{
        "name": "Opening", "dancers": [
            {"id": "A", "x": 2, "y": 4}, {"id": "B", "x": 6, "y": 4}
        ]
    }]}


def test_home_serves_the_application():
    response = TestClient(server.app).get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert 'id="pdf-upload"' in response.text


@pytest.mark.parametrize("url", ["/api/repair", "/api/repair-ai"])
@pytest.mark.parametrize("failure", ["missing_stage", "outside", "unknown_dancer"])
def test_repair_routes_reject_bad_sources(url, failure):
    routine = source()
    missing = "A"
    if failure == "missing_stage":
        del routine["stage"]
    elif failure == "outside":
        routine["formations"][0]["dancers"][0]["x"] = 99
    else:
        missing = "Unknown"
    response = TestClient(server.app).post(url, json={
        "routine": routine, "missing": missing, "instruction": "Preserve symmetry"
    })
    assert response.status_code == (422 if failure == "outside" else 400)
    assert response.json()["detail"]


def test_invalid_interpreted_requirements_are_reported_as_a_bad_request(monkeypatch):
    monkeypatch.setattr(server, "get_ai_requirements", lambda _: {"primary_priority": "unsupported"})
    response = TestClient(server.app).post("/api/repair-ai", json={
        "routine": source(), "missing": "A", "instruction": "Preserve symmetry"
    })
    assert response.status_code == 400
    assert "required fields" in response.json()["detail"]


@pytest.mark.parametrize("update,message", [
    ({"secondary_priorities": "symmetry"}, "secondary AI priority"),
    ({"constraints": []}, "must be an object"),
])
def test_requirement_structure_is_validated(update, message):
    with pytest.raises(ValueError, match=message):
        validate_ai_requirements({
            "primary_priority": "symmetry", "secondary_priorities": [], "constraints": {}, **update
        })


def test_empty_advanced_instruction_fails_before_contacting_gemini():
    with pytest.raises(ValueError, match="enter a repair instruction"):
        get_gemini_requirements("  ")


def test_openai_default_client_uses_sdk_boundary(monkeypatch):
    calls = []
    client = SimpleNamespace(responses=SimpleNamespace(create=lambda **kwargs: (
        calls.append(kwargs) or SimpleNamespace(output_text='{"preference":"minimize_changes"}')
    )))
    monkeypatch.setattr(openai_request, "OpenAI", lambda: client)
    assert openai_request.get_ai_preference("Move fewer dancers") == {"preference": "minimize_changes"}
    assert calls[0]["input"] == "Move fewer dancers"
