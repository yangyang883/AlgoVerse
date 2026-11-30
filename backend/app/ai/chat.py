"""D06 知识问答与来源引用（AV-M1-D06）。

职责：把 D05 的 RagAnswer 整理成可交接的 ChatAnswer：
- Top-k 固定收敛到 3–5；按 source_id 去重并保留最高分；
- 回答正文用 [source_id] 引用，sources 字段只给真实检索到的 ID；
- 显式区分“检索无结果”“索引/嵌入不可用”“模型失败”，失败时不编造来源。

本模块不创建会话状态；state 由组员3的服务层填入 ChatResult。
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Callable

from app.ai import errors
from app.ai.rag import DEFAULT_TOP_K, Index, RagAnswer

MIN_TOP_K = 3
MAX_TOP_K = 5

FAILURE_NONE = "none"
FAILURE_RETRIEVAL_EMPTY = "retrieval_empty"
FAILURE_INDEX_MISSING = "index_missing"
FAILURE_EMBEDDING_UNAVAILABLE = "embedding_unavailable"
FAILURE_RAG_UNAVAILABLE = "rag_unavailable"
FAILURE_MODEL_UNAVAILABLE = "model_unavailable"

_FAILURE_NOTICES = {
    FAILURE_RETRIEVAL_EMPTY: "检索无结果，不写假来源。",
    FAILURE_INDEX_MISSING: "索引不可用，本次不生成回答。",
    FAILURE_EMBEDDING_UNAVAILABLE: "嵌入不可用，本次不生成回答。",
    FAILURE_RAG_UNAVAILABLE: "检索链路不可用，本次不生成回答。",
    FAILURE_MODEL_UNAVAILABLE: "模型服务失败，未生成模型回答。",
}


@dataclass(frozen=True)
class ChatAnswer:
    """AI 侧答案；source_ids 可直接放进组员3的 ChatResult.sources。"""

    question: str
    answer: str
    source_ids: list[str]
    source_details: list[dict[str, Any]]
    retrieved: bool
    failure_kind: str
    notice: str | None = None
    embedding: str = ""
    knowledge_version: str = ""
    top_k: int = DEFAULT_TOP_K

    def chat_result_dict(self, *, session_id: str, state: Any) -> dict[str, Any]:
        """给组员3的组装样例；不覆盖 state，也不自行生成 session_id。"""
        return {
            "session_id": session_id,
            "answer": self.answer,
            "sources": self.source_ids,
            "state": state,
        }


def clamp_top_k(top_k: int) -> int:
    """项目书要求 Top-k 3–5；越界值收敛而非报错。"""
    return max(MIN_TOP_K, min(MAX_TOP_K, int(top_k)))


def _score(source: dict[str, Any]) -> float:
    try:
        return float(source.get("score", 0.0))
    except (TypeError, ValueError):
        return 0.0


def dedupe_sources(sources: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按 source_id 去重，保留首次顺序与最高分版本。"""
    kept: dict[str, dict[str, Any]] = {}
    for source in sources:
        if not isinstance(source, dict):
            continue
        source_id = source.get("source_id")
        if not source_id:
            continue
        sid = str(source_id)
        current = kept.get(sid)
        if current is None or _score(source) > _score(current):
            kept[sid] = dict(source)
    return list(kept.values())


def format_answer(sources: list[dict[str, Any]]) -> str:
    """用 [source_id] 逐条引用；只格式化已检索到的条目。"""
    if not sources:
        return "未检索到可核查的知识条目。"
    lines = [
        "[{}] {}：{}".format(
            source.get("source_id", ""),
            source.get("title", ""),
            source.get("excerpt", ""),
        )
        for source in sources
    ]
    return "根据检索到的 {} 条可核查知识条目：\n{}".format(len(sources), "\n".join(lines))


