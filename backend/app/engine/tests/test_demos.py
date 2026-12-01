"""D10 固定可复现演示案例单元测试。"""

from __future__ import annotations

import pytest

from app.engine.demos import get_demo_cases, run_all_demo_cases, run_demo_case
from app.engine.tracing import validate_trace_events


def test_demo_cases_metadata_and_constraints() -> None:
    """应至少提供两套固定演示案例（动画小样本 n<=40、性能样本 n<=2000）。"""
    cases = get_demo_cases()
    assert len(cases) >= 2
    by_id = {c["case_id"]: c for c in cases}
    assert "animation_small" in by_id
    assert "performance_large" in by_id
    assert by_id["animation_small"]["input_config"]["size"] <= 40
    assert by_id["performance_large"]["input_config"]["size"] <= 2000


def test_animation_small_demo_full_trace_and_reproducible() -> None:
    """动画小样本应保留完整轨迹与数组快照，且重复运行结果完全一致。"""
    r1 = run_demo_case("animation_small")
    r2 = run_demo_case("animation_small")

    assert r1["visualization_enabled"] is True
    assert r1["all_sorts_comparison"]["same_input"] is True
    assert r1["quick_sort_pivot_comparison"]["same_input"] is True

    for run_a, run_b in zip(
        r1["all_sorts_comparison"]["runs"],
        r2["all_sorts_comparison"]["runs"],
    ):
        assert run_a["validation"]["valid"] is True
        assert run_a["trace_truncated"] is False
        assert len(run_a["trace"]) >= 2
        assert validate_trace_events(run_a["trace"]) == []
        assert all(ev["array"] is not None for ev in run_a["trace"])
        assert run_a["input"] == run_b["input"]
        assert run_a["output"] == run_b["output"]
        assert run_a["trace"] == run_b["trace"]
        assert run_a["metrics"]["comparisons"] == run_b["metrics"]["comparisons"]


def test_performance_large_demo_default_and_truncated_trace() -> None:
    """性能样本默认仅输出统计指标；开启截断模式时应设置 trace_truncated=True 且不存完整数组。"""
    default_run = run_demo_case("performance_large")
    assert default_run["visualization_enabled"] is False
    for run in default_run["all_sorts_comparison"]["runs"]:
        assert run["validation"]["valid"] is True
        assert run["trace"] == []
        assert run["trace_truncated"] is False

    # 快排在 n=500 有序输入下，首枢轴比较次数与递归深度显著高于随机枢轴
    first_row, random_row = default_run["quick_sort_pivot_comparison"]["comparison_table"]
    assert first_row["max_recursion_depth"] == 499
    assert first_row["comparisons"] > random_row["comparisons"]
    assert first_row["max_recursion_depth"] > random_row["max_recursion_depth"]

    # 开启硬限额截断模式
    truncated_run = run_demo_case("performance_large", enable_truncated_trace=True)
    assert truncated_run["visualization_enabled"] is True
    for run in truncated_run["all_sorts_comparison"]["runs"]:
        assert run["trace_truncated"] is True
        assert len(run["trace"]) == truncated_run["trace_limit"]
        assert all(ev["array"] is None for ev in run["trace"])


def test_run_all_and_unknown_demo_case() -> None:
    """一键运行全部演示案例成功；未知案例 ID 应报错。"""
    reports = run_all_demo_cases()
    assert len(reports) == 2
    with pytest.raises(ValueError, match="未知演示案例"):
        run_demo_case("non_existent_demo")
