"""固定可复现演示案例模块（D10 交付）。

提供至少两套固定随机种子的可复现演示案例，供后续答辩演示与组员 5 评测使用：
1. animation_small（动画小样本，n <= 40）：保留完整轨迹与每步数组快照。
2. performance_large（性能样本，n <= 2000）：默认仅输出统计指标，支持开启轨迹截断演示。
"""

from __future__ import annotations

import json
from copy import deepcopy
from typing import Any

from app.engine.comparison import (
    compare_algorithms_on_same_input,
    compare_quick_sort_pivots,
)

# 固定演示案例清单（所有案例固定 seed，重复运行指标与轨迹完全一致）
_DEMO_CASES: dict[str, dict[str, Any]] = {
    "animation_small": {
        "case_id": "animation_small",
        "title": "动画小样本演示（四排序同输入 + 快排双策略对照）",
        "category": "animation",
        "description": "n=16 固定种子样本，开启完整轨迹与每步数组快照，适合前端动画播放演示。",
        "input_config": {
            "size": 16,
            "distribution": "random",
            "seed": 2026,
            "array": None,
        },
        "pivot_input_config": {
            "size": 16,
            "distribution": "sorted",
            "seed": 2026,
            "array": None,
        },
        "algorithms": ["bubble_sort", "insertion_sort", "quick_sort", "merge_sort"],
        "visualization": {"enabled": True, "trace_limit": 5000},
    },
    "performance_large": {
        "case_id": "performance_large",
        "title": "性能样本演示（四排序同输入 + 快排首/随机枢轴退化对照）",
        "category": "performance",
        "description": "n=500 固定种子样本，默认关闭详细轨迹仅输出统计指标；可选开启硬限额截断模式。",
        "input_config": {
            "size": 500,
            "distribution": "random",
            "seed": 2026,
            "array": None,
        },
        "pivot_input_config": {
            "size": 500,
            "distribution": "sorted",
            "seed": 2026,
            "array": None,
        },
        "algorithms": ["bubble_sort", "insertion_sort", "quick_sort", "merge_sort"],
        "visualization": {"enabled": False, "trace_limit": 500},
    },
}


def get_demo_cases() -> list[dict[str, Any]]:
    """返回全部固定演示案例的元数据定义（深拷贝）。"""
    return [deepcopy(item) for item in _DEMO_CASES.values()]


def run_demo_case(
    case_id: str,
    *,
    enable_truncated_trace: bool = False,
) -> dict[str, Any]:
    """执行指定固定演示案例并返回可复现的四排序对比与快排双策略对比结果。

    参数:
        case_id: 演示案例 ID（animation_small 或 performance_large）。
        enable_truncated_trace: 仅对性能样本生效；为 True 时开启轨迹并应用硬限额截断。
    """
    if case_id not in _DEMO_CASES:
        raise ValueError(f"未知演示案例: {case_id}，可选值: {', '.join(_DEMO_CASES)}")

    spec = _DEMO_CASES[case_id]
    vis_enabled = bool(spec["visualization"]["enabled"])
    trace_limit = int(spec["visualization"]["trace_limit"])
    if case_id == "performance_large" and enable_truncated_trace:
        vis_enabled = True

    seed = int(spec["input_config"]["seed"])
    all_sorts = compare_algorithms_on_same_input(
        list(spec["algorithms"]),
        input_config=deepcopy(spec["input_config"]),
        parameters_map={"quick_sort": {"pivot_strategy": "random", "seed": seed}},
        visualization_enabled=vis_enabled,
        trace_limit=trace_limit,
    )
    pivot_comparison = compare_quick_sort_pivots(
        input_config=deepcopy(spec["pivot_input_config"]),
        strategies=["first", "random"],
        pivot_seed=seed,
        visualization_enabled=vis_enabled,
        trace_limit=trace_limit,
    )

    return {
        "case_id": spec["case_id"],
        "title": spec["title"],
        "category": spec["category"],
        "seed": seed,
        "visualization_enabled": vis_enabled,
        "trace_limit": trace_limit,
        "all_sorts_comparison": all_sorts,
        "quick_sort_pivot_comparison": pivot_comparison,
    }


def run_all_demo_cases() -> list[dict[str, Any]]:
    """依次运行全部固定演示案例，便于一键回归验证或生成评测报告。"""
    return [run_demo_case(case_id) for case_id in _DEMO_CASES]


if __name__ == "__main__":
    summary = []
    for report in run_all_demo_cases():
        summary.append(
            {
                "case_id": report["case_id"],
                "seed": report["seed"],
                "visualization_enabled": report["visualization_enabled"],
                "all_sorts": report["all_sorts_comparison"]["comparison_table"],
                "quick_sort_pivots": report["quick_sort_pivot_comparison"]["comparison_table"],
            }
        )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
