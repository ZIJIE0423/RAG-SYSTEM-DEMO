from datetime import datetime, timedelta, timezone

from app.schemas.evidence import EvidenceItem
from app.services.confidence_service import calculate_confidence
from app.agent.workflow import generate_node
from app.agent.workflow import router_node
from app.core.config import settings
from langchain_core.messages import HumanMessage


def test_no_evidence_abstains() -> None:
    result = calculate_confidence([])
    assert result.answer_status == "abstained"
    assert result.score == 0.0


def test_recent_official_evidence_is_high_confidence() -> None:
    item = EvidenceItem(
        evidence_id="sql-1",
        source_tier="official_structured",
        source_type="course_snapshot",
        title="人工智能导论",
        retrieved_score=1.0,
        source_updated_at=datetime.now(timezone.utc) - timedelta(days=1),
        fields=["credits", "teacher_name"],
        snippet="课程快照",
    )
    result = calculate_confidence([item])
    assert result.answer_status == "answered"
    assert result.level == "high"
    assert result.score >= 0.75


def test_stale_student_review_does_not_produce_deterministic_answer() -> None:
    item = EvidenceItem(
        evidence_id="review-1",
        source_tier="student_review",
        source_type="student_review",
        title="课程经验",
        retrieved_score=0.4,
        source_updated_at=datetime.now(timezone.utc) - timedelta(days=120),
        fields=[],
        snippet="非官方经验",
    )
    result = calculate_confidence([item])
    assert result.answer_status == "abstained"
    assert "学生经验仅作为非官方参考" in result.reasons


def test_insufficient_evidence_uses_deterministic_refusal_without_llm() -> None:
    output = generate_node({
        "messages": [HumanMessage(content="这门课怎么样？")],
        "context": "【学生评价检索结果】: 无数据",
        "route": "student_review_rag",
        "source_type": "student_review_rag",
        "evidence": "无数据",
        "used_tools": ["retrieve_student_reviews"],
        "evidence_items": [],
    })
    assert "未检索到足够依据" in output["messages"][0].content


def test_student_review_route_respects_feature_flag(monkeypatch) -> None:
    monkeypatch.setattr(settings, "FEATURE_STUDENT_REVIEW_RAG", False)
    result = router_node({"messages": [HumanMessage(content="张老师给分怎么样？")]})
    assert result["route"] == "student_review_disabled"
