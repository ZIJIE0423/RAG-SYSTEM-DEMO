from datetime import datetime, timezone

from app.schemas.evidence import ConfidenceBreakdown, EvidenceItem


AUTHORITY = {
    "official_structured": 1.0,
    "official_notice": 0.95,
    "official_document": 0.9,
    "student_review": 0.45,
}


def _freshness_score(item: EvidenceItem, now: datetime) -> float:
    if item.source_updated_at is None:
        return 0.7
    updated_at = item.source_updated_at
    if updated_at.tzinfo is None:
        updated_at = updated_at.replace(tzinfo=timezone.utc)
    age_days = max(0.0, (now - updated_at.astimezone(timezone.utc)).total_seconds() / 86400)
    if age_days <= 3:
        return 1.0
    if age_days <= 30:
        return 0.8
    if age_days <= 90:
        return 0.55
    return 0.25


def calculate_confidence(
    evidences: list[EvidenceItem], *, now: datetime | None = None
) -> ConfidenceBreakdown:
    if not evidences:
        return ConfidenceBreakdown(
            score=0.0,
            level="insufficient",
            answer_status="abstained",
            retrieval_score=0.0,
            source_authority=0.0,
            freshness_score=0.0,
            evidence_consistency=0.0,
            field_completeness=0.0,
            reasons=["未检索到可用证据"],
        )

    current_time = now or datetime.now(timezone.utc)
    retrieval = sum(item.retrieved_score if item.retrieved_score is not None else 0.7 for item in evidences) / len(evidences)
    authority = max(AUTHORITY[item.source_tier] for item in evidences)
    freshness = sum(_freshness_score(item, current_time) for item in evidences) / len(evidences)
    completeness = sum(1.0 if item.fields else 0.6 for item in evidences) / len(evidences)
    source_tiers = {item.source_tier for item in evidences}
    consistency = 0.85 if "student_review" in source_tiers and len(source_tiers) > 1 else 1.0
    score = round(
        0.35 * retrieval
        + 0.25 * authority
        + 0.15 * freshness
        + 0.15 * consistency
        + 0.10 * completeness,
        3,
    )
    reasons: list[str] = []
    if freshness < 0.7:
        reasons.append("部分证据更新时间较早")
    if "student_review" in source_tiers:
        reasons.append("学生经验仅作为非官方参考")
    if score >= 0.75:
        level, answer_status = "high", "answered"
    elif score >= 0.55:
        level, answer_status = "medium", "partial"
        reasons.append("证据充分性有限，回答应保留不确定性说明")
    else:
        level, answer_status = "low", "abstained"
        reasons.append("证据置信度不足，不应给出确定性结论")
    return ConfidenceBreakdown(
        score=score,
        level=level,
        answer_status=answer_status,
        retrieval_score=round(retrieval, 3),
        source_authority=round(authority, 3),
        freshness_score=round(freshness, 3),
        evidence_consistency=round(consistency, 3),
        field_completeness=round(completeness, 3),
        reasons=reasons,
    )
