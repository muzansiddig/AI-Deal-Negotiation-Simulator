import json
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.application.audit_service import record_audit_event
from app.core.config import get_settings
from app.core.errors import NotFoundError, UnauthorizedError, ValidationDomainError
from app.core.security import decrypt_secret, encrypt_secret, generate_opaque_token, hash_opaque_token
from app.infrastructure.db.models import (
    ConnectedAccount,
    Conversation,
    ConversationEvent,
    Customer,
    CustomerIdentity,
    Message,
    WebhookEvent,
)
from app.infrastructure.db.session import set_db_tenant_context
from app.infrastructure.integrations import (
    ChannelAdapter,
    ChannelCapability,
    HealthCheckResult,
    InstagramChannelAdapter,
    OutboundSendResult,
    TelegramChannelAdapter,
    WhatsAppChannelAdapter,
)

ADAPTERS: dict[str, ChannelAdapter] = {
    "TELEGRAM": TelegramChannelAdapter(),
    "WHATSAPP": WhatsAppChannelAdapter(),
    "INSTAGRAM": InstagramChannelAdapter(),
}


def get_adapter(provider: str) -> ChannelAdapter:
    key = provider.upper().strip()
    adapter = ADAPTERS.get(key)
    if adapter is None:
        raise ValidationDomainError(f"Unsupported channel provider: {provider}")
    return adapter


def list_channel_capabilities() -> list[ChannelCapability]:
    return [adapter.capability() for adapter in ADAPTERS.values()]


def list_connected_accounts(db: Session, *, organization_id: UUID) -> list[ConnectedAccount]:
    return list(
        db.scalars(
            select(ConnectedAccount)
            .where(ConnectedAccount.organization_id == organization_id)
            .order_by(ConnectedAccount.created_at.desc())
        ).all()
    )


def connect_channel_account(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    provider: str,
    display_name: str,
    bot_token: str | None = None,
    webhook_url: str | None = None,
    ip_address: str | None = None,
) -> tuple[ConnectedAccount, str]:
    adapter = get_adapter(provider)
    cap = adapter.capability()
    if cap.implementation_status != "PRODUCTION_READY":
        raise ValidationDomainError(
            f"Provider {cap.provider} is {cap.implementation_status}: {cap.external_blocker_notes}"
        )

    if not bot_token:
        raise ValidationDomainError("bot_token is required to connect a Telegram bot account.")

    validated_token = TelegramChannelAdapter.validate_bot_token_format(bot_token)
    bot_id_prefix = validated_token.split(":", 1)[0]

    webhook_secret = generate_opaque_token(24)
    webhook_secret_hash = hash_opaque_token(webhook_secret)
    encrypted_creds = encrypt_secret(json.dumps({"bot_token": validated_token}))

    settings = get_settings()
    now = datetime.now(timezone.utc)
    account = ConnectedAccount(
        organization_id=organization_id,
        provider=cap.provider,
        display_name=display_name.strip(),
        external_account_id=bot_id_prefix,
        status="CONNECTED",
        credentials_encrypted=encrypted_creds,
        webhook_secret_hash=webhook_secret_hash,
        webhook_url=webhook_url.strip() if webhook_url else None,
        last_health_check_at=now,
        last_error="",
        created_by_user_id=actor_user_id,
    )
    db.add(account)
    db.flush()

    if not account.webhook_url and settings.public_webhook_base_url:
        base = settings.public_webhook_base_url.rstrip("/")
        account.webhook_url = f"{base}/api/v1/webhooks/telegram/{account.id}"

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="channel.connected",
        resource_type="connected_account",
        resource_id=str(account.id),
        metadata={"provider": cap.provider, "display_name": account.display_name, "bot_id": bot_id_prefix},
        ip_address=ip_address,
    )
    db.flush()
    db.refresh(account)
    db.commit()
    return account, webhook_secret


