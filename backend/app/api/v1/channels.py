from datetime import datetime
import json
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, status
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.v1.deps import TenantContext, require_permission
from app.application.channel_service import (
    check_channel_account_health,
    connect_channel_account,
    disconnect_channel_account,
    ingest_email_webhook,
    ingest_telegram_webhook,
    ingest_whatsapp_webhook,
    list_channel_capabilities,
    list_connected_accounts,
    send_channel_outbound_message,
    verify_whatsapp_webhook_handshake,
)
from app.core.errors import ValidationDomainError
from app.core.rbac import Permission
from app.infrastructure.db.session import get_db

router = APIRouter(tags=["channels-and-webhooks"])


class ChannelCapabilityResponse(BaseModel):
    provider: str
    implementation_status: str
    supports_inbound_webhooks: bool
    supports_outbound_messaging: bool
    required_credentials: list[str]
    external_blocker_notes: str


class ConnectChannelRequest(BaseModel):
    provider: str = Field(default="TELEGRAM", min_length=3, max_length=32)
    display_name: str = Field(min_length=2, max_length=160)
    bot_token: str | None = Field(default=None, min_length=10, max_length=200)
    credentials: dict[str, Any] | None = None
    webhook_url: str | None = Field(default=None, max_length=500)


class ConnectedAccountResponse(BaseModel):
    id: UUID
    organization_id: UUID
    provider: str
    display_name: str
    external_account_id: str
    status: str
    webhook_url: str | None
    webhook_endpoint_path: str
    last_health_check_at: datetime | None
    last_error: str
    created_at: datetime
    updated_at: datetime


class ConnectChannelResponse(BaseModel):
    account: ConnectedAccountResponse
    webhook_secret_once: str


class HealthCheckResponse(BaseModel):
    account: ConnectedAccountResponse
    healthy: bool
    mode: str
    detail: str


class OutboundSendRequest(BaseModel):
    conversation_id: UUID
    content: str = Field(min_length=1, max_length=4000)
    live_delivery: bool | None = None


class OutboundSendResponse(BaseModel):
    message_id: UUID
    delivery_status: str
    delivered: bool
    mode: str
    external_message_id: str | None
    error_code: str | None
    error_message: str | None


def _to_account_response(acc: Any) -> ConnectedAccountResponse:
    path_prefix = acc.provider.lower()
    return ConnectedAccountResponse(
        id=acc.id,
        organization_id=acc.organization_id,
        provider=acc.provider,
        display_name=acc.display_name,
        external_account_id=acc.external_account_id,
        status=acc.status,
        webhook_url=acc.webhook_url,
        webhook_endpoint_path=f"/api/v1/webhooks/{path_prefix}/{acc.id}",
        last_health_check_at=acc.last_health_check_at,
        last_error=acc.last_error,
        created_at=acc.created_at,
        updated_at=acc.updated_at,
    )


@router.get("/channels/capabilities", response_model=list[ChannelCapabilityResponse])
def get_capabilities(
    ctx: TenantContext = Depends(require_permission(Permission.ORG_READ)),
) -> list[ChannelCapabilityResponse]:
    del ctx
    return [
        ChannelCapabilityResponse(
            provider=c.provider,
            implementation_status=c.implementation_status,
            supports_inbound_webhooks=c.supports_inbound_webhooks,
            supports_outbound_messaging=c.supports_outbound_messaging,
            required_credentials=c.required_credentials,
            external_blocker_notes=c.external_blocker_notes,
        )
        for c in list_channel_capabilities()
    ]


@router.get("/channels/accounts", response_model=list[ConnectedAccountResponse])
def get_connected_accounts(
    ctx: TenantContext = Depends(require_permission(Permission.ORG_READ)),
    db: Session = Depends(get_db),
) -> list[ConnectedAccountResponse]:
    accounts = list_connected_accounts(db, organization_id=ctx.organization_id)
    return [_to_account_response(a) for a in accounts]


