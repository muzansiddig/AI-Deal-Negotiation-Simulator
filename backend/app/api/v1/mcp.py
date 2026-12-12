"""Tenant-authenticated Read-Only MCP HTTP transport (`/api/v1/mcp`)."""

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.v1.deps import TenantContext, require_permission
from app.core.rbac import Permission
from app.infrastructure.db.session import get_db
from app.infrastructure.mcp.server import READ_ONLY_TOOLS, handle_mcp_jsonrpc

router = APIRouter(prefix="/mcp", tags=["mcp-read-only"])


@router.get("/tools")
def list_mcp_tools(
    ctx: TenantContext = Depends(require_permission(Permission.DEAL_READ)),
) -> dict[str, Any]:
    del ctx
    return {"read_only": True, "tools": READ_ONLY_TOOLS}


@router.post("")
def invoke_mcp_jsonrpc(
    payload: dict[str, Any],
    ctx: TenantContext = Depends(require_permission(Permission.DEAL_READ)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return handle_mcp_jsonrpc(
        db,
        organization_id=ctx.organization_id,
        request_payload=payload,
    )
