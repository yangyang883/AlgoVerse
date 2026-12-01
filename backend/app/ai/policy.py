"""D09 模型请求策略的单一元数据来源（AV-M1-D09）。

这里只声明策略与交接字段，不实现第二套调度器：
- 单次请求超时由 QwenProvider 的 httpx.Timeout 执行；
- Schema 非法最多修复一次，由 planner.parse 执行；
- 调用次数与工具预算仅作为建议值交给组员3在服务层实施。
"""
from __future__ import annotations

import os
from dataclasses import dataclass

DEFAULT_TIMEOUT_SECONDS = 30.0
MAX_SCHEMA_REPAIRS = 1
MODEL_CALL_BUDGET = MAX_SCHEMA_REPAIRS + 1
TOOL_CALL_BUDGET_SUGGESTION = 4


@dataclass(frozen=True)
class RequestPolicy:
    timeout_seconds: float
    max_schema_repairs: int
    model_call_budget: int
    tool_call_budget_suggestion: int
    notes: tuple[str, ...]


def current_policy() -> RequestPolicy:
    """读取.env/环境覆盖的超时；其余为冻结策略，避免AI侧自行扩权。"""
    raw = os.environ.get("QWEN_TIMEOUT")
    try:
        timeout = float(raw) if raw else DEFAULT_TIMEOUT_SECONDS
    except ValueError:
        timeout = DEFAULT_TIMEOUT_SECONDS
    return RequestPolicy(
        timeout_seconds=timeout,
        max_schema_repairs=MAX_SCHEMA_REPAIRS,
        model_call_budget=MODEL_CALL_BUDGET,
        tool_call_budget_suggestion=TOOL_CALL_BUDGET_SUGGESTION,
        notes=(
            "timeout 由 QwenProvider 的 httpx.Timeout 执行",
            "Schema 非法只允许一次修复；原始错误类别写入 repair.reason",
            "model_call_budget 与 tool_call_budget_suggestion 仅供组员3服务层参考",
            "超时/不可用/澄清/校验错误按已确认的 HTTP 码映射",
        ),
    )


def as_dict(policy: RequestPolicy | None = None) -> dict[str, object]:
    value = policy or current_policy()
    return {
        "timeout_seconds": value.timeout_seconds,
        "max_schema_repairs": value.max_schema_repairs,
        "model_call_budget": value.model_call_budget,
        "tool_call_budget_suggestion": value.tool_call_budget_suggestion,
        "notes": list(value.notes),
    }
