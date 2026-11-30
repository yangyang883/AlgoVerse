"""真实 D7 API 评测脚本（不模拟，不伪造）。

直接调用后端 HTTP 接口，逐题保存 request_id / run_id / SQLite 回查 / 校验结论。
后端需在 127.0.0.1:8000 运行（codex/d7-integration-preview 分支）。

运行：
    python run_eval.py --out results.json

依赖：httpx
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import time
import uuid
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8000/api/v1"

ALGORITHMS = ["bubble_sort", "insertion_sort", "quick_sort", "merge_sort"]
KNOWN_RUN_IDS = {
    # 组员3 D3 真实验收历史 run_id（不作为本分支复验，仅作参照）
    "d3_historical_bubble": "c4e49931-d91a-4e0e-9509-433038314e3b",
}
SQLITE_PATH = Path(r"E:\System\Desktops\AlgoVerse\backend\algoverse.db")


def post(path: str, body: dict, *, headers: dict | None = None):
    url = f"{BASE}{path}"
    r = httpx.post(url, json=body, headers=headers or {}, timeout=15.0)
    return r


def get(path: str):
    url = f"{BASE}{path}"
    r = httpx.get(url, timeout=15.0)
    return r


def check_sqlite(run_id: str) -> dict:
    """从 SQLite 回查 experiments 表。"""
    out: dict = {"found": False, "data": None, "error": None}
    if not SQLITE_PATH.exists():
        out["error"] = f"sqlite not found at {SQLITE_PATH}"
        return out
    try:
        conn = sqlite3.connect(str(SQLITE_PATH))
        cur = conn.cursor()
        cur.execute(
            "SELECT output_data, validation FROM experiments WHERE run_id = ?",
            (run_id,),
        )
        row = cur.fetchone()
        conn.close()
        if row:
            out["found"] = True
            out["data"] = {
                "output": json.loads(row[0]),
                "validation": json.loads(row[1]),
            }
    except Exception as exc:  # noqa: BLE001
        out["error"] = str(exc)
    return out


def case_health():
    r = get("/health")
    body = r.json()
    data = body.get("data") or {}
    return {
        "case_id": "HEALTH-001",
        "category": "infra",
        "http_status": r.status_code,
        "request_id": body.get("request_id"),
        "pass": r.status_code == 200 and data.get("status") == "ok",
        "evidence": {"endpoint": "GET /health", "body": body},
        "review_status": "pending",
    }


def case_algorithms():
    r = get("/algorithms")
    body = r.json()
    raw_data = body.get("data")
    if isinstance(raw_data, list):
        items = raw_data
    else:
        items = (raw_data or {}).get("items") or []
    exe = [i["name"] for i in items if i.get("executable")]
    pass_ = sorted(exe) == sorted(ALGORITHMS)
    return {
        "case_id": "EXE-000",
        "category": "exe-capability",
        "http_status": r.status_code,
        "request_id": body.get("request_id"),
        "pass": pass_,
        "evidence": {
            "endpoint": "GET /algorithms",
            "executable": exe,
            "visualizable": [i["name"] for i in items if i.get("visualizable")],
        },
        "review_status": "pending",
    }


def _min_config(alg: str = "bubble_sort") -> dict:
    return {
        "config": {
            "algorithm": alg,
            "input": {"values": [3, 1, 2], "seed": 42, "distribution": "random", "size": 3},
        }
    }


def run_algorithm(alg: str, values: list[int] | None = None, size: int = 16) -> dict:
    sess = post("/conversations", _min_config(alg))
    sess_body = sess.json()
    session_id = (sess_body.get("data") or {}).get("session_id")
    assert sess.status_code == 200 and session_id, f"create session failed: {sess_body}"

    cfg: dict = {
        "algorithm": alg,
        "input": {"seed": 42, "distribution": "random", "size": size},
        "visualization": {"enabled": True},
        "metrics": ["comparisons", "swaps", "elapsed_ms"],
    }
    if values is not None:
        cfg["input"]["values"] = values
        cfg["input"]["size"] = len(values)

    r = post(
        "/experiments/run",
        cfg,
        headers={"X-Session-ID": session_id},
    )
    body = r.json()
    data = body.get("data") or {}
    run_id = data.get("run_id")

    sqlite_match = {"matched": False}
    if run_id:
        get_r = get(f"/experiments/{run_id}")
        get_body = get_r.json()
        get_data = (get_body.get("data") or {})
        sq = check_sqlite(run_id)
        if sq["found"]:
            sql_data = sq["data"]
            out_match = sql_data.get("output") == get_data.get("output")
            val_match = sql_data.get("validation") == get_data.get("validation")
            sqlite_match = {
                "matched": bool(out_match and val_match),
                "http_output": get_data.get("output"),
                "sqlite_output": sql_data.get("output"),
                "run_id": run_id,
                "get_request_id": get_body.get("request_id"),
            }

    valid = (data.get("validation") or {}).get("valid", False)
    out_ok = data.get("output") == sorted(data.get("output") or []) if data.get("output") else False
    trace = data.get("trace") or []

    return {
        "case_id": f"EXE-{alg}",
        "category": "exe-run",
        "http_status": r.status_code,
        "request_id": body.get("request_id"),
        "run_id": run_id,
        "session_id": session_id,
        "config": cfg,
        "input": data.get("input"),
        "output": data.get("output"),
        "metrics": data.get("metrics"),
        "validation": data.get("validation"),
        "trace_len": len(trace),
        "trace_truncated": data.get("trace_truncated"),
        "pass": r.status_code == 200 and valid and out_ok and sqlite_match.get("matched"),
        "evidence": {"sqlite_match": sqlite_match},
        "review_status": "pending",
    }


def case_chat(message: str, *, expect_pass: bool) -> dict:
    sess = post("/conversations", _min_config())
    sid = (sess.json().get("data") or {}).get("session_id")
    r = post("/chat", {"session_id": sid, "message": message})
    body = r.json()
    data = body.get("data") or {}
    sources = data.get("sources") or []
    answer = data.get("answer") or ""
    # 基础检索 200 + 非空 sources 算 PASS；生成式与否另记
    base_pass = r.status_code == 200 and len(sources) > 0 and bool(answer.strip())
    return {
        "case_id": "RAG-CHAT-001",
        "category": "rag-basic-retrieval",
        "http_status": r.status_code,
        "request_id": body.get("request_id"),
        "sources": sources,
        "answer_preview": answer[:200],
        "pass": base_pass if expect_pass else not base_pass,
        "evidence": {"endpoints": ["POST /chat"], "notes": "基础检索摘要，非 Qwen 生成"},
        "review_status": "pending",
    }


def case_unsupported_algorithm() -> dict:
    r = post(
        "/experiments/run",
        {
            "algorithm": "heap_sort",
            "input": {"values": [3, 1, 2], "seed": 42},
        },
    )
    body = r.json()
    err = body.get("error") or {}
    return {
        "case_id": "ERR-VAL-001",
        "category": "error-contract",
        "http_status": r.status_code,
        "request_id": body.get("request_id"),
        "error_code": err.get("code"),
        "pass": r.status_code == 422 and err.get("code") == "VALIDATION_ERROR",
        "evidence": {"expected": "422 VALIDATION_ERROR"},
        "review_status": "pending",
    }


def case_missing_session() -> dict:
    # 有会话的 revise 但传了假 session_id，应当 409
    sess = post("/conversations", {})
    sid = (sess.json().get("data") or {}).get("session_id")
    fake = post(
        "/conversations/00000000-0000-0000-0000-000000000000/revise",
        {"changes": {"input.size": 30}},
    )
    body = fake.json()
    err = body.get("error") or {}
    return {
        "case_id": "ERR-CONTEXT-001",
        "category": "error-contract",
        "http_status": fake.status_code,
        "request_id": body.get("request_id"),
        "error_code": err.get("code"),
        "pass": fake.status_code == 409 and err.get("code") == "CONTEXT_CONFLICT",
        "evidence": {"expected": "409 CONTEXT_CONFLICT", "real_session_id": sid},
        "review_status": "pending",
    }


def case_parse_unavailable() -> dict:
    r = post("/experiments/parse", {"text": "请用冒泡排序把3、1、2从小到大排序"})
    body = r.json()
    err = body.get("error") or {}
    return {
        "case_id": "PARSE-001",
        "category": "parse-provider",
        "http_status": r.status_code,
        "request_id": body.get("request_id"),
        "error_code": err.get("code"),
        "pass": r.status_code == 503 and err.get("code") == "MODEL_UNAVAILABLE",
        "evidence": {
            "notes": "本分支无 QWEN_API_KEY；真实 Qwen 复验未完成，PASS 指 503 契约正确而非模型可用"
        },
        "review_status": "pending",
    }


def case_multi_revise() -> dict:
    """先改 input.values，再切 quick_sort + pivot_strategy，带 X-Session-ID 运行。"""
    sess = post("/conversations", _min_config())
    sid = (sess.json().get("data") or {}).get("session_id")

    rev1 = post(
        f"/conversations/{sid}/revise",
        {"changes": {"input.values": [5, 2, 8, 1, 9]}},
    )
    rev1d = rev1.json().get("data") or {}

    rev2 = post(
        f"/conversations/{sid}/revise",
        {
            "changes": {
                "algorithm": "quick_sort",
                "parameters.pivot_strategy": "random",
                "input.seed": 7,
            }
        },
    )
    rev2d = rev2.json().get("data") or {}

    cfg = rev2d.get("last_config") or {}
    run = post("/experiments/run", cfg, headers={"X-Session-ID": sid})
    rb = run.json()
    rd = rb.get("data") or {}
    val = (rd.get("validation") or {}).get("valid", False)

    return {
        "case_id": "CONV-MULTI-001",
        "category": "multi-turn",
        "http_status": run.status_code,
        "request_id": rb.get("request_id"),
        "run_id": rd.get("run_id"),
        "session_id": sid,
        "output": rd.get("output"),
        "validation": rd.get("validation"),
        "revise_1_changes": rev1d.get("changes_applied"),
        "revise_2_changes": rev2d.get("changes_applied"),
        "pass": run.status_code == 200 and val,
        "evidence": {
            "revise_1_http": rev1.status_code,
            "revise_2_http": rev2.status_code,
        },
        "review_status": "pending",
    }


def main(out_path: Path):
    started = time.time()
    results: list[dict] = []

    results.append(case_health())
    results.append(case_algorithms())

    for alg in ALGORITHMS:
        results.append(run_algorithm(alg, values=[3, 1, 2]))

    results.append(case_chat("什么是冒泡排序？", expect_pass=True))
    results.append(case_parse_unavailable())
    results.append(case_unsupported_algorithm())
    results.append(case_missing_session())
    results.append(case_multi_revise())

    out = {
        "run_uuid": str(uuid.uuid4()),
        "run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "backend": BASE,
        "sqlite_path": str(SQLITE_PATH),
        "cases": results,
        "summary": {
            "total": len(results),
            "passed": sum(1 for c in results if c["pass"]),
            "failed": sum(1 for c in results if not c["pass"]),
            "categories": sorted({c["category"] for c in results}),
        },
        "elapsed_s": round(time.time() - started, 3),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(out["summary"], ensure_ascii=False))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).with_name("results.json")))
    args = ap.parse_args()
    main(Path(args.out))
