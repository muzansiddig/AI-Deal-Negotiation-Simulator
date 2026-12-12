from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.v1.deps import TenantContext, require_permission
from app.api.v1.schemas import AuditLogResponse, PaginatedAuditLogsResponse
from app.application import organization_service
from app.core.rbac import Permission
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/audit", tags=["audit"])

_SENSITIVE_METADATA_TOKENS = ("email", "password", "secret", "token", "credential", "authorization", "api_key")


def _sanitize_audit_metadata(meta: dict | None) -> dict:
    if not isinstance(meta, dict):
        return {}
    clean: dict = {}
    for k, v in meta.items():
        lower_k = str(k).lower()
        if any(tok in lower_k for tok in _SENSITIVE_METADATA_TOKENS):
            clean[k] = "[REDACTED]"
        elif isinstance(v, dict):
            clean[k] = _sanitize_audit_metadata(v)
        else:
            clean[k] = v
    return clean


@router.get("/logs", response_model=PaginatedAuditLogsResponse)
def get_audit_logs(
    action: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: TenantContext = Depends(require_permission(Permission.AUDIT_READ)),
    db: Session = Depends(get_db),
) -> PaginatedAuditLogsResponse:
    items, total = organization_service.list_audit_logs(
        db,
        organization_id=ctx.organization_id,
        action=action,
        limit=limit,
        offset=offset,
    )
    return PaginatedAuditLogsResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[
            AuditLogResponse(
                id=row.id,
                organization_id=row.organization_id,
                actor_user_id=row.actor_user_id,
                actor_type=row.actor_type,
                action=row.action,
                resource_type=row.resource_type,
                resource_id=row.resource_id,
                request_id=row.request_id,
                ip_address=None,
                metadata=_sanitize_audit_metadata(row.metadata_json),
                created_at=row.created_at,
            )
            for row in items
        ],
    )
