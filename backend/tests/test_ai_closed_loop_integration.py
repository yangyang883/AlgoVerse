"""D06-D10 → 组员3 HTTP 接口的集成闭环测试（离线，不调用真实模型）。"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.ai.integration import make_parse_provider
from app.ai.rag import RagAnswer
from app.main import app

CONFIG: dict[str, object] = {
    "schema_version": "1.0",
    "algorithm": "bubble_sort",
    "mode": "experiment",
    "input": {"size": 3, "distribution": "random", "seed": 42, "values": [3, 1, 2]},
    "visualization": {"enabled": False},
    "metrics": ["comparisons", "swaps", "elapsed_ms"],
}


@pytest.fixture(autouse=True)
def reset_parse_provider():
    app.state.parse_provider = None
    yield
    app.state.parse_provider = None


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def _suggestion(tool: str = "search_knowledge", args: dict[str, object] | None = None):
    return {"tool": tool, "arguments": args or {"query": "冒泡排序稳定性"}, "reason": "test"}


def test_parse_exposes_validated_tool_suggestions(client: TestClient):
    app.state.parse_provider = lambda body: {
        "config": CONFIG,
        "source": "qwen",
        "requires_confirmation": True,
        "tool_suggestions": [_suggestion()],
    }

    resp = client.post("/api/v1/experiments/parse", json={"text": "请用冒泡排序排序"})

    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["tool_suggestions"][0]["tool"] == "search_knowledge"
    assert data["tool_suggestions"][0]["arguments"]["query"] == "冒泡排序稳定性"


@pytest.mark.parametrize(
    "suggestion",
    [
        _suggestion("delete_all", {}),
        _suggestion("search_knowledge", {"query": "x", "execute": True}),
        {"tool": "unknown_tool"},
    ],
)
def test_parse_rejects_uncontrolled_tool_suggestions(client: TestClient, suggestion):
    app.state.parse_provider = lambda body: {
        "config": CONFIG,
        "source": "qwen",
        "requires_confirmation": True,
        "tool_suggestions": [suggestion],
    }

    resp = client.post("/api/v1/experiments/parse", json={"text": "请用冒泡排序排序"})

    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"


def test_make_parse_provider_propagates_suggestions():
    raw = json.dumps({
        "status": "ok",
        "config": CONFIG,
        "tool_suggestions": [_suggestion()],
    })

    provider = make_parse_provider(
        source="mock", call_model=lambda messages, src, request_id: raw
    )
    result = provider(SimpleNamespace(text="请用冒泡排序排序"))

    assert result["source"] == "mock"
    assert result["tool_suggestions"][0]["tool"] == "search_knowledge"


def test_make_parse_provider_filters_uncontrolled_suggestions():
    raw = json.dumps({
        "status": "ok",
        "config": CONFIG,
        "tool_suggestions": [
            _suggestion(),
            {"tool": "run_registered_algorithm", "arguments": {"execute": True}},
        ],
    })

    provider = make_parse_provider(
        source="mock", call_model=lambda messages, src, request_id: raw
    )
    result = provider(SimpleNamespace(text="请用冒泡排序排序"))

    assert [item["tool"] for item in result["tool_suggestions"]] == ["search_knowledge"]


def test_chat_uses_d06_dedupe_and_citations(client: TestClient, monkeypatch):
    state = client.post("/api/v1/conversations", json={"config": CONFIG}).json()["data"]
    rag = RagAnswer(
        question="冒泡排序为什么稳定？",
        answer="原始 RAG 摘要不应直接返回",
        sources=[
            {"source_id": "SORT-004", "title": "low", "excerpt": "低分", "score": 0.1},
            {"source_id": "SORT-004", "title": "high", "excerpt": "稳定排序", "score": 0.9},
            {"source_id": "SORT-008", "title": "insertion", "excerpt": "插入排序", "score": 0.8},
        ],
        retrieved=True,
        notice=None,
        embedding="offline-hash",
        knowledge_version="kb-v1.0.0",
        top_k=4,
    )
    monkeypatch.setattr("app.main.retrieve_knowledge", lambda message: rag)

    resp = client.post("/api/v1/chat", json={
        "message": "冒泡排序为什么稳定？", "session_id": state["session_id"]
    })

    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["sources"] == ["SORT-004", "SORT-008"]
    assert "[SORT-004]" in data["answer"]
    assert "[SORT-008]" in data["answer"]
    assert "high" in data["answer"]
    assert "低分" not in data["answer"]
    assert "原始 RAG 摘要不应直接返回" not in data["answer"]


def test_report_explains_real_execution(client: TestClient):
    run = client.post("/api/v1/experiments/run", json=CONFIG).json()["data"]
    run_id = run["run_id"]

    resp = client.get(f"/api/v1/experiments/{run_id}/report")

    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["run"]["run_id"] == run_id
    assert run_id in data["explanation"]
    assert "执行器上报指标" in data["explanation"]
    assert "comparisons=" in data["explanation"]
    assert isinstance(data["limitations"], list) and data["limitations"]
