"""真实 Qwen + RAG + 受控工具建议 + 执行解释的端到端闭环留证。

用法（backend/ 下，仓库根 .env 已配置 QWEN_*）：
    python scripts/verify_ai_closed_loop.py

覆盖同一版本下的真实 HTTP 链路：
  /health → /experiments/parse（真实 Qwen，白名单工具建议）
          → /experiments/run（后端重新校验并执行）
          → /chat（RAG 来源与 [source_id] 引用）
          → /experiments/{run_id}/report（基于真实执行结果的解释）
          → /conversations/{session_id}（run_id 可追溯）

产物：
    artifacts/ai-closed-loop-evidence.json   脱敏请求/响应 + 断言结果
    artifacts/ai-closed-loop-transcript.jsonl Qwen 调用元数据（无正文无密钥）
"""
from __future__ import annotations

import json
import re
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.ai.integration import make_parse_provider
from app.ai.planner import PROMPT_VERSION
from app.ai.provider import ProviderConfig
from app.ai.rag import KNOWLEDGE_VERSION
from app.ai.tools import TOOL_ARGUMENT_KEYS, TOOL_WHITELIST
from app.main import app

HOST = "127.0.0.1"
PORT = 8766
BASE = f"http://{HOST}:{PORT}"
OUT = ROOT / "artifacts" / "ai-closed-loop-evidence.json"
TRANSCRIPT = ROOT / "artifacts" / "ai-closed-loop-transcript.jsonl"

PARSE_TEXT = "请用冒泡排序把3、1、2从小到大排序"
CHAT_TEXT = "冒泡排序为什么是稳定排序？"


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: redact(item) for key, item in value.items()}
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, str):
        return re.sub(r"sk-[A-Za-z0-9._\-]{6,}", "sk-***MASKED***", value)
    return value


