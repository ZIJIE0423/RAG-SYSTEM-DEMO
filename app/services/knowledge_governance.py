from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models.crawled import CrawledDocument


def review_deadline(crawled_at: datetime | None, review_sla_hours: int) -> datetime | None:
    """Return the UTC review deadline for a collected document."""
    if crawled_at is None:
        return None
    if crawled_at.tzinfo is None:
        crawled_at = crawled_at.replace(tzinfo=timezone.utc)
    return crawled_at + timedelta(hours=review_sla_hours)


def review_queue_item(
    document: CrawledDocument,
    *,
    review_sla_hours: int,
    now: datetime | None = None,
) -> dict:
    """Serialize a review item with server-calculated SLA information."""
    current_time = now or datetime.now(timezone.utc)
    deadline = review_deadline(document.crawled_at, review_sla_hours)
    return {
        "id": document.id,
        "title": document.title,
        "content_preview": document.content[:200] if document.content else "",
        "source_url": document.source_url,
        "source_type": document.source_type,
        "source_tier": document.source_tier,
        "hash_id": document.hash_id,
        "status": document.status,
        "crawled_at": document.crawled_at.isoformat() if document.crawled_at else None,
        "reviewed_at": document.reviewed_at.isoformat() if document.reviewed_at else None,
        "review_deadline": deadline.isoformat() if deadline else None,
        "is_review_overdue": bool(
            document.status == "pending" and deadline and deadline <= current_time
        ),
    }


def knowledge_review_sla_summary(
    db: Session,
    *,
    review_sla_hours: int,
    now: datetime | None = None,
) -> dict:
    current_time = now or datetime.now(timezone.utc)
    pending_documents = db.query(CrawledDocument).filter(
        CrawledDocument.status == "pending"
    ).all()
    overdue = []
    for document in pending_documents:
        review_due_at = review_deadline(document.crawled_at, review_sla_hours)
        if review_due_at and review_due_at <= current_time:
            overdue.append(document)
    return {
        "review_sla_hours": review_sla_hours,
        "pending_count": len(pending_documents),
        "overdue_count": len(overdue),
        "overdue_document_ids": [document.id for document in overdue],
        "status_counts": {
            status: db.query(CrawledDocument).filter(CrawledDocument.status == status).count()
            for status in ("pending", "approved", "rejected", "indexed")
        },
    }
