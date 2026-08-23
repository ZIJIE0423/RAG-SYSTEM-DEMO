from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database.mysql import Base
from app.models.crawled import CrawledDocument
from app.services.knowledge_governance import knowledge_review_sla_summary, review_queue_item


def test_review_sla_counts_overdue_pending_documents() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    now = datetime.now(timezone.utc)
    session.add_all([
        CrawledDocument(
            content="old", source_url="https://example.test/old", hash_id="old-hash",
            status="pending", crawled_at=now - timedelta(hours=13),
        ),
        CrawledDocument(
            content="new", source_url="https://example.test/new", hash_id="new-hash",
            status="pending", crawled_at=now - timedelta(hours=2),
        ),
        CrawledDocument(
            content="done", source_url="https://example.test/done", hash_id="done-hash",
            status="indexed", crawled_at=now - timedelta(hours=20),
        ),
    ])
    session.commit()

    summary = knowledge_review_sla_summary(session, review_sla_hours=12, now=now)

    assert summary["pending_count"] == 2
    assert summary["overdue_count"] == 1
    assert summary["status_counts"]["indexed"] == 1
    item = review_queue_item(
        session.get(CrawledDocument, 1),
        review_sla_hours=12,
        now=now,
    )
    assert item["is_review_overdue"] is True
    assert item["review_deadline"] == (now - timedelta(hours=1)).isoformat()
    session.close()
    engine.dispose()
