import json

import pytest
from fastapi.testclient import TestClient

from app.ai import errors
from app.ai.planner import ParseOutcome
from app.main import app
from app.schemas.models import ExperimentConfig
from app.services import ai_parse


@pytest.mark.parametrize("enabled, expected_status", [(False, 200), (True, 422)])
def test_exe_0005_keeps_sorting_and_animation_limits_separate(tmp_path, monkeypatch, enabled, expected_status):
    monkeypatch.setenv("ALGOVERSE_DB_PATH", str(tmp_path / "runs.db"))
    config = {"input": {"size": 100, "seed": 7}, "visualization": {"enabled": enabled}}
    with TestClient(app) as client:
        response = client.post("/api/v1/experiments/run", json=config)
    assert response.status_code == expected_status
    assert response.headers["X-Request-ID"] == response.json()["request_id"]
    if enabled:
        assert "disable visualization" in response.text
    else:
        result = response.json()["data"]
        assert len(result["input"]) == 100
        assert result["output"] == sorted(result["input"])
        assert result["trace"] == []


def test_model_proposal_requires_explicit_execution_and_report_uses_sqlite(tmp_path, monkeypatch):
    monkeypatch.setenv("ALGOVERSE_DB_PATH", str(tmp_path / "runs.db"))
    config = ExperimentConfig.model_validate({"algorithm": "quick_sort", "input": {"values": [8, 3, 5, 1, 9]}})
    monkeypatch.setattr(ai_parse.planner, "parse", lambda *args, **kwargs: ParseOutcome(
        status="ok", source="mock", config=config, tool_suggestions=[
            {"tool": "run_registered_algorithm", "arguments": {"algorithm": "quick_sort"}},
        ],
    ))
    with TestClient(app) as client:
        parsed = client.post("/api/v1/experiments/parse", json={"text": "快速排序"}).json()["data"]
        assert not (tmp_path / "runs.db").exists()
        plan = {"session_id": parsed["session_id"], "calls": parsed["tool_proposals"]}
        run = client.post("/api/v1/tools/execute", json=plan).json()["data"]["runs"][0]
        assert run["output"] == [1, 3, 5, 8, 9]
        report = client.get(f"/api/v1/experiments/{run['run_id']}/report")
        assert report.json()["data"]["run"] == run
        assert run["run_id"] in report.json()["data"]["explanation"]
        assert client.get("/api/v1/experiments/missing/report").status_code == 404


def test_local_revision_preview_leaves_session_config_unchanged():
    with TestClient(app) as client:
        session = client.post("/api/v1/conversations", json={"config": {}}).json()["data"]
        sid = session["session_id"]
        preview = client.post("/api/v1/experiments/parse", json={"text": "再把规模改成 30", "session_id": sid})
        assert preview.status_code == 200
        suggested = preview.json()["data"]
        assert suggested["suggested_changes"] == {"input.size": 30}
        assert suggested["config"] == session["last_config"]
        revision = client.post(f"/api/v1/conversations/{sid}/revise", json={
            "changes": suggested["suggested_changes"],
        })
        assert revision.json()["data"]["last_config"]["input"]["size"] == 30


@pytest.mark.parametrize("suggestion", [
    {"tool": "unknown_tool", "arguments": {}},
    {"tool": "run_registered_algorithm", "arguments": {"unexpected": True}},
])
def test_service_rejects_invalid_model_suggestions(tmp_path, monkeypatch, suggestion):
    monkeypatch.setenv("ALGOVERSE_DB_PATH", str(tmp_path / "runs.db"))
    monkeypatch.setattr(ai_parse.planner, "parse", lambda *_args, **_kwargs: ParseOutcome(
        status="ok", source="mock", config=ExperimentConfig(), tool_suggestions=[suggestion],
    ))
    with TestClient(app) as client:
        response = client.post("/api/v1/experiments/parse", json={"text": "sort"})
    assert response.status_code == 422
    assert response.headers["X-Request-ID"] == response.json()["request_id"]
    assert not (tmp_path / "runs.db").exists()

@pytest.mark.parametrize(("model_output", "category"), [
    ("not JSON MODEL_BODY_MARKER", errors.INVALID_JSON),
    ('{"status":"ok","config":{"algorithm":"bubble_sort","input":{"size":-1}}}', errors.SCHEMA_INVALID),
    ('{"status":"ok","tool_suggestions":[{"tool":"MODEL_BODY_MARKER"}]}', errors.UNKNOWN_TOOL),
])
def test_parse_failure_persists_only_safe_category(tmp_path, monkeypatch, model_output, category):
    path = tmp_path / "audit.jsonl"
    monkeypatch.setenv("ALGOVERSE_AUDIT_PATH", str(path))
    parse = ai_parse.planner.parse
    monkeypatch.setattr(ai_parse.planner, "parse", lambda text, **kwargs: parse(
        text, **kwargs, tool_fn=lambda *_: model_output,
    ))
    with TestClient(app) as client:
        response = client.post("/api/v1/experiments/parse", json={"text": "PRIVATE_PROMPT_MARKER"},
                               headers={"Authorization": "Bearer PRIVATE_KEY_MARKER"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    rid = response.headers["X-Request-ID"]
    assert response.json()["request_id"] == rid
    audit = path.read_text(encoding="utf8")
    for marker in ("PRIVATE_PROMPT_MARKER", "PRIVATE_KEY_MARKER", "MODEL_BODY_MARKER"):
        assert marker not in audit
        assert marker not in response.text
    assert category not in response.text
    failed = [event for line in audit.splitlines() if (event := json.loads(line))["stage"] == "planner"]
    assert len(failed) == 1
    assert failed[0]["request_id"] == rid
    assert failed[0]["planner_code"] == category

def test_parse_result_validation_does_not_echo_candidate(tmp_path, monkeypatch):
    path = tmp_path / "audit.jsonl"
    monkeypatch.setenv("ALGOVERSE_AUDIT_PATH", str(path))
    monkeypatch.setattr(app.state, "parse_provider", lambda _: {"source": "PRIVATE_MODEL_MARKER"}, raising=False)
    with TestClient(app) as client:
        response = client.post("/api/v1/experiments/parse", json={"text": "sort"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    audit = path.read_text(encoding="utf8")
    assert "PRIVATE_MODEL_MARKER" not in audit + response.text
    assert errors.SCHEMA_INVALID not in response.text
    events = [json.loads(line) for line in audit.splitlines()]
    failed = next(event for event in events if event["stage"] == "parse_result_validation")
    assert failed["request_id"] == response.headers["X-Request-ID"]
    assert failed["planner_code"] == errors.SCHEMA_INVALID
