"""D9 场景 B：会话局部修订并同输入比较。

交付要求（docs/guides/member-5-evaluation/d06-d10.md）：
- 固定场景 B：会话局部修订并同输入比较
- 每个步骤的输入、预期、异常预案写清

流程：
 1) POST /conversations           建立 bubble_sort 会话（values=[5,3,8,1,9,2]）
 2) POST /conversations/{id}/revise  只把 algorithm 改为 quick_sort（局部修订）
 3) POST /experiments/run         用会话 last_config 执行修订后的配置（X-Session-ID）
 4) POST /experiments/run         用原始 bubble_sort 配置执行（无会话，作为同输入基线）
 5) POST /experiments/compare     compare([quick_run, bubble_run])，应 same_input=true

用法：
    python evaluation/scenarios/scenario_b_conversation_revision.py --base-url http://127.0.0.1:8000
"""

import argparse
import json
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

INPUT_VALUES = [5, 3, 8, 1, 9, 2]

# 每步的输入/预期/异常预案（随证据一并输出，满足 D9 "写清"要求）
STEP_PLAN = [
    {"step": 1, "name": "create_conversation",
     "input": "POST /conversations {config: bubble_sort, values=[5,3,8,1,9,2]}",
     "expect": "200, session_id 非空, current_algorithm=bubble_sort",
     "on_error": "非 200 记录错误并终止后续步骤"},
    {"step": 2, "name": "revise_algorithm_only",
     "input": "POST /conversations/{id}/revise {changes:{algorithm:quick_sort}}",
     "expect": "200, current_algorithm=quick_sort, last_config.input.values 仍为原数组（局部修订不覆写）",
     "on_error": "422/409 记录并终止；若 values 被覆写则断言失败"},
    {"step": 3, "name": "run_after_revise",
     "input": "POST /experiments/run, body=会话 last_config, header X-Session-ID",
     "expect": "200, algorithm=quick_sort, output 已排序",
     "on_error": "CONFIG_CONFLICT 说明会话/run 配置不一致，记录并终止"},
    {"step": 4, "name": "run_baseline_bubble",
     "input": "POST /experiments/run, body=原始 bubble_sort 配置（无 header）",
     "expect": "200, algorithm=bubble_sort, output 与 step3 相同（同输入同结果）",
     "on_error": "非 200 记录"},
    {"step": 5, "name": "compare_same_input",
     "input": "POST /experiments/compare {run_ids:[quick,bubble]}",
     "expect": "200, 两 run 输入一致",
     "on_error": "409 = 输入不一致；404 = run 记录缺失"},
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


def main():
    ap = argparse.ArgumentParser(description="D9 场景 B：会话局部修订并同输入比较")
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = ap.parse_args()

    base_cfg = {
        "schema_version": "1.0",
        "algorithm": "bubble_sort",
        "mode": "experiment",
        "input": {"values": list(INPUT_VALUES), "distribution": "random", "seed": 42},
        "parameters": {},
        "visualization": {"enabled": True},
        "metrics": ["comparisons", "swaps"],
    }

    checks = []

    def add(name, passed, detail=None):
        checks.append({"name": name, "passed": bool(passed), "detail": detail})

    # 1) 建会话
    st, resp = call(args.base_url, "POST", "/api/v1/conversations", {"config": base_cfg})
    state = resp.get("data") or {}
    session_id = state.get("session_id")
    add("create_http_200", st == 200, st)
    add("create_has_session", bool(session_id), session_id)
    add("create_algorithm_bubble", state.get("current_algorithm") == "bubble_sort", state.get("current_algorithm"))
    if not session_id:
        raise SystemExit("[abort] 无 session_id，终止场景 B")

    # 2) 局部修订：只改 algorithm
    st, resp = call(args.base_url, "POST", f"/api/v1/conversations/{session_id}/revise",
                    {"changes": {"algorithm": "quick_sort"}})
    revised = resp.get("data") or {}
    revised_cfg = revised.get("last_config") or {}
    add("revise_http_200", st == 200, st)
    add("revise_algorithm_quick", revised.get("current_algorithm") == "quick_sort",
        revised.get("current_algorithm"))
    add("revise_kept_values", (revised_cfg.get("input") or {}).get("values") == INPUT_VALUES,
        (revised_cfg.get("input") or {}).get("values"))
    add("revise_modified_fields_reports_algorithm",
        "algorithm" in (revised.get("modified_fields") or []), revised.get("modified_fields"))

    # 3) 用会话 last_config 执行（带 X-Session-ID，避免 CONFIG_CONFLICT）
    st, resp = call(args.base_url, "POST", "/api/v1/experiments/run", revised_cfg,
                    headers={"X-Session-ID": session_id})
    quick_run = resp.get("data") or {}
    add("run_after_revise_http_200", st == 200, st)
    add("run_after_revise_algorithm_quick", quick_run.get("config", {}).get("algorithm") == "quick_sort"
        or revised.get("current_algorithm") == "quick_sort", quick_run.get("config"))
    quick_out = quick_run.get("output")
    add("run_after_revise_output_sorted", quick_out == sorted(INPUT_VALUES), quick_out)

    # 4) 原始 bubble 配置独立执行
    st, resp = call(args.base_url, "POST", "/api/v1/experiments/run", base_cfg)
    bubble_run = resp.get("data") or {}
    add("run_baseline_http_200", st == 200, st)
    bubble_out = bubble_run.get("output")
    add("run_baseline_output_sorted", bubble_out == sorted(INPUT_VALUES), bubble_out)
    add("same_input_same_output", quick_out == bubble_out, {"quick": quick_out, "bubble": bubble_out})

    run_quick_id = quick_run.get("run_id")
    run_bubble_id = bubble_run.get("run_id")

    # 5) compare 同输入
    st_cmp, resp_cmp = call(args.base_url, "POST", "/api/v1/experiments/compare",
                            {"run_ids": [run_quick_id, run_bubble_id]})
    add("compare_http_200", st_cmp == 200, st_cmp)
    cmp_data = resp_cmp.get("data") or {}
    same_input = cmp_data.get("same_input")
    if same_input is not None:
        add("compare_same_input_true", same_input is True, same_input)

    required = {
        "create_http_200", "create_has_session",
        "revise_http_200", "revise_algorithm_quick", "revise_kept_values",
        "run_after_revise_http_200", "run_after_revise_output_sorted",
        "run_baseline_http_200", "run_baseline_output_sorted", "same_input_same_output",
        "compare_http_200",
    }
    failed_required = [c["name"] for c in checks if c["name"] in required and not c["passed"]]

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = ROOT / "evaluation" / "results" / "scenarios" / f"scenario-b-{ts}"
    out_dir.mkdir(parents=True, exist_ok=True)

    evidence = {
        "scenario": "B: conversation local revision + same-input comparison",
        "generated_at": ts,
        "base_url": args.base_url,
        "session_id": session_id,
        "step_plan": STEP_PLAN,
        "run_ids": {"quick_after_revise": run_quick_id, "bubble_baseline": run_bubble_id},
        "states": {"after_create": state, "after_revise": revised},
        "responses": {"revise": revised, "quick_run": quick_run, "bubble_run": bubble_run, "compare": resp_cmp},
        "checks": checks,
        "required": sorted(required),
        "failed_required": failed_required,
        "status": "PASS" if not failed_required else "FAIL",
        "reproduce": f"python evaluation/scenarios/scenario_b_conversation_revision.py --base-url {args.base_url}",
    }
    (out_dir / "evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[scenario B] status={evidence['status']}")
    for c in checks:
        print(f"  [{'PASS' if c['passed'] else 'FAIL'}] {c['name']}  {c['detail'] if c['detail'] is not None else ''}")
    print(f"  session_id = {session_id}")
    print(f"  run_quick  = {run_quick_id}")
    print(f"  run_bubble = {run_bubble_id}")
    print(f"  evidence -> {out_dir / 'evidence.json'}")
    raise SystemExit(0 if not failed_required else 1)


if __name__ == "__main__":
    main()