def check_channel_account_health(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    account_id: UUID,
    live_probe: bool = False,
    adapter_override: ChannelAdapter | None = None,
    ip_address: str | None = None,
) -> tuple[ConnectedAccount, HealthCheckResult]:
    account = db.scalar(
        select(ConnectedAccount).where(
            ConnectedAccount.id == account_id,
            ConnectedAccount.organization_id == organization_id,
        )
    )
    if account is None:
        raise NotFoundError("Connected channel account not found.")

    adapter = adapter_override or get_adapter(account.provider)
    creds = json.loads(decrypt_secret(account.credentials_encrypted))
    result = adapter.check_health(credentials=creds, live_probe=live_probe)

    account.last_health_check_at = datetime.now(timezone.utc)
    if result.healthy:
        if account.status == "ERROR":
            account.status = "CONNECTED"
        account.last_error = ""
        if result.external_account_id:
            account.external_account_id = result.external_account_id
    else:
        account.status = "ERROR"
        account.last_error = result.detail

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="channel.health_checked",
        resource_type="connected_account",
        resource_id=str(account.id),
        metadata={"provider": account.provider, "healthy": result.healthy, "mode": result.mode},
        ip_address=ip_address,
    )
    db.flush()
    db.refresh(account)
    db.commit()
    return account, result


def disconnect_channel_account(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    account_id: UUID,
    ip_address: str | None = None,
) -> ConnectedAccount:
    account = db.scalar(
        select(ConnectedAccount).where(
            ConnectedAccount.id == account_id,
            ConnectedAccount.organization_id == organization_id,
        )
    )
    if account is None:
        raise NotFoundError("Connected channel account not found.")

    account.status = "DISCONNECTED"
    account.updated_at = datetime.now(timezone.utc)
    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="channel.disconnected",
        resource_type="connected_account",
        resource_id=str(account.id),
        metadata={"provider": account.provider, "display_name": account.display_name},
        ip_address=ip_address,
    )
    db.flush()
    db.refresh(account)
    db.commit()
    return account


