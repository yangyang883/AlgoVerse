"""Knowledge-backed chat using the member 1 BGE/FAISS index."""

import os
from functools import lru_cache
from pathlib import Path

from app.ai.rag import Index, RagAnswer, load_index

DEFAULT_INDEX = Path(__file__).resolve().parents[3] / "knowledge/index/faiss_index_bge.bin"


@lru_cache(maxsize=4)
def _index(path: str) -> Index:
    return load_index(path, use_real_bge=True)


def retrieve_knowledge(question: str) -> RagAnswer:
    path = os.getenv("ALGOVERSE_RAG_INDEX_PATH", str(DEFAULT_INDEX))
    return _index(path).search(question)
