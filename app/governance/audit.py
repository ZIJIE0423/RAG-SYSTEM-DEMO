import json
from typing import Any

from sqlalchemy.orm import Session

from app.core.request_context import get_request_context
from app.models.log import AuditEvent


def add_audit_event(
    db: Session,
    *,
    actor_id: str,
    action: str,
    resource_type: str,
    resource_id: str | int | None,
    result: str = "success",
    metadata: dict[str, Any] | None = None,
) -> AuditEvent:
    context = get_request_context()
    event = AuditEvent(
        trace_id=context.trace_id if context else None,
        tenant_id=context.tenant_id if context else None,
        actor_id=actor_id,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        result=result,
        metadata_json=json.dumps(metadata or {}, ensure_ascii=False),
    )
    db.add(event)
    return event
