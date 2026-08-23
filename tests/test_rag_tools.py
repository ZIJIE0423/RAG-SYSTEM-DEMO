from langchain_core.documents import Document

from app.core.config import settings
from app.tools import rag_tools
from app.platform.cache import rag_cache


class FakeVectorStore:
    def __init__(self):
        self.calls = []

    def similarity_search_with_relevance_scores(self, query, *, k, filter=None):
        self.calls.append({"query": query, "k": k, "filter": filter})
        return [
            (Document(page_content="high", metadata={"document_id": "high"}), 0.91),
            (Document(page_content="low", metadata={"document_id": "low"}), 0.12),
        ]


def test_rag_retrieval_filters_low_score_and_propagates_score(monkeypatch) -> None:
    rag_cache.clear()
    store = FakeVectorStore()
    monkeypatch.setattr(settings, "RAG_MIN_RELEVANCE", 0.35)
    monkeypatch.setattr(rag_tools, "get_vector_store", lambda: store)

    results = rag_tools.retrieve_official_docs("选课规则", top_k=5)

    assert [document.metadata["document_id"] for document in results] == ["high"]
    assert results[0].metadata["score"] == 0.91
    assert store.calls[0]["filter"] == {"source_tier": "tier_2_official_document"}


def test_rag_retrieval_cache_avoids_duplicate_vector_lookup(monkeypatch) -> None:
    rag_cache.clear()
    store = FakeVectorStore()
    monkeypatch.setattr(settings, "RAG_MIN_RELEVANCE", 0.35)
    monkeypatch.setattr(settings, "RAG_CACHE_TTL_SECONDS", 300)
    monkeypatch.setattr(rag_tools, "get_vector_store", lambda: store)
    before = rag_cache.snapshot()

    rag_tools.retrieve_notices("选课公告", top_k=3)
    rag_tools.retrieve_notices("选课公告", top_k=3)

    assert len(store.calls) == 1
    after = rag_cache.snapshot()
    assert after["hits"] == before["hits"] + 1
    assert after["misses"] == before["misses"] + 1