def from_rag_answer(answer: RagAnswer, *, top_k: int = DEFAULT_TOP_K) -> ChatAnswer:
    """把检索结果收敛为 D06 答案；无结果时绝不编造来源。"""
    k = clamp_top_k(top_k)
    sources = dedupe_sources(answer.sources)[:k]
    retrieved = bool(answer.retrieved and sources)
    notice = answer.notice
    if not retrieved:
        notice = "；".join(n for n in (notice, _FAILURE_NOTICES[FAILURE_RETRIEVAL_EMPTY]) if n)
        return ChatAnswer(
            question=answer.question,
            answer="未检索到可核查的知识条目。",
            source_ids=[],
            source_details=[],
            retrieved=False,
            failure_kind=FAILURE_RETRIEVAL_EMPTY,
            notice=notice,
            embedding=answer.embedding,
            knowledge_version=answer.knowledge_version,
            top_k=k,
        )
    return ChatAnswer(
        question=answer.question,
        answer=format_answer(sources),
        source_ids=[str(s["source_id"]) for s in sources],
        source_details=sources,
        retrieved=True,
        failure_kind=FAILURE_NONE,
        notice=notice,
        embedding=answer.embedding,
        knowledge_version=answer.knowledge_version,
        top_k=k,
    )


def failure_answer(
    question: str,
    failure_kind: str,
    message: str,
    *,
    top_k: int = DEFAULT_TOP_K,
    source_details: list[dict[str, Any]] | None = None,
    embedding: str = "",
    knowledge_version: str = "",
) -> ChatAnswer:
    """构造明确的失败答案；only source_details 中真实存在的条目会保留。"""
    sources = dedupe_sources(source_details or [])[:clamp_top_k(top_k)]
    notice = _FAILURE_NOTICES.get(failure_kind, "请求未完成，未生成新答案。")
    return ChatAnswer(
        question=question,
        answer=message,
        source_ids=[str(s["source_id"]) for s in sources],
        source_details=sources,
        retrieved=bool(sources),
        failure_kind=failure_kind,
        notice=notice,
        embedding=embedding,
        knowledge_version=knowledge_version,
        top_k=clamp_top_k(top_k),
    )


def mark_model_failure(answer: ChatAnswer, message: str = "模型服务失败，未生成模型回答。") -> ChatAnswer:
    """模型失败时保留真实检索来源，但禁止把检索摘要冒充模型答案。"""
    ids = "、".join(f"[{sid}]" for sid in answer.source_ids) or "无可用来源"
    return replace(
        answer,
        answer=f"{message}\n已检索来源：{ids}",
        failure_kind=FAILURE_MODEL_UNAVAILABLE,
        notice=_FAILURE_NOTICES[FAILURE_MODEL_UNAVAILABLE],
    )


def _failure_kind_for(error: errors.AIError) -> str:
    if error.code == errors.INDEX_MISSING:
        return FAILURE_INDEX_MISSING
    if error.code == errors.EMBEDDING_UNAVAILABLE:
        return FAILURE_EMBEDDING_UNAVAILABLE
    return FAILURE_RAG_UNAVAILABLE


def _message_of(request: Any) -> str:
    if isinstance(request, dict):
        value = request.get("message")
    else:
        value = getattr(request, "message", None)
    return value.strip() if isinstance(value, str) else ""


def make_chat_provider(index: Index, *, top_k: int = DEFAULT_TOP_K) -> Callable[[Any], ChatAnswer]:
    """生成可交给组员3的 /chat 答案函数；输入 ChatRequest 或等价 dict。"""
    k = clamp_top_k(top_k)

    def provider(request: Any) -> ChatAnswer:
        message = _message_of(request)
        if not message:
            return failure_answer("", FAILURE_RETRIEVAL_EMPTY, "查询为空，不生成回答", top_k=k)
        try:
            rag_answer = index.search(message, top_k=k)
        except errors.AIError as exc:
            return failure_answer(
                message,
                _failure_kind_for(exc),
                exc.message,
                top_k=k,
            )
        return from_rag_answer(rag_answer, top_k=k)

    return provider
