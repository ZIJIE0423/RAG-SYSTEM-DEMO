from app.rag.vector_store import get_vector_store
from app.schemas.evidence import EvidenceItem
from app.core.config import settings
from app.platform.cache import rag_cache
import json


def _normalize_query(query: str) -> str:
    for prefix in ("请基于已收录的选课资料回答：", "选课咨询：", "我想确认一下，", "仅依据可验证来源说明："):
        if query.startswith(prefix):
            return query[len(prefix):].strip()
    return query


def _retrieve_with_scores(query: str, *, top_k: int, metadata_filter: dict | None = None):
    normalized_query = _normalize_query(query)
    cache_key = json.dumps({
        "query": normalized_query,
        "top_k": top_k,
        "filter": metadata_filter or {},
    }, ensure_ascii=False, sort_keys=True)
    cached = rag_cache.get(cache_key)
    if cached is not None:
        return cached
    vector_store = get_vector_store()
    pairs = vector_store.similarity_search_with_relevance_scores(
        normalized_query,
        k=top_k,
        filter=metadata_filter,
    )
    results = []
    for document, score in pairs:
        normalized_score = max(0.0, min(1.0, float(score)))
        if normalized_score < settings.RAG_MIN_RELEVANCE:
            continue
        document.metadata = {**document.metadata, "score": normalized_score}
        results.append(document)
    rag_cache.set(cache_key, results, ttl_seconds=settings.RAG_CACHE_TTL_SECONDS)
    return results


def retrieve_official_docs(query: str, top_k: int = 5):
    return _retrieve_with_scores(
        query,
        top_k=top_k,
        metadata_filter={"source_tier": "tier_2_official_document"},
    )


def retrieve_student_reviews(query: str, top_k: int = 5):
    return _retrieve_with_scores(
        query,
        top_k=top_k,
        metadata_filter={"source_tier": "tier_3_student_review"},
    )


def retrieve_all_knowledge(query: str, top_k: int = 8):
    return _retrieve_with_scores(query, top_k=top_k)


def retrieve_notices(query: str, top_k: int = 5):
    return _retrieve_with_scores(
        query,
        top_k=top_k,
        metadata_filter={"source_type": "official_notice"},
    )


def format_rag_evidence(docs) -> str:
    if not docs:
        return "无数据"

    evidence_parts = []
    for i, doc in enumerate(docs):
        meta = doc.metadata
        file_name = meta.get("file_name", "未知文件")
        source_type = meta.get("source_type", "unknown")
        source_url = meta.get("source_url", "")
        is_official = "官方" if meta.get("is_official") else "非官方"

        content_snippet = doc.page_content.replace("\n", " ")[:350] + "..."

        part = f"[{i+1}] 文件名: {file_name} | 类型: {source_type} ({is_official})"
        if source_url:
            part += f" | URL: {source_url}"
        part += f"\n内容摘要: {content_snippet}"
        evidence_parts.append(part)

    return "\n".join(evidence_parts)


def build_rag_evidence_items(docs, *, tier: str) -> list[EvidenceItem]:
    items: list[EvidenceItem] = []
    for index, doc in enumerate(docs):
        metadata = doc.metadata
        source_updated_at = metadata.get("source_updated_at") or metadata.get("crawled_at")
        items.append(EvidenceItem(
            evidence_id=f"rag-{tier}-{index + 1}",
            source_tier=tier,
            source_type=metadata.get("source_type", "unknown"),
            title=metadata.get("file_name", "未知文件"),
            record_id=str(metadata.get("document_id") or metadata.get("hash_id") or "") or None,
            source_url=metadata.get("source_url") or None,
            source_updated_at=source_updated_at or None,
            retrieved_score=metadata.get("score"),
            fields=[],
            snippet=doc.page_content.replace("\n", " ")[:350],
        ))
    return items
