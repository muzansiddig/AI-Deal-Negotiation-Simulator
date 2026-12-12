from app.infrastructure.integrations.base import (
    ChannelAdapter,
    ChannelCapability,
    HealthCheckResult,
    NormalizedInboundMessage,
    OutboundSendResult,
)
from app.infrastructure.integrations.email_adapter import EmailChannelAdapter
from app.infrastructure.integrations.stubs import InstagramChannelAdapter
from app.infrastructure.integrations.telegram import TelegramChannelAdapter
from app.infrastructure.integrations.whatsapp import WhatsAppChannelAdapter

__all__ = [
    "ChannelAdapter",
    "ChannelCapability",
    "EmailChannelAdapter",
    "HealthCheckResult",
    "NormalizedInboundMessage",
    "OutboundSendResult",
    "TelegramChannelAdapter",
    "WhatsAppChannelAdapter",
    "InstagramChannelAdapter",
]
