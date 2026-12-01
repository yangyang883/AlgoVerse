"""组员 2 算法引擎与组员 3 D9 比较接口及组员 4 动画播放的端到端联调测试。

覆盖内容：
1. 双策略快速排序（first vs random）通过 /api/v1/experiments/run 落库生成真实 run_id，
   再通过 /api/v1/experiments/compare 验证同输入、同口径公平对照及指标实际变化。
2. D10 固定演示案例与反例场景接入 D9 比较接口，验证不同算法与退化反例的真实对照。
3. 不同输入数组提交比较接口时返回 409，保证公平对照约束。
4. 按前端 frontend/src/lib/trace.ts（traceFrames）与 SortPlayer.vue 规则校验轨迹可播放性。
"""

from __future__ import annotations

import math
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.engine.counterexamples import build_counterexample_scenarios
from app.engine.demos import get_demo_cases
from app.main import app


def _replay_like_frontend_trace_frames(result: dict[str, Any]) -> tuple[list[list[int]], str]:
    """按 frontend/src/lib/trace.ts 中 traceFrames 的等价逻辑逐帧回放轨迹。"""
    values = list(result["input"])
    frames: list[list[int]] = [list(values)]
    for event in result["trace"]:
        if event.get("array") is not None:
            arr = event["array"]
            if len(arr) != len(values) or any(
                isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
                for v in arr
            ):
                return frames, "轨迹快照无效，已停止回放。"
            values = list(arr)
        elif event["type"] == "swap":
            indices = event.get("indices") or []
            if len(indices) < 2 or not all(
                isinstance(i, int) and 0 <= i < len(values) for i in indices[:2]
            ):
                return frames, "交换事件缺少有效索引，已停止回放。"
            a, b = indices[0], indices[1]
            values[a], values[b] = values[b], values[a]
        elif event["type"] == "write":
            indices = event.get("indices") or []
            val = (event.get("metadata") or {}).get("value")
            if (
                not indices
                or not isinstance(indices[0], int)
                or not (0 <= indices[0] < len(values))
                or isinstance(val, bool)
                or not isinstance(val, (int, float))
                or not math.isfinite(val)
            ):
                return frames, "写入事件缺少数据，已停止回放。"
            values[indices[0]] = int(val)
        frames.append(list(values))
    warning = (
        "后端轨迹已截断；仅回放已返回的事件。最终结果见下方验证区。"
        if result["trace_truncated"]
        else ""
    )
    return frames, warning


def _post_run(client: TestClient, payload: dict[str, Any]) -> dict[str, Any]:
    resp = client.post("/api/v1/experiments/run", json=payload)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["error"] is None
    return body["data"]


def test_dual_pivot_quick_sort_fair_compare_via_d9_api() -> None:
    """双策略快排在相同有序输入下通过 /experiments/compare 公平对照并体现真实指标差异。"""
    client = TestClient(app)
    shared_values = list(range(1, 21))

    first_run = _post_run(
        client,
        {
            "algorithm": "quick_sort",
            "input": {"values": shared_values, "seed": 2026},
            "parameters": {"pivot_strategy": "first"},
            "visualization": {"enabled": True},
        },
    )
    random_run = _post_run(
        client,
        {
            "algorithm": "quick_sort",
            "input": {"values": shared_values, "seed": 2026},
            "parameters": {"pivot_strategy": "random", "seed": 2026},
            "visualization": {"enabled": True},
        },
    )

    cmp_resp = client.post(
        "/api/v1/experiments/compare",
        json={"run_ids": [first_run["run_id"], random_run["run_id"]]},
    )
    assert cmp_resp.status_code == 200, cmp_resp.text
    cmp_data = cmp_resp.json()["data"]
    assert cmp_data["same_input"] is True
    assert len(cmp_data["runs"]) == 2

    r_first, r_random = cmp_data["runs"]
    assert r_first["input"] == r_random["input"] == shared_values
    assert r_first["output"] == r_random["output"] == sorted(shared_values)
    assert set(r_first["metrics"].keys()) == set(r_random["metrics"].keys())
    # 首元素枢轴在有序数组上比较次数与最大递归深度应显著高于随机枢轴
    assert r_first["metrics"]["comparisons"] == 190
    assert r_first["metrics"]["max_recursion_depth"] == 19
    assert r_first["metrics"]["comparisons"] > r_random["metrics"]["comparisons"]
    assert r_first["metrics"]["max_recursion_depth"] > r_random["metrics"]["max_recursion_depth"]

    # 校验两个 run_id 均可由 GET /experiments/{run_id} 正常回查，且轨迹可被前端无警告回放
    for run in (r_first, r_random):
        get_resp = client.get(f"/api/v1/experiments/{run['run_id']}")
        assert get_resp.status_code == 200
        assert get_resp.json()["data"]["run_id"] == run["run_id"]
        frames, warning = _replay_like_frontend_trace_frames(run)
        assert warning == ""
        assert len(frames) > 1
        assert len(run["input"]) <= 40
        assert frames[0] == run["input"]
        assert frames[-1] == run["output"]


