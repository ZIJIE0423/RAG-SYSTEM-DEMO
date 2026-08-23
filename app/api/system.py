from fastapi import APIRouter, HTTPException
from sqlalchemy import text

from app.core.config import settings
from app.database.mysql import engine
from app.observability.metrics import request_metrics
from app.platform.cache import rag_cache

router = APIRouter()


@router.get("/health")
def health_check():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database health check failed") from exc
    return {"status": "ok", "database": "ok"}


@router.get("/metrics")
def get_metrics():
    return {
        "http": request_metrics.snapshot(),
        "cache": {"rag": rag_cache.snapshot()},
    }


@router.get("/capabilities")
def get_capabilities():
    return {
        "version": "1",
        "modules": {
            "course_planning": settings.FEATURE_COURSE_PLANNING,
            "academic_history_import": settings.FEATURE_ACADEMIC_HISTORY,
            "schedule_conflict": settings.FEATURE_SCHEDULE_CONFLICT,
            "course_feedback": settings.FEATURE_COURSE_FEEDBACK,
            "student_review_rag": settings.FEATURE_STUDENT_REVIEW_RAG,
        },
        "academic_history": {
            "supported_formats": ["csv", "tsv", "xlsx", "xlsm", "json", "txt", "md", "pdf"],
            "image_ocr_configured": bool(settings.HISTORY_OCR_ENDPOINT),
            "default_completion_status": "assumed_passed",
            "max_upload_mb": settings.MAX_HISTORY_UPLOAD_MB,
        },
        "integration": {
            "course_offering_snapshot": True,
            "programme_version_import": True,
        },
    }
