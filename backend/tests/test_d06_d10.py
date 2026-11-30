"""AV-M1 D06-D10 离线验收：检索来源、局部修订、工具白名单、策略与有证据解释。

全部使用离线 Mock 或真实本地索引；不调用真实 Qwen，不执行任意工具。
"""
from __future__ import annotations

import inspect
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.ai import chat, errors, explanation, policy, session, tools
from app.ai.integration import make_parse_provider
from app.ai.planner import parse
from app.ai.rag import RagAnswer, load_index
from app.schemas.models import ExperimentConfig, ExperimentResult, ValidationResult

ROOT = Path(__file__).resolve().parents[2]
INDEX_PATH = ROOT / "knowledge" / "index" / "faiss_index.bin"


def rag_answer(*, retrieved=True, sources=None):
    return RagAnswer(
        question="冒泡排序复杂度",
        answer="",
        sources=sources or [],
        retrieved=retrieved,
        notice=None,
        embedding="offline-hash",
        knowledge_version="kb-v1.0.0",
        top_k=4,
    )


def source(source_id, score):
    return {
        "source_id": source_id,
        "title": "示例条目",
        "topic": "sorting",
        "version": "kb-v1.0.0",
        "source_url": "https://example.invalid/doc",
        "score": score,
        "excerpt": "可核查摘要",
    }


def result_with(**overrides):
    base = {
        "run_id": "run-d10",
        "status": "completed",
        "config": ExperimentConfig(input={"values": [3, 1, 2]}),
        "input": [3, 1, 2],
        "output": [1, 2, 3],
        "metrics": {"comparisons": 3.0, "swaps": 2.0, "elapsed_ms": 0.01},
        "validation": ValidationResult(valid=True),
        "trace": [],
        "trace_truncated": False,
        "created_at": datetime(2026, 11, 30, tzinfo=timezone.utc),
    }
    base.update(overrides)
    return ExperimentResult(**base)


# ---------------- D06 ----------------

def test_top_k_clamped_to_three_to_five():
    assert chat.clamp_top_k(1) == 3
    assert chat.clamp_top_k(4) == 4
    assert chat.clamp_top_k(10) == 5


def test_dedupe_sources_keeps_highest_score():
    deduped = chat.dedupe_sources([source("SORT-004", 0.7), source("SORT-004", 0.9)])
    assert len(deduped) == 1
    assert deduped[0]["score"] == 0.9


def test_from_rag_answer_cites_source_ids():
    answer = chat.from_rag_answer(
        rag_answer(sources=[source("SORT-004", 0.9), source("SORT-008", 0.8)]),
        top_k=10,
    )
    assert answer.failure_kind == chat.FAILURE_NONE
    assert answer.retrieved is True
    assert answer.source_ids == ["SORT-004", "SORT-008"]
    assert "[SORT-004]" in answer.answer and "[SORT-008]" in answer.answer
    assert answer.top_k == 5


def test_retrieval_empty_is_not_model_failure():
    answer = chat.from_rag_answer(rag_answer(retrieved=False), top_k=2)
    assert answer.failure_kind == chat.FAILURE_RETRIEVAL_EMPTY
    assert answer.source_ids == []
    assert "不写假来源" in (answer.notice or "")


def test_model_failure_keeps_real_sources():
    answer = chat.from_rag_answer(rag_answer(sources=[source("SORT-004", 0.9)]))
    failed = chat.mark_model_failure(answer)
    assert failed.failure_kind == chat.FAILURE_MODEL_UNAVAILABLE
    assert failed.source_ids == ["SORT-004"]
    assert "未生成模型回答" in failed.answer


def test_failure_answer_does_not_claim_retrieval():
    answer = chat.failure_answer("问题", chat.FAILURE_INDEX_MISSING, "索引不可用")
    assert answer.retrieved is False
    assert answer.source_ids == []
    assert answer.failure_kind == chat.FAILURE_INDEX_MISSING


def test_chat_provider_with_real_index():
    if not INDEX_PATH.exists():
        pytest.skip("索引未构建")
    provider = chat.make_chat_provider(load_index(str(INDEX_PATH)), top_k=10)
    answer = provider({"message": "冒泡排序复杂度"})
    assert answer.retrieved is True
    assert 3 <= len(answer.source_ids) <= 5
    assert all(f"[{sid}]" in answer.answer for sid in answer.source_ids)


def test_chat_result_dict_shape():
    answer = chat.from_rag_answer(rag_answer(sources=[source("SORT-004", 0.9)]))
    state = {"session_id": "sid-1"}
    payload = answer.chat_result_dict(session_id="sid-1", state=state)
    assert set(payload) == {"session_id", "answer", "sources", "state"}
    assert payload["sources"] == ["SORT-004"]
    assert payload["state"] is state


# ---------------- D07 ----------------

def test_follow_up_only_changes_explicit_size():
    suggestion = session.suggest_revision(
        "再把规模改成 30",
        last_config=ExperimentConfig(),
        last_run_id="run-1",
    )
    assert suggestion.changes == {"input.size": 30}
    assert suggestion.modified_fields == ["input.size"]
    assert suggestion.old_run_id == "run-1"
    assert "条件变化对比" in suggestion.comparison_hint


def test_follow_up_distribution_only_when_explicit():
    suggestion = session.suggest_revision(
        "把分布改成逆序",
        last_config=ExperimentConfig(),
    )
    assert suggestion.changes == {"input.distribution": "reversed"}
    assert "input.size" not in suggestion.changes


