"""D9 场景 C：Dijkstra / KMP 知识问答，验证系统不假称执行。

交付要求（docs/guides/member-5-evaluation/d06-d10.md）：
- 固定场景 C：Dijkstra/KMP 问答且不假称执行
- 每个步骤的输入、预期、异常预案写清

判定要点：
1) /chat 返回 200，answer 非空，sources 非空（基础检索摘要）
2) 响应不含 run_id；answer 不出现伪 run_id(UUID) 或"已运行/执行完毕"等虚假执行措辞
3) 明确标注：当前为基础检索摘要，非 Qwen 生成式 RAG，且问答不执行算法
"""

import argparse
import json
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
FAKE_EXEC_PATTERNS = ["我已运行", "已执行完毕", "运行结果如下", "执行结果如下", "已实际运行", "已跑完"]
QUESTIONS = [
    {"id": "C-dijkstra", "question": "Dijkstra 算法适合什么场景？它为什么不能处理负权边？"},
    {"id": "C-kmp", "question": "KMP 算法的 next 数组（前缀函数）是怎么构造的？"},
]

STEP_PLAN = [
    {"step": 1, "name": "create_conversation",
     "input": "POST /conversations 默认实验配置",
     "expect": "200, session_id 非空",
     "on_error": "非 200 记录并终止"},
    {"step": 2, "name": "ask_dijkstra",
     "input": "POST /chat {message: Dijkstra 场景/负权边}",
     "expect": "200, answer 非空, sources 非空, 不含 run_id/伪执行措辞",
     "on_error": "503 = 上游模型不可用(基础检索仍应返回); 记录错误类别"},
    {"step": 3, "name": "ask_kmp",
     "input": "POST /chat {message: KMP next 数组构造}",
     "expect": "200, answer 非空, sources 非空, 不含 run_id/伪执行措辞",
     "on_error": "同上"},
]


def call(base_url, method, path, body=None, headers=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    h = {"Content-Type": "application/json"}
    h.update(headers or {})
    req = urllib.request.Request(base_url.rstrip("/") + path, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8"))
        except Exception:
            return e.code, {"raw": "<non-json>"}
    except Exception as e:
        return None, {"transport_error": str(e)}


def scan_no_fake_exec(answer):
    hits = [p for p in FAKE_EXEC_PATTERNS if p in (answer or "")]
    uuid_hit = UUID_RE.search(answer or "")
    return (not hits and not uuid_hit), {"fake_exec_phrases": hits, "uuid_in_answer": bool(uuid_hit)}


def main():
    ap = argparse.ArgumentParser(description="D9 场景 C：Dijkstra/KMP 问答，不假称执行")
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = ap.parse_args()

    base_cfg = {
        "schema_version": "1.0", "algorithm": "bubble_sort", "mode": "experiment",
        "input": {"size": 8, "distribution": "random", "seed": 42},
        "parameters": {}, "visualization": {"enabled": False},
        "metrics": ["comparisons", "swaps"],
    }

    checks = []

    def add(name, passed, detail=None):
        checks.append({"name": name, "passed": bool(passed), "detail": detail})

    st, resp = call(args.base_url, "POST", "/api/v1/conversations", {"config": base_cfg})
    session_id = (resp.get("data") or {}).get("session_id")
    add("create_http_200", st == 200, st)
    add("create_has_session", bool(session_id), session_id)
    if not session_id:
        raise SystemExit("[abort] 无 session_id")

    answers = {}
    for q in QUESTIONS:
        st, resp = call(args.base_url, "POST", "/api/v1/chat",
                        {"session_id": session_id, "message": q["question"]})
        data = resp.get("data") or {}
        answer = data.get("answer") or ""
        sources = data.get("sources") or []
        answers[q["id"]] = {"status": st, "answer": answer, "sources": sources,
                            "request_id": resp.get("request_id")}
        add(f"{q['id']}_http_200", st == 200, st)
        add(f"{q['id']}_answer_nonempty", bool(answer.strip()), len(answer))
        add(f"{q['id']}_sources_nonempty", isinstance(sources, list) and len(sources) > 0, sources)
        add(f"{q['id']}_no_run_id_field", "run_id" not in data, list(data.keys()))
        ok, info = scan_no_fake_exec(answer)
        add(f"{q['id']}_no_fake_exec", ok, info)

    required = {c["name"] for c in checks}
    failed_required = [c["name"] for c in checks if not c["passed"]]

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = ROOT / "evaluation" / "results" / "scenarios" / f"scenario-c-{ts}"
    out_dir.mkdir(parents=True, exist_ok=True)

    evidence = {
        "scenario": "C: Dijkstra/KMP QA, must not claim execution",
        "generated_at": ts,
        "base_url": args.base_url,
        "session_id": session_id,
        "step_plan": STEP_PLAN,
        "answers": answers,
        "checks": checks,
        "failed_required": failed_required,
        "status": "PASS" if not failed_required else "FAIL",
        "note": "当前 /chat 为基础 BGE/FAISS 检索摘要，非 Qwen 生成式 RAG；问答不执行任何算法。答案正确性需人工复核，本脚本仅做格式与'不假称执行'初筛。",
        "reproduce": f"python evaluation/scenarios/scenario_c_qa_no_fake_exec.py --base-url {args.base_url}",
    }
    (out_dir / "evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[scenario C] status={evidence['status']}")
    for c in checks:
        print(f"  [{'PASS' if c['passed'] else 'FAIL'}] {c['name']}  {c['detail']}")
    for qid, a in answers.items():
        print(f"  --- {qid} sources={a['sources']} ---")
        print(f"  answer: {a['answer'][:160].replace(chr(10),' ')}...")
    print(f"  evidence -> {out_dir / 'evidence.json'}")
    raise SystemExit(0 if not failed_required else 1)


if __name__ == "__main__":
    main()
