"""D08 意图路由与工具白名单建议（AV-M1-D08）。

边界：本模块只输出结构化建议并做强校验，不执行工具、不访问执行器、不持有会话状态。
白名单的最终校验、状态流转和实际调用入口由组员3在服务层负责；这里提前拒绝
未知工具、额外参数和越权调用，避免把模型输出直接变成可执行动作。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.ai import errors

TOOL_WHITELIST = (
    "search_knowledge",
    "get_algorithm_capability",
    "generate_dataset",
    "run_registered_algorithm",
    "validate_result",
    "compare_runs",
    "summarize_experiment",
)

TOOL_ARGUMENT_KEYS: dict[str, frozenset[str]] = {
    "search_knowledge": frozenset({"query", "top_k"}),
    "get_algorithm_capability": frozenset({"algorithm"}),
    "generate_dataset": frozenset({"size", "distribution", "seed", "values"}),
    "run_registered_algorithm": frozenset({"algorithm", "config"}),
    "validate_result": frozenset({"run_id", "expectation"}),
    "compare_runs": frozenset({"run_ids"}),
    "summarize_experiment": frozenset({"run_id", "scope"}),
}

_SUGGESTION_KEYS = frozenset({"tool", "arguments", "reason"})


@dataclass(frozen=True)
class ToolSuggestion:
    """一条待组员3复核的工具建议；reason 用于人工追踪，不构成执行授权。"""

    tool: str
    arguments: dict[str, Any] = field(default_factory=dict)
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"tool": self.tool, "arguments": dict(self.arguments), "reason": self.reason}


@dataclass(frozen=True)
class IntentRoute:
    intent: str
    suggestions: list[ToolSuggestion] = field(default_factory=list)
    needs_clarification: bool = False
    clarification: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "intent": self.intent,
            "suggestions": [item.to_dict() for item in self.suggestions],
            "needs_clarification": self.needs_clarification,
            "clarification": self.clarification,
        }


def validate_suggestions(items: list[Any]) -> list[ToolSuggestion]:
    """校验模型建议；未知工具/额外参数/越权键一律抛错，不返回可执行对象。"""
    validated: list[ToolSuggestion] = []
    for item in items:
        if not isinstance(item, dict):
            raise errors.AIError(
                errors.TOOL_ARGUMENTS_INVALID,
                "工具建议必须是对象",
                {"item": str(item)[:200]},
            )
        extra_top = set(item.keys()) - _SUGGESTION_KEYS
        if extra_top:
            raise errors.AIError(
                errors.TOOL_ARGUMENTS_INVALID,
                "工具建议含未知字段",
                {"fields": sorted(extra_top)},
            )
        tool = item.get("tool")
        if tool not in TOOL_WHITELIST:
            raise errors.AIError(
                errors.UNKNOWN_TOOL,
                "建议了白名单外的工具",
                {"tool": str(tool)},
            )
        arguments = item.get("arguments", {})
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            raise errors.AIError(
                errors.TOOL_ARGUMENTS_INVALID,
                "工具参数必须是对象",
                {"tool": tool},
            )
        extra_args = set(arguments.keys()) - TOOL_ARGUMENT_KEYS[str(tool)]
        if extra_args:
            raise errors.AIError(
                errors.TOOL_ARGUMENTS_INVALID,
                "工具参数含白名单外字段",
                {"tool": tool, "fields": sorted(extra_args)},
            )
        reason = item.get("reason", "")
        if not isinstance(reason, str):
            raise errors.AIError(
                errors.TOOL_ARGUMENTS_INVALID,
                "工具建议理由必须是字符串",
                {"tool": tool},
            )
        validated.append(ToolSuggestion(str(tool), dict(arguments), reason))
    return validated


def filter_suggestions(items: list[Any]) -> list[ToolSuggestion]:
    """逐条过滤模型建议；未授权建议直接丢弃，绝不进入执行链。"""
    kept: list[ToolSuggestion] = []
    for item in items:
        try:
            kept.extend(validate_suggestions([item]))
        except errors.AIError:
            continue
    return kept


def _detected_algorithm(text: str) -> str | None:
    lowered = text.lower()
    if "冒泡" in lowered or "bubble" in lowered:
        return "bubble_sort"
    if "插入" in lowered or "insertion" in lowered:
        return "insertion_sort"
    if "快排" in lowered or "快速" in lowered or "quick" in lowered:
        return "quick_sort"
    if "归并" in lowered or "merge" in lowered:
        return "merge_sort"
    return None


def route_intent(text: str) -> IntentRoute:
    """规则化意图路由，输出建议而非执行动作；不识别时要求澄清。"""
    message = (text or "").strip()
    if not message:
        return IntentRoute("unknown", needs_clarification=True, clarification="请输入问题或实验请求")
    lowered = message.lower()

    if any(k in message for k in ("知识", "文档", "原理", "复杂度", "什么是", "怎么", "为什么")):
        return IntentRoute(
            "knowledge_qa",
            [ToolSuggestion("search_knowledge", {"query": message, "top_k": 4},
                            "需要可核查的知识来源")],
        )
    if any(k in message for k in ("能力", "支持哪些", "算法列表", "有哪些算法")):
        return IntentRoute(
            "capability",
            [ToolSuggestion("get_algorithm_capability", {}, "需要确认算法是否可执行")],
        )
    if any(k in message for k in ("对比", "比较", "两个 run", "多轮")):
        return IntentRoute(
            "comparison",
            [ToolSuggestion("compare_runs", {}, "需要组员3补齐 run_ids 并校验同输入")],
        )
    if any(k in message for k in ("验证", "校验", "对不对", "结果正确")):
        return IntentRoute(
            "validation",
            [ToolSuggestion("validate_result", {}, "需要组员3提供 run_id 与期望")],
        )
    if any(k in message for k in ("总结", "报告", "解释", "说明")):
        return IntentRoute(
            "summarization",
            [ToolSuggestion("summarize_experiment", {}, "需要组员3提供已完成的 run_id")],
        )
    if any(k in message for k in ("生成", "数据集", "随机数组", "样本")):
        return IntentRoute(
            "dataset",
            [ToolSuggestion("generate_dataset", {}, "需要组员3确认规模与分布参数")],
        )
    if any(k in message for k in ("运行", "执行", "排序", "跑")) or "run" in lowered:
        algorithm = _detected_algorithm(message)
        suggestion = ToolSuggestion(
            "run_registered_algorithm",
            {"algorithm": algorithm} if algorithm else {},
            "需要组员3校验配置并执行已注册算法",
        )
        return IntentRoute(
            "experiment",
            [suggestion],
            needs_clarification=algorithm is None,
            clarification=None if algorithm else "请明确要执行的已注册算法",
        )
    return IntentRoute(
        "unknown",
        needs_clarification=True,
        clarification="无法判断是知识问答还是实验请求，请补充说明",
    )
