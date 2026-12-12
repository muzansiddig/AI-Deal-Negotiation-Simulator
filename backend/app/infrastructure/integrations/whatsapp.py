"""WhatsApp Business Platform Cloud API adapter (Meta Graph API v21.0).

Implements:
- HMAC-SHA256 webhook signature verification (`X-Hub-Signature-256: sha256=<hex>`)
- Meta webhook verification handshake (`hub.mode`, `hub.verify_token`, `hub.challenge`)
- Inbound Graph API webhook normalization (text messages + safe status-update ignore)
- Outbound message dispatch via Graph API with bounded retry (`retry_policy.py`)
- Account health check (`GET /{phone_number_id}`) with offline config validation fallback
"""

from __future__ import annotations

import hashlib
import hmac
import re
import time
from typing import Any

import httpx

from app.core.errors import UnauthorizedError, ValidationDomainError
from app.domain.reliability.retry_policy import RetryPolicy, compute_backoff_seconds
from app.infrastructure.integrations.base import (
    ChannelAdapter,
    ChannelCapability,
    HealthCheckResult,
    NormalizedInboundMessage,
    OutboundSendResult,
)

PHONE_NUMBER_ID_RE = re.compile(r"^\d{6,24}$")
WHATSAPP_RECIPIENT_RE = re.compile(r"^\+?\d{7,18}$")


