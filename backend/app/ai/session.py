"""D07 多轮追问的局部修订建议（AV-M1-D07）。

本模块不创建会话状态：状态仍由组员3的 ConversationService 持有。
这里只把自然语言追问收敛为“仅含用户明示字段”的 changes 建议，供 /parse 的
confirmed_changes 使用；未明示字段一律不产出，缺上下文或状态过期则请求澄清。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

SIZE_RE = re.compile(
    r"(?:规模|大小|数量|size|n)\s*(?:改成|改为|设为|调到|到|=|:)?\s*(\d{1,4})",
    re.IGNORECASE,
)
SEED_RE = re.compile(
    r"(?:种子|seed)\s*(?:改成|改为|设为|=|:)\s*(-?\d+)",
    re.IGNORECASE,
)
DISTRIBUTION_RE = re.compile(
    r"(?:分布|distribution)\s*(?:改成|改为|设为|换成|=|:)\s*"
    r"(随机|有序|升序|逆序|倒序|random|sorted|reversed)",
    re.IGNORECASE,
)

DISTRIBUTION_VALUES = {
    "随机": "random", "random": "random",
    "有序": "sorted", "升序": "sorted", "sorted": "sorted",
    "逆序": "reversed", "倒序": "reversed", "reversed": "reversed",
}

FOLLOW_UP_EXAMPLES = (
    {
        "text": "再把规模改成 30",
        "changes": {"input.size": 30},
        "note": "distribution/seed/values 等字段保持继承，不出现在 changes 中",
    },
    {
        "text": "把分布改成逆序",
        "changes": {"input.distribution": "reversed"},
        "note": "只改明示字段；若输入条件随之变化，只能建议条件变化对比",
    },
)


@dataclass(frozen=True)
class RevisionSuggestion:
    changes: dict[str, Any] = field(default_factory=dict)
    modified_fields: list[str] = field(default_factory=list)
    needs_clarification: bool = False
    clarification: str | None = None
    summary: str = ""
    old_run_id: str | None = None
    comparison_hint: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "changes": dict(self.changes),
            "modified_fields": list(self.modified_fields),
            "needs_clarification": self.needs_clarification,
            "clarification": self.clarification,
            "summary": self.summary,
            "old_run_id": self.old_run_id,
            "comparison_hint": self.comparison_hint,
        }


def _clarification(text: str, message: str, old_run_id: str | None) -> RevisionSuggestion:
    return RevisionSuggestion(
        needs_clarification=True,
        clarification=message,
        summary=f"追问“{text[:60]}”未产生状态变更。",
        old_run_id=old_run_id,
    )


def suggest_revision(
    text: str,
    *,
    last_config: Any = None,
    last_run_id: str | None = None,
    session_expired: bool = False,
) -> RevisionSuggestion:
    """把追问转成最小 changes 建议；只接受明示字段。"""
    message = (text or "").strip()
    if session_expired:
        return _clarification(message, "会话已过期，请重新开始后再修改。", last_run_id)
    if last_config is None:
        return _clarification(message, "缺少当前配置，无法确定要修改哪个字段。", last_run_id)
    if not message:
        return _clarification(message, "请输入要明确修改的字段。", last_run_id)

    changes: dict[str, Any] = {}
    size_match = SIZE_RE.search(message)
    if size_match:
        changes["input.size"] = int(size_match.group(1))
    seed_match = SEED_RE.search(message)
    if seed_match:
        changes["input.seed"] = int(seed_match.group(1))
    dist_match = DISTRIBUTION_RE.search(message)
    if dist_match:
        changes["input.distribution"] = DISTRIBUTION_VALUES[dist_match.group(1).lower()]

    if not changes:
        return _clarification(message, "未识别到明确修改字段，请说明字段名和目标值。", last_run_id)

    modified = sorted(changes)
    changed = "、".join(f"{path}={changes[path]}" for path in modified)
    hint = (
        "输入条件变化，只能建议“条件变化对比”，不能作为同输入公平对照。"
        if any(path.startswith("input.") for path in modified)
        else "输入未变化，可作为同输入对比候选。"
    )
    old = f"基于 run_id={last_run_id} 的最后合法配置。" if last_run_id else ""
    return RevisionSuggestion(
        changes=changes,
        modified_fields=modified,
        summary="{}{}仅建议修改 {}；其余字段继承。".format(old, "用户明示：" if not old else "", changed),
        old_run_id=last_run_id,
        comparison_hint=hint,
    )