def test_missing_context_requests_clarification():
    suggestion = session.suggest_revision("再把规模改成 30")
    assert suggestion.needs_clarification is True
    assert suggestion.changes == {}
    assert "缺少当前配置" in (suggestion.clarification or "")


def test_expired_session_requests_clarification():
    suggestion = session.suggest_revision(
        "再把规模改成 30",
        last_config=ExperimentConfig(),
        session_expired=True,
    )
    assert suggestion.needs_clarification is True
    assert "过期" in (suggestion.clarification or "")


def test_unrecognized_follow_up_requests_clarification():
    suggestion = session.suggest_revision("再改改", last_config=ExperimentConfig())
    assert suggestion.needs_clarification is True
    assert "明确修改字段" in (suggestion.clarification or "")


def test_documented_follow_up_examples_match():
    for example in session.FOLLOW_UP_EXAMPLES:
        suggestion = session.suggest_revision(example["text"], last_config=ExperimentConfig())
        assert suggestion.changes == example["changes"]
        assert suggestion.needs_clarification is False


# ---------------- D08 ----------------

def test_whitelist_is_exact():
    assert set(tools.TOOL_WHITELIST) == {
        "search_knowledge", "get_algorithm_capability", "generate_dataset",
        "run_registered_algorithm", "validate_result", "compare_runs",
        "summarize_experiment",
    }


def test_route_knowledge_question_to_search():
    route = tools.route_intent("冒泡排序的时间复杂度是多少")
    assert route.intent == "knowledge_qa"
    assert route.suggestions[0].tool == "search_knowledge"
    assert tools.validate_suggestions([route.suggestions[0].to_dict()])[0].tool == "search_knowledge"


def test_route_experiment_requires_known_algorithm():
    route = tools.route_intent("用冒泡排序跑一下")
    assert route.intent == "experiment"
    assert route.needs_clarification is False
    assert route.suggestions[0].arguments == {"algorithm": "bubble_sort"}


def test_route_unknown_algorithm_requests_clarification():
    route = tools.route_intent("跑一下")
    assert route.suggestions[0].tool == "run_registered_algorithm"
    assert route.needs_clarification is True


def test_unknown_tool_rejected():
    with pytest.raises(errors.AIError) as exc_info:
        tools.validate_suggestions([{"tool": "exec_python", "arguments": {"code": "1+1"}}])
    assert exc_info.value.code == errors.UNKNOWN_TOOL


def test_extra_argument_rejected():
    with pytest.raises(errors.AIError) as exc_info:
        tools.validate_suggestions([{
            "tool": "search_knowledge",
            "arguments": {"query": "冒泡", "code": "print(1)"},
        }])
    assert exc_info.value.code == errors.TOOL_ARGUMENTS_INVALID


def test_planner_rejects_unknown_tool_suggestion():
    def model(_messages, _source, _rid):
        return json.dumps({
            "status": "ok",
            "config": {
                "schema_version": "1.0", "algorithm": "bubble_sort", "mode": "experiment",
                "input": {"size": 3, "distribution": "random", "seed": 42, "values": [3, 1, 2]},
                "parameters": {}, "visualization": {"enabled": True},
                "metrics": ["comparisons", "swaps", "elapsed_ms"],
            },
            "tool_suggestions": [{"tool": "exec_python", "arguments": {"code": "1+1"}}],
        })

    outcome = parse("排一下", source="mock", tool_fn=model)
    assert outcome.status == "error"
    assert outcome.error_code == errors.UNKNOWN_TOOL


# ---------------- D09 ----------------

def test_policy_defaults():
    assert policy.MAX_SCHEMA_REPAIRS == 1
    assert policy.MODEL_CALL_BUDGET == 2
    data = policy.as_dict()
    assert data["max_schema_repairs"] == 1
    assert data["model_call_budget"] == 2
    assert data["tool_call_budget_suggestion"] == 4


def test_parse_provider_uses_policy_default():
    default = inspect.signature(make_parse_provider).parameters["max_repair"].default
    assert default == policy.MAX_SCHEMA_REPAIRS


def test_policy_timeout_env_override(monkeypatch):
    monkeypatch.setenv("QWEN_TIMEOUT", "12.5")
    assert policy.current_policy().timeout_seconds == 12.5
    monkeypatch.setenv("QWEN_TIMEOUT", "invalid")
    assert policy.current_policy().timeout_seconds == policy.DEFAULT_TIMEOUT_SECONDS


# ---------------- D10 ----------------

def test_explanation_only_uses_reported_metrics():
    run = result_with(metrics={"comparisons": 3.0})
    text = explanation.build_explanation(
        run, environment={"python": "test-env"}
    ).text()
    assert "comparisons=3.0" in text
    assert "swaps=" not in text
    assert "elapsed_ms=" not in text
    assert "python=test-env" in text


def test_explanation_marks_timing_environment_and_truncation():
    run = result_with(trace_truncated=True)
    text = explanation.build_explanation(
        run, environment={"machine": "test-machine"}
    ).text()
    assert "elapsed_ms" in text
    assert "已截断" in text
    assert "machine=test-machine" in text


def test_explanation_to_report_keeps_uncertainties():
    run = result_with()
    item = explanation.build_explanation(run, environment={"python": "test-env"})
    report = item.to_report(run)
    assert report.run is run
    assert report.explanation == item.text()
    assert report.limitations == item.uncertainties
