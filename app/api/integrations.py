import hashlib
import json

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.security import require_integration_principal
from app.core.config import settings
from app.platform.idempotency import integration_idempotency_registry
from app.database.mysql import get_db
from app.models.planning import CourseOfferingSnapshot, ProgrammeRule
from app.schemas.planning import (
    CourseOfferingSnapshotImport,
    CourseOfferingSnapshotResponse,
    ProgrammeVersionImport,
)
from app.services.course_data_service import (
    SnapshotConflictError,
    import_course_offering_snapshot,
    import_programme_version,
)

router = APIRouter()


def _idempotency_key(request: Request, key: str) -> str:
    token = request.headers.get("X-Integration-Token", "")
    token_digest = hashlib.sha256(token.encode("utf-8")).hexdigest()[:16]
    return f"{request.url.path}:{token_digest}:{key}"


def _replay_or_none(request: Request, key: str | None, payload: dict) -> JSONResponse | None:
    if not key:
        return None
    if len(key) > 128:
        raise HTTPException(status_code=422, detail="Idempotency-Key must not exceed 128 characters")
    replay = integration_idempotency_registry.replay_or_none(
        _idempotency_key(request, key),
        json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str),
    )
    return JSONResponse(content=replay) if replay is not None else None


def _store_response(request: Request, key: str | None, payload: dict, response: dict) -> None:
    if not key:
        return
    integration_idempotency_registry.store(
        _idempotency_key(request, key),
        json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str),
        response,
        ttl_seconds=settings.IDEMPOTENCY_TTL_SECONDS,
    )


@router.post(
    "/course-offering-snapshots",
    response_model=CourseOfferingSnapshotResponse,
    dependencies=[Depends(require_integration_principal)],
)
def create_course_offering_snapshot(
    request: Request,
    payload: CourseOfferingSnapshotImport,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
):
    payload_data = payload.model_dump(mode="json")
    replay = _replay_or_none(request, idempotency_key, payload_data)
    if replay is not None:
        return replay
    try:
        snapshot, replay = import_course_offering_snapshot(db, payload)
    except SnapshotConflictError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    response = CourseOfferingSnapshotResponse(
        snapshot_db_id=snapshot.id,
        snapshot_id=snapshot.external_snapshot_id,
        semester=snapshot.semester,
        record_count=snapshot.record_count,
        checksum=snapshot.checksum,
        idempotent_replay=replay,
    ).model_dump()
    _store_response(request, idempotency_key, payload_data, response)
    return response


@router.get(
    "/course-offering-snapshots/{snapshot_id}",
    dependencies=[Depends(require_integration_principal)],
)
def get_course_offering_snapshot(snapshot_id: int, db: Session = Depends(get_db)):
    snapshot = db.query(CourseOfferingSnapshot).filter(CourseOfferingSnapshot.id == snapshot_id).first()
    if not snapshot:
        raise HTTPException(status_code=404, detail="Snapshot not found")
    return {
        "snapshot_db_id": snapshot.id,
        "snapshot_id": snapshot.external_snapshot_id,
        "tenant_id": snapshot.tenant_id,
        "semester": snapshot.semester,
        "status": snapshot.status,
        "record_count": snapshot.record_count,
        "generated_at": snapshot.generated_at,
        "imported_at": snapshot.imported_at,
    }


@router.post(
    "/programme-versions",
    dependencies=[Depends(require_integration_principal)],
)
def create_programme_version(
    request: Request,
    payload: ProgrammeVersionImport,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
):
    payload_data = payload.model_dump(mode="json")
    replay = _replay_or_none(request, idempotency_key, payload_data)
    if replay is not None:
        return replay
    programme = import_programme_version(db, payload)
    rule_count = db.query(ProgrammeRule).filter(
        ProgrammeRule.programme_version_id == programme.id
    ).count()
    response = {
        "programme_version_id": programme.id,
        "programme_code": programme.programme_code,
        "version_code": programme.version_code,
        "rule_count": rule_count,
    }
    _store_response(request, idempotency_key, payload_data, response)
    return response
