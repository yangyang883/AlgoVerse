from fastapi.testclient import TestClient

from app.ai import errors
from app.ai.rag import RagAnswer
from app.main import app


def test_chat_uses_retrieved_source_and_session(monkeypatch):
    from app import main

    monkeypatch.setattr(main, "retrieve_knowledge", lambda question: RagAnswer(
        question=question, answer="检索摘要", sources=[{"source_id": "KNW-0001"}],
        retrieved=True, notice=None, embedding="BAAI/bge-small-zh-v1.5",
        knowledge_version="kb-v1.0.0", top_k=4,
    ))
    with TestClient(app) as client:
        session = client.post("/api/v1/conversations", json={"config": {}}).json()["data"]
        response = client.post("/api/v1/chat", json={
            "session_id": session["session_id"], "message": "冒泡排序是什么？",
        })
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["sources"] == ["KNW-0001"]
        assert data["session_id"] == session["session_id"]
        assert data["state"]["last_config"] == session["last_config"]


def test_chat_requires_session_and_maps_retrieval_failure(monkeypatch):
    from app import main

    def unavailable(_question):
        raise errors.AIError(errors.EMBEDDING_UNAVAILABLE, "internal path or model detail")

    monkeypatch.setattr(main, "retrieve_knowledge", unavailable)
    with TestClient(app) as client:
        missing = client.post("/api/v1/chat", json={"message": "冒泡排序"})
        assert missing.status_code == 409
        session = client.post("/api/v1/conversations", json={"config": {}}).json()["data"]
        failed = client.post("/api/v1/chat", json={
            "session_id": session["session_id"], "message": "冒泡排序",
        })
        assert failed.status_code == 503
        assert failed.json()["error"]["code"] == "MODEL_UNAVAILABLE"
        assert "internal path" not in failed.text


def test_chat_returns_no_sources_when_index_has_no_evidence(monkeypatch):
    from app import main

    monkeypatch.setattr(main, "retrieve_knowledge", lambda question: RagAnswer(
        question=question, answer="未检索到可核查的知识条目。", sources=[],
        retrieved=False, notice="无证据", embedding="BAAI/bge-small-zh-v1.5",
        knowledge_version="kb-v1.0.0", top_k=4,
    ))
    with TestClient(app) as client:
        session = client.post("/api/v1/conversations", json={"config": {}}).json()["data"]
        response = client.post("/api/v1/chat", json={
            "session_id": session["session_id"], "message": "未知问题",
        })
        assert response.status_code == 200
        assert response.json()["data"]["sources"] == []
        assert "未检索到" in response.json()["data"]["answer"]