def slim_trace(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: (
                {"event_count": len(item), "first": item[:2], "last": item[-2:]}
                if key == "trace" and isinstance(item, list)
                else slim_trace(item)
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [slim_trace(item) for item in value]
    return value


def call(
    client: httpx.Client,
    method: str,
    path: str,
    *,
    body: Any = None,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    resp = client.request(method, BASE + path, json=body, headers=headers, timeout=180)
    try:
        data: Any = resp.json()
    except ValueError:
        data = resp.text
    return {
        "method": method,
        "path": path,
        "request": redact(body) if body is not None else None,
        "request_headers": {k: v for k, v in (headers or {}).items() if k == "X-Session-ID"},
        "status_code": resp.status_code,
        "x_request_id": resp.headers.get("X-Request-ID"),
        "response": redact(slim_trace(data)),
    }


def suggestions_are_controlled(items: Any) -> bool:
    if not isinstance(items, list):
        return False
    for item in items:
        if not isinstance(item, dict):
            return False
        tool = item.get("tool")
        if tool not in TOOL_WHITELIST:
            return False
        args = item.get("arguments", {})
        if not isinstance(args, dict):
            return False
        if set(args) - TOOL_ARGUMENT_KEYS[str(tool)]:
            return False
    return True


def main() -> int:
    cfg = ProviderConfig.from_env()
    cfg.check_real_call()
    app.state.parse_provider = make_parse_provider(
        source="qwen", transcript_path=str(TRANSCRIPT)
    )

    server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=PORT, log_level="warning"))
    server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    record: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": "REAL QWEN + RAG + CONTROLLED TOOLS + EXECUTION EVIDENCE",
        "base_url": cfg.base_url,
        "model": cfg.model,
        "prompt_version": PROMPT_VERSION,
        "knowledge_version": KNOWLEDGE_VERSION,
        "tool_whitelist": list(TOOL_WHITELIST),
        "steps": [],
        "checks": [],
    }
    checks: list[dict[str, Any]] = record["checks"]

    def check(name: str, passed: bool, detail: str = "") -> None:
        checks.append({"name": name, "passed": bool(passed), "detail": detail})

    try:
        with httpx.Client() as client:
            for _ in range(80):
                try:
                    if client.get(f"{BASE}/api/v1/health", timeout=1).status_code == 200:
                        break
                except httpx.HTTPError:
                    time.sleep(0.25)

            # 1. health
            health = call(client, "GET", "/api/v1/health")
            record["steps"].append(health)
            check("health 200", health["status_code"] == 200)

            # 2. 真实 Qwen 解析 + 受控工具建议
            parse = call(client, "POST", "/api/v1/experiments/parse", body={"text": PARSE_TEXT})
            record["steps"].append(parse)
            pdata = ((parse["response"] or {}).get("data") or {})
            check("parse 200", parse["status_code"] == 200, str(parse["status_code"]))
            check("parse source=qwen", pdata.get("source") == "qwen", str(pdata.get("source")))
            values = ((pdata.get("config") or {}).get("input") or {}).get("values")
            check("parse values=[3,1,2]", values == [3, 1, 2], str(values))
            check("tool suggestions present", bool(pdata.get("tool_suggestions")),
                  json.dumps(pdata.get("tool_suggestions", []), ensure_ascii=False)[:300])
            check("tool suggestions controlled",
                  suggestions_are_controlled(pdata.get("tool_suggestions", [])),
                  json.dumps(pdata.get("tool_suggestions", []), ensure_ascii=False)[:300])
            session_id = pdata.get("session_id")
            check("parse session_id", bool(session_id), str(session_id))
            config = pdata.get("config")

            # 3. 真实执行（工具建议不代替后端校验）
            run = call(
                client,
                "POST",
                "/api/v1/experiments/run",
                body=config,
                headers={"X-Session-ID": session_id} if session_id else None,
            )
            record["steps"].append(run)
            rdata = ((run["response"] or {}).get("data") or {})
            check("run 200", run["status_code"] == 200, str(run["status_code"]))
            check("run output=[1,2,3]", rdata.get("output") == [1, 2, 3], str(rdata.get("output")))
            check("run validation.valid", (rdata.get("validation") or {}).get("valid") is True)
            run_id = rdata.get("run_id")
            check("run_id present", bool(run_id), str(run_id))

            # 4. 带来源的 RAG 聊天（D06 收敛 + [source_id] 引用）
            chat = call(
                client,
                "POST",
                "/api/v1/chat",
                body={"message": CHAT_TEXT, "session_id": session_id},
            )
            record["steps"].append(chat)
            cdata = ((chat["response"] or {}).get("data") or {})
            sources = cdata.get("sources") or []
            answer_text = cdata.get("answer") or ""
            check("chat 200", chat["status_code"] == 200, str(chat["status_code"]))
            check("chat sources non-empty", bool(sources), str(sources))
            check("chat citations verifiable",
                  all(f"[{sid}]" in answer_text for sid in sources), answer_text[:300])

            # 5. 基于真实执行结果的解释
            report = call(client, "GET", f"/api/v1/experiments/{run_id}/report")
            record["steps"].append(report)
            repdata = ((report["response"] or {}).get("data") or {})
            explanation = repdata.get("explanation") or ""
            check("report 200", report["status_code"] == 200, str(report["status_code"]))
            check("report cites run_id", bool(run_id) and run_id in explanation)
            check("report cites executor metrics", "执行器上报指标" in explanation)
            check("report limitations present", isinstance(repdata.get("limitations"), list))

            # 6. 会话与旧 run 可追溯
            if run_id:
                traced = call(client, "GET", f"/api/v1/experiments/{run_id}")
                record["steps"].append(traced)
                check("run traceable", traced["status_code"] == 200)
            if session_id:
                state = call(client, "GET", f"/api/v1/conversations/{session_id}")
                record["steps"].append(state)
                sdata = ((state["response"] or {}).get("data") or {})
                check("session last_run_id",
                      sdata.get("last_run_id") == run_id, str(sdata.get("last_run_id")))
    finally:
        server.should_exit = True
        thread.join(timeout=10)

    passed = sum(1 for c in checks if c["passed"])
    record["summary"] = {"total": len(checks), "passed": passed, "failed": len(checks) - passed}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"checks {passed}/{len(checks)} passed; evidence: {OUT}")
    for item in checks:
        if not item["passed"]:
            print(f"FAIL {item['name']}: {item['detail']}")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