def compute_whatsapp_signature(app_secret: str, raw_body: bytes) -> str:
    digest = hmac.new(app_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def verify_whatsapp_signature(app_secret: str, raw_body: bytes, signature_header: str | None) -> bool:
    """Verify Meta `X-Hub-Signature-256` header in constant time."""
    if not app_secret or not signature_header:
        return False
    provided = signature_header.strip()
    if not provided.startswith("sha256="):
        return False
    expected = compute_whatsapp_signature(app_secret, raw_body)
    return hmac.compare_digest(expected.encode("utf-8"), provided.encode("utf-8"))


def verify_whatsapp_hub_challenge(
    *,
    expected_verify_token: str,
    hub_mode: str | None,
    hub_verify_token: str | None,
    hub_challenge: str | None,
) -> str:
    """Validate Meta webhook subscription handshake (`GET /webhooks/whatsapp/{account_id}`)."""
    if hub_mode != "subscribe" or not hub_verify_token or not hub_challenge:
        raise UnauthorizedError("Invalid WhatsApp webhook verification parameters.")
    if not hmac.compare_digest(expected_verify_token.encode("utf-8"), hub_verify_token.encode("utf-8")):
        raise UnauthorizedError("Invalid WhatsApp webhook verify token.")
    return hub_challenge


class WhatsAppChannelAdapter(ChannelAdapter):
    """Real WhatsApp Business Cloud API adapter with recorded-fixture offline support."""

    provider = "WHATSAPP"

    def __init__(
        self,
        *,
        api_base_url: str = "https://graph.facebook.com",
        api_version: str = "v21.0",
        timeout_seconds: float = 10.0,
        max_retries: int = 2,
        http_transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.api_base_url = api_base_url.rstrip("/")
        self.api_version = api_version
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.http_transport = http_transport
        self._retry_policy = RetryPolicy(
            base_delay_seconds=0.1,
            max_delay_seconds=1.0,
            jitter_ratio=0.0,
        )

    def capability(self) -> ChannelCapability:
        return ChannelCapability(
            provider=self.provider,
            implementation_status="PRODUCTION_READY",
            supports_inbound_webhooks=True,
            supports_outbound_messaging=True,
            required_credentials=["phone_number_id", "access_token", "app_secret", "verify_token"],
            external_blocker_notes=(
                "Live WhatsApp Business Cloud API delivery requires a verified Meta Business Account, "
                "registered Phone Number ID, permanent Graph API access_token, app_secret for HMAC-SHA256 "
                "verification, and a public HTTPS webhook URL. HMAC-SHA256 verification, hub handshake, "
                "inbound normalization, outbound Graph client, and health checks are fully implemented and "
                "verified offline against recorded Meta Graph API v21.0 fixtures."
            ),
        )

    @staticmethod
    def validate_credentials(credentials: dict[str, Any]) -> dict[str, str]:
        phone_number_id = str(credentials.get("phone_number_id") or "").strip()
        access_token = str(credentials.get("access_token") or "").strip()
        app_secret = str(credentials.get("app_secret") or "").strip()
        verify_token = str(credentials.get("verify_token") or "").strip()

        if not PHONE_NUMBER_ID_RE.match(phone_number_id):
            raise ValidationDomainError("Invalid WhatsApp phone_number_id: expected 6-24 numeric digits.")
        if len(access_token) < 20:
            raise ValidationDomainError("Invalid WhatsApp access_token: expected permanent Meta Graph token (>= 20 chars).")
        if len(app_secret) < 16:
            raise ValidationDomainError("Invalid WhatsApp app_secret: expected Meta App Secret (>= 16 chars) for HMAC-SHA256.")
        if len(verify_token) < 8:
            raise ValidationDomainError("Invalid WhatsApp verify_token: expected webhook verify token (>= 8 chars).")

        return {
            "phone_number_id": phone_number_id,
            "access_token": access_token,
            "app_secret": app_secret,
            "verify_token": verify_token,
        }

    def parse_inbound_webhook(self, payload: dict[str, Any]) -> NormalizedInboundMessage | None:
        if payload.get("object") != "whatsapp_business_account":
            raise ValidationDomainError("WhatsApp webhook payload must have object='whatsapp_business_account'.")

        entries = payload.get("entry")
        if not isinstance(entries, list) or not entries:
            raise ValidationDomainError("WhatsApp webhook payload missing non-empty 'entry' array.")

        for entry in entries:
            for change in entry.get("changes") or []:
                value = change.get("value") or {}
                messages = value.get("messages")
                if not messages:
                    # Status callbacks (sent/delivered/read) have `statuses` without `messages`; ignore safely
                    continue

                msg = messages[0]
                msg_id = str(msg.get("id") or "").strip()
                sender_wa_id = str(msg.get("from") or "").strip()
                msg_type = str(msg.get("type") or "text").strip().lower()

                if not msg_id or not sender_wa_id:
                    raise ValidationDomainError("WhatsApp message missing required 'id' or 'from'.")

                text_body = ""
                if msg_type == "text":
                    text_body = str((msg.get("text") or {}).get("body") or "").strip()
                elif msg_type in ("document", "image"):
                    text_body = str((msg.get(msg_type) or {}).get("caption") or "").strip()
                elif msg_type == "button":
                    text_body = str((msg.get("button") or {}).get("text") or "").strip()

                if not text_body:
                    return None

                contacts = value.get("contacts") or []
                display_name = ""
                if contacts and isinstance(contacts[0], dict):
                    display_name = str((contacts[0].get("profile") or {}).get("name") or "").strip()
                if not display_name:
                    display_name = f"WhatsApp +{sender_wa_id}"

                metadata = value.get("metadata") or {}
                return NormalizedInboundMessage(
                    provider=self.provider,
                    external_event_id=msg_id,
                    external_message_id=msg_id,
                    external_chat_id=sender_wa_id,
                    external_sender_id=sender_wa_id,
                    sender_display_name=display_name,
                    sender_username=sender_wa_id,
                    text=text_body,
                    raw_metadata={
                        "wamid": msg_id,
                        "message_type": msg_type,
                        "timestamp": msg.get("timestamp"),
                        "phone_number_id": metadata.get("phone_number_id"),
                        "display_phone_number": metadata.get("display_phone_number"),
                    },
                )

        return None

    def _client(self) -> httpx.Client:
        return httpx.Client(timeout=self.timeout_seconds, transport=self.http_transport)

    def send_message(
        self,
        *,
        credentials: dict[str, Any],
        external_chat_id: str,
        text: str,
        live_delivery: bool = False,
    ) -> OutboundSendResult:
        phone_number_id = str(credentials.get("phone_number_id") or "").strip()
        access_token = str(credentials.get("access_token") or "").strip()
        if not phone_number_id or not access_token:
            return OutboundSendResult(
                delivered=False,
                mode="ERROR",
                error_code="MISSING_WHATSAPP_CREDENTIALS",
                error_message="Connected WhatsApp account is missing phone_number_id or access_token.",
            )

        recipient = external_chat_id.strip().lstrip("+")
        if not WHATSAPP_RECIPIENT_RE.match(recipient):
            return OutboundSendResult(
                delivered=False,
                mode="ERROR",
                error_code="INVALID_RECIPIENT",
                error_message="WhatsApp recipient phone number must be digits in E.164 format without spaces.",
            )

        if not live_delivery and self.http_transport is None:
            return OutboundSendResult(
                delivered=False,
                mode="OFFLINE_RECORDED",
                external_message_id=None,
                error_code=None,
                error_message=(
                    "Outbound WhatsApp message recorded in NexaNegotiation conversation history. "
                    "Set live_delivery=true with verified Meta Business credentials to dispatch via Graph API."
                ),
            )

        url = f"{self.api_base_url}/{self.api_version}/{phone_number_id}/messages"
        headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}
        body = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": recipient,
            "type": "text",
            "text": {"preview_url": False, "body": text},
        }

        last_code = "WHATSAPP_NETWORK_ERROR"
        last_error = ""

        for attempt in range(1, self.max_retries + 2):
            try:
                with self._client() as client:
                    response = client.post(url, headers=headers, json=body)
                if response.status_code in (200, 201):
                    data = response.json()
                    msgs = data.get("messages") or []
                    ext_id = str(msgs[0].get("id")) if msgs and isinstance(msgs[0], dict) else None
                    return OutboundSendResult(
                        delivered=True,
                        mode="LIVE_API",
                        external_message_id=ext_id,
                    )
                if response.status_code in (429, 500, 502, 503, 504) and attempt <= self.max_retries:
                    time.sleep(compute_backoff_seconds(attempt, policy=self._retry_policy))
                    continue
                last_code = f"HTTP_{response.status_code}"
                last_error = (
                    "WhatsApp authentication failed. Please verify your business access token."
                    if response.status_code in (401, 403)
                    else "WhatsApp rate limit reached. Please retry shortly."
                    if response.status_code == 429
                    else "WhatsApp messaging service is temporarily unavailable."
                )
                break
            except httpx.HTTPError:
                last_error = "Unable to reach WhatsApp messaging service. Please retry shortly."
                if attempt <= self.max_retries:
                    time.sleep(compute_backoff_seconds(attempt, policy=self._retry_policy))
                    continue
                break

        return OutboundSendResult(
            delivered=False,
            mode="ERROR",
            error_code=last_code,
            error_message=last_error or "Failed to deliver WhatsApp Cloud API message.",
        )

    def check_health(
        self,
        *,
        credentials: dict[str, Any],
        live_probe: bool = False,
    ) -> HealthCheckResult:
        try:
            validated = self.validate_credentials(credentials)
        except ValidationDomainError as exc:
            return HealthCheckResult(healthy=False, mode="ERROR", detail=str(exc))

        phone_number_id = validated["phone_number_id"]
        if not live_probe and self.http_transport is None:
            return HealthCheckResult(
                healthy=True,
                mode="CONFIG_VALIDATED_OFFLINE",
                detail=(
                    "WhatsApp Cloud API credentials encrypted and format-verified locally. "
                    "Pass live_probe=true with Meta credentials and network access to probe Graph API."
                ),
                external_account_id=phone_number_id,
            )

        url = f"{self.api_base_url}/{self.api_version}/{phone_number_id}"
        headers = {"Authorization": f"Bearer {validated['access_token']}"}
        try:
            with self._client() as client:
                response = client.get(url, headers=headers, params={"fields": "id,display_phone_number,verified_name"})
            if response.status_code == 200:
                data = response.json()
                verified_name = data.get("verified_name") or data.get("display_phone_number") or phone_number_id
                return HealthCheckResult(
                    healthy=True,
                    mode="LIVE_API",
                    detail=f"WhatsApp Cloud API reachable ({verified_name}).",
                    external_account_id=str(data.get("id", phone_number_id)),
                )
            return HealthCheckResult(
                healthy=False,
                mode="ERROR",
                detail=(
                    "WhatsApp authentication failed. Please verify your credentials."
                    if response.status_code in (401, 403)
                    else "WhatsApp service check failed. Please retry shortly."
                ),
            )
        except httpx.HTTPError:
            return HealthCheckResult(
                healthy=False,
                mode="ERROR",
                detail="Unable to reach WhatsApp service. Please check connectivity.",
            )
