"""Run D3 real Qwen smoke and HTTP acceptance with redacted evidence."""

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))
TEXT = "请用冒泡排序把3、1、2从小到大排序。"


class CheckFailure(Exception):
    def __init__(self, category: str, message: str):
        super().__init__(message)
        self.category = category


def preflight():
    try:
        import fastapi  # noqa: F401
        import httpx  # noqa: F401
        import sqlalchemy  # noqa: F401
        import uvicorn  # noqa: F401

        from app.ai import planner  # noqa: F401
        from app.ai.provider import QwenProvider  # noqa: F401
        from app.main import app
    except ImportError as exc:
        raise CheckFailure("DEPENDENCY", "缺少后端依赖或真实 Provider，请按项目安装说明安装 backend[dev]") from exc
    routes = {route.path for route in app.routes}
    required = {"/api/v1/health", "/api/v1/experiments/parse",
                "/api/v1/experiments/run", "/api/v1/experiments/{run_id}"}
    if not required <= routes:
        raise CheckFailure("CONTRACT", "FastAPI 缺少 D3 必需路由")
    print("环境检查：Python、Provider、FastAPI 和 D3 路由已就绪")


def available_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def request(base, path, body=None, headers=None):
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = Request(base + path, data=data, headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urlopen(req, timeout=10) as response:
            return response.status, json.load(response)
    except HTTPError as exc:
        try:
            payload = json.load(exc)
            code = payload.get("error", {}).get("code", "HTTP_ERROR")
        except (ValueError, AttributeError):
            code = "HTTP_ERROR"
        raise CheckFailure(code, f"接口返回 HTTP {exc.code}") from None
    except (URLError, TimeoutError) as exc:
        raise CheckFailure("NETWORK", "本地 FastAPI 连接失败或超时") from exc


def start_api(db_path):
    port = available_port()
    env = os.environ.copy()
    env["ALGOVERSE_DB_PATH"] = str(db_path)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=BACKEND, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=flags,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(60):
            if proc.poll() is not None:
                raise CheckFailure("SERVER_START", "本次 FastAPI 进程启动失败")
            try:
                status, payload = request(base, "/api/v1/health")
                if status == 200 and payload.get("data", {}).get("status") == "ok":
                    time.sleep(0.2)
                    if proc.poll() is not None:
                        raise CheckFailure("SERVER_START", "本次服务已退出，拒绝使用其他进程的响应")
                    return proc, base
            except CheckFailure:
                pass
            time.sleep(0.2)
        raise CheckFailure("SERVER_START", "本次 FastAPI 健康检查超时")
    except BaseException:
        stop_api(proc)
        raise


def stop_api(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


def real_smoke():
    from app.ai.errors import AIError
    from app.ai.planner import parse
    from app.ai.provider import QwenProvider

    with QwenProvider() as provider:
        def call_model(messages, source, request_id):
            try:
                return provider.chat_json(messages, source=source, request_id=request_id).content
            except AIError as exc:
                category, hint = classify_provider_error(exc)
                raise CheckFailure(category, f"真实 Provider Smoke 未通过（{exc.code}）：{hint}") from None

        outcome = parse(TEXT, source="qwen", provider=provider, tool_fn=call_model)
    if outcome.status != "ok" or outcome.config is None or outcome.source != "qwen":
        raw_code = outcome.error_code or "PARSE_FAILED"
        code = raw_code if re.fullmatch(r"E-[A-Z0-9-]{1,64}", raw_code) else "MODEL_OUTPUT"
        category, hint = classify_smoke_failure(code, outcome.error_message or "")
        raise CheckFailure(category, f"真实 Provider Smoke 未通过（{code}）：{hint}")
    if outcome.config.algorithm != "bubble_sort" or outcome.config.input.values != [3, 1, 2]:
        raise CheckFailure("MODEL_OUTPUT", "真实模型返回的算法或数组与测试输入不符")
    return outcome


def classify_smoke_failure(code, message):
    """Expose only a fixed category and status; never print a provider response body."""
    if code == "E-QWEN-NO-CREDENTIAL":
        return "CREDENTIAL", "缺少模型凭据"
    if code == "E-QWEN-TIMEOUT":
        return "TIMEOUT", "模型请求超时"
    if code == "E-QWEN-HTTP":
        match = re.fullmatch(r"模型服务返回 HTTP (\d{3})", message)
        if match:
            status = int(match.group(1))
            if status == 401:
                return "AUTH_401", "HTTP 401，请输入完整 API Key 密钥值（不是 ID），并核对所属地域"
            if status == 403:
                return "PERMISSION_403", "HTTP 403，请核对模型调用权限"
            if status == 404:
                return "ENDPOINT_404", "HTTP 404，请核对接口地址和模型名称"
            if status == 429:
                return "RATE_LIMIT_429", "HTTP 429，服务限流或额度不足"
            if status >= 500:
                return "UPSTREAM_5XX", f"模型服务返回 HTTP {status}"
            return "HTTP_ERROR", f"模型服务返回 HTTP {status}"
        if message.startswith("模型服务不可达："):
            return "NETWORK", "无法连接模型服务，请检查 DNS、代理和网络"
        return "HTTP_ERROR", "模型 HTTP 请求失败"
    return "MODEL_OUTPUT", "模型输出未通过校验"


def classify_provider_error(error):
    """Match known server errors without exposing its response body or the API key."""
    if error.code != "E-QWEN-HTTP":
        return classify_smoke_failure(error.code, error.message)
    status = error.detail.get("status_code")
    if status == 400:
        body = str(error.detail.get("body", "")).lower()
        if "enable_thinking" in body and ("non-streaming" in body or "stream" in body):
            return "THINKING_MODE_400", "HTTP 400：非流式请求需要关闭思考模式"
        if "json mode response" in body and "enable_thinking" in body:
            return "THINKING_MODE_400", "HTTP 400：JSON 输出需要关闭思考模式"
        if "must contain the word" in body and "json" in body:
            return "JSON_PROMPT_400", "HTTP 400：提示词缺少 JSON 指令"
        if "temperature" in body:
            return "TEMPERATURE_400", "HTTP 400：temperature 参数被拒绝"
        if "model not exist" in body:
            return "MODEL_400", "HTTP 400：模型名称无效或不可用"
        return "REQUEST_400", "HTTP 400：模型服务拒绝请求参数"
    return classify_smoke_failure(error.code, error.message)


def validate_run(data, config):
    if (data.get("config") != config or data.get("input") != [3, 1, 2]
            or data.get("output") != [1, 2, 3]
            or data.get("validation", {}).get("valid") is not True
            or not data.get("run_id") or not data.get("trace")
            or data.get("metrics", {}).get("comparisons", 0) <= 0
            or data.get("metrics", {}).get("swaps", 0) <= 0):
        raise CheckFailure("EXECUTION", "运行配置、排序结果、指标或轨迹未通过校验")


def redact(value, secret):
    """Never persist credentials even if a provider echoes them in a response."""
    if isinstance(value, dict):
        return {key: ("[REDACTED]" if any(word in key.lower() for word in
                                    ("authorization", "api_key", "token", "password", "secret"))
                      else redact(item, secret)) for key, item in value.items()}
    if isinstance(value, list):
        return [redact(item, secret) for item in value]
    if isinstance(value, str) and secret:
        return value.replace(secret, "[REDACTED]")
    return value


def save_evidence(smoke, parsed, run, fetched):
    from app.ai.prompts import PROMPT_VERSION

    evidence = {
        "status": "PASS", "mode": "real-qwen-http", "error_classification": None,
        "tested_at": datetime.now(timezone.utc).isoformat(),
        "model": "qwen-flash", "prompt_version": PROMPT_VERSION,
        "git_commit": subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                                     capture_output=True, text=True, check=True).stdout.strip(),
        "request": {"text": TEXT},
        "smoke": {"source": smoke.source, "status": smoke.status},
        "parse": {"request_id": parsed["request_id"], "data": parsed["data"]},
        "run": {"request_id": run["request_id"], "data": run["data"]},
        "get": {"request_id": fetched["request_id"], "data": fetched["data"]},
        "sqlite_match": fetched["data"] == run["data"],
    }
    # Evidence is built from fixed request text and validated public response models only.
    folder = ROOT / "docs" / "d3-evidence"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"qwen-http-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
    safe = redact(evidence, os.environ.get("QWEN_API_KEY", ""))
    path.write_text(json.dumps(safe, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report = ROOT / "docs" / "d3-qwen-bubble-integration.md"
    with report.open("a", encoding="utf-8") as stream:
        stream.write(f"\n## 真实 HTTP 验收 {evidence['tested_at']}\n\n")
        stream.write(f"PASS；模型 qwen-flash；提示词 {PROMPT_VERSION}；提交 {evidence['git_commit']}；")
        stream.write(f"seed={run['data']['config']['input']['seed']}；")
        stream.write(f"parse/run/get request_id={parsed['request_id']}/{run['request_id']}/{fetched['request_id']}；")
        stream.write(f"run_id={run['data']['run_id']}；输出 [1,2,3]；SQLite 回查一致。")
        stream.write(f"脱敏证据：`{path.relative_to(ROOT).as_posix()}`。\n")
    return path


def save_failure(category):
    """Persist only a fixed error category, never provider text or credentials."""
    folder = ROOT / "docs" / "d3-evidence"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"qwen-http-failed-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
    data = {"status": "BLOCKED", "mode": "real-qwen-http",
            "tested_at": datetime.now(timezone.utc).isoformat(),
            "model": "qwen-flash", "error_classification": category}
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def run_real():
    if not os.environ.get("QWEN_API_KEY", "").strip():
        raise CheckFailure("CREDENTIAL", "未提供 Qwen API Key")
    print("[2/5] 验证真实 Qwen Provider")
    smoke = real_smoke()
    with tempfile.TemporaryDirectory(prefix="algoverse-d3-") as temp:
        print("[3/5] 启动独立 FastAPI")
        proc, base = start_api(Path(temp) / "runs.db")
        try:
            print("[4/5] 执行三段真实 HTTP")
            _, parsed = request(base, "/api/v1/experiments/parse", {"text": TEXT})
            config = parsed.get("data", {}).get("config")
            if parsed.get("data", {}).get("source") != "qwen" or not isinstance(config, dict):
                raise CheckFailure("MODEL_OUTPUT", "HTTP 解析结果不是合法的真实 Qwen 配置")
            from app.schemas.models import ExperimentConfig

            ExperimentConfig.model_validate(config)
            if config["algorithm"] != "bubble_sort" or config["input"]["values"] != [3, 1, 2]:
                raise CheckFailure("MODEL_OUTPUT", "HTTP 解析的算法或数组不正确")
            session_id = parsed["data"]["session_id"]
            _, run = request(base, "/api/v1/experiments/run", config,
                             {"X-Session-ID": session_id})
            validate_run(run["data"], config)
            _, fetched = request(base, "/api/v1/experiments/" + run["data"]["run_id"])
            if fetched.get("data") != run["data"]:
                raise CheckFailure("SQLITE", "run_id 回查结果与运行结果不一致")
            print("[5/5] 保存脱敏证据")
            path = save_evidence(smoke, parsed, run, fetched)
            print("最终结果：PASS")
            print("证据位置：" + str(path))
        finally:
            stop_api(proc)


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--self-test", action="store_true")
    group.add_argument("--run", action="store_true")
    args = parser.parse_args()
    try:
        preflight()
        if args.self_test:
            with tempfile.TemporaryDirectory(prefix="algoverse-d3-selftest-") as temp:
                proc, base = start_api(Path(temp) / "runs.db")
                try:
                    status, _ = request(base, "/api/v1/health")
                    assert status == 200
                finally:
                    stop_api(proc)
                assert proc.poll() is not None
            print("无密钥自检：FastAPI 启动、健康检查和仅清理本次进程，PASS")
        elif args.run:
            run_real()
        return 0
    except CheckFailure as exc:
        if args.run and os.environ.get("QWEN_API_KEY", "").strip():
            path = save_failure(exc.category)
            print("脱敏失败证据：" + str(path))
        print(f"最终结果：BLOCKED / FAIL（{exc.category}）：{exc}")
        return 2
    except Exception:  # noqa: BLE001 - do not expose provider exceptions or credentials
        print("最终结果：FAIL（INTERNAL）：联调脚本发生错误；密钥未写入证据或终端")
        return 1


if __name__ == "__main__":
    sys.exit(main())
