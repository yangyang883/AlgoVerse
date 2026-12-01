import json

from fastapi.testclient import TestClient

from app.ai import errors
from app.ai.planner import ParseOutcome
from app.db.experiments import load_result
from app.main import app
from app.services import ai_parse, tool_orchestration


def _events(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_successful_tool_audit_links_request_run_and_sqlite(tmp_path, monkeypatch):
    path = tmp_path / "audit.jsonl"
    monkeypatch.setenv("ALGOVERSE_AUDIT_PATH", str(path))
    monkeypatch.setenv("ALGOVERSE_DB_PATH", str(tmp_path / "runs.db"))
    with TestClient(app) as client:
        response = client.post("/api/v1/tools/execute", json={
            "calls": [{"tool_name": "run_experiment", "config": {
                "algorithm": "bubble_sort", "input": {"values": [3, 1, 2]},
            }}],
        })
    assert response.status_code == 200
    request_id = response.json()["request_id"]
    run_id = response.json()["data"]["runs"][0]["run_id"]
    events = [event for event in _events(path) if event["request_id"] == request_id]
    assert {"request", "tool_validation", "tool_execution", "response"}.issubset(
        {event["stage"] for event in events})
    assert any(event["run_id"] == run_id and event["status"] == "completed"
               for event in events)
    assert load_result(run_id).output == [1, 2, 3]
    assert all("model_version" in event and "prompt_version" in event
               and "duration_ms" in event for event in events)


def test_failure_audit_never_records_sensitive_inputs(tmp_path, monkeypatch):
    path = tmp_path / "audit.jsonl"
    secret = "sk-SYNTHETIC-SECRET-DO-NOT-RECORD"
    monkeypatch.setenv("ALGOVERSE_AUDIT_PATH", str(path))
    monkeypatch.setenv("ALGOVERSE_DB_PATH", str(tmp_path / "runs.db"))
    with TestClient(app, raise_server_exceptions=False) as client:
        rejected = client.post("/api/v1/tools/execute", json={
            "session_id": secret,
            "calls": [{"tool_name": secret, "config": {"input": {"values": [3, 1, 2]}}}],
        })
        assert rejected.status_code == 422
        monkeypatch.setattr(ai_parse.planner, "parse", lambda *args, **kwargs: ParseOutcome(
            status="error", error_code=errors.REQUEST_TIMEOUT,
            error_message=secret, raw_model_output=secret,
        ))
        provider = client.post("/api/v1/experiments/parse", json={"text": secret})
        assert provider.status_code == 504

        def fail_save(_result):
            raise RuntimeError(secret)

        monkeypatch.setattr(tool_orchestration, "save_result", fail_save)
        storage = client.post("/api/v1/tools/execute", json={
            "calls": [{"tool_name": "run_experiment", "config": {
                "input": {"values": [3, 1, 2]}}}],
        })
        assert storage.status_code == 500
    content = path.read_text(encoding="utf-8")
    assert secret not in content
    assert secret not in rejected.text + provider.text + storage.text
    assert "Authorization" not in content and "Cookie" not in content
    events = _events(path)
    assert any(event["stage"] == "tool_validation" and event["status"] == "rejected"
               for event in events)
    assert any(event["stage"] == "planner" and event["error_code"] == "MODEL_TIMEOUT"
               for event in events)
    assert any(event["stage"] == "persistence" and event["error_code"] == "STORAGE_FAILED"
               for event in events)
    assert not any(event["stage"] == "tool_execution" and event["status"] == "completed"
                   for event in events)
