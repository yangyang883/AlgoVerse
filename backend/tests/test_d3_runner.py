from scripts import run_d3_integration as runner
from scripts.run_d3_integration import main, redact


def test_evidence_redacts_secret_and_auth_fields():
    secret = "test-secret-value"
    payload = {"nested": [{"Authorization": "Bearer " + secret,
                           "message": "echo " + secret,
                           "api_key": secret}]}
    cleaned = redact(payload, secret)
    assert secret not in str(cleaned)
    assert cleaned["nested"][0]["Authorization"] == "[REDACTED]"
    assert cleaned["nested"][0]["message"] == "echo [REDACTED]"


def test_runner_without_key_exits_before_provider_call(monkeypatch):
    monkeypatch.delenv("QWEN_API_KEY", raising=False)
    monkeypatch.setattr("sys.argv", ["run_d3_integration.py", "--run"])
    assert main() == 2


def test_failure_evidence_contains_category_only(tmp_path, monkeypatch):
    monkeypatch.setenv("QWEN_API_KEY", "test-secret-value")
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    path = runner.save_failure("TIMEOUT")
    content = path.read_text(encoding="utf-8")
    assert '"error_classification": "TIMEOUT"' in content
    assert "test-secret-value" not in content


def test_smoke_http_failure_classification_never_echoes_response():
    classify = runner.classify_smoke_failure
    assert classify("E-QWEN-HTTP", "模型服务返回 HTTP 401")[0] == "AUTH_401"
    assert classify("E-QWEN-HTTP", "模型服务返回 HTTP 403")[0] == "PERMISSION_403"
    assert classify("E-QWEN-HTTP", "模型服务返回 HTTP 404")[0] == "ENDPOINT_404"
    assert classify("E-QWEN-HTTP", "模型服务返回 HTTP 429")[0] == "RATE_LIMIT_429"
    assert classify("E-QWEN-HTTP", "模型服务不可达：ConnectError")[0] == "NETWORK"
    assert classify("E-QWEN-HTTP", "secret response text") == (
        "HTTP_ERROR", "模型 HTTP 请求失败"
    )


def test_provider_http_400_classification_is_safe():
    from app.ai.errors import AIError

    error = AIError(
        code="E-QWEN-HTTP",
        message="模型服务返回 HTTP 400",
        detail={"status_code": 400, "body": "Json mode response is not supported when enable_thinking is true"},
    )
    assert runner.classify_provider_error(error)[0] == "THINKING_MODE_400"
    unknown = AIError(
        code="E-QWEN-HTTP",
        message="模型服务返回 HTTP 400",
        detail={"status_code": 400, "body": "secret response text"},
    )
    assert runner.classify_provider_error(unknown) == (
        "REQUEST_400", "HTTP 400：模型服务拒绝请求参数"
    )
