from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.v1.deps import TenantContext, require_permission
from app.application.analytics_service import get_analytics_overview
from app.core.rbac import Permission
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/overview")
def analytics_overview(
    days: int = Query(default=30, ge=1, le=365),
    provider: str | None = Query(default=None),
    ctx: TenantContext = Depends(require_permission(Permission.ORG_READ)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_analytics_overview(
        db,
        organization_id=ctx.organization_id,
        days=days,
        provider=provider,
    )