@router.post("/channels/accounts", response_model=ConnectChannelResponse, status_code=status.HTTP_201_CREATED)
def post_connect_account(
    payload: ConnectChannelRequest,
    ctx: TenantContext = Depends(require_permission(Permission.CHANNEL_MANAGE)),
    db: Session = Depends(get_db),
) -> ConnectChannelResponse:
    account, webhook_secret = connect_channel_account(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        provider=payload.provider,
        display_name=payload.display_name,
        bot_token=payload.bot_token,
        credentials=payload.credentials,
        webhook_url=payload.webhook_url,
        ip_address=ctx.ip_address,
    )
    return ConnectChannelResponse(
        account=_to_account_response(account),
        webhook_secret_once=webhook_secret,
    )


@router.post("/channels/accounts/{account_id}/health", response_model=HealthCheckResponse)
def post_check_health(
    account_id: UUID,
    live_probe: bool = Query(default=False),
    ctx: TenantContext = Depends(require_permission(Permission.CHANNEL_MANAGE)),
    db: Session = Depends(get_db),
) -> HealthCheckResponse:
    account, result = check_channel_account_health(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        account_id=account_id,
        live_probe=live_probe,
        ip_address=ctx.ip_address,
    )
    return HealthCheckResponse(
        account=_to_account_response(account),
        healthy=result.healthy,
        mode=result.mode,
        detail=result.detail,
    )


@router.post("/channels/accounts/{account_id}/disconnect", response_model=ConnectedAccountResponse)
def post_disconnect_account(
    account_id: UUID,
    ctx: TenantContext = Depends(require_permission(Permission.CHANNEL_MANAGE)),
    db: Session = Depends(get_db),
) -> ConnectedAccountResponse:
    account = disconnect_channel_account(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        account_id=account_id,
        ip_address=ctx.ip_address,
    )
    return _to_account_response(account)


@router.post("/channels/accounts/{account_id}/send", response_model=OutboundSendResponse)
def post_send_outbound(
    account_id: UUID,
    payload: OutboundSendRequest,
    ctx: TenantContext = Depends(require_permission(Permission.CONVERSATION_WRITE)),
    db: Session = Depends(get_db),
) -> OutboundSendResponse:
    msg, result = send_channel_outbound_message(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        account_id=account_id,
        conversation_id=payload.conversation_id,
        content=payload.content,
        live_delivery=payload.live_delivery,
        ip_address=ctx.ip_address,
    )
    return OutboundSendResponse(
        message_id=msg.id,
        delivery_status=msg.delivery_status,
        delivered=result.delivered,
        mode=result.mode,
        external_message_id=result.external_message_id,
        error_code=result.error_code,
        error_message=result.error_message,
    )


@router.post("/webhooks/telegram/{account_id}")
def receive_telegram_webhook(
    account_id: UUID,
    payload: dict[str, Any],
    x_telegram_bot_api_secret_token: str | None = Header(default=None, alias="X-Telegram-Bot-Api-Secret-Token"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return ingest_telegram_webhook(
        db,
        account_id=account_id,
        secret_token=x_telegram_bot_api_secret_token,
        payload=payload,
    )


@router.get("/webhooks/whatsapp/{account_id}", response_class=PlainTextResponse)
def verify_whatsapp_webhook(
    account_id: UUID,
    hub_mode: str | None = Query(default=None, alias="hub.mode"),
    hub_verify_token: str | None = Query(default=None, alias="hub.verify_token"),
    hub_challenge: str | None = Query(default=None, alias="hub.challenge"),
    db: Session = Depends(get_db),
) -> str:
    return verify_whatsapp_webhook_handshake(
        db,
        account_id=account_id,
        hub_mode=hub_mode,
        hub_verify_token=hub_verify_token,
        hub_challenge=hub_challenge,
    )


@router.post("/webhooks/whatsapp/{account_id}")
async def receive_whatsapp_webhook(
    account_id: UUID,
    request: Request,
    x_hub_signature_256: str | None = Header(default=None, alias="X-Hub-Signature-256"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    raw_body = await request.body()
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception as exc:
        raise ValidationDomainError(f"Malformed JSON in WhatsApp webhook payload: {exc}") from exc

    return ingest_whatsapp_webhook(
        db,
        account_id=account_id,
        raw_body=raw_body,
        signature_header=x_hub_signature_256,
        payload=payload,
    )


@router.post("/webhooks/email/{account_id}")
def receive_email_webhook(
    account_id: UUID,
    payload: dict[str, Any],
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return ingest_email_webhook(
        db,
        account_id=account_id,
        secret_token=x_webhook_secret,
        payload=payload,
    )
