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
    EmailChannelAdapter,
    HealthCheckResult,
    InstagramChannelAdapter,
    NormalizedInboundMessage,
    OutboundSendResult,
    TelegramChannelAdapter,
    WhatsAppChannelAdapter,
)
from app.infrastructure.integrations.whatsapp import (
    verify_whatsapp_hub_challenge,
    verify_whatsapp_signature,
)

ADAPTERS: dict[str, ChannelAdapter] = {
    "TELEGRAM": TelegramChannelAdapter(),
    "WHATSAPP": WhatsAppChannelAdapter(),
    "EMAIL": EmailChannelAdapter(),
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
    credentials: dict[str, Any] | None = None,
    webhook_url: str | None = None,
    ip_address: str | None = None,
) -> tuple[ConnectedAccount, str]:
    adapter = get_adapter(provider)
    cap = adapter.capability()
    if cap.implementation_status != "PRODUCTION_READY":
        raise ValidationDomainError(
            f"Provider {cap.provider} is {cap.implementation_status}: {cap.external_blocker_notes}"
        )

    raw_creds = dict(credentials or {})
    if cap.provider == "TELEGRAM":
        token_value = bot_token or raw_creds.get("bot_token")
        if not token_value:
            raise ValidationDomainError("bot_token is required to connect a Telegram bot account.")
        validated_token = TelegramChannelAdapter.validate_bot_token_format(str(token_value))
        external_account_id = validated_token.split(":", 1)[0]
        stored_creds: dict[str, Any] = {"bot_token": validated_token}
        webhook_path_prefix = "telegram"
    elif cap.provider == "WHATSAPP":
        validated_wa = WhatsAppChannelAdapter.validate_credentials(raw_creds)
        external_account_id = validated_wa["phone_number_id"]
        stored_creds = validated_wa
        webhook_path_prefix = "whatsapp"
    elif cap.provider == "EMAIL":
        validated_email = EmailChannelAdapter.validate_credentials(raw_creds)
        external_account_id = validated_email["email_address"]
        stored_creds = validated_email
        webhook_path_prefix = "email"
    else:
        raise ValidationDomainError(f"Unsupported provider connection flow: {cap.provider}")

    webhook_secret = generate_opaque_token(24)
    webhook_secret_hash = hash_opaque_token(webhook_secret)
    encrypted_creds = encrypt_secret(json.dumps(stored_creds))

    settings = get_settings()
    now = datetime.now(timezone.utc)
    account = ConnectedAccount(
        organization_id=organization_id,
        provider=cap.provider,
        display_name=display_name.strip(),
        external_account_id=external_account_id,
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
        account.webhook_url = f"{base}/api/v1/webhooks/{webhook_path_prefix}/{account.id}"

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="channel.connected",
        resource_type="connected_account",
        resource_id=str(account.id),
        metadata={
            "provider": cap.provider,
            "display_name": account.display_name,
            "external_account_id": external_account_id,
        },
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


def _upsert_inbound_normalized_message(
    db: Session,
    *,
    resolved_org_id: UUID,
    account_id: UUID,
    normalized: NormalizedInboundMessage,
) -> dict[str, Any]:
    """Shared RLS-bound idempotent ingestion pipeline for Telegram, WhatsApp, and Email."""
    provider = normalized.provider.upper()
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

    event = WebhookEvent(
        organization_id=resolved_org_id,
        connected_account_id=account_id,
        provider=provider,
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
            CustomerIdentity.provider == provider,
            CustomerIdentity.external_sender_id == normalized.external_sender_id,
        )
    )
    provider_tag = provider.lower()
    chat_meta_key = f"{provider_tag}_chat_id"
    if identity is None:
        customer = Customer(
            organization_id=resolved_org_id,
            display_name=normalized.sender_display_name,
            email=normalized.external_sender_id if provider == "EMAIL" else None,
            phone=normalized.external_sender_id if provider == "WHATSAPP" else None,
            tags_json=[provider_tag],
            attributes_json={
                chat_meta_key: {
                    "value": normalized.external_chat_id,
                    "provenance": "SYSTEM_DERIVED",
                }
            },
        )
        db.add(customer)
        db.flush()

        display_handle = (
            f"@{normalized.sender_username}"
            if provider == "TELEGRAM" and normalized.sender_username
            else normalized.sender_username
        )
        identity = CustomerIdentity(
            organization_id=resolved_org_id,
            customer_id=customer.id,
            provider=provider,
            external_sender_id=normalized.external_sender_id,
            display_handle=display_handle,
            metadata_json={chat_meta_key: normalized.external_chat_id},
        )
        db.add(identity)
        db.flush()
    else:
        customer = db.scalar(
            select(Customer).where(Customer.id == identity.customer_id, Customer.organization_id == resolved_org_id)
        )
        assert customer is not None
        if identity.metadata_json.get(chat_meta_key) != normalized.external_chat_id:
            identity.metadata_json = {**identity.metadata_json, chat_meta_key: normalized.external_chat_id}

    # Conversation lookup & Email RFC-5322 threading
    now = datetime.now(timezone.utc)
    conv: Conversation | None = None
    thread_key = normalized.raw_metadata.get("email_thread_key") if provider == "EMAIL" else None

    if provider == "EMAIL" and thread_key:
        # 1. Match existing EMAIL conversation tagged with this RFC-5322 root thread key
        candidate_convs = list(
            db.scalars(
                select(Conversation)
                .where(
                    Conversation.organization_id == resolved_org_id,
                    Conversation.customer_id == customer.id,
                    Conversation.provider == "EMAIL",
                )
                .order_by(Conversation.last_message_at.desc())
            ).all()
        )
        for c in candidate_convs:
            if thread_key in (c.tags_json or []):
                conv = c
                break
        # 2. Fallback: match by In-Reply-To Message-ID in existing messages (handles multi-hop replies without References)
        in_reply_to = normalized.raw_metadata.get("in_reply_to")
        if conv is None and in_reply_to:
            parent_msg = db.scalar(
                select(Message).where(
                    Message.organization_id == resolved_org_id,
                    Message.external_message_id == in_reply_to,
                )
            )
            if parent_msg is not None:
                conv = db.scalar(
                    select(Conversation).where(
                        Conversation.id == parent_msg.conversation_id,
                        Conversation.organization_id == resolved_org_id,
                    )
                )
    else:
        conv = db.scalar(
            select(Conversation)
            .where(
                Conversation.organization_id == resolved_org_id,
                Conversation.customer_id == customer.id,
                Conversation.provider == provider,
                Conversation.status.in_(["OPEN", "PENDING", "WAITING_FOR_CUSTOMER", "WAITING_FOR_HUMAN"]),
            )
            .order_by(Conversation.last_message_at.desc())
        )

    if conv is None:
        subject = (
            str(normalized.raw_metadata.get("subject") or f"Email with {customer.display_name}")[:250]
            if provider == "EMAIL"
            else f"{provider.title()} chat with {customer.display_name}"
        )
        conv_tags = [thread_key] if thread_key else []
        conv = Conversation(
            organization_id=resolved_org_id,
            customer_id=customer.id,
            provider=provider,
            interaction_type="PRIVATE_MESSAGE",
            subject=subject,
            status="OPEN",
            priority="NORMAL",
            tags_json=conv_tags,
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
                metadata_json={"provider": provider, "connected_account_id": str(account_id)},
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
                "provider": provider,
                "connected_account_id": str(account_id),
                chat_meta_key: normalized.external_chat_id,
                **normalized.raw_metadata,
            },
        )
        db.add(msg)
        db.flush()

    record_audit_event(
        db,
        organization_id=resolved_org_id,
        actor_user_id=None,
        action=f"webhook.{provider_tag}.ingested",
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


def ingest_telegram_webhook(
    db: Session,
    *,
    account_id: UUID,
    secret_token: str | None,
    payload: dict[str, Any],
    adapter_override: TelegramChannelAdapter | None = None,
) -> dict[str, Any]:
    """Authenticate Telegram webhook via SECURITY DEFINER hash check, bind tenant RLS, deduplicate, and upsert."""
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
    set_db_tenant_context(db, organization_id=resolved_org_id)

    adapter = adapter_override or TelegramChannelAdapter()
    normalized = adapter.parse_inbound_webhook(payload)
    if normalized is None:
        return {"status": "ignored_non_text_update", "duplicate": False, "conversation_id": None, "message_id": None}

    return _upsert_inbound_normalized_message(
        db,
        resolved_org_id=resolved_org_id,
        account_id=account_id,
        normalized=normalized,
    )


def verify_whatsapp_webhook_handshake(
    db: Session,
    *,
    account_id: UUID,
    hub_mode: str | None,
    hub_verify_token: str | None,
    hub_challenge: str | None,
) -> str:
    """Authenticate Meta GET webhook verification challenge for a connected WhatsApp account."""
    row = db.execute(
        text("SELECT organization_id, credentials_encrypted FROM resolve_whatsapp_webhook_account(:aid)"),
        {"aid": str(account_id)},
    ).first()
    if row is None:
        raise UnauthorizedError("Unknown or disconnected WhatsApp channel account.")

    creds = json.loads(decrypt_secret(row[1]))
    return verify_whatsapp_hub_challenge(
        expected_verify_token=str(creds.get("verify_token") or ""),
        hub_mode=hub_mode,
        hub_verify_token=hub_verify_token,
        hub_challenge=hub_challenge,
    )


def ingest_whatsapp_webhook(
    db: Session,
    *,
    account_id: UUID,
    raw_body: bytes,
    signature_header: str | None,
    payload: dict[str, Any],
    adapter_override: WhatsAppChannelAdapter | None = None,
) -> dict[str, Any]:
    """Authenticate WhatsApp Cloud API webhook via HMAC-SHA256, bind tenant RLS, deduplicate, and upsert."""
    if not signature_header or not signature_header.strip():
        raise UnauthorizedError("Missing X-Hub-Signature-256 header.")

    row = db.execute(
        text("SELECT organization_id, credentials_encrypted FROM resolve_whatsapp_webhook_account(:aid)"),
        {"aid": str(account_id)},
    ).first()
    if row is None:
        raise UnauthorizedError("Invalid webhook account or disconnected WhatsApp channel.")

    resolved_org_id = row[0] if isinstance(row[0], UUID) else UUID(str(row[0]))
    creds = json.loads(decrypt_secret(row[1]))
    app_secret = str(creds.get("app_secret") or "")

    if not verify_whatsapp_signature(app_secret, raw_body, signature_header):
        raise UnauthorizedError("Invalid X-Hub-Signature-256 webhook signature.")

    set_db_tenant_context(db, organization_id=resolved_org_id)

    adapter = adapter_override or WhatsAppChannelAdapter()
    normalized = adapter.parse_inbound_webhook(payload)
    if normalized is None:
        return {"status": "ignored_status_update", "duplicate": False, "conversation_id": None, "message_id": None}

    return _upsert_inbound_normalized_message(
        db,
        resolved_org_id=resolved_org_id,
        account_id=account_id,
        normalized=normalized,
    )


def ingest_email_webhook(
    db: Session,
    *,
    account_id: UUID,
    secret_token: str | None,
    payload: dict[str, Any],
    adapter_override: EmailChannelAdapter | None = None,
) -> dict[str, Any]:
    """Authenticate inbound Email webhook via SECURITY DEFINER hash check, thread into conversation, and deduplicate."""
    if not secret_token or not secret_token.strip():
        raise UnauthorizedError("Missing X-Webhook-Secret header.")

    secret_hash = hash_opaque_token(secret_token.strip())
    org_id = db.scalar(
        text("SELECT resolve_webhook_account(:aid, :shash)"),
        {"aid": str(account_id), "shash": secret_hash},
    )
    if org_id is None:
        raise UnauthorizedError("Invalid webhook credentials or disconnected Email account.")

    resolved_org_id = org_id if isinstance(org_id, UUID) else UUID(str(org_id))
    set_db_tenant_context(db, organization_id=resolved_org_id)

    adapter = adapter_override or EmailChannelAdapter()
    normalized = adapter.parse_inbound_webhook(payload)
    if normalized is None:
        return {"status": "ignored_empty_email", "duplicate": False, "conversation_id": None, "message_id": None}

    return _upsert_inbound_normalized_message(
        db,
        resolved_org_id=resolved_org_id,
        account_id=account_id,
        normalized=normalized,
    )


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

    provider_tag = account.provider.lower()
    if account.provider == "EMAIL":
        target_recipient = identity.external_sender_id
    else:
        target_recipient = str(identity.metadata_json.get(f"{provider_tag}_chat_id") or identity.external_sender_id)

    creds = json.loads(decrypt_secret(account.credentials_encrypted))
    adapter = adapter_override or get_adapter(account.provider)
    should_deliver_live = get_settings().telegram_live_delivery if live_delivery is None else live_delivery

    if account.provider == "EMAIL" and isinstance(adapter, EmailChannelAdapter):
        last_inbound = db.scalar(
            select(Message)
            .where(
                Message.organization_id == organization_id,
                Message.conversation_id == conv.id,
                Message.sender_type == "CUSTOMER",
            )
            .order_by(Message.created_at.desc())
        )
        in_reply_to = last_inbound.external_message_id if last_inbound else None
        send_result = adapter.send_message(
            credentials=creds,
            external_chat_id=target_recipient,
            text=content.strip(),
            live_delivery=should_deliver_live,
            subject=conv.subject or "Re: Commercial Negotiation",
            in_reply_to=in_reply_to,
        )
    else:
        send_result = adapter.send_message(
            credentials=creds,
            external_chat_id=target_recipient,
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
