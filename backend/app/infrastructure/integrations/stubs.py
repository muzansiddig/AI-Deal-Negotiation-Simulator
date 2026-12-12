from typing import Any

from app.core.errors import ValidationDomainError
from app.infrastructure.integrations.base import (
    ChannelAdapter,
    ChannelCapability,
    HealthCheckResult,
    NormalizedInboundMessage,
    OutboundSendResult,
)


class WhatsAppChannelAdapter(ChannelAdapter):
    """Documented provider interface for WhatsApp Business Platform Cloud API (external Meta credentials required)."""

    provider = "WHATSAPP"

    def capability(self) -> ChannelCapability:
        return ChannelCapability(
            provider=self.provider,
            implementation_status="ADAPTER_INTERFACE_ONLY",
            supports_inbound_webhooks=False,
            supports_outbound_messaging=False,
            required_credentials=["WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_ACCESS_TOKEN", "META_APP_SECRET"],
            external_blocker_notes=(
                "WhatsApp Business Platform Cloud API requires a verified Meta Business Account, "
                "Phone Number ID, Graph API permanent token, and HMAC-SHA256 webhook app secret."
            ),
        )

    def parse_inbound_webhook(self, payload: dict[str, Any]) -> NormalizedInboundMessage | None:
        raise ValidationDomainError(
            "WhatsApp Business adapter is currently an interface stub pending Meta Business Cloud API credentials."
        )

    def send_message(
        self,
        *,
        credentials: dict[str, Any],
        external_chat_id: str,
        text: str,
        live_delivery: bool = False,
    ) -> OutboundSendResult:
        return OutboundSendResult(
            delivered=False,
            mode="ERROR",
            error_code="PROVIDER_NOT_IMPLEMENTED",
            error_message="WhatsApp Cloud API outbound delivery requires Meta Business credentials and is not enabled yet.",
        )

    def check_health(self, *, credentials: dict[str, Any], live_probe: bool = False) -> HealthCheckResult:
        return HealthCheckResult(
            healthy=False,
            mode="ERROR",
            detail="WhatsApp Business Cloud API adapter is interface-only until Meta Business credentials are provisioned.",
        )


class InstagramChannelAdapter(ChannelAdapter):
    """Documented provider interface for Instagram Messaging API (external Meta App review & credentials required)."""

    provider = "INSTAGRAM"

    def capability(self) -> ChannelCapability:
        return ChannelCapability(
            provider=self.provider,
            implementation_status="ADAPTER_INTERFACE_ONLY",
            supports_inbound_webhooks=False,
            supports_outbound_messaging=False,
            required_credentials=["INSTAGRAM_BUSINESS_ACCOUNT_ID", "META_PAGE_ACCESS_TOKEN", "META_APP_SECRET"],
            external_blocker_notes=(
                "Instagram Messaging API requires an approved Meta App with instagram_manage_messages permission, "
                "linked Facebook Page, and HMAC-SHA256 webhook verification."
            ),
        )

    def parse_inbound_webhook(self, payload: dict[str, Any]) -> NormalizedInboundMessage | None:
        raise ValidationDomainError(
            "Instagram Messaging adapter is currently an interface stub pending Meta App credentials."
        )

    def send_message(
        self,
        *,
        credentials: dict[str, Any],
        external_chat_id: str,
        text: str,
        live_delivery: bool = False,
    ) -> OutboundSendResult:
        return OutboundSendResult(
            delivered=False,
            mode="ERROR",
            error_code="PROVIDER_NOT_IMPLEMENTED",
            error_message="Instagram Messaging outbound delivery requires Meta App credentials and is not enabled yet.",
        )

    def check_health(self, *, credentials: dict[str, Any], live_probe: bool = False) -> HealthCheckResult:
        return HealthCheckResult(
            healthy=False,
            mode="ERROR",
            detail="Instagram Messaging API adapter is interface-only until Meta App credentials are provisioned.",
        )
