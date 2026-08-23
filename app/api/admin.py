from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import desc
from typing import Optional
from datetime import datetime
import json
from app.database.mysql import get_db
from app.models.log import StudentNeedSummary, ConversationLog
from app.models.crawled import CrawledDocument
from app.rag.incremental_indexer import index_single_document
from app.core.security import ServicePrincipal, require_admin_principal
from app.governance.audit import add_audit_event
from app.core.config import settings
from app.services.knowledge_governance import knowledge_review_sla_summary, review_queue_item

router = APIRouter(dependencies=[Depends(require_admin_principal)])


@router.get("/knowledge/review-sla")
def get_knowledge_review_sla(db: Session = Depends(get_db)):
    return knowledge_review_sla_summary(
        db,
        review_sla_hours=settings.KNOWLEDGE_REVIEW_SLA_HOURS,
    )


@router.get("/needs/recent")
def get_recent_needs(limit: int = 50, db: Session = Depends(get_db)):
    needs = db.query(StudentNeedSummary).order_by(desc(StudentNeedSummary.created_at)).limit(limit).all()
    return {"data": needs}


@router.get("/needs/tags")
def get_needs_tags(db: Session = Depends(get_db)):
    needs = db.query(StudentNeedSummary).all()
    preference_counts = {}
    concern_counts = {}
    for need in needs:
        try:
            if need.preference_tags:
                tags = json.loads(need.preference_tags)
                for t in tags:
                    preference_counts[t] = preference_counts.get(t, 0) + 1
            if need.concern_tags:
                tags = json.loads(need.concern_tags)
                for t in tags:
                    concern_counts[t] = concern_counts.get(t, 0) + 1
        except Exception:
            pass
    return {"preferences": preference_counts, "concerns": concern_counts}


@router.get("/conversations/recent")
def get_recent_conversations(limit: int = 50, db: Session = Depends(get_db)):
    logs = db.query(ConversationLog).order_by(desc(ConversationLog.created_at)).limit(limit).all()
    return {"data": logs}


@router.get("/crawled/pending")
def get_crawled_pending(
    limit: int = 50,
    offset: int = 0,
    status: Optional[str] = "pending",
    db: Session = Depends(get_db),
):
    docs = (
        db.query(CrawledDocument)
        .filter(CrawledDocument.status == status)
        .order_by(desc(CrawledDocument.crawled_at))
        .offset(offset)
        .limit(limit)
        .all()
    )
    return {
        "total": db.query(CrawledDocument).filter(CrawledDocument.status == status).count(),
        "review_sla_hours": settings.KNOWLEDGE_REVIEW_SLA_HOURS,
        "data": [
            review_queue_item(
                document,
                review_sla_hours=settings.KNOWLEDGE_REVIEW_SLA_HOURS,
            )
            for document in docs
        ],
    }


@router.post("/crawled/{doc_id}/approve")
def approve_crawled_document(
    doc_id: int,
    db: Session = Depends(get_db),
    principal: ServicePrincipal = Depends(require_admin_principal),
):
    doc = db.query(CrawledDocument).filter(CrawledDocument.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    if doc.status not in ("pending", "rejected"):
        raise HTTPException(status_code=400, detail=f"Cannot approve document with status '{doc.status}'")
    doc.status = "approved"
    doc.reviewed_at = datetime.now()
    add_audit_event(
        db,
        actor_id=principal.actor_id,
        action="knowledge.approve",
        resource_type="crawled_document",
        resource_id=doc_id,
    )
    db.commit()
    return {"message": "Document approved", "id": doc_id, "status": doc.status}


@router.post("/crawled/{doc_id}/reject")
def reject_crawled_document(
    doc_id: int,
    db: Session = Depends(get_db),
    principal: ServicePrincipal = Depends(require_admin_principal),
):
    doc = db.query(CrawledDocument).filter(CrawledDocument.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    doc.status = "rejected"
    doc.reviewed_at = datetime.now()
    add_audit_event(
        db,
        actor_id=principal.actor_id,
        action="knowledge.reject",
        resource_type="crawled_document",
        resource_id=doc_id,
    )
    db.commit()
    return {"message": "Document rejected", "id": doc_id, "status": doc.status}


@router.post("/crawled/{doc_id}/index")
def index_crawled_document(
    doc_id: int,
    db: Session = Depends(get_db),
    principal: ServicePrincipal = Depends(require_admin_principal),
):
    doc = db.query(CrawledDocument).filter(CrawledDocument.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    if doc.status != "approved":
        raise HTTPException(status_code=400, detail=f"Document must be 'approved' to index, current status: '{doc.status}'")

    success = index_single_document(doc_id)
    if success:
        add_audit_event(
            db,
            actor_id=principal.actor_id,
            action="knowledge.index",
            resource_type="crawled_document",
            resource_id=doc_id,
        )
        db.commit()
        return {"message": "Document indexed into ChromaDB", "id": doc_id, "status": "indexed"}
    else:
        raise HTTPException(status_code=500, detail="Failed to index document into ChromaDB")
