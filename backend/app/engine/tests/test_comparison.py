"""D10 对比实验入口与快速排序双策略对照单元测试。"""

from __future__ import annotations

import pytest

from app.engine.comparison import (
    compare_algorithms_on_same_input,
    compare_experiments,
    compare_quick_sort_pivots,
)
from app.engine.config import ConfigValidationError


def test_compare_experiments_same_and_different_inputs() -> None:
    """同输入对比应标记 same_input=True；不同输入应显式标记 same_input=False 并给出警告。"""
    same = compare_experiments(
        [
            {"algorithm": "bubble_sort", "input": {"size": 20, "distribution": "random", "seed": 42}},
            {"algorithm": "insertion_sort", "input": {"size": 20, "distribution": "random", "seed": 42}},
            {"algorithm": "merge_sort", "input": {"size": 20, "distribution": "random", "seed": 42}},
        ]
    )
    assert same["same_input"] is True
    assert same["seed"] == 42
    assert len(same["comparison_table"]) == 3
    for row in same["comparison_table"]:
        assert row["valid"] is True
        assert row["validation"]["valid"] is True
        assert row["distribution"] == "random"
        assert row["seed"] == 42

    diff = compare_experiments(
        [
            {"algorithm": "bubble_sort", "input": {"array": [3, 1, 2]}},
            {"algorithm": "merge_sort", "input": {"array": [5, 4, 1]}},
        ]
    )
    assert diff["same_input"] is False
    assert "不一致" in diff["notes"]


@pytest.mark.parametrize("distribution", ["sorted", "reverse", "nearly_sorted"])
def test_compare_quick_sort_pivots_reproducible_and_exposes_degradation(distribution: str) -> None:
    """快排 first 与 random 在相同种子下可复现，且在有序/逆序/近有序下真实体现差异。"""
    r1 = compare_quick_sort_pivots(
        input_config={"size": 60, "distribution": distribution, "seed": 2026},
        pivot_seed=2026,
    )
    r2 = compare_quick_sort_pivots(
        input_config={"size": 60, "distribution": distribution, "seed": 2026},
        pivot_seed=2026,
    )
    assert r1["same_input"] is True
    assert r1["pivot_seed"] == 2026
    first_row, random_row = r1["comparison_table"]
    first_row_2, random_row_2 = r2["comparison_table"]

    assert first_row["comparisons"] == first_row_2["comparisons"]
    assert random_row["comparisons"] == random_row_2["comparisons"]
    assert first_row["max_recursion_depth"] == first_row_2["max_recursion_depth"]
    assert random_row["max_recursion_depth"] == random_row_2["max_recursion_depth"]
    assert first_row["comparisons"] > random_row["comparisons"]
    assert first_row["max_recursion_depth"] > random_row["max_recursion_depth"]


def test_compare_rejects_invalid_configs() -> None:
    """少于 2 份配置或包含非法算法/参数时应抛出 ConfigValidationError。"""
    with pytest.raises(ConfigValidationError):
        compare_experiments([{"algorithm": "bubble_sort", "input": {"array": [1, 2]}}])

    with pytest.raises(ConfigValidationError):
        compare_algorithms_on_same_input(["bubble_sort"], input_config={"size": 10})

    with pytest.raises(ConfigValidationError):
        compare_quick_sort_pivots(
            input_config={"size": 10, "distribution": "sorted", "seed": 42},
            strategies=["first", "invalid_pivot"],
        )
