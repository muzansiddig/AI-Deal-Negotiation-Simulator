import hmac
import re
import time
from typing import Any

import httpx

from app.core.errors import ValidationDomainError
from app.infrastructure.integrations.base import (
    ChannelAdapter,
    ChannelCapability,
    HealthCheckResult,
    NormalizedInboundMessage,
    OutboundSendResult,
)

# Telegram Bot tokens have the standard form "<bot_id>:<alphanumeric_secret>"
TELEGRAM_BOT_TOKEN_PATTERN = re.compile(r"^\d{6,15}:[A-Za-z0-9_-]{20,80}$")


def verify_telegram_secret_header(expected_secret: str, provided_header: str | None) -> bool:
    if not provided_header:
        return False
    return hmac.compare_digest(expected_secret.encode("utf-8"), provided_header.encode("utf-8"))


class TelegramChannelAdapter(ChannelAdapter):
    """Telegram Bot API adapter with secret-token verification, update normalization, and retryable outbound send."""

    provider = "TELEGRAM"

    def __init__(
        self,
        *,
        api_base_url: str = "https://api.telegram.org",
        timeout_seconds: float = 10.0,
        max_retries: int = 2,
        http_transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.api_base_url = api_base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.http_transport = http_transport

    def capability(self) -> ChannelCapability:
        return ChannelCapability(
            provider=self.provider,
            implementation_status="PRODUCTION_READY",
            supports_inbound_webhooks=True,
            supports_outbound_messaging=True,
            required_credentials=["bot_token"],
            external_blocker_notes=(
                "Live Telegram Bot API delivery requires a valid BotFather bot_token and a public HTTPS webhook URL. "
                "Webhook ingestion, secret-token verification, idempotency, and conversation sync work fully offline."
            ),
        )

    @staticmethod
    def validate_bot_token_format(bot_token: str) -> str:
        token = bot_token.strip()
        if not TELEGRAM_BOT_TOKEN_PATTERN.match(token):
            raise ValidationDomainError(
                "Invalid Telegram bot_token format. Expected '<numeric_bot_id>:<secret>' from @BotFather."
            )
        return token

    def parse_inbound_webhook(self, payload: dict[str, Any]) -> NormalizedInboundMessage | None:
        update_id = payload.get("update_id")
        if update_id is None:
            raise ValidationDomainError("Telegram webhook payload missing required 'update_id'.")

        message = payload.get("message") or payload.get("edited_message")
        if not isinstance(message, dict):
            # Valid Telegram update types without text messages (e.g. my_chat_member) are safely ignored
            return None

        text = (message.get("text") or message.get("caption") or "").strip()
        if not text:
            return None

        chat = message.get("chat") or {}
        sender = message.get("from") or chat
        chat_id = chat.get("id")
        sender_id = sender.get("id")
        message_id = message.get("message_id")
        if chat_id is None or sender_id is None or message_id is None:
            raise ValidationDomainError("Telegram message payload missing chat.id, from.id, or message_id.")

        first_name = str(sender.get("first_name") or "").strip()
        last_name = str(sender.get("last_name") or "").strip()
        username = sender.get("username")
        display_name = " ".join(part for part in [first_name, last_name] if part) or (
            f"@{username}" if username else f"Telegram User {sender_id}"
        )

        return NormalizedInboundMessage(
            provider=self.provider,
            external_event_id=str(update_id),
            external_message_id=f"tg:{chat_id}:{message_id}",
            external_chat_id=str(chat_id),
            external_sender_id=str(sender_id),
            sender_display_name=display_name,
            sender_username=str(username) if username else None,
            text=text,
            raw_metadata={
                "update_id": update_id,
                "chat_type": chat.get("type", "private"),
                "date": message.get("date"),
            },
        )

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
        bot_token = str(credentials.get("bot_token") or "").strip()
        if not bot_token:
            return OutboundSendResult(
                delivered=False,
                mode="ERROR",
                error_code="MISSING_BOT_TOKEN",
                error_message="Connected Telegram account is missing a bot_token.",
            )

        if not live_delivery and self.http_transport is None:
            return OutboundSendResult(
                delivered=False,
                mode="OFFLINE_RECORDED",
                external_message_id=None,
                error_code=None,
                error_message=(
                    "Outbound message saved in NexaNegotiation conversation history. "
                    "Enable live_delivery=true (or TELEGRAM_LIVE_DELIVERY=true) with network access to dispatch to api.telegram.org."
                ),
            )

        url = f"{self.api_base_url}/bot{bot_token}/sendMessage"
        last_error = ""
        last_code = "TELEGRAM_NETWORK_ERROR"

        for attempt in range(self.max_retries + 1):
            try:
                with self._client() as client:
                    response = client.post(
                        url,
                        json={"chat_id": external_chat_id, "text": text},
                    )
                if response.status_code == 200:
                    body = response.json()
                    if body.get("ok"):
                        msg_id = body.get("result", {}).get("message_id")
                        return OutboundSendResult(
                            delivered=True,
                            mode="LIVE_API",
                            external_message_id=f"tg:{external_chat_id}:{msg_id}" if msg_id is not None else None,
                        )
                    return OutboundSendResult(
                        delivered=False,
                        mode="ERROR",
                        error_code=str(body.get("error_code", "TELEGRAM_API_ERROR")),
                        error_message="Message delivery was rejected by Telegram. Please check channel settings.",
                    )
                if response.status_code in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                    time.sleep(0.1 * (attempt + 1))
                    continue
                last_code = f"HTTP_{response.status_code}"
                last_error = (
                    "Telegram authentication failed. Please verify your bot token."
                    if response.status_code in (401, 403)
                    else "Telegram rate limit reached. Please retry shortly."
                    if response.status_code == 429
                    else "Telegram service is temporarily unavailable."
                )
                break
            except httpx.HTTPError:
                last_error = "Unable to reach Telegram messaging service. Please retry shortly."
                if attempt < self.max_retries:
                    time.sleep(0.1 * (attempt + 1))
                    continue
                break

        return OutboundSendResult(
            delivered=False,
            mode="ERROR",
            error_code=last_code,
            error_message=last_error or "Failed to deliver Telegram message.",
        )

    def check_health(
        self,
        *,
        credentials: dict[str, Any],
        live_probe: bool = False,
    ) -> HealthCheckResult:
        bot_token = str(credentials.get("bot_token") or "").strip()
        if not TELEGRAM_BOT_TOKEN_PATTERN.match(bot_token):
            return HealthCheckResult(
                healthy=False,
                mode="ERROR",
                detail="Stored Telegram bot_token fails format validation.",
            )

        bot_id_prefix = bot_token.split(":", 1)[0]
        if not live_probe and self.http_transport is None:
            return HealthCheckResult(
                healthy=True,
                mode="CONFIG_VALIDATED_OFFLINE",
                detail="Bot token encrypted and format-verified locally. Pass live_probe=true with network access to call Telegram getMe.",
                external_account_id=bot_id_prefix,
            )

        url = f"{self.api_base_url}/bot{bot_token}/getMe"
        try:
            with self._client() as client:
                response = client.get(url)
            if response.status_code == 200:
                body = response.json()
                if body.get("ok"):
                    result = body.get("result") or {}
                    username = result.get("username")
                    return HealthCheckResult(
                        healthy=True,
                        mode="LIVE_API",
                        detail=f"Telegram Bot API reachable (@{username})." if username else "Telegram Bot API reachable.",
                        external_account_id=str(result.get("id", bot_id_prefix)),
                    )
                return HealthCheckResult(
                    healthy=False,
                    mode="ERROR",
                    detail=str(body.get("description", "Telegram getMe returned ok=false.")),
                )
            return HealthCheckResult(
                healthy=False,
                mode="ERROR",
                detail=f"Telegram getMe HTTP {response.status_code}.",
            )
        except httpx.HTTPError as exc:
            return HealthCheckResult(
                healthy=False,
                mode="ERROR",
                detail=f"Telegram getMe network error: {exc}",
            )
