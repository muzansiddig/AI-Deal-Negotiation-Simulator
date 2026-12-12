from uuid import UUID

from sqlalchemy.orm import Session

from app.core.logging import request_id_ctx
from app.infrastructure.db.models import AuditLog


def record_audit_event(
    db: Session,
    *,
    organization_id: UUID,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    actor_user_id: UUID | None = None,
    actor_type: str = "USER",
    ip_address: str | None = None,
    metadata: dict | None = None,
) -> AuditLog:
    entry = AuditLog(
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        actor_type=actor_type,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        request_id=request_id_ctx.get(),
        ip_address=ip_address,
        metadata_json=metadata or {},
    )
    db.add(entry)
    return entry
