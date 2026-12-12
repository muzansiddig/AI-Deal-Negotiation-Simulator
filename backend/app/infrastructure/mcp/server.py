"""Read-only Model Context Protocol (MCP / JSON-RPC 2.0) server for the NexaNegotiation engine.

Security invariants:
- Strictly READ-ONLY: zero state mutations, zero external message dispatch.
- Enforces JWT + organization RBAC (`Permission.DEAL_READ`) + fail-closed PostgreSQL RLS
  on every tool call; cross-tenant IDs return NotFoundError without leaking existence.
- Delegates exclusively to deterministic fixed-point Decimal domain functions.
"""

from __future__ import annotations

from dataclasses import asdict
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.deal_service import get_deal, issue_row_to_spec
from app.application.negotiation_service import get_negotiation_workspace
from app.core.errors import AppError, ValidationDomainError
from app.domain.negotiation.utility import evaluate_offer
from app.infrastructure.db.models import OrganizationPolicy

MCP_PROTOCOL_VERSION = "2024-11-05"
MCP_SERVER_INFO = {"name": "nexanegotiation-mcp", "version": "1.0.0"}

READ_ONLY_TOOLS: list[dict[str, Any]] = [
    {
        "name": "evaluate_offer",
        "description": (
            "Deterministically evaluate a proposed multi-issue offer against a tenant-scoped deal's "
            "Decimal utility model, hard constraints, and organization discount policy. Read-only."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["deal_id", "terms"],
            "properties": {
                "deal_id": {"type": "string", "description": "UUID of the deal owned by the active organization."},
                "terms": {
                    "type": "object",
                    "description": "Map of issue_key -> proposed value (numeric or categorical).",
                },
                "batna_utility": {
                    "type": "number",
                    "minimum": 0.0,
                    "maximum": 1.0,
                    "default": 0.3,
                },
            },
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    },
    {
        "name": "compute_zopa",
        "description": (
            "Compute honest ZOPA (Zone of Possible Agreement) status for a tenant-scoped negotiation "
            "session. Never fabricates unknown counterparty reservation values in LIVE mode. Read-only."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["session_id"],
            "properties": {
                "session_id": {"type": "string", "description": "UUID of the negotiation session."},
            },
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    },
    {
        "name": "list_strategies",
        "description": (
            "List deterministic, policy-checked candidate negotiation strategies for a tenant-scoped "
            "negotiation session, including utility, concession cost, and human-approval flags. Read-only."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["session_id"],
            "properties": {
                "session_id": {"type": "string", "description": "UUID of the negotiation session."},
            },
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    },
]


def _parse_uuid(raw: Any, field_name: str) -> UUID:
    try:
        return UUID(str(raw))
    except Exception as exc:
        raise ValidationDomainError(f"Invalid UUID for '{field_name}'.") from exc


def _to_json_safe(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return str(obj)
    if isinstance(obj, UUID):
        return str(obj)
    if isinstance(obj, dict):
        return {k: _to_json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_json_safe(v) for v in obj]
    return obj


def execute_mcp_tool(
    db: Session,
    *,
    organization_id: UUID,
    tool_name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    """Execute one strictly read-only negotiation engine MCP tool under tenant RLS."""
    if tool_name == "evaluate_offer":
        deal_id = _parse_uuid(arguments.get("deal_id"), "deal_id")
        terms = arguments.get("terms")
        if not isinstance(terms, dict) or not terms:
            raise ValidationDomainError("'terms' must be a non-empty JSON object.")
        batna_utility = float(arguments.get("batna_utility", 0.3))
        if not (0.0 <= batna_utility <= 1.0):
            raise ValidationDomainError("'batna_utility' must be between 0.0 and 1.0.")

        deal = get_deal(db, organization_id=organization_id, deal_id=deal_id)
        issue_specs = [issue_row_to_spec(i) for i in deal.issues]
        policy = db.scalar(
            select(OrganizationPolicy).where(OrganizationPolicy.organization_id == organization_id)
        )
        max_disc = float(policy.max_discount_pct) if policy else None
        appr_disc = float(policy.require_human_approval_above_discount_pct) if policy else None

        ev = evaluate_offer(
            issue_specs,
            terms,
            batna_utility=batna_utility,
            max_discount_pct=max_disc,
            approval_discount_threshold_pct=appr_disc,
            deal_currency=deal.currency,
        )
        return _to_json_safe(
            {
                "deal_id": str(deal.id),
                "currency": deal.currency,
                "is_feasible": ev.is_feasible,
                "total_utility": ev.total_utility,
                "requires_human_approval": ev.requires_human_approval,
                "utility_breakdown": [asdict(b) for b in ev.breakdown],
                "constraint_violations": [asdict(v) for v in ev.violations],
            }
        )

    if tool_name == "compute_zopa":
        session_id = _parse_uuid(arguments.get("session_id"), "session_id")
        ws = get_negotiation_workspace(db, organization_id=organization_id, session_id=session_id)
        return _to_json_safe(
            {
                "session_id": str(ws["session"].id),
                "mode": ws["session"].mode,
                "zopa": ws["zopa"],
            }
        )

    if tool_name == "list_strategies":
        session_id = _parse_uuid(arguments.get("session_id"), "session_id")
        ws = get_negotiation_workspace(db, organization_id=organization_id, session_id=session_id)
        return _to_json_safe(
            {
                "session_id": str(ws["session"].id),
                "mode": ws["session"].mode,
                "state": ws["session"].state,
                "strategies": ws["strategies"],
            }
        )

    raise KeyError(f"Unknown or non-read-only MCP tool: {tool_name}")


def handle_mcp_jsonrpc(
    db: Session,
    *,
    organization_id: UUID,
    request_payload: dict[str, Any],
) -> dict[str, Any]:
    """Handle one MCP JSON-RPC 2.0 request (`initialize`, `tools/list`, `tools/call`)."""
    req_id = request_payload.get("id")
    method = str(request_payload.get("method") or "")
    params = request_payload.get("params") or {}

    if request_payload.get("jsonrpc") != "2.0" or not method:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32600, "message": "Invalid JSON-RPC 2.0 request."},
        }

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "serverInfo": MCP_SERVER_INFO,
                "capabilities": {"tools": {"listChanged": False}},
            },
        }

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"tools": READ_ONLY_TOOLS},
        }

    if method == "tools/call":
        tool_name = str(params.get("name") or "")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": "Tool 'arguments' must be an object."},
            }
        try:
            structured = execute_mcp_tool(
                db,
                organization_id=organization_id,
                tool_name=tool_name,
                arguments=arguments,
            )
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": str(structured)}],
                    "structuredContent": structured,
                    "isError": False,
                },
            }
        except KeyError as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": str(exc)},
            }
        except AppError as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {
                    "code": -32000,
                    "message": exc.message,
                    "data": {"code": exc.code, "status": exc.status_code},
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Unsupported MCP method: {method}"},
    }