def ingest_telegram_webhook(
    db: Session,
    *,
    account_id: UUID,
    secret_token: str | None,
    payload: dict[str, Any],
    adapter_override: TelegramChannelAdapter | None = None,
) -> dict[str, Any]:
    """Authenticate webhook via SECURITY DEFINER hash check, bind tenant RLS, deduplicate, and upsert CRM/Inbox."""
    if not secret_token or not secret_token.strip():
        raise UnauthorizedError("Missing X-Telegram-Bot-Api-Secret-Token header.")

    secret_hash = hash_opaque_token(secret_token.strip())
    org_id = db.scalar(
        text("SELECT resolve_webhook_account(:aid, :shash)"),
        {"aid": str(account_id), "shash": secret_hash},
    )
    if org_id is None:
        raise UnauthorizedError("Invalid webhook credentials or disconnected channel account.")

    resolved_org_id = org_id if isinstance(org_id, UUID) else UUID(str(org_id))

    # Bind transaction-scoped PostgreSQL RLS strictly to the authenticated tenant
    set_db_tenant_context(db, organization_id=resolved_org_id)

    adapter = adapter_override or TelegramChannelAdapter()
    normalized = adapter.parse_inbound_webhook(payload)
    if normalized is None:
        return {"status": "ignored_non_text_update", "duplicate": False, "conversation_id": None, "message_id": None}

    # Check idempotency ledger before writing CRM/Inbox records
    existing_event = db.scalar(
        select(WebhookEvent).where(
            WebhookEvent.connected_account_id == account_id,
            WebhookEvent.external_event_id == normalized.external_event_id,
        )
    )
    if existing_event is not None:
        return {
            "status": "duplicate_ignored",
            "duplicate": True,
            "external_event_id": normalized.external_event_id,
            "conversation_id": None,
            "message_id": None,
        }

    # Record webhook event with unique constraint enforcement
    event = WebhookEvent(
        organization_id=resolved_org_id,
        connected_account_id=account_id,
        provider="TELEGRAM",
        external_event_id=normalized.external_event_id,
        status="PROCESSED",
        payload_summary_json={
            "external_chat_id": normalized.external_chat_id,
            "external_sender_id": normalized.external_sender_id,
            "external_message_id": normalized.external_message_id,
            "text_length": len(normalized.text),
        },
    )
    db.add(event)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return {
            "status": "duplicate_ignored",
            "duplicate": True,
            "external_event_id": normalized.external_event_id,
            "conversation_id": None,
            "message_id": None,
        }

    # Upsert Customer & CustomerIdentity
    identity = db.scalar(
        select(CustomerIdentity).where(
            CustomerIdentity.organization_id == resolved_org_id,
            CustomerIdentity.provider == "TELEGRAM",
            CustomerIdentity.external_sender_id == normalized.external_sender_id,
        )
    )
    if identity is None:
        customer = Customer(
            organization_id=resolved_org_id,
            display_name=normalized.sender_display_name,
            tags_json=["telegram"],
            attributes_json={
                "telegram_chat_id": {
                    "value": normalized.external_chat_id,
                    "provenance": "SYSTEM_DERIVED",
                }
            },
        )
        db.add(customer)
        db.flush()

        identity = CustomerIdentity(
            organization_id=resolved_org_id,
            customer_id=customer.id,
            provider="TELEGRAM",
            external_sender_id=normalized.external_sender_id,
            display_handle=f"@{normalized.sender_username}" if normalized.sender_username else None,
            metadata_json={"telegram_chat_id": normalized.external_chat_id},
        )
        db.add(identity)
        db.flush()
    else:
        customer = db.scalar(
            select(Customer).where(Customer.id == identity.customer_id, Customer.organization_id == resolved_org_id)
        )
        assert customer is not None
        if identity.metadata_json.get("telegram_chat_id") != normalized.external_chat_id:
            identity.metadata_json = {**identity.metadata_json, "telegram_chat_id": normalized.external_chat_id}

    # Find active Telegram conversation for this customer, or open a new one
    now = datetime.now(timezone.utc)
    conv = db.scalar(
        select(Conversation)
        .where(
            Conversation.organization_id == resolved_org_id,
            Conversation.customer_id == customer.id,
            Conversation.provider == "TELEGRAM",
            Conversation.status.in_(["NEW", "OPEN", "PENDING_CUSTOMER", "PENDING_APPROVAL"]),
        )
        .order_by(Conversation.last_message_at.desc())
    )
    if conv is None:
        conv = Conversation(
            organization_id=resolved_org_id,
            customer_id=customer.id,
            provider="TELEGRAM",
            interaction_type="PRIVATE_MESSAGE",
            subject=f"Telegram chat with {customer.display_name}",
            status="OPEN",
            priority="NORMAL",
            unread_count=1,
            last_message_at=now,
        )
        db.add(conv)
        db.flush()
        db.add(
            ConversationEvent(
                organization_id=resolved_org_id,
                conversation_id=conv.id,
                event_type="CONVERSATION_CREATED_FROM_WEBHOOK",
                to_status="OPEN",
                metadata_json={"provider": "TELEGRAM", "connected_account_id": str(account_id)},
            )
        )
    else:
        conv.unread_count += 1
        conv.last_message_at = now
        conv.version += 1

    # Deduplicate message by external_message_id if already stored
    msg = db.scalar(
        select(Message).where(
            Message.organization_id == resolved_org_id,
            Message.conversation_id == conv.id,
            Message.external_message_id == normalized.external_message_id,
        )
    )
    if msg is None:
        msg = Message(
            organization_id=resolved_org_id,
            conversation_id=conv.id,
            external_message_id=normalized.external_message_id,
            sender_type="CUSTOMER",
            sender_id=normalized.external_sender_id,
            message_type="TEXT",
            content=normalized.text,
            delivery_status="RECEIVED",
            metadata_json={
                "provider": "TELEGRAM",
                "connected_account_id": str(account_id),
                "telegram_chat_id": normalized.external_chat_id,
                **normalized.raw_metadata,
            },
        )
        db.add(msg)
        db.flush()

    record_audit_event(
        db,
        organization_id=resolved_org_id,
        actor_user_id=None,
        action="webhook.telegram.ingested",
        resource_type="conversation",
        resource_id=str(conv.id),
        metadata={
            "connected_account_id": str(account_id),
            "external_event_id": normalized.external_event_id,
            "message_id": str(msg.id),
        },
    )
    db.flush()
    conv_id = str(conv.id)
    msg_id = str(msg.id)
    customer_id = str(customer.id)
    db.commit()

    return {
        "status": "processed",
        "duplicate": False,
        "external_event_id": normalized.external_event_id,
        "customer_id": customer_id,
        "conversation_id": conv_id,
        "message_id": msg_id,
    }


