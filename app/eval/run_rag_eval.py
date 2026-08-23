"""Offline RAG source-isolation and retrieval acceptance evaluation."""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path

from langchain_chroma import Chroma
from langchain_core.documents import Document

project_root = Path(__file__).resolve().parents[2]
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from app.rag.vector_store import LocalHashEmbeddings
from app.tools.rag_tools import build_rag_evidence_items


DOCUMENTS = [
    Document(
        page_content="2026 秋季学期通识选修课最多修读 6 学分，选课前须核对培养方案。",
        metadata={
            "document_id": "official-rule-001",
            "file_name": "2026秋季选课规则",
            "source_type": "official_document",
            "source_tier": "tier_2_official_document",
            "is_official": True,
        },
    ),
    Document(
        page_content="教务处公告：2026 秋季选课第一轮开放时间为 8 月 30 日至 9 月 2 日。",
        metadata={
            "document_id": "notice-001",
            "file_name": "秋季选课公告",
            "source_type": "official_notice",
            "source_tier": "tier_2_official_document",
            "is_official": True,
        },
    ),
    Document(
        page_content="学生经验：人工智能导论项目作业较多，适合希望动手实践的同学。",
        metadata={
            "document_id": "review-001",
            "file_name": "人工智能导论经验",
            "source_type": "student_review",
            "source_tier": "tier_3_student_review",
            "is_official": False,
        },
    ),
]


def evaluate() -> tuple[dict, list[dict]]:
    store = Chroma(
        collection_name=f"rag_eval_{uuid.uuid4().hex}",
        embedding_function=LocalHashEmbeddings(),
    )
    store.add_documents(DOCUMENTS)
    cases = [
            ("RAG-OFFICIAL-001", "通识选修最多几学分", {"source_tier": "tier_2_official_document"}, "official-rule-001"),
            ("RAG-NOTICE-001", "秋季第一轮选课什么时候开放", {"source_type": "official_notice"}, "notice-001"),
            ("RAG-REVIEW-001", "人工智能导论作业多吗", {"source_tier": "tier_3_student_review"}, "review-001"),
    ]
    results = []
    for case_id, query, metadata_filter, expected_document_id in cases:
        docs = store.similarity_search(query, k=3, filter=metadata_filter)
        document_ids = [doc.metadata.get("document_id") for doc in docs]
        results.append({
            "case_id": case_id,
            "expected_document_id": expected_document_id,
            "document_ids": document_ids,
            "passed": expected_document_id in document_ids,
        })

    official_docs = store.similarity_search(
        "人工智能导论", k=5, filter={"source_tier": "tier_2_official_document"}
    )
    results.append({
        "case_id": "RAG-ISOLATION-001",
        "expected_document_id": "no_student_review",
        "document_ids": [doc.metadata.get("document_id") for doc in official_docs],
        "passed": all(doc.metadata.get("source_tier") != "tier_3_student_review" for doc in official_docs),
    })

    evidence_items = build_rag_evidence_items(official_docs, tier="official_document")
    results.append({
        "case_id": "RAG-EVIDENCE-001",
        "expected_document_id": "citation_metadata",
        "document_ids": [item.record_id for item in evidence_items],
        "passed": all(item.source_tier == "official_document" and item.title for item in evidence_items),
    })

    passed = sum(item["passed"] for item in results)
    return {
        "suite": "rag-offline-v1",
        "total": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "pass_rate": passed / len(results) if results else 0.0,
    }, results


def main() -> None:
    parser = argparse.ArgumentParser(description="Run offline WeOUC RAG acceptance checks")
    parser.add_argument("--output-dir", type=Path, default=project_root / "eval_outputs")
    args = parser.parse_args()
    summary, results = evaluate()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "rag_results.json").write_text(
        json.dumps({"summary": summary, "results": results}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    lines = [
        "# 离线 RAG 评测报告",
        "",
        f"- 总用例：{summary['total']}",
        f"- 通过：{summary['passed']}",
        f"- 失败：{summary['failed']}",
        f"- 通过率：{summary['pass_rate']:.2%}",
        "",
        "| 用例 | 结果 | 返回记录 |",
        "|---|---|---|",
    ]
    lines.extend(
        f"| {item['case_id']} | {'通过' if item['passed'] else '失败'} | {', '.join(item['document_ids']) or '-'} |"
        for item in results
    )
    (args.output_dir / "rag_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    raise SystemExit(0 if summary["failed"] == 0 else 1)


if __name__ == "__main__":
    main()
