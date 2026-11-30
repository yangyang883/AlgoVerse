"""反例与边界测试场景单元测试（D10 扩展版）。"""

from __future__ import annotations

from app.engine.counterexamples import run_counterexamples


def test_counterexamples_cover_all_required_scenarios() -> None:
    """应覆盖全部 11 类标准边界与退化场景，并记录分布、种子与客观退化结论。"""
    reports = run_counterexamples(degradation_size=30, seed=42)
    assert len(reports) == 11

    case_map = {item["case_id"]: item for item in reports}
    expected_ids = {
        "empty_array",
        "single_element",
        "already_sorted",
        "reverse_sorted",
        "all_equal",
        "with_duplicates",
        "small_random",
        "nearly_sorted",
        "quick_sort_first_sorted_degradation",
        "quick_sort_first_reverse_degradation",
        "quick_sort_first_nearly_sorted_degradation",
    }
    assert set(case_map.keys()) == expected_ids

    for item in reports:
        assert item["validation_passed"] is True
        assert item["validation"]["valid"] is True
        assert item["distribution"] in ("random", "sorted", "reverse", "duplicates", "nearly_sorted")
        assert item["seed"] == 42
        assert "算法理论上一定最坏" not in item["observation"]

    # 首元素枢轴快排在有序、逆序与近有序输入下应真实暴露比较次数/递归深度退化
    for deg_id in (
        "quick_sort_first_sorted_degradation",
        "quick_sort_first_reverse_degradation",
        "quick_sort_first_nearly_sorted_degradation",
    ):
        deg = case_map[deg_id]
        assert deg["pivot_strategy"] == "first"
        assert deg["degradation_triggered"] is True
        assert "当前实现在该输入下出现比较次数/递归深度退化" in deg["observation"]

    assert case_map["quick_sort_first_sorted_degradation"]["max_recursion_depth"] == 29
    assert case_map["quick_sort_first_sorted_degradation"]["comparisons"] == 435
    assert case_map["quick_sort_first_reverse_degradation"]["max_recursion_depth"] == 29
    assert case_map["quick_sort_first_reverse_degradation"]["comparisons"] == 435
