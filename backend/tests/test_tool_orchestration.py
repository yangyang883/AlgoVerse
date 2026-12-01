from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.experiments import ExperimentRecord, database_engine, load_result
from app.main import app
from app.schemas.models import ExperimentConfig
from app.services import tool_orchestration as tools


def _config():
    return {"algorithm": "bubble_sort", "input": {"values": [3, 1, 2], "seed": 42}}


def _count():
    with Session(database_engine()) as session:
        return session.scalar(select(func.count()).select_from(ExperimentRecord))


def test_real_tool_execution_and_lookup(tmp_path, monkeypatch):
    monkeypatch.setenv("ALGOVERSE_DB_PATH", str(tmp_path / "tools.db"))
    with TestClient(app) as client:
        config = ExperimentConfig.model_validate(_config()).model_dump(mode="json")
        started = client.post("/api/v1/conversations", json={"config": config})
        session_id = started.json()["data"]["session_id"]
        response = client.post("/api/v1/tools/execute", json={
            "session_id": session_id,
            "calls": [{"tool_name": "run_experiment", "config": config}],
        })
        assert response.status_code == 200
        assert response.json()["request_id"] == response.headers["X-Request-ID"]
        result = response.json()["data"]["runs"][0]
        assert result["output"] == [1, 2, 3]
        assert result["validation"]["valid"] is True
        assert load_result(result["run_id"]).model_dump(mode="json") == result
        assert client.get(f"/api/v1/conversations/{session_id}").json()["data"][
            "last_run_id"] == result["run_id"]
        lookup = client.post("/api/v1/tools/execute", json={
            "calls": [{"tool_name": "get_experiment", "run_id": result["run_id"]}],
        })
        assert lookup.status_code == 200
        assert lookup.json()["data"]["runs"][0] == result


def test_unknown_budget_repeat_and_invalid_arguments_have_no_side_effect(tmp_path, monkeypatch):
    monkeypatch.setenv("ALGOVERSE_DB_PATH", str(tmp_path / "rejected.db"))
    with TestClient(app) as client:
        run = {"tool_name": "run_experiment", "config": _config()}
        cases = [
            ([{"tool_name": "delete_database", "config": _config()}], 422),
            ([run] * 4, 422),
            ([run, run], 409),
            ([{"tool_name": "run_experiment", "config": {"algorithm": "heap_sort"}}], 422),
            ([{"tool_name": "run_experiment", "config": {"input": {"values": [3, "bad"]}}}], 422),
            ([{"tool_name": "run_experiment", "config": {
                "algorithm": "quick_sort", "parameters": {"pivot_strategy": "middle"}}}], 422),
            ([{"tool_name": "run_experiment", "config": _config(), "sql": "DROP TABLE experiments"}], 422),
        ]
        for calls, status in cases:
            response = client.post("/api/v1/tools/execute", json={"calls": calls})
            assert response.status_code == status
            assert response.json()["request_id"] == response.headers["X-Request-ID"]
        assert _count() == 0


def test_registry_must_agree_with_capabilities(tmp_path, monkeypatch):
    monkeypatch.setenv("ALGOVERSE_DB_PATH", str(tmp_path / "registry.db"))
    monkeypatch.setattr(tools, "is_algorithm_executable", lambda _name: False)
    with TestClient(app) as client:
        response = client.post("/api/v1/tools/execute", json={
            "calls": [{"tool_name": "run_experiment", "config": _config()}],
        })
    assert response.status_code == 422
    assert _count() == 0


def test_timeout_and_failures_never_persist_success(tmp_path, monkeypatch):
    monkeypatch.setenv("ALGOVERSE_DB_PATH", str(tmp_path / "failures.db"))
    original = tools.run_experiment
    result = original(ExperimentConfig.model_validate(_config()))
    with TestClient(app, raise_server_exceptions=False) as client:
        monkeypatch.setattr(tools, "monotonic", iter([0, 0, 11]).__next__)
        timeout = client.post("/api/v1/tools/execute", json={
            "calls": [{"tool_name": "run_experiment", "config": _config()}],
        })
        assert timeout.status_code == 504
        monkeypatch.setattr(tools, "monotonic", __import__("time").monotonic)
        monkeypatch.setattr(tools, "run_experiment", lambda _config: result.model_copy(update={
            "status": "failed", "validation": result.validation.model_copy(update={"valid": False}),
        }))
        invalid = client.post("/api/v1/tools/execute", json={
            "calls": [{"tool_name": "run_experiment", "config": _config()}],
        })
        assert invalid.status_code == 500
        monkeypatch.setattr(tools, "run_experiment", original)
        def fail_save(_result):
            raise RuntimeError("synthetic-secret")
        monkeypatch.setattr(tools, "save_result", fail_save)
        storage = client.post("/api/v1/tools/execute", json={
            "calls": [{"tool_name": "run_experiment", "config": _config()}],
        })
        assert storage.status_code == 500
        assert "synthetic-secret" not in storage.text
        assert storage.json()["request_id"] == storage.headers["X-Request-ID"]
    assert _count() == 0