def send_channel_outbound_message(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    account_id: UUID,
    conversation_id: UUID,
    content: str,
    live_delivery: bool | None = None,
    adapter_override: ChannelAdapter | None = None,
    ip_address: str | None = None,
) -> tuple[Message, OutboundSendResult]:
    account = db.scalar(
        select(ConnectedAccount).where(
            ConnectedAccount.id == account_id,
            ConnectedAccount.organization_id == organization_id,
        )
    )
    if account is None:
        raise NotFoundError("Connected channel account not found.")
    if account.status != "CONNECTED":
        raise ValidationDomainError(f"Connected account status is {account.status}; reconnect before sending.")

    conv = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == organization_id,
        )
    )
    if conv is None:
        raise NotFoundError("Conversation not found.")

    identity = db.scalar(
        select(CustomerIdentity).where(
            CustomerIdentity.organization_id == organization_id,
            CustomerIdentity.customer_id == conv.customer_id,
            CustomerIdentity.provider == account.provider,
        )
    )
    if identity is None:
        raise ValidationDomainError(
            f"Customer in this conversation has no linked {account.provider} identity / chat ID."
        )

    chat_id = str(identity.metadata_json.get("telegram_chat_id") or identity.external_sender_id)
    creds = json.loads(decrypt_secret(account.credentials_encrypted))
    adapter = adapter_override or get_adapter(account.provider)
    should_deliver_live = get_settings().telegram_live_delivery if live_delivery is None else live_delivery

    send_result = adapter.send_message(
        credentials=creds,
        external_chat_id=chat_id,
        text=content.strip(),
        live_delivery=should_deliver_live,
    )

    delivery_status = "SENT" if send_result.delivered else ("QUEUED" if send_result.mode == "OFFLINE_RECORDED" else "FAILED")
    now = datetime.now(timezone.utc)
    msg = Message(
        organization_id=organization_id,
        conversation_id=conv.id,
        external_message_id=send_result.external_message_id,
        sender_type="HUMAN_AGENT",
        sender_id=str(actor_user_id),
        message_type="TEXT",
        content=content.strip(),
        delivery_status=delivery_status,
        metadata_json={
            "provider": account.provider,
            "connected_account_id": str(account.id),
            "delivery_mode": send_result.mode,
            "error_code": send_result.error_code,
            "error_message": send_result.error_message,
        },
    )
    db.add(msg)
    conv.last_message_at = now
    conv.version += 1

    if send_result.mode == "ERROR":
        account.last_error = send_result.error_message or send_result.error_code or "Outbound send failed."

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="channel.outbound_sent",
        resource_type="conversation",
        resource_id=str(conv.id),
        metadata={
            "provider": account.provider,
            "account_id": str(account.id),
            "delivered": send_result.delivered,
            "mode": send_result.mode,
        },
        ip_address=ip_address,
    )
    db.flush()
    db.refresh(msg)
    db.commit()
    return msg, send_result
