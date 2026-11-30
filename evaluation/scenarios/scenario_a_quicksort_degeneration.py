"""D8 场景 A：有序输入下快速排序首枢轴退化，与 random 枢轴同输入对比。

交付要求（docs/guides/member-5-evaluation/d06-d10.md）：
- 固定场景 A：有序输入快排首枢轴退化与双策略对比，保留数组和指标
- 演示脚本与原始 run_id 对应，结果可重跑

用法：
    python evaluation/scenarios/scenario_a_quicksort_degeneration.py \
        --base-url http://127.0.0.1:8000 --n 16 --seed 42

输出：evaluation/results/scenarios/scenario-a-<UTC时间戳>/evidence.json
退出码 0 = 所有必需断言通过；1 = 有断言失败（不吞错误）。
"""

import argparse
import json
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def post(base_url, path, body):
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        base_url.rstrip("/") + path, data=data,
        headers={"Content-Type": "application/json"}, method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8"))
        except Exception:
            return e.code, {"raw": "<non-json>"}
    except Exception as e:  # 网络层
        return None, {"transport_error": str(e)}


def build_config(n, seed, pivot):
    # 有序输入：0..n-1，确定性，可重跑
    return {
        "schema_version": "1.0",
        "algorithm": "quick_sort",
        "mode": "experiment",
        "input": {"values": list(range(n)), "distribution": "sorted", "seed": seed},
        "parameters": {"pivot_strategy": pivot},
        "visualization": {"enabled": True},  # n<=40 时允许，保留 trace 供对照
        "metrics": ["comparisons", "swaps", "elapsed_ms"],
    }


def run_case(base_url, cfg):
    status, payload = post(base_url, "/api/v1/experiments/run", cfg)
    return status, payload


def main():
    ap = argparse.ArgumentParser(description="D8 场景 A：快排首枢轴退化 vs random 枢轴")
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    ap.add_argument("--n", type=int, default=16, help="有序数组规模（<=40 以便保留 trace）")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    if args.n > 40:
        raise SystemExit("n 必须 <=40 才能保留可视化 trace（后端限制 visualization<=40）")

    cfg_first = build_config(args.n, args.seed, "first")
    cfg_random = build_config(args.n, args.seed, "random")

    st_first, resp_first = run_case(args.base_url, cfg_first)
    st_random, resp_random = run_case(args.base_url, cfg_random)

    checks = []

    def add(name, passed, detail=None):
        checks.append({"name": name, "passed": bool(passed), "detail": detail})

    ok_first = st_first == 200 and isinstance(resp_first.get("data"), dict)
    ok_random = st_random == 200 and isinstance(resp_random.get("data"), dict)
    add("run_first_http_200", st_first == 200, st_first)
    add("run_random_http_200", st_random == 200, st_random)

    d_first = resp_first.get("data") or {}
    d_random = resp_random.get("data") or {}
    input_sorted = list(range(args.n))

    if ok_first and ok_random:
        add("first_output_sorted", d_first.get("output") == input_sorted, d_first.get("output"))
        add("random_output_sorted", d_random.get("output") == input_sorted, d_random.get("output"))
        add("first_validation_valid", (d_first.get("validation") or {}).get("valid") is True,
            d_first.get("validation"))
        add("random_validation_valid", (d_random.get("validation") or {}).get("valid") is True,
            d_random.get("validation"))

        m_first = d_first.get("metrics") or {}
        m_random = d_random.get("metrics") or {}
        c_first = m_first.get("comparisons")
        c_random = m_random.get("comparisons")
        dep_first = m_first.get("max_recursion_depth")
        dep_random = m_random.get("max_recursion_depth")

        # 核心断言：首枢轴在有序输入上明显退化
        add("first_more_comparisons_than_random",
            isinstance(c_first, (int, float)) and isinstance(c_random, (int, float)) and c_first > c_random,
            {"first": c_first, "random": c_random})
        # 观测：最坏情况比较次数 == n(n-1)/2
        expected_worst = args.n * (args.n - 1) // 2
        add("first_matches_worst_case_n(n-1)/2", c_first == expected_worst,
            {"expected": expected_worst, "actual": c_first})
        add("first_deeper_recursion", isinstance(dep_first, (int, float)) and isinstance(dep_random, (int, float))
            and dep_first > dep_random, {"first": dep_first, "random": dep_random})

        run_id_first = d_first.get("run_id")
        run_id_random = d_random.get("run_id")
        add("distinct_run_ids", run_id_first != run_id_random, {"first": run_id_first, "random": run_id_random})

        # compare API：同输入两 run 对比
        st_cmp, resp_cmp = post(args.base_url, "/api/v1/experiments/compare",
                                {"run_ids": [run_id_first, run_id_random]})
        add("compare_http_200", st_cmp == 200, st_cmp)
    else:
        run_id_first = None
        run_id_random = None
        resp_cmp = {}
        st_cmp = None

    # 必需断言（决定退出码）
    required = {
        "run_first_http_200", "run_random_http_200",
        "first_output_sorted", "random_output_sorted",
        "first_validation_valid", "random_validation_valid",
        "first_more_comparisons_than_random",
        "compare_http_200",
    }
    failed_required = [c["name"] for c in checks if c["name"] in required and not c["passed"]]

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = ROOT / "evaluation" / "results" / "scenarios" / f"scenario-a-{ts}"
    out_dir.mkdir(parents=True, exist_ok=True)

    evidence = {
        "scenario": "A: quicksort first-pivot degeneration vs random pivot",
        "generated_at": ts,
        "base_url": args.base_url,
        "input": {"array_kind": "sorted", "n": args.n, "seed": args.seed, "values": input_sorted},
        "requests": {"first": cfg_first, "random": cfg_random},
        "responses": {"first": resp_first, "random": resp_random, "compare": resp_cmp},
        "run_ids": {"first": run_id_first, "random": run_id_random},
        "metrics": {
            "first": (d_first.get("metrics") or {}),
            "random": (d_random.get("metrics") or {}),
        },
        "checks": checks,
        "required": sorted(required),
        "failed_required": failed_required,
        "status": "PASS" if not failed_required else "FAIL",
        "reproduce": (
            f"python evaluation/scenarios/scenario_a_quicksort_degeneration.py "
            f"--base-url {args.base_url} --n {args.n} --seed {args.seed}"
        ),
    }
    (out_dir / "evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[scenario A] status={evidence['status']}")
    for c in checks:
        flag = "PASS" if c["passed"] else "FAIL"
        print(f"  [{flag}] {c['name']}  {c['detail'] if c['detail'] is not None else ''}")
    print(f"  run_id(first)  = {run_id_first}")
    print(f"  run_id(random) = {run_id_random}")
    print(f"  evidence -> {out_dir / 'evidence.json'}")
    raise SystemExit(0 if not failed_required else 1)


if __name__ == "__main__":
    main()
