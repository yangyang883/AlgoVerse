import pytest
from fastapi.testclient import TestClient

from app.ai import errors
from app.ai.planner import ParseOutcome
from app.ai.provider import ProviderConfig
from app.main import app
from app.schemas.models import ExperimentConfig
from app.services import ai_parse


def test_planner_mock_parse_run_and_sqlite_lookup(monkeypatch):
    config = ExperimentConfig.model_validate({"input": {"values": [3, 1, 2]}})

    def fixed_parse(text, **kwargs):
        assert text == "请用冒泡排序把 3、1、2 从小到大排序。"
        assert kwargs["request_id"]
        return ParseOutcome(status="ok", config=config, source="mock")

    monkeypatch.setattr(ai_parse.planner, "parse", fixed_parse)
    with TestClient(app) as client:
        parsed = client.post("/api/v1/experiments/parse", json={
            "text": "请用冒泡排序把 3、1、2 从小到大排序。",
        })
        assert parsed.status_code == 200
        payload = parsed.json()
        assert payload["request_id"] == parsed.headers["X-Request-ID"]
        assert payload["data"]["source"] == "mock"
        assert payload["data"]["requires_confirmation"] is True

        run = client.post("/api/v1/experiments/run", json=payload["data"]["config"],
                          headers={"X-Session-ID": payload["data"]["session_id"]})
        assert run.status_code == 200
        result = run.json()["data"]
        assert result["input"] == [3, 1, 2]
        assert result["output"] == [1, 2, 3]
        assert result["validation"]["valid"] is True
        assert result["trace"]
        assert result["metrics"]["comparisons"] > 0
        fetched = client.get(f"/api/v1/experiments/{result['run_id']}")
        assert fetched.status_code == 200
        assert fetched.json()["data"] == result


def test_missing_qwen_credentials_are_explicit(monkeypatch):
    monkeypatch.setattr(ProviderConfig, "from_env", classmethod(
        lambda cls: ProviderConfig(base_url="", model="", api_key=None)))
    with TestClient(app) as client:
        response = client.post("/api/v1/experiments/parse", json={"text": "冒泡排序"})
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "MODEL_UNAVAILABLE"
        assert response.json()["request_id"] == response.headers["X-Request-ID"]


def test_planner_timeout_is_not_reported_as_success(monkeypatch):
    monkeypatch.setattr(ai_parse.planner, "parse", lambda *args, **kwargs: ParseOutcome(
        status="error", error_code=errors.REQUEST_TIMEOUT, source="qwen"))
    with TestClient(app) as client:
        response = client.post("/api/v1/experiments/parse", json={"text": "冒泡排序"})
        assert response.status_code == 504
        assert response.json()["error"]["code"] == "MODEL_TIMEOUT"


@pytest.mark.parametrize("code", [
    errors.HTTP_ERROR, errors.INVALID_JSON, errors.SCHEMA_INVALID,
    errors.UNKNOWN_ALGORITHM, errors.UNKNOWN_FIELD,
])
def test_planner_errors_keep_distinct_codes(monkeypatch, caplog, code):
    monkeypatch.setattr(ai_parse.planner, "parse", lambda *args, **kwargs: ParseOutcome(
        status="error", error_code=code, source="qwen"))
    with TestClient(app) as client:
        response = client.post("/api/v1/experiments/parse", json={"text": "冒泡排序"})
        assert response.status_code == (503 if code == errors.HTTP_ERROR else 422)
        assert response.json()["error"]["code"] == (
            "MODEL_UNAVAILABLE" if code == errors.HTTP_ERROR else "VALIDATION_ERROR")
        assert response.json()["request_id"] == response.headers["X-Request-ID"]
        assert code in caplog.text


@pytest.mark.parametrize(("status", "provider_code", "http_status", "public_code"), [
    ("needs_clarification", errors.AMBIGUOUS_INPUT, 409, "CONTEXT_CONFLICT"),
    ("error", errors.SCHEMA_INVALID, 422, "VALIDATION_ERROR"),
    ("error", errors.HTTP_ERROR, 503, "MODEL_UNAVAILABLE"),
    ("error", errors.REQUEST_TIMEOUT, 504, "MODEL_TIMEOUT"),
])
def test_planner_failure_public_envelope_excludes_model_details(
    monkeypatch, status, provider_code, http_status, public_code,
):
    monkeypatch.setattr(ai_parse.planner, "parse", lambda *args, **kwargs: ParseOutcome(
        status=status, error_code=provider_code, error_message="provider-request-secret",
        raw_model_output="private-model-output", source="qwen",
    ))
    with TestClient(app) as client:
        response = client.post("/api/v1/experiments/parse", json={"text": "冒泡排序"})
    payload = response.json()
    assert response.status_code == http_status
    assert payload["data"] is None
    assert payload["error"]["code"] == public_code
    assert payload["request_id"] == response.headers["X-Request-ID"]
    assert payload["request_id"]
    assert "E-" not in response.text
    assert "provider-request-secret" not in response.text
    assert "private-model-output" not in response.text