def test_counterexample_and_demo_cases_via_d9_compare_api() -> None:
    """反例与 D10 固定演示案例接入 D9 比较接口，验证切换算法与退化反例的真实对照。"""
    client = TestClient(app)

    # 1. 反例场景：首枢轴有序退化（n=30）vs 随机枢轴同输入对照
    scenarios = {s["case_id"]: s for s in build_counterexample_scenarios(degradation_size=30, seed=42)}
    sorted_deg_array = scenarios["quick_sort_first_sorted_degradation"]["array"]

    ce_first = _post_run(
        client,
        {
            "algorithm": "quick_sort",
            "input": {"values": sorted_deg_array, "seed": 42},
            "parameters": {"pivot_strategy": "first"},
            "visualization": {"enabled": True},
        },
    )
    ce_random = _post_run(
        client,
        {
            "algorithm": "quick_sort",
            "input": {"values": sorted_deg_array, "seed": 42},
            "parameters": {"pivot_strategy": "random", "seed": 42},
            "visualization": {"enabled": True},
        },
    )
    ce_cmp = client.post(
        "/api/v1/experiments/compare",
        json={"run_ids": [ce_first["run_id"], ce_random["run_id"]]},
    )
    assert ce_cmp.status_code == 200
    assert ce_cmp.json()["data"]["same_input"] is True
    assert ce_first["metrics"]["comparisons"] == 435
    assert ce_first["metrics"]["max_recursion_depth"] == 29
    assert ce_first["metrics"]["comparisons"] > ce_random["metrics"]["comparisons"]
    assert ce_first["metrics"]["max_recursion_depth"] > ce_random["metrics"]["max_recursion_depth"]

    # 2. D10 动画小样本演示案例：四算法同输入对比 + 前端逐帧回放校验
    demo_anim = next(c for c in get_demo_cases() if c["case_id"] == "animation_small")
    input_cfg = demo_anim["input_config"]
    run_ids: list[str] = []
    for algo in demo_anim["algorithms"]:
        params = {"pivot_strategy": "random", "seed": input_cfg["seed"]} if algo == "quick_sort" else {}
        run = _post_run(
            client,
            {
                "algorithm": algo,
                "input": {
                    "size": input_cfg["size"],
                    "distribution": input_cfg["distribution"],
                    "seed": input_cfg["seed"],
                },
                "parameters": params,
                "visualization": {"enabled": True},
            },
        )
        run_ids.append(run["run_id"])
        frames, warning = _replay_like_frontend_trace_frames(run)
        assert warning == ""
        assert frames[0] == run["input"]
        assert frames[-1] == run["output"]

    all_cmp = client.post("/api/v1/experiments/compare", json={"run_ids": run_ids})
    assert all_cmp.status_code == 200
    cmp_runs = all_cmp.json()["data"]["runs"]
    assert all_cmp.json()["data"]["same_input"] is True
    assert len(cmp_runs) == 4
    # 验证不同算法在相同输入上产生真实可区分的比较/交换/写入指标
    comparisons_set = {r["metrics"]["comparisons"] for r in cmp_runs}
    assert len(comparisons_set) >= 3


def test_d9_compare_rejects_mismatched_inputs() -> None:
    """不同输入数组提交至 /api/v1/experiments/compare 时应返回 409 拒绝不公平对照。"""
    client = TestClient(app)
    r1 = _post_run(client, {"algorithm": "bubble_sort", "input": {"values": [3, 1, 2]}})
    r2 = _post_run(client, {"algorithm": "merge_sort", "input": {"values": [4, 2, 1]}})
    resp = client.post("/api/v1/experiments/compare", json={"run_ids": [r1["run_id"], r2["run_id"]]})
    assert resp.status_code == 409


@pytest.mark.parametrize("algorithm", ["bubble_sort", "insertion_sort", "quick_sort", "merge_sort"])
def test_trace_events_replayable_without_array_snapshots(algorithm: str) -> None:
    """即使前端仅按事件增量回放（无 array 快照），四种排序的 swap/write 轨迹也应合法可播。"""
    client = TestClient(app)
    params = {"pivot_strategy": "first"} if algorithm == "quick_sort" else {}
    run = _post_run(
        client,
        {
            "algorithm": algorithm,
            "input": {"values": [5, 1, 4, 2, 3]},
            "parameters": params,
            "visualization": {"enabled": True},
        },
    )
    stripped_run = {
        **run,
        "trace": [{**ev, "array": None} for ev in run["trace"]],
    }
    frames, warning = _replay_like_frontend_trace_frames(stripped_run)
    assert warning == ""
    assert frames[0] == [5, 1, 4, 2, 3]
    assert frames[-1] == [1, 2, 3, 4, 5]
