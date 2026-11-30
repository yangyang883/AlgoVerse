"""D3 真实 Qwen HTTP 闭环 + D7 多轮追问本地复验（自包含：起服务 + 发真实 HTTP 请求）。

用法（backend/ 下，仓库根 .env 已配置 QWEN_*）：
    python scripts/verify_http_e2e.py

本脚本在后台线程启动真实 FastAPI/uvicorn 服务，把 make_parse_provider() 注入
app.state.parse_provider（组员3确认的正式接线方式），然后用 httpx 发真实 HTTP
请求，覆盖：
  D3: GET /health → POST /parse（真实 Qwen）→ POST /run（带 X-Session-ID）
      → GET /experiments/{run_id} 追溯。
  D7: 会话 start → run(run_id_1) → /parse 追问(只确认 input.size)
      → 会话状态只改指定字段 → run(run_id_2) → 旧 run_id_1 仍可 GET 追溯。

所有请求/响应脱敏落盘（sk-* 掩码；Qwen transcript 本身已只写元数据）。

产物：
    artifacts/http-e2e-recheck.json        脱敏 HTTP 请求/响应 + 断言结果
    artifacts/http-e2e-transcript.jsonl    Qwen 调用元数据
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
from app.ai.provider import ProviderConfig
from app.main import app

HOST = "127.0.0.1"
PORT = 8765
BASE = f"http://{HOST}:{PORT}"
OUT = ROOT / "artifacts" / "http-e2e-recheck.json"
TRANSCRIPT = ROOT / "artifacts" / "http-e2e-transcript.jsonl"

D3_TEXT = "请用冒泡排序把3、1、2从小到大排序"
D7_FIRST = "请用冒泡排序把规模 20 的随机数组从小到大排序"
D7_REVISE = "请用冒泡排序把规模 30 的随机数组从小到大排序"


def redact(value: Any) -> Any:
    """递归掩码 sk-* 凭据；HTTP 层本身不含 API key，仅为纵深防御。"""
    if isinstance(value, dict):
        return {key: redact(item) for key, item in value.items()}
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, str):
        return re.sub(r"sk-[A-Za-z0-9._\-]{6,}", "sk-***MASKED***", value)
    return value


def slim_trace(value: Any) -> Any:
    """留证只保留轨迹摘要；完整 trace 可在对应 run_id 实时重取。"""
    if isinstance(value, dict):
        return {
            key: ({
                "event_count": len(item), "first": item[:2], "last": item[-2:],
            } if key == "trace" and isinstance(item, list) else slim_trace(item))
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [slim_trace(item) for item in value]
    return value


def call(client: httpx.Client, method: str, path: str, *, body: Any = None,
         headers: dict[str, str] | None = None) -> dict[str, Any]:
    resp = client.request(method, BASE + path, json=body, headers=headers, timeout=180)
    try:
        data: Any = resp.json()
    except ValueError:
        data = resp.text
    data = slim_trace(data)
    return {
        "method": method,
        "path": path,
        "request": redact(body) if body is not None else None,
        "request_headers": {k: v for k, v in (headers or {}).items() if k == "X-Session-ID"},
        "status_code": resp.status_code,
        "x_request_id": resp.headers.get("X-Request-ID"),
        "response": redact(data),
    }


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
        "baseline": "aaa8cae227d63aa72da44a70f27991fe9dcfda5a",
        "mode": "REAL QWEN via FastAPI HTTP",
        "base_url": cfg.base_url,
        "model": cfg.model,
        "steps": [],
        "checks": [],
    }
    checks: list[dict[str, Any]] = record["checks"]

    def check(name: str, passed: bool, detail: str = "") -> None:
        checks.append({"name": name, "passed": bool(passed), "detail": detail})

    try:
        with httpx.Client() as client:
            for _ in range(60):
                try:
                    if client.get(f"{BASE}/api/v1/health", timeout=1).status_code == 200:
                        break
                except httpx.HTTPError:
                    time.sleep(0.25)

            health = call(client, "GET", "/api/v1/health")
            record["steps"].append(health)
            check("health 200", health["status_code"] == 200)

            # ---------- D3: 真实 Qwen → 冒泡 → HTTP 闭环 ----------
            parse = call(client, "POST", "/api/v1/experiments/parse", body={"text": D3_TEXT})
            record["steps"].append(parse)
            pdata = (parse["response"] or {}).get("data") or {}
            check("D3 parse 200", parse["status_code"] == 200, str(parse["status_code"]))
            check("D3 source=qwen", pdata.get("source") == "qwen", str(pdata.get("source")))
            d3_values = (pdata.get("config") or {}).get("input", {}).get("values")
            check("D3 values=[3,1,2]", d3_values == [3, 1, 2])
            sid = pdata.get("session_id")
            check("D3 session_id 回填", bool(sid), str(sid))

            config = pdata.get("config")
            run = call(
                client, "POST", "/api/v1/experiments/run",
                body=config, headers={"X-Session-ID": sid} if sid else None,
            )
            record["steps"].append(run)
            rdata = (run["response"] or {}).get("data") or {}
            check("D3 run 200", run["status_code"] == 200, str(run["status_code"]))
            check("D3 output=[1,2,3]", rdata.get("output") == [1, 2, 3], str(rdata.get("output")))
            run_id = rdata.get("run_id")
            check("D3 run_id 存在", bool(run_id), str(run_id))

            if run_id:
                trace = call(client, "GET", f"/api/v1/experiments/{run_id}")
                record["steps"].append(trace)
                tdata = (trace["response"] or {}).get("data") or {}
                check("D3 run_id 可追溯",
                      trace["status_code"] == 200 and tdata.get("output") == [1, 2, 3])

            # ---------- D7: 自然语言追问只改指定字段 + 旧 run_id 追溯 ----------
            first = call(client, "POST", "/api/v1/experiments/parse", body={"text": D7_FIRST})
            record["steps"].append(first)
            fdata = (first["response"] or {}).get("data") or {}
            sid7 = fdata.get("session_id")
            cfg7 = fdata.get("config") or {}
            check("D7 首轮 parse 200", first["status_code"] == 200, str(first["status_code"]))
            check("D7 首轮 session_id", bool(sid7), str(sid7))
            first_size = cfg7.get("input", {}).get("size")
            check("D7 首轮 size=20", first_size == 20, str(first_size))

            run1 = call(
                client, "POST", "/api/v1/experiments/run",
                body=cfg7, headers={"X-Session-ID": sid7} if sid7 else None,
            )
            record["steps"].append(run1)
            run1_id = ((run1["response"] or {}).get("data") or {}).get("run_id")
            check("D7 run_1 200", run1["status_code"] == 200 and bool(run1_id), str(run1_id))

            before = call(client, "GET", f"/api/v1/conversations/{sid7}") if sid7 else None
            if before:
                record["steps"].append(before)
            before_cfg = ((before["response"] or {}).get("data") or {}).get("last_config") or {}

            # 追问：真实 Qwen 解析出 size=30 的完整 config，但只确认 input.size 一处变化
            revise = call(client, "POST", "/api/v1/experiments/parse", body={
                "text": D7_REVISE,
                "session_id": sid7,
                "confirmed_changes": {"input.size": 30},
            })
            record["steps"].append(revise)
            check("D7 追问 parse 200", revise["status_code"] == 200, str(revise["status_code"]))

            after = call(client, "GET", f"/api/v1/conversations/{sid7}") if sid7 else None
            if after:
                record["steps"].append(after)
            after_state = (after["response"] or {}).get("data") or {}
            after_cfg = after_state.get("last_config") or {}
            size_before = before_cfg.get("input", {}).get("size")
            size_after = after_cfg.get("input", {}).get("size")
            check("D7 追问只改 size", size_before == 20 and size_after == 30,
                  f"size {size_before} -> {size_after}")
            dist_before = before_cfg.get("input", {}).get("distribution")
            dist_after = after_cfg.get("input", {}).get("distribution")
            check("D7 distribution 未变", dist_before == dist_after)
            modified = after_state.get("modified_fields")
            check("D7 modified_fields 仅 input.size",
                  modified == ["input.size"], str(modified))

            run2 = call(
                client, "POST", "/api/v1/experiments/run",
                body=after_cfg, headers={"X-Session-ID": sid7} if sid7 else None,
            )
            record["steps"].append(run2)
            run2_id = ((run2["response"] or {}).get("data") or {}).get("run_id")
            check("D7 run_2 200", run2["status_code"] == 200 and bool(run2_id), str(run2_id))

            final = call(client, "GET", f"/api/v1/conversations/{sid7}") if sid7 else None
            if final:
                record["steps"].append(final)
            final_state = (final["response"] or {}).get("data") or {}
            check("D7 last_run_id=run_2", final_state.get("last_run_id") == run2_id,
                  f"{final_state.get('last_run_id')} vs {run2_id}")

            if run1_id:
                old = call(client, "GET", f"/api/v1/experiments/{run1_id}")
                record["steps"].append(old)
                old_data = (old["response"] or {}).get("data") or {}
                check("D7 旧 run_id 仍可追溯", old["status_code"] == 200
                      and old_data.get("config", {}).get("input", {}).get("size") == 20)
    finally:
        server.should_exit = True
        thread.join(timeout=15)

    passed = sum(1 for item in checks if item["passed"])
    record["summary"] = {
        "passed": passed, "total": len(checks), "all_passed": passed == len(checks),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "checks": f"{passed}/{len(checks)}",
        "all_passed": passed == len(checks),
        "failed": [item["name"] for item in checks if not item["passed"]],
        "d3_run_id": next(((s["response"] or {}).get("data") or {}).get("run_id")
                          for s in record["steps"]
                          if s["path"] == "/api/v1/experiments/run" and s["status_code"] == 200),
        "artifact": str(OUT),
    }, ensure_ascii=False))
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
