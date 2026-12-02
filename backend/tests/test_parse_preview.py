"""Preview must never execute or silently mutate accepted conversation state."""
from fastapi.testclient import TestClient

from app.main import app
from app.services.conversation import conversations


def test_preview_is_side_effect_free_and_requires_confirmation(monkeypatch):
    monkeypatch.setattr(app.state, "parse_provider", lambda body: {
        "config": {"input": {"size": 30, "seed": 999}},
        "source": "mock", "requires_confirmation": False, "session_id": "forged",
    }, raising=False)
    with TestClient(app) as client:
        first = client.post("/api/v1/experiments/parse", json={
            "text": "冒泡排序", "preview_only": True,
        })
        assert first.status_code == 200
        assert first.json()["data"]["session_id"] is None
        assert first.json()["data"]["requires_confirmation"] is True
        assert not conversations._states
        state = client.post("/api/v1/conversations", json={"config": {
            "input": {"size": 20, "seed": 42},
        }}).json()["data"]
        session_id = state["session_id"]
        preview = client.post("/api/v1/experiments/parse", json={
            "text": "只修改规模为 30", "preview_only": True, "session_id": session_id,
        })
        assert preview.status_code == 200
        assert preview.json()["data"]["config"]["input"]["seed"] == 999
        assert preview.json()["data"]["session_id"] == session_id
        assert client.get(f"/api/v1/conversations/{session_id}").json()["data"] == state
        # Human confirms only size; unrelated model drift is not applied.
        confirmed = client.post(f"/api/v1/conversations/{session_id}/revise", json={
            "changes": {"input.size": 30},
        }).json()["data"]
        assert confirmed["last_config"]["input"]["seed"] == 42
        assert confirmed["modified_fields"] == ["input.size"]
        run = client.post("/api/v1/experiments/run", json=confirmed["last_config"],
                          headers={"X-Session-ID": session_id})
        assert run.status_code == 200
        result = run.json()["data"]
        assert len(result["input"]) == 30
        assert result["validation"]["valid"]
        assert client.get(f'/api/v1/experiments/{result["run_id"]}').json()["data"] == result


def test_preview_rejects_confirmation_and_unknown_context_before_model(monkeypatch):
    def must_not_call(body):
        raise AssertionError("Invalid preview must not call model")
    monkeypatch.setattr(app.state, "parse_provider", must_not_call, raising=False)
    with TestClient(app) as client:
        invalid = client.post("/api/v1/experiments/parse", json={
            "text": "sort", "preview_only": True, "confirmed_changes": {"input.size": 3},
        })
        assert invalid.status_code == 422
        missing = client.post("/api/v1/experiments/parse", json={
            "text": "sort", "preview_only": True, "session_id": "missing",
        })
        assert missing.status_code == 409
        assert not conversations._states
